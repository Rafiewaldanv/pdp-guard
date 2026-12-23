"""Kontrak Batch B: OpenAPI stabil, ekspor reporting, entropi."""

from __future__ import annotations

import hashlib
import json

from apps.control_plane.reporting import (
    dpia_bundle,
    dpia_pdf,
    ropa_rows,
    rows_to_csv,
)
from apps.gateway.config import Settings
from apps.gateway.inspection.entropy import looks_like_random_secret
from apps.gateway.main import create_app

# Snapshot paths/methods. v1.2: dua route aset lama (app.css, app.js)
# menjadi satu route wildcard aset dashboard, 29 menjadi 28 path.
# Kontrak API /admin/v1 dan /v1 tidak berubah.
# Hash dari JSON kanonik {path: [methods terurut]}.
OPENAPI_PATHS_SHA256 = (
    "55d4418d36273fda747b8f052fc7ae300803042d423b601f3e06b1a37265591b"
)


def test_openapi_paths_tidak_berubah_setelah_split_router() -> None:
    app = create_app(settings=Settings(env="development", docs_enabled=True))
    spec = app.openapi()
    paths = {path: sorted(methods) for path, methods in
             sorted(spec["paths"].items())}
    digest = hashlib.sha256(
        json.dumps(paths, sort_keys=True).encode()).hexdigest()
    assert len(paths) == 28
    assert digest == OPENAPI_PATHS_SHA256


def test_ekspor_dpia_json_csv_pdf_stdlib() -> None:
    bundle = dpia_bundle(
        {"name": "Tenant Uji"},
        [{"policy_id": "id-standard-v1"}],
        [{"provider": "openai_api", "zdr_verified": False,
          "data_residency": "unknown"}],
        {"total_events": 3},
    )
    assert bundle["document_type"] == "dpia_evidence_bundle"
    assert "bukan jaminan bebas denda" in bundle["notice"]
    csv_text = rows_to_csv(ropa_rows({"name": "Tenant Uji"}, []))
    assert "activity" in csv_text.splitlines()[0]
    pdf = dpia_pdf(bundle)
    assert pdf.startswith(b"%PDF-1.4")
    assert pdf.rstrip().endswith(b"%%EOF")


def test_entropy_jalur_cepat_ascii_setara_semantik() -> None:
    assert looks_like_random_secret("aB3xY9kLmN8pQrStUvWxYz12") is True
    assert looks_like_random_secret("a" * 100 + "1234567890" * 10) is False
    assert looks_like_random_secret("0123456789abcdef" * 3) is False
    assert looks_like_random_secret("pendek") is False
    assert looks_like_random_secret("é" * 30) is False
