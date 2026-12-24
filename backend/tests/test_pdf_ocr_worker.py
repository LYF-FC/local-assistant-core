"""Worker fault checks without launching unconfined native binaries."""

import importlib.util
import json
import struct
from pathlib import Path
from types import SimpleNamespace

import pytest

spec = importlib.util.spec_from_file_location(
    "pdf_worker_under_test", Path(__file__).resolve().parents[2] / "pdf-worker/worker.py"
)
worker = importlib.util.module_from_spec(spec)
spec.loader.exec_module(worker)


@pytest.mark.parametrize("fault", ["none", "oversized", "malformed", "deadline"])
def test_ocr_raster_bounds_and_single_whole_request_deadline(monkeypatch, fault):
    deadlines = []

    def command(mode, original=b"", output_limit=worker.MAX_OUTPUT, *, deadline=None):
        deadlines.append(deadline)
        if mode == "info":
            return 0, b"Pages: 2\nEncrypted: no\n", b""
        if mode.startswith("render"):
            if fault == "deadline":
                raise worker.BoundedFailure("resource_limit")
            return (
                0,
                b"P5\n1601 1\n255\nx"
                if fault == "oversized"
                else b"bad"
                if fault == "malformed"
                else b"P5\n1 1\n255\nx",
                b"",
            )
        assert mode == "ocr"
        return 0, b"Synthetic\n", b""

    monkeypatch.setattr(worker, "command", command)
    row = worker.extract(b"%PDF-synthetic", "25.03.0", ocr=True)
    assert row["engine"] == "poppler-tesseract-v1"
    assert len(set(deadlines)) == 1 and deadlines[0] is not None
    assert row["status"] == ("ready" if fault == "none" else "resource_limit")
    if fault == "none":
        assert row["text"] == "Synthetic\nSynthetic" and len(row["page_spans"]) == 2
    else:
        assert row["text"] == "" and row["page_spans"] == []


class Connection:
    """A framed request held in memory; the handler only reads, writes and sets a timeout."""

    def __init__(self, body):
        self.incoming, self.sent = struct.pack("!I", len(body)) + body, b""

    def settimeout(self, seconds):
        assert seconds == 20

    def recv(self, size):
        data, self.incoming = self.incoming[:size], self.incoming[size:]
        return data

    def sendall(self, data):
        self.sent += data


@pytest.mark.parametrize("background", [False, True])
@pytest.mark.parametrize("prefix", [b"", b"OCR1", b"OCR2"])
def test_each_reader_serves_only_its_own_lane(monkeypatch, background, prefix):
    """Spec 124: a long background job can never reach the reader that uploads wait for."""
    seen = []

    def extract(original, version, **options):
        seen.append((original, options))
        return {"status": "ready"}

    monkeypatch.setattr(worker, "extract", extract)
    connection = Connection(prefix + b"%PDF-synthetic")
    server = SimpleNamespace(parser_version="synthetic", background=background)
    worker.Handler(connection, None, server)
    if (prefix == b"OCR2") is not background:
        assert seen == [] and connection.sent == b""  # the API reads this as an unavailable reader
        return
    ((original, options),) = seen
    assert original == b"%PDF-synthetic" and options["ocr"] is (prefix != b"")
    assert ("ocr_pages" in options) is background
    assert json.loads(connection.sent[4:]) == {"status": "ready"}


@pytest.mark.parametrize("arguments", [["--other"], ["--background", "x"], [""]])
def test_an_unknown_lane_is_refused_before_anything_starts(arguments):
    with pytest.raises(SystemExit, match="Unknown reader lane"):
        worker.main(arguments)


def test_the_background_stack_gives_ocr_its_own_reader_and_socket():
    import yaml

    infra = Path(__file__).resolve().parents[2] / "infra/core"
    stack = yaml.safe_load((infra / "ocr-background.override.yml").read_text())
    base = yaml.safe_load((infra / "pdf-ingestion.override.yml").read_text())
    reader, interactive = stack["services"]["pdf_ocr_worker"], base["services"]["pdf_worker"]
    assert reader["command"][-1] == "--background" and "command" not in interactive
    assert reader["volumes"] == ["pdf_ocr_socket:/run/butler-pdf"]
    assert stack["services"]["ocr_worker"]["volumes"] == ["pdf_ocr_socket:/run/butler-pdf:ro"]
    assert "volumes" not in stack["services"]["api"]
    assert list(stack["services"]["ocr_worker"]["depends_on"]) == ["role_setup", "pdf_ocr_worker"]
    # Same confinement as the interactive reader; only the lane, the volume and the profile differ.
    for key in ("network_mode", "read_only", "cap_drop", "security_opt", "pids_limit", "mem_limit"):
        assert reader[key] == interactive[key], key
