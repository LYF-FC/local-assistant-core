"""Generate synthetic parser acceptance cases; pipe only to an isolated test worker."""

import base64
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "backend/tests"))
from pdf_fixtures import large_pdf, large_texts, pdf, scanned_pdf

cases = [
    ("one", pdf(), "ready", "Synthetic invoice 100.00", 1),
    (
        "pages",
        pdf(("Synthetic first", "Second café")),
        "ready",
        "Synthetic first\nSecond café",
        2,
    ),
    ("blank", pdf(("",)), "no_text", "", 1),
    ("mixed", pdf(("Synthetic", "")), "ready", "Synthetic\n", 2),
    ("encrypted", pdf(encrypted=True), "encrypted", "", 0),
    ("invalid", b"%PDF-invalid\n", "invalid", "", 0),
    ("page-limit", pdf(tuple("Synthetic" for _ in range(13))), "resource_limit", "", 0),
    (
        "text-limit",
        pdf(tuple("\n".join(["x" * 80] * 40) for _ in range(11)), compressed=True),
        "resource_limit",
        "",
        0,
    ),
    (
        "output-limit",
        pdf(
            tuple("\n".join(["x" * 100] * 200) for _ in range(10)),
            compressed=True,
            font_size=1,
        ),
        "resource_limit",
        "",
        0,
    ),
]
# Spec 112: a 12-page digital report 12 times the old 128 KiB limit, and one page beyond the page limit.
cases += [
    ("large-digital", large_pdf(12, 1_572_864), "ready", "\n".join(large_texts(12)), 12),
    ("large-page-limit", large_pdf(13, 1_572_864), "resource_limit", "", 0),
]
ocr_text = "Synthetic invoice\nFacture facture\nFactura total\nTOTAL 123.45"
cases += [
    ("ocr-scan", scanned_pdf(), "ready", ocr_text, 1),
    ("ocr-two", scanned_pdf(2), "ready", ocr_text+"\n"+ocr_text, 2),
    ("ocr-mixed", scanned_pdf(2,mixed=True), "ready", ocr_text+"\n", 2),
    ("ocr-blank", scanned_pdf(blank=True), "no_text", "", 1),
    ("ocr-pages", scanned_pdf(3), "resource_limit", "", 0),
    ("ocr-encrypted", pdf(encrypted=True), "encrypted", "", 0),
    ("ocr-invalid", b"%PDF-invalid\n", "invalid", "", 0),
]
print(
    json.dumps(
        [
            {
                "name": name,
                "mode": "ocr" if name.startswith("ocr-") else "text",
                "original": base64.b64encode(raw).decode(),
                "status": status,
                "text": text,
                "pages": pages,
            }
            for name, raw, status, text, pages in cases
        ]
    )
)
