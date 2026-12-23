"""Overlap lookbehind buffer untuk redaksi SSE lintas chunk.

Scanner menahan ekor teks sepanjang holdback sebelum mengemisi, sehingga
entitas yang terpotong di batas chunk mana pun, termasuk pemisah kartu atau
telepon yang terpisah chunk, tetap terdeteksi utuh sebelum satu karakter pun
dari entitas itu keluar ke klien. Entitas beraksi block pada sisi response
membatalkan stream, bukan diredaksi diam-diam, agar kebocoran kritis dari
upstream terlihat sebagai kegagalan.
"""

from __future__ import annotations

from collections import Counter

from apps.gateway.inspection.base import Detector
from apps.gateway.transform import _Transformer
from packages.domain.policy import EntityAction, Policy

# Pola terpanjang realistis: JWT dan secret acak dibatasi detector 512
# karakter, email dan kartu jauh lebih pendek. Holdback minimum 512.
MIN_HOLDBACK_CHARS = 512


class StreamLeakBlocked(Exception):
    """Entitas kritis terdeteksi di stream. Batalkan upstream."""

    def __init__(self, entity_counts: Counter[str]) -> None:
        super().__init__("kebocoran entitas kritis pada stream")
        self.entity_counts = entity_counts


class StreamScanner:
    def __init__(
        self,
        detector: Detector,
        policy: Policy,
        *,
        token_map: dict[str, str] | None = None,
        holdback: int | None = None,
    ) -> None:
        self.detector = detector
        self.policy = policy
        self.holdback = max(
            MIN_HOLDBACK_CHARS,
            holdback if holdback is not None else policy.max_stream_buffer_chars,
        )
        self._buffer = ""
        # Ekor teks yang sudah diemisi, dipertahankan hanya sebagai konteks
        # untuk entitas berbasis kata kunci di awal buffer berikutnya.
        self._context_prefix = ""
        self._transformer = _Transformer(detector, policy, shadow=False)
        self.token_map = token_map or {}
        self.counts: Counter[str] = Counter()
        self.blocked: Counter[str] = Counter()

    def feed(self, chunk: str) -> str:
        """Tambah potongan teks, kembalikan teks aman yang boleh diemisi."""
        if self.policy.mode == "shadow":
            for finding in self.detector.scan(chunk):
                self.counts[finding.entity_type] += 1
            return chunk
        self._buffer += chunk
        if len(self._buffer) <= self.holdback:
            return ""
        safe_len = len(self._buffer) - self.holdback
        return self._emit_up_to(safe_len)

    def flush(self) -> str:
        """Emisi sisa buffer di akhir stream setelah pemindaian penuh."""
        if self.policy.mode == "shadow":
            return ""
        return self._emit_up_to(len(self._buffer), final=True)

    def _scan_with_context(self, text: str):
        combined = self._context_prefix + text
        offset = len(self._context_prefix)
        return [
            finding
            for finding in self.detector.scan(combined)
            if finding.end > offset
        ], offset

    def _emit_up_to(self, safe_len: int, *, final: bool = False) -> str:
        if safe_len <= 0:
            return ""
        findings, offset = self._scan_with_context(self._buffer)
        # Jangan potong di tengah temuan: mundur ke awal temuan itu.
        for finding in findings:
            start = finding.start - offset
            end = finding.end - offset
            if start < safe_len < end:
                safe_len = start
                break
        # Jangan potong token detokenisasi di tengah.
        if not final:
            for token in self.token_map:
                for cut in range(1, len(token)):
                    if self._buffer[:safe_len].endswith(token[:cut]) and (
                        safe_len - cut >= 0
                    ):
                        safe_len = min(safe_len, safe_len - cut)
        if safe_len <= 0:
            return ""
        segment = self._buffer[:safe_len]
        self._buffer = self._buffer[safe_len:]
        result = self._transform_segment(segment)
        self._context_prefix = (self._context_prefix + segment)[-128:]
        return result

    def _transform_segment(self, segment: str) -> str:
        raw_findings, offset = self._scan_with_context(segment)
        findings = []
        for finding in raw_findings:
            if finding.start < offset:
                continue
            findings.append(
                type(finding)(
                    entity_type=finding.entity_type,
                    start=finding.start - offset,
                    end=finding.end - offset,
                    text=finding.text,
                    priority=finding.priority,
                )
            )
        pieces: list[str] = []
        cursor = 0
        for finding in findings:
            rule = self.policy.rule_for(finding.entity_type)
            if rule is None or not rule.enabled or rule.action is EntityAction.ALLOW:
                continue
            self.counts[finding.entity_type] += 1
            if rule.action is EntityAction.BLOCK_REQUEST:
                self.blocked[finding.entity_type] += 1
                raise StreamLeakBlocked(Counter(self.blocked))
            pieces.append(segment[cursor:finding.start])
            pieces.append(
                self._transformer._placeholder(
                    finding.entity_type, finding.text, tokenize=False
                )
            )
            cursor = finding.end
        pieces.append(segment[cursor:])
        text = "".join(pieces)
        # Detokenisasi token request ini. Token yang terpotong di batas
        # emisi tetap aman karena holdback jauh lebih panjang dari token.
        for token, original in self.token_map.items():
            if token in text:
                text = text.replace(token, original)
        return text


def parse_sse_events(raw: str) -> list[str]:
    """Pecah teks SSE menjadi payload data per event."""
    events: list[str] = []
    for block in raw.split("\n\n"):
        data_lines = [
            line.removeprefix("data:").strip()
            for line in block.splitlines()
            if line.startswith("data:")
        ]
        if data_lines:
            events.append("\n".join(data_lines))
    return events
