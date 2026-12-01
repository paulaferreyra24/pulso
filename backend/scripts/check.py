"""Runs every quality gate CI runs, in the same order.

Usage (from backend/, with the virtualenv active or via its python):
    python scripts/check.py           # everything
    python scripts/check.py --fast    # skip integration tests (they need `docker compose up -d db`)
"""

import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
BIN = Path(sys.executable).parent  # the virtualenv's Scripts/ or bin/


def tool(name: str) -> str:
    found = shutil.which(name, path=str(BIN)) or shutil.which(name)
    if not found:
        raise SystemExit(f"{name} not found; install dev dependencies: pip install -e .[dev]")
    return found


def main() -> int:
    fast = "--fast" in sys.argv
    steps = [
        ("format", [tool("ruff"), "format", "--check", "."]),
        ("lint", [tool("ruff"), "check", "."]),
        ("types", [tool("mypy")]),
        ("layer contracts", [tool("lint-imports")]),
        ("tests", [tool("pytest"), "-q", *(["-m", "not integration"] if fast else [])]),
    ]
    for name, cmd in steps:
        print(f"\n-- {name} --", flush=True)
        if subprocess.run(cmd, cwd=ROOT).returncode != 0:
            print(f"\nFAILED: {name}")
            return 1
    print("\nOK: all checks passed")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
