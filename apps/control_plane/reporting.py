"""Ekspor bukti DPIA, ROPA, dan insiden. Semua draft teknis metadata saja."""

from __future__ import annotations

import csv
import io
from typing import Any

DRAFT_NOTICE = (
    "Draft teknis untuk ditinjau PPDP dan penasihat hukum. Dokumen ini "
    "bukan penilaian kepatuhan hukum dan bukan jaminan bebas denda."
)


def dpia_bundle(
    tenant: dict[str, Any],
    policies: list[dict[str, Any]],
    upstreams: list[dict[str, Any]],
    audit_summary: dict[str, Any],
) -> dict[str, Any]:
    return {
        "document_type": "dpia_evidence_bundle",
        "notice": DRAFT_NOTICE,
        "tenant": tenant,
        "processing": {
            "purpose": (
                "Redaksi data pribadi sebelum request diteruskan ke "
                "penyedia LLM dan pencatatan audit metadata."
            ),
            "data_categories": [
                "NIK", "NPWP", "paspor", "BPJS", "rekening", "kartu",
                "telepon", "email", "secret",
            ],
            "retention": (
                "Isi prompt dan response tidak disimpan. Audit metadata "
                "disimpan sesuai kebijakan retensi operator."
            ),
            "safeguards": [
                "zero-payload persistence",
                "fail-closed detector",
                "google-re2 anti-ReDoS",
                "SSRF allowlist egress",
                "ZDR registry check",
                "audit hash-chained metadata saja",
                "PostgreSQL RLS multi-tenant",
            ],
        },
        "policies": policies,
        "upstream_transfers": upstreams,
        "audit_summary": audit_summary,
    }


def ropa_rows(
    tenant: dict[str, Any], upstreams: list[dict[str, Any]]
) -> list[dict[str, Any]]:
    rows = []
    for upstream in upstreams or [{"provider": "belum dikonfigurasi"}]:
        rows.append(
            {
                "tenant": tenant.get("name", ""),
                "activity": "AI privacy gateway redaction proxy",
                "purpose": "Minimisasi data pribadi sebelum transfer ke LLM",
                "data_categories": "PII terstruktur Indonesia dan secret",
                "recipients": upstream.get("provider", ""),
                "transfer_country": upstream.get("data_residency", "unknown"),
                "zdr_verified": upstream.get("zdr_verified", False),
                "retention": "Audit metadata saja, tanpa isi prompt",
                "safeguards": "Redaksi, fail-closed, RLS, hash-chain audit",
            }
        )
    return rows


def rows_to_csv(rows: list[dict[str, Any]]) -> str:
    if not rows:
        return ""
    output = io.StringIO()
    writer = csv.DictWriter(output, fieldnames=list(rows[0].keys()))
    writer.writeheader()
    writer.writerows(rows)
    return output.getvalue()


def _pdf_escape(text: str) -> str:
    return text.replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)")


def dpia_pdf(bundle: dict[str, Any]) -> bytes:
    """PDF ringkas generator stdlib. Isi metadata saja.

    Sengaja tanpa library PDF eksternal agar permukaan dependensi kecil.
    """
    lines = [
        "PDP-Guard DPIA Evidence Bundle",
        "",
        DRAFT_NOTICE,
        "",
        f"Tenant: {bundle['tenant'].get('name', '')}",
        f"Tujuan: {bundle['processing']['purpose']}",
        "Kategori data: " + ", ".join(bundle["processing"]["data_categories"]),
        f"Retensi: {bundle['processing']['retention']}",
        "Pengamanan:",
    ]
    lines.extend(f"- {item}" for item in bundle["processing"]["safeguards"])
    lines.append("")
    lines.append("Transfer upstream:")
    for upstream in bundle["upstream_transfers"]:
        lines.append(
            f"- {upstream.get('provider', '')} "
            f"zdr_verified={upstream.get('zdr_verified', False)} "
            f"residency={upstream.get('data_residency', 'unknown')}"
        )
    lines.append("")
    lines.append(f"Ringkasan audit: {bundle['audit_summary']}")
    wrapped: list[str] = []
    for line in lines:
        while len(line) > 105:
            wrapped.append(line[:105])
            line = line[105:]
        wrapped.append(line)
    content_lines = ["BT /F1 10 Tf 42 800 Td 14 TL"]
    for line in wrapped[:52]:
        content_lines.append(f"({_pdf_escape(line)}) Tj T*")
    content_lines.append("ET")
    stream = "\n".join(content_lines).encode("latin-1", "replace")
    objects = [
        b"<< /Type /Catalog /Pages 2 0 R >>",
        b"<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
        b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 595 842] "
        b"/Contents 4 0 R /Resources << /Font << /F1 5 0 R >> >> >>",
        b"<< /Length " + str(len(stream)).encode() + b" >>\nstream\n"
        + stream + b"\nendstream",
        b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>",
    ]
    output = bytearray(b"%PDF-1.4\n")
    offsets = []
    for index, obj in enumerate(objects, start=1):
        offsets.append(len(output))
        output.extend(f"{index} 0 obj\n".encode())
        output.extend(obj)
        output.extend(b"\nendobj\n")
    xref = len(output)
    output.extend(f"xref\n0 {len(objects) + 1}\n".encode())
    output.extend(b"0000000000 65535 f \n")
    for offset in offsets:
        output.extend(f"{offset:010d} 00000 n \n".encode())
    output.extend(
        f"trailer\n<< /Size {len(objects) + 1} /Root 1 0 R >>\n"
        f"startxref\n{xref}\n%%EOF\n".encode()
    )
    return bytes(output)


def incident_bundle(
    incident: dict[str, Any], audit_summary: dict[str, Any]
) -> dict[str, Any]:
    return {
        "document_type": "incident_export_bundle",
        "notice": DRAFT_NOTICE,
        "incident": incident,
        "audit_summary": audit_summary,
        "notification_framework": {
            "deadline": "3 x 24 jam sejak kegagalan diketahui",
            "recipients": ["subjek data terdampak", "Lembaga PDP"],
            "draft_sections": [
                "kronologi kejadian",
                "kategori dan perkiraan jumlah data terdampak",
                "provider upstream terdampak",
                "langkah penanggulangan",
                "kontak PPDP",
            ],
        },
    }
