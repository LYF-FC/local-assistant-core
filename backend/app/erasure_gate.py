"""Spec 142: what the API's container runs first when the erase guard is used. It starts the API only after a clean check.

    python -m app.erasure_gate <record> <command ...>

It is the container's entrypoint, so it also runs when Docker itself starts the container again, after a crash or a
restart of the computer, where Compose's start order does not apply. It uses the API's own restricted database role.

After a refusal this process does not ask again: it stays closed until its container starts anew. That is no lock. Any new
start, by the operator or by Docker, checks again and opens the API when the reason has gone. A restored database needs
more than ``reconcile`` before anyone may sign in, such as the end of the restored sessions. So the operator stops the
container before any repair: a stopped container also stays stopped when Docker restarts.
"""

import os
import signal
import sys
import time
from pathlib import Path

from app import care_erasure
from app.db import engine

UNREACHABLE = 4  # the one answer worth asking again: after a restart the database may come up later
CLOSED = (
    "Closed. Stop Butler before you repair anything: a restart checks again and can open it. "
    "Start it only after the last recovery step."
)


def main(argv: list[str]) -> int:
    if len(argv) < 2:
        print("Use: <record> <command ...>", file=sys.stderr)
        return 2
    # The first process of a container ignores a stop signal unless it asks for it.
    signal.signal(signal.SIGTERM, lambda *_: sys.exit(143))
    told = ""
    while True:
        code, said = care_erasure.check(Path(argv[0]), trail=False)
        if code == 0:
            break
        if said != told:
            print(said, file=sys.stderr, flush=True)
            told = said
        if code != UNREACHABLE:
            print(CLOSED, file=sys.stderr, flush=True)
            while True:
                signal.pause()
        time.sleep(2)
    engine.dispose()
    os.execvp(argv[1], argv[1:])  # nosec B606


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
