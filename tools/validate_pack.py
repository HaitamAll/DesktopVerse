"""Validate one or more DesktopVerse character packs.

Run:
    .venv/Scripts/python.exe tools/validate_pack.py path/to/pack
    .venv/Scripts/python.exe tools/validate_pack.py path/to/pack.zip --strict --json

A folder or ZIP is accepted.  ZIPs are extracted with the same safe extractor
used by the installer.  The existing CharacterLoader does the actual
validation; no second pack format is invented here.
"""

from __future__ import annotations

import argparse
import json
import sys
import tempfile
from pathlib import Path
from typing import Any

PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from core.character_loader import CharacterLoader, PackError  # noqa: E402
from core.pack_archive import ArchiveError, safe_extract_zip  # noqa: E402


def validate(path: Path) -> dict[str, Any]:
    path = Path(path).expanduser().resolve()
    result: dict[str, Any] = {
        "path": str(path),
        "valid": False,
        "error": "",
        "id": None,
        "name": None,
        "animations": [],
        "frame_size": None,
        "warnings": [],
    }
    if not path.exists():
        result["error"] = "Path does not exist."
        return result

    try:
        if path.is_dir():
            character, issues = CharacterLoader([]).load_pack(path)
        elif path.suffix.lower() == ".zip":
            with tempfile.TemporaryDirectory(prefix="desktopverse-validate-") as temp:
                root = safe_extract_zip(path, Path(temp))
                character, issues = CharacterLoader([]).load_pack(root)
        else:
            result["error"] = "Expected a character folder or a .zip archive."
            return result
    except (PackError, ArchiveError) as exc:
        result["error"] = str(exc)
        return result

    result.update(
        {
            "valid": True,
            "id": character.id,
            "name": character.name,
            "animations": list(character.animations),
            "frame_size": list(character.frame_size),
            "warnings": [issue.message for issue in issues],
        }
    )
    return result


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Validate DesktopVerse character packs")
    parser.add_argument("paths", nargs="+", type=Path, help="Pack folder or ZIP")
    parser.add_argument("--json", action="store_true", help="Print machine-readable results")
    parser.add_argument("--strict", action="store_true", help="Fail on loader warnings too")
    args = parser.parse_args(argv)

    reports = []
    exit_code = 0
    for path in args.paths:
        report = validate(path)
        reports.append(report)
        if not report["valid"] or (args.strict and report["warnings"]):
            exit_code = 1

        if args.json:
            continue
        if report["valid"]:
            print(f"OK   {report['path']}")
            print(f"     {report['name']} ({report['id']}) · {len(report['animations'])} clip(s)")
            print(f"     frame size {report['frame_size']}")
            for warning in report["warnings"]:
                print(f"     warning: {warning}")
        else:
            print(f"FAIL {report['path']}\n     {report['error']}")

    if args.json:
        print(json.dumps(reports, indent=2))
    return exit_code


if __name__ == "__main__":
    raise SystemExit(main())
