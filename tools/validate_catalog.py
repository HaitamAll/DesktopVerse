"""Validate a community catalog and optionally verify its local files.

Run:
    .venv/Scripts/python.exe tools/validate_catalog.py catalog/catalog.json
    .venv/Scripts/python.exe tools/validate_catalog.py catalog/catalog.json --verify-files

Schema validation always runs.  ``--verify-files`` checks local file URLs for
size and SHA-256.  Remote URLs are reported as skipped because this CLI does
not download packs.
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any

from PySide6.QtCore import QUrl

PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from core.catalog import CatalogError, load_catalog_file  # noqa: E402
from core.catalog_service import sha256_file  # noqa: E402


def verify_file(entry, label: str) -> dict[str, Any]:
    check: dict[str, Any] = {"label": label, "status": "skipped", "message": ""}
    url = QUrl(entry.download_url if label == "download" else entry.preview_url or "")
    if not url.isLocalFile():
        check["message"] = "Remote URL; not downloaded by this validator."
        return check
    path = Path(url.toLocalFile())
    if not path.is_file():
        check.update(status="missing", message=str(path))
        return check
    check["path"] = str(path)
    if label == "download":
        actual_size = path.stat().st_size
        if actual_size != entry.size:
            check.update(
                status="size-mismatch",
                message=f"Expected {entry.size} bytes, found {actual_size}.",
            )
            return check
        actual_hash = sha256_file(path)
        if actual_hash.lower() != entry.sha256.lower():
            check.update(status="checksum-mismatch", message=actual_hash)
            return check
    check["status"] = "ok"
    return check


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Validate a DesktopVerse catalog")
    parser.add_argument("catalog", type=Path)
    parser.add_argument("--verify-files", action="store_true")
    parser.add_argument("--json", action="store_true")
    args = parser.parse_args(argv)

    try:
        catalog = load_catalog_file(args.catalog)
    except CatalogError as exc:
        if args.json:
            print(json.dumps({"valid": False, "error": str(exc)}, indent=2))
        else:
            print(f"FAIL {args.catalog}\n     {exc}")
        return 1

    reports = []
    valid = True
    for entry in catalog.entries:
        checks = []
        if args.verify_files:
            checks.append(verify_file(entry, "download"))
            if entry.preview_url:
                checks.append(verify_file(entry, "preview"))
            if any(check["status"] not in ("ok", "skipped") for check in checks):
                valid = False
        reports.append(
            {
                "id": entry.id,
                "name": entry.name,
                "download": entry.download_url,
                "checks": checks,
            }
        )

    payload = {
        "valid": valid,
        "name": catalog.name,
        "updated": catalog.updated,
        "entries": reports,
    }
    if args.json:
        print(json.dumps(payload, indent=2))
    else:
        print(f"{'OK' if valid else 'FAIL'} {args.catalog}")
        print(f"     {catalog.name} · {len(catalog.entries)} entries · updated {catalog.updated}")
        for report in reports:
            if not args.verify_files:
                print(f"     {report['id']}: {report['name']}")
                continue
            statuses = ", ".join(f"{check['label']}={check['status']}" for check in report["checks"])
            print(f"     {report['id']}: {statuses}")
            for check in report["checks"]:
                if check["status"] not in ("ok", "skipped"):
                    print(f"       {check['label']}: {check['message']}")
    return 0 if valid else 1


if __name__ == "__main__":
    raise SystemExit(main())
