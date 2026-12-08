"""Build the community catalog from installed character packs.

Run:
    .venv/Scripts/python.exe tools/build_catalog.py

For every base pack (not generated palette variants), this writes a ZIP below
``catalog/packs``, copies its preview, computes SHA-256 and size, and writes
``catalog/catalog.json`` with relative URLs.  Upload the whole ``catalog``
folder to any static host, or open it locally.
"""

from __future__ import annotations

import argparse
import datetime as dt
import json
import shutil
import sys
import zipfile
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from core.catalog_service import sha256_file  # noqa: E402
from core.character_loader import CharacterLoader  # noqa: E402

SKIP_PARTS = {"__pycache__", ".git", ".DS_Store", "Thumbs.db"}


def build(packs_root: Path, out_dir: Path, *, license_label: str) -> dict:
    result = CharacterLoader([packs_root]).discover()
    if result.issues:
        for issue in result.issues:
            print(f"warning: {issue.source}: {issue.message}", file=sys.stderr)
    if not result.characters:
        raise SystemExit(f"No character packs found in {packs_root}")

    packs_dir = out_dir / "packs"
    previews_dir = out_dir / "previews"
    packs_dir.mkdir(parents=True, exist_ok=True)
    previews_dir.mkdir(parents=True, exist_ok=True)

    entries = []
    seen: set[str] = set()
    for character in result.characters:
        if character.variant_of or character.id in seen:
            continue
        seen.add(character.id)

        archive = packs_dir / f"{character.id}.zip"
        with zipfile.ZipFile(archive, "w", zipfile.ZIP_DEFLATED) as bundle:
            for source in sorted(character.directory.rglob("*")):
                if not source.is_file() or any(part in SKIP_PARTS for part in source.parts):
                    continue
                bundle.write(source, arcname=f"{character.id}/{source.relative_to(character.directory)}")

        preview_url = None
        preview_source = character.preview
        if preview_source is None and character.animations:
            preview_source = next(iter(character.animations.values())).frames[0]
        if preview_source is not None and preview_source.is_file():
            preview_target = previews_dir / f"{character.id}.png"
            shutil.copyfile(preview_source, preview_target)
            preview_url = f"previews/{preview_target.name}"

        entries.append(
            {
                "id": character.id,
                "name": character.name,
                "universe": character.universe,
                "description": character.description,
                "author": character.author,
                "version": character.version,
                "license": license_label,
                "download": f"packs/{archive.name}",
                "sha256": sha256_file(archive),
                "size": archive.stat().st_size,
                **({"preview": preview_url} if preview_url else {}),
                "tags": [character.universe.lower()],
            }
        )
        print(f"{character.id}: {archive.stat().st_size / 1024:.0f} KB")

    catalog = {
        "schema": 1,
        "name": "DesktopVerse Community",
        "updated": dt.date.today().isoformat(),
        "packs": entries,
    }
    out_dir.mkdir(parents=True, exist_ok=True)
    (out_dir / "catalog.json").write_text(
        json.dumps(catalog, indent=2, ensure_ascii=False) + "\n",
        encoding="utf-8",
    )
    print(f"Wrote {len(entries)} entries to {out_dir / 'catalog.json'}")
    return catalog


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Build a DesktopVerse catalog from character packs")
    parser.add_argument("--packs", type=Path, default=PROJECT_ROOT / "characters")
    parser.add_argument("--out", type=Path, default=PROJECT_ROOT / "catalog")
    parser.add_argument("--license", default="See pack credits")
    args = parser.parse_args(argv)
    build(args.packs, args.out, license_label=args.license)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
