"""Tipe entitas PII/secret dan hasil deteksi.

Finding.text hanya hidup di memori selama satu request. Nilai ini dilarang
ditulis ke log, database, trace, atau pesan error (zero-payload persistence).
"""

from __future__ import annotations

from dataclasses import dataclass
from enum import StrEnum


class EntityType(StrEnum):
    ID_NIK = "ID_NIK"
    ID_NPWP_16 = "ID_NPWP_16"
    ID_NPWP_15 = "ID_NPWP_15"
    ID_PASSPORT = "ID_PASSPORT"
    ID_BPJS_CONTEXT = "ID_BPJS_CONTEXT"
    ID_BANK_ACCOUNT = "ID_BANK_ACCOUNT"
    CREDIT_CARD = "CREDIT_CARD"
    SECRET_HIGH_ENT = "SECRET_HIGH_ENT"
    PHONE_ID = "PHONE_ID"
    EMAIL = "EMAIL"


# Prioritas overlap resolution: makin tinggi makin didahulukan saat span tumpang tindih.
ENTITY_PRIORITY: dict[str, int] = {
    EntityType.SECRET_HIGH_ENT: 100,
    EntityType.ID_NIK: 95,
    EntityType.CREDIT_CARD: 90,
    EntityType.ID_NPWP_16: 90,
    EntityType.ID_NPWP_15: 88,
    EntityType.ID_PASSPORT: 85,
    EntityType.ID_BPJS_CONTEXT: 80,
    EntityType.ID_BANK_ACCOUNT: 75,
    EntityType.PHONE_ID: 60,
    EntityType.EMAIL: 60,
}

# Label placeholder redaksi, mis. [NIK_1].
ENTITY_LABEL: dict[str, str] = {
    EntityType.ID_NIK: "NIK",
    EntityType.ID_NPWP_16: "NPWP",
    EntityType.ID_NPWP_15: "NPWP",
    EntityType.ID_PASSPORT: "PASPOR",
    EntityType.ID_BPJS_CONTEXT: "BPJS",
    EntityType.ID_BANK_ACCOUNT: "REKENING",
    EntityType.CREDIT_CARD: "KARTU",
    EntityType.SECRET_HIGH_ENT: "SECRET",
    EntityType.PHONE_ID: "TELEPON",
    EntityType.EMAIL: "EMAIL",
}

KNOWN_ENTITIES: frozenset[str] = frozenset(e.value for e in EntityType)


@dataclass(frozen=True, slots=True)
class Finding:
    """Satu temuan detektor. `text` tidak boleh pernah dilog atau disimpan."""

    entity_type: str
    start: int
    end: int
    text: str
    priority: int = 50

    @property
    def length(self) -> int:
        return self.end - self.start
