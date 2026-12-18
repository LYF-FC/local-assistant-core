"""Run inside a disposable network-free parser container with synthetic JSON stdin."""

import base64
import json
import sys

sys.path.insert(0, "/opt")
import worker

code, probe, _ = worker.command("probe", output_limit=1024)
assert code == 0 and probe == b"confined\n"
code, memory, _ = worker.command("probe_memory", output_limit=1024)
assert code == 0 and memory == b"bounded\n"
code, _, _ = worker.command("probe_cpu", output_limit=1024)
assert code < 0
try:
    worker.command("probe_output", output_limit=1024)
except worker.BoundedFailure:
    pass
else:
    raise AssertionError("Unbounded parser output was accepted")
code, _, version = worker.command("version", output_limit=1024)
assert code == 0
matches = worker.re.findall(rb"pdftotext version ([0-9.]+)", version)
assert len(matches) == 1
cases = json.loads(sys.stdin.buffer.read(8 * 1024 * 1024))
assert isinstance(cases, list) and 1 <= len(cases) <= 20
for case in cases:
    raw = base64.b64decode(case["original"], validate=True)
    assert len(raw) <= worker.MAX_INPUT
    result = worker.extract(raw, matches[0].decode(), ocr=case.get("mode")=="ocr")
    assert result["status"] == case["status"], (case["name"], result["status"])
    if case["status"] == "ready":
        if case["name"].startswith("large-"):
            # Layout output may carry trailing blanks; the words and their order are what is compared.
            assert [x.rstrip() for x in result["text"].split("\n")] == case["text"].split("\n")
        else:
            assert result["text"] == case["text"]
        assert result["pages"] == case["pages"]
        assert result["page_spans"][-1]["end_line"] == len(result["text"].split("\n"))
print("Synthetic PDF states and actual syscall/CPU/memory/output confinement passed")

started = worker.time.monotonic()
try:
    worker.command("probe_cpu", deadline=started+0.2)
except worker.BoundedFailure:
    assert worker.time.monotonic()-started < 2
else:
    raise AssertionError("Whole-request deadline was ignored")
print("Synthetic image-only OCR, mixed/blank/limit states and request deadline passed")

# Spec 112: the real parser at the selected byte bound, and one byte beyond it. The time is printed so that
# the hosted run records resource evidence rather than an assumption.
try:
    import pdf_fixtures
except ImportError:
    print("Large-original bound not exercised: fixture module not mounted")
else:
    assert worker.MAX_INPUT == 8 * 1024 * 1024
    version = matches[0].decode()
    big = pdf_fixtures.large_pdf(12, worker.MAX_INPUT)
    started = worker.time.monotonic()
    result = worker.extract(big, version)
    elapsed = worker.time.monotonic() - started
    assert result["status"] == "ready" and result["pages"] == 12, result["status"]
    assert len(big) == worker.MAX_INPUT
    print(f"Synthetic 12-page original at the 8 MiB bound extracted in {elapsed:.2f}s")
    over = worker.extract(big + b"0", version)
    assert over["status"] == "invalid" and over["text"] == ""
    print("Synthetic original one byte over the bound was refused before parsing")
