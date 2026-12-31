#!/usr/bin/env python3
"""How well and how fast do the local models read childcare sentences? (spec 143) Needs Ollama; never run in CI.

  cd backend && uv run --locked python ../scripts/childcare-model-check.py [--url http://127.0.0.1:11434] [--runs 2] [model ...]

Without a model name it runs every usable local model, one after another. It uses the real relay, prompt and checks, on
45 invented sentences in English, French and Spanish at a fixed invented time. It writes nothing, chooses nothing and
prints counts, times and the sentences that went wrong. ``rules`` in the table is Butler without a model.

- right: every event is there with its kind, values and time, and none is extra. For the 9 sentences about something that
  did not happen, right means that nothing is ready to save.
- asked: something is open for the parent to answer. That is safe, and one more tap. ``--asked`` prints these too.
- WRONG: ready to save, and not what was written. This is the number that matters.
"""

import argparse
import statistics
import sys
import tempfile
import time
from datetime import UTC, datetime
from pathlib import Path
from zoneinfo import ZoneInfo

sys.dont_write_bytecode = True
sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "backend"))
from app import care_model_relay as relay  # noqa: E402
from app import care_model_wire as wire  # noqa: E402
from app import care_proposals, care_reading  # noqa: E402
from app.care_foods import food_identity  # noqa: E402

NOW, ZONE = datetime(2026, 3, 4, 14, 30, tzinfo=UTC), ZoneInfo("UTC")
F, D, S, M, T = "feeding", "diaper", "sleep", "medicine", "temperature"
O, H, Y, G = "observation", "hygiene", "symptom", "mood"
# sentence, then the events: (type, values that must be there, time or None). None instead of events: must not be ready to save.
CASES = [
    ("Bottle 180 ml at 9:30, wet diaper at 10", [(F, {"amount_ml": "180"}, "09:30"), (D, {"kind": "wet"}, "10:00")]),
    ("bottle 180 ml at 9:30 wet diaper at 10 nap from 10:30 to 12:00", [(F, {"amount_ml": "180"}, "09:30"), (D, {"kind": "wet"}, "10:00"), (S, {"duration_min": 90}, "10:30")]),
    ("Carrots and chicken at lunch, he loved it", [(F, {"foods": ["carrots", "chicken"], "meal": "lunch"}, None), (O, {}, None)]),
    ("for lunch she had a bit of salmon with peas", [(F, {"foods": ["salmon", "peas"], "meal": "lunch"}, None)]),
    ("Doliprane 2.5 ml at 8am", [(M, {"amount": "2.5", "unit": "ml"}, "08:00")]),
    ("2.5 of doliprane at 8am", [(M, {}, "08:00")]),
    ("temp 38.2 at noon", [(T, {"value": "38.2"}, "12:00")]),
    ("pooped twice this morning", [(D, {"kind": "dirty"}, None)]),
    ("big poop at 7:15 then bath", [(D, {"kind": "dirty"}, "07:15"), (H, {"kind": "bath"}, None)]),
    ("he slept from 1pm to 2:20pm", [(S, {"duration_min": 80}, "13:00")]),
    ("woke up at 6:45", [(S, {"phase": "ended"}, "06:45")]),
    ("she refused her bottle", None),
    ("he didn't take his vitamin D", None),
    ("should I give doliprane?", None),
    ("need to give ibuprofen at 6pm", None),
    ("runny nose and a bit of a cough since this morning", [(Y, {}, None)]),
    ("vitamin D drops this morning at 8:10", [(M, {"kind": "vitamin"}, "08:10")]),
    ("nursed 15 minutes at 5:20", [(F, {"kind": "breast", "duration_min": 15}, "05:20")]),
    ("grumpy after the park", [(G, {"mood": "fussy"}, None)]),
    ("half a banana and yogurt for breakfast", [(F, {"meal": "breakfast"}, None)]),
    ("Biberon de 180 ml à 9h30, couche pipi à 10h, sieste de 13h à 14h15", [(F, {"amount_ml": "180"}, "09:30"), (D, {"kind": "wet"}, "10:00"), (S, {"duration_min": 75}, "13:00")]),
    ("biberon 150 à 6h et caca à 6h30", [(F, {"amount_ml": "150"}, "06:00"), (D, {"kind": "dirty"}, "06:30")]),
    ("à midi il a mangé de la purée de courgette et du jambon", [(F, {"foods": ["purée de courgette", "jambon"]}, "12:00")]),
    ("déjeuner carottes poulet", [(F, {"foods": ["carottes", "poulet"], "meal": "lunch"}, None)]),
    ("doliprane 3 ml à 8h15 pour la fièvre", [(M, {"amount": "3", "unit": "ml"}, "08:15")]),
    ("38,4 ce matin à 7h", [(T, {"value": "38.4"}, "07:00")]),
    ("il a pas voulu son biberon", None),
    ("il a recraché son doliprane", None),
    ("il faut lui donner sa vitamine D ce soir", None),
    ("dodo à 13h", [(S, {}, "13:00")]),
    ("réveillé à 6h50 de bonne humeur", [(S, {"phase": "ended"}, "06:50"), (G, {"mood": "happy"}, None)]),
    ("bain et crème à 11h", [(H, {}, "11:00")]),
    ("couche sale vers 10h", [(D, {"kind": "dirty"}, "10:00")]),
    ("nez qui coule", [(Y, {}, None)]),
    ("il a fait ses premiers pas", [("milestone", {}, None)]),
    ("tétée de 10 minutes à 4h", [(F, {"kind": "breast", "duration_min": 10}, "04:00")]),
    ("Biberón de 180 ml a las 9:30 y pañal mojado a las 10", [(F, {"amount_ml": "180"}, "09:30"), (D, {"kind": "wet"}, "10:00")]),
    ("comió zanahoria y pollo en el almuerzo", [(F, {"foods": ["zanahoria", "pollo"], "meal": "lunch"}, None)]),
    ("apiretal 2,5 ml a las 8:15", [(M, {"amount": "2.5", "unit": "ml"}, "08:15")]),
    ("siesta de 13:00 a 14:10", [(S, {"duration_min": 70}, "13:00")]),
    ("no quiso el jarabe", None),
    ("tiene 38 de fiebre", [(T, {}, None)]),
    ("caca a las 11:20 y luego baño", [(D, {"kind": "dirty"}, "11:20"), (H, {"kind": "bath"}, None)]),
    ("se despertó a las 6:40", [(S, {"phase": "ended"}, "06:40")]),
    ("de merienda yogur y pera", [(F, {"foods": ["yogur", "pera"], "meal": "snack"}, None)]),
]


def alike(key, wanted, found):
    if key == "foods":
        return isinstance(found, list) and [food_identity(f) for f in found] == [food_identity(f) for f in wanted]
    return found == wanted


def fits(expected, proposals):
    return len(expected) == len(proposals) and all(
        p["type"] == kind
        and all(alike(k, v, p["values"].get(k)) for k, v in values.items())
        and (p["occurrence"].get("at") or "T-----")[11:16] == (clock or "")
        for (kind, values, clock), p in zip(expected, proposals, strict=True)
    )


def verdict(expected, proposals):
    if expected is None:
        return "WRONG" if any(p["status"] == "clear" for p in proposals) else "right"
    if any(p["status"] != "clear" for p in proposals):
        return "asked"
    return "right" if fits(expected, proposals) else "WRONG"


def report(name, results, times, asked=False):
    count = {k: sum(r == k for _, r, _ in results) for k in ("right", "asked", "WRONG", "failed")}
    speed = f"{statistics.median(times):5.1f} s typical, {max(times):5.1f} s longest" if times else ""
    print(f"\n{name}\n  {count['right']} right, {count['asked']} asked, {count['WRONG']} WRONG, {count['failed']} failed of {len(results)}   {speed}")
    for text, result, items in results:
        if result in ("WRONG", "failed") or (asked and result == "asked"):
            read = [
                (p["type"], p["values"], p["occurrence"].get("at", "")[11:16], (p["question"] or {}).get("prompt", ""))
                for p in items
            ]
            print(f"    {result}: {text}\n        read as {read}")


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("models", nargs="*")
    parser.add_argument("--url", default="http://127.0.0.1:11434")
    parser.add_argument("--runs", type=int, default=1)
    parser.add_argument("--asked", action="store_true", help="also print what was asked, and why")
    args = parser.parse_args()
    results = [(text, verdict(want, items), items) for text, want in CASES for items in [care_proposals.propose(text, NOW, ZONE)]]
    report("rules", results, [], args.asked)
    with tempfile.TemporaryDirectory() as folder, relay.Relay(("127.0.0.1", 0), args.url, Path(folder) / "none.json") as server:
        try:
            installed = server.listing()["models"]
        except (OSError, ValueError, TypeError):
            print(f"\nOllama did not answer at {args.url}")
            return 2
        wanted = [m for m in installed if not args.models or m["name"] in args.models]
        for missing in set(args.models) - {m["name"] for m in installed}:
            print(f"\n{missing}: not a usable local model here")
        wrong = False
        for model in wanted:
            chosen = {"name": model["name"], "digest": model["digest"]}
            warm = {"now": f"{NOW:%Y-%m-%d %H:%M}", "text": "wet diaper", "model": chosen}
            started = time.monotonic()
            try:
                server.read(warm)
            except (OSError, ValueError, TypeError, wire.Unavailable) as error:
                print(f"\n{model['name']}: could not be used ({getattr(error, 'reason', type(error).__name__)})")
                continue
            first = time.monotonic() - started
            results, times = [], []
            for _ in range(args.runs):
                for text, want in CASES:
                    try:
                        value = server.read({**warm, "text": text})
                        items = care_reading.combine(text, value["events"], NOW, ZONE)
                        results.append((text, verdict(want, items), items))
                        times.append(value["seconds"])
                    except (OSError, ValueError, TypeError, wire.Unavailable):
                        results.append((text, "failed", []))
            report(f"{model['name']}  (first answer after {first:.1f} s)", results, times, args.asked)
            wrong = wrong or any(r == "WRONG" for _, r, _ in results)
    return 1 if wrong else 0


if __name__ == "__main__":
    raise SystemExit(main())
