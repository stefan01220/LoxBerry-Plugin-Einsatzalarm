#!/usr/bin/env python3
# Einsatzalarm für BlaulichtSMS. © 2026 Stefan Regenfelder
"""Aufruf: einsatzalarm.py daemon | einsatzalarm.py <befehl>  (JSON über stdin)"""
import json
import os
import sys

BIN = os.path.dirname(os.path.realpath(__file__))
sys.path.insert(0, BIN)

from ea.config import Paths  # noqa: E402


def main():
    command = sys.argv[1] if len(sys.argv) == 2 else ""
    paths = Paths.from_env(BIN)
    if command == "daemon":
        from ea.service import main as serve
        serve(paths)
        return
    from ea.commands import run
    try:
        data = json.loads(sys.stdin.buffer.read(200000).decode("utf-8") or "{}")
    except ValueError:
        data = None
    sys.stdout.buffer.write(json.dumps(run(command, data, paths), ensure_ascii=False).encode("utf-8"))


if __name__ == "__main__":
    main()
