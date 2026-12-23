"""Canary PII/secret tidak boleh muncul di log, stdout, error, audit."""

from __future__ import annotations

import logging

from tests.conftest import VALID_NIK, auth_headers, chat_body

CANARY_SECRET = "sk-canaryabcdefghijklmnopqrstuvwxyz0123456789"


def test_zero_log_leak(make_gateway, caplog, capsys) -> None:
    client, api_key, _ = make_gateway()
    with caplog.at_level(logging.INFO, logger="pdp_guard.audit"):
        blocked = client.post(
            "/v1/chat/completions",
            json=chat_body(f"NIK {VALID_NIK} kunci {CANARY_SECRET}"),
            headers=auth_headers(api_key),
        )
        redacted = client.post(
            "/v1/chat/completions",
            json=chat_body(f"Tolong cek NIK {VALID_NIK}"),
            headers=auth_headers(api_key),
        )
        invalid = client.post(
            "/v1/chat/completions",
            json={"model": "model-uji", "messages": "bukan-list",
                  "canary": CANARY_SECRET},
            headers=auth_headers(api_key),
        )
    captured = capsys.readouterr()
    haystacks = [
        caplog.text,
        captured.out,
        captured.err,
        blocked.text,
        redacted.text,
        invalid.text,
        repr(client.app.state.audit.records),
    ]
    for haystack in haystacks:
        assert VALID_NIK not in haystack
        assert CANARY_SECRET not in haystack
    # Audit tetap mencatat metadata jumlah entitas.
    assert "ID_NIK" in caplog.text
