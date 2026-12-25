#!/usr/bin/env python3
"""Synthetic prompt check of ANSWER_SYSTEM against a local Ollama model. Needs the model; never run in CI.

  python3 -B scripts/answers-prompt-check.py [model] [ollama-url]

Defaults: the pinned qwen4:35b-a3b-q4_K_M on http://127.0.0.1:11434. Sends the real answers request
(app.local_answer_transport.chat_payload) for 13 synthetic cases and prints ok/BAD per case. Read-only
on the repository, synthetic data only, exits 1 if any case fails. One run is an observation, not
model-quality acceptance.
"""

import importlib.util
import json
import sys
import urllib.request
from pathlib import Path

sys.dont_write_bytecode = True
ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "backend"))
from app import local_answer_transport as T

spec = importlib.util.spec_from_file_location("trial", ROOT / "scripts" / "answers-local-trial.py")
trial = importlib.util.module_from_spec(spec)
spec.loader.exec_module(trial)
CORPUS = trial.CORPUS


def sources(*items):
    return [
        {"source": number, "document": title, "start_line": 1, "end_line": len(text.split("\n")), "text": text}
        for number, (title, text) in enumerate(items, 1)
    ]


def generic(key):
    return (f"Synthetic answers trial {key}", CORPUS[key])


NORTHWIND_2024 = CORPUS["en"] + "\nInvoice date: 3 March 2024"
SOL_NORTE = "Cual es el importe total de la factura Sol Norte?"
# name, language, question, sources, expected status, text the selected lines must hold
CASES = (
    ("es", "es", SOL_NORTE, sources(generic("es")), "answered", "45,00"),
    ("es-accent", "es", "¿Cuál es el importe total de la factura Sol Norte?", sources(generic("es")), "answered", "45,00"),
    ("es-title", "es", SOL_NORTE, sources(("Factura Sol Norte", CORPUS["es"])), "answered", "45,00"),
    ("es-scan", "es", "Cual es la fecha de vencimiento de la factura Sol Norte?", sources(("scan_0042.pdf", CORPUS["es"])), "answered", "9 de mayo"),
    ("en", "en", "What is the total of the Northwind invoice?", sources(generic("en")), "answered", "123.45"),
    ("fr", "fr", "Quel est le montant total de la facture Lumière ?", sources(generic("fr")), "answered", "87,60"),
    ("late+decoy", "fr", "Jusqu'à quelle date la chaudière est-elle couverte ?", sources(generic("late"), generic("decoy")), "answered", "2031"),
    ("NEG signed", "en", "Who signed the Northwind invoice?", sources(generic("en")), "insufficient", ""),
    ("NEG company es", "es", "Cual es el importe total de la factura Luna Sur?", sources(generic("es")), "insufficient", ""),
    ("NEG company en", "en", "What is the total of the Contoso invoice?", sources(generic("en"), generic("fr")), "insufficient", ""),
    ("NEG company fr", "fr", "Quel est le montant total de la facture Soleil Gaz ?", sources(generic("fr")), "insufficient", ""),
    ("NEG year", "en", "What was the Northwind total in 2019?", sources(("Northwind 2024", NORTHWIND_2024)), "insufficient", ""),
    (
        "conflict",
        "en",
        "What is the total of the Northwind invoice?",
        sources(
            ("Reviewed invoice NW-2041", CORPUS["en"]),
            ("Reviewed invoice NW-2041 (second copy)", CORPUS["en"].replace("123.45", "132.45")),
        ),
        "conflicting",
        "",
    ),
)


def ask(model, url, language, question, shown):
    payload = T.chat_payload(model, "answers", question, language, [T.reference(i, "answers") for i in shown], None)
    payload.update(think=False, stream=False)
    request = urllib.request.Request(
        f"{url}/api/chat", json.dumps(payload).encode(), {"Content-Type": "application/json"}
    )
    return json.load(urllib.request.urlopen(request, timeout=120))["message"]["content"]


def judge(raw, want, needle, shown):
    if want in ("insufficient", "conflicting"):
        return f'"{want}"' in raw
    if '"insufficient"' in raw or '"conflicting"' in raw:
        return False
    rows = next((v for v in json.loads(raw).values() if isinstance(v, list)), [])
    lines = {i["source"]: i["text"].split("\n") for i in shown}
    return any(needle in "\n".join(lines[r["source"]][r["start_line"] - 1 : r["end_line"]]) for r in rows)


def main():
    model = sys.argv[1] if len(sys.argv) > 1 else "qwen4:35b-a3b-q4_K_M"
    url = sys.argv[2] if len(sys.argv) > 2 else "http://127.0.0.1:11434"
    failures = 0
    for name, language, question, shown, want, needle in CASES:
        raw = ask(model, url, language, question, shown)
        try:
            ok = judge(raw, want, needle, shown)
        except (ValueError, KeyError, IndexError):
            ok = False
        failures += not ok
        print("ok  " if ok else "BAD ", name, "" if ok else raw[:200])
    print("failures", failures, "of", len(CASES))
    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(main())
