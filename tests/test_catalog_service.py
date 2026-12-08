"""Tests for local and HTTP catalog loading, downloads and timeouts."""

from __future__ import annotations

import hashlib
import json
import tempfile
import threading
import unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from PySide6.QtCore import QCoreApplication, QEvent, QEventLoop, QTimer
from PySide6.QtWidgets import QApplication

from core.catalog import load_catalog_file
from core.catalog_service import CatalogService, sha256_file
from core.character_loader import CharacterLoader
from core.pack_installer import PackInstaller

PROJECT_ROOT = Path(__file__).resolve().parents[1]
SAMPLE = PROJECT_ROOT / "catalog" / "catalog.json"
SAMPLE_PACK = PROJECT_ROOT / "catalog" / "packs" / "original_mochi.zip"


class _TestHTTPServer:
    """A small local HTTP server with a deliberately stalled route."""

    def __init__(self, routes: dict[str, bytes]) -> None:
        self.routes = dict(routes)
        self.stall_event = threading.Event()
        self._httpd: ThreadingHTTPServer | None = None
        self._thread: threading.Thread | None = None

    def start(self) -> str:
        fixture = self

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, format: str, *args: object) -> None:
                pass

            def do_GET(self) -> None:
                path = self.path.split("?", 1)[0]
                if path == "/stall":
                    # Accept the connection, but send no headers or body.
                    fixture.stall_event.wait(5)
                body = fixture.routes.get(path)
                try:
                    if body is None:
                        self.send_error(404, "Not Found")
                        return
                    self.send_response(200)
                    content_type = (
                        "application/json" if path.endswith(".json") else "application/zip"
                    )
                    self.send_header("Content-Type", content_type)
                    self.send_header("Content-Length", str(len(body)))
                    self.end_headers()
                    self.wfile.write(body)
                except OSError:
                    pass

        self._httpd = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self._httpd.daemon_threads = True
        self._thread = threading.Thread(target=self._httpd.serve_forever, daemon=True)
        self._thread.start()
        host, port = self._httpd.server_address[:2]
        return f"http://{host}:{port}"

    def close(self) -> None:
        self.stall_event.set()
        if self._httpd is not None:
            self._httpd.shutdown()
            self._httpd.server_close()
        if self._thread is not None:
            self._thread.join(2)


class CatalogServiceTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self) -> None:
        self._temp = tempfile.TemporaryDirectory()
        self.root = Path(self._temp.name)
        self.service = CatalogService(download_root=self.root / "downloads")

    def tearDown(self) -> None:
        self.service.cancel()
        # Let queued reply deletions finish before the next test creates a new manager.
        QCoreApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)
        self._temp.cleanup()

    def _wait(self, signal, timeout_ms: int = 5000):
        loop = QEventLoop()
        result: dict = {}

        def capture(*args) -> None:
            result["args"] = args
            loop.quit()

        signal.connect(capture)
        QTimer.singleShot(timeout_ms, loop.quit)
        loop.exec()
        signal.disconnect(capture)
        return result.get("args")

    def _start_server(self, routes: dict[str, bytes]) -> tuple[str, _TestHTTPServer]:
        server = _TestHTTPServer(routes)
        base = server.start()
        self.addCleanup(server.close)
        return base, server

    def _short_timeout_service(self) -> CatalogService:
        self.service.cancel()
        self.service = CatalogService(
            download_root=self.root / "downloads",
            request_timeout_ms=250,
        )
        return self.service

    @staticmethod
    def _http_catalog(entry: dict) -> bytes:
        return json.dumps(
            {
                "schema": 1,
                "name": "HTTP test catalog",
                "packs": [entry],
            }
        ).encode("utf-8")

    def _http_entry(self, download: str, pack: bytes | None = None) -> dict:
        body = pack if pack is not None else b"x"
        return {
            "id": "http_mochi",
            "name": "HTTP Mochi",
            "universe": "Test",
            "description": "HTTP test pack",
            "author": "Tests",
            "version": "1.0.0",
            "license": "Test",
            "download": download,
            "sha256": hashlib.sha256(body).hexdigest(),
            "size": len(body),
        }

    def test_local_catalog_loads(self) -> None:
        self.service.load(SAMPLE)
        args = self._wait(self.service.catalog_loaded)
        self.assertIsNotNone(args)
        self.assertEqual(len(args[0].entries), 7)

    def test_local_download_verifies_checksum_and_installs(self) -> None:
        catalog = load_catalog_file(SAMPLE)
        entry = catalog.entries[0]
        self.service.download(entry)
        result = self._wait(self.service.download_finished)
        self.assertIsNotNone(result)
        entry_id, path = result
        self.assertEqual(entry_id, entry.id)
        downloaded = Path(path)
        self.assertTrue(downloaded.is_file())
        self.assertEqual(sha256_file(downloaded), entry.sha256)

        install_root = self.root / "installed"
        installer = PackInstaller(CharacterLoader([install_root]), install_root)
        installed = installer.install_archive(downloaded, set())
        self.assertTrue(installed.success)
        downloaded.unlink(missing_ok=True)

    def test_checksum_mismatch_is_rejected_and_file_removed(self) -> None:
        catalog = load_catalog_file(SAMPLE)
        entry = catalog.entries[0]
        bad_entry = type(entry)(
            id=entry.id,
            name=entry.name,
            universe=entry.universe,
            description=entry.description,
            author=entry.author,
            version=entry.version,
            license=entry.license,
            download_url=entry.download_url,
            sha256="0" * 64,
            size=entry.size,
            preview_url=entry.preview_url,
            tags=entry.tags,
        )
        self.service.download(bad_entry)
        result = self._wait(self.service.download_failed)
        self.assertIsNotNone(result)
        self.assertIn("checksum", result[1].lower())
        downloads = self.root / "downloads"
        self.assertEqual(list(downloads.glob("*.zip")), [])

    def test_http_catalog_loads_and_download_verifies(self) -> None:
        pack = SAMPLE_PACK.read_bytes()
        entry = self._http_entry("packs/http_mochi.zip", pack)
        base, _server = self._start_server(
            {
                "/catalog.json": self._http_catalog(entry),
                "/packs/http_mochi.zip": pack,
            }
        )

        self.service.load(f"{base}/catalog.json")
        args = self._wait(self.service.catalog_loaded)
        self.assertIsNotNone(args)
        catalog = args[0]
        self.assertEqual(catalog.name, "HTTP test catalog")
        self.assertEqual(catalog.entries[0].download_url, f"{base}/packs/http_mochi.zip")

        self.service.download(catalog.entries[0])
        result = self._wait(self.service.download_finished)
        self.assertIsNotNone(result)
        entry_id, path = result
        self.assertEqual(entry_id, "http_mochi")
        downloaded = Path(path)
        self.assertTrue(downloaded.is_file())
        self.assertEqual(downloaded.stat().st_size, len(pack))
        self.assertEqual(sha256_file(downloaded), entry["sha256"])

    def test_http_catalog_timeout_has_clear_error(self) -> None:
        base, _server = self._start_server({})
        service = self._short_timeout_service()
        service.load(f"{base}/stall")
        result = self._wait(service.catalog_failed, timeout_ms=3000)
        self.assertIsNotNone(result)
        message = result[0].lower()
        self.assertIn("catalog", message)
        self.assertIn("request timed out", message)
        self.assertIn("catalog url", message)

    def test_http_download_timeout_has_clear_error(self) -> None:
        entry = self._http_entry("/stall")
        base, _server = self._start_server(
            {"/catalog.json": self._http_catalog(entry)}
        )
        service = self._short_timeout_service()
        service.load(f"{base}/catalog.json")
        args = self._wait(service.catalog_loaded)
        self.assertIsNotNone(args)

        service.download(args[0].entries[0])
        result = self._wait(service.download_failed, timeout_ms=3000)
        self.assertIsNotNone(result)
        message = result[1].lower()
        self.assertIn("download", message)
        self.assertIn("request timed out", message)
        self.assertIn("no data", message)
        self.assertEqual(list((self.root / "downloads").glob("*.zip")), [])

    def test_http_errors_include_status_code(self) -> None:
        entry = self._http_entry("missing.zip")
        base, _server = self._start_server(
            {"/catalog.json": self._http_catalog(entry)}
        )

        self.service.load(f"{base}/missing.json")
        result = self._wait(self.service.catalog_failed)
        self.assertIsNotNone(result)
        self.assertIn("HTTP 404", result[0])

        self.service.load(f"{base}/catalog.json")
        args = self._wait(self.service.catalog_loaded)
        self.assertIsNotNone(args)
        self.service.download(args[0].entries[0])
        result = self._wait(self.service.download_failed)
        self.assertIsNotNone(result)
        self.assertIn("HTTP 404", result[1])


if __name__ == "__main__":
    unittest.main()
