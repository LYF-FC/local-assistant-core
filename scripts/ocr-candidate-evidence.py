#!/usr/bin/env python3
"""Full-path evidence for the isolated background OCR candidate (spec 120, provisional number).

Drives a disposable candidate stack over HTTP with synthetic scans (``scripts/ocr-background-cases.py``). It
measures, separately for every case: the setup (sign-in and upload), the queue request, and the time from
the queue request to the terminal job state, plus the job's own attempt count and outcome. It records
observations only. It decides no budget and claims no pass for a time: A1 derives budgets from the output.

Subcommands (stdlib only; the stack must be a synthetic candidate seeded with scripts/browser-fixtures.py):
  timings  --origin URL --cases FILE [--repeat N]   upload each case, queue, wait, print a JSON report
  submit   --origin URL --cases FILE --case NAME    upload one case, queue it, print {document, scope, revision, job}
  wait     --origin URL --document ID [--scope S] [--timeout SECONDS]
                                                    poll until the newest job is terminal; print it; exit 1 unless
                                                    it succeeded or ended with a recorded refusal outcome

Trust: set BUTLER_CI_CA_FILE to the public synthetic CA file. The password is the synthetic browser fixture one;
override with BUTLER_OCR_EVIDENCE_USER / BUTLER_OCR_EVIDENCE_PASSWORD for another synthetic account.
Nothing here reads a real document, a private path or a production service.
"""

import argparse
import base64
import hashlib
import http.cookiejar
import json
import os
import ssl
import statistics
import sys
import time
import urllib.error
import urllib.request
import uuid

USER = os.environ.get("BUTLER_OCR_EVIDENCE_USER", "browser-documents-owner")
PASSWORD = os.environ.get("BUTLER_OCR_EVIDENCE_PASSWORD", "synthetic-browser-password-only-0123456789")
SCOPE = "member_a_private"
TERMINAL = {"succeeded", "failed", "cancelled"}


class Session:
    def __init__(self, origin):
        self.origin = origin.rstrip("/")
        context = ssl.create_default_context(cafile=os.environ.get("BUTLER_CI_CA_FILE") or None)
        self.opener = urllib.request.build_opener(
            urllib.request.HTTPCookieProcessor(http.cookiejar.CookieJar()),
            urllib.request.HTTPSHandler(context=context),
        )
        self.csrf = ""

    def call(self, path, body=None, *, raw=None, headers=None):
        data = raw if raw is not None else json.dumps(body).encode()
        request = urllib.request.Request(
            self.origin + path,
            data=data,
            method="POST",
            headers={
                "Origin": self.origin,
                "Content-Type": "application/pdf" if raw is not None else "application/json",
                **({"X-CSRF-Token": self.csrf} if self.csrf else {}),
                **(headers or {}),
            },
        )
        try:
            with self.opener.open(request, timeout=60) as response:
                return response.status, json.loads(response.read() or b"null")
        except urllib.error.HTTPError as error:
            return error.code, None

    def login(self):
        status, body = self.call("/api/v1/auth/login", {"slug": USER, "password": PASSWORD})
        if status != 200:
            raise SystemExit(f"sign-in refused ({status}); is this a seeded synthetic candidate stack?")
        self.csrf = body["csrf_token"]

    def upload(self, name, original):
        meta = {
            "scope": SCOPE,
            "title": f"Synthetic evidence {name} {uuid.uuid4().hex[:8]}",
            "source_reference": "Synthetic evidence run",
            "filename": "synthetic.pdf",
            "ingest_key": str(uuid.uuid4()),
        }
        header = base64.urlsafe_b64encode(json.dumps(meta).encode()).decode()
        status, row = self.call(
            "/api/v1/documents/upload",
            raw=original,
            headers={"X-Butler-Sha256": hashlib.sha256(original).hexdigest(), "X-Butler-Upload": header},
        )
        if status != 201:
            raise SystemExit(f"upload refused ({status})")
        return row

    def queue(self, row):
        return self.call(
            f"/api/v1/documents/{row['id']}/ocr-jobs", {"scope": row["scope"], "expected_revision": row["revision"]}
        )

    def newest(self, document, scope):
        status, body = self.call(f"/api/v1/documents/{document}/ocr-jobs/status", {"scope": scope})
        if status != 200 or not body["enabled"]:
            raise SystemExit(f"status unavailable ({status}) or the candidate flag is off")
        return body["jobs"][0] if body["jobs"] else None

    def wait(self, document, scope, timeout):
        deadline = time.monotonic() + timeout
        seen = []
        while time.monotonic() < deadline:
            job = self.newest(document, scope)
            if job and (not seen or seen[-1] != job["state"]):
                seen.append(job["state"])
            if job and job["state"] in TERMINAL:
                return job, seen
            time.sleep(0.25)
        raise SystemExit("timed out waiting for a terminal job state")


def load_cases(path):
    with open(path, encoding="utf-8") as handle:
        return {case["name"]: case for case in json.load(handle)}


def timings(args):
    cases = load_cases(args.cases)
    # One sign-in for the whole report (the login limiter is real and shared); it is reported as setup once.
    started = time.monotonic()
    session = Session(args.origin)
    session.login()
    report = {
        "origin_scheme": args.origin.split(":")[0],
        "repeat": args.repeat,
        "setup_signin_s": round(time.monotonic() - started, 3),
        "cases": {},
    }
    for name, case in cases.items():
        original = base64.b64decode(case["original"])
        runs = []
        for _ in range(args.repeat):
            signed_in = time.monotonic()
            row = session.upload(name, original)
            uploaded = time.monotonic()
            status, job = session.queue(row)
            queued = time.monotonic()
            if status != 201:
                raise SystemExit(f"queue refused for {name} ({status})")
            final, states = session.wait(row["id"], row["scope"], args.timeout)
            finished = time.monotonic()
            runs.append(
                {
                    "setup_upload_s": round(uploaded - signed_in, 3),
                    "queue_request_s": round(queued - uploaded, 3),
                    "queue_to_terminal_s": round(finished - queued, 3),
                    "upload_status": row["extraction"]["status"],
                    "job_state": final["state"],
                    "outcome": final["outcome"],
                    "reason": final["reason"],
                    "pages": final["pages"],
                    "attempts": final["attempts"],
                    "states_seen": states,
                    "as_expected": final["state"] == "succeeded"
                    and final["outcome"] == case["expected_background_status"],
                }
            )
        totals = [run["queue_to_terminal_s"] for run in runs]
        report["cases"][name] = {
            "bytes": case["bytes"],
            "runs": runs,
            "queue_to_terminal_median_s": round(statistics.median(totals), 3),
            "queue_to_terminal_max_s": max(totals),
        }
    json.dump(report, sys.stdout, indent=2)
    print()
    ok = all(run["as_expected"] for item in report["cases"].values() for run in item["runs"])
    raise SystemExit(0 if ok else 1)


def submit(args):
    case = load_cases(args.cases)[args.case]
    session = Session(args.origin)
    session.login()
    row = session.upload(args.case, base64.b64decode(case["original"]))
    status, job = session.queue(row)
    if status != 201:
        raise SystemExit(f"queue refused ({status})")
    print(json.dumps({"document": row["id"], "scope": row["scope"], "revision": row["revision"], "job": job["id"]}))


def wait(args):
    session = Session(args.origin)
    session.login()
    final, states = session.wait(args.document, args.scope, args.timeout)
    print(json.dumps({"job": final, "states_seen": states}))
    raise SystemExit(0 if final["state"] == "succeeded" else 1)


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    sub = parser.add_subparsers(dest="command", required=True)
    for name, handler in (("timings", timings), ("submit", submit), ("wait", wait)):
        item = sub.add_parser(name)
        item.set_defaults(handler=handler)
        item.add_argument("--origin", required=True)
        item.add_argument("--timeout", type=float, default=300)
        if name != "wait":
            item.add_argument("--cases", required=True)
        if name == "timings":
            item.add_argument("--repeat", type=int, default=3)
        if name == "submit":
            item.add_argument("--case", required=True)
        if name == "wait":
            item.add_argument("--document", required=True)
            item.add_argument("--scope", default=SCOPE)
    args = parser.parse_args()
    args.handler(args)


if __name__ == "__main__":
    main()
