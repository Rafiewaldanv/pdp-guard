"""Model audit record: metadata saja, nol isi teks prompt/response."""

from __future__ import annotations

from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field


class AuditRecord(BaseModel):
    """Satu baris audit hash-chained.

    Sengaja tidak ada kolom teks bebas untuk isi pesan. `entity_counts`
    hanya berisi jumlah temuan per tipe entitas.
    """

    model_config = ConfigDict(extra="forbid")

    tenant_id: str
    occurred_at: datetime
    request_id: str
    key_prefix: str
    key_id: str | None = None
    policy_id: str
    action: Literal[
        "forwarded", "blocked", "rejected", "upstream_error", "shadow_forwarded"
    ]
    provider: str
    zdr_flag: bool
    entity_counts: dict[str, int] = Field(default_factory=dict)
    latency_ms: int = Field(ge=0)
    tokens_in: int = Field(default=0, ge=0)
    tokens_out: int = Field(default=0, ge=0)
    status_code: int
    prev_hash: str
    record_hash: str

    def metadata_dict(self) -> dict[str, object]:
        """Dict kanonik untuk hash-chain, tanpa field hash itu sendiri."""
        data = self.model_dump(mode="json", exclude={"prev_hash", "record_hash"})
        return data
