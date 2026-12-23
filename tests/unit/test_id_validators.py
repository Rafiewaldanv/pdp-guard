"""Validator entitas Indonesia dan perilaku konteks detector."""

from __future__ import annotations

import pytest

from apps.gateway.inspection.base import DetectorError
from apps.gateway.inspection.entropy import looks_like_random_secret, shannon_entropy
from apps.gateway.inspection.id_validators import (
    is_valid_nik,
    is_valid_npwp15_digits,
    is_valid_npwp16,
    luhn_valid,
)
from apps.gateway.inspection.re2_engine import Re2Detector
from packages.domain.policy import CustomRule
from tests.conftest import VALID_NIK, VALID_NIK_FEMALE

detector = Re2Detector()


def types(text: str) -> list[str]:
    return [finding.entity_type for finding in detector.scan(text)]


def test_nik_valid_laki_laki_dan_perempuan_plus40() -> None:
    assert is_valid_nik(VALID_NIK)
    assert is_valid_nik(VALID_NIK_FEMALE)
    assert types(f"NIK {VALID_NIK_FEMALE}") == ["ID_NIK"]


@pytest.mark.parametrize(
    "nik",
    [
        "9971011705900001",  # provinsi tidak resmi
        "3171011713900001",  # bulan 13
        "3171013002900001",  # 30 Februari tidak ada
        "3171017205900001",  # tanggal perempuan 72 melebihi 71
        "3171011705900000",  # nomor urut 0000
        "317101170590001",   # 15 digit
    ],
)
def test_nik_invalid_ditolak(nik: str) -> None:
    assert not is_valid_nik(nik)


def test_nik_29_februari_tahun_kabisat() -> None:
    assert is_valid_nik("3171012902920001")


def test_npwp16_dan_15() -> None:
    assert is_valid_npwp16("0123456789012345")
    assert is_valid_npwp15_digits("012345678901234")
    assert not is_valid_npwp15_digits("012345678000234")  # KPP 000
    assert types("NPWP format baru 0123456789012345 untuk CoreTax") == [
        "ID_NPWP_16"
    ]
    assert types("NPWP lama 01.234.567.8-901.234 pada arsip") == ["ID_NPWP_15"]
    assert types(f"NPWP CoreTax saya {VALID_NIK}") == ["ID_NPWP_16"]


def test_paspor_wajib_konteks() -> None:
    assert types("Nomor paspor C1234567A untuk perjalanan dinas") == [
        "ID_PASSPORT"
    ]
    assert types("Nomor paspor lama A1234567 masih tersimpan") == ["ID_PASSPORT"]
    assert types("Kode gudang C1234567A untuk rak timur") == []


def test_kartu_kredit_luhn() -> None:
    assert luhn_valid("4111111111111111")
    assert not luhn_valid("4111111111111112")
    assert types("kartu kredit 4111 1111 1111 1111") == ["CREDIT_CARD"]
    assert types("nomor seri 4111111111111112") == []


def test_bpjs_dan_rekening_wajib_konteks() -> None:
    assert types("BPJS Kesehatan nomor peserta 0001234567890") == [
        "ID_BPJS_CONTEXT"
    ]
    assert types("nomor seri perangkat 0001234567890") == []
    assert types("transfer ke rekening 1234567890") == ["ID_BANK_ACCOUNT"]
    assert types("nomor tiket 1234567890") == []


def test_telepon_dan_email() -> None:
    assert types("hubungi 0812-3456-7890 besok") == ["PHONE_ID"]
    assert types("hubungi +62 812-3456-7890 besok") == ["PHONE_ID"]
    assert types("kirim ke budi.santoso@contoh.co.id") == ["EMAIL"]


def test_secret_prefix_dan_entropi() -> None:
    assert types("kunci sk-abcdefghijklmnopqrstuvwxyz012345") == [
        "SECRET_HIGH_ENT"
    ]
    assert types("token Xk9mQ2vLp7Rt4Zw8Nb3Hs6Yd1Fg5Jc") == ["SECRET_HIGH_ENT"]
    assert shannon_entropy("aaaaaaaa") == 0.0
    assert not looks_like_random_secret("0123456789abcdef" * 4)  # hash hex


def test_custom_rule_re2_valid_dan_invalid() -> None:
    custom = Re2Detector(
        custom_rules=[CustomRule(name="KODE_INTERNAL", pattern=r"INT-[0-9]{6}")]
    )
    assert [f.entity_type for f in custom.scan("kode INT-123456")] == [
        "CUSTOM_KODE_INTERNAL"
    ]
    with pytest.raises(DetectorError):
        Re2Detector(
            custom_rules=[CustomRule(name="RUSAK", pattern=r"(?=abc)def")]
        )
