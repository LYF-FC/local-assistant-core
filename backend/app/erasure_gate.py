"""Spec 142: what the API container runs first when the erase guard is used. It starts the API only after a yes.

It is the container's entrypoint, so it also runs when Docker itself starts the container again, after a crash or a
restart of the computer, where Compose's start order does not apply. Only the standard library: the guard's own health
check uses it every few seconds.

    python -m app.erasure_gate ask                  exit 0 on a yes
    python -m app.erasure_gate start <command ...>  waits for the guard, then becomes the command
"""

import os
import socket
import sys
import time

PORT = 8091
OK, REFUSED = b"ok\n", b"refused\n"
WAIT = 60


def ask(host: str, port: int = PORT) -> bytes:
    """The guard's answer, or nothing when it cannot be reached or stops halfway."""
    try:
        with socket.create_connection((host, port), timeout=30) as link:
            answer = b""
            while len(answer) < 16 and (part := link.recv(16)):
                answer += part
            return answer
    except OSError:
        return b""


def main(argv: list[str]) -> int:
    if argv == ["ask"]:
        return 0 if ask("127.0.0.1") == OK else 1
    if len(argv) < 2 or argv[0] != "start":
        print("Use: ask, or start <command ...>", file=sys.stderr)
        return 2
    end = time.monotonic() + WAIT
    # After a restart of the computer the guard may come up later than this container.
    while not (answer := ask("erasure_guard")) and time.monotonic() < end:
        time.sleep(1)
    if answer != OK:
        said = "said no; see its log" if answer else "did not answer"
        print(f"Butler does not start: the erase guard {said}.", file=sys.stderr)
        return 1
    os.execvp(argv[1], argv[1:])  # nosec B606 - the command of the Compose file


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
