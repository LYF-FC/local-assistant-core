#!/usr/bin/env python3
"""Browser recording layout, small index and transfer packing. Standard library only; synthetic runs only.

Layout under the private root (BUTLER_RECORDINGS_DIR, default ~/Movies/Butler Playwright, mode 700, outside Git):
  local/<sha>/<UTC stamp>-<lane>-<pid>/            runs on this machine
  github-ci/<sha>/<run id>-<attempt>/              runs delivered from GitHub
each holding run.json (optional), index.json, index.md, receipts/ and one folder per Playwright invocation
(invocation.json, report.json, test-results/<test>/video.webm + trace.zip). frontend/recording.config.ts must agree.
"""

import argparse
import datetime
import hashlib
import json
import os
import re
import shlex
import shutil
import subprocess
import sys
import tarfile
from pathlib import Path

SHA = re.compile(r"[0-9a-f]{40}")
DIGITS = re.compile(r"\d+")
SAFE = re.compile(r"[\w.-]+")
ANSI = re.compile(r"\x1b\[[0-9;]*m")
MARKER = "[browser limits] "
LIMITS = (
    "The browser segment shows only what the UI did against synthetic data. Backend, migration, crash, restart and "
    "restore behaviour is proved only by the linked receipts, not by these recordings."
)


def root_dir(env=None) -> Path:
    env = os.environ if env is None else env
    if env.get("BUTLER_RECORDINGS_DIR"):
        return Path(env["BUTLER_RECORDINGS_DIR"]).expanduser()
    if env.get("GITHUB_ACTIONS") == "true" and env.get("RUNNER_TEMP"):
        return Path(env["RUNNER_TEMP"]) / "butler-recordings"
    return Path.home() / "Movies" / "Butler Playwright"


def private_dir(path: Path) -> Path:
    path.mkdir(parents=True, exist_ok=True, mode=0o700)
    try:
        path.chmod(0o700)
    except OSError:  # a container bind mount; the host root was made private by the host
        pass
    return path


def git_state(cwd=None):
    def run(*args):
        return subprocess.run(["git", *args], cwd=cwd, capture_output=True, text=True, check=False)

    head = run("rev-parse", "HEAD")
    sha = head.stdout.strip() if head.returncode == 0 and SHA.fullmatch(head.stdout.strip()) else "unknown-sha"
    dirty = bool(run("status", "--porcelain").stdout.strip()) if sha != "unknown-sha" else False
    return sha, dirty


def run_dir(env, sha, now, pid, lane="local"):
    """The unique folder for one run of one exact commit."""
    root = root_dir(env)
    sha = sha if SHA.fullmatch(sha.removesuffix("-dirty")) else "unknown-sha"
    run = env.get("GITHUB_RUN_ID", "")
    if DIGITS.fullmatch(run):
        attempt = env.get("GITHUB_RUN_ATTEMPT", "1")
        return root / "github-ci" / sha / f"{run}-{attempt if DIGITS.fullmatch(attempt) else '1'}"
    lane = re.sub(r"[^\w.-]", "-", lane)[:40] or "local"
    return root / "local" / sha / f"{now.strftime('%Y%m%dT%H%M%SZ')}-{lane}-{pid}"


def begin(args, env=None):
    """Shell exports for one run. A caller that already has BUTLER_RECORDING_RUN_DIR keeps it (nested scripts share a run)."""
    env = dict(os.environ if env is None else env)
    if env.get("BUTLER_RECORDING_RUN_DIR"):
        return {}
    sha, dirty = git_state(Path(__file__).resolve().parents[1])
    if re.fullmatch(r"[0-9a-f]{40}", env.get("BUTLER_RECORDING_SHA", "")):
        sha = env["BUTLER_RECORDING_SHA"]
    folder_sha = sha + ("-dirty" if dirty and sha != "unknown-sha" else "")
    path = run_dir(env, folder_sha, datetime.datetime.now(datetime.timezone.utc), os.getpid(), args.lane)
    private_dir(root_dir(env))
    private_dir(path)
    meta = {
        "schema_version": 1, "sha": sha, "dirty": dirty, "lane": args.lane, "spec": args.spec, "gate": args.gate,
        "environment": args.environment, "created_utc": datetime.datetime.now(datetime.timezone.utc).isoformat(timespec="seconds"),
        "run_id": env.get("GITHUB_RUN_ID", ""), "attempt": env.get("GITHUB_RUN_ATTEMPT", ""),
        "receipts": [], "skipped_prerequisites": [], "remaining_checks": [],
    }
    (path / "run.json").write_text(json.dumps(meta, indent=2) + "\n")
    out = {
        "BUTLER_RECORDINGS_DIR": str(root_dir(env)), "BUTLER_RECORDING_RUN_DIR": str(path), "BUTLER_RECORDING_SHA": sha,
        "BUTLER_RECORDING_LANE": args.lane, "BUTLER_RECORDING_SPEC": args.spec, "BUTLER_RECORDING_GATE": args.gate,
        "BUTLER_RECORDING_ENV": args.environment,
    }
    return out


def docker_args(args, env=None):
    env = os.environ if env is None else env
    path = Path(env["BUTLER_RECORDING_RUN_DIR"])
    return [
        "--mount", f"type=bind,src={path},dst=/recordings", "-e", "BUTLER_RECORDING_RUN_DIR=/recordings",
        "-e", f"BUTLER_RECORDING_SHA={env.get('BUTLER_RECORDING_SHA', '')}", "-e", f"BUTLER_RECORDING_LANE={env.get('BUTLER_RECORDING_LANE', '')}",
        "-e", f"BUTLER_RECORDING_SPEC={env.get('BUTLER_RECORDING_SPEC', '')}", "-e", f"BUTLER_RECORDING_GATE={env.get('BUTLER_RECORDING_GATE', '')}",
        "-e", f"BUTLER_RECORDING_ENV={env.get('BUTLER_RECORDING_ENV', 'synthetic')}",
    ]


def load(path: Path, default):
    try:
        return json.loads(path.read_text())
    except (OSError, ValueError):
        return default


def attachment_file(invocation: Path, raw: str):
    """Map a path that the report wrote (possibly a container path) to the file inside the invocation folder."""
    parts = Path(raw).parts
    if "test-results" in parts:
        candidate = invocation / "test-results" / Path(*parts[len(parts) - parts[::-1].index("test-results"):])
        if candidate.is_file():
            return candidate
    for match in invocation.rglob(Path(raw).name):
        if match.is_file() and match.parent.name == Path(raw).parent.name:
            return match
    return None


def walk_specs(suites, trail=()):
    for suite in suites or []:
        for spec in suite.get("specs", []):
            yield spec, trail
        yield from walk_specs(suite.get("suites"), trail)


def invocation_entries(invocation: Path, run: Path):
    note = load(invocation / "invocation.json", {})
    rel = lambda path: path.relative_to(run).as_posix()  # noqa: E731
    entries = []
    report = load(invocation / "report.json", None)
    for spec, _ in walk_specs((report or {}).get("suites")):
        for test in spec.get("tests", []):
            results = test.get("results", [])
            last = results[-1] if results else {}
            links = {"video": None, "trace": None, "screenshots": []}
            for result in results:
                for item in result.get("attachments", []):
                    found = attachment_file(invocation, item.get("path") or "")
                    if not found:
                        continue
                    if item.get("name") == "video":
                        links["video"] = rel(found)
                    elif item.get("name") == "trace":
                        links["trace"] = rel(found)
                    elif item.get("contentType") == "image/png":
                        links["screenshots"].append(rel(found))
            error = ANSI.sub("", ((last.get("error") or {}).get("message") or ""))[:300]
            entries.append({
                "kind": "playwright", "feature": Path(spec.get("file", "")).name.removesuffix(".spec.ts"), "file": spec.get("file", ""),
                "scenario": spec.get("title", ""), "outcome": {"expected": "passed", "unexpected": "failed", "flaky": "flaky", "skipped": "skipped"}.get(test.get("status"), "unknown"),
                "project": test.get("projectName", ""), "viewport": note.get("viewport"), "lane": note.get("lane", ""),
                "steps": [step.get("title", "") for step in last.get("steps", [])][:30], "error": error,
                "video": links["video"], "trace": links["trace"], "screenshots": links["screenshots"], "invocation": invocation.name,
            })
    manual = load(invocation / "manual.json", None)
    if manual:
        entries.append({
            "kind": "manual", "feature": manual.get("label", ""), "file": "", "scenario": manual.get("label", ""), "outcome": "recorded (manual session)",
            "project": "chromium", "viewport": manual.get("viewport"), "lane": note.get("lane", "manual"), "steps": [], "error": "",
            "video": next((rel(f) for f in sorted((invocation / "video").glob("*.webm"))), None),
            "trace": rel(invocation / "trace.zip") if (invocation / "trace.zip").is_file() else None, "screenshots": [], "invocation": invocation.name,
        })
    for entry in entries:  # a link is only kept when the file exists
        for key in ("video", "trace"):
            if entry[key] and not (run / entry[key]).is_file():
                entry[key] = None
    return entries


def infer_run(run: Path):
    kind = run.parent.parent.name
    if kind == "github-ci":
        run_id, _, attempt = run.name.partition("-")
        return {"sha": run.parent.name, "run_id": run_id, "attempt": attempt}
    return {"sha": run.parent.name} if kind == "local" else {}


def build_index(run: Path):
    run = run.resolve()
    meta = {**infer_run(run), **load(run / "run.json", {})}
    entries = []
    for invocation in sorted({p.parent for p in run.rglob("invocation.json")} | {p.parent for p in run.rglob("manual.json")}):
        entries.extend(invocation_entries(invocation, run))
    counts = {}
    for entry in entries:
        counts[entry["outcome"]] = counts.get(entry["outcome"], 0) + 1
    receipts = meta.get("receipts", [])
    index = {
        "schema_version": 1, "sha": meta.get("sha", ""), "run_id": meta.get("run_id", ""), "attempt": meta.get("attempt", ""),
        "spec": meta.get("spec", ""), "gate": meta.get("gate", ""), "lane": meta.get("lane", ""), "environment": meta.get("environment", "synthetic"),
        "dirty": bool(meta.get("dirty", False)), "created_utc": meta.get("created_utc", ""),
        "counts": counts, "entries": entries, "receipts": receipts,
        "skipped_prerequisites": meta.get("skipped_prerequisites", []), "remaining_checks": meta.get("remaining_checks", []),
        "browser_limits": LIMITS if receipts or meta.get("gate") else "Browser segment only; no non-UI receipts are attached to this run.",
    }
    (run / "index.json").write_text(json.dumps(index, indent=2) + "\n")
    (run / "index.md").write_text(render_markdown(index))
    refresh_root(run)
    return index


def link(label, target):
    return f"[{label}]({target.replace(' ', '%20')})" if target else "none"


def render_markdown(index) -> str:
    out = [
        f"# Browser recordings: {index['spec'] or 'spec n/a'} / {index['gate'] or 'gate n/a'}", "",
        f"- SHA: `{index['sha']}`" + (" (working tree had uncommitted changes)" if index["dirty"] else ""),
        f"- Run / attempt: {index['run_id'] or 'local'} / {index['attempt'] or '-'}; lane: {index['lane'] or 'see rows'}",
        f"- Environment: {index['environment']} (synthetic data only); results: {', '.join(f'{k} {v}' for k, v in sorted(index['counts'].items())) or 'none'}",
        f"- {index['browser_limits']}", "",
        "| Feature | Scenario | Outcome | Browser / viewport | Lane | Video | Trace |", "|---|---|---|---|---|---|---|",
    ]
    for e in index["entries"]:
        viewport = e["viewport"] and f"{e['viewport'].get('width')}x{e['viewport'].get('height')}"
        cell = lambda text: str(text).replace("|", "\\|").replace("\n", " ")  # noqa: E731
        out.append(f"| {cell(e['feature'])} | {cell(e['scenario'])} | {e['outcome']} | {e['project'] or 'chromium'} {viewport or ''} | {e['lane']} | {link('video', e['video'])} | {link('trace', e['trace'])} |")
    steps = [e for e in index["entries"] if e["steps"] or e["error"]]
    if steps:
        out += ["", "## Per-step evidence"]
        for e in steps:
            out.append(f"- **{e['scenario']}** ({e['outcome']}): " + ("; ".join(e["steps"]) or "no named steps") + (f". Error: {e['error']}" if e["error"] else ""))
    out += ["", "## Receipts (non-UI evidence)"] + [f"- {r['label']}: {link(r['path'], r['path'])} (sha256 `{r['sha256'][:16]}`)" for r in index["receipts"]] if index["receipts"] else ["", "## Receipts (non-UI evidence)", "- none attached"]
    out += ["", "## Skipped prerequisites"] + [f"- {s}" for s in index["skipped_prerequisites"]] if index["skipped_prerequisites"] else ["", "## Skipped prerequisites", "- none recorded"]
    out += ["", "## Remaining checks"] + [f"- {s}" for s in index["remaining_checks"]] if index["remaining_checks"] else ["", "## Remaining checks", "- none recorded"]
    out += ["", "Open a trace with `npx playwright show-trace <trace.zip>` from the frontend folder.", ""]
    return "\n".join(out)


def refresh_root(run: Path):
    """Rewrite INDEX.md at the private root: one row per run, linking to each run's own index."""
    if run.parent.parent.name not in ("local", "github-ci"):
        return
    top = run.parent.parent.parent
    rows = []
    for index_file in sorted(top.glob("*/*/*/index.json")):
        data = load(index_file, {})
        rel = index_file.parent.relative_to(top).as_posix()
        counts = ", ".join(f"{k} {v}" for k, v in sorted(data.get("counts", {}).items())) or "none"
        rows.append(f"| `{data.get('sha', '')[:12]}` | {data.get('run_id') or 'local'}-{data.get('attempt') or ''} | {data.get('spec', '')} | {data.get('gate', '')} | {data.get('lane', '')} | {counts} | {link('index', rel + '/index.md')} |")
    (top / "INDEX.md").write_text("\n".join(["# Butler Playwright recordings", "", "| SHA | Run | Spec | Gate | Lane | Results | Index |", "|---|---|---|---|---|---|---|", *rows, ""]))


def annotate(args):
    run = Path(args.run_dir)
    meta = load(run / "run.json", {"schema_version": 1, **infer_run(run)})
    for item in args.receipt or []:
        label, _, source = item.partition("=")
        source = Path(source)
        if not label or not source.is_file():
            raise SystemExit(f"Receipt {item!r} must be label=existing-file")
        target = private_dir(run / "receipts") / re.sub(r"[^\w.-]", "_", source.name)
        shutil.copyfile(source, target)
        meta.setdefault("receipts", []).append({"label": label, "path": target.relative_to(run).as_posix(), "sha256": hashlib.sha256(target.read_bytes()).hexdigest()})
    meta.setdefault("skipped_prerequisites", []).extend(args.skipped or [])
    meta.setdefault("remaining_checks", []).extend(args.remaining or [])
    for key in ("spec", "gate"):
        if getattr(args, key):
            meta[key] = getattr(args, key)
    (run / "run.json").write_text(json.dumps(meta, indent=2) + "\n")
    build_index(run)


def files_digest(base: Path):
    return {p.relative_to(base).as_posix(): hashlib.sha256(p.read_bytes()).hexdigest() for p in sorted(base.rglob("*")) if p.is_file() and not p.is_symlink()}


def pack(args):
    """Tar one run for encrypted transfer: manifest.json first, then recordings/. The workflow encrypts it with age."""
    src = Path(args.src)
    for name, pattern in (("sha", SHA), ("run", DIGITS), ("attempt", DIGITS)):
        if not pattern.fullmatch(getattr(args, name)):
            raise SystemExit(f"--{name} is not valid")
    build_index(src)
    manifest = {
        "schema_version": 1, "repository": args.repository, "run_id": args.run, "attempt": args.attempt, "sha": args.sha,
        "event": args.event, "job": args.job, "files": files_digest(src),
    }
    staging = Path(args.out).with_suffix(".manifest.json")
    staging.write_text(json.dumps(manifest, indent=2) + "\n")
    with tarfile.open(args.out, "w") as tar:
        tar.add(staging, arcname="manifest.json")
        tar.add(src, arcname="recordings", recursive=True)
    staging.unlink()


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    sub = parser.add_subparsers(dest="command", required=True)
    p = sub.add_parser("begin", help="print shell exports for a new run folder")
    p.add_argument("--lane", default="local")
    p.add_argument("--spec", default="")
    p.add_argument("--gate", default="")
    p.add_argument("--environment", default="synthetic")
    sub.add_parser("docker-args", help="print docker run arguments that mount the current run folder")
    p = sub.add_parser("index", help="(re)build index.json and index.md for a run folder")
    p.add_argument("run_dir")
    p = sub.add_parser("annotate", help="attach receipts, skipped prerequisites and remaining checks, then rebuild the index")
    p.add_argument("run_dir")
    p.add_argument("--receipt", action="append", help="label=file; the file is copied into receipts/")
    p.add_argument("--skipped", action="append")
    p.add_argument("--remaining", action="append")
    p.add_argument("--spec", default="")
    p.add_argument("--gate", default="")
    p = sub.add_parser("pack", help="build the tar that the workflow encrypts")
    for name in ("src", "out", "repository", "run", "attempt", "sha", "event", "job"):
        p.add_argument(f"--{name}", required=True)
    args = parser.parse_args(argv)
    if args.command == "begin":
        for key, value in begin(args).items():
            print(f"export {key}={shlex.quote(value)}")
    elif args.command == "docker-args":
        print("\n".join(docker_args(args)))  # one argument per line: the path may contain a space
    elif args.command == "index":
        build_index(Path(args.run_dir))
    elif args.command == "annotate":
        annotate(args)
    else:
        pack(args)


if __name__ == "__main__":
    sys.exit(main())
