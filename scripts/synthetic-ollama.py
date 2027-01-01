#!/usr/bin/env python3
"""An invented Ollama for the childcare model browser test (spec 143). CI only: fixed answers to fixed sentences.

  python3 -B scripts/synthetic-ollama.py [port]

It holds one local model, one cloud model and one embedding model. ``POST /synthetic/add`` adds another local model,
as the owner would with ``ollama pull``. It never runs a model and keeps nothing.
"""

import json
import sys
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer


def model(name, letter, **more):
    details = {"format": "gguf", "parameter_size": "35B", "quantization_level": "Q4_K_M"}
    return {"name": name, "digest": letter * 64, "size": 22_400_000_000, "details": details, **more}


MODELS = [
    model("qwen4:synthetic", "a"),
    model("huge:cloud", "b", remote_host="https://example.test"),
    model("embed:small", "c"),
]
NEW = model("someone/brand-new:12b", "d")


def event(quote, kind_of, **more):
    return {"quote": quote, "type": kind_of, "happened": "yes", **more}


ANSWERS = {
    "synthetic pear and rice at lunch wet diaper at 0:05": [
        event("synthetic pear and rice at lunch", "feeding", meal="lunch", foods=["synthetic pear", "rice"]),
        event("wet diaper at 0:05", "diaper", kind="wet", time="00:05"),
    ],
    "Carrots and chicken at lunch and a wet diaper at 10": [
        event("Carrots and chicken at lunch", "feeding", meal="lunch", foods=["Carrots", "chicken"]),
        event("a wet diaper at 10", "diaper", kind="wet", time="10:00"),
    ],
    "biberon de 180 ml à 9h30 et sieste de 10h à 11h30": [
        event("biberon de 180 ml à 9h30", "feeding", kind="bottle", amount=180, unit="ml", time="09:30"),
        event("sieste de 10h à 11h30", "sleep", part="nap", time="10:00", end_time="11:30"),
    ],
    "le di 2,5 ml de apiretal a las 8:15 y luego comió pera": [
        event("le di 2,5 ml de apiretal a las 8:15", "medicine", name="apiretal", amount=2.5, unit="ml", time="08:15"),
        event("comió pera", "feeding", kind="solid", foods=["pera"]),
    ],
}


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def reply(self, value, status=200):
        data = json.dumps(value).encode()
        self.send_response(status)
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        try:
            self.wfile.write(data)
        except OSError:
            pass

    def do_GET(self):
        found = {"/api/tags": {"models": MODELS}, "/api/ps": {"models": [{**MODELS[0], "context_length": 65536}]}}
        self.reply(found.get(self.path, {}), 200 if self.path in found else 404)

    def do_POST(self):
        length = int(self.headers.get("Content-Length") or 0)
        body = json.loads(self.rfile.read(length)) if length else {}
        if self.path == "/synthetic/add":
            if NEW not in MODELS:
                MODELS.append(NEW)
            return self.reply({"added": NEW["name"]})
        if self.path == "/api/show":
            embeds = body.get("model") == "embed:small"
            return self.reply({"capabilities": ["embedding"] if embeds else ["completion", "thinking"]})
        if self.path != "/api/chat":
            return self.reply({}, 404)
        text = json.loads(body["messages"][-1]["content"])["text"]
        if text.startswith("slow "):
            time.sleep(40)
        content = json.dumps({"events": ANSWERS.get(text, [])})
        self.reply(
            {
                "model": body["model"],
                "done": True,
                "done_reason": "stop",
                "message": {"role": "assistant", "content": content},
            }
        )


if __name__ == "__main__":
    # The relay reaches it from a container, so it listens beyond loopback: only on a disposable CI machine.
    ThreadingHTTPServer(("0.0.0.0", int(sys.argv[1]) if len(sys.argv) > 1 else 11434), Handler).serve_forever()
