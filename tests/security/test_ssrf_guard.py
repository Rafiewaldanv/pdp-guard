"""SSRF guard: allowlist hostname dan penolakan IP non-publik."""

from __future__ import annotations

import asyncio

import pytest

from apps.gateway.egress.ssrf_guard import (
    DEFAULT_ALLOWLIST,
    SsrfBlocked,
    validate_upstream_url,
)
from tests.conftest import auth_headers, chat_body


async def public_resolver(hostname: str) -> list[str]:
    if hostname == "localhost":
        return ["127.0.0.1"]
    return ["93.184.216.34"]


async def private_resolver(hostname: str) -> list[str]:
    return ["10.0.0.5"]


async def metadata_resolver(hostname: str) -> list[str]:
    return ["169.254.169.254"]


def check(url: str, resolver=public_resolver, allowlist=DEFAULT_ALLOWLIST) -> str:
    return asyncio.run(validate_upstream_url(url, allowlist, resolver=resolver))


def test_host_allowlist_publik_lolos() -> None:
    assert check("https://api.openai.com/v1") == "api.openai.com"


@pytest.mark.parametrize(
    "url",
    [
        "https://localhost/v1",
        "https://127.0.0.1/v1",
        "https://10.0.0.1/v1",
        "https://169.254.169.254/latest/meta-data",
        "https://evil.example.com/v1",
        "http://api.openai.com/v1",
        "https://user:pass@api.openai.com/v1",
    ],
)
def test_tujuan_berbahaya_ditolak(url: str) -> None:
    allowlist = set(DEFAULT_ALLOWLIST) | {"localhost", "127.0.0.1", "10.0.0.1",
                                          "169.254.169.254"}
    with pytest.raises(SsrfBlocked):
        check(url, allowlist=allowlist)


def test_dns_rebinding_ke_ip_privat_ditolak() -> None:
    with pytest.raises(SsrfBlocked):
        check("https://api.openai.com/v1", resolver=private_resolver)
    with pytest.raises(SsrfBlocked):
        check("https://api.openai.com/v1", resolver=metadata_resolver)


def test_gateway_dns_privat_fail_closed(make_gateway) -> None:
    client, api_key, captured = make_gateway(resolver=private_resolver)
    response = client.post("/v1/chat/completions", json=chat_body("halo"),
                           headers=auth_headers(api_key))
    assert response.status_code == 503
    assert captured == []
