"""Skema policy-as-code (YAML) dengan validasi Pydantic v2 strict."""

from __future__ import annotations

from enum import StrEnum
from pathlib import Path
from typing import Literal

import yaml
from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from packages.domain.entities import KNOWN_ENTITIES


class EntityAction(StrEnum):
    REDACT = "redact"
    BLOCK_REQUEST = "block_request"
    TOKENIZE_REQUEST_ONLY = "tokenize_request_only"
    ALLOW = "allow"


class EntityRule(BaseModel):
    model_config = ConfigDict(extra="forbid")

    action: EntityAction
    enabled: bool = True


class CustomRule(BaseModel):
    """Aturan regex kustom tenant. Pola wajib kompatibel google-re2.

    Kompilasi RE2 divalidasi saat detector dibangun; pola tidak valid
    ditolak (fail-closed), tidak pernah jatuh kembali ke modul `re`.
    """

    model_config = ConfigDict(extra="forbid")

    name: str = Field(min_length=1, max_length=64)
    pattern: str = Field(min_length=1, max_length=2000)
    action: EntityAction = EntityAction.REDACT

    @field_validator("name")
    @classmethod
    def _name_charset(cls, value: str) -> str:
        allowed = set("ABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789_")
        if any(ch not in allowed for ch in value):
            raise ValueError("nama custom rule hanya boleh A-Z, 0-9, dan _")
        return value


class StreamGuard(BaseModel):
    model_config = ConfigDict(extra="forbid")

    cancel_upstream_on_leak: bool = True
    fallback_action: Literal["terminate_stream_error_frame"] = (
        "terminate_stream_error_frame"
    )


class Policy(BaseModel):
    model_config = ConfigDict(extra="forbid")

    policy_id: str = Field(min_length=1, max_length=128)
    schema_version: Literal[1] = 1
    mode: Literal["shadow", "enforce"] = "enforce"
    # Hanya fail_closed yang diterima. Nilai lain ditolak saat validasi.
    on_detector_error: Literal["fail_closed"] = "fail_closed"
    require_upstream_zdr: bool = True
    allowed_providers: list[str] = Field(min_length=1)
    max_request_bytes: int = Field(default=1_048_576, ge=1024, le=16_777_216)
    max_stream_buffer_chars: int = Field(default=128, ge=32, le=4096)
    entities: dict[str, EntityRule]
    stream_guard: StreamGuard = Field(default_factory=StreamGuard)
    custom_rules: list[CustomRule] = Field(default_factory=list)

    @model_validator(mode="after")
    def _known_entities(self) -> Policy:
        unknown = set(self.entities) - KNOWN_ENTITIES
        if unknown:
            raise ValueError(f"entitas policy tidak dikenal: {sorted(unknown)}")
        names = [rule.name for rule in self.custom_rules]
        if len(names) != len(set(names)):
            raise ValueError("nama custom rule duplikat")
        return self

    def rule_for(self, entity_type: str) -> EntityRule | None:
        if entity_type.startswith("CUSTOM_"):
            name = entity_type.removeprefix("CUSTOM_")
            for rule in self.custom_rules:
                if rule.name == name:
                    return EntityRule(action=rule.action, enabled=True)
            return None
        return self.entities.get(entity_type)


class PolicyLoadError(Exception):
    """Policy gagal dimuat/divalidasi. Pemanggil wajib fail-closed (503)."""


def load_policy(path: str | Path) -> Policy:
    try:
        raw = Path(path).read_text(encoding="utf-8")
        data = yaml.safe_load(raw)
    except (OSError, yaml.YAMLError) as exc:
        raise PolicyLoadError("policy tidak dapat dibaca") from exc
    if not isinstance(data, dict):
        raise PolicyLoadError("policy bukan mapping YAML")
    try:
        return Policy.model_validate(data)
    except Exception as exc:  # pydantic ValidationError dan turunannya
        raise PolicyLoadError("policy tidak valid") from exc
