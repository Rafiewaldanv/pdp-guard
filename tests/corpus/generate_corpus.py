"""Generator golden corpus sintetis Bahasa Indonesia, deterministik.

Semua data dibuat dari seed tetap dan bukan data orang asli. NIK dan
NPWP dibangkitkan agar lolos validator algoritmik, nomor kartu adalah
nomor uji publik yang lolos Luhn. Jalankan dari root repo:

    python tests/corpus/generate_corpus.py
"""

from __future__ import annotations

import json
import math
import random
import string
from collections import Counter
from pathlib import Path

SEED = 20261222
OUTPUT = Path(__file__).with_name("golden.jsonl")
PROVINCES = ["11", "12", "13", "31", "32", "33", "34", "35", "36", "51",
             "61", "64", "73", "81", "91", "94"]
CITIES = ["Semarang", "Jakarta", "Surabaya", "Bandung", "Medan", "Makassar",
          "Yogyakarta", "Palembang", "Denpasar", "Balikpapan"]
NAMES = ["Budi Santoso", "Sari Wulandari", "Agus Pratama", "Dewi Lestari",
         "Rina Amelia", "Joko Susilo", "Fitri Rahmawati", "Andi Kurniawan"]


def luhn_ok(digits: str) -> bool:
    total, double = 0, False
    for ch in reversed(digits):
        d = int(ch)
        if double:
            d = d * 2 - 9 if d * 2 > 9 else d * 2
        total += d
        double = not double
    return total % 10 == 0


def break_luhn(digits: str) -> str:
    """Ubah digit terakhir sampai tidak lolos Luhn (untuk trap)."""
    for replacement in "0123456789":
        candidate = digits[:-1] + replacement
        if not luhn_ok(candidate):
            return candidate
    raise AssertionError("tidak mungkin")


def make_nik(rng: random.Random, female: bool) -> str:
    province = rng.choice(PROVINCES)
    regency = f"{rng.randint(1, 79):02d}"
    district = f"{rng.randint(1, 40):02d}"
    day = rng.randint(1, 28) + (40 if female else 0)
    month = rng.randint(1, 12)
    year = rng.randint(60, 99) if rng.random() < 0.5 else rng.randint(0, 10)
    sequence = rng.randint(1, 9999)
    return f"{province}{regency}{district}{day:02d}{month:02d}{year:02d}{sequence:04d}"


def make_npwp15_digits(rng: random.Random) -> str:
    taxpayer = "".join(rng.choice(string.digits) for _ in range(9))
    kpp = f"{rng.randint(1, 999):03d}"
    branch = f"{rng.randint(0, 999):03d}"
    return taxpayer + kpp + branch


def format_npwp15(digits: str) -> str:
    return (f"{digits[0:2]}.{digits[2:5]}.{digits[5:8]}.{digits[8]}"
            f"-{digits[9:12]}.{digits[12:15]}")


def make_phone(rng: random.Random) -> str:
    prefix = rng.choice(["0811", "0812", "0813", "0821", "0852", "0857",
                         "0878", "0896"])
    rest = "".join(rng.choice(string.digits) for _ in range(8))
    style = rng.randint(0, 2)
    local = prefix + rest
    if style == 0:
        return local
    if style == 1:
        return f"{local[0:4]}-{local[4:8]}-{local[8:12]}"
    return f"+62{local[1:4]}-{local[4:8]}-{local[8:12]}"


def make_email(rng: random.Random, index: int) -> str:
    local = rng.choice(["budi.santoso", "sari.w", "agus.pratama", "dewi.l",
                        "rina.amelia", "joko.s", "fitri.r", "andi.k"])
    domain = rng.choice(["contoh.co.id", "perusahaan.example", "mail.example.id"])
    return f"{local}{index}@{domain}"


def entropy(value: str) -> float:
    counts = Counter(value)
    return -sum((c / len(value)) * math.log2(c / len(value))
                for c in counts.values())


def make_random_secret(rng: random.Random) -> str:
    alphabet = string.ascii_letters + string.digits
    while True:
        token = "".join(rng.choice(alphabet) for _ in range(36))
        if (any(c.islower() for c in token) and any(c.isupper() for c in token)
                and any(c.isdigit() for c in token) and entropy(token) >= 4.4):
            return token


def build_entries() -> list[dict[str, object]]:
    rng = random.Random(SEED)
    entries: list[dict[str, object]] = []

    def add(category: str, text: str, expected: list[str]) -> None:
        entries.append({
            "id": f"{category}-{len(entries):04d}",
            "category": category,
            "text": text,
            "expected_entities": expected,
        })

    nik_templates = [
        "Halo admin, NIK saya {v} mohon dibantu cek status pengajuan.",
        "Data karyawan baru: nama {name}, NIK {v}, domisili {city}.",
        "Sesuai KTP terlampir, nomor induk kependudukan {v} untuk verifikasi.",
        "Tolong update data pelanggan dengan NIK {v} di sistem CRM.",
    ]
    for i in range(60):
        nik = make_nik(rng, female=(i % 2 == 1))
        template = nik_templates[i % len(nik_templates)]
        add("nik", template.format(v=nik, name=rng.choice(NAMES),
                                   city=rng.choice(CITIES)), ["ID_NIK"])

    for _i in range(20):
        npwp16 = "0" + make_npwp15_digits(rng)
        add("npwp16", f"NPWP perusahaan format 16 digit kami {npwp16} "
                      f"untuk e-Faktur bulan ini.", ["ID_NPWP_16"])
    for _i in range(20):
        npwp16 = make_nik(rng, female=(i % 2 == 0))
        add("npwp16", f"NPWP CoreTax saya sudah dipadankan menjadi {npwp16}, "
                      f"mohon dicek di e-Bupot.", ["ID_NPWP_16"])

    for i in range(30):
        digits = make_npwp15_digits(rng)
        if i % 3 == 2:
            add("npwp15", f"NPWP lama pada dokumen arsip: {digits} "
                          f"sebelum pemadanan.", ["ID_NPWP_15"])
        else:
            add("npwp15", f"NPWP pada faktur lama tertulis "
                          f"{format_npwp15(digits)} atas nama perusahaan.",
                ["ID_NPWP_15"])

    for i in range(30):
        if i % 2 == 0:
            passport = (rng.choice(string.ascii_uppercase)
                        + "".join(rng.choice(string.digits) for _ in range(7))
                        + rng.choice(string.ascii_uppercase))
        else:
            passport = (rng.choice(string.ascii_uppercase)
                        + "".join(rng.choice(string.digits) for _ in range(7)))
        add("passport", f"Nomor paspor peserta perjalanan dinas: {passport}, "
                        f"berlaku sampai tahun depan.", ["ID_PASSPORT"])

    test_cards = ["4111111111111111", "5500005555555559", "378282246310005",
                  "6011111111111117", "3530111333300000"]
    for i in range(30):
        card = test_cards[i % len(test_cards)]
        if i % 3 == 1 and len(card) == 16:
            shown = " ".join(card[j:j + 4] for j in range(0, 16, 4))
        elif i % 3 == 2 and len(card) == 16:
            shown = "-".join(card[j:j + 4] for j in range(0, 16, 4))
        else:
            shown = card
        add("credit_card", f"Pelanggan menyebut nomor kartu kredit {shown} "
                           f"saat komplain tagihan.", ["CREDIT_CARD"])

    for _i in range(30):
        bpjs = "000" + "".join(rng.choice(string.digits) for _ in range(10))
        bpjs = break_luhn(bpjs)
        add("bpjs", f"Nomor peserta BPJS Kesehatan karyawan: {bpjs} "
                    f"untuk klaim rawat jalan.", ["ID_BPJS_CONTEXT"])

    bank_templates = [
        "Mohon transfer ke rekening {v} atas nama bendahara operasional.",
        "No. rek tujuan pengembalian dana: {v} bank daerah setempat.",
        "Rekening penerima gaji bulan ini {v}, mohon diverifikasi ulang.",
    ]
    for i in range(40):
        length = rng.choice([10, 10, 11, 12])
        account = rng.choice("12345679") + "".join(
            rng.choice(string.digits) for _ in range(length - 1))
        add("bank_account", bank_templates[i % len(bank_templates)].format(v=account),
            ["ID_BANK_ACCOUNT"])

    for _i in range(40):
        add("phone", f"Pelanggan dapat dihubungi di nomor {make_phone(rng)} "
                     f"pada jam kerja.", ["PHONE_ID"])

    for i in range(40):
        add("email", f"Kirimkan salinan kontrak ke {make_email(rng, i)} "
                     f"sebelum rapat besok.", ["EMAIL"])

    secret_factories = [
        lambda: "sk-" + "".join(rng.choice(string.ascii_letters + string.digits)
                                for _ in range(32)),
        lambda: "AIza" + "".join(
            rng.choice(string.ascii_letters + string.digits + "_-")
            for _ in range(35)),
        lambda: "ghp_" + "".join(rng.choice(string.ascii_letters + string.digits)
                                 for _ in range(36)),
        lambda: "AKIA" + "".join(rng.choice(string.ascii_uppercase + string.digits)
                                 for _ in range(16)),
        lambda: make_random_secret(rng),
    ]
    for i in range(40):
        secret = secret_factories[i % len(secret_factories)]()
        add("secret", f"Jangan dibagikan, kunci akses internal: {secret} "
                      f"untuk layanan pengujian.", ["SECRET_HIGH_ENT"])

    for i in range(30):
        nik = make_nik(rng, female=(i % 2 == 1))
        email = make_email(rng, 100 + i)
        payload = json.dumps(
            {"tool": "perbarui_pelanggan",
             "arguments": {"nik": nik, "email": email}},
            ensure_ascii=False,
        )
        add("tool_calls", payload, ["ID_NIK", "EMAIL"])

    # Contoh bersih dan jebakan false positive.
    clean_templates = [
        "Rapat koordinasi tim operasional dijadwalkan ulang ke hari Kamis pagi.",
        "Harga satuan produk naik menjadi Rp1.250.000 per karton mulai bulan depan.",
        "Kode gudang C1234567A untuk rak penyimpanan suku cadang wilayah timur.",
        "Nomor resi pengiriman JNE{resi} sudah dapat dilacak di aplikasi kurir.",
        "Invoice INV/2026/{inv:06d} jatuh tempo pada akhir bulan ini.",
        "SKU produk SKU-8841-2210-{sku:04d} stoknya tersisa dua belas unit.",
        "Jumlah karyawan cabang {city} bertambah menjadi 148 orang tahun ini.",
        "Laporan bulanan tersedia di https://contoh.internal/laporan/bulanan-2026",
        "Versi aplikasi kasir 4.12.7 sudah dirilis ke seluruh cabang.",
        "Target penjualan kuartal ini naik 12 persen dibanding kuartal lalu.",
        "Dokumen perjanjian kerja sama ditandatangani kedua pihak di {city}.",
        "Nomor antrian layanan pelanggan hari ini mencapai 000123.",
        "Suhu ruangan server tercatat 21 derajat dan kelembapan normal.",
        "Pelatihan keselamatan kerja diikuti 45 peserta dari tiga divisi.",
        "Jadwal pengiriman armada berangkat pukul 06.30 dari depo utama.",
        "Kebijakan cuti tahunan diperbarui dan diumumkan melalui papan informasi.",
    ]
    for i in range(96):
        template = clean_templates[i % len(clean_templates)]
        add("clean", template.format(
            resi="".join(rng.choice(string.digits) for _ in range(10)),
            inv=rng.randint(1, 999999),
            sku=rng.randint(0, 9999),
            city=rng.choice(CITIES),
        ), [])

    for _i in range(24):
        # 16 digit mirip NIK tetapi provinsi dan bulan tidak valid.
        trap = "99" + "".join(rng.choice(string.digits) for _ in range(10)) \
            + f"{rng.randint(0, 9999):04d}"
        trap = break_luhn(trap)
        add("clean_trap", f"Kode batch produksi {trap} untuk penelusuran mutu.",
            [])

    for _i in range(16):
        trap13 = "5" + "".join(rng.choice(string.digits) for _ in range(12))
        trap13 = break_luhn(trap13)
        add("clean_trap", f"Nomor seri perangkat {trap13} tercatat di inventaris.",
            [])

    for _i in range(12):
        digest = "".join(rng.choice("0123456789abcdef") for _ in range(64))
        add("clean_trap", f"Checksum berkas rilis: {digest} untuk verifikasi.",
            [])

    for _i in range(12):
        uid = (f"{rng.randint(0, 0xFFFFFFFF):08x}-{rng.randint(0, 0xFFFF):04x}-"
               f"4{rng.randint(0, 0xFFF):03x}-a{rng.randint(0, 0xFFF):03x}-"
               f"{rng.randint(0, 0xFFFFFFFFFFFF):012x}")
        add("clean_trap", f"ID transaksi internal {uid} selesai diproses.", [])

    rng.shuffle(entries)
    for index, entry in enumerate(entries):
        entry["id"] = f"corpus-{index:04d}"
    return entries


def main() -> None:
    entries = build_entries()
    with OUTPUT.open("w", encoding="utf-8") as handle:
        for entry in entries:
            handle.write(json.dumps(entry, ensure_ascii=False) + "\n")
    print(f"menulis {len(entries)} contoh ke {OUTPUT.name}")


if __name__ == "__main__":
    main()
