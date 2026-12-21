"""Fail unless the Playwright JSON report shows exactly the expected test, passed, not skipped, and recorded.

    python3 -I verify_report.py <report.json> <recordings-dir> <expected test title>

Exit 0 only when: the expected title ran exactly once with status `expected` on its single attempt; stats show 0
skipped, 0 unexpected, 0 flaky; and the test has a non-empty video (.webm) and trace (.zip) on disk.
A report that selects no test, skips one, retries one or lacks a recording is a failure.
"""

import json
import sys
from pathlib import Path


def tests(suite):
    for spec in suite.get("specs", []):
        for test in spec.get("tests", []):
            yield spec["title"], test
    for child in suite.get("suites", []):
        yield from tests(child)


def main(report_path, recordings, title):
    # The report is written inside the browser container, where the recording folder is mounted at /recordings.
    def host(path):
        return str(Path(recordings) / path[len("/recordings/"):]) if path and path.startswith("/recordings/") else path

    report = json.loads(Path(report_path).read_text())
    problems = []
    stats = report.get("stats", {})
    for key, want in (("expected", 1), ("skipped", 0), ("unexpected", 0), ("flaky", 0)):
        if stats.get(key) != want:
            problems.append(f"stats.{key} is {stats.get(key)!r}, wanted {want}")
    if report.get("errors"):
        problems.append(f"report has global errors: {report['errors']}")
    found = [(name, test) for suite in report.get("suites", []) for name, test in tests(suite)]
    if [name for name, _ in found] != [title]:
        problems.append(f"tests that ran: {[name for name, _ in found]!r}")
    for name, test in found:
        results = test.get("results", [])
        if test.get("status") != "expected" or len(results) != 1 or results[0].get("status") != "passed":
            problems.append(f"not a single clean pass: {name!r} status={test.get('status')!r} attempts={len(results)}")
            continue
        names = {a.get("name"): host(a.get("path")) for a in results[0].get("attachments", [])}
        for kind, suffix in (("video", ".webm"), ("trace", ".zip")):
            path = names.get(kind)
            if not path or not Path(path).is_file() or Path(path).stat().st_size == 0 or not path.endswith(suffix):
                problems.append(f"missing {kind} recording for {name!r}: {path!r}")
    for problem in problems:
        print(f"FAIL {problem}", file=sys.stderr)
    if problems:
        return 1
    print(f"PASS {title!r}: 1 test, 0 skipped, with video and trace")
    return 0


if __name__ == "__main__":
    if len(sys.argv) != 4:
        sys.exit("usage: verify_report.py <report.json> <recordings-dir> <expected test title>")
    sys.exit(main(*sys.argv[1:]))
