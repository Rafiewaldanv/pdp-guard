"""Konfigurasi gateway dari environment. Secret tidak pernah dilog."""

from __future__ import annotations

import base64
import os
from dataclasses import dataclass, field
from pathlib import Path

_REPO_ROOT = Path(__file__).resolve().parents[2]
_DEFAULT_POLICY = _REPO_ROOT / "packages" / "policies" / "id-standard-v1.yaml"


def _env_bool(name: str, default: bool = False) -> bool:
    raw = os.environ.get(name)
    if raw is None:
        return default
    return raw.strip().lower() in {"1", "true", "yes", "on"}


@dataclass(frozen=True)
class Settings:
    env: str = "production"
    policy_path: str = str(_DEFAULT_POLICY)
    # Auth demo satu tenant: satu API key klien, disimpan sebagai HMAC-SHA256.
    api_key_hash: str = ""
    api_key_pepper: bytes = b""
    api_key_prefix: str = ""
    tenant_id: str = "00000000-0000-0000-0000-000000000001"
    upstream_base_url: str = "https://api.openai.com/v1"
    upstream_api_key: str = ""
    provider_id: str = "openai_api"
    upstream_zdr_verified: bool = False
    upstream_allowlist_extra: frozenset[str] = field(default_factory=frozenset)
    allow_http_upstream: bool = False
    # Hanya demo lokal mock upstream loopback. Wajib false di produksi.
    allow_loopback_upstream_demo: bool = False
    max_request_bytes: int = 1_048_576
    rate_limit_rpm: int = 600
    audit_signing_key: bytes = b""
    cors_origins: tuple[str, ...] = ()
    # Vault tokenisasi multi-turn di Redis terenkripsi, TTL maks 300 detik.
    tokenize_vault_required: bool = False
    # Fase 2+: database, Redis, control plane, alert, dan plugin.
    database_url: str = ""
    redis_url: str = ""
    daily_token_cap: int = 0
    audit_queue_max: int = 1000
    audit_strict_backpressure: bool = True
    jwt_private_key_pem: str = ""
    jwt_public_key_pem: str = ""
    kek_base64: str = ""
    alert_webhook_url: str = ""
    alert_webhook_secret: str = ""
    ner_endpoint_url: str = ""
    ner_timeout_seconds: float = 2.0
    ocr_enabled: bool = False
    allow_registration: bool = True
    # v1.1 Batch A: keyring KEK berversi, batas response, timeout fase.
    kek_keyring: str = ""
    kek_current_id: str = "k1"
    docs_enabled: bool = False
    max_upstream_response_bytes: int = 8 * 1024 * 1024
    upstream_connect_timeout: float = 10.0
    upstream_read_timeout: float = 60.0
    upstream_write_timeout: float = 10.0
    upstream_pool_timeout: float = 5.0
    redis_timeout_seconds: float = 2.0

    def kek_keyring_bytes(self) -> dict[str, bytes]:
        """Keyring KEK: PDP_KEK_KEYRING format k2:<b64>,k1:<b64>.

        PDP_KEK_BASE64 lama dibaca sebagai key_id k1. Nilai tidak valid
        menghasilkan dict kosong agar pemanggil fail-closed.
        """
        ring: dict[str, bytes] = {}
        if self.kek_base64:
            try:
                ring["k1"] = base64.b64decode(self.kek_base64, validate=True)
            except Exception:
                return {}
        for part in self.kek_keyring.split(","):
            part = part.strip()
            if not part:
                continue
            key_id, _, encoded = part.partition(":")
            try:
                ring[key_id.strip()] = base64.b64decode(
                    encoded.strip(), validate=True)
            except Exception:
                return {}
        return {k: v for k, v in ring.items() if len(v) == 32}

    def validate_production(self) -> None:
        """Fail-fast konfigurasi produksi yang berbahaya. Raise ValueError."""
        if not self.is_production:
            return
        problems: list[str] = []
        placeholders = ("change-me", "changeme", "placeholder", "example",
                        "dummy", "test-secret", "xxx", "<", "todo")
        def bad_secret(name: str, value: str | bytes, minimum: int) -> None:
            text = value.decode(errors="ignore") if isinstance(value, bytes) else value
            if text and (len(text.encode()) < minimum or any(
                    marker in text.lower() for marker in placeholders)):
                problems.append(f"{name} placeholder atau terlalu pendek")
        bad_secret("PDP_API_KEY_PEPPER", self.api_key_pepper, 16)
        bad_secret("PDP_AUDIT_SIGNING_KEY", self.audit_signing_key, 16)
        bad_secret("PDP_UPSTREAM_API_KEY", self.upstream_api_key, 8)
        bad_secret("PDP_ALERT_WEBHOOK_SECRET", self.alert_webhook_secret, 16)
        if self.auth_configured and len(self.api_key_pepper) < 16:
            problems.append("PDP_API_KEY_PEPPER wajib minimal 16 byte")
        if not self.audit_signing_key:
            problems.append("PDP_AUDIT_SIGNING_KEY wajib di produksi")
        if "*" in self.cors_origins:
            problems.append("PDP_CORS_ORIGINS wildcard dilarang di produksi")
        if self.docs_enabled:
            problems.append("docs API wajib mati di produksi")
        if self.allow_http_upstream:
            problems.append("PDP_ALLOW_HTTP_UPSTREAM wajib false di produksi")
        if self.allow_loopback_upstream_demo:
            problems.append(
                "PDP_ALLOW_LOOPBACK_UPSTREAM_DEMO wajib false di produksi")
        if self.kek_base64 or self.kek_keyring:
            ring = self.kek_keyring_bytes()
            if not ring or self.kek_current_id not in ring:
                problems.append("KEK tidak valid atau current key_id absen")
        if self.database_url:
            if not (self.jwt_private_key_pem and self.jwt_public_key_pem):
                problems.append(
                    "kunci JWT tetap wajib di produksi mode database")
            if not self.kek_keyring_bytes():
                problems.append("KEK 32 byte wajib di produksi mode database")
        if problems:
            raise ValueError(
                "konfigurasi produksi tidak aman: " + "; ".join(problems))

    @property
    def is_production(self) -> bool:
        return self.env == "production"

    @property
    def auth_configured(self) -> bool:
        # Mode database memakai tabel api_keys, mode demo satu tenant
        # memakai hash environment. Keduanya butuh pepper HMAC.
        if self.database_url:
            return bool(self.api_key_pepper)
        return bool(self.api_key_hash and self.api_key_pepper)

    @classmethod
    def from_env(cls) -> Settings:
        extra = os.environ.get("PDP_UPSTREAM_ALLOWLIST_EXTRA", "")
        cors = os.environ.get("PDP_CORS_ORIGINS", "")
        return cls(
            env=os.environ.get("PDP_ENV", "production"),
            policy_path=os.environ.get("PDP_POLICY_PATH", str(_DEFAULT_POLICY)),
            api_key_hash=os.environ.get("PDP_API_KEY_HASH", ""),
            api_key_pepper=os.environ.get("PDP_API_KEY_PEPPER", "").encode(),
            api_key_prefix=os.environ.get("PDP_API_KEY_PREFIX", ""),
            tenant_id=os.environ.get(
                "PDP_TENANT_ID", "00000000-0000-0000-0000-000000000001"
            ),
            upstream_base_url=os.environ.get(
                "PDP_UPSTREAM_BASE_URL", "https://api.openai.com/v1"
            ),
            upstream_api_key=os.environ.get("PDP_UPSTREAM_API_KEY", ""),
            provider_id=os.environ.get("PDP_PROVIDER_ID", "openai_api"),
            upstream_zdr_verified=_env_bool("PDP_UPSTREAM_ZDR_VERIFIED"),
            upstream_allowlist_extra=frozenset(
                host.strip().lower() for host in extra.split(",") if host.strip()
            ),
            allow_http_upstream=_env_bool("PDP_ALLOW_HTTP_UPSTREAM"),
            allow_loopback_upstream_demo=_env_bool(
                "PDP_ALLOW_LOOPBACK_UPSTREAM_DEMO"
            ),
            max_request_bytes=int(
                os.environ.get("PDP_MAX_REQUEST_BYTES", "1048576")
            ),
            rate_limit_rpm=int(os.environ.get("PDP_RATE_LIMIT_RPM", "600")),
            audit_signing_key=os.environ.get(
                "PDP_AUDIT_SIGNING_KEY", ""
            ).encode(),
            cors_origins=tuple(
                origin.strip() for origin in cors.split(",") if origin.strip()
            ),
            tokenize_vault_required=_env_bool("PDP_TOKENIZE_VAULT_REQUIRED"),
            database_url=os.environ.get("DATABASE_URL", ""),
            redis_url=os.environ.get("REDIS_URL", ""),
            daily_token_cap=int(os.environ.get("PDP_DAILY_TOKEN_CAP", "0")),
            audit_queue_max=int(os.environ.get("PDP_AUDIT_QUEUE_MAX", "1000")),
            audit_strict_backpressure=_env_bool(
                "PDP_AUDIT_STRICT_BACKPRESSURE", True
            ),
            jwt_private_key_pem=os.environ.get("PDP_JWT_PRIVATE_KEY_PEM", ""),
            jwt_public_key_pem=os.environ.get("PDP_JWT_PUBLIC_KEY_PEM", ""),
            kek_base64=os.environ.get("PDP_KEK_BASE64", ""),
            alert_webhook_url=os.environ.get("PDP_ALERT_WEBHOOK_URL", ""),
            alert_webhook_secret=os.environ.get(
                "PDP_ALERT_WEBHOOK_SECRET", ""
            ),
            ner_endpoint_url=os.environ.get("PDP_NER_ENDPOINT_URL", ""),
            ner_timeout_seconds=float(
                os.environ.get("PDP_NER_TIMEOUT_SECONDS", "2.0")
            ),
            ocr_enabled=_env_bool("PDP_OCR_ENABLED"),
            allow_registration=_env_bool("PDP_ALLOW_REGISTRATION", True),
            kek_keyring=os.environ.get("PDP_KEK_KEYRING", ""),
            kek_current_id=os.environ.get("PDP_KEK_CURRENT_ID", "k1"),
            docs_enabled=_env_bool("PDP_DOCS_ENABLED"),
            max_upstream_response_bytes=int(os.environ.get(
                "PDP_MAX_UPSTREAM_RESPONSE_BYTES", str(8 * 1024 * 1024))),
            upstream_connect_timeout=float(os.environ.get(
                "PDP_UPSTREAM_CONNECT_TIMEOUT", "10")),
            upstream_read_timeout=float(os.environ.get(
                "PDP_UPSTREAM_READ_TIMEOUT", "60")),
            upstream_write_timeout=float(os.environ.get(
                "PDP_UPSTREAM_WRITE_TIMEOUT", "10")),
            upstream_pool_timeout=float(os.environ.get(
                "PDP_UPSTREAM_POOL_TIMEOUT", "5")),
            redis_timeout_seconds=float(os.environ.get(
                "PDP_REDIS_TIMEOUT_SECONDS", "2")),
        )
