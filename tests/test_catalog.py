"""Tests for the community catalog format."""

from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path

from core.catalog import CatalogError, load_catalog_file, parse_catalog

PROJECT_ROOT = Path(__file__).resolve().parents[1]
SAMPLE = PROJECT_ROOT / "catalog" / "catalog.json"


def entry(**overrides):
    data = {
        "id": "test_pack",
        "name": "Test Pack",
        "universe": "Community",
        "description": "A test pack.",
        "author": "Tester",
        "version": "1.2.3",
        "license": "CC0",
        "download": "packs/test_pack.zip",
        "sha256": "a" * 64,
        "size": 1024,
        "preview": "previews/test_pack.png",
        "tags": ["test"],
    }
    data.update(overrides)
    return data


def catalog(*packs):
    return {"schema": 1, "name": "Test Catalog", "packs": list(packs)}


class CatalogFormatTests(unittest.TestCase):
    def test_sample_catalog_loads(self) -> None:
        loaded = load_catalog_file(SAMPLE)
        self.assertEqual(len(loaded.entries), 7)
        self.assertTrue(loaded.name)
        self.assertTrue(loaded.entries[0].download_url.startswith("file:///"))

    def test_relative_urls_resolve_against_catalog(self) -> None:
        loaded = parse_catalog(
            catalog(entry()),
            base_url="https://example.com/community/catalog.json",
        )
        self.assertEqual(
            loaded.entries[0].download_url,
            "https://example.com/community/packs/test_pack.zip",
        )
        self.assertEqual(
            loaded.entries[0].preview_url,
            "https://example.com/community/previews/test_pack.png",
        )

    def test_schema_and_pack_list_are_required(self) -> None:
        with self.assertRaisesRegex(CatalogError, "schema"):
            parse_catalog({"schema": 2, "packs": [entry()]})
        with self.assertRaisesRegex(CatalogError, "packs"):
            parse_catalog({"schema": 1, "packs": []})

    def test_checksum_size_and_required_fields_are_validated(self) -> None:
        with self.assertRaisesRegex(CatalogError, "SHA-256"):
            parse_catalog(catalog(entry(sha256="bad")))
        with self.assertRaisesRegex(CatalogError, "size"):
            parse_catalog(catalog(entry(size=0)))
        with self.assertRaisesRegex(CatalogError, "'download'"):
            parse_catalog(catalog(entry(download="")))
        with self.assertRaisesRegex(CatalogError, "'name'"):
            parse_catalog(catalog(entry(name=None)))

    def test_duplicate_and_unsafe_ids_are_rejected(self) -> None:
        with self.assertRaisesRegex(CatalogError, "Duplicate"):
            parse_catalog(catalog(entry(), entry(name="Other")))
        with self.assertRaisesRegex(CatalogError, "unsafe 'id'"):
            parse_catalog(catalog(entry(id="../../escape")))

    def test_tags_must_be_non_empty_strings(self) -> None:
        with self.assertRaisesRegex(CatalogError, "tags"):
            parse_catalog(catalog(entry(tags=[1])))

    def test_reads_json_file_and_reports_bad_json(self) -> None:
        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp) / "catalog.json"
            path.write_text(json.dumps(catalog(entry())), encoding="utf-8")
            self.assertEqual(len(load_catalog_file(path).entries), 1)
            path.write_text("{not json", encoding="utf-8")
            with self.assertRaisesRegex(CatalogError, "Invalid catalog JSON"):
                load_catalog_file(path)


if __name__ == "__main__":
    unittest.main()
