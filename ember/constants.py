from __future__ import annotations

import base64
import configparser
import math
import os
import shutil
import subprocess
import sys
from datetime import datetime, timedelta
from pathlib import Path
from typing import TYPE_CHECKING

from PyQt6.QtCore import QBuffer, QByteArray, QIODevice, QPointF, QRectF, QSize, Qt
from PyQt6.QtGui import QColor, QFont, QIcon, QImageReader, QPainter, QPainterPath, QPen, QPixmap
from PyQt6.QtNetwork import QNetworkAccessManager, QNetworkRequest
from PyQt6.QtWidgets import QApplication

if TYPE_CHECKING:
    from .theme import ThemeColors


HOME_URL = "https://google.com"
NEWTAB_URL = "ember://newtab"
NEWTAB_NAV_MSG_PREFIX = "__EMBER_NEWTAB_NAV__:"
ERROR_PAGE_URL = "ember://error"
ERROR_ACTION_MSG_PREFIX = "__EMBER_ERROR_ACTION__:"

_PROJECT_ROOT = Path(__file__).resolve().parent.parent
_BUNDLE_DIR = Path(getattr(sys, "_MEIPASS", _PROJECT_ROOT))
APP_ICON_PATH = (
    _BUNDLE_DIR / "icon.png"
    if (_BUNDLE_DIR / "icon.png").is_file()
    else _PROJECT_ROOT / "icon.png"
)

IS_FLATPAK = Path("/.flatpak-info").is_file()
FLATPAK_ID = os.environ.get("FLATPAK_ID", "").strip()

DESKTOP_ENTRY_NAME = f"{FLATPAK_ID}.desktop" if FLATPAK_ID else "ember-browser.desktop"
DESKTOP_ENTRY_PATH = Path.home() / ".local" / "share" / "applications" / DESKTOP_ENTRY_NAME
MIMEAPPS_PATH = Path.home() / ".config" / "mimeapps.list"

_XDG_DATA_HOME_ENV = os.environ.get("XDG_DATA_HOME", "").strip()
_XDG_DATA_ROOT = Path(_XDG_DATA_HOME_ENV) if _XDG_DATA_HOME_ENV else (Path.home() / ".local" / "share")
_LEGACY_DATA_DIR = _XDG_DATA_ROOT / "dawn-browser"
DATA_DIR = _XDG_DATA_ROOT / "ember-browser"
if not DATA_DIR.exists() and _LEGACY_DATA_DIR.exists():
    try:
        _LEGACY_DATA_DIR.rename(DATA_DIR)
    except OSError:
        pass

_XDG_CACHE_HOME_ENV = os.environ.get("XDG_CACHE_HOME", "").strip()
_XDG_CACHE_ROOT = Path(_XDG_CACHE_HOME_ENV) if _XDG_CACHE_HOME_ENV else None

PROFILE_DIR = DATA_DIR / "profile"
CACHE_DIR = (_XDG_CACHE_ROOT / "ember-browser") if (_XDG_CACHE_ROOT is not None and IS_FLATPAK) else (DATA_DIR / "cache")
FAVOURITES_PATH = DATA_DIR / "favourites.json"
DOWNLOADS_PATH = DATA_DIR / "downloads.json"
HISTORY_PATH = DATA_DIR / "history.json"
PASSWORDS_PATH = DATA_DIR / "passwords.json"
PRIVACY_PATH = DATA_DIR / "privacy.json"
THEME_PATH = DATA_DIR / "theme.json"
SHORTCUTS_PATH = DATA_DIR / "shortcuts.json"
SEARCH_ENGINE_PATH = DATA_DIR / "search_engine.json"
ZOOM_PATH = DATA_DIR / "zoom.json"
SESSION_PATH = DATA_DIR / "session.json"

HISTORY_RETENTION_SECONDS = 7 * 24 * 60 * 60
DOWNLOADS_DIR = Path.home() / "Downloads"
AUTH_MSG_PREFIX = "__EMBER_AUTH__:"
AUTO_AUTH_MSG_PREFIX = "__EMBER_AUTO_AUTH__:"


_SHARED_NAM: QNetworkAccessManager | None = None


def get_shared_nam() -> QNetworkAccessManager:
    """Return a single shared QNetworkAccessManager to avoid redundant thread/TLS pools."""
    global _SHARED_NAM
    if _SHARED_NAM is None:
        _SHARED_NAM = QNetworkAccessManager(QApplication.instance())
        _SHARED_NAM.setRedirectPolicy(QNetworkRequest.RedirectPolicy.NoLessSafeRedirectPolicy)
    return _SHARED_NAM


_APP_ICON: QIcon | None = None


def get_app_icon() -> QIcon:
    global _APP_ICON
    if _APP_ICON is None:
        icon = QIcon()
        if APP_ICON_PATH.is_file():
            reader = QImageReader(str(APP_ICON_PATH))
            reader.setScaledSize(QSize(256, 256))
            image = reader.read()
            pixmap = QPixmap.fromImage(image) if not image.isNull() else QPixmap(str(APP_ICON_PATH))
            if not pixmap.isNull():
                for size in (32, 64, 128, 256):
                    icon.addPixmap(
                        pixmap.scaled(
                            size,
                            size,
                            Qt.AspectRatioMode.KeepAspectRatio,
                            Qt.TransformationMode.SmoothTransformation,
                        )
                    )
        _APP_ICON = icon
    return _APP_ICON


def normalize_url(url: str) -> str:
    return url.strip().rstrip("/")


_TWO_PART_TLDS = {
    "co.uk",
    "org.uk",
    "ac.uk",
    "gov.uk",
    "com.au",
    "net.au",
    "org.au",
    "co.nz",
    "co.jp",
    "com.br",
    "com.mx",
    "co.in",
    "co.za",
    "com.sg",
    "com.hk",
    "co.kr",
}


def base_domain(host: str) -> str:
    clean = host.strip().lower().split(":")[0]
    parts = [p for p in clean.split(".") if p]
    if len(parts) <= 2:
        return ".".join(parts)
    last_two = ".".join(parts[-2:])
    if last_two in _TWO_PART_TLDS and len(parts) >= 3:
        return ".".join(parts[-3:])
    return last_two


def icon_to_base64(icon: QIcon | None) -> str:
    if icon is None or icon.isNull():
        return ""
    pixmap = icon.pixmap(32, 32)
    if pixmap.isNull():
        return ""
    data = QByteArray()
    buf = QBuffer(data)
    if not buf.open(QIODevice.OpenModeFlag.WriteOnly):
        return ""
    saved = pixmap.save(buf, "PNG")
    buf.close()
    if not saved or data.isEmpty():
        return ""
    return base64.b64encode(bytes(data)).decode("ascii")


_DECODED_ICON_CACHE: dict[str, QIcon] = {}
_DECODED_ICON_CACHE_MAX = 256


def base64_to_icon(icon_data: str) -> QIcon | None:
    if not icon_data:
        return None
    cached = _DECODED_ICON_CACHE.get(icon_data)
    if cached is not None:
        return cached
    try:
        raw = base64.b64decode(icon_data)
    except (ValueError, TypeError):
        return None
    pixmap = QPixmap()
    if not pixmap.loadFromData(raw):
        return None
    icon = QIcon(pixmap)
    if len(_DECODED_ICON_CACHE) >= _DECODED_ICON_CACHE_MAX:
        _DECODED_ICON_CACHE.pop(next(iter(_DECODED_ICON_CACHE)))
    _DECODED_ICON_CACHE[icon_data] = icon
    return icon


def format_bytes(num_bytes: int) -> str:
    if num_bytes < 0:
        return ""
    value = float(num_bytes)
    for unit in ("B", "KB", "MB", "GB", "TB"):
        if value < 1024.0 or unit == "TB":
            if unit == "B":
                return f"{int(value)} B"
            return f"{value:.1f} {unit}"
        value /= 1024.0
    return f"{num_bytes} B"


def format_history_timestamp(ts: float) -> str:
    if ts <= 0:
        return ""
    dt = datetime.fromtimestamp(ts)
    today = datetime.now().date()
    entry_date = dt.date()
    if entry_date == today:
        return f"Today, {dt:%H:%M}"
    if entry_date == today - timedelta(days=1):
        return f"Yesterday, {dt:%H:%M}"
    return f"{dt:%a}, {dt:%H:%M}"


def star_path(cx: float, cy: float, outer_r: float, inner_r: float) -> QPainterPath:
    star = QPainterPath()
    for i in range(10):
        angle = math.radians(-90 + i * 36)
        radius = outer_r if i % 2 == 0 else inner_r
        px = cx + radius * math.cos(angle)
        py = cy + radius * math.sin(angle)
        if i == 0:
            star.moveTo(px, py)
        else:
            star.lineTo(px, py)
    star.closeSubpath()
    return star


def draw_globe_icon(painter: QPainter, center: QPointF, color: QColor, radius: float = 6.0) -> None:
    pen = QPen(color, 1.3, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap, Qt.PenJoinStyle.RoundJoin)
    painter.setPen(pen)
    painter.setBrush(Qt.BrushStyle.NoBrush)
    painter.drawEllipse(center, radius, radius)
    painter.drawEllipse(center, radius * 0.48, radius)
    painter.drawLine(
        QPointF(center.x() - radius + 0.6, center.y()),
        QPointF(center.x() + radius - 0.6, center.y()),
    )


def filetype_badge_info(filename: str) -> tuple[str, QColor]:
    ext = Path(filename).suffix.lstrip(".").upper()
    label = ext[:4] if ext else "FILE"

    if ext == "PDF":
        color = QColor("#d93838")
    elif ext in {"DOC", "DOCX", "ODT", "RTF", "PAGES"}:
        color = QColor("#3584e4")
    elif ext in {"XLS", "XLSX", "ODS", "CSV", "NUMBERS"}:
        color = QColor("#26a269")
    elif ext in {"PPT", "PPTX", "ODP", "KEY"}:
        color = QColor("#e66100")
    elif ext in {"ZIP", "TAR", "GZ", "TGZ", "BZ2", "XZ", "7Z", "RAR", "ZST"}:
        color = QColor("#c87d14")
    elif ext in {"PNG", "JPG", "JPEG", "GIF", "WEBP", "SVG", "BMP", "ICO", "AVIF", "HEIC"}:
        color = QColor("#0d9488")
    elif ext in {"MP4", "MKV", "WEBM", "MOV", "AVI", "FLV", "M4V"}:
        color = QColor("#8b5cf6")
    elif ext in {"MP3", "WAV", "FLAC", "OGG", "M4A", "AAC", "OPUS"}:
        color = QColor("#d9468f")
    elif ext in {"PY", "JS", "TS", "TSX", "JSX", "HTML", "CSS", "JSON", "XML", "YAML", "YML", "SH", "C", "CPP", "H", "RS", "GO", "SQL"}:
        color = QColor("#2563eb")
    elif ext in {"RPM", "DEB", "EXE", "MSI", "DMG", "ISO", "APPIMAGE", "FLATPAK", "BIN", "APK"}:
        color = QColor("#5c6b7a")
    else:
        color = QColor("#6c7280")

    return label, color


def draw_filetype_icon(painter: QPainter, rect: QRectF, filename: str, theme: ThemeColors) -> None:
    label, badge_color = filetype_badge_info(filename)

    x = rect.left()
    y = rect.top()
    w = rect.width()
    h = rect.height()
    fold = 7.0
    r = 3.0

    page = QPainterPath()
    page.moveTo(x + r, y)
    page.lineTo(x + w - fold, y)
    page.lineTo(x + w, y + fold)
    page.lineTo(x + w, y + h - r)
    page.quadTo(x + w, y + h, x + w - r, y + h)
    page.lineTo(x + r, y + h)
    page.quadTo(x, y + h, x, y + h - r)
    page.lineTo(x, y + r)
    page.quadTo(x, y, x + r, y)
    page.closeSubpath()

    painter.setPen(
        QPen(
            theme.tab_separator,
            1.1,
            Qt.PenStyle.SolidLine,
            Qt.PenCapStyle.RoundCap,
            Qt.PenJoinStyle.RoundJoin,
        )
    )
    painter.setBrush(theme.toolbar_bg)
    painter.drawPath(page)

    crease = QPainterPath()
    crease.moveTo(x + w - fold, y)
    crease.lineTo(x + w - fold, y + fold - 1.0)
    crease.quadTo(x + w - fold, y + fold, x + w - fold + 1.0, y + fold)
    crease.lineTo(x + w, y + fold)
    painter.setBrush(Qt.BrushStyle.NoBrush)
    painter.drawPath(crease)

    line_pen = QPen(theme.tab_separator, 1.1, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap)
    painter.setPen(line_pen)
    painter.drawLine(QPointF(x + 5.0, y + 9.0), QPointF(x + w - fold - 3.0, y + 9.0))
    painter.drawLine(QPointF(x + 5.0, y + 13.0), QPointF(x + w - 5.0, y + 13.0))

    badge_rect = QRectF(x + 2.0, y + h - 13.5, w - 4.0, 11.0)
    painter.setPen(Qt.PenStyle.NoPen)
    painter.setBrush(badge_color)
    painter.drawRoundedRect(badge_rect, 2.5, 2.5)

    badge_font = QFont(painter.font())
    badge_font.setPixelSize(7 if len(label) >= 4 else 8)
    badge_font.setWeight(QFont.Weight.Bold)
    painter.setFont(badge_font)
    painter.setPen(QColor("#ffffff"))
    painter.drawText(badge_rect, Qt.AlignmentFlag.AlignCenter, label)


def _ensure_desktop_entry() -> bool:
    if getattr(sys, "frozen", False):
        exec_line = f'"{Path(sys.executable).resolve()}" %u'
    else:
        launcher = shutil.which("ember-browser")
        if launcher:
            exec_line = f'"{launcher}" %u'
        else:
            script_path = (_PROJECT_ROOT / "shell.py").resolve()
            python_exec = sys.executable or "python3"
            exec_line = f'"{python_exec}" "{script_path}" %u'

    content = (
        "[Desktop Entry]\n"
        "Type=Application\n"
        "Name=Ember Browser\n"
        "Comment=Ember Web Browser\n"
        f"Exec={exec_line}\n"
        f"Icon={APP_ICON_PATH}\n"
        "Terminal=false\n"
        "Categories=Network;WebBrowser;\n"
        "MimeType=text/html;text/xml;application/xhtml+xml;x-scheme-handler/http;x-scheme-handler/https;\n"
        "StartupWMClass=ember-browser\n"
    )
    try:
        DESKTOP_ENTRY_PATH.parent.mkdir(parents=True, exist_ok=True)
        DESKTOP_ENTRY_PATH.write_text(content, encoding="utf-8")
    except OSError:
        return False

    updater = shutil.which("update-desktop-database")
    if updater:
        try:
            subprocess.run(
                [updater, str(DESKTOP_ENTRY_PATH.parent)],
                capture_output=True,
                timeout=2.0,
                check=False,
            )
        except (OSError, subprocess.SubprocessError):
            pass
    return True


def _read_mimeapps_default(mime_type: str) -> str:
    if not MIMEAPPS_PATH.is_file():
        return ""
    parser = configparser.ConfigParser(interpolation=None)
    parser.optionxform = str
    try:
        parser.read(MIMEAPPS_PATH, encoding="utf-8")
    except (OSError, configparser.Error):
        return ""
    if parser.has_option("Default Applications", mime_type):
        return parser.get("Default Applications", mime_type).strip()
    return ""


def _write_mimeapps_default(desktop_name: str) -> bool:
    parser = configparser.ConfigParser(interpolation=None)
    parser.optionxform = str
    if MIMEAPPS_PATH.is_file():
        try:
            parser.read(MIMEAPPS_PATH, encoding="utf-8")
        except (OSError, configparser.Error):
            pass
    if not parser.has_section("Default Applications"):
        parser.add_section("Default Applications")
    for mime in (
        "x-scheme-handler/http",
        "x-scheme-handler/https",
        "text/html",
        "application/xhtml+xml",
    ):
        parser.set("Default Applications", mime, desktop_name)
    try:
        MIMEAPPS_PATH.parent.mkdir(parents=True, exist_ok=True)
        with MIMEAPPS_PATH.open("w", encoding="utf-8") as fh:
            parser.write(fh, space_around_delimiters=False)
        return True
    except OSError:
        return False


def is_default_browser() -> bool:
    if IS_FLATPAK:
        # Inside a Flatpak sandbox, default browser selection is managed by the host DE.
        return True
    xdg_settings = shutil.which("xdg-settings")
    if xdg_settings:
        try:
            res = subprocess.run(
                [xdg_settings, "get", "default-web-browser"],
                capture_output=True,
                text=True,
                timeout=2.0,
                check=False,
            )
            out = res.stdout.strip()
            if res.returncode == 0 and out:
                return out == DESKTOP_ENTRY_NAME
        except (OSError, subprocess.SubprocessError):
            pass

    xdg_mime = shutil.which("xdg-mime")
    if xdg_mime:
        try:
            http_res = subprocess.run(
                [xdg_mime, "query", "default", "x-scheme-handler/http"],
                capture_output=True,
                text=True,
                timeout=2.0,
                check=False,
            )
            https_res = subprocess.run(
                [xdg_mime, "query", "default", "x-scheme-handler/https"],
                capture_output=True,
                text=True,
                timeout=2.0,
                check=False,
            )
            if http_res.returncode == 0 and https_res.returncode == 0:
                return (
                    http_res.stdout.strip() == DESKTOP_ENTRY_NAME
                    and https_res.stdout.strip() == DESKTOP_ENTRY_NAME
                )
        except (OSError, subprocess.SubprocessError):
            pass

    return (
        _read_mimeapps_default("x-scheme-handler/http") == DESKTOP_ENTRY_NAME
        and _read_mimeapps_default("x-scheme-handler/https") == DESKTOP_ENTRY_NAME
    )


def set_as_default_browser() -> bool:
    if IS_FLATPAK:
        return True
    _ensure_desktop_entry()
    applied = False

    xdg_settings = shutil.which("xdg-settings")
    if xdg_settings:
        try:
            res = subprocess.run(
                [xdg_settings, "set", "default-web-browser", DESKTOP_ENTRY_NAME],
                capture_output=True,
                text=True,
                timeout=3.0,
                check=False,
            )
            if res.returncode == 0:
                applied = True
        except (OSError, subprocess.SubprocessError):
            pass

    xdg_mime = shutil.which("xdg-mime")
    if xdg_mime:
        try:
            res = subprocess.run(
                [
                    xdg_mime,
                    "default",
                    DESKTOP_ENTRY_NAME,
                    "x-scheme-handler/http",
                    "x-scheme-handler/https",
                    "text/html",
                    "application/xhtml+xml",
                ],
                capture_output=True,
                text=True,
                timeout=3.0,
                check=False,
            )
            if res.returncode == 0:
                applied = True
        except (OSError, subprocess.SubprocessError):
            pass

    if not applied:
        _write_mimeapps_default(DESKTOP_ENTRY_NAME)

    return is_default_browser()
