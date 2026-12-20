#!/usr/bin/env python3
"""Spec 116 host observer: read what the host runtime does while ONE trial step runs; never touches the stack.

  python3 -B scripts/answers-host-observe.py <absolute-output-directory> --keep-alive <seconds> [--context 16384|65536] [--seconds 240] [--every 10]

Run it in a second terminal, wait for its READY line, then start the one trial step (for the recorded
timeout that is the browser step) and let this finish. Loopback only (127.0.0.1:11434), synthetic prompt only,
no stack, database, document or caller content. It records, with wall-clock timestamps:

- `ps.jsonl`: the host's resident-model list once a second (name, context_length, size, size_vram, expires_at)
  and how long the list took to come back (read-only; a host that is starved answers slowly);
- `heartbeat.jsonl`: a tiny fixed generation (8 tokens, the relay's temperature 0, num_ctx (--context, default 16384), think false,
  the SAME keep-alive as the stack) every `--every` seconds, with the host's own timings. The host reports
  total, load, prompt and generation durations, so time spent waiting behind another request, time spent
  loading, and generation speed are separate numbers;
- `summary.json`: the reading below.

The 8-token call queues behind whatever the host is doing, exactly as the stack's request does. That is the
instrument: a heartbeat that waits while the stack is idle means somebody else (another agent, another tool)
holds the host; a heartbeat that waits only while the stack's request is in flight is the stack's own request
being slow, and the heartbeat's generation speed bounds how slow 256 tokens can honestly be. Thresholds are
judgements, not facts. The first run decides whether the host's split of the durations is as read here
(`queued` = total minus load, prompt and generation); nothing about this was run by its author.
"""

import json
import sys
import threading
import time
import urllib.request
from datetime import UTC, datetime
from pathlib import Path

HOST = "http://127.0.0.1:11434"
MODEL = "qwen4:35b-a3b-q4_K_M"
CONTEXTS = (16384, 65536)  # the only contexts the relay can send (BUTLER_DOCUMENT_ANSWER_CONTEXT_TOKENS)
OPTIONS = {"temperature": 0, "num_predict": 8, "num_ctx": 16384}  # num_ctx as the relay sends it by default
PROMPT = "Reply with the single word: ok."  # synthetic and fixed
SLOW = 5.0  # seconds a heartbeat part may take before it is called out
MIN_RATE = 5.0  # generated tokens per second under which generation itself is called slow


def now():
    return datetime.now(UTC).isoformat(timespec="milliseconds")


def get(path, timeout=5):
    started = time.monotonic()
    with urllib.request.urlopen(HOST + path, timeout=timeout) as response:
        body = json.load(response)
    return body, time.monotonic() - started


def heartbeat(model, keep_alive, timeout=60, context=OPTIONS["num_ctx"]):
    """One tiny generation; the host's own durations (nanoseconds) become seconds."""
    payload = {
        "model": model,
        "stream": False,
        "think": False,
        "keep_alive": keep_alive,
        "options": {**OPTIONS, "num_ctx": context},
        "messages": [{"role": "user", "content": PROMPT}],
    }
    request = urllib.request.Request(
        HOST + "/api/chat",
        data=json.dumps(payload).encode(),
        headers={"Content-Type": "application/json"},
    )
    started, row = time.monotonic(), {"at": now(), "kind": "heartbeat"}
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            body = json.load(response)
        row["http"] = 200
    except Exception as e:  # noqa: BLE001 - the failure kind is the datum
        if hasattr(e, "close"):
            e.close()
        return {**row, "ok": False, "error": type(e).__name__, "wall": round(time.monotonic() - started, 3)}
    seconds = {k: body.get(f"{k}_duration", 0) / 1e9 for k in ("total", "load", "prompt_eval", "eval")}
    eval_count = body.get("eval_count", 0)
    row.update(
        ok=True,
        wall=round(time.monotonic() - started, 3),
        load=round(seconds["load"], 3),
        prompt_eval=round(seconds["prompt_eval"], 3),
        eval=round(seconds["eval"], 3),
        eval_count=eval_count,
        tokens_per_second=round(eval_count / seconds["eval"], 1) if seconds["eval"] > 0 else None,
        queued=round(max(0.0, seconds["total"] - seconds["load"] - seconds["prompt_eval"] - seconds["eval"]), 3),
        outside_host=round(max(0.0, time.monotonic() - started - seconds["total"]), 3),
    )
    return row


def resident(snapshot):
    keys = ("name", "context_length", "size", "size_vram", "expires_at")
    return [{k: m.get(k) for k in keys} for m in snapshot.get("models", [])]


def read_ps():
    try:
        body, took = get("/api/ps")
    except Exception as e:  # noqa: BLE001
        return {"at": now(), "kind": "ps", "ok": False, "error": type(e).__name__}
    return {"at": now(), "kind": "ps", "ok": True, "took": round(took, 3), "models": resident(body)}


def reading(beats, samples, context=OPTIONS["num_ctx"]):
    """The plain-language reading of one recording; thresholds are judgements."""
    notes = []
    good = [b for b in beats if b.get("ok")]
    if not beats:
        return ["no heartbeat was taken: only the resident list was observed"]
    for b in beats:
        if not b.get("ok"):
            notes.append(f"{b['at']}: the host did not answer an 8-token request ({b['error']} after {b['wall']} s): host stall")
        elif b["queued"] >= SLOW:
            notes.append(f"{b['at']}: waited {b['queued']} s behind other generation (host queue)")
        elif b["load"] >= SLOW:
            notes.append(f"{b['at']}: {b['load']} s loading (model load or reload; compare context_length and expires_at in ps.jsonl)")
        if b.get("ok") and b["tokens_per_second"] is not None and b["tokens_per_second"] < MIN_RATE:
            notes.append(f"{b['at']}: generation ran at {b['tokens_per_second']} tokens/s (slow generation)")
        if b.get("ok") and b["outside_host"] >= 2.0:
            notes.append(f"{b['at']}: {b['outside_host']} s between this process and the host's own total (HTTP or scheduling outside the model)")
    contexts = {m["context_length"] for s in samples if s.get("ok") for m in s["models"] if m["context_length"]}
    if contexts - {context}:
        notes.append(f"a resident instance has context_length {sorted(contexts)} and the relay sends {context}: each request may reload the model")
    slow_ps = [s for s in samples if not s.get("ok") or s["took"] >= SLOW]
    if slow_ps:
        notes.append(f"{len(slow_ps)} resident-list reads failed or took {SLOW} s or more: the host's HTTP service itself was starved")
    if not notes:
        notes.append("every heartbeat was fast and unqueued: the host was quiet in this window")
    rates = [b["tokens_per_second"] for b in good if b["tokens_per_second"]]
    if rates:
        slowest = min(rates)
        notes.append(
            f"slowest heartbeat generation {slowest} tokens/s: a 256-token answer needs about {round(256 / slowest, 1)} s of generation at that speed"
        )
    expiries = {m["expires_at"] for s in samples if s.get("ok") for m in s["models"] if m["expires_at"]}
    notes.append(f"{len(expiries)} distinct expires_at values: each is a finished request (ours, the heartbeats' or another client's)")
    return notes


def main(argv):
    args, out = {}, None
    rest = list(argv[1:])
    while rest:
        item = rest.pop(0)
        if item in ("--keep-alive", "--seconds", "--every", "--context"):
            args[item[2:]] = int(rest.pop(0))
        elif out is None and not item.startswith("--"):
            out = Path(item)
        else:
            print(__doc__, file=sys.stderr)
            return 2
    if out is None or "keep-alive" not in args or not out.is_absolute():
        print("REFUSED: an absolute output directory and --keep-alive (the stack's value) are required", file=sys.stderr)
        return 2
    if Path(__file__).resolve().parents[1] in (out, *out.parents):
        print("REFUSED: the output directory must be outside the worktree", file=sys.stderr)
        return 2
    keep_alive, seconds, every = args["keep-alive"], args.get("seconds", 240), args.get("every", 10)
    context = args.get("context", OPTIONS["num_ctx"])
    if context not in CONTEXTS:
        print(f"REFUSED: --context must be one of {CONTEXTS}", file=sys.stderr)
        return 2
    out.mkdir(parents=True, exist_ok=True)
    tags, _ = get("/api/tags")
    if MODEL not in {m.get("name") for m in tags["models"]}:
        print("REFUSED: the host does not hold the pinned model", file=sys.stderr)
        return 2
    samples, beats, stop = [], [], threading.Event()

    def beat_loop():
        while not stop.is_set():
            beats.append(heartbeat(MODEL, keep_alive, context=context))
            stop.wait(every)

    ps_file = out / "ps.jsonl"
    with ps_file.open("w") as ps_out:
        print(f"READY {now()}: start the one trial step now; observing for {seconds} s", flush=True)
        thread = threading.Thread(target=beat_loop, daemon=True) if every else None
        if thread:
            thread.start()
        end = time.monotonic() + seconds
        while time.monotonic() < end:
            samples.append(read_ps())
            ps_out.write(json.dumps(samples[-1]) + "\n")
            ps_out.flush()
            time.sleep(1)
        stop.set()
        if thread:
            thread.join(70)
    (out / "heartbeat.jsonl").write_text("".join(json.dumps(b) + "\n" for b in beats))
    notes = reading(beats, samples, context)
    (out / "summary.json").write_text(json.dumps({"keep_alive": keep_alive, "context": context, "seconds": seconds, "every": every, "reading": notes}, indent=1) + "\n")
    print("\n".join(notes))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
