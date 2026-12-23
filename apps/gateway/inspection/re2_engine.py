"""Mesin deteksi PII Indonesia dan secret berbasis google-re2.

Semua pemindaian teks user memakai RE2 (DFA linear-time, bebas ReDoS).
Modul `re` Python dilarang di jalur ini dan dijaga oleh tes audit grep
serta aturan banned-api ruff. Custom rule tenant yang tidak kompatibel
RE2 ditolak saat konstruksi, tidak pernah jatuh kembali ke `re`.
"""

from __future__ import annotations

import re2

from apps.gateway.inspection.base import DetectorError
from apps.gateway.inspection.entropy import looks_like_random_secret
from apps.gateway.inspection.id_validators import (
    is_valid_nik,
    is_valid_npwp15_digits,
    is_valid_npwp16,
    luhn_valid,
)
from packages.domain.entities import ENTITY_PRIORITY, EntityType, Finding
from packages.domain.policy import CustomRule

_CONTEXT_WINDOW = 40

# Digit full-width U+FF10..U+FF19 dipetakan 1-ke-1 ke ASCII sehingga
# span finding tetap menunjuk posisi yang sama pada teks asli.
_FULLWIDTH_DIGITS = {0xFF10 + i: ord("0") + i for i in range(10)}

_NPWP_KEYWORDS = ("npwp", "coretax", "e-faktur", "efaktur", "e-bupot", "ebupot",
                  "wajib pajak")
_PASSPORT_KEYWORDS = ("paspor", "passport")
_BPJS_KEYWORDS = ("bpjs", "jkn", "kartu indonesia sehat", "no peserta",
                  "nomor peserta", "no. peserta")
_BANK_KEYWORDS = ("rekening", "norek", "no rek", "no. rek", "rek.", "transfer ke",
                  "bank ", " bca", " bri", " mandiri", " bni", " bsi", " cimb",
                  "danamon", "permata")
_CARD_KEYWORDS = ("kartu kredit", "kartu debit", "credit card", "no kartu",
                  "nomor kartu")


def _compile(pattern: str) -> re2.Pattern[str]:
    return re2.compile(pattern)


class Re2Detector:
    """Detector deterministik: regex RE2 + validator + konteks + entropi."""

    def __init__(self, custom_rules: list[CustomRule] | None = None) -> None:
        self._digits16 = _compile(r"\b[0-9]{16}\b")
        self._digits15 = _compile(r"\b[0-9]{15}\b")
        self._digits13 = _compile(r"\b[0-9]{13}\b")
        self._digits_bank = _compile(r"\b[0-9]{10,16}\b")
        self._npwp15_formatted = _compile(
            r"\b[0-9]{2}\.[0-9]{3}\.[0-9]{3}\.[0-9]-[0-9]{3}\.[0-9]{3}\b"
        )
        self._passport_new = _compile(r"\b[A-Za-z][0-9]{7}[A-Za-z]\b")
        self._passport_old = _compile(r"\b[A-Za-z][0-9]{6,7}\b")
        self._card_contiguous = _compile(r"\b[0-9]{13,19}\b")
        self._card_grouped = _compile(
            r"\b[0-9]{4}[ -][0-9]{4}[ -][0-9]{4}[ -][0-9]{1,7}\b"
            r"|\b[0-9]{4}[ -][0-9]{6}[ -][0-9]{4,5}\b"
        )
        self._phone = _compile(
            r"(?:\+62|62|0)8[0-9]{8,11}"
            r"|(?:\+62|0)[ .-]?8[0-9]{2}(?:[ .-][0-9]{3,4}){2}"
        )
        self._email = _compile(
            r"[A-Za-z0-9._%+\-]+@[A-Za-z0-9.\-]+\.[A-Za-z]{2,}"
        )
        # Satu pola gabungan: satu kali scan untuk semua prefix secret.
        self._secret_pattern = _compile(
            r"-----BEGIN (?:RSA |EC |OPENSSH |PGP )?PRIVATE KEY-----"
            r"|\bsk-proj-[A-Za-z0-9_\-]{16,}"
            r"|\bsk-ant-[A-Za-z0-9_\-]{16,}"
            r"|\bsk_pdp_live_[A-Za-z0-9_]{16,}"
            r"|\bsk-[A-Za-z0-9]{20,}"
            r"|\bAIza[0-9A-Za-z_\-]{20,}"
            r"|\bgh[pousr]_[A-Za-z0-9]{20,}"
            r"|\bgithub_pat_[A-Za-z0-9_]{20,}"
            r"|\bAKIA[0-9A-Z]{16}\b"
            r"|\bxox[baprs]-[A-Za-z0-9\-]{10,}"
            r"|\beyJ[A-Za-z0-9_\-]{8,}\.[A-Za-z0-9_\-]{8,}"
            r"\.[A-Za-z0-9_\-]{8,}"
        )
        self._keyword_patterns: dict[tuple[str, ...], re2.Pattern[str]] = {
            keywords: _compile(
                "|".join(re2.escape(keyword) for keyword in keywords)
            )
            for keywords in (
                _NPWP_KEYWORDS, _PASSPORT_KEYWORDS, _BPJS_KEYWORDS,
                _BANK_KEYWORDS, _CARD_KEYWORDS,
            )
        }
        self._entropy_token = _compile(r"[A-Za-z0-9][A-Za-z0-9_\-+/=]{23,}")
        # Rangkaian digit terpisah spasi/strip/titik, mis. NIK yang
        # ditulis 3171 0117 0590 0001. Klasifikasi memakai validator
        # dan konteks yang sama dengan bentuk polos.
        self._separated_digits = _compile(
            r"\b[0-9]{2,6}(?:[ .-][0-9]{2,6}){2,5}\b"
        )
        self._custom: list[tuple[str, re2.Pattern[str]]] = []
        for rule in custom_rules or []:
            try:
                compiled = re2.compile(rule.pattern)
            except Exception as exc:
                raise DetectorError(
                    f"custom rule {rule.name} tidak kompatibel RE2"
                ) from exc
            self._custom.append((f"CUSTOM_{rule.name}", compiled))

    # -- helper ---------------------------------------------------------
    def _present_keywords(
        self, lower_text: str, keywords: tuple[str, ...]
    ) -> tuple[str, ...]:
        """Kembalikan kata kunci hanya bila salah satunya ada di teks.

        Satu scan RE2 per kelompok konteks. Tanpa ini, puluhan ribu
        kandidat angka pada payload adversarial masing-masing
        memeriksa belasan kata kunci pada jendelanya.
        """
        if self._keyword_patterns[keywords].search(lower_text):
            return keywords
        return ()

    @staticmethod
    def _has_context(
        lower_text: str, start: int, end: int, keywords: tuple[str, ...]
    ) -> bool:
        if not keywords:
            return False
        window = lower_text[max(0, start - _CONTEXT_WINDOW): end + _CONTEXT_WINDOW]
        return any(keyword in window for keyword in keywords)

    @staticmethod
    def _finding(entity: str, start: int, end: int, text: str) -> Finding:
        return Finding(
            entity_type=entity,
            start=start,
            end=end,
            text=text[start:end],
            priority=ENTITY_PRIORITY.get(entity, 70),
        )

    # -- scan utama -----------------------------------------------------
    def scan(self, text: str) -> list[Finding]:
        try:
            return self._scan(text)
        except DetectorError:
            raise
        except Exception as exc:  # jangan bocorkan isi teks ke pesan error
            raise DetectorError("detector gagal memindai") from exc

    def _scan(self, original: str) -> list[Finding]:
        if not original:
            return []
        # Normalisasi full-width mempertahankan panjang string.
        text = original.translate(_FULLWIDTH_DIGITS)
        lower = text.lower()
        npwp_kw = self._present_keywords(lower, _NPWP_KEYWORDS)
        passport_kw = self._present_keywords(lower, _PASSPORT_KEYWORDS)
        bpjs_kw = self._present_keywords(lower, _BPJS_KEYWORDS)
        bank_kw = self._present_keywords(lower, _BANK_KEYWORDS)
        card_kw = self._present_keywords(lower, _CARD_KEYWORDS)
        findings: list[Finding] = []
        add = findings.append

        # Secret berpola prefix dan private key.
        for match in self._secret_pattern.finditer(text):
            add(self._finding(
                EntityType.SECRET_HIGH_ENT, match.start(), match.end(), text
            ))

        # Angka 16 digit: bedakan NIK vs NPWP16 vs rekening via konteks.
        for match in self._digits16.finditer(text):
            value = match.group()
            start, end = match.span()
            if self._has_context(lower, start, end, npwp_kw) and (
                is_valid_npwp16(value)
            ):
                add(self._finding(EntityType.ID_NPWP_16, start, end, text))
            elif is_valid_nik(value):
                add(self._finding(EntityType.ID_NIK, start, end, text))
            elif value.startswith("0") and is_valid_npwp16(value):
                add(self._finding(EntityType.ID_NPWP_16, start, end, text))

        # NPWP 15 digit legacy berformat titik/strip. Prefilter eksak:
        # pola wajib memuat titik dan strip.
        for match in (self._npwp15_formatted.finditer(text)
                      if "." in text and "-" in text else ()):
            digits = "".join(ch for ch in match.group() if ch.isdigit())
            if is_valid_npwp15_digits(digits):
                add(self._finding(
                EntityType.ID_NPWP_15, match.start(), match.end(), text
            ))

        # NPWP 15 digit polos hanya dengan konteks kata kunci.
        for match in (self._digits15.finditer(text) if npwp_kw else ()):
            start, end = match.span()
            if is_valid_npwp15_digits(match.group()) and self._has_context(
                lower, start, end, npwp_kw
            ):
                add(self._finding(EntityType.ID_NPWP_15, start, end, text))

        # Paspor RI wajib konteks agar kode invoice tidak ikut termakan.
        for pattern in ((self._passport_new, self._passport_old)
                        if passport_kw else ()):
            for match in pattern.finditer(text):
                start, end = match.span()
                if self._has_context(lower, start, end, passport_kw):
                    add(self._finding(EntityType.ID_PASSPORT, start, end, text))

        # BPJS 13 digit wajib konteks (tidak ada checksum publik yang aman).
        for match in (self._digits13.finditer(text) if bpjs_kw else ()):
            start, end = match.span()
            if self._has_context(lower, start, end, bpjs_kw):
                add(self._finding(EntityType.ID_BPJS_CONTEXT, start, end, text))

        # Kartu kredit/debit: Luhn wajib, konteks BPJS/rekening mengalahkan.
        card_patterns = [self._card_contiguous]
        if " " in text or "-" in text:  # pola grouped wajib pemisah
            card_patterns.append(self._card_grouped)
        for pattern in card_patterns:
            for match in pattern.finditer(text):
                start, end = match.span()
                digits = "".join(ch for ch in match.group() if ch.isdigit())
                if digits[0] not in "3456" or len(set(digits)) == 1:
                    continue
                if not luhn_valid(digits):
                    continue
                if self._has_context(lower, start, end, bpjs_kw):
                    continue
                if self._has_context(lower, start, end, npwp_kw) and not (
                    self._has_context(lower, start, end, card_kw)
                ):
                    continue
                if self._has_context(lower, start, end, bank_kw) and not (
                    self._has_context(lower, start, end, card_kw)
                ):
                    continue
                add(self._finding(EntityType.CREDIT_CARD, start, end, text))

        # Nomor rekening: konteks wajib, panjang wajar antar bank.
        for match in (self._digits_bank.finditer(text) if bank_kw else ()):
            start, end = match.span()
            value = match.group()
            if value.startswith("08") and len(value) <= 13:
                continue  # lebih mungkin nomor telepon
            if self._has_context(lower, start, end, bank_kw):
                add(self._finding(EntityType.ID_BANK_ACCOUNT, start, end, text))

        # Telepon Indonesia.
        for match in self._phone.finditer(text):
            start, end = match.span()
            if start > 0 and (text[start - 1].isdigit() or text[start - 1] == "+"):
                continue
            if end < len(text) and text[end].isdigit():
                continue
            digits = "".join(ch for ch in match.group() if ch.isdigit())
            local = "0" + digits[2:] if digits.startswith("62") else digits
            if 10 <= len(local) <= 13:
                add(self._finding(EntityType.PHONE_ID, start, end, text))

        # Email. Prefilter eksak: pola wajib memuat "@".
        for match in (self._email.finditer(text) if "@" in text else ()):
            start, end = match.span()
            if start > 0 and (text[start - 1].isalnum() or text[start - 1] == "@"):
                continue
            add(self._finding(EntityType.EMAIL, start, end, text))

        # Secret acak berentropi tinggi tanpa pola prefix.
        for match in self._entropy_token.finditer(text):
            if looks_like_random_secret(match.group()):
                add(
                    self._finding(
                        EntityType.SECRET_HIGH_ENT, match.start(), match.end(), text
                    )
                )

        # Digit terpisah pemisah: NIK/NPWP16, BPJS, dan rekening yang
        # ditulis berkelompok. Prefilter eksak butuh pemisah.
        if " " in text or "-" in text or "." in text:
            for match in self._separated_digits.finditer(text):
                start, end = match.span()
                digits = "".join(
                    ch for ch in match.group() if "0" <= ch <= "9")
                if len(digits) == 16:
                    if self._has_context(lower, start, end, npwp_kw) and (
                        is_valid_npwp16(digits)
                    ):
                        add(self._finding(
                            EntityType.ID_NPWP_16, start, end, text))
                    elif is_valid_nik(digits):
                        add(self._finding(
                            EntityType.ID_NIK, start, end, text))
                    elif digits.startswith("0") and is_valid_npwp16(digits):
                        add(self._finding(
                            EntityType.ID_NPWP_16, start, end, text))
                elif len(digits) == 13 and self._has_context(
                        lower, start, end, bpjs_kw):
                    add(self._finding(
                        EntityType.ID_BPJS_CONTEXT, start, end, text))
                elif 10 <= len(digits) <= 16 and self._has_context(
                        lower, start, end, bank_kw) and not (
                        digits.startswith("08") and len(digits) <= 13):
                    add(self._finding(
                        EntityType.ID_BANK_ACCOUNT, start, end, text))

        # Custom rule tenant (sudah divalidasi RE2 saat konstruksi).
        for entity, pattern in self._custom:
            for match in pattern.finditer(text):
                if match.end() > match.start():
                    add(self._finding(entity, match.start(), match.end(), text))

        return _resolve_overlaps(findings)


def _resolve_overlaps(findings: list[Finding]) -> list[Finding]:
    """Overlap resolution deterministik: prioritas, lalu span terpanjang."""
    ordered = sorted(
        findings, key=lambda f: (-f.priority, -f.length, f.start, f.entity_type)
    )
    accepted: list[Finding] = []
    for candidate in ordered:
        if any(
            candidate.start < kept.end and kept.start < candidate.end
            for kept in accepted
        ):
            continue
        accepted.append(candidate)
    return sorted(accepted, key=lambda f: (f.start, f.end))
