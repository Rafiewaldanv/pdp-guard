"""Emit audit metadata hash-chained, antrean async, dan persistensi DB.

Rantai hash dihitung per tenant. Baris log JSON hanya memuat field metadata
allowlist. Bila DATABASE_URL terpasang, record ditulis asinkron ke tabel
audit_events lewat antrean terbatas. Antrean penuh pada mode strict membuat
gateway menolak request baru sebelum diteruskan ke upstream (backpressure).
"""

from __future__ import annotations

import asyncio
import json
import logging
import secrets
import threading
import uuid
from collections import Counter
from datetime import UTC, datetime
from typing import Any

from packages.crypto.hash_chain import GENESIS_HASH, compute_record_hash, verify_chain
from packages.domain.audit import AuditRecord

logger = logging.getLogger("pdp_guard.audit")


class AuditBackpressure(Exception):
    """Antrean audit penuh. Pemanggil wajib menolak request (fail-closed)."""


class AuditChain:
    def __init__(
        self,
        signing_key: bytes,
        *,
        engine: Any = None,
        queue_max: int = 1000,
        strict_backpressure: bool = True,
    ) -> None:
        # Kunci ephemeral bila operator belum memasang kunci tetap.
        # Rantai tetap dapat diverifikasi selama proses hidup. Untuk
        # persistensi DB yang dapat diverifikasi lintas restart, operator
        # wajib memasang PDP_AUDIT_SIGNING_KEY tetap.
        self.signing_key = signing_key or secrets.token_bytes(32)
        self.records: list[AuditRecord] = []
        self._prev_by_tenant: dict[str, str] = {}
        self._lock = threading.Lock()
        self.engine = engine
        self.strict_backpressure = strict_backpressure
        self.queue: asyncio.Queue[AuditRecord] = asyncio.Queue(
            maxsize=max(1, queue_max)
        )
        self._worker_task: asyncio.Task[None] | None = None
        self.persist_errors = 0

    @property
    def queue_full(self) -> bool:
        return self.engine is not None and self.queue.full()

    def check_capacity(self) -> None:
        if self.strict_backpressure and self.queue_full:
            raise AuditBackpressure("antrean audit penuh")

    def emit(
        self,
        *,
        tenant_id: str,
        request_id: str,
        key_prefix: str,
        policy_id: str,
        action: str,
        provider: str,
        zdr_flag: bool,
        entity_counts: Counter[str],
        latency_ms: int,
        status_code: int,
        key_id: str | None = None,
        tokens_in: int = 0,
        tokens_out: int = 0,
        persist: bool = True,
    ) -> AuditRecord:
        with self._lock:
            prev_hash = self._prev_by_tenant.get(tenant_id, GENESIS_HASH)
            draft = AuditRecord(
                tenant_id=tenant_id,
                occurred_at=datetime.now(UTC),
                request_id=request_id,
                key_prefix=key_prefix,
                key_id=key_id,
                policy_id=policy_id,
                action=action,  # type: ignore[arg-type]
                provider=provider,
                zdr_flag=zdr_flag,
                entity_counts=dict(entity_counts),
                latency_ms=latency_ms,
                tokens_in=tokens_in,
                tokens_out=tokens_out,
                status_code=status_code,
                prev_hash=prev_hash,
                record_hash="",
            )
            record_hash = compute_record_hash(
                self.signing_key, prev_hash, draft.metadata_dict()
            )
            record = draft.model_copy(update={"record_hash": record_hash})
            self.records.append(record)
            self._prev_by_tenant[tenant_id] = record_hash
        if self.engine is not None and persist:
            try:
                self.queue.put_nowait(record)
            except asyncio.QueueFull:
                self.persist_errors += 1
                if self.strict_backpressure:
                    raise AuditBackpressure("antrean audit penuh") from None
        # Log hanya field metadata allowlist. Nol isi prompt/response/PII.
        logger.info(
            json.dumps(
                {
                    "event": "audit",
                    "request_id": request_id,
                    "policy_id": policy_id,
                    "action": action,
                    "provider": provider,
                    "zdr_flag": zdr_flag,
                    "entity_counts": dict(entity_counts),
                    "latency_ms": latency_ms,
                    "status_code": status_code,
                },
                sort_keys=True,
            )
        )
        return record

    def verify_memory_chain(self, tenant_id: str) -> bool:
        rows = [
            (r.prev_hash, r.record_hash, r.metadata_dict())
            for r in self.records
            if r.tenant_id == tenant_id
        ]
        return verify_chain(self.signing_key, rows)

    async def start_worker(self) -> None:
        if self.engine is None or self._worker_task is not None:
            return
        self._worker_task = asyncio.create_task(self._worker())

    async def stop_worker(self) -> None:
        if self._worker_task is not None:
            self._worker_task.cancel()
            try:
                await self._worker_task
            except asyncio.CancelledError:
                pass
            self._worker_task = None

    async def drain(self) -> None:
        """Tunggu antrean kosong. Dipakai tes dan shutdown rapi."""
        if self.engine is not None:
            await self.queue.join()

    async def _worker(self) -> None:
        while True:
            record = await self.queue.get()
            try:
                await self._persist(record)
            except Exception:
                # Kegagalan persistensi dicatat sebagai hitungan metadata
                # saja. Mode strict menolak request berikutnya lewat
                # antrean yang tidak kunjung kosong dan health ready.
                self.persist_errors += 1
                logger.info(
                    json.dumps(
                        {"event": "audit_persist_error",
                         "request_id": record.request_id},
                        sort_keys=True,
                    )
                )
            finally:
                self.queue.task_done()

    async def _persist(self, record: AuditRecord) -> None:
        """Tulis audit dengan rantai dihitung di dalam transaksi DB.

        Advisory lock per tenant plus baris audit_chain_heads FOR UPDATE
        memastikan dua replika tidak membuat fork rantai: prev_hash selalu
        dibaca dari head database, bukan dari memori proses. chain_seq
        memberi urutan total untuk verifikasi.
        """
        from sqlalchemy import text

        from packages.db.session import tenant_session

        tenant_uuid = uuid.UUID(record.tenant_id)
        async with tenant_session(self.engine, tenant_uuid) as session:
            await session.execute(
                text("SELECT pg_advisory_xact_lock(hashtext(:tid))"),
                {"tid": record.tenant_id},
            )
            await session.execute(
                text(
                    "INSERT INTO audit_chain_heads "
                    "(tenant_id, last_hash, next_seq) "
                    "VALUES (:tid, :genesis, 1) "
                    "ON CONFLICT (tenant_id) DO NOTHING"
                ),
                {"tid": record.tenant_id, "genesis": GENESIS_HASH},
            )
            head = (
                await session.execute(
                    text(
                        "SELECT last_hash, next_seq FROM audit_chain_heads "
                        "WHERE tenant_id = :tid FOR UPDATE"
                    ),
                    {"tid": record.tenant_id},
                )
            ).mappings().first()
            prev_hash = str(head["last_hash"]) if head else GENESIS_HASH
            chain_seq = int(head["next_seq"]) if head else 1
            record.prev_hash = prev_hash
            record.record_hash = compute_record_hash(
                self.signing_key, prev_hash, record.metadata_dict())
            await session.execute(
                text(
                    "INSERT INTO audit_events (id, tenant_id, occurred_at, "
                    "request_id, key_id, key_prefix, policy_version, action, "
                    "provider, zdr_flag, entity_counts_json, latency_ms, "
                    "tokens_in, tokens_out, status_code, prev_hash, "
                    "record_hash, chain_seq) "
                    "VALUES (:id, :tenant_id, :occurred_at, :request_id, "
                    ":key_id, :key_prefix, :policy_version, :action, :provider, "
                    ":zdr_flag, CAST(:entity_counts AS jsonb), :latency_ms, "
                    ":tokens_in, :tokens_out, :status_code, :prev_hash, "
                    ":record_hash, :chain_seq)"
                ),
                {
                    "id": str(uuid.uuid4()),
                    "tenant_id": record.tenant_id,
                    "occurred_at": record.occurred_at,
                    "request_id": record.request_id,
                    "key_id": record.key_id,
                    "key_prefix": record.key_prefix,
                    "policy_version": record.policy_id,
                    "action": record.action,
                    "provider": record.provider,
                    "zdr_flag": record.zdr_flag,
                    "entity_counts": json.dumps(record.entity_counts),
                    "latency_ms": record.latency_ms,
                    "tokens_in": record.tokens_in,
                    "tokens_out": record.tokens_out,
                    "status_code": record.status_code,
                    "prev_hash": record.prev_hash,
                    "record_hash": record.record_hash,
                    "chain_seq": chain_seq,
                },
            )
            await session.execute(
                text(
                    "UPDATE audit_chain_heads SET last_hash = :hash, "
                    "next_seq = :next_seq, updated_at = now() "
                    "WHERE tenant_id = :tid"
                ),
                {"hash": record.record_hash, "next_seq": chain_seq + 1,
                 "tid": record.tenant_id},
            )
