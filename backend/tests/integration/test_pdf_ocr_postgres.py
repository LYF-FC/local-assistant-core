"""OCR metadata uses the existing restricted source/version/recovery seals."""

import pytest
from sqlalchemy import text
from test_documents import call
from test_pdf_ingestion import pdf_upload
from test_pdf_ocr import ocr_call, ocr_lifecycle, receipt
from work_migration_helpers import assert_downgrade_refused

from app import pdf_ingestion

pytestmark = pytest.mark.integration


def test_ocr_restricted_lifecycle(scenario, monkeypatch):
    client, h, _, _, _ = scenario
    monkeypatch.setattr(pdf_ingestion, "exchange", receipt)
    ocr_lifecycle(client, h)


def test_ocr_provenance_blocks_downgrade_and_three_page_receipts(scenario, monkeypatch):
    client, h, _, admin, _ = scenario
    monkeypatch.setattr(pdf_ingestion, "exchange", receipt)
    row = ocr_call(client, h, pdf_upload(client, h).json()).json()
    assert row["extraction"]["engine"] == "poppler-tesseract-v1"

    def valid(engine="poppler-tesseract-v1", pages=3, extra=""):
        return text(
            "SELECT public.butler_pdf_extraction_valid(jsonb_build_object("
            f"'engine','{engine}','version','25.03.0','status','no_text','pages',{pages},"
            f"'page_spans','[]'::jsonb,'empty_pages','[]'::jsonb{extra}),'')"
        )

    with admin() as db:
        # The synchronous two-page bound holds for an unmarked OCR receipt, and only the background mark lifts it.
        assert db.scalar(valid()) is False
        assert db.scalar(valid(pages=2)) is True
        assert db.scalar(valid(extra=",'mode','background'")) is True
        assert db.scalar(valid(pages=13, extra=",'mode','background'")) is False
        assert db.scalar(valid(extra=",'mode','other'")) is False
        assert db.scalar(valid(extra=",'mode',1")) is False
        assert db.scalar(valid(extra=",'unknown','x'")) is False
        assert db.scalar(valid("poppler-text-v1", 1, ",'mode','background'")) is False
    assert_downgrade_refused("0024_pdf_ingestion", "0025_pdf_ocr", "OCR provenance evidence exists")
    assert call(client, h, row, "forget").status_code == 200
