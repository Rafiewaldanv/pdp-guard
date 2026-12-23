"""Fixture bersama: gateway dengan upstream mock dan resolver publik."""

from __future__ import annotations

import json
from collections.abc import Callable
from pathlib import Path
from typing import Any

import httpx
import pytest
from fastapi.testclient import TestClient

from apps.gateway.config import Settings
from apps.gateway.main import create_app
from packages.crypto.hmac_keys import generate_api_key

ROOT = Path(__file__).resolve().parents[1]
PEPPER = b"pepper-uji-saja-panjang-32"
VALID_NIK = "3171011705900001"
VALID_NIK_FEMALE = "3171015705900002"


async def public_resolver(hostname: str) -> list[str]:
    return ["93.184.216.34"]


@pytest.fixture
def make_gateway() -> Callable[..., tuple[TestClient, str, list[dict[str, Any]]]]:
    def factory(
        *,
        policy_name: str = "id-standard-v1.yaml",
        provider_id: str = "openai_api",
        zdr_verified: bool = False,
        detector: Any = None,
        resolver: Any = None,
        response_content: str = "Baik, sudah saya catat.",
        policy: Any = None,
        handler: Any = None,
        db_engine: Any = None,
        redis_client: Any = None,
        **settings_overrides: Any,
    ) -> tuple[TestClient, str, list[dict[str, Any]]]:
        generated = generate_api_key(PEPPER)
        captured: list[dict[str, Any]] = []

        def default_handler(request: httpx.Request) -> httpx.Response:
            captured.append(json.loads(request.content.decode("utf-8")))
            return httpx.Response(
                200,
                json={
                    "id": "chatcmpl-uji",
                    "object": "chat.completion",
                    "model": "model-uji",
                    "choices": [
                        {
                            "index": 0,
                            "message": {
                                "role": "assistant",
                                "content": response_content,
                            },
                            "finish_reason": "stop",
                        }
                    ],
                },
            )

        settings_values: dict[str, Any] = {
            "env": "production",
            "policy_path": str(ROOT / "packages" / "policies" / policy_name),
            "api_key_hash": generated.key_hash,
            "api_key_pepper": PEPPER,
            "api_key_prefix": generated.key_prefix,
            "provider_id": provider_id,
            "upstream_zdr_verified": zdr_verified,
            "audit_signing_key": b"kunci-audit-uji-panjang-sekali",
        }
        settings_values.update(settings_overrides)
        settings = Settings(**settings_values)
        app = create_app(
            settings=settings,
            detector=detector,
            upstream_client=httpx.AsyncClient(
                transport=httpx.MockTransport(handler or default_handler)
            ),
            resolver=resolver or public_resolver,
            policy=policy,
            db_engine=db_engine,
            redis_client=redis_client,
        )
        return TestClient(app), generated.full_key, captured

    return factory


def auth_headers(api_key: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {api_key}"}


def chat_body(content: str, **extra: Any) -> dict[str, Any]:
    body: dict[str, Any] = {
        "model": "model-uji",
        "messages": [{"role": "user", "content": content}],
    }
    body.update(extra)
    return body
