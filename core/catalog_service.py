"""Catalog loading and pack downloads for the community catalog.

The service is deliberately separate from installation: it downloads a ZIP,
checks its size and SHA-256, then emits the local path.  The controller and the
existing PackInstaller validate and install the archive through the normal pack
rules.  Nothing here imports the pet runtime.
"""

from __future__ import annotations

import hashlib
import json
import logging
import shutil
import uuid
from pathlib import Path

from PySide6.QtCore import QFile, QObject, QTimer, QUrl, Signal
from PySide6.QtNetwork import QNetworkAccessManager, QNetworkReply, QNetworkRequest

from core.catalog import Catalog, CatalogEntry, CatalogError, parse_catalog
from core.paths import DATA_DIR

logger = logging.getLogger(__name__)

MAX_CATALOG_BYTES = 5 * 1024 * 1024
DEFAULT_REQUEST_TIMEOUT_MS = 15_000


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with Path(path).open("rb") as source:
        while chunk := source.read(1024 * 1024):
            digest.update(chunk)
    return digest.hexdigest()


class CatalogService(QObject):
    catalog_loaded = Signal(object)
    catalog_failed = Signal(str)
    download_started = Signal(str)
    download_progress = Signal(str, int, int)
    download_finished = Signal(str, str)
    download_failed = Signal(str, str)

    def __init__(
        self,
        parent: QObject | None = None,
        *,
        download_root: Path | None = None,
        request_timeout_ms: int = DEFAULT_REQUEST_TIMEOUT_MS,
    ) -> None:
        super().__init__(parent)
        self._manager = QNetworkAccessManager(self)
        self._download_root = Path(download_root or (DATA_DIR / "downloads"))
        self._request_timeout_ms = max(0, int(request_timeout_ms))
        self._catalog_reply: QNetworkReply | None = None
        self._catalog_source = ""
        self._download_reply: QNetworkReply | None = None
        self._download_file: QFile | None = None
        self._download_entry: CatalogEntry | None = None
        self._download_path: Path | None = None
        self._local_download_pending = False

        self._catalog_timer = QTimer(self)
        self._catalog_timer.setSingleShot(True)
        self._catalog_timer.timeout.connect(self._on_catalog_timeout)
        self._download_timer = QTimer(self)
        self._download_timer.setSingleShot(True)
        self._download_timer.timeout.connect(self._on_download_timeout)

    @property
    def source(self) -> str:
        return self._catalog_source

    @property
    def active_download_id(self) -> str | None:
        return self._download_entry.id if self._download_entry is not None else None

    def load(self, source: str | Path) -> None:
        self._cancel_catalog()
        self._catalog_source = str(source)
        local = _as_local_path(source)
        if local is not None:
            QTimer.singleShot(0, lambda: self._load_local(local))
            return
        url = QUrl(str(source))
        if not url.isValid() or url.scheme().lower() not in ("http", "https"):
            self.catalog_failed.emit("The catalog source is not a valid URL or file.")
            return
        reply = self._manager.get(QNetworkRequest(url))
        self._catalog_reply = reply
        reply.finished.connect(lambda: self._finish_catalog(reply))
        if self._request_timeout_ms:
            self._catalog_timer.start(self._request_timeout_ms)

    def _load_local(self, path: Path) -> None:
        try:
            if not path.is_file():
                raise CatalogError("The catalog file was not found.")
            if path.stat().st_size > MAX_CATALOG_BYTES:
                raise CatalogError("The catalog file is too large.")
            payload = path.read_text(encoding="utf-8")
            catalog = parse_catalog(
                json.loads(payload),
                base_url=path.resolve().as_uri(),
                source_url=str(path),
            )
        except (OSError, ValueError, CatalogError) as exc:
            self.catalog_failed.emit(str(exc))
            return
        self.catalog_loaded.emit(catalog)

    def _finish_catalog(self, reply: QNetworkReply) -> None:
        if reply is not self._catalog_reply:
            reply.deleteLater()
            return
        self._catalog_timer.stop()
        self._catalog_reply = None
        try:
            if reply.error() != QNetworkReply.NetworkError.NoError:
                self.catalog_failed.emit(self._network_error("Could not load the catalog", reply))
                return
            data = bytes(reply.readAll())
            if len(data) > MAX_CATALOG_BYTES:
                self.catalog_failed.emit("The catalog response is too large.")
                return
            catalog = parse_catalog(
                json.loads(data.decode("utf-8")),
                base_url=reply.url().toString(),
                source_url=reply.url().toString(),
            )
        except (UnicodeDecodeError, ValueError, CatalogError) as exc:
            self.catalog_failed.emit(f"Invalid catalog: {exc}")
            return
        finally:
            reply.deleteLater()
        self.catalog_loaded.emit(catalog)

    # -- downloads -----------------------------------------------------

    def download(self, entry: CatalogEntry) -> None:
        if self._download_entry is not None:
            self.download_failed.emit(entry.id, "Another download is already in progress.")
            return

        self._download_root.mkdir(parents=True, exist_ok=True)
        destination = self._download_root / f"{entry.id}-{uuid.uuid4().hex[:8]}.zip"
        self._download_entry = entry
        self._download_path = destination
        self.download_started.emit(entry.id)

        url = QUrl(entry.download_url)
        local = _as_local_path(url)
        if local is not None:
            self._local_download_pending = True
            QTimer.singleShot(0, lambda: self._copy_local(entry, local, destination))
            return

        if url.scheme().lower() not in ("http", "https"):
            self._fail_download(entry.id, "The download URL is not supported.")
            return

        file = QFile(str(destination))
        if not file.open(QFile.OpenModeFlag.WriteOnly):
            self._fail_download(entry.id, "Could not create the download file.")
            return
        self._download_file = file
        reply = self._manager.get(QNetworkRequest(url))
        self._download_reply = reply
        reply.readyRead.connect(lambda: self._write_download(reply))
        reply.downloadProgress.connect(
            lambda received, total: self.download_progress.emit(entry.id, int(received), int(total))
        )
        reply.finished.connect(lambda: self._finish_download(reply))
        if self._request_timeout_ms:
            self._download_timer.start(self._request_timeout_ms)

    def _copy_local(self, entry: CatalogEntry, source: Path, destination: Path) -> None:
        try:
            if not source.is_file():
                raise OSError("The pack ZIP was not found.")
            total = source.stat().st_size
            self.download_progress.emit(entry.id, 0, total)
            shutil.copyfile(source, destination)
            self.download_progress.emit(entry.id, total, total)
        except OSError as exc:
            self._fail_download(entry.id, f"Could not copy the pack: {exc}")
            return
        self._local_download_pending = False
        self._verify_download(entry, destination)

    def _write_download(self, reply: QNetworkReply) -> None:
        if reply is not self._download_reply or self._download_file is None:
            return
        data = reply.readAll()
        if data:
            self._download_file.write(data)
            if self._request_timeout_ms:
                # This is an idle timeout: active downloads may take longer.
                self._download_timer.start(self._request_timeout_ms)

    def _finish_download(self, reply: QNetworkReply) -> None:
        if reply is not self._download_reply:
            reply.deleteLater()
            return
        entry = self._download_entry
        if entry is None:
            self._download_timer.stop()
            reply.deleteLater()
            return
        self._download_timer.stop()
        if self._download_file is not None:
            self._write_download(reply)
            self._download_file.close()
        # Writing the last bytes restarts the idle timer; stop it before hashing.
        self._download_timer.stop()
        if reply.isOpen():
            reply.close()
        failed = reply.error() != QNetworkReply.NetworkError.NoError
        message = self._network_error("Could not download the pack", reply) if failed else ""
        reply.deleteLater()
        self._download_reply = None
        if failed:
            self._fail_download(entry.id, message)
            return
        if self._download_path is None:
            self._fail_download(entry.id, "The download file is missing.")
            return
        self._verify_download(entry, self._download_path)

    def _verify_download(self, entry: CatalogEntry, path: Path) -> None:
        try:
            actual_size = path.stat().st_size
            if actual_size != entry.size:
                raise ValueError(
                    f"Downloaded size is {actual_size} bytes; the catalog says {entry.size}."
                )
            actual_hash = sha256_file(path)
            if actual_hash.lower() != entry.sha256.lower():
                raise ValueError("The download checksum does not match the catalog.")
        except (OSError, ValueError) as exc:
            self._fail_download(entry.id, str(exc))
            return

        self._download_timer.stop()
        self._download_entry = None
        self._download_file = None
        self._download_reply = None
        self._download_path = None
        self.download_finished.emit(entry.id, str(path))

    def _fail_download(self, entry_id: str, message: str) -> None:
        path = self._download_path
        reply = self._download_reply
        self._download_reply = None
        self._download_timer.stop()
        if reply is not None:
            # abort() emits finished(), and that handler deletes the reply.
            reply.abort()
        if self._download_file is not None:
            self._download_file.close()
        if path is not None:
            try:
                path.unlink(missing_ok=True)
            except OSError:
                pass
        self._download_entry = None
        self._download_file = None
        self._download_reply = None
        self._download_path = None
        self._local_download_pending = False
        self.download_failed.emit(entry_id, message)

    def cancel(self) -> None:
        if self._download_entry is not None:
            self._fail_download(self._download_entry.id, "Download cancelled.")
        self._cancel_catalog()

    def _cancel_catalog(self) -> None:
        self._catalog_timer.stop()
        if self._catalog_reply is not None:
            reply = self._catalog_reply
            self._catalog_reply = None
            # abort() emits finished(), and that handler deletes the reply.
            reply.abort()

    def _on_catalog_timeout(self) -> None:
        reply = self._catalog_reply
        if reply is None:
            return
        self._catalog_reply = None
        # abort() emits finished(), and that handler deletes the reply.
        reply.abort()
        seconds = self._request_timeout_ms / 1000
        self.catalog_failed.emit(
            f"Could not load the catalog: the request timed out after {seconds:g} seconds. "
            "Check the catalog URL and try again."
        )

    def _on_download_timeout(self) -> None:
        entry = self._download_entry
        if entry is None:
            return
        seconds = self._request_timeout_ms / 1000
        self._fail_download(
            entry.id,
            f"Could not download the pack: the request timed out after {seconds:g} seconds "
            "with no data. Check your connection and try again.",
        )

    @staticmethod
    def _network_error(prefix: str, reply: QNetworkReply) -> str:
        status = reply.attribute(QNetworkRequest.Attribute.HttpStatusCodeAttribute)
        if status is not None:
            reason = reply.attribute(QNetworkRequest.Attribute.HttpReasonPhraseAttribute)
            detail = f"HTTP {int(status)}" + (f" {reason}" if reason else "")
            return f"{prefix}: the server returned {detail}."
        message = reply.errorString().strip().rstrip(".") or "the network request failed"
        return f"{prefix}: {message}."


def _as_local_path(source: str | Path | QUrl) -> Path | None:
    if isinstance(source, QUrl):
        if source.isLocalFile():
            return Path(source.toLocalFile())
        return None
    text = str(source)
    if text.lower().startswith("file:"):
        url = QUrl(text)
        return Path(url.toLocalFile()) if url.isLocalFile() else None
    path = Path(text).expanduser()
    return path if path.is_absolute() or path.exists() else None
