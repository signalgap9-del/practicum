"""Deterministic toy agent used to demonstrate the external-CLI provider contract.

This is not model intelligence and is not a benchmark solver.  It exists so a
fresh checkout can exercise the plumbing without a vendor CLI, API key, or
network access.  Real agents should implement the same contract: edit files in
the supplied disposable workspace and exit.
"""

from __future__ import annotations

import argparse
from pathlib import Path


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--workspace", required=True, type=Path)
    args = parser.parse_args()

    target = args.workspace / "Dockerfile"
    if not target.is_file():
        raise SystemExit("fake external agent only demonstrates the Dockerfile fixture")

    text = target.read_text(encoding="utf-8")
    text = text.replace("FROM python:latest", "FROM python:3.12-slim")
    if "EXPOSE 8080" not in text:
        text = text.replace(
            'CMD ["python","app.py"]',
            'EXPOSE 8080\nUSER app\nCMD ["python","app.py"]',
        )
    target.write_text(text, encoding="utf-8")
    print("fake external agent repaired the Dockerfile fixture")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
