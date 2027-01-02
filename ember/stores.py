from __future__ import annotations

import json
import os
import time
import uuid
from dataclasses import dataclass
from pathlib import Path
from typing import TYPE_CHECKING
from urllib.parse import quote_plus, urlparse

from PyQt6.QtCore import QObject, QTimer, QUrl, pyqtSignal
from PyQt6.QtGui import QIcon, QPixmap
from PyQt6.QtNetwork import QNetworkReply, QNetworkRequest
from PyQt6.QtWidgets import QApplication

from .constants import (
    DOWNLOADS_DIR,
    DOWNLOADS_PATH,
    FAVOURITES_PATH,
    HISTORY_PATH,
    HISTORY_RETENTION_SECONDS,
    HOME_URL,
    NEWTAB_URL,
    PASSWORDS_PATH,
    SEARCH_ENGINE_PATH,
    SESSION_PATH,
    SHORTCUTS_PATH,
    ZOOM_PATH,
    base64_to_icon,
    base_domain,
    get_shared_nam,
    icon_to_base64,
    normalize_url,
)

if TYPE_CHECKING:
    from PyQt6.QtWebEngineCore import QWebEngineDownloadRequest


@dataclass(frozen=True)
class FavouriteItem:
    title: str
    url: str
    icon_data: str = ""


class FavouritesStore(QObject):
    changed = pyqtSignal()

    def __init__(self, path: Path = FAVOURITES_PATH, parent: QObject | None = None) -> None:
        super().__init__(parent)
        self._path = path
        self._items: list[FavouriteItem] = []
        self._nam = get_shared_nam()
        self._pending_fetches: set[str] = set()
        self._load()
        for item in self._items:
            if not item.icon_data:
                self._fetch_favicon(item.url)

    def items(self) -> list[FavouriteItem]:
        return list(self._items)

    def is_favourite(self, url: str) -> bool:
        target = normalize_url(url)
        if not target:
            return False
        return any(normalize_url(item.url) == target for item in self._items)

    def add(self, title: str, url: str, icon: QIcon | None = None) -> None:
        cleaned_url = url.strip()
        if not cleaned_url:
            return
        target = normalize_url(cleaned_url)
        cleaned_title = title.strip() or cleaned_url
        icon_data = icon_to_base64(icon)
        for i, item in enumerate(self._items):
            if normalize_url(item.url) == target:
                self._items[i] = FavouriteItem(
                    title=cleaned_title,
                    url=cleaned_url,
                    icon_data=icon_data or item.icon_data,
                )
                self._save()
                self.changed.emit()
                if not self._items[i].icon_data:
                    self._fetch_favicon(cleaned_url)
                return
        self._items.append(FavouriteItem(title=cleaned_title, url=cleaned_url, icon_data=icon_data))
        self._save()
        self.changed.emit()
        if not icon_data:
            self._fetch_favicon(cleaned_url)

    def update_icon(self, url: str, icon: QIcon | None) -> None:
        icon_data = icon_to_base64(icon)
        if not icon_data:
            return
        target = normalize_url(url)
        for i, item in enumerate(self._items):
            if normalize_url(item.url) == target:
                if item.icon_data != icon_data:
                    self._items[i] = FavouriteItem(
                        title=item.title,
                        url=item.url,
                        icon_data=icon_data,
                    )
                    self._save()
                    self.changed.emit()
                return

    def remove(self, url: str) -> None:
        target = normalize_url(url)
        new_items = [item for item in self._items if normalize_url(item.url) != target]
        if len(new_items) != len(self._items):
            self._items = new_items
            self._save()
            self.changed.emit()

    def toggle(self, title: str, url: str, icon: QIcon | None = None) -> bool:
        if self.is_favourite(url):
            self.remove(url)
            return False
        self.add(title, url, icon)
        return True

    def _fetch_favicon(self, page_url: str, fallback: bool = False) -> None:
        norm = normalize_url(page_url)
        if not fallback:
            if norm in self._pending_fetches:
                return
            self._pending_fetches.add(norm)

        parsed = urlparse(page_url)
        host = parsed.netloc
        if not host:
            self._pending_fetches.discard(norm)
            return

        if not fallback:
            scheme = parsed.scheme if parsed.scheme in ("http", "https") else "https"
            icon_url = f"{scheme}://{host}/favicon.ico"
        else:
            icon_url = f"https://www.google.com/s2/favicons?sz=32&domain={quote_plus(host)}"

        request = QNetworkRequest(QUrl(icon_url))
        reply = self._nam.get(request)
        reply.finished.connect(
            lambda r=reply, u=page_url, fb=fallback: self._on_favicon_reply(r, u, fb)
        )

    def _on_favicon_reply(self, reply: QNetworkReply, page_url: str, fallback: bool) -> None:
        norm = normalize_url(page_url)
        try:
            if reply.error() == QNetworkReply.NetworkError.NoError:
                raw = bytes(reply.readAll())
                pixmap = QPixmap()
                if raw and pixmap.loadFromData(raw):
                    self._pending_fetches.discard(norm)
                    self.update_icon(page_url, QIcon(pixmap))
                    return
        finally:
            reply.deleteLater()

        if not fallback:
            self._fetch_favicon(page_url, fallback=True)
        else:
            self._pending_fetches.discard(norm)

    def _load(self) -> None:
        if not self._path.exists():
            return
        try:
            raw = json.loads(self._path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return
        if not isinstance(raw, list):
            return
        loaded: list[FavouriteItem] = []
        seen: set[str] = set()
        for entry in raw:
            if not isinstance(entry, dict):
                continue
            url = str(entry.get("url", "")).strip()
            if not url:
                continue
            norm = normalize_url(url)
            if norm in seen:
                continue
            seen.add(norm)
            title = str(entry.get("title", "")).strip() or url
            icon_data = str(entry.get("icon", "")).strip()
            loaded.append(FavouriteItem(title=title, url=url, icon_data=icon_data))
        self._items = loaded

    def _save(self) -> None:
        try:
            self._path.parent.mkdir(parents=True, exist_ok=True)
            payload = [
                {"title": item.title, "url": item.url, "icon": item.icon_data}
                for item in self._items
            ]
            self._path.write_text(json.dumps(payload, indent=2), encoding="utf-8")
        except OSError:
            pass


@dataclass
class DownloadItem:
    id: str
    filename: str
    file_path: str
    url: str = ""
    total_bytes: int = -1
    received_bytes: int = 0
    state: str = "completed"  # downloading, completed, cancelled, interrupted
    timestamp: float = 0.0
    request: QWebEngineDownloadRequest | None = None


class DownloadsStore(QObject):
    changed = pyqtSignal()
    item_updated = pyqtSignal(str)

    MAX_HISTORY = 50

    def __init__(
        self,
        path: Path = DOWNLOADS_PATH,
        downloads_dir: Path = DOWNLOADS_DIR,
        parent: QObject | None = None,
    ) -> None:
        super().__init__(parent)
        self._path = path
        self._downloads_dir = downloads_dir
        self._items: list[DownloadItem] = []
        self._load()

    def items(self) -> list[DownloadItem]:
        return list(self._items)

    def has_indeterminate_downloads(self) -> bool:
        return any(item.state == "downloading" and item.total_bytes <= 0 for item in self._items)

    def _unique_filename(self, suggested: str) -> str:
        clean_name = Path(suggested).name or "download"
        target_dir = self._downloads_dir
        target_dir.mkdir(parents=True, exist_ok=True)
        candidate = clean_name
        stem = Path(clean_name).stem
        suffix = Path(clean_name).suffix
        counter = 1
        while (target_dir / candidate).exists():
            candidate = f"{stem} ({counter}){suffix}"
            counter += 1
        return candidate

    def add_download(self, download: QWebEngineDownloadRequest) -> DownloadItem:
        suggested = download.downloadFileName() or download.suggestedFileName() or "download"
        filename = self._unique_filename(suggested)
        full_path = self._downloads_dir / filename

        download.setDownloadDirectory(str(self._downloads_dir))
        download.setDownloadFileName(filename)
        download.accept()

        item = DownloadItem(
            id=uuid.uuid4().hex,
            filename=filename,
            file_path=str(full_path),
            url=download.url().toString(),
            total_bytes=download.totalBytes(),
            received_bytes=download.receivedBytes(),
            state="downloading",
            timestamp=time.time(),
            request=download,
        )
        self._items.insert(0, item)
        self._trim()

        download.receivedBytesChanged.connect(lambda i=item: self._on_progress_changed(i))
        download.totalBytesChanged.connect(lambda i=item: self._on_progress_changed(i))
        download.stateChanged.connect(lambda state, i=item: self._on_state_changed(i, state))

        self._save()
        self.changed.emit()
        return item

    def _on_progress_changed(self, item: DownloadItem) -> None:
        req = item.request
        if req is None:
            return
        item.received_bytes = req.receivedBytes()
        item.total_bytes = req.totalBytes()
        self.item_updated.emit(item.id)

    def _on_state_changed(self, item: DownloadItem, state) -> None:
        from PyQt6.QtWebEngineCore import QWebEngineDownloadRequest

        req = item.request
        if req is not None:
            item.received_bytes = req.receivedBytes()
            item.total_bytes = req.totalBytes()

        if state == QWebEngineDownloadRequest.DownloadState.DownloadCompleted:
            item.state = "completed"
            if item.total_bytes <= 0:
                try:
                    item.total_bytes = Path(item.file_path).stat().st_size
                except OSError:
                    item.total_bytes = item.received_bytes
            item.received_bytes = item.total_bytes
            item.request = None
        elif state == QWebEngineDownloadRequest.DownloadState.DownloadCancelled:
            item.state = "cancelled"
            item.request = None
        elif state == QWebEngineDownloadRequest.DownloadState.DownloadInterrupted:
            item.state = "interrupted"
            item.request = None
        else:
            item.state = "downloading"

        self._save()
        self.changed.emit()

    def cancel(self, item_id: str) -> None:
        for item in self._items:
            if item.id == item_id:
                req = item.request
                item.state = "cancelled"
                item.request = None
                if req is not None:
                    req.cancel()
                self._save()
                self.changed.emit()
                return

    def remove(self, item_id: str) -> None:
        for i, item in enumerate(self._items):
            if item.id == item_id:
                if item.request is not None:
                    req = item.request
                    item.request = None
                    req.cancel()
                self._items.pop(i)
                self._save()
                self.changed.emit()
                return

    def has_finished_downloads(self) -> bool:
        return any(item.state != "downloading" for item in self._items)

    def clear_finished(self) -> None:
        kept = [item for item in self._items if item.state == "downloading"]
        if len(kept) != len(self._items):
            self._items = kept
            self._save()
            self.changed.emit()

    def _trim(self) -> None:
        if len(self._items) > self.MAX_HISTORY:
            self._items = self._items[: self.MAX_HISTORY]

    def _seed_from_downloads_dir(self) -> list[DownloadItem]:
        if not self._downloads_dir.is_dir():
            return []
        entries: list[tuple[float, Path, int]] = []
        try:
            for p in self._downloads_dir.iterdir():
                if p.name.startswith(".") or not p.is_file():
                    continue
                try:
                    st = p.stat()
                except OSError:
                    continue
                entries.append((st.st_mtime, p, st.st_size))
        except OSError:
            return []

        entries.sort(key=lambda e: e[0], reverse=True)
        seeded: list[DownloadItem] = []
        for mtime, p, size in entries[:25]:
            seeded.append(
                DownloadItem(
                    id=uuid.uuid4().hex,
                    filename=p.name,
                    file_path=str(p),
                    total_bytes=size,
                    received_bytes=size,
                    state="completed",
                    timestamp=mtime,
                )
            )
        return seeded

    def _load(self) -> None:
        if not self._path.exists():
            self._items = self._seed_from_downloads_dir()
            return
        try:
            raw = json.loads(self._path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            self._items = self._seed_from_downloads_dir()
            return
        if not isinstance(raw, list):
            return

        loaded: list[DownloadItem] = []
        for entry in raw:
            if not isinstance(entry, dict):
                continue
            filename = str(entry.get("filename", "")).strip()
            file_path = str(entry.get("file_path", "")).strip()
            if not filename:
                continue
            state = str(entry.get("state", "completed"))
            if state == "downloading":
                state = "interrupted"
            loaded.append(
                DownloadItem(
                    id=str(entry.get("id", "")).strip() or uuid.uuid4().hex,
                    filename=filename,
                    file_path=file_path,
                    url=str(entry.get("url", "")),
                    total_bytes=int(entry.get("total_bytes", -1)),
                    received_bytes=int(entry.get("received_bytes", 0)),
                    state=state,
                    timestamp=float(entry.get("timestamp", 0.0)),
                )
            )
        loaded.sort(key=lambda item: item.timestamp, reverse=True)
        self._items = loaded[: self.MAX_HISTORY]

    def _save(self) -> None:
        try:
            self._path.parent.mkdir(parents=True, exist_ok=True)
            payload = [
                {
                    "id": item.id,
                    "filename": item.filename,
                    "file_path": item.file_path,
                    "url": item.url,
                    "total_bytes": item.total_bytes,
                    "received_bytes": item.received_bytes,
                    "state": item.state,
                    "timestamp": item.timestamp,
                }
                for item in self._items[: self.MAX_HISTORY]
            ]
            self._path.write_text(json.dumps(payload, indent=2), encoding="utf-8")
        except OSError:
            pass


@dataclass
class HistoryEntry:
    id: str
    title: str
    url: str
    visited_at: float
    icon_data: str = ""


class HistoryStore(QObject):
    changed = pyqtSignal()

    def __init__(self, path: Path = HISTORY_PATH, parent: QObject | None = None) -> None:
        super().__init__(parent)
        self._path = path
        self._entries: list[HistoryEntry] = []
        self._host_icons: dict[str, str] = {}
        self._dirty_save = False
        self._save_timer = QTimer(self)
        self._save_timer.setSingleShot(True)
        self._save_timer.setInterval(2000)
        self._save_timer.timeout.connect(self._write_to_disk)
        self._load()

    @staticmethod
    def _host_key(url: str) -> str:
        return urlparse(url).netloc.lower()

    def entries(self) -> list[HistoryEntry]:
        if self._prune():
            self._save()
        return list(self._entries)

    def _prune(self) -> bool:
        cutoff = time.time() - HISTORY_RETENTION_SECONDS
        before = len(self._entries)
        self._entries = [e for e in self._entries if e.visited_at >= cutoff]
        return len(self._entries) != before

    def record(self, url: str, title: str = "", icon: QIcon | None = None) -> None:
        cleaned_url = url.strip()
        parsed = urlparse(cleaned_url)
        if parsed.scheme not in ("http", "https") or not parsed.netloc:
            return

        now = time.time()
        self._prune()
        norm = normalize_url(cleaned_url)
        host = parsed.netloc.lower()
        cleaned_title = title.strip() or parsed.netloc
        icon_data = icon_to_base64(icon)
        if icon_data:
            self._host_icons[host] = icon_data
        else:
            icon_data = self._host_icons.get(host, "")

        if self._entries:
            top = self._entries[0]
            if normalize_url(top.url) == norm and (now - top.visited_at) <= 30.0:
                top.visited_at = now
                if title.strip():
                    top.title = title.strip()
                if icon_data:
                    top.icon_data = icon_data
                self._save()
                self.changed.emit()
                return

        self._entries.insert(
            0,
            HistoryEntry(
                id=uuid.uuid4().hex,
                title=cleaned_title,
                url=cleaned_url,
                visited_at=now,
                icon_data=icon_data,
            ),
        )
        self._save()
        self.changed.emit()

    def update_title(self, url: str, title: str) -> None:
        cleaned_title = title.strip()
        if not cleaned_title or not url.strip():
            return
        norm = normalize_url(url)
        for entry in self._entries:
            if normalize_url(entry.url) == norm:
                if entry.title != cleaned_title:
                    entry.title = cleaned_title
                    self._save()
                    self.changed.emit()
                return

    def update_icon(self, url: str, icon: QIcon | None) -> None:
        icon_data = icon_to_base64(icon)
        if not icon_data or not url.strip():
            return
        host = self._host_key(url)
        if host and self._host_icons.get(host) == icon_data:
            return
        if host:
            self._host_icons[host] = icon_data
        norm = normalize_url(url)
        updated = False
        for entry in self._entries:
            if (host and self._host_key(entry.url) == host) or normalize_url(entry.url) == norm:
                if entry.icon_data != icon_data:
                    entry.icon_data = icon_data
                    updated = True
        if updated:
            self._save()
            self.changed.emit()

    def remove(self, entry_id: str) -> None:
        for i, entry in enumerate(self._entries):
            if entry.id == entry_id:
                self._entries.pop(i)
                self._save()
                self.changed.emit()
                return

    def clear(self) -> None:
        if self._entries or self._host_icons:
            self._entries.clear()
            self._host_icons.clear()
            self._dirty_save = True
            self.flush()
            self.changed.emit()

    def flush(self) -> None:
        if self._save_timer.isActive():
            self._save_timer.stop()
        if self._dirty_save:
            self._write_to_disk()

    def _load(self) -> None:
        if not self._path.exists():
            return
        try:
            raw = json.loads(self._path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return

        icons_map: dict[str, str] = {}
        needs_migration = False
        if isinstance(raw, dict):
            raw_entries = raw.get("entries", [])
            raw_icons = raw.get("icons", {})
            if isinstance(raw_icons, dict):
                icons_map = {
                    str(k).strip().lower(): str(v).strip()
                    for k, v in raw_icons.items()
                    if str(k).strip() and str(v).strip()
                }
        elif isinstance(raw, list):
            raw_entries = raw
            needs_migration = True
        else:
            return

        if not isinstance(raw_entries, list):
            return

        cutoff = time.time() - HISTORY_RETENTION_SECONDS
        loaded: list[HistoryEntry] = []
        for item in raw_entries:
            if not isinstance(item, dict):
                continue
            url = str(item.get("url", "")).strip()
            visited_at = float(item.get("visited_at", 0.0))
            if not url or visited_at < cutoff:
                continue
            host = self._host_key(url)
            item_icon = str(item.get("icon", "")).strip()
            if item_icon and host and host not in icons_map:
                icons_map[host] = item_icon
            icon_data = item_icon or (icons_map.get(host, "") if host else "")
            title = str(item.get("title", "")).strip() or urlparse(url).netloc or url
            loaded.append(
                HistoryEntry(
                    id=str(item.get("id", "")).strip() or uuid.uuid4().hex,
                    title=title,
                    url=url,
                    visited_at=visited_at,
                    icon_data=icon_data,
                )
            )
        loaded.sort(key=lambda e: e.visited_at, reverse=True)
        self._entries = loaded
        self._host_icons = icons_map
        if needs_migration or len(loaded) != len(raw_entries):
            self._save()

    def _save(self) -> None:
        self._dirty_save = True
        if not self._save_timer.isActive():
            self._save_timer.start()

    def _write_to_disk(self) -> None:
        self._dirty_save = False
        try:
            self._path.parent.mkdir(parents=True, exist_ok=True)
            active_hosts = {self._host_key(e.url) for e in self._entries}
            compact_icons = {
                host: b64
                for host, b64 in self._host_icons.items()
                if host in active_hosts and b64
            }
            self._host_icons = compact_icons
            payload = {
                "version": 2,
                "icons": compact_icons,
                "entries": [
                    {
                        "id": e.id,
                        "title": e.title,
                        "url": e.url,
                        "visited_at": e.visited_at,
                    }
                    for e in self._entries
                ],
            }
            self._path.write_text(
                json.dumps(payload, separators=(",", ":")),
                encoding="utf-8",
            )
        except OSError:
            pass


@dataclass
class PasswordEntry:
    id: str
    site: str
    url: str
    username: str
    password: str
    icon_data: str = ""
    updated_at: float = 0.0


class PasswordsStore(QObject):
    changed = pyqtSignal()

    def __init__(self, path: Path = PASSWORDS_PATH, parent: QObject | None = None) -> None:
        super().__init__(parent)
        self._path = path
        self._entries: list[PasswordEntry] = []
        self._load()

    def entries(self) -> list[PasswordEntry]:
        return list(self._entries)

    def find_for_url(self, url: str) -> PasswordEntry | None:
        parsed = urlparse(url.strip())
        if parsed.scheme not in ("http", "https") or not parsed.netloc:
            return None
        netloc = parsed.netloc.lower()
        host = netloc.split(":")[0]
        bare = host.removeprefix("www.")
        root = base_domain(host)

        for entry in self._entries:
            if entry.site.lower() == netloc:
                return entry
        for entry in self._entries:
            entry_host = entry.site.lower().split(":")[0].removeprefix("www.")
            if entry_host == bare:
                return entry
        if "." in root:
            for entry in self._entries:
                if base_domain(entry.site) == root:
                    return entry
        return None

    def has_exact(self, site: str, username: str, password: str) -> bool:
        target_site = site.strip().lower()
        target_user = username.strip()
        return any(
            e.site.lower() == target_site and e.username == target_user and e.password == password
            for e in self._entries
        )

    def has_account(self, site: str, username: str) -> bool:
        target_site = site.strip().lower()
        target_user = username.strip()
        return any(e.site.lower() == target_site and e.username == target_user for e in self._entries)

    def save_entry(
        self,
        site: str,
        url: str,
        username: str,
        password: str,
        icon: QIcon | None = None,
    ) -> None:
        cleaned_site = site.strip().lower()
        cleaned_url = url.strip() or (f"https://{cleaned_site}" if cleaned_site else "")
        cleaned_user = username.strip()
        if not cleaned_site or not password:
            return

        now = time.time()
        icon_data = icon_to_base64(icon)
        for i, entry in enumerate(self._entries):
            if entry.site.lower() == cleaned_site and entry.username == cleaned_user:
                self._entries[i] = PasswordEntry(
                    id=entry.id,
                    site=cleaned_site,
                    url=cleaned_url,
                    username=cleaned_user,
                    password=password,
                    icon_data=icon_data or entry.icon_data,
                    updated_at=now,
                )
                self._entries.sort(key=lambda e: e.updated_at, reverse=True)
                self._save()
                self.changed.emit()
                return

        self._entries.insert(
            0,
            PasswordEntry(
                id=uuid.uuid4().hex,
                site=cleaned_site,
                url=cleaned_url,
                username=cleaned_user,
                password=password,
                icon_data=icon_data,
                updated_at=now,
            ),
        )
        self._save()
        self.changed.emit()

    def update_icon(self, url: str, icon: QIcon | None) -> None:
        icon_data = icon_to_base64(icon)
        if not icon_data or not url.strip():
            return
        site = urlparse(url).netloc.strip().lower()
        if not site:
            return
        updated = False
        for entry in self._entries:
            if entry.site.lower() == site and entry.icon_data != icon_data:
                entry.icon_data = icon_data
                updated = True
        if updated:
            self._save()
            self.changed.emit()

    def remove(self, entry_id: str) -> None:
        for i, entry in enumerate(self._entries):
            if entry.id == entry_id:
                self._entries.pop(i)
                self._save()
                self.changed.emit()
                return

    def _load(self) -> None:
        if not self._path.exists():
            return
        try:
            raw = json.loads(self._path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return
        if not isinstance(raw, list):
            return

        loaded: list[PasswordEntry] = []
        for item in raw:
            if not isinstance(item, dict):
                continue
            site = str(item.get("site", "")).strip().lower()
            password = str(item.get("password", ""))
            if not site or not password:
                continue
            loaded.append(
                PasswordEntry(
                    id=str(item.get("id", "")).strip() or uuid.uuid4().hex,
                    site=site,
                    url=str(item.get("url", "")).strip() or f"https://{site}",
                    username=str(item.get("username", "")).strip(),
                    password=password,
                    icon_data=str(item.get("icon", "")).strip(),
                    updated_at=float(item.get("updated_at", 0.0)),
                )
            )
        loaded.sort(key=lambda e: e.updated_at, reverse=True)
        self._entries = loaded

    def _save(self) -> None:
        try:
            self._path.parent.mkdir(parents=True, exist_ok=True)
            payload = [
                {
                    "id": e.id,
                    "site": e.site,
                    "url": e.url,
                    "username": e.username,
                    "password": e.password,
                    "icon": e.icon_data,
                    "updated_at": e.updated_at,
                }
                for e in self._entries
            ]
            self._path.write_text(json.dumps(payload, indent=2), encoding="utf-8")
            try:
                os.chmod(self._path, 0o600)
            except OSError:
                pass
        except OSError:
            pass


DEFAULT_SHORTCUTS: tuple[tuple[str, str], ...] = (
    ("YouTube", "https://www.youtube.com"),
    ("Spotify", "https://open.spotify.com"),
)


@dataclass
class ShortcutItem:
    id: str
    title: str
    url: str
    icon_data: str = ""


class ShortcutsStore(QObject):
    changed = pyqtSignal()

    def __init__(self, path: Path = SHORTCUTS_PATH, parent: QObject | None = None) -> None:
        super().__init__(parent)
        self._path = path
        self._items: list[ShortcutItem] = []
        self._nam = get_shared_nam()
        self._pending_fetches: set[str] = set()
        self._load()
        for item in self._items:
            if not item.icon_data:
                self._fetch_favicon(item.url)

    def items(self) -> list[ShortcutItem]:
        return list(self._items)

    def add(self, title: str, url: str, icon: QIcon | None = None) -> None:
        cleaned_url = url.strip()
        parsed = urlparse(cleaned_url)
        if parsed.scheme not in ("http", "https") or not parsed.netloc:
            return
        target = normalize_url(cleaned_url)
        cleaned_title = title.strip() or parsed.netloc
        icon_data = icon_to_base64(icon)

        for i, item in enumerate(self._items):
            if normalize_url(item.url) == target:
                self._items[i] = ShortcutItem(
                    id=item.id,
                    title=cleaned_title,
                    url=cleaned_url,
                    icon_data=icon_data or item.icon_data,
                )
                self._save()
                self.changed.emit()
                if not self._items[i].icon_data:
                    self._fetch_favicon(cleaned_url)
                return

        self._items.append(
            ShortcutItem(
                id=uuid.uuid4().hex,
                title=cleaned_title,
                url=cleaned_url,
                icon_data=icon_data,
            )
        )
        self._save()
        self.changed.emit()
        if not icon_data:
            self._fetch_favicon(cleaned_url)

    def remove(self, item_id: str) -> None:
        for i, item in enumerate(self._items):
            if item.id == item_id:
                self._items.pop(i)
                self._save()
                self.changed.emit()
                return

    def update_icon(self, url: str, icon: QIcon | None) -> None:
        icon_data = icon_to_base64(icon)
        if not icon_data or not url.strip():
            return
        target_host = urlparse(url).netloc.lower().removeprefix("www.")
        target_norm = normalize_url(url)
        updated = False
        for item in self._items:
            item_host = urlparse(item.url).netloc.lower().removeprefix("www.")
            if (normalize_url(item.url) == target_norm or (target_host and item_host == target_host)) and item.icon_data != icon_data:
                item.icon_data = icon_data
                updated = True
        if updated:
            self._save()
            self.changed.emit()

    def _fetch_favicon(self, page_url: str, fallback: bool = False) -> None:
        norm = normalize_url(page_url)
        if not fallback:
            if norm in self._pending_fetches:
                return
            self._pending_fetches.add(norm)

        parsed = urlparse(page_url)
        host = parsed.netloc
        if not host:
            self._pending_fetches.discard(norm)
            return

        if not fallback:
            icon_url = f"https://www.google.com/s2/favicons?sz=64&domain={quote_plus(host)}"
        else:
            scheme = parsed.scheme if parsed.scheme in ("http", "https") else "https"
            icon_url = f"{scheme}://{host}/favicon.ico"

        request = QNetworkRequest(QUrl(icon_url))
        reply = self._nam.get(request)
        reply.finished.connect(
            lambda r=reply, u=page_url, fb=fallback: self._on_favicon_reply(r, u, fb)
        )

    def _on_favicon_reply(self, reply: QNetworkReply, page_url: str, fallback: bool) -> None:
        norm = normalize_url(page_url)
        try:
            if reply.error() == QNetworkReply.NetworkError.NoError:
                raw = bytes(reply.readAll())
                pixmap = QPixmap()
                if raw and pixmap.loadFromData(raw):
                    self._pending_fetches.discard(norm)
                    self.update_icon(page_url, QIcon(pixmap))
                    return
        finally:
            reply.deleteLater()

        if not fallback:
            self._fetch_favicon(page_url, fallback=True)
        else:
            self._pending_fetches.discard(norm)

    def _load(self) -> None:
        if not self._path.exists():
            self._items = [
                ShortcutItem(id=uuid.uuid4().hex, title=title, url=url)
                for title, url in DEFAULT_SHORTCUTS
            ]
            self._save()
            return
        try:
            raw = json.loads(self._path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            self._items = [
                ShortcutItem(id=uuid.uuid4().hex, title=title, url=url)
                for title, url in DEFAULT_SHORTCUTS
            ]
            return
        if not isinstance(raw, list):
            return
        loaded: list[ShortcutItem] = []
        seen: set[str] = set()
        for entry in raw:
            if not isinstance(entry, dict):
                continue
            url = str(entry.get("url", "")).strip()
            if not url:
                continue
            norm = normalize_url(url)
            if norm in seen:
                continue
            seen.add(norm)
            title = str(entry.get("title", "")).strip() or urlparse(url).netloc or url
            loaded.append(
                ShortcutItem(
                    id=str(entry.get("id", "")).strip() or uuid.uuid4().hex,
                    title=title,
                    url=url,
                    icon_data=str(entry.get("icon", "")).strip(),
                )
            )
        self._items = loaded

    def _save(self) -> None:
        try:
            self._path.parent.mkdir(parents=True, exist_ok=True)
            payload = [
                {
                    "id": item.id,
                    "title": item.title,
                    "url": item.url,
                    "icon": item.icon_data,
                }
                for item in self._items
            ]
            self._path.write_text(json.dumps(payload, indent=2), encoding="utf-8")
        except OSError:
            pass


@dataclass(frozen=True)
class SearchEngine:
    key: str
    name: str
    home_url: str
    search_template: str
    badge_color: str
    monogram: str

    def domain(self) -> str:
        return urlparse(self.home_url).netloc.removeprefix("www.") or self.home_url

    def build_search_url(self, query: str) -> str:
        encoded = quote_plus(query)
        if "{query}" in self.search_template:
            return self.search_template.replace("{query}", encoded)
        if "%s" in self.search_template:
            return self.search_template.replace("%s", encoded)
        return f"{self.search_template}{encoded}"


SEARCH_ENGINES: tuple[SearchEngine, ...] = (
    SearchEngine("google", "Google", "https://google.com", "https://www.google.com/search?q=%s", "#4285f4", "G"),
    SearchEngine("duckduckgo", "DuckDuckGo", "https://duckduckgo.com", "https://duckduckgo.com/?q=%s", "#de5833", "D"),
    SearchEngine("brave", "Brave Search", "https://search.brave.com", "https://search.brave.com/search?q=%s", "#fb542b", "B"),
    SearchEngine("startpage", "Startpage", "https://www.startpage.com", "https://www.startpage.com/sp/search?query=%s", "#6573ff", "S"),
    SearchEngine("kagi", "Kagi", "https://kagi.com", "https://kagi.com/search?q=%s", "#e5a00d", "K"),
    SearchEngine("bing", "Bing", "https://www.bing.com", "https://www.bing.com/search?q=%s", "#00809d", "b"),
    SearchEngine("ecosia", "Ecosia", "https://www.ecosia.org", "https://www.ecosia.org/search?q=%s", "#36a65b", "E"),
    SearchEngine("qwant", "Qwant", "https://www.qwant.com", "https://www.qwant.com/?q=%s", "#5c97ff", "Q"),
)

_SEARCH_ENGINE_MAP: dict[str, SearchEngine] = {e.key: e for e in SEARCH_ENGINES}


class SearchEngineStore(QObject):
    changed = pyqtSignal()
    icons_changed = pyqtSignal()

    def __init__(self, path: Path = SEARCH_ENGINE_PATH, parent: QObject | None = None) -> None:
        super().__init__(parent)
        self._path = path
        self._key = "google"
        self._custom_name = ""
        self._custom_template = ""
        self._icons: dict[str, str] = {}
        self._icon_cache: dict[str, QIcon] = {}
        self._nam = get_shared_nam()
        self._pending_fetches: set[str] = set()
        self._load()

    def ensure_icons_fetched(self) -> None:
        """Lazily fetch missing engine favicons only when the Search Engine sidebar is opened."""
        for engine in SEARCH_ENGINES:
            if not self._icons.get(engine.key):
                self._fetch_engine_icon(engine)

    def current_key(self) -> str:
        return self._key

    def custom_values(self) -> tuple[str, str]:
        return self._custom_name, self._custom_template

    def icon_for(self, key: str) -> QIcon | None:
        cached = self._icon_cache.get(key)
        if cached is not None:
            return cached
        data = self._icons.get(key, "")
        if not data:
            return None
        icon = base64_to_icon(data)
        if icon is not None:
            self._icon_cache[key] = icon
        return icon

    def _fetch_engine_icon(self, engine: SearchEngine, fallback: bool = False) -> None:
        if not fallback:
            if engine.key in self._pending_fetches:
                return
            self._pending_fetches.add(engine.key)

        host = urlparse(engine.home_url).netloc
        if not host:
            self._pending_fetches.discard(engine.key)
            return

        if not fallback:
            icon_url = f"https://www.google.com/s2/favicons?sz=64&domain={quote_plus(host)}"
        else:
            icon_url = f"https://{host}/favicon.ico"

        request = QNetworkRequest(QUrl(icon_url))
        reply = self._nam.get(request)
        reply.finished.connect(
            lambda r=reply, e=engine, fb=fallback: self._on_icon_reply(r, e, fb)
        )

    def _on_icon_reply(self, reply: QNetworkReply, engine: SearchEngine, fallback: bool) -> None:
        try:
            if reply.error() == QNetworkReply.NetworkError.NoError:
                raw = bytes(reply.readAll())
                pixmap = QPixmap()
                if raw and pixmap.loadFromData(raw):
                    icon = QIcon(pixmap)
                    icon_data = icon_to_base64(icon)
                    if icon_data:
                        self._pending_fetches.discard(engine.key)
                        self._icons[engine.key] = icon_data
                        self._icon_cache[engine.key] = icon
                        self._save()
                        self.icons_changed.emit()
                        return
        finally:
            reply.deleteLater()

        if not fallback:
            self._fetch_engine_icon(engine, fallback=True)
        else:
            self._pending_fetches.discard(engine.key)

    def current_engine(self) -> SearchEngine:
        if self._key == "custom" and self._custom_template:
            parsed = urlparse(self._custom_template.replace("%s", "test").replace("{query}", "test"))
            home = f"{parsed.scheme}://{parsed.netloc}" if parsed.scheme and parsed.netloc else HOME_URL
            name = self._custom_name.strip() or parsed.netloc or "Custom"
            return SearchEngine(
                key="custom",
                name=name,
                home_url=home,
                search_template=self._custom_template,
                badge_color="#6c7280",
                monogram=name[0].upper() if name else "C",
            )
        return _SEARCH_ENGINE_MAP.get(self._key, SEARCH_ENGINES[0])

    def set_preset(self, key: str) -> None:
        if key not in _SEARCH_ENGINE_MAP or self._key == key:
            return
        self._key = key
        self._save()
        self.changed.emit()

    def set_custom(self, name: str, template: str) -> tuple[bool, str]:
        cleaned_template = template.strip()
        if not cleaned_template:
            return False, "Enter a search URL template (e.g. https://example.com/search?q=%s)."
        if "%s" not in cleaned_template and "{query}" not in cleaned_template:
            return False, "Include %s or {query} where the search terms go."
        test_url = cleaned_template.replace("%s", "test").replace("{query}", "test")
        parsed = urlparse(test_url)
        if parsed.scheme not in ("http", "https") or not parsed.netloc:
            return False, "URL must start with http:// or https:// and include a valid domain."

        self._custom_name = name.strip() or parsed.netloc.removeprefix("www.")
        self._custom_template = cleaned_template
        self._key = "custom"
        self._save()
        self.changed.emit()
        return True, ""

    def _load(self) -> None:
        if not self._path.exists():
            return
        try:
            raw = json.loads(self._path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return
        if not isinstance(raw, dict):
            return
        key = str(raw.get("engine", "google")).strip().lower()
        self._custom_name = str(raw.get("custom_name", "")).strip()
        self._custom_template = str(raw.get("custom_template", "")).strip()
        icons = raw.get("icons", {})
        if isinstance(icons, dict):
            self._icons = {
                str(k): str(v).strip()
                for k, v in icons.items()
                if isinstance(k, str) and str(v).strip()
            }
        if key == "custom" and self._custom_template:
            self._key = "custom"
        elif key in _SEARCH_ENGINE_MAP:
            self._key = key
        else:
            self._key = "google"

    def _save(self) -> None:
        try:
            self._path.parent.mkdir(parents=True, exist_ok=True)
            payload = {
                "engine": self._key,
                "custom_name": self._custom_name,
                "custom_template": self._custom_template,
                "icons": self._icons,
            }
            self._path.write_text(json.dumps(payload, indent=2), encoding="utf-8")
        except OSError:
            pass


@dataclass(frozen=True)
class SearchBang:
    keyword: str
    name: str
    home_url: str
    search_template: str

    def build_url(self, query: str) -> str:
        cleaned = query.strip()
        if not cleaned:
            return self.home_url
        return self.search_template.replace("%s", quote_plus(cleaned))


SEARCH_BANGS: tuple[SearchBang, ...] = (
    SearchBang("yt", "YouTube", "https://www.youtube.com", "https://www.youtube.com/results?search_query=%s"),
    SearchBang("w", "Wikipedia", "https://en.wikipedia.org", "https://en.wikipedia.org/wiki/Special:Search?search=%s"),
    SearchBang("gh", "GitHub", "https://github.com", "https://github.com/search?q=%s"),
    SearchBang("r", "Reddit", "https://www.reddit.com", "https://www.reddit.com/search/?q=%s"),
    SearchBang("mdn", "MDN Web Docs", "https://developer.mozilla.org", "https://developer.mozilla.org/en-US/search?q=%s"),
    SearchBang("so", "Stack Overflow", "https://stackoverflow.com", "https://stackoverflow.com/search?q=%s"),
    SearchBang("a", "Amazon", "https://www.amazon.com", "https://www.amazon.com/s?k=%s"),
    SearchBang("maps", "Google Maps", "https://www.google.com/maps", "https://www.google.com/maps/search/%s"),
    SearchBang("npm", "npm", "https://www.npmjs.com", "https://www.npmjs.com/search?q=%s"),
    SearchBang("pypi", "PyPI", "https://pypi.org", "https://pypi.org/search/?q=%s"),
    SearchBang("arch", "Arch Wiki", "https://wiki.archlinux.org", "https://wiki.archlinux.org/index.php?search=%s"),
    SearchBang("sp", "Spotify", "https://open.spotify.com", "https://open.spotify.com/search/%s"),
    SearchBang("g", "Google", "https://www.google.com", "https://www.google.com/search?q=%s"),
    SearchBang("ddg", "DuckDuckGo", "https://duckduckgo.com", "https://duckduckgo.com/?q=%s"),
)

_SEARCH_BANG_MAP: dict[str, SearchBang] = {b.keyword: b for b in SEARCH_BANGS}


def match_search_bang(text: str) -> tuple[SearchBang, str] | None:
    stripped = text.strip()
    if not stripped.startswith("!") or len(stripped) < 2:
        return None
    parts = stripped[1:].split(None, 1)
    if not parts:
        return None
    bang = _SEARCH_BANG_MAP.get(parts[0].lower())
    if bang is None:
        return None
    query = parts[1].strip() if len(parts) > 1 else ""
    return bang, query


def resolve_url(text: str, engine: SearchEngine | None = None) -> QUrl:
    active_engine = engine or SEARCH_ENGINES[0]
    stripped = text.strip()
    if not stripped:
        return QUrl(NEWTAB_URL)
    bang_match = match_search_bang(stripped)
    if bang_match is not None:
        bang, bang_query = bang_match
        return QUrl(bang.build_url(bang_query))
    if " " not in stripped:
        if "://" in stripped:
            return QUrl(stripped)
        if stripped.startswith("localhost") or stripped.startswith("127.0.0.1"):
            return QUrl(f"http://{stripped}")
        if "." in stripped:
            return QUrl(f"https://{stripped}")
    return QUrl(active_engine.build_search_url(stripped))


@dataclass(frozen=True)
class SearchSuggestion:
    kind: str  # "search", "favourite", "history", "bang"
    text: str
    url: str = ""
    subtitle: str = ""
    icon_data: str = ""


_SUGGEST_ENDPOINTS: dict[str, str] = {
    "google": "https://suggestqueries.google.com/complete/search?client=firefox&q=%s",
    "duckduckgo": "https://duckduckgo.com/ac/?q=%s&type=list",
    "brave": "https://search.brave.com/api/suggest?q=%s",
    "startpage": "https://www.startpage.com/osuggestions?q=%s",
    "kagi": "https://kagi.com/api/autosuggest?q=%s",
    "bing": "https://api.bing.com/osjson.aspx?query=%s",
    "ecosia": "https://ac.ecosia.org/?q=%s&type=list",
    "qwant": "https://api.qwant.com/v3/suggest?q=%s&locale=en_US&version=2",
}


def _looks_like_direct_url(text: str) -> bool:
    stripped = text.strip().lower()
    if not stripped or " " in stripped:
        return False
    if "://" in stripped:
        return True
    return stripped.startswith(("localhost", "127.0.0.1", "about:", "file:", "view-source:"))


def _parse_suggest_response(raw: bytes, max_items: int = 8) -> list[str]:
    if not raw:
        return []
    try:
        data = json.loads(raw.decode("utf-8", errors="replace"))
    except (ValueError, TypeError):
        return []

    candidates: list[str] = []
    if isinstance(data, list):
        if len(data) >= 2 and isinstance(data[1], list):
            for entry in data[1]:
                if isinstance(entry, str):
                    candidates.append(entry)
                elif isinstance(entry, dict):
                    val = entry.get("phrase") or entry.get("value") or entry.get("q")
                    if isinstance(val, str):
                        candidates.append(val)
        else:
            for entry in data:
                if isinstance(entry, dict):
                    val = entry.get("phrase") or entry.get("value")
                    if isinstance(val, str):
                        candidates.append(val)
                elif isinstance(entry, str):
                    candidates.append(entry)
    elif isinstance(data, dict):
        items = data.get("data", {}).get("items", []) if isinstance(data.get("data"), dict) else []
        if isinstance(items, list):
            for entry in items:
                if isinstance(entry, dict) and isinstance(entry.get("value"), str):
                    candidates.append(entry["value"])

    result: list[str] = []
    seen: set[str] = set()
    for item in candidates:
        cleaned = " ".join(item.split()).strip()
        if not cleaned:
            continue
        key = cleaned.lower()
        if key in seen:
            continue
        seen.add(key)
        result.append(cleaned)
        if len(result) >= max_items:
            break
    return result


class SearchSuggestionProvider(QObject):
    suggestions_ready = pyqtSignal(str, list)

    _CACHE_MAX = 128

    def __init__(self, parent: QObject | None = None) -> None:
        super().__init__(parent)
        self._nam = get_shared_nam()
        self._active_reply: QNetworkReply | None = None
        self._pending_query = ""
        self._pending_engine = "google"
        self._request_seq = 0
        self._cache: dict[tuple[str, str], list[str]] = {}

        self._debounce = QTimer(self)
        self._debounce.setSingleShot(True)
        self._debounce.setInterval(135)
        self._debounce.timeout.connect(self._fire_request)

    def cached_for(self, query: str, engine_key: str) -> list[str] | None:
        key = (engine_key, query.strip().lower())
        cached = self._cache.get(key)
        return list(cached) if cached is not None else None

    def cancel(self) -> None:
        self._debounce.stop()
        self._pending_query = ""
        self._request_seq += 1
        self._abort_active_reply()

    def request(self, query: str, engine_key: str) -> None:
        cleaned = query.strip()
        if not cleaned or _looks_like_direct_url(cleaned):
            self.cancel()
            return

        cache_key = (engine_key, cleaned.lower())
        cached = self._cache.get(cache_key)
        if cached is not None:
            self._debounce.stop()
            self._abort_active_reply()
            self._request_seq += 1
            self.suggestions_ready.emit(cleaned, list(cached))
            return

        self._pending_query = cleaned
        self._pending_engine = engine_key
        self._debounce.start()

    def _abort_active_reply(self) -> None:
        reply = self._active_reply
        self._active_reply = None
        if reply is not None:
            try:
                reply.abort()
            except RuntimeError:
                pass

    def _fire_request(self) -> None:
        query = self._pending_query
        engine_key = self._pending_engine
        if not query:
            return

        self._abort_active_reply()
        self._request_seq += 1
        seq = self._request_seq

        template = _SUGGEST_ENDPOINTS.get(engine_key) or _SUGGEST_ENDPOINTS["duckduckgo"]
        url_str = template.replace("%s", quote_plus(query))
        req = QNetworkRequest(QUrl(url_str))
        req.setTransferTimeout(2500)
        req.setRawHeader(
            b"User-Agent",
            b"Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/126.0.0.0 Safari/537.36",
        )
        req.setRawHeader(b"Accept", b"application/json, text/plain, */*")

        reply = self._nam.get(req)
        self._active_reply = reply
        reply.finished.connect(
            lambda r=reply, q=query, ek=engine_key, s=seq: self._on_reply_finished(r, q, ek, s)
        )

    def _on_reply_finished(
        self,
        reply: QNetworkReply,
        query: str,
        engine_key: str,
        seq: int,
    ) -> None:
        if self._active_reply is reply:
            self._active_reply = None
        try:
            if seq != self._request_seq:
                return
            if reply.error() != QNetworkReply.NetworkError.NoError:
                return
            raw = bytes(reply.readAll())
            items = _parse_suggest_response(raw, max_items=8)
            cache_key = (engine_key, query.lower())
            if len(self._cache) >= self._CACHE_MAX:
                self._cache.pop(next(iter(self._cache)))
            self._cache[cache_key] = items
            self.suggestions_ready.emit(query, list(items))
        finally:
            reply.deleteLater()


class ZoomStore(QObject):
    def __init__(self, path: Path = ZOOM_PATH, parent: QObject | None = None) -> None:
        super().__init__(parent)
        self._path = path
        self._factors: dict[str, float] = {}
        self._load()

    @staticmethod
    def _clean_host(host: str) -> str:
        return host.strip().lower().removeprefix("www.")

    def factor_for(self, host: str) -> float:
        key = self._clean_host(host)
        if not key:
            return 1.0
        return self._factors.get(key, 1.0)

    def set_factor(self, host: str, factor: float) -> None:
        key = self._clean_host(host)
        if not key:
            return
        clamped = max(0.25, min(3.0, round(factor, 2)))
        if abs(clamped - 1.0) < 0.005:
            if key in self._factors:
                self._factors.pop(key, None)
                self._save()
            return
        if self._factors.get(key) != clamped:
            self._factors[key] = clamped
            self._save()

    def _load(self) -> None:
        if not self._path.exists():
            return
        try:
            raw = json.loads(self._path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return
        if not isinstance(raw, dict):
            return
        for k, v in raw.items():
            host = self._clean_host(str(k))
            try:
                val = max(0.25, min(3.0, round(float(v), 2)))
            except (TypeError, ValueError):
                continue
            if host and abs(val - 1.0) >= 0.005:
                self._factors[host] = val

    def _save(self) -> None:
        try:
            self._path.parent.mkdir(parents=True, exist_ok=True)
            self._path.write_text(
                json.dumps(self._factors, separators=(",", ":")),
                encoding="utf-8",
            )
        except OSError:
            pass


class SessionStore:
    MAX_TABS = 30

    @classmethod
    def load(cls, path: Path = SESSION_PATH) -> tuple[list[dict[str, object]], int]:
        if not path.exists():
            return [], 0
        try:
            raw = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return [], 0
        if not isinstance(raw, dict):
            return [], 0
        tabs_raw = raw.get("tabs", [])
        if not isinstance(tabs_raw, list):
            return [], 0
        tabs: list[dict[str, object]] = []
        for entry in tabs_raw[: cls.MAX_TABS]:
            if not isinstance(entry, dict):
                continue
            url = str(entry.get("url", "")).strip()
            parsed = urlparse(url)
            if parsed.scheme not in ("http", "https") or not parsed.netloc:
                continue
            title = str(entry.get("title", "")).strip() or parsed.netloc
            pinned = bool(entry.get("pinned", False))
            tabs.append({"url": url, "title": title, "pinned": pinned})
        if not tabs:
            return [], 0
        active = int(raw.get("active_index", 0))
        active = max(0, min(active, len(tabs) - 1))
        return tabs, active

    @classmethod
    def save(cls, tabs: list[dict[str, object]], active_index: int, path: Path = SESSION_PATH) -> None:
        cleaned: list[dict[str, object]] = []
        for entry in tabs[: cls.MAX_TABS]:
            url = str(entry.get("url", "")).strip()
            parsed = urlparse(url)
            if parsed.scheme not in ("http", "https") or not parsed.netloc:
                continue
            cleaned.append(
                {
                    "url": url,
                    "title": str(entry.get("title", "")).strip() or parsed.netloc,
                    "pinned": bool(entry.get("pinned", False)),
                }
            )
        if not cleaned:
            try:
                if path.exists():
                    path.unlink()
            except OSError:
                pass
            return
        active = max(0, min(active_index, len(cleaned) - 1))
        try:
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(
                json.dumps({"active_index": active, "tabs": cleaned}, separators=(",", ":")),
                encoding="utf-8",
            )
        except OSError:
            pass


_SHARED_FAVOURITES_STORE: FavouritesStore | None = None
_SHARED_DOWNLOADS_STORE: DownloadsStore | None = None
_SHARED_HISTORY_STORE: HistoryStore | None = None
_SHARED_PASSWORDS_STORE: PasswordsStore | None = None
_SHARED_SHORTCUTS_STORE: ShortcutsStore | None = None
_SHARED_SEARCH_ENGINE_STORE: SearchEngineStore | None = None
_SHARED_ZOOM_STORE: ZoomStore | None = None


def get_favourites_store() -> FavouritesStore:
    global _SHARED_FAVOURITES_STORE
    if _SHARED_FAVOURITES_STORE is None:
        _SHARED_FAVOURITES_STORE = FavouritesStore(parent=QApplication.instance())
    return _SHARED_FAVOURITES_STORE


def get_downloads_store() -> DownloadsStore:
    global _SHARED_DOWNLOADS_STORE
    if _SHARED_DOWNLOADS_STORE is None:
        _SHARED_DOWNLOADS_STORE = DownloadsStore(parent=QApplication.instance())
    return _SHARED_DOWNLOADS_STORE


def get_history_store() -> HistoryStore:
    global _SHARED_HISTORY_STORE
    if _SHARED_HISTORY_STORE is None:
        _SHARED_HISTORY_STORE = HistoryStore(parent=QApplication.instance())
    return _SHARED_HISTORY_STORE


def get_passwords_store() -> PasswordsStore:
    global _SHARED_PASSWORDS_STORE
    if _SHARED_PASSWORDS_STORE is None:
        _SHARED_PASSWORDS_STORE = PasswordsStore(parent=QApplication.instance())
    return _SHARED_PASSWORDS_STORE


def get_shortcuts_store() -> ShortcutsStore:
    global _SHARED_SHORTCUTS_STORE
    if _SHARED_SHORTCUTS_STORE is None:
        _SHARED_SHORTCUTS_STORE = ShortcutsStore(parent=QApplication.instance())
    return _SHARED_SHORTCUTS_STORE


def get_search_engine_store() -> SearchEngineStore:
    global _SHARED_SEARCH_ENGINE_STORE
    if _SHARED_SEARCH_ENGINE_STORE is None:
        _SHARED_SEARCH_ENGINE_STORE = SearchEngineStore(parent=QApplication.instance())
    return _SHARED_SEARCH_ENGINE_STORE


def get_zoom_store() -> ZoomStore:
    global _SHARED_ZOOM_STORE
    if _SHARED_ZOOM_STORE is None:
        _SHARED_ZOOM_STORE = ZoomStore(parent=QApplication.instance())
    return _SHARED_ZOOM_STORE


def flush_shared_stores() -> None:
    if _SHARED_HISTORY_STORE is not None:
        _SHARED_HISTORY_STORE.flush()
