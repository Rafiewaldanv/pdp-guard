"""Port (interface) detector. Adapter Fase 1 adalah Re2Detector."""

from __future__ import annotations

from typing import Protocol

from packages.domain.entities import Finding


class DetectorError(Exception):
    """Detector gagal. Pemanggil wajib fail-closed (HTTP 503)."""


class Detector(Protocol):
    def scan(self, text: str) -> list[Finding]:
        """Kembalikan temuan terurut posisi, tanpa overlap."""
        ...
