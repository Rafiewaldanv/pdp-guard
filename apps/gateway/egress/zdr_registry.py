"""Registri provider dan status Zero Data Retention (ZDR).

Status ZDR tidak pernah diasumsikan. Provider dianggap terverifikasi
hanya jika operator menyatakan PDP_UPSTREAM_ZDR_VERIFIED=true setelah
memastikan persetujuan ZDR/DPA enterprise dengan vendor. Kebijakan
retensi vendor berubah dari waktu ke waktu dan wajib diverifikasi ulang
per tenant sebelum produksi.
"""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True, slots=True)
class ProviderInfo:
    provider_id: str
    hostname: str
    notes: str


PROVIDERS: dict[str, ProviderInfo] = {
    "openai_api": ProviderInfo(
        "openai_api",
        "api.openai.com",
        "Default API dapat menyimpan log abuse monitoring; ZDR butuh persetujuan.",
    ),
    "openai_enterprise_zdr": ProviderInfo(
        "openai_enterprise_zdr",
        "api.openai.com",
        "Hanya sah bila ZDR organisasi sudah disetujui vendor.",
    ),
    "anthropic_api": ProviderInfo(
        "anthropic_api",
        "api.anthropic.com",
        "Retensi bergantung model dan penandaan trust and safety.",
    ),
    "anthropic_efs_zdr": ProviderInfo(
        "anthropic_efs_zdr",
        "api.anthropic.com",
        "Hanya sah bila opsi enterprise yang relevan sudah aktif.",
    ),
    "vertex_ai": ProviderInfo(
        "vertex_ai",
        "aiplatform.googleapis.com",
        "Retensi bergantung fitur grounding yang dipakai.",
    ),
    "vertex_ai_enterprise": ProviderInfo(
        "vertex_ai_enterprise",
        "aiplatform.googleapis.com",
        "Hanya sah bila konfigurasi enterprise/VPC SC sudah aktif.",
    ),
}
