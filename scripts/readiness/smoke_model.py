#!/usr/bin/env python3
"""Smoke test one model profile on the native loopback runtime. Pulls nothing; unloads the model afterwards.

    python3 scripts/readiness/smoke_model.py --profile PROFILE.json            # one tiny generation
    python3 scripts/readiness/smoke_model.py --profile PROFILE.json --check    # identity only, nothing is loaded

Swapping models means passing another profile file. A passing smoke test says the model loads and answers; it says
nothing about quality.
"""

import argparse
import json
import pathlib
import platform
import subprocess
import sys
import time

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1] / "cobrain"))
sys.dont_write_bytecode = True
import cobrain

# Room for models that think before answering; --max-tokens changes it.
BUDGETS = {"num_ctx": 2048, "max_output_tokens": 1024}
MESSAGES = [{"role": "user", "content": 'Reply with exactly this JSON object: {"ready": true}'}]


def sysctl(name):
    try:
        return subprocess.run(["sysctl", "-n", name], capture_output=True, text=True, timeout=5).stdout.strip()
    except (OSError, subprocess.TimeoutExpired):
        return ""


def load_profile(path):
    profile = json.loads(pathlib.Path(path).read_text())
    if profile.get("backend") != "ollama" or not profile.get("model") or "REPLACE" in profile["model"]:
        raise cobrain.Refused("the profile needs backend 'ollama' and a real local model tag")
    cobrain.loopback_url(profile.get("url", "http://127.0.0.1:11434"))
    return profile


def smoke(profile, check_only, timeout_s=300, max_tokens=BUDGETS["max_output_tokens"]):
    backend = cobrain.Ollama(profile)  # refuses remote, cloud and absent models; nothing is downloaded
    report = {
        "host": {"model_identifier": sysctl("hw.model"), "chip": sysctl("machdep.cpu.brand_string"), "ram_bytes": sysctl("hw.memsize"), "os": platform.platform()},
        "runtime": {"name": "ollama", "version": backend.version},
        "model": {k: backend.identity.get(k) for k in ("tag", "manifest_digest", "quantization", "parameters", "family", "chat_template_sha256")},
        "loaded": False,
    }
    if check_only:
        return report
    swap = cobrain.swap_used_bytes()
    # The context the profile will really be used with, so that memory figures and fit are honest.
    budgets = {"max_output_tokens": max_tokens, "num_ctx": int(profile.get("options", {}).get("num_ctx", BUDGETS["num_ctx"]))}
    # The smoke test's own output budget applies, not the profile's num_predict.
    backend.options.pop("num_predict", None)
    try:
        text, metrics = backend.reply(MESSAGES, budgets, 11, time.monotonic() + timeout_s)
        report.update(loaded=True, answered=bool(text.strip()), reply=text[:200], metrics=metrics)
        report["memory"] = {"runtime_rss_bytes": cobrain.runtime_rss_bytes(), "swap_used_bytes_before": swap, "swap_used_bytes_after": cobrain.swap_used_bytes()}
        report["model"]["digest_unchanged"] = backend.digest() == backend.identity["manifest_digest"]
    finally:
        backend.close()
    return report


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--profile", required=True)
    parser.add_argument("--check", action="store_true", help="identity only; do not load the model")
    parser.add_argument("--max-tokens", type=int, default=BUDGETS["max_output_tokens"], help="output budget of the one generation")
    args = parser.parse_args(argv)
    try:
        report = smoke(load_profile(args.profile), args.check, max_tokens=args.max_tokens)
    except Exception as error:
        print(f"FAIL {type(error).__name__}: {str(error)[:300]}", file=sys.stderr)
        return 1
    print(json.dumps(report, indent=1))
    return 0 if args.check or (report.get("answered") and report["model"].get("digest_unchanged")) else 1


if __name__ == "__main__":
    sys.exit(main())
