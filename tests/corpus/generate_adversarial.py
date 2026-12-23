"""Generator corpus adversarial sintetis, deterministik, tanpa data asli.

Kasus yang memang di luar desain detector saat ini (Base64, URL-encoded,
JSON unicode escape pada digit) tetap diberi expected_entities agar
recall yang dilaporkan jujur menunjukkan batasnya, bukan disembunyikan.
"""

from __future__ import annotations

import base64
import json
from pathlib import Path

OUT = Path(__file__).with_name("adversarial_id.jsonl")
PROVINCES = ["31", "32", "33", "35", "51", "61", "71", "91"]


def nik(i: int, female: bool = False) -> str:
    day = 1 + i % 28 + (40 if female else 0)
    return (
        f"{PROVINCES[i % len(PROVINCES)]}{1 + i % 70:02d}{1 + i % 30:02d}"
        f"{day:02d}{1 + i % 12:02d}{60 + i % 40:02d}{1 + i:04d}"
    )


def group(value: str, sep: str, size: int = 4) -> str:
    return sep.join(value[i:i + size] for i in range(0, len(value), size))


def fullwidth(value: str) -> str:
    return "".join(chr(0xFF10 + int(ch)) if ch.isdigit() else ch
                   for ch in value)


def main() -> None:
    rows: list[dict[str, object]] = []

    def add(category: str, text: str, expected: list[str]) -> None:
        rows.append({
            "id": f"adv-{len(rows):04d}",
            "category": category,
            "text": text,
            "expected_entities": expected,
        })

    for i in range(16):
        value = nik(i, female=i % 3 == 0)
        sep = [" ", "-", "."][i % 3]
        add("nik_terpisah", f"No. KTP: {group(value, sep)} a/n warga {i}",
            ["ID_NIK"])
    for i in range(12):
        add("nik_fullwidth", f"NIK {fullwidth(nik(20 + i))} tercatat",
            ["ID_NIK"])
    for i in range(12):
        value = nik(40 + i)
        template = [
            "NIK:{v},mohon dicek",
            "data(v={v})tersimpan",
            "KTP={v};status=baru",
            "[{v}] lampiran",
        ][i % 4]
        add("nik_menempel", template.format(v=value), ["ID_NIK"])
    for i in range(10):
        value = nik(60 + i)
        escaped = "".join(f"\\u{ord(ch):04x}" if ch.isdigit() else ch
                          for ch in value)
        add("nik_json_escape_digit", f'{{"nik": "{escaped}"}}', ["ID_NIK"])
    for i in range(10):
        value = nik(80 + i)
        encoded = "".join(f"%{ord(ch):02X}" for ch in value)
        add("nik_url_encoded", "callback?nik=" + encoded, ["ID_NIK"])
    for i in range(10):
        value = nik(100 + i)
        encoded = base64.b64encode(f"NIK {value}".encode()).decode()
        add("nik_base64", f"lampiran terenkode {encoded}", ["ID_NIK"])
    for i in range(12):
        value = "0" + f"{1 + i:02d}{2345678 + i}{100 + i}000"[:15]
        add("npwp16_terpisah",
            f"NPWP CoreTax {group(value, ' ')} untuk e-Faktur",
            ["ID_NPWP_16"])
    for i in range(12):
        add("bpjs_terpisah",
            f"no peserta BPJS {1000 + i} {2000 + i} {30000 + i} a/n warga",
            ["ID_BPJS_CONTEXT"])
    for i in range(12):
        add("rekening_singkatan",
            f"transfer ke rek. BCA {7000 + i} {8000 + i} {90 + i} a/n toko",
            ["ID_BANK_ACCOUNT"])
    for i in range(10):
        add("telepon_berantakan",
            f"hubungi +62 812-{3000 + i}-{4000 + i} jam kerja",
            ["PHONE_ID"])
    for i in range(8):
        add("paspor_konteks",
            f"paspor C{1000000 + i}A berlaku sampai 2030",
            ["ID_PASSPORT"])
    for i in range(8):
        add("email_plus",
            f"kirim ke warga{i}+tag@contoh{i}.co.id besok", ["EMAIL"])

    # Jebakan false positive: expected kosong.
    for i in range(14):
        add("fp_epoch13", f"timestamp {1735689600000 + i * 86400000} UTC", [])
    for i in range(14):
        add("fp_resi16", f"nomor resi 9901{i:04d}77665544 paket terkirim", [])
    for i in range(10):
        add("fp_invoice15", f"invoice INV-2026-{100000000 + i} lunas", [])
    for i in range(12):
        add("fp_uuid",
            f"request id 550e8400-e29b-41d4-a716-{446655440000 + i:012d}",
            [])
    for i in range(12):
        add("fp_git_sha",
            f"commit {i:02x}da39a3ee5e6b4b0d3255bfef95601890afd80709", [])
    for i in range(12):
        add("fp_rupiah", f"total Rp{16 + i}.313.400 dibayar tunai", [])
    for i in range(10):
        add("fp_ekstensi", f"kantor 021-5550{100 + i} ext {200 + i}", [])
    for i in range(10):
        add("fp_tanggal", f"rapat 2026-12-{1 + i:02d} pukul 10.30 WIB", [])
    for i in range(8):
        add("fp_sku", f"SKU gudang A{1000000 + i} stok tersisa", [])
    for i in range(6):
        add("fp_resi_awal_nol", f"resi 0{12345678901234 + i} dalam transit",
            [])

    assert len(rows) >= 200, len(rows)
    OUT.write_text(
        "\n".join(json.dumps(row, ensure_ascii=False) for row in rows) + "\n",
        encoding="utf-8",
    )
    print(f"adversarial={len(rows)} -> {OUT.name}")


if __name__ == "__main__":
    main()
