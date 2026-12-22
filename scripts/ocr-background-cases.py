"""Synthetic scans for the isolated background OCR candidate (spec 120, provisional number).

Prints JSON: a list of {name, original (base64), bytes, expected_upload_status, expected_background_status}.
Pipe it only to an isolated test stack. Every page is the same synthetic image-only rendering used by the
synchronous OCR tests; nothing here is a real record.
"""

import base64
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "backend/tests"))
from pdf_fixtures import pdf, scanned_pdf

CASES = [
    # name, original, status after upload (native text), status after the background job
    ("scan-1", scanned_pdf(1), "no_text", "ready"),
    ("scan-2", scanned_pdf(2), "no_text", "ready"),
    ("scan-3", scanned_pdf(3), "no_text", "ready"),
    ("scan-12", scanned_pdf(12), "no_text", "ready"),
    # Over the cap: refused at upload already (native text is capped at twelve pages) and by the job.
    ("scan-13", scanned_pdf(13), "resource_limit", "resource_limit"),
    ("encrypted", pdf(encrypted=True), "encrypted", "encrypted"),
]
print(
    json.dumps(
        [
            {
                "name": name,
                "original": base64.b64encode(original).decode("ascii"),
                "bytes": len(original),
                "expected_upload_status": upload,
                "expected_background_status": background,
            }
            for name, original, upload, background in CASES
        ]
    )
)
