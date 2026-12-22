"""Write the synthetic copy-restricted PDF for the Spec 119 browser harness.

    python3 -I make_fixture.py <repository root> <output file>

The bytes come from `backend/tests/pdf_fixtures.pdf(encrypted=True)`: the same synthetic fixture that
`scripts/pdf-worker-cases.py` feeds the real PDF worker, which reports it as `encrypted`. It holds no real record.
The browser case checks the worker's answer from the real upload response, so a fixture the worker did not
report as `encrypted` fails the case instead of passing quietly.
"""

import sys
from pathlib import Path

root, target = Path(sys.argv[1]).resolve(), Path(sys.argv[2])
sys.path.insert(0, str(root / "backend" / "tests"))
from pdf_fixtures import pdf

raw = pdf(encrypted=True)
if not raw.startswith(b"%PDF-") or b"/Encrypt" not in raw:
    raise SystemExit("fixture is not a copy-restricted PDF")
target.write_bytes(raw)
