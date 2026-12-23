"""Validator algoritmik entitas Indonesia. Murni fungsi, tanpa regex."""

from __future__ import annotations

import calendar

# Kode provinsi resmi Kemendagri (termasuk provinsi Papua baru 91-96).
PROVINCE_CODES: frozenset[str] = frozenset(
    {
        "11", "12", "13", "14", "15", "16", "17", "18", "19", "21",
        "31", "32", "33", "34", "35", "36",
        "51", "52", "53",
        "61", "62", "63", "64", "65",
        "71", "72", "73", "74", "75", "76",
        "81", "82",
        "91", "92", "93", "94", "95", "96",
    }
)  # fmt: skip


def _all_digits(value: str) -> bool:
    return bool(value) and all("0" <= ch <= "9" for ch in value)


def is_valid_nik(value: str) -> bool:
    """NIK 16 digit: PP RR SS DDMMYY NNNN.

    Digit 7-8 adalah tanggal lahir; perempuan ditambah 40 (41-71).
    Tanggal harus valid secara kalender (termasuk 29 Februari).
    """
    if len(value) != 16 or not _all_digits(value):
        return False
    if value[0:2] not in PROVINCE_CODES:
        return False
    if value[2:4] == "00" or value[4:6] == "00":  # kabupaten/kota dan kecamatan
        return False
    day_raw = int(value[6:8])
    month = int(value[8:10])
    year_two = int(value[10:12])
    if 41 <= day_raw <= 71:
        day = day_raw - 40
    elif 1 <= day_raw <= 31:
        day = day_raw
    else:
        return False
    if not 1 <= month <= 12:
        return False
    # Tahun dua digit ambigu abad; cukup salah satu abad membuat tanggal valid.
    valid_day = any(
        day <= calendar.monthrange(century + year_two, month)[1]
        for century in (1900, 2000)
    )
    if not valid_day:
        return False
    if value[12:16] == "0000":  # nomor urut tidak pernah 0000
        return False
    return True


def is_valid_npwp16(value: str) -> bool:
    """NPWP format 16 digit era CoreTax.

    Bentuk yang diterima: 0 + 15 digit NPWP lama (WNA/badan), atau
    16 digit hasil pemadanan NIK (WNI). Pembedaan dari NIK murni
    dilakukan detector memakai konteks kata kunci.
    """
    if len(value) != 16 or not _all_digits(value):
        return False
    if len(set(value)) == 1:
        return False
    if value.startswith("0"):
        return is_valid_npwp15_digits(value[1:])
    return True


def is_valid_npwp15_digits(value: str) -> bool:
    """NPWP lama 15 digit polos: 9 digit wajib pajak + 3 KPP + 3 cabang."""
    if len(value) != 15 or not _all_digits(value):
        return False
    if len(set(value)) == 1:
        return False
    if value[9:12] == "000":  # kode KPP tidak pernah 000
        return False
    return True


def luhn_valid(digits: str) -> bool:
    if not 13 <= len(digits) <= 19 or not _all_digits(digits):
        return False
    total = 0
    double = False
    for ch in reversed(digits):
        d = ord(ch) - 48
        if double:
            d *= 2
            if d > 9:
                d -= 9
        total += d
        double = not double
    return total % 10 == 0
