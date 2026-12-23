"""Fail-closed: kegagalan komponen keamanan tidak pernah meloloskan data."""

from __future__ import annotations

from apps.gateway.inspection.base import DetectorError
from apps.gateway.inspection.re2_engine import Re2Detector
from tests.conftest import VALID_NIK, auth_headers, chat_body


class CrashingDetector:
    def scan(self, text: str):  # type: ignore[no-untyped-def]
        raise DetectorError("simulasi crash detector")


class ResponseCrashingDetector:
    def __init__(self) -> None:
        self.inner = Re2Detector()

    def scan(self, text: str):  # type: ignore[no-untyped-def]
        if "PENANDA_RESPON" in text:
            raise DetectorError("simulasi crash saat scan response")
        return self.inner.scan(text)


def test_detector_crash_503_upstream_tidak_terpanggil(make_gateway) -> None:
    client, api_key, captured = make_gateway(detector=CrashingDetector())
    response = client.post(
        "/v1/chat/completions",
        json=chat_body(f"NIK {VALID_NIK}"),
        headers=auth_headers(api_key),
    )
    assert response.status_code == 503
    assert captured == []
    assert VALID_NIK not in response.text


def test_detector_crash_saat_response_ditahan(make_gateway) -> None:
    client, api_key, captured = make_gateway(
        detector=ResponseCrashingDetector(),
        response_content="PENANDA_RESPON dari model",
    )
    response = client.post("/v1/chat/completions", json=chat_body("halo"),
                           headers=auth_headers(api_key))
    assert response.status_code == 503
    assert len(captured) == 1
    assert "PENANDA_RESPON" not in response.text


def test_policy_hilang_503(make_gateway) -> None:
    client, api_key, captured = make_gateway(
        policy_path="/tidak/ada/policy.yaml"
    )
    assert client.get("/health/ready").status_code == 503
    response = client.post("/v1/chat/completions", json=chat_body("halo"),
                           headers=auth_headers(api_key))
    assert response.status_code == 503
    assert captured == []


def test_zdr_belum_terverifikasi_ditolak(make_gateway) -> None:
    client, api_key, captured = make_gateway(
        policy_name="id-banking-strict-v1.yaml",
        provider_id="openai_enterprise_zdr",
        zdr_verified=False,
    )
    response = client.post("/v1/chat/completions", json=chat_body("halo"),
                           headers=auth_headers(api_key))
    assert response.status_code == 503
    assert response.json()["error"]["code"] == "zdr_not_verified"
    assert captured == []


def test_provider_tidak_diizinkan_policy(make_gateway) -> None:
    client, api_key, captured = make_gateway(
        policy_name="id-banking-strict-v1.yaml",
        provider_id="openai_api",
        zdr_verified=True,
    )
    response = client.post("/v1/chat/completions", json=chat_body("halo"),
                           headers=auth_headers(api_key))
    assert response.status_code == 503
    assert captured == []


def test_vault_tokenize_tidak_tersedia_503(make_gateway) -> None:
    client, api_key, captured = make_gateway(
        policy_name="id-banking-strict-v1.yaml",
        provider_id="openai_enterprise_zdr",
        zdr_verified=True,
        tokenize_vault_required=True,
    )
    response = client.post("/v1/chat/completions", json=chat_body("halo"),
                           headers=auth_headers(api_key))
    assert response.status_code == 503
    assert captured == []
