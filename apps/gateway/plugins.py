"""Antarmuka plugin ContentInspector, adapter NER HTTP, dan OCR/PDF.

NER adalah layanan eksternal nyata yang dikonfigurasi operator lewat
PDP_NER_ENDPOINT_URL. Default mati. Bila aktif tetapi layanan gagal,
timeout, atau circuit breaker terbuka, inspeksi gagal tertutup dan request
ditolak, bukan diloloskan tanpa inspeksi. Tidak ada NER palsu di sini.

Kontrak layanan NER: POST {"text": "..."} mengembalikan
{"findings": [{"entity_type": "PERSON", "start": 0, "end": 4}]}.
Nilai teks temuan diambil dari teks asli berdasarkan span, tidak dipercaya
dari respons layanan.
"""

from __future__ import annotations

import time
from collections import Counter
from typing import Protocol

import httpx

from apps.gateway.inspection.base import DetectorError
from packages.domain.entities import Finding


class ContentInspector(Protocol):
    async def inspect(self, text: str) -> list[Finding]:
        """Kembalikan temuan tambahan untuk teks ini."""
        ...


class NerHttpInspector:
    """Adapter HTTP ke sidecar NER Bahasa Indonesia milik operator."""

    def __init__(
        self,
        endpoint_url: str,
        *,
        timeout_seconds: float = 2.0,
        client: httpx.AsyncClient | None = None,
        failure_threshold: int = 5,
        cooldown_seconds: float = 30.0,
    ) -> None:
        self.endpoint_url = endpoint_url
        self.timeout_seconds = timeout_seconds
        self.client = client
        self.failure_threshold = failure_threshold
        self.cooldown_seconds = cooldown_seconds
        self._failures = 0
        self._opened_at = 0.0

    @property
    def circuit_open(self) -> bool:
        return (
            self._failures >= self.failure_threshold
            and time.monotonic() - self._opened_at < self.cooldown_seconds
        )

    async def inspect(self, text: str) -> list[Finding]:
        if self.circuit_open:
            raise DetectorError("circuit breaker NER terbuka")
        client = self.client or httpx.AsyncClient(
            timeout=self.timeout_seconds, trust_env=False
        )
        try:
            response = await client.post(
                self.endpoint_url, json={"text": text},
                timeout=self.timeout_seconds,
            )
            response.raise_for_status()
            payload = response.json()
        except Exception as exc:
            self._failures += 1
            self._opened_at = time.monotonic()
            raise DetectorError("layanan NER tidak tersedia") from exc
        finally:
            if self.client is None:
                await client.aclose()
        self._failures = 0
        findings: list[Finding] = []
        for item in payload.get("findings", []):
            try:
                start = int(item["start"])
                end = int(item["end"])
                entity = str(item["entity_type"])[:64]
            except (KeyError, TypeError, ValueError) as exc:
                raise DetectorError("respons NER tidak valid") from exc
            if not (0 <= start < end <= len(text)):
                raise DetectorError("span NER di luar teks")
            findings.append(
                Finding(
                    entity_type=f"NER_{entity}",
                    start=start,
                    end=end,
                    text=text[start:end],
                    priority=65,
                )
            )
        return findings


class OcrInspector:
    """Adapter OCR/PDF opsional. Gagal tertutup bila tool tidak tersedia.

    Membutuhkan pytesseract dan binary tesseract di mesin operator, atau
    pdftotext untuk PDF. Bila PDP_OCR_ENABLED=true tetapi tool absen,
    inspect_bytes melempar DetectorError agar request ditolak.
    """

    def __init__(self, enabled: bool = False) -> None:
        self.enabled = enabled

    async def inspect_bytes(
        self, content: bytes, content_type: str
    ) -> tuple[str, Counter[str]]:
        if not self.enabled:
            raise DetectorError("plugin OCR tidak diaktifkan")
        text = self._extract_text(content, content_type)
        return text, Counter()

    def _extract_text(self, content: bytes, content_type: str) -> str:
        if content_type == "application/pdf":
            # Ekstraktor PDF adalah dependensi di luar stack PRD dan
            # menunggu persetujuan operator. Gagal tertutup, bukan
            # diam-diam memakai library baru.
            raise DetectorError(
                "ekstraktor PDF menunggu persetujuan dependensi operator"
            )
        if content_type.startswith("image/"):
            try:
                import io

                import pytesseract
                from PIL import Image
            except ImportError as exc:
                raise DetectorError(
                    "OCR tidak terpasang di mesin operator"
                ) from exc
            try:
                return str(
                    pytesseract.image_to_string(
                        Image.open(io.BytesIO(content))
                    )
                )
            except Exception as exc:
                raise DetectorError("OCR gagal memproses gambar") from exc
        raise DetectorError("tipe konten plugin tidak didukung")
