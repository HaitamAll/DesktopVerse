"""DesktopVerse entry point.

Run with:
    .venv/Scripts/python.exe main.py
"""

from __future__ import annotations

import sys

MINIMUM_PYTHON = (3, 12)


def main() -> int:
    if sys.version_info < MINIMUM_PYTHON:
        print(
            f"DesktopVerse needs Python {MINIMUM_PYTHON[0]}.{MINIMUM_PYTHON[1]} or newer; "
            f"this is Python {sys.version.split()[0]}.",
            file=sys.stderr,
        )
        return 1

    try:
        from core.application import run
    except ImportError as exc:
        print(
            "DesktopVerse could not load its dependencies "
            f"({exc.name or exc}).\n\n"
            "From the project folder run:\n"
            "  python -m venv .venv\n"
            "  .venv\\Scripts\\activate\n"
            "  pip install -r requirements.txt\n",
            file=sys.stderr,
        )
        return 1

    return run(sys.argv)


if __name__ == "__main__":
    raise SystemExit(main())
