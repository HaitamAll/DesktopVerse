# DesktopVerse Community Catalog

This folder is a static catalog and a local sample. The Discover page reads it,
downloads a selected ZIP, checks its SHA-256 and size, then passes it to the
normal pack validator and installer.

The sample lists the seven bundled packs. A real community host can replace
`catalog.json` and the `packs/` and `previews/` folders without changing the
application.

## Run locally

The app uses `catalog/catalog.json` by default. To test another catalog without
editing code:

```bash
DESKTOPVERSE_CATALOG_URL=https://example.com/desktopverse/catalog.json \
  .venv/Scripts/python.exe main.py
```

The source can also be a local file path or a `file://` URL. The value is read
when the Discover page is created.

## Format

```json
{
  "schema": 1,
  "name": "DesktopVerse Community",
  "updated": "2026-12-08",
  "packs": [
    {
      "id": "animals_ash",
      "name": "Ash",
      "universe": "Animals",
      "description": "A silver tabby.",
      "author": "LuizMelo",
      "version": "1.0.0",
      "license": "See pack credits",
      "download": "packs/animals_ash.zip",
      "sha256": "cf35826db67d1ceb38990163c283e6251a34f044a4596da07d47792a52389144",
      "size": 48606,
      "preview": "previews/animals_ash.png",
      "tags": ["animals"]
    }
  ]
}
```

Rules:

- `schema` must be `1`.
- `packs` must be a non-empty list with unique IDs.
- `download` and optional `preview` are relative to the catalog URL, or can be
  absolute `https://` or `file://` URLs.
- `sha256` must be 64 hexadecimal characters. The app refuses a download whose
  checksum or byte size does not match.
- `size` is the exact ZIP byte size and is limited to 250 MB.
- IDs use letters, numbers, `_` and `-`.
- A ZIP must contain one pack: either `character.json` at the archive root, or
  one folder that contains it. Path traversal, absolute paths, symbolic links,
  more than 20,000 files and more than 500 MB uncompressed are rejected.

The catalog never contains executable code.

Catalog requests time out after 15 seconds. A download times out after 15
seconds without receiving data; an active download may take longer. The
Discover page shows a clear timeout or HTTP error, such as `HTTP 404 Not
Found`.

## Build the sample catalog

After adding or changing packs:

```bash
.venv/Scripts/python.exe tools/build_catalog.py
```

This validates every pack through `CharacterLoader`, writes
`catalog/packs/<id>.zip`, copies previews, computes SHA-256 and sizes, and
rewrites `catalog.json`.

## Validate before publishing

```bash
# One folder or ZIP
.venv/Scripts/python.exe tools/validate_pack.py characters/animals/ash

# Catalog schema
.venv/Scripts/python.exe tools/validate_catalog.py catalog/catalog.json

# Schema plus local size and SHA-256 checks
.venv/Scripts/python.exe tools/validate_catalog.py catalog/catalog.json --verify-files
```

Use `--json` for CI and `--strict` to fail on loader warnings such as an
unreachable animation.

## Hosting

Upload the whole `catalog` folder to a static host. Keep the relative links
intact. HTTPS is recommended. The application does not run downloaded files:
it only extracts PNG/JSON pack data and validates it.

## Install flow

1. `CatalogService` loads and parses the catalog.
2. A click downloads the ZIP to the writable `data/downloads` folder.
3. The size and SHA-256 are checked; a mismatch deletes the file.
4. `PackInstaller` extracts it safely and validates it with the same loader as
   local packs.
5. The downloaded archive is deleted after installation.
6. The existing library, SQLite collection and activation rules take over.

## Tests

`tests/test_catalog.py`, `tests/test_pack_archive.py` and
`tests/test_catalog_service.py` cover schema validation, duplicate IDs, unsafe
paths, symlinks, checksum mismatch, local downloads, HTTP catalog and download
success, HTTP status errors, request timeouts, stalled responses and archive
installation.
