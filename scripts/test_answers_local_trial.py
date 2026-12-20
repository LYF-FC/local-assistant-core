"""Logic tests for scripts/answers-local-trial.py with a fake API; no network, model, Docker or data.

They prove the driver judges a recording correctly (exact quotation, expected document, denials, no
leak); they say nothing about the real stack, which only an actual run can show.
"""

import contextlib
import importlib.util
import io
import json
import os
import tempfile
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
spec = importlib.util.spec_from_file_location("trial", HERE / "answers-local-trial.py")
trial = importlib.util.module_from_spec(spec)
spec.loader.exec_module(trial)


class FakeApi:
    """Answers like the route would for the synthetic corpus; `fault` bends one behaviour."""

    fault = None

    def __init__(self, origin, ca):
        self.slug = None

    def login(self, slug, password):
        self.slug = slug

    def call(self, path, body, timeout=20):
        if self.fault == "timeout" and path == trial.ROUTE and self.slug != trial.PEER and body["language"] == "fr":
            raise TimeoutError("timed out")
        if path == "/api/v1/documents/query":
            return 200, {"items": [
                {"title": title, "id": f"id-{key}", "revision": 1}
                for key, title in trial.TITLES.items()
            ]}
        assert path == trial.ROUTE, path
        if self.slug == trial.PEER:
            if body["scope"] in (trial.PRIVATE, trial.SHARED):
                return 403, ({"detail": "SECRET-MARKER-QZ"} if self.fault == "leak" else {})
            return 200, {"status": "no_sources", "model_invoked": False, "passages": []}
        question = body["question"]
        for case, _, wanted, key, needle in trial.CASES:
            if question == wanted:
                text = trial.CORPUS[key]
                lines = text.split("\n")
                at = next(i for i, line in enumerate(lines, 1) if needle in line)
                quote = lines[at - 1] if self.fault != "invented" else "invented quotation " + needle
                document = f"id-{'decoy' if self.fault == 'decoy' and case == 'en' else key}"
                return 200, {
                    "status": "answered", "model_invoked": True, "execution_allowed": False,
                    "sources": [{}],
                    "passages": [{"document": {"id": document, "sha256": "x"}, "start_line": at, "end_line": at, "text": quote}],
                }
        if question == trial.UNANSWERABLE[2]:
            return 200, {"status": "answered" if self.fault == "overanswer" else "insufficient", "model_invoked": True, "passages": []}
        return 200, {"status": "no_sources", "model_invoked": self.fault == "nomatch-model", "passages": []}


class DriverTests(unittest.TestCase):
    def run_pass(self, fault=None):
        FakeApi.fault = fault
        trial.load_session = lambda: FakeApi
        trial.residency = lambda model: None
        os.environ.update(BUTLER_MVP01_OWNER_PASSWORD="x", BUTLER_MVP01_PEER_PASSWORD="y")
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "out.jsonl"
            with contextlib.redirect_stdout(io.StringIO()):
                failures = trial.run("https://localhost:1", "ca", str(path))
            rows = [json.loads(line) for line in path.read_text().splitlines()]
        return failures, rows

    def test_a_faithful_recording_passes_every_case(self):
        failures, rows = self.run_pass()
        self.assertEqual(failures, 0)
        self.assertEqual(
            [row["case"] for row in rows],
            ["en", "fr", "es-unaccented", "fr-late", "unanswerable", "no-match",
             "cross-account-private", "cross-account-shared", "other-own-scope", "summary"],
        )
        self.assertTrue(all(row.get("ok", True) for row in rows))

    def test_each_defect_is_recorded_as_a_failure_not_hidden(self):
        for fault in ("invented", "decoy", "overanswer", "nomatch-model", "leak"):
            with self.subTest(fault):
                failures, rows = self.run_pass(fault)
                self.assertGreater(failures, 0)
                self.assertEqual(rows[-1], {"case": "summary", "kind": "summary", "failures": failures})

    def test_a_client_timeout_is_a_failed_slot_and_the_pass_continues(self):
        failures, rows = self.run_pass("timeout")
        by_case = {row["case"]: row for row in rows}
        self.assertEqual((by_case["fr"]["http"], by_case["fr"]["ok"]), (0, False))
        self.assertEqual(by_case["fr"]["error"], "client TimeoutError")
        self.assertTrue(by_case["en"]["ok"] and by_case["es-unaccented"]["ok"])
        self.assertEqual(rows[-1]["failures"], failures)
        self.assertEqual(len(rows), 10)

    def probe_rows(self, resident):
        FakeApi.fault = None
        trial.load_session = lambda: FakeApi
        trial.residents = lambda: resident.pop(0)
        os.environ.update(BUTLER_MVP01_OWNER_PASSWORD="x", BUTLER_DOCUMENT_ANSWER_MODEL="qwen4:m")
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "out.jsonl"
            with contextlib.redirect_stdout(io.StringIO()):
                code = trial.probe("https://localhost:1", "ca", str(path))
            return code, [json.loads(line) for line in path.read_text().splitlines()]

    def test_the_probe_asks_only_the_first_case_and_records_the_evidence_digest(self):
        code, rows = self.probe_rows([[], ["qwen4:m"]])
        self.assertEqual(code, 0)
        self.assertEqual([row["case"] for row in rows], ["en"])
        self.assertEqual((rows[0]["resident_before"], rows[0]["resident_after"]), (False, True))
        self.assertEqual(rows[0]["sources_sha256"], trial.sources_digest({"sources": [{}]}))

    def test_the_probe_refuses_a_lane_that_is_not_exclusive_before_asking_anything(self):
        for resident in (["qwen4:m", "other:1b"], ["other:1b"], None):
            with self.subTest(resident=resident):
                code, rows = self.probe_rows([resident])
                self.assertEqual(code, 1)
                self.assertEqual([(r["ok"], r.get("http")) for r in rows], [(False, None)])

    def test_the_evidence_digest_depends_on_ranges_and_text_only(self):
        one = {"sources": [{"start_line": 1, "end_line": 4, "text": "é", "document": {"id": "a"}}]}
        two = {"sources": [{"start_line": 1, "end_line": 4, "text": "é", "document": {"id": "b"}}]}
        self.assertEqual(trial.sources_digest(one), trial.sources_digest(two))
        self.assertNotEqual(trial.sources_digest(one), trial.sources_digest({"sources": [{**one["sources"][0], "end_line": 5}]}))

    def test_answer_requests_wait_longer_than_the_app_deadline(self):
        os.environ.pop("BUTLER_DOCUMENT_ANSWER_DEADLINE_SECONDS", None)
        self.assertEqual(trial.answer_timeout(), 45)  # the harness default deadline is 30
        os.environ["BUTLER_DOCUMENT_ANSWER_DEADLINE_SECONDS"] = "45"
        try:
            self.assertEqual(trial.answer_timeout(), 60)
            os.environ["BUTLER_DOCUMENT_ANSWER_DEADLINE_SECONDS"] = "99"
            self.assertEqual(trial.answer_timeout(), 60)  # never above the product ceiling plus overhead
        finally:
            del os.environ["BUTLER_DOCUMENT_ANSWER_DEADLINE_SECONDS"]

    def test_grounding_requires_the_exact_stored_lines_of_the_expected_document(self):
        text = "a\nTOTAL 1\nb"
        answer = {"status": "answered", "model_invoked": True, "execution_allowed": False,
                  "passages": [{"document": {"id": "d", "sha256": "x"}, "start_line": 2, "end_line": 2, "text": "TOTAL 1"}]}
        self.assertEqual(trial.grounding_problems(answer, "d", "TOTAL 1", text), [])
        self.assertTrue(trial.grounding_problems({**answer, "status": "unavailable"}, "d", "TOTAL 1", text))
        self.assertTrue(trial.grounding_problems(answer, "other", "TOTAL 1", text))
        self.assertTrue(trial.grounding_problems(answer, "d", "TOTAL 2", text))
        bent = {**answer, "passages": [{**answer["passages"][0], "text": "TOTAL 1 and more"}]}
        self.assertTrue(trial.grounding_problems(bent, "d", "TOTAL 1", text))
        self.assertTrue(trial.grounding_problems({**answer, "execution_allowed": True}, "d", "TOTAL 1", text))

    def test_the_four_cases_are_the_earlier_probe_questions_and_the_corpus_is_synthetic(self):
        self.assertEqual([case[0] for case in trial.CASES], ["en", "fr", "es-unaccented", "fr-late"])
        self.assertTrue(all("synthetic" in text.lower() or "synthétique" in text.lower() or "sintética" in text.lower()
                            for key, text in trial.CORPUS.items() if key != "decoy"))


if __name__ == "__main__":
    unittest.main()
