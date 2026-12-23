"""Perilaku gateway: auth, redact, block, tokenize, tool_calls, response."""

from __future__ import annotations

import json
from pathlib import Path

from packages.domain.policy import load_policy
from tests.conftest import VALID_NIK, auth_headers, chat_body

ROOT = Path(__file__).resolve().parents[2]


def test_health_dan_docs_mati_di_produksi(make_gateway) -> None:
    client, _, _ = make_gateway()
    assert client.get("/health/live").json() == {"status": "ok"}
    assert client.get("/health/ready").json() == {"status": "ready"}
    assert client.get("/docs").status_code == 404
    assert client.get("/openapi.json").status_code == 404
    response = client.get("/health/live")
    assert response.headers["x-content-type-options"] == "nosniff"
    assert response.headers["x-request-id"]


def test_auth_wajib_dan_benar(make_gateway) -> None:
    client, api_key, captured = make_gateway()
    assert client.post("/v1/chat/completions",
                       json=chat_body("halo")).status_code == 401
    bad = client.post("/v1/chat/completions", json=chat_body("halo"),
                      headers=auth_headers("sk_pdp_live_00000000_salah"))
    assert bad.status_code == 401
    assert captured == []
    ok = client.post("/v1/chat/completions", json=chat_body("halo"),
                     headers=auth_headers(api_key))
    assert ok.status_code == 200


def test_redact_nik_sebelum_upstream(make_gateway) -> None:
    client, api_key, captured = make_gateway()
    response = client.post(
        "/v1/chat/completions",
        json=chat_body(f"Tolong cek NIK {VALID_NIK} untuk pengajuan."),
        headers=auth_headers(api_key),
    )
    assert response.status_code == 200
    sent = json.dumps(captured[0])
    assert VALID_NIK not in sent
    assert "[NIK_1]" in sent


def test_semua_role_dan_tool_calls_dipindai(make_gateway) -> None:
    client, api_key, captured = make_gateway()
    body = {
        "model": "model-uji",
        "messages": [
            {"role": "system", "content": f"Konteks internal NIK {VALID_NIK}"},
            {"role": "user", "content": "Perbarui data pelanggan."},
            {
                "role": "assistant",
                "content": None,
                "tool_calls": [
                    {
                        "id": "call-1",
                        "type": "function",
                        "function": {
                            "name": "perbarui",
                            "arguments": json.dumps(
                                {"nik": VALID_NIK,
                                 "email": "budi@contoh.co.id"}
                            ),
                        },
                    }
                ],
            },
        ],
    }
    response = client.post("/v1/chat/completions", json=body,
                           headers=auth_headers(api_key))
    assert response.status_code == 200
    sent = json.dumps(captured[0])
    assert VALID_NIK not in sent
    assert "budi@contoh.co.id" not in sent


def test_block_kartu_kredit_dan_secret(make_gateway) -> None:
    client, api_key, captured = make_gateway()
    response = client.post(
        "/v1/chat/completions",
        json=chat_body("kartu kredit 4111111111111111"),
        headers=auth_headers(api_key),
    )
    assert response.status_code == 422
    assert response.json()["error"]["entity_counts"] == {"CREDIT_CARD": 1}
    assert captured == []


def test_tokenize_banking_detokenisasi_response(make_gateway) -> None:
    client, api_key, captured = make_gateway(
        policy_name="id-banking-strict-v1.yaml",
        provider_id="openai_enterprise_zdr",
        zdr_verified=True,
        response_content="Data [[PDP:NIK:1]] dan [[PDP:EMAIL:1]] tercatat.",
    )
    response = client.post(
        "/v1/chat/completions",
        json=chat_body(f"NIK {VALID_NIK} email budi@contoh.co.id"),
        headers=auth_headers(api_key),
    )
    assert response.status_code == 200
    sent = json.dumps(captured[0])
    assert VALID_NIK not in sent and "budi@contoh.co.id" not in sent
    assert "[[PDP:NIK:1]]" in sent
    returned = response.json()["choices"][0]["message"]["content"]
    assert VALID_NIK in returned and "budi@contoh.co.id" in returned


def test_response_dipindai_secret_diredaksi(make_gateway) -> None:
    client, api_key, _ = make_gateway(
        response_content="Kunci bocor sk-abcdefghijklmnopqrstuvwxyz012345"
    )
    response = client.post("/v1/chat/completions", json=chat_body("halo"),
                           headers=auth_headers(api_key))
    assert response.status_code == 200
    content = response.json()["choices"][0]["message"]["content"]
    assert "sk-abcdefghijklmnopqrstuvwxyz012345" not in content
    assert "[SECRET_REDACTED]" in content


def test_extra_field_ditolak_tanpa_echo(make_gateway) -> None:
    client, api_key, captured = make_gateway()
    body = chat_body(f"NIK {VALID_NIK}")
    body["field_asing"] = VALID_NIK
    response = client.post("/v1/chat/completions", json=body,
                           headers=auth_headers(api_key))
    assert response.status_code == 400
    assert VALID_NIK not in response.text
    assert captured == []


def test_body_cap(make_gateway) -> None:
    client, api_key, captured = make_gateway(max_request_bytes=256)
    response = client.post(
        "/v1/chat/completions",
        json=chat_body("halo " * 200),
        headers=auth_headers(api_key),
    )
    assert response.status_code == 413
    assert captured == []


def test_rate_limit(make_gateway) -> None:
    client, api_key, _ = make_gateway(rate_limit_rpm=1)
    first = client.post("/v1/chat/completions", json=chat_body("halo"),
                        headers=auth_headers(api_key))
    second = client.post("/v1/chat/completions", json=chat_body("halo"),
                         headers=auth_headers(api_key))
    assert first.status_code == 200
    assert second.status_code == 429


def test_shadow_mode_meneruskan_dan_mencatat(make_gateway) -> None:
    policy = load_policy(ROOT / "packages/policies/id-standard-v1.yaml")
    shadow = policy.model_copy(update={"mode": "shadow"})
    client, api_key, captured = make_gateway(policy=shadow)
    response = client.post(
        "/v1/chat/completions",
        json=chat_body(f"NIK {VALID_NIK}"),
        headers=auth_headers(api_key),
    )
    assert response.status_code == 200
    assert VALID_NIK in json.dumps(captured[0])  # shadow hanya mengamati
