from __future__ import annotations

import base64
import configparser
import html
import json
import math
import os
import re
import shutil
import subprocess
import sys
import threading
import time
import uuid
from dataclasses import dataclass
from datetime import datetime, timedelta
from pathlib import Path
from urllib.parse import quote_plus, urlparse

from PyQt6.QtCore import (
    QBuffer,
    QByteArray,
    QEvent,
    QIODevice,
    QObject,
    QPoint,
    QPointF,
    QRect,
    QRectF,
    QSize,
    Qt,
    QTimer,
    QUrl,
    pyqtSignal,
)
from PyQt6.QtGui import (
    QColor,
    QDesktopServices,
    QFont,
    QFontMetrics,
    QGuiApplication,
    QHoverEvent,
    QIcon,
    QImageReader,
    QKeyEvent,
    QKeySequence,
    QMouseEvent,
    QPainter,
    QPainterPath,
    QPalette,
    QPen,
    QPixmap,
    QRegion,
    QShortcut,
)
from PyQt6.QtNetwork import QNetworkAccessManager, QNetworkCookie, QNetworkReply, QNetworkRequest
from PyQt6.QtWidgets import (
    QAbstractButton,
    QApplication,
    QDialog,
    QFrame,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMainWindow,
    QMenu,
    QPushButton,
    QScrollArea,
    QSplitter,
    QStackedWidget,
    QVBoxLayout,
    QWidget,
)

try:
    from PyQt6.QtWebEngineCore import (
        QWebEngineDownloadRequest,
        QWebEngineFindTextResult,
        QWebEngineFullScreenRequest,
        QWebEngineNewWindowRequest,
        QWebEnginePage,
        QWebEnginePermission,
        QWebEngineProfile,
        QWebEngineScript,
        QWebEngineSettings,
        QWebEngineUrlRequestInfo,
        QWebEngineUrlRequestInterceptor,
    )
    from PyQt6.QtWebEngineWidgets import QWebEngineView
except ImportError as exc:
    raise SystemExit(
        "PyQt6-WebEngine is required to run Ember Browser's webview.\n"
        "Install it with: pip install PyQt6-WebEngine"
    ) from exc


HOME_URL = "https://google.com"
NEWTAB_URL = "ember://newtab"
NEWTAB_NAV_MSG_PREFIX = "__EMBER_NEWTAB_NAV__:"
_BUNDLE_DIR = Path(getattr(sys, "_MEIPASS", Path(__file__).resolve().parent))
APP_ICON_PATH = (
    _BUNDLE_DIR / "icon.png"
    if (_BUNDLE_DIR / "icon.png").is_file()
    else Path(__file__).resolve().parent / "icon.png"
)
DESKTOP_ENTRY_NAME = "ember-browser.desktop"
DESKTOP_ENTRY_PATH = Path.home() / ".local" / "share" / "applications" / DESKTOP_ENTRY_NAME
MIMEAPPS_PATH = Path.home() / ".config" / "mimeapps.list"
_LEGACY_DATA_DIR = Path.home() / ".local" / "share" / "dawn-browser"
DATA_DIR = Path.home() / ".local" / "share" / "ember-browser"
if not DATA_DIR.exists() and _LEGACY_DATA_DIR.exists():
    try:
        _LEGACY_DATA_DIR.rename(DATA_DIR)
    except OSError:
        pass
PROFILE_DIR = DATA_DIR / "profile"
CACHE_DIR = DATA_DIR / "cache"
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


AUTH_DETECTOR_JS = r"""
(function() {
  if (window.__emberAuthInstalled) return;
  window.__emberAuthInstalled = true;

  const USER_HINT_RE = /user|email|mail|login|phone|tel|mobile|account|handle|identifier|id/i;
  const STORAGE_KEY = "__ember_last_auth_user";
  let passwordEdited = false;
  let lastPasswordInput = null;
  let lastEmitSig = "";
  let lastEmitAt = 0;

  function isVisible(el) {
    if (!el) return false;
    const style = window.getComputedStyle(el);
    if (style.display === "none" || style.visibility === "hidden" || style.opacity === "0") {
      return false;
    }
    return el.offsetWidth > 0 || el.offsetHeight > 0 || el.getClientRects().length > 0;
  }

  function isUserCandidate(el) {
    if (!el || el.tagName !== "INPUT") return false;
    const t = (el.type || "text").toLowerCase();
    if (!["text", "email", "tel", ""].includes(t)) return false;
    if (el.disabled || el.readOnly) return false;
    return isVisible(el);
  }

  function userScore(el) {
    const t = (el.type || "").toLowerCase();
    const ac = (el.getAttribute("autocomplete") || "").toLowerCase();
    const meta = [el.name, el.id, el.placeholder, el.getAttribute("aria-label")].join(" ");
    let score = 0;
    if (ac.includes("username") || ac.includes("email") || ac.includes("tel")) score += 5;
    if (t === "email" || t === "tel") score += 4;
    if (USER_HINT_RE.test(meta)) score += 3;
    return score;
  }

  function rememberUsername(el) {
    if (!isUserCandidate(el)) return;
    const val = (el.value || "").trim();
    if (!val || val.length > 256) return;
    if (userScore(el) > 0) {
      try { sessionStorage.setItem(STORAGE_KEY, val); } catch (e) {}
    }
  }

  function findPasswordInput(root) {
    const scope = root && root.querySelectorAll ? root : document;
    const inputs = Array.from(scope.querySelectorAll('input[type="password"]'));
    for (let i = inputs.length - 1; i >= 0; i--) {
      if (inputs[i].value && isVisible(inputs[i])) return inputs[i];
    }
    if (lastPasswordInput && lastPasswordInput.value) return lastPasswordInput;
    for (let i = inputs.length - 1; i >= 0; i--) {
      if (inputs[i].value) return inputs[i];
    }
    return null;
  }

  function findUsername(root, pwInput) {
    const scopes = [];
    if (root && root.querySelectorAll) scopes.push(root);
    if (pwInput && pwInput.form && !scopes.includes(pwInput.form)) scopes.push(pwInput.form);
    if (!scopes.includes(document)) scopes.push(document);

    for (const scope of scopes) {
      const inputs = Array.from(scope.querySelectorAll("input")).filter(
        (el) => isUserCandidate(el) && (el.value || "").trim().length > 0
      );
      if (inputs.length === 0) continue;

      let best = null;
      let bestScore = 0;
      for (const el of inputs) {
        const sc = userScore(el);
        if (sc > bestScore) {
          bestScore = sc;
          best = el;
        }
      }
      if (best) return best.value.trim();

      if (pwInput) {
        const allInputs = Array.from(scope.querySelectorAll("input"));
        const pwIdx = allInputs.indexOf(pwInput);
        for (let i = pwIdx - 1; i >= 0; i--) {
          if (isUserCandidate(allInputs[i]) && (allInputs[i].value || "").trim().length > 0) {
            return allInputs[i].value.trim();
          }
        }
      }
      return inputs[0].value.trim();
    }

    try {
      return (sessionStorage.getItem(STORAGE_KEY) || "").trim();
    } catch (e) {
      return "";
    }
  }

  function emitAuth(root) {
    const pwInput = findPasswordInput(root);
    if (!pwInput || !pwInput.value) return;
    const password = pwInput.value;
    const username = findUsername(root, pwInput);
    const sig = location.origin + "\n" + username + "\n" + password;
    const now = Date.now();
    if (sig === lastEmitSig && (now - lastEmitAt) < 2500) return;

    lastEmitSig = sig;
    lastEmitAt = now;
    passwordEdited = false;
    try { sessionStorage.removeItem(STORAGE_KEY); } catch (e) {}
    console.debug("__EMBER_AUTH__:" + JSON.stringify({
      url: location.href,
      username: username,
      password: password
    }));
  }

  document.addEventListener("input", function(e) {
    const el = e.target;
    if (!el || el.tagName !== "INPUT") return;
    if ((el.type || "").toLowerCase() === "password") {
      lastPasswordInput = el;
      passwordEdited = el.value.length > 0;
    } else {
      rememberUsername(el);
    }
  }, true);

  document.addEventListener("change", function(e) {
    rememberUsername(e.target);
  }, true);

  document.addEventListener("submit", function(e) {
    emitAuth(e.target);
  }, true);

  document.addEventListener("keydown", function(e) {
    if (e.key !== "Enter") return;
    const el = e.target;
    if (!el || el.tagName !== "INPUT") return;
    if ((el.type || "").toLowerCase() === "password" || passwordEdited) {
      emitAuth(el.form || document);
    }
  }, true);

  document.addEventListener("click", function(e) {
    if (!passwordEdited) return;
    const target = e.target && e.target.closest
      ? e.target.closest('button, input[type="submit"], input[type="button"], [role="button"]')
      : null;
    if (!target) return;
    const type = (target.getAttribute("type") || "").toLowerCase();
    const label = ((target.innerText || target.value || target.getAttribute("aria-label") || "")).toLowerCase();
    if (type === "reset" || /show|hide|reveal|cancel|back|close/.test(label)) return;
    emitAuth(target.form || document);
  }, true);

  window.addEventListener("pagehide", function() {
    if (passwordEdited) emitAuth(document);
  });
})();
"""


def _install_auth_detector(profile: QWebEngineProfile | None) -> None:
    if profile is None:
        return
    scripts = profile.scripts()
    if scripts is None or scripts.find("ember_auth_detector"):
        return
    script = QWebEngineScript()
    script.setName("ember_auth_detector")
    script.setInjectionPoint(QWebEngineScript.InjectionPoint.DocumentReady)
    script.setWorldId(QWebEngineScript.ScriptWorldId.ApplicationWorld)
    script.setRunsOnSubFrames(True)
    script.setSourceCode(AUTH_DETECTOR_JS)
    scripts.insert(script)


SCROLLBAR_SCRIPT_NAME = "ember_scrollbar_theme"


def _scrollbar_theme_colors(theme: ThemeColors) -> tuple[str, str, str]:
    handle = theme.tab_separator.name()
    hover = theme.muted_foreground.name()
    is_dark = theme.background.lightness() < 128
    active = (
        theme.muted_foreground.lighter(118).name()
        if is_dark
        else theme.muted_foreground.darker(118).name()
    )
    return handle, hover, active


def _build_scrollbar_theme_css(theme: ThemeColors) -> str:
    handle, hover, active = _scrollbar_theme_colors(theme)
    return (
        ":root, html, body {\n"
        "  scrollbar-width: auto !important;\n"
        "  scrollbar-color: auto !important;\n"
        "}\n"
        "* {\n"
        "  scrollbar-color: auto !important;\n"
        "}\n"
        "::-webkit-scrollbar {\n"
        "  width: 10px !important;\n"
        "  height: 10px !important;\n"
        "  background: transparent !important;\n"
        "}\n"
        "::-webkit-scrollbar-track,\n"
        "::-webkit-scrollbar-track-piece,\n"
        "::-webkit-scrollbar-corner {\n"
        "  background: transparent !important;\n"
        "  border: none !important;\n"
        "  box-shadow: none !important;\n"
        "}\n"
        "::-webkit-scrollbar-button {\n"
        "  display: none !important;\n"
        "  width: 0 !important;\n"
        "  height: 0 !important;\n"
        "}\n"
        "::-webkit-scrollbar-thumb {\n"
        f"  background-color: {handle} !important;\n"
        "  border: 2px solid transparent !important;\n"
        "  background-clip: content-box !important;\n"
        "  border-radius: 999px !important;\n"
        "  min-height: 24px !important;\n"
        "  min-width: 24px !important;\n"
        "}\n"
        "::-webkit-scrollbar-thumb:hover {\n"
        f"  background-color: {hover} !important;\n"
        "}\n"
        "::-webkit-scrollbar-thumb:active {\n"
        f"  background-color: {active} !important;\n"
        "}\n"
    )


def _build_scrollbar_theme_js(theme: ThemeColors) -> str:
    css_js = json.dumps(_build_scrollbar_theme_css(theme))
    return (
        "(function() {\n"
        f"  const css = {css_js};\n"
        "  try {\n"
        '    if (typeof CSSStyleSheet !== "undefined" && "adoptedStyleSheets" in document) {\n'
        "      let sheet = window.__emberScrollbarSheet;\n"
        "      if (!sheet) {\n"
        "        sheet = new CSSStyleSheet();\n"
        "        window.__emberScrollbarSheet = sheet;\n"
        "      }\n"
        "      sheet.replaceSync(css);\n"
        "      if (!document.adoptedStyleSheets.includes(sheet)) {\n"
        "        document.adoptedStyleSheets = [...document.adoptedStyleSheets, sheet];\n"
        "      }\n"
        "      return;\n"
        "    }\n"
        "  } catch (e) {}\n"
        "  try {\n"
        '    let el = document.getElementById("__ember_scrollbar_style");\n'
        "    if (!el) {\n"
        '      el = document.createElement("style");\n'
        '      el.id = "__ember_scrollbar_style";\n'
        "      (document.head || document.documentElement).appendChild(el);\n"
        "    }\n"
        "    if (el.textContent !== css) el.textContent = css;\n"
        "  } catch (e) {}\n"
        "})();\n"
    )


def _install_scrollbar_theme(profile: QWebEngineProfile | None, theme: ThemeColors) -> None:
    if profile is None:
        return
    scripts = profile.scripts()
    if scripts is None:
        return
    source = _build_scrollbar_theme_js(theme)
    existing = list(scripts.find(SCROLLBAR_SCRIPT_NAME))
    if len(existing) == 1 and existing[0].sourceCode() == source:
        return
    for old in existing:
        scripts.remove(old)
    script = QWebEngineScript()
    script.setName(SCROLLBAR_SCRIPT_NAME)
    script.setInjectionPoint(QWebEngineScript.InjectionPoint.DocumentReady)
    script.setWorldId(QWebEngineScript.ScriptWorldId.ApplicationWorld)
    script.setRunsOnSubFrames(True)
    script.setSourceCode(source)
    scripts.insert(script)


TRACKER_DOMAIN_CATEGORIES: dict[str, str] = {
    # Advertising
    "doubleclick.net": "Advertising",
    "googlesyndication.com": "Advertising",
    "googleadservices.com": "Advertising",
    "adservice.google.com": "Advertising",
    "ads.google.com": "Advertising",
    "amazon-adsystem.com": "Advertising",
    "adnxs.com": "Advertising",
    "criteo.com": "Advertising",
    "criteo.net": "Advertising",
    "taboola.com": "Advertising",
    "outbrain.com": "Advertising",
    "rubiconproject.com": "Advertising",
    "pubmatic.com": "Advertising",
    "openx.net": "Advertising",
    "casalemedia.com": "Advertising",
    "adsrvr.org": "Advertising",
    "advertising.com": "Advertising",
    "adroll.com": "Advertising",
    "rlcdn.com": "Advertising",
    "tapad.com": "Advertising",
    "bidswitch.net": "Advertising",
    "sharethrough.com": "Advertising",
    "smartadserver.com": "Advertising",
    "indexww.com": "Advertising",
    "3lift.com": "Advertising",
    "lijit.com": "Advertising",
    "sovrn.com": "Advertising",
    "media.net": "Advertising",
    "revcontent.com": "Advertising",
    "mgid.com": "Advertising",
    "teads.tv": "Advertising",
    "spotxchange.com": "Advertising",
    "yieldmo.com": "Advertising",
    "zemanta.com": "Advertising",
    "moatads.com": "Advertising",
    "doubleverify.com": "Advertising",
    "adsafeprotected.com": "Advertising",
    "serving-sys.com": "Advertising",
    "flashtalking.com": "Advertising",
    "adform.net": "Advertising",
    "exoclick.com": "Advertising",
    "propellerads.com": "Advertising",
    "popads.net": "Advertising",
    "quantserve.com": "Advertising",
    "eyeota.net": "Advertising",
    "bluekai.com": "Advertising",
    "krxd.net": "Advertising",
    "exelator.com": "Advertising",
    "agkn.com": "Advertising",
    "turn.com": "Advertising",
    "mathtag.com": "Advertising",
    "simpli.fi": "Advertising",
    "everesttech.net": "Advertising",
    # Analytics
    "google-analytics.com": "Analytics",
    "googletagmanager.com": "Analytics",
    "analytics.google.com": "Analytics",
    "stats.g.doubleclick.net": "Analytics",
    "scorecardresearch.com": "Analytics",
    "hotjar.com": "Analytics",
    "hotjar.io": "Analytics",
    "mixpanel.com": "Analytics",
    "segment.io": "Analytics",
    "segment.com": "Analytics",
    "amplitude.com": "Analytics",
    "clarity.ms": "Analytics",
    "fullstory.com": "Analytics",
    "heapanalytics.com": "Analytics",
    "chartbeat.com": "Analytics",
    "chartbeat.net": "Analytics",
    "omtrdc.net": "Analytics",
    "demdex.net": "Analytics",
    "2o7.net": "Analytics",
    "parsely.com": "Analytics",
    "kissmetrics.com": "Analytics",
    "crazyegg.com": "Analytics",
    "mouseflow.com": "Analytics",
    "luckyorange.com": "Analytics",
    "inspectlet.com": "Analytics",
    "optimizely.com": "Analytics",
    "vwo.com": "Analytics",
    "pendo.io": "Analytics",
    "logrocket.com": "Analytics",
    "lr-ingest.io": "Analytics",
    "plausible.io": "Analytics",
    "matomo.cloud": "Analytics",
    "mc.yandex.ru": "Analytics",
    "newrelic.com": "Analytics",
    "nr-data.net": "Analytics",
    "datadoghq.com": "Analytics",
    "bugsnag.com": "Analytics",
    "rollbar.com": "Analytics",
    "branch.io": "Analytics",
    "appsflyer.com": "Analytics",
    "adjust.com": "Analytics",
    "kochava.com": "Analytics",
    "singular.net": "Analytics",
    "statcounter.com": "Analytics",
    "histats.com": "Analytics",
    "clicky.com": "Analytics",
    "getclicky.com": "Analytics",
    # Social trackers
    "connect.facebook.net": "Social",
    "pixel.facebook.com": "Social",
    "bat.bing.com": "Social",
    "ads-twitter.com": "Social",
    "analytics.twitter.com": "Social",
    "static.ads-twitter.com": "Social",
    "analytics.tiktok.com": "Social",
    "business-api.tiktok.com": "Social",
    "px.ads.linkedin.com": "Social",
    "snap.licdn.com": "Social",
    "tr.snapchat.com": "Social",
    "sc-static.net": "Social",
    "ct.pinterest.com": "Social",
    "log.pinterest.com": "Social",
    "trk.pinterest.com": "Social",
    "alb.reddit.com": "Social",
    "events.reddit.com": "Social",
    "pixel.redditmedia.com": "Social",
    "ads.yahoo.com": "Social",
    "analytics.yahoo.com": "Social",
    "sp.analytics.yahoo.com": "Social",
    # Fingerprinting
    "fpjs.io": "Fingerprinting",
    "fingerprintjs.com": "Fingerprinting",
    "fpcdn.io": "Fingerprinting",
    "iovation.com": "Fingerprinting",
    "threatmetrix.com": "Fingerprinting",
    "online-metrix.net": "Fingerprinting",
    # Telemetry
    "telemetry.mozilla.org": "Telemetry",
    "vortex.data.microsoft.com": "Telemetry",
    "browser.events.data.msn.com": "Telemetry",
    "events.data.microsoft.com": "Telemetry",
    "app-measurement.com": "Telemetry",
    "firebaselogging-pa.googleapis.com": "Telemetry",
    "collector.github.com": "Telemetry",
}

_TRACKER_SUBDOMAIN_PREFIXES: dict[str, str] = {
    "analytics": "Analytics",
    "telemetry": "Telemetry",
    "metrics": "Telemetry",
    "pixel": "Advertising",
    "track": "Analytics",
    "tracker": "Analytics",
    "tracking": "Analytics",
    "ads": "Advertising",
    "adserver": "Advertising",
    "adservice": "Advertising",
    "beacon": "Telemetry",
    "clickstream": "Analytics",
}

_TRACKER_PATH_RE = re.compile(
    r"/(?:gtag/js|gtm\.js|fbevents\.js|analytics\.js|ga\.js|matomo\.js|piwik\.js|"
    r"metrika/tag\.js|pixel\.gif|beacon\.js|pagead/|(?:g/)?collect\?)",
    re.IGNORECASE,
)


def _match_tracker_domain(host: str) -> str | None:
    if not host:
        return None
    parts = host.split(".")
    for i in range(len(parts) - 1):
        candidate = ".".join(parts[i:])
        category = TRACKER_DOMAIN_CATEGORIES.get(candidate)
        if category is not None:
            return category
    return None


class TrackerBlocker(QWebEngineUrlRequestInterceptor):
    tracker_blocked = pyqtSignal(str, str, str)  # first_party_host, blocked_host, category
    settings_changed = pyqtSignal()

    def __init__(self, path: Path = PRIVACY_PATH, parent: QObject | None = None) -> None:
        super().__init__(parent)
        self._path = path
        self._lock = threading.Lock()
        self._enabled = True
        self._allowlist: set[str] = set()
        self._total_blocked = 0
        self._load()

        self._save_timer = QTimer(self)
        self._save_timer.setSingleShot(True)
        self._save_timer.setInterval(2000)
        self._save_timer.timeout.connect(self._save)
        self.tracker_blocked.connect(self._schedule_save)

    def is_enabled(self) -> bool:
        with self._lock:
            return self._enabled

    def set_enabled(self, enabled: bool) -> None:
        with self._lock:
            if self._enabled == enabled:
                return
            self._enabled = enabled
        self._save()
        self.settings_changed.emit()

    def is_site_allowed(self, host: str) -> bool:
        clean = host.strip().lower().removeprefix("www.")
        if not clean:
            return False
        with self._lock:
            return clean in self._allowlist

    def set_site_allowed(self, host: str, allowed: bool) -> None:
        clean = host.strip().lower().removeprefix("www.")
        if not clean:
            return
        with self._lock:
            if allowed:
                if clean in self._allowlist:
                    return
                self._allowlist.add(clean)
            else:
                if clean not in self._allowlist:
                    return
                self._allowlist.discard(clean)
        self._save()
        self.settings_changed.emit()

    def total_blocked(self) -> int:
        with self._lock:
            return self._total_blocked

    def _schedule_save(self, _fp: str, _blocked: str, _cat: str) -> None:
        if not self._save_timer.isActive():
            self._save_timer.start()

    def flush(self) -> None:
        if self._save_timer.isActive():
            self._save_timer.stop()
            self._save()

    def _classify_request(
        self,
        req_host: str,
        req_path_query: str,
        fp_host: str,
        res_type: QWebEngineUrlRequestInfo.ResourceType,
    ) -> str | None:
        # 1. Known tracker domain suffix match (blocks both 3rd-party & known tracker subdomains)
        category = _match_tracker_domain(req_host)
        if category is not None:
            return category

        # 2. Check whether this is a third-party request
        req_root = _base_domain(req_host)
        fp_root = _base_domain(fp_host) if fp_host else ""
        is_third_party = bool(fp_root and req_root and req_root != fp_root)

        # 3. Tracker subdomain heuristic (e.g., telemetry.example.com, pixel.site.com)
        first_label = req_host.split(".", 1)[0]
        sub_cat = _TRACKER_SUBDOMAIN_PREFIXES.get(first_label)
        if sub_cat is not None and (is_third_party or res_type in (
            QWebEngineUrlRequestInfo.ResourceType.ResourceTypePing,
            QWebEngineUrlRequestInfo.ResourceType.ResourceTypeScript,
            QWebEngineUrlRequestInfo.ResourceType.ResourceTypeXhr,
            QWebEngineUrlRequestInfo.ResourceType.ResourceTypeImage,
        )):
            return sub_cat

        # 4. Third-party telemetry beacons / known tracking script paths
        if is_third_party:
            if res_type == QWebEngineUrlRequestInfo.ResourceType.ResourceTypePing:
                return "Telemetry"
            if _TRACKER_PATH_RE.search(req_path_query):
                return "Analytics"

        return None

    def interceptRequest(self, info: QWebEngineUrlRequestInfo) -> None:
        with self._lock:
            enabled = self._enabled
            allowlist = frozenset(self._allowlist)

        if not enabled:
            return

        req_url = info.requestUrl()
        scheme = req_url.scheme().lower()
        if scheme not in ("http", "https"):
            return

        res_type = info.resourceType()
        fp_url = info.firstPartyUrl()
        fp_host = fp_url.host().lower()
        req_host = req_url.host().lower()

        check_host = (fp_host or req_host).removeprefix("www.")
        if check_host and check_host in allowlist:
            return

        # Only advertise GPC/DNT on document navigations so we never break strict CORS/API requests
        if res_type in (
            QWebEngineUrlRequestInfo.ResourceType.ResourceTypeMainFrame,
            QWebEngineUrlRequestInfo.ResourceType.ResourceTypeSubFrame,
        ):
            info.setHttpHeader(b"Sec-GPC", b"1")
            info.setHttpHeader(b"DNT", b"1")

        if res_type in (
            QWebEngineUrlRequestInfo.ResourceType.ResourceTypeMainFrame,
            QWebEngineUrlRequestInfo.ResourceType.ResourceTypeWebSocket,
        ):
            return

        if bytes(info.requestMethod()).upper() == b"OPTIONS":
            return

        if not req_host:
            return

        path = req_url.path()
        query = req_url.query()
        path_query = f"{path}?{query}" if query else path

        category = self._classify_request(req_host, path_query, fp_host, res_type)
        if category is not None:
            info.block(True)
            with self._lock:
                self._total_blocked += 1
            self.tracker_blocked.emit(fp_host or req_host, req_host, category)

    def _load(self) -> None:
        if not self._path.exists():
            return
        try:
            raw = json.loads(self._path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return
        if not isinstance(raw, dict):
            return
        with self._lock:
            self._enabled = bool(raw.get("enabled", True))
            allow = raw.get("allowlist", [])
            if isinstance(allow, list):
                self._allowlist = {str(h).strip().lower().removeprefix("www.") for h in allow if str(h).strip()}
            self._total_blocked = max(0, int(raw.get("total_blocked", 0)))

    def _save(self) -> None:
        with self._lock:
            payload = {
                "enabled": self._enabled,
                "allowlist": sorted(self._allowlist),
                "total_blocked": self._total_blocked,
            }
        try:
            self._path.parent.mkdir(parents=True, exist_ok=True)
            self._path.write_text(json.dumps(payload, indent=2), encoding="utf-8")
        except OSError:
            pass


_SHARED_PROFILE: QWebEngineProfile | None = None
_SHARED_TRACKER_BLOCKER: TrackerBlocker | None = None


def _get_tracker_blocker() -> TrackerBlocker:
    global _SHARED_TRACKER_BLOCKER
    if _SHARED_TRACKER_BLOCKER is None:
        _SHARED_TRACKER_BLOCKER = TrackerBlocker(parent=QApplication.instance())
    return _SHARED_TRACKER_BLOCKER


_DEFAULT_CHROMIUM_FLAGS = (
    "--disable-background-networking",
    "--disable-component-update",
    "--disable-domain-reliability",
    "--disable-sync",
    "--disable-speech-api",
    "--renderer-process-limit=4",
    "--enable-gpu-rasterization",
    "--enable-zero-copy",
    "--enable-features=VaapiVideoDecodeLinuxGL,VaapiVideoDecoder",
)


def _configure_chromium_flags() -> None:
    existing_raw = os.environ.get("QTWEBENGINE_CHROMIUM_FLAGS", "").strip()
    existing_tokens = existing_raw.split() if existing_raw else []
    existing_keys = {tok.split("=", 1)[0] for tok in existing_tokens}
    merged = list(existing_tokens)
    for flag in _DEFAULT_CHROMIUM_FLAGS:
        if flag.split("=", 1)[0] not in existing_keys:
            merged.append(flag)
    os.environ["QTWEBENGINE_CHROMIUM_FLAGS"] = " ".join(merged)


def _configure_profile_settings(profile: QWebEngineProfile) -> None:
    profile.setHttpCacheMaximumSize(64 * 1024 * 1024)
    profile.setSpellCheckEnabled(False)
    settings = profile.settings()
    if settings is not None:
        settings.setAttribute(QWebEngineSettings.WebAttribute.JavascriptEnabled, True)
        settings.setAttribute(QWebEngineSettings.WebAttribute.JavascriptCanOpenWindows, True)
        settings.setAttribute(QWebEngineSettings.WebAttribute.JavascriptCanAccessClipboard, True)
        settings.setAttribute(QWebEngineSettings.WebAttribute.LocalStorageEnabled, True)
        settings.setAttribute(QWebEngineSettings.WebAttribute.FullScreenSupportEnabled, True)
        settings.setAttribute(QWebEngineSettings.WebAttribute.DnsPrefetchEnabled, True)
        settings.setAttribute(QWebEngineSettings.WebAttribute.PlaybackRequiresUserGesture, True)


def _get_shared_profile() -> QWebEngineProfile:
    global _SHARED_PROFILE
    if _SHARED_PROFILE is None:
        PROFILE_DIR.mkdir(parents=True, exist_ok=True)
        CACHE_DIR.mkdir(parents=True, exist_ok=True)
        profile = QWebEngineProfile("ember-browser", QApplication.instance())
        profile.setPersistentStoragePath(str(PROFILE_DIR))
        profile.setCachePath(str(CACHE_DIR))
        profile.setPersistentCookiesPolicy(
            QWebEngineProfile.PersistentCookiesPolicy.ForcePersistentCookies
        )
        profile.setUrlRequestInterceptor(_get_tracker_blocker())
        _configure_profile_settings(profile)
        _install_auth_detector(profile)
        _SHARED_PROFILE = profile
    return _SHARED_PROFILE


def _build_auto_auth_js(
    username: str,
    password: str,
    allow_user_step: bool,
    allow_pw_step: bool,
) -> str:
    user_json = json.dumps(username)
    pw_json = json.dumps(password)
    allow_user = "true" if allow_user_step else "false"
    allow_pw = "true" if allow_pw_step else "false"
    return f"""
(function() {{
  const USERNAME = {user_json};
  const PASSWORD = {pw_json};
  const ALLOW_USER_STEP = {allow_user};
  const ALLOW_PW_STEP = {allow_pw};

  if (window.__emberAutoAuthObserver) {{
    try {{ window.__emberAutoAuthObserver.disconnect(); }} catch (e) {{}}
    window.__emberAutoAuthObserver = null;
  }}

  const USER_HINT_RE = /user|email|mail|login|phone|tel|mobile|account|handle|identifier/i;
  const SEARCH_HINT_RE = /search|query|find/i;
  const AUTH_URL_RE = /login|signin|sign-in|log-in|auth|account|sso|oauth|session/i;
  const SUBMIT_TEXT_RE = /^(sign\\s*in|log\\s*in|login|continue|next|submit|enter)$/i;

  function isVisible(el) {{
    if (!el) return false;
    const style = window.getComputedStyle(el);
    if (style.display === "none" || style.visibility === "hidden" || style.opacity === "0") {{
      return false;
    }}
    return el.offsetWidth > 0 || el.offsetHeight > 0 || el.getClientRects().length > 0;
  }}

  function setNativeValue(el, value) {{
    try {{
      const setter = Object.getOwnPropertyDescriptor(window.HTMLInputElement.prototype, "value").set;
      if (setter) {{
        setter.call(el, value);
      }} else {{
        el.value = value;
      }}
    }} catch (e) {{
      el.value = value;
    }}
    el.dispatchEvent(new Event("input", {{ bubbles: true }}));
    el.dispatchEvent(new Event("change", {{ bubbles: true }}));
  }}

  function isUserInput(el, strict) {{
    if (!el || el.tagName !== "INPUT") return false;
    const t = (el.type || "text").toLowerCase();
    if (!["text", "email", "tel", ""].includes(t)) return false;
    if (el.disabled || el.readOnly || !isVisible(el)) return false;
    const role = (el.getAttribute("role") || "").toLowerCase();
    const meta = [el.name, el.id, el.placeholder, el.getAttribute("aria-label")].join(" ");
    if (role === "searchbox" || el.name === "q" || SEARCH_HINT_RE.test(meta)) return false;
    if (!strict) return true;
    const ac = (el.getAttribute("autocomplete") || "").toLowerCase();
    return t === "email" || t === "tel" || ac.includes("username") || ac.includes("email") || USER_HINT_RE.test(meta);
  }}

  function findPasswordInput() {{
    const inputs = Array.from(document.querySelectorAll('input[type="password"]'));
    for (const el of inputs) {{
      if (!el.disabled && !el.readOnly && isVisible(el)) return el;
    }}
    return null;
  }}

  function findUserInput(scope, pwInput, strict) {{
    const root = scope && scope.querySelectorAll ? scope : document;
    const candidates = Array.from(root.querySelectorAll("input")).filter((el) => isUserInput(el, false));
    for (const el of candidates) {{
      if (isUserInput(el, true)) return el;
    }}
    if (strict) return null;
    if (pwInput) {{
      const all = Array.from(root.querySelectorAll("input"));
      const idx = all.indexOf(pwInput);
      for (let i = idx - 1; i >= 0; i--) {{
        if (isUserInput(all[i], false)) return all[i];
      }}
    }}
    return candidates.length > 0 ? candidates[0] : null;
  }}

  function findSubmitButton(scope) {{
    const root = scope && scope.querySelectorAll ? scope : document;
    const direct = root.querySelector('button[type="submit"]:not([disabled]), input[type="submit"]:not([disabled])');
    if (direct && isVisible(direct)) return direct;

    const buttons = Array.from(root.querySelectorAll('button:not([disabled]), input[type="button"]:not([disabled]), [role="button"]'));
    for (const btn of buttons) {{
      if (!isVisible(btn)) continue;
      const type = (btn.getAttribute("type") || "").toLowerCase();
      if (type === "reset") continue;
      const txt = (btn.innerText || btn.value || btn.getAttribute("aria-label") || "").trim();
      if (SUBMIT_TEXT_RE.test(txt)) return btn;
    }}
    if (scope && scope.tagName === "FORM") {{
      const fallback = scope.querySelector('button:not([type="button"]):not([type="reset"]):not([disabled])');
      if (fallback && isVisible(fallback)) return fallback;
    }}
    return null;
  }}

  function submitForm(form, targetInput) {{
    const btn = findSubmitButton(form || document);
    if (btn) {{
      btn.click();
      return true;
    }}
    if (form && typeof form.requestSubmit === "function") {{
      try {{ form.requestSubmit(); return true; }} catch (e) {{}}
    }}
    if (form && typeof form.submit === "function") {{
      try {{ form.submit(); return true; }} catch (e) {{}}
    }}
    if (targetInput) {{
      targetInput.dispatchEvent(new KeyboardEvent("keydown", {{ key: "Enter", code: "Enter", keyCode: 13, bubbles: true }}));
      targetInput.dispatchEvent(new KeyboardEvent("keyup", {{ key: "Enter", code: "Enter", keyCode: 13, bubbles: true }}));
      return true;
    }}
    return false;
  }}

  function attemptAuth() {{
    const pwInput = findPasswordInput();
    if (pwInput && ALLOW_PW_STEP) {{
      const scope = pwInput.form || document;
      const userInput = USERNAME ? findUserInput(scope, pwInput, false) : null;
      if (userInput && userInput.value !== USERNAME) {{
        setNativeValue(userInput, USERNAME);
      }}
      setNativeValue(pwInput, PASSWORD);
      const step = userInput ? "full" : "pw";
      console.debug("{AUTO_AUTH_MSG_PREFIX}" + JSON.stringify({{ step: step, origin: location.origin }}));
      setTimeout(function() {{ submitForm(pwInput.form, pwInput); }}, 120);
      return true;
    }}

    if (!pwInput && ALLOW_USER_STEP && USERNAME) {{
      const isAuthContext = AUTH_URL_RE.test(location.hostname + location.pathname);
      const userInput = findUserInput(document, null, true);
      if (userInput) {{
        const scope = userInput.form || document;
        const submitBtn = findSubmitButton(scope);
        if (isAuthContext || submitBtn) {{
          setNativeValue(userInput, USERNAME);
          console.debug("{AUTO_AUTH_MSG_PREFIX}" + JSON.stringify({{ step: "user", origin: location.origin }}));
          setTimeout(function() {{ submitForm(userInput.form, userInput); }}, 120);
          return true;
        }}
      }}
    }}
    return false;
  }}

  if (attemptAuth()) return;

  if (document.body) {{
    const observer = new MutationObserver(function() {{
      if (attemptAuth()) {{
        observer.disconnect();
        window.__emberAutoAuthObserver = null;
      }}
    }});
    window.__emberAutoAuthObserver = observer;
    observer.observe(document.body, {{ childList: true, subtree: true }});
    setTimeout(function() {{
      if (window.__emberAutoAuthObserver === observer) {{
        observer.disconnect();
        window.__emberAutoAuthObserver = null;
      }}
    }}, 3500);
  }}
}})();
"""


class EmberWebEnginePage(QWebEnginePage):
    auth_submitted = pyqtSignal(str, str, str, str)
    auto_auth_triggered = pyqtSignal(str, str)
    newtab_navigate_requested = pyqtSignal(str)

    def javaScriptConsoleMessage(
        self,
        level: QWebEnginePage.JavaScriptConsoleMessageLevel,
        message: str | None,
        lineNumber: int,
        sourceID: str | None,
    ) -> None:
        if message and message.startswith(NEWTAB_NAV_MSG_PREFIX):
            query = message[len(NEWTAB_NAV_MSG_PREFIX):].strip()
            if query:
                self.newtab_navigate_requested.emit(query)
            return
        if message and message.startswith(AUTH_MSG_PREFIX):
            raw = message[len(AUTH_MSG_PREFIX):]
            try:
                payload = json.loads(raw)
            except ValueError:
                return
            if not isinstance(payload, dict):
                return
            url = str(payload.get("url", "")).strip()
            username = str(payload.get("username", "")).strip()
            password = str(payload.get("password", ""))
            parsed = urlparse(url)
            site = parsed.netloc.strip()
            if site and password:
                origin = f"{parsed.scheme}://{site}" if parsed.scheme in ("http", "https") else url
                self.auth_submitted.emit(site, origin, username, password)
            return
        if message and message.startswith(AUTO_AUTH_MSG_PREFIX):
            raw = message[len(AUTO_AUTH_MSG_PREFIX):]
            try:
                payload = json.loads(raw)
            except ValueError:
                return
            if isinstance(payload, dict):
                step = str(payload.get("step", "")).strip()
                origin = str(payload.get("origin", "")).strip()
                if step and origin:
                    self.auto_auth_triggered.emit(step, origin)
            return
        super().javaScriptConsoleMessage(level, message, lineNumber, sourceID)


@dataclass(frozen=True)
class FavouriteItem:
    title: str
    url: str
    icon_data: str = ""


def _normalize_url(url: str) -> str:
    return url.strip().rstrip("/")


def _icon_to_base64(icon: QIcon | None) -> str:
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


def _base64_to_icon(icon_data: str) -> QIcon | None:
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


def _draw_globe_icon(painter: QPainter, center: QPointF, color: QColor, radius: float = 6.0) -> None:
    pen = QPen(color, 1.3, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap, Qt.PenJoinStyle.RoundJoin)
    painter.setPen(pen)
    painter.setBrush(Qt.BrushStyle.NoBrush)
    painter.drawEllipse(center, radius, radius)
    painter.drawEllipse(center, radius * 0.48, radius)
    painter.drawLine(
        QPointF(center.x() - radius + 0.6, center.y()),
        QPointF(center.x() + radius - 0.6, center.y()),
    )


class FavouritesStore(QObject):
    changed = pyqtSignal()

    def __init__(self, path: Path = FAVOURITES_PATH, parent: QObject | None = None) -> None:
        super().__init__(parent)
        self._path = path
        self._items: list[FavouriteItem] = []
        self._nam = QNetworkAccessManager(self)
        self._nam.setRedirectPolicy(QNetworkRequest.RedirectPolicy.NoLessSafeRedirectPolicy)
        self._pending_fetches: set[str] = set()
        self._load()
        for item in self._items:
            if not item.icon_data:
                self._fetch_favicon(item.url)

    def items(self) -> list[FavouriteItem]:
        return list(self._items)

    def is_favourite(self, url: str) -> bool:
        target = _normalize_url(url)
        if not target:
            return False
        return any(_normalize_url(item.url) == target for item in self._items)

    def add(self, title: str, url: str, icon: QIcon | None = None) -> None:
        cleaned_url = url.strip()
        if not cleaned_url:
            return
        target = _normalize_url(cleaned_url)
        cleaned_title = title.strip() or cleaned_url
        icon_data = _icon_to_base64(icon)
        for i, item in enumerate(self._items):
            if _normalize_url(item.url) == target:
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
        icon_data = _icon_to_base64(icon)
        if not icon_data:
            return
        target = _normalize_url(url)
        for i, item in enumerate(self._items):
            if _normalize_url(item.url) == target:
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
        target = _normalize_url(url)
        new_items = [item for item in self._items if _normalize_url(item.url) != target]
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
        norm = _normalize_url(page_url)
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
        norm = _normalize_url(page_url)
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
            norm = _normalize_url(url)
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


def _format_bytes(num_bytes: int) -> str:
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


def _filetype_badge_info(filename: str) -> tuple[str, QColor]:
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


def _draw_filetype_icon(painter: QPainter, rect: QRectF, filename: str, theme: ThemeColors) -> None:
    label, badge_color = _filetype_badge_info(filename)

    x = rect.left()
    y = rect.top()
    w = rect.width()
    h = rect.height()
    fold = 7.0
    r = 3.0

    # Document outline with top-right folded dog-ear corner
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

    painter.setPen(QPen(theme.tab_separator, 1.1, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap, Qt.PenJoinStyle.RoundJoin))
    painter.setBrush(theme.toolbar_bg)
    painter.drawPath(page)

    # Folded corner crease
    crease = QPainterPath()
    crease.moveTo(x + w - fold, y)
    crease.lineTo(x + w - fold, y + fold - 1.0)
    crease.quadTo(x + w - fold, y + fold, x + w - fold + 1.0, y + fold)
    crease.lineTo(x + w, y + fold)
    painter.setBrush(Qt.BrushStyle.NoBrush)
    painter.drawPath(crease)

    # Subtle decorative text lines above badge
    line_pen = QPen(theme.tab_separator, 1.1, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap)
    painter.setPen(line_pen)
    painter.drawLine(QPointF(x + 5.0, y + 9.0), QPointF(x + w - fold - 3.0, y + 9.0))
    painter.drawLine(QPointF(x + 5.0, y + 13.0), QPointF(x + w - 5.0, y + 13.0))

    # Extension badge pill at bottom of document icon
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

    def _on_state_changed(self, item: DownloadItem, state: QWebEngineDownloadRequest.DownloadState) -> None:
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


def _format_history_timestamp(ts: float) -> str:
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
        norm = _normalize_url(cleaned_url)
        host = parsed.netloc.lower()
        cleaned_title = title.strip() or parsed.netloc
        icon_data = _icon_to_base64(icon)
        if icon_data:
            self._host_icons[host] = icon_data
        else:
            icon_data = self._host_icons.get(host, "")

        # Deduplicate rapid consecutive visits/redirects to the exact same URL
        if self._entries:
            top = self._entries[0]
            if _normalize_url(top.url) == norm and (now - top.visited_at) <= 30.0:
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
        norm = _normalize_url(url)
        for entry in self._entries:
            if _normalize_url(entry.url) == norm:
                if entry.title != cleaned_title:
                    entry.title = cleaned_title
                    self._save()
                    self.changed.emit()
                return

    def update_icon(self, url: str, icon: QIcon | None) -> None:
        icon_data = _icon_to_base64(icon)
        if not icon_data or not url.strip():
            return
        host = self._host_key(url)
        if host and self._host_icons.get(host) == icon_data:
            return
        if host:
            self._host_icons[host] = icon_data
        norm = _normalize_url(url)
        updated = False
        for entry in self._entries:
            if (host and self._host_key(entry.url) == host) or _normalize_url(entry.url) == norm:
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


def _base_domain(host: str) -> str:
    clean = host.strip().lower().split(":")[0]
    parts = [p for p in clean.split(".") if p]
    if len(parts) <= 2:
        return ".".join(parts)
    last_two = ".".join(parts[-2:])
    if last_two in _TWO_PART_TLDS and len(parts) >= 3:
        return ".".join(parts[-3:])
    return last_two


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
        root = _base_domain(host)

        # Tier 1: exact netloc match
        for entry in self._entries:
            if entry.site.lower() == netloc:
                return entry
        # Tier 2: host match ignoring www.
        for entry in self._entries:
            entry_host = entry.site.lower().split(":")[0].removeprefix("www.")
            if entry_host == bare:
                return entry
        # Tier 3: same registrable base domain (e.g. accounts.example.com <-> example.com)
        if "." in root:
            for entry in self._entries:
                if _base_domain(entry.site) == root:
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
        cleaned_url = url.strip() or f"https://{cleaned_site}"
        cleaned_user = username.strip()
        if not cleaned_site or not password:
            return

        now = time.time()
        icon_data = _icon_to_base64(icon)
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
        icon_data = _icon_to_base64(icon)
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
        self._nam = QNetworkAccessManager(self)
        self._nam.setRedirectPolicy(QNetworkRequest.RedirectPolicy.NoLessSafeRedirectPolicy)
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
        target = _normalize_url(cleaned_url)
        cleaned_title = title.strip() or parsed.netloc
        icon_data = _icon_to_base64(icon)

        for i, item in enumerate(self._items):
            if _normalize_url(item.url) == target:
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
        icon_data = _icon_to_base64(icon)
        if not icon_data or not url.strip():
            return
        target_host = urlparse(url).netloc.lower().removeprefix("www.")
        target_norm = _normalize_url(url)
        updated = False
        for item in self._items:
            item_host = urlparse(item.url).netloc.lower().removeprefix("www.")
            if (_normalize_url(item.url) == target_norm or (target_host and item_host == target_host)) and item.icon_data != icon_data:
                item.icon_data = icon_data
                updated = True
        if updated:
            self._save()
            self.changed.emit()

    def _fetch_favicon(self, page_url: str, fallback: bool = False) -> None:
        norm = _normalize_url(page_url)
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
        norm = _normalize_url(page_url)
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
            norm = _normalize_url(url)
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


def _ensure_desktop_entry() -> bool:
    if getattr(sys, "frozen", False):
        exec_line = f'"{Path(sys.executable).resolve()}" %u'
    else:
        launcher = shutil.which("ember-browser")
        if launcher:
            exec_line = f'"{launcher}" %u'
        else:
            script_path = Path(__file__).resolve()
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


def _star_path(cx: float, cy: float, outer_r: float, inner_r: float) -> QPainterPath:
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
    SearchEngine(
        key="google",
        name="Google",
        home_url="https://google.com",
        search_template="https://www.google.com/search?q=%s",
        badge_color="#4285f4",
        monogram="G",
    ),
    SearchEngine(
        key="duckduckgo",
        name="DuckDuckGo",
        home_url="https://duckduckgo.com",
        search_template="https://duckduckgo.com/?q=%s",
        badge_color="#de5833",
        monogram="D",
    ),
    SearchEngine(
        key="brave",
        name="Brave Search",
        home_url="https://search.brave.com",
        search_template="https://search.brave.com/search?q=%s",
        badge_color="#fb542b",
        monogram="B",
    ),
    SearchEngine(
        key="startpage",
        name="Startpage",
        home_url="https://www.startpage.com",
        search_template="https://www.startpage.com/sp/search?query=%s",
        badge_color="#6573ff",
        monogram="S",
    ),
    SearchEngine(
        key="kagi",
        name="Kagi",
        home_url="https://kagi.com",
        search_template="https://kagi.com/search?q=%s",
        badge_color="#e5a00d",
        monogram="K",
    ),
    SearchEngine(
        key="bing",
        name="Bing",
        home_url="https://www.bing.com",
        search_template="https://www.bing.com/search?q=%s",
        badge_color="#00809d",
        monogram="b",
    ),
    SearchEngine(
        key="ecosia",
        name="Ecosia",
        home_url="https://www.ecosia.org",
        search_template="https://www.ecosia.org/search?q=%s",
        badge_color="#36a65b",
        monogram="E",
    ),
    SearchEngine(
        key="qwant",
        name="Qwant",
        home_url="https://www.qwant.com",
        search_template="https://www.qwant.com/?q=%s",
        badge_color="#5c97ff",
        monogram="Q",
    ),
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
        self._nam = QNetworkAccessManager(self)
        self._nam.setRedirectPolicy(QNetworkRequest.RedirectPolicy.NoLessSafeRedirectPolicy)
        self._pending_fetches: set[str] = set()
        self._load()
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
        icon = _base64_to_icon(data)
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
                    icon_data = _icon_to_base64(icon)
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
        if key not in _SEARCH_ENGINE_MAP:
            return
        if self._key == key:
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
        custom_name = str(raw.get("custom_name", "")).strip()
        custom_template = str(raw.get("custom_template", "")).strip()
        self._custom_name = custom_name
        self._custom_template = custom_template
        icons = raw.get("icons", {})
        if isinstance(icons, dict):
            self._icons = {
                str(k): str(v).strip()
                for k, v in icons.items()
                if isinstance(k, str) and str(v).strip()
            }
        if key == "custom" and custom_template:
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


_SHARED_SEARCH_ENGINE_STORE: SearchEngineStore | None = None


def _get_search_engine_store() -> SearchEngineStore:
    global _SHARED_SEARCH_ENGINE_STORE
    if _SHARED_SEARCH_ENGINE_STORE is None:
        _SHARED_SEARCH_ENGINE_STORE = SearchEngineStore(parent=QApplication.instance())
    return _SHARED_SEARCH_ENGINE_STORE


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


_SHARED_ZOOM_STORE: ZoomStore | None = None


def _get_zoom_store() -> ZoomStore:
    global _SHARED_ZOOM_STORE
    if _SHARED_ZOOM_STORE is None:
        _SHARED_ZOOM_STORE = ZoomStore(parent=QApplication.instance())
    return _SHARED_ZOOM_STORE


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


def _build_reader_mode_js(theme: ThemeColors) -> str:
    colors = json.dumps(
        {
            "bg": theme.background.name(),
            "card": theme.toolbar_bg.name(),
            "fg": theme.foreground.name(),
            "muted": theme.muted_foreground.name(),
            "accent": theme.accent.name(),
            "border": theme.border.name(),
        }
    )
    return f"""
(function() {{
  if (window.__emberReaderActive) {{
    location.reload();
    return;
  }}
  const C = {colors};
  const BAD_RE = /nav|header|footer|sidebar|aside|menu|comment|cookie|banner|advert|promo|social|share|related|popup|modal/i;
  const titleEl = document.querySelector("h1") || document.querySelector("title");
  const title = (titleEl ? titleEl.textContent : document.title || "").trim() || document.title;
  const bylineEl = document.querySelector('[rel="author"], .byline, .author, [itemprop="author"]');
  const byline = bylineEl ? (bylineEl.textContent || "").trim().slice(0, 120) : "";

  function scoreNode(el) {{
    if (!el || !el.textContent) return 0;
    const tag = el.tagName;
    if (tag === "SCRIPT" || tag === "STYLE" || tag === "NAV" || tag === "FOOTER" || tag === "HEADER" || tag === "ASIDE") return -1000;
    const meta = (el.id || "") + " " + (typeof el.className === "string" ? el.className : "");
    let score = 0;
    if (tag === "ARTICLE") score += 400;
    if (tag === "MAIN") score += 260;
    if (BAD_RE.test(meta)) score -= 300;
    const ps = el.querySelectorAll("p");
    for (const p of ps) {{
      const txt = (p.textContent || "").trim();
      if (txt.length >= 40) score += Math.min(txt.length, 400);
    }}
    return score;
  }}

  let best = document.querySelector("article") || document.querySelector("main") || document.body;
  let bestScore = scoreNode(best);
  const candidates = document.querySelectorAll("article, main, section, div");
  for (const el of candidates) {{
    const s = scoreNode(el);
    if (s > bestScore) {{
      bestScore = s;
      best = el;
    }}
  }}

  const clone = best.cloneNode(true);
  clone.querySelectorAll("script, style, noscript, iframe, form, button, input, nav, aside, footer, svg").forEach(n => n.remove());
  clone.querySelectorAll("*").forEach(n => {{
    const meta = (n.id || "") + " " + (typeof n.className === "string" ? n.className : "");
    if (BAD_RE.test(meta) && (n.textContent || "").trim().length < 400) {{
      n.remove();
      return;
    }}
    n.removeAttribute("style");
    n.removeAttribute("class");
    n.removeAttribute("width");
    n.removeAttribute("height");
  }});

  const host = location.hostname.replace(/^www\\./, "");
  const wrapper = document.createElement("div");
  wrapper.id = "__ember_reader_root";
  const headerHtml = `<header class="er-head"><div class="er-meta">${{host}}${{byline ? " · " + byline.replace(/</g, "&lt;") : ""}}</div><h1>${{title.replace(/</g, "&lt;")}}</h1></header>`;
  wrapper.innerHTML = headerHtml;
  const bodyDiv = document.createElement("article");
  bodyDiv.className = "er-body";
  bodyDiv.appendChild(clone);
  wrapper.appendChild(bodyDiv);

  document.head.innerHTML = `<meta charset="utf-8"><title>${{title.replace(/</g, "&lt;")}}</title><style>
    * {{ box-sizing: border-box; }}
    html, body {{
      margin: 0; padding: 0;
      background: ${{C.bg}}; color: ${{C.fg}};
      font-family: -apple-system, BlinkMacSystemFont, "Inter", "Segoe UI", system-ui, sans-serif;
      font-size: 18px; line-height: 1.72;
      -webkit-font-smoothing: antialiased;
    }}
    #__ember_reader_root {{
      max-width: 720px; margin: 36px auto 72px; padding: 36px 40px;
      background: ${{C.card}}; border: 1px solid ${{C.border}}; border-radius: 16px;
    }}
    .er-head {{ border-bottom: 1px solid ${{C.border}}; padding-bottom: 18px; margin-bottom: 24px; }}
    .er-meta {{ font-size: 13px; color: ${{C.muted}}; margin-bottom: 8px; }}
    .er-head h1 {{ margin: 0; font-size: 30px; line-height: 1.25; font-weight: 700; color: ${{C.fg}}; }}
    .er-body h1, .er-body h2, .er-body h3, .er-body h4 {{ line-height: 1.3; margin-top: 1.6em; color: ${{C.fg}}; }}
    .er-body p {{ margin: 0 0 1.15em; }}
    .er-body a {{ color: ${{C.accent}}; text-decoration: underline; text-underline-offset: 3px; }}
    .er-body img {{ max-width: 100%; height: auto; border-radius: 10px; margin: 16px 0; display: block; }}
    .er-body blockquote {{
      margin: 20px 0; padding: 8px 18px;
      border-left: 3px solid ${{C.accent}}; color: ${{C.muted}};
    }}
    .er-body pre, .er-body code {{
      background: ${{C.bg}}; border-radius: 6px; font-family: ui-monospace, monospace; font-size: 0.88em;
    }}
    .er-body pre {{ padding: 14px 16px; overflow-x: auto; border: 1px solid ${{C.border}}; }}
    .er-body code {{ padding: 2px 5px; }}
    .er-body ul, .er-body ol {{ padding-left: 24px; margin: 0 0 1.2em; }}
    .er-body li {{ margin-bottom: 0.45em; }}
  </style>`;
  document.body.innerHTML = "";
  document.body.appendChild(wrapper);
  window.scrollTo(0, 0);
  window.__emberReaderActive = true;
}})();
"""


@dataclass(frozen=True)
class SearchBang:
    keyword: str  # without leading "!", e.g. "yt"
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


def _build_newtab_html(
    theme: ThemeColors,
    engine: SearchEngine,
    shortcuts: list[ShortcutItem],
    favourites: list[FavouriteItem],
    incognito: bool = False,
) -> str:
    tiles: list[tuple[str, str, str]] = []
    seen: set[str] = set()
    for sc in shortcuts:
        norm = _normalize_url(sc.url)
        if norm and norm not in seen:
            seen.add(norm)
            tiles.append((sc.title, sc.url, sc.icon_data))
        if len(tiles) >= 8:
            break
    if len(tiles) < 8:
        for fav in favourites:
            norm = _normalize_url(fav.url)
            if norm and norm not in seen:
                seen.add(norm)
                tiles.append((fav.title, fav.url, fav.icon_data))
            if len(tiles) >= 8:
                break

    tile_html_parts: list[str] = []
    for title, url, icon_data in tiles:
        safe_title = html.escape(title[:22] or urlparse(url).netloc or url)
        safe_url = html.escape(url, quote=True)
        if icon_data:
            icon_markup = f'<img src="data:image/png;base64,{html.escape(icon_data, quote=True)}" alt="">'
        else:
            letter = html.escape((title.strip() or urlparse(url).netloc.removeprefix("www.") or "?")[0].upper())
            icon_markup = f'<span class="mono">{letter}</span>'
        tile_html_parts.append(
            f'<a class="tile" href="{safe_url}" title="{html.escape(title, quote=True)}">'
            f'<div class="tile-icon">{icon_markup}</div>'
            f'<div class="tile-label">{safe_title}</div>'
            f'</a>'
        )
    tiles_block = (
        f'<section class="tiles">{"".join(tile_html_parts)}</section>'
        if tile_html_parts
        else ""
    )

    incognito_badge = (
        '<div class="incognito-pill">Incognito Mode · History &amp; session are not saved</div>'
        if incognito
        else ""
    )
    placeholder = html.escape(f"Search {engine.name} or enter URL")
    prefix_js = json.dumps(NEWTAB_NAV_MSG_PREFIX)

    return f"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8">
<title>{"Incognito" if incognito else "New tab"}</title>
<style>
  * {{ box-sizing: border-box; }}
  html, body {{
    margin: 0; padding: 0; height: 100%;
    background: {theme.background.name()};
    color: {theme.foreground.name()};
    font-family: -apple-system, BlinkMacSystemFont, "Inter", "Segoe UI", system-ui, sans-serif;
    -webkit-font-smoothing: antialiased;
    user-select: none;
  }}
  .wrap {{
    min-height: 100%;
    display: flex; flex-direction: column;
    align-items: center; justify-content: center;
    padding: 36px 24px 64px;
    gap: 22px;
  }}
  .clock {{
    font-size: 56px; font-weight: 600; letter-spacing: -1.5px;
    line-height: 1; color: {theme.foreground.name()};
  }}
  .date {{
    font-size: 13px; color: {theme.muted_foreground.name()};
    margin-top: -12px;
  }}
  .incognito-pill {{
    font-size: 12px; font-weight: 500;
    color: {theme.accent.name()};
    background: {theme.toolbar_bg.name()};
    border: 1px solid {theme.tab_divider.name()};
    border-radius: 999px;
    padding: 5px 14px;
  }}
  .search-form {{
    width: 100%; max-width: 560px;
    display: flex; align-items: center; gap: 10px;
    background: {theme.toolbar_bg.name()};
    border: 1px solid {theme.border.name()};
    border-radius: 999px;
    padding: 10px 18px;
    transition: border-color 0.15s ease;
  }}
  .search-form:focus-within {{
    border-color: {theme.accent.name()};
    box-shadow: 0 0 0 2px {theme.accent.name()}33;
  }}
  .search-icon {{
    width: 16px; height: 16px; flex: 0 0 16px;
    color: {theme.muted_foreground.name()};
  }}
  .search-input {{
    flex: 1; border: none; outline: none;
    background: transparent;
    color: {theme.foreground.name()};
    font-size: 14px;
  }}
  .search-input::placeholder {{ color: {theme.muted_foreground.name()}; }}
  .tiles {{
    display: grid;
    grid-template-columns: repeat(auto-fit, minmax(84px, 92px));
    justify-content: center;
    gap: 12px;
    width: 100%; max-width: 560px;
    margin-top: 6px;
  }}
  .tile {{
    display: flex; flex-direction: column; align-items: center; gap: 8px;
    padding: 12px 8px;
    border-radius: 12px;
    text-decoration: none;
    color: {theme.foreground.name()};
    background: transparent;
    transition: background 0.12s ease;
  }}
  .tile:hover {{ background: {theme.toolbar_bg.name()}; }}
  .tile-icon {{
    width: 44px; height: 44px;
    border-radius: 12px;
    background: {theme.toolbar_bg.name()};
    border: 1px solid {theme.tab_divider.name()};
    display: flex; align-items: center; justify-content: center;
  }}
  .tile-icon img {{ width: 22px; height: 22px; object-fit: contain; }}
  .mono {{ font-size: 17px; font-weight: 700; color: {theme.accent.name()}; }}
  .tile-label {{
    font-size: 11px; color: {theme.muted_foreground.name()};
    max-width: 82px; overflow: hidden; text-overflow: ellipsis; white-space: nowrap;
    text-align: center;
  }}
</style>
</head>
<body>
  <main class="wrap">
    <div id="clock" class="clock"></div>
    <div id="date" class="date"></div>
    {incognito_badge}
    <form id="sf" class="search-form" autocomplete="off">
      <svg class="search-icon" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round">
        <circle cx="11" cy="11" r="7"></circle><line x1="21" y1="21" x2="16.65" y2="16.65"></line>
      </svg>
      <input id="si" class="search-input" type="text" placeholder="{placeholder}" autofocus>
    </form>
    {tiles_block}
  </main>
<script>
(function() {{
  const PREFIX = {prefix_js};
  const clockEl = document.getElementById("clock");
  const dateEl = document.getElementById("date");
  function tick() {{
    const now = new Date();
    clockEl.textContent = now.toLocaleTimeString([], {{ hour: "2-digit", minute: "2-digit" }});
    dateEl.textContent = now.toLocaleDateString([], {{ weekday: "long", month: "long", day: "numeric" }});
  }}
  tick();
  setInterval(tick, 15000);
  const input = document.getElementById("si");
  document.getElementById("sf").addEventListener("submit", function(ev) {{
    ev.preventDefault();
    const q = (input.value || "").trim();
    if (q) console.debug(PREFIX + q);
  }});
}})();
</script>
</body>
</html>"""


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
    kind: str  # "search", "favourite", "history"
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
        self._nam = QNetworkAccessManager(self)
        self._nam.setRedirectPolicy(QNetworkRequest.RedirectPolicy.NoLessSafeRedirectPolicy)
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


@dataclass(frozen=True)
class ThemeColors:
    background: QColor
    toolbar_bg: QColor
    foreground: QColor
    muted_foreground: QColor
    border: QColor
    tab_divider: QColor
    tab_separator: QColor
    tab_hover_bg: QColor
    button_hover: QColor
    button_pressed: QColor
    close_hover: QColor
    close_pressed: QColor
    close_hover_fg: QColor
    search_bg: QColor
    search_hover_bg: QColor
    search_focus_bg: QColor
    search_border: QColor
    accent: QColor


LIGHT_THEME = ThemeColors(
    background=QColor("#eef0f4"),
    toolbar_bg=QColor("#ffffff"),
    foreground=QColor("#2e2e2e"),
    muted_foreground=QColor("#686b73"),
    border=QColor("#cfd4dc"),
    tab_divider=QColor("#d7dbe2"),
    tab_separator=QColor("#c5cad3"),
    tab_hover_bg=QColor(0, 0, 0, 14),
    button_hover=QColor(0, 0, 0, 18),
    button_pressed=QColor(0, 0, 0, 34),
    close_hover=QColor("#e01b24"),
    close_pressed=QColor("#c01c28"),
    close_hover_fg=QColor("#ffffff"),
    search_bg=QColor("#f1f3f6"),
    search_hover_bg=QColor("#e8ebf0"),
    search_focus_bg=QColor("#ffffff"),
    search_border=QColor(0, 0, 0, 18),
    accent=QColor("#3584e4"),
)

DARK_THEME = ThemeColors(
    background=QColor("#1f2024"),
    toolbar_bg=QColor("#303136"),
    foreground=QColor("#f2f2f2"),
    muted_foreground=QColor("#a0a4ae"),
    border=QColor("#3a3c42"),
    tab_divider=QColor("#3e4047"),
    tab_separator=QColor("#454851"),
    tab_hover_bg=QColor(255, 255, 255, 16),
    button_hover=QColor(255, 255, 255, 22),
    button_pressed=QColor(255, 255, 255, 38),
    close_hover=QColor("#e01b24"),
    close_pressed=QColor("#c01c28"),
    close_hover_fg=QColor("#ffffff"),
    search_bg=QColor("#202124"),
    search_hover_bg=QColor("#26272b"),
    search_focus_bg=QColor("#191a1d"),
    search_border=QColor(255, 255, 255, 20),
    accent=QColor("#62a0ea"),
)


@dataclass(frozen=True)
class ThemePreset:
    key: str
    name: str
    description: str
    light: ThemeColors
    dark: ThemeColors


def _make_light_theme(
    background: str,
    toolbar_bg: str,
    foreground: str,
    muted_foreground: str,
    border: str,
    tab_divider: str,
    tab_separator: str,
    search_bg: str,
    search_hover_bg: str,
    search_focus_bg: str,
    accent: str,
) -> ThemeColors:
    return ThemeColors(
        background=QColor(background),
        toolbar_bg=QColor(toolbar_bg),
        foreground=QColor(foreground),
        muted_foreground=QColor(muted_foreground),
        border=QColor(border),
        tab_divider=QColor(tab_divider),
        tab_separator=QColor(tab_separator),
        tab_hover_bg=QColor(0, 0, 0, 14),
        button_hover=QColor(0, 0, 0, 18),
        button_pressed=QColor(0, 0, 0, 34),
        close_hover=QColor("#e01b24"),
        close_pressed=QColor("#c01c28"),
        close_hover_fg=QColor("#ffffff"),
        search_bg=QColor(search_bg),
        search_hover_bg=QColor(search_hover_bg),
        search_focus_bg=QColor(search_focus_bg),
        search_border=QColor(0, 0, 0, 18),
        accent=QColor(accent),
    )


def _make_dark_theme(
    background: str,
    toolbar_bg: str,
    foreground: str,
    muted_foreground: str,
    border: str,
    tab_divider: str,
    tab_separator: str,
    search_bg: str,
    search_hover_bg: str,
    search_focus_bg: str,
    accent: str,
) -> ThemeColors:
    return ThemeColors(
        background=QColor(background),
        toolbar_bg=QColor(toolbar_bg),
        foreground=QColor(foreground),
        muted_foreground=QColor(muted_foreground),
        border=QColor(border),
        tab_divider=QColor(tab_divider),
        tab_separator=QColor(tab_separator),
        tab_hover_bg=QColor(255, 255, 255, 16),
        button_hover=QColor(255, 255, 255, 22),
        button_pressed=QColor(255, 255, 255, 38),
        close_hover=QColor("#e01b24"),
        close_pressed=QColor("#c01c28"),
        close_hover_fg=QColor("#ffffff"),
        search_bg=QColor(search_bg),
        search_hover_bg=QColor(search_hover_bg),
        search_focus_bg=QColor(search_focus_bg),
        search_border=QColor(255, 255, 255, 20),
        accent=QColor(accent),
    )


THEME_PRESETS: tuple[ThemePreset, ...] = (
    ThemePreset(
        key="default",
        name="Default",
        description="Clean neutral slate & blue",
        light=LIGHT_THEME,
        dark=DARK_THEME,
    ),
    ThemePreset(
        key="ember",
        name="Ember",
        description="Warm amber, peach & dusk",
        light=_make_light_theme(
            background="#f6ede6",
            toolbar_bg="#fffaf6",
            foreground="#33261f",
            muted_foreground="#7a675c",
            border="#dfd0c5",
            tab_divider="#e5d7cd",
            tab_separator="#d6c4b8",
            search_bg="#f2e7df",
            search_hover_bg="#eadbd0",
            search_focus_bg="#ffffff",
            accent="#d96b38",
        ),
        dark=_make_dark_theme(
            background="#221c1a",
            toolbar_bg="#332926",
            foreground="#f6ece7",
            muted_foreground="#b59f95",
            border="#453733",
            tab_divider="#4a3b36",
            tab_separator="#56443e",
            search_bg="#241d1b",
            search_hover_bg="#2b2320",
            search_focus_bg="#1b1614",
            accent="#f08a58",
        ),
    ),
    ThemePreset(
        key="ocean",
        name="Ocean",
        description="Cool coastal teal & deep navy",
        light=_make_light_theme(
            background="#e7f1f5",
            toolbar_bg="#f8fcfd",
            foreground="#1d2f38",
            muted_foreground="#5c7480",
            border="#c4d9e2",
            tab_divider="#cfe0e8",
            tab_separator="#bdd3dd",
            search_bg="#e6f0f4",
            search_hover_bg="#dce8ee",
            search_focus_bg="#ffffff",
            accent="#168aad",
        ),
        dark=_make_dark_theme(
            background="#162027",
            toolbar_bg="#22313b",
            foreground="#eaf4f8",
            muted_foreground="#96aebc",
            border="#2f424f",
            tab_divider="#344856",
            tab_separator="#3e5565",
            search_bg="#18232b",
            search_hover_bg="#1d2a33",
            search_focus_bg="#111a20",
            accent="#4cc3d9",
        ),
    ),
    ThemePreset(
        key="forest",
        name="Forest",
        description="Soft botanical sage & pine",
        light=_make_light_theme(
            background="#ebf2ec",
            toolbar_bg="#f9fcf9",
            foreground="#203025",
            muted_foreground="#5f7465",
            border="#c9dacb",
            tab_divider="#d2e1d4",
            tab_separator="#c0d3c3",
            search_bg="#e8f0e9",
            search_hover_bg="#dde8df",
            search_focus_bg="#ffffff",
            accent="#2a8f5b",
        ),
        dark=_make_dark_theme(
            background="#18221c",
            toolbar_bg="#24332a",
            foreground="#ecf5ee",
            muted_foreground="#99b0a0",
            border="#32463a",
            tab_divider="#374c3f",
            tab_separator="#415a4b",
            search_bg="#19241e",
            search_hover_bg="#1f2c24",
            search_focus_bg="#121b16",
            accent="#52c488",
        ),
    ),
    ThemePreset(
        key="lavender",
        name="Lavender",
        description="Airy lilac & midnight plum",
        light=_make_light_theme(
            background="#f0ecf7",
            toolbar_bg="#fbf9fe",
            foreground="#2c243a",
            muted_foreground="#6f6582",
            border="#d5cde6",
            tab_divider="#ddd6ec",
            tab_separator="#ccc3df",
            search_bg="#eeeaf6",
            search_hover_bg="#e4def0",
            search_focus_bg="#ffffff",
            accent="#7c5ce6",
        ),
        dark=_make_dark_theme(
            background="#1e1a27",
            toolbar_bg="#2d273a",
            foreground="#f2eef9",
            muted_foreground="#a89ebd",
            border="#3d354f",
            tab_divider="#433a56",
            tab_separator="#4f4566",
            search_bg="#201c2a",
            search_hover_bg="#272233",
            search_focus_bg="#17141f",
            accent="#a78bfa",
        ),
    ),
    ThemePreset(
        key="rose",
        name="Rose",
        description="Muted blush & velvet berry",
        light=_make_light_theme(
            background="#f6ecee",
            toolbar_bg="#fffafb",
            foreground="#352228",
            muted_foreground="#7d616a",
            border="#e2ced4",
            tab_divider="#e8d6dc",
            tab_separator="#dac3cb",
            search_bg="#f4e8ec",
            search_hover_bg="#ebdce1",
            search_focus_bg="#ffffff",
            accent="#cf4a74",
        ),
        dark=_make_dark_theme(
            background="#241a1e",
            toolbar_bg="#36272d",
            foreground="#f8edf1",
            muted_foreground="#b89ca6",
            border="#49353d",
            tab_divider="#4f3a43",
            tab_separator="#5d444f",
            search_bg="#261c20",
            search_hover_bg="#2e2227",
            search_focus_bg="#1c1417",
            accent="#f0749b",
        ),
    ),
    ThemePreset(
        key="midnight",
        name="Midnight",
        description="Crisp silver & deep ink indigo",
        light=_make_light_theme(
            background="#e9edf6",
            toolbar_bg="#fafcff",
            foreground="#1c2233",
            muted_foreground="#5c6680",
            border="#c8d1e4",
            tab_divider="#d2daeb",
            tab_separator="#c0cae0",
            search_bg="#e8edf7",
            search_hover_bg="#dde4f2",
            search_focus_bg="#ffffff",
            accent="#4f6ef7",
        ),
        dark=_make_dark_theme(
            background="#12141b",
            toolbar_bg="#1d212d",
            foreground="#eef1fa",
            muted_foreground="#8f98b3",
            border="#2a3042",
            tab_divider="#30364a",
            tab_separator="#3a4259",
            search_bg="#141720",
            search_hover_bg="#191d28",
            search_focus_bg="#0d0f15",
            accent="#7894ff",
        ),
    ),
)

_THEME_PRESET_MAP: dict[str, ThemePreset] = {p.key: p for p in THEME_PRESETS}


class ThemeStore(QObject):
    changed = pyqtSignal(str)
    VALID_MODES = ("system", "light", "dark")

    def __init__(self, path: Path = THEME_PATH, parent: QObject | None = None) -> None:
        super().__init__(parent)
        self._path = path
        self._preset_key = "default"
        self._mode = "system"
        self._load()

    def preset_key(self) -> str:
        return self._preset_key

    def mode(self) -> str:
        return self._mode

    def effective_dark(self, system_dark: bool) -> bool:
        if self._mode == "light":
            return False
        if self._mode == "dark":
            return True
        return system_dark

    def current_preset(self) -> ThemePreset:
        return _THEME_PRESET_MAP.get(self._preset_key, THEME_PRESETS[0])

    def colors_for(self, dark: bool) -> ThemeColors:
        preset = self.current_preset()
        return preset.dark if dark else preset.light

    def set_preset(self, key: str) -> None:
        if key not in _THEME_PRESET_MAP or key == self._preset_key:
            return
        self._preset_key = key
        self._save()
        self.changed.emit(key)

    def set_mode(self, mode: str) -> None:
        cleaned = mode.strip().lower()
        if cleaned not in self.VALID_MODES or cleaned == self._mode:
            return
        self._mode = cleaned
        self._save()
        self.changed.emit(self._preset_key)

    def _load(self) -> None:
        if not self._path.exists():
            return
        try:
            raw = json.loads(self._path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return
        if isinstance(raw, dict):
            key = str(raw.get("preset", "default")).strip().lower()
            if key == "dawn":
                key = "ember"
            if key in _THEME_PRESET_MAP:
                self._preset_key = key
            mode = str(raw.get("mode", "system")).strip().lower()
            if mode in self.VALID_MODES:
                self._mode = mode

    def _save(self) -> None:
        try:
            self._path.parent.mkdir(parents=True, exist_ok=True)
            self._path.write_text(
                json.dumps({"preset": self._preset_key, "mode": self._mode}, indent=2),
                encoding="utf-8",
            )
        except OSError:
            pass


_SHARED_THEME_STORE: ThemeStore | None = None


def _get_theme_store() -> ThemeStore:
    global _SHARED_THEME_STORE
    if _SHARED_THEME_STORE is None:
        _SHARED_THEME_STORE = ThemeStore(parent=QApplication.instance())
    return _SHARED_THEME_STORE


def _menu_stylesheet(theme: ThemeColors) -> str:
    disabled = QColor(theme.muted_foreground)
    disabled.setAlpha(135)
    disabled_rgba = (
        f"rgba({disabled.red()}, {disabled.green()}, {disabled.blue()}, {disabled.alpha()})"
    )
    return f"""
    QMenu {{
        background-color: {theme.toolbar_bg.name()};
        color: {theme.foreground.name()};
        border: 1px solid {theme.border.name()};
        border-radius: 10px;
        padding: 6px;
        font-size: 12px;
    }}
    QMenu::item {{
        background-color: transparent;
        color: {theme.foreground.name()};
        padding: 6px 20px 6px 12px;
        border-radius: 6px;
        margin: 1px 0px;
    }}
    QMenu::item:selected {{
        background-color: {theme.accent.name()};
        color: #ffffff;
    }}
    QMenu::item:disabled {{
        color: {disabled_rgba};
        background-color: transparent;
    }}
    QMenu::separator {{
        height: 1px;
        background: {theme.tab_divider.name()};
        margin: 5px 8px;
    }}
    """


def _style_context_menu(menu: QMenu, theme: ThemeColors, strip_icons: bool = False) -> None:
    palette = menu.palette()
    palette.setColor(QPalette.ColorRole.Window, theme.toolbar_bg)
    palette.setColor(QPalette.ColorRole.WindowText, theme.foreground)
    palette.setColor(QPalette.ColorRole.Base, theme.toolbar_bg)
    palette.setColor(QPalette.ColorRole.Text, theme.foreground)
    palette.setColor(QPalette.ColorRole.Button, theme.toolbar_bg)
    palette.setColor(QPalette.ColorRole.ButtonText, theme.foreground)
    palette.setColor(QPalette.ColorRole.Highlight, theme.accent)
    palette.setColor(QPalette.ColorRole.HighlightedText, QColor("#ffffff"))
    menu.setPalette(palette)
    menu.setStyleSheet(_menu_stylesheet(theme))

    if strip_icons:
        for action in menu.actions():
            action.setIcon(QIcon())
            sub = action.menu()
            if sub is not None:
                _style_context_menu(sub, theme, strip_icons=True)


class EmberWebEngineView(QWebEngineView):
    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._theme = LIGHT_THEME
        self._context_menu: QMenu | None = None

    def set_theme(self, theme: ThemeColors) -> None:
        self._theme = theme

    def contextMenuEvent(self, event) -> None:
        menu = self.createStandardContextMenu()
        if menu is None:
            return
        _style_context_menu(menu, self._theme, strip_icons=True)
        self._context_menu = menu

        def _cleanup(m: QMenu = menu) -> None:
            if self._context_menu is m:
                self._context_menu = None
            m.deleteLater()

        menu.aboutToHide.connect(_cleanup)
        menu.popup(event.globalPos())


def is_system_dark_mode(app: QGuiApplication) -> bool:
    scheme = app.styleHints().colorScheme()
    if scheme == Qt.ColorScheme.Dark:
        return True
    if scheme == Qt.ColorScheme.Light:
        return False
    return app.palette().color(QPalette.ColorRole.Window).lightness() < 128


class WindowControlButton(QAbstractButton):
    def __init__(self, kind: str, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._kind = kind
        self._hovered = False
        self._theme = LIGHT_THEME

        self.setFixedSize(28, 28)
        self.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.setMouseTracking(True)
        self._update_tooltip()

    def set_kind(self, kind: str) -> None:
        if self._kind != kind:
            self._kind = kind
            self._update_tooltip()
            self.update()

    def set_theme(self, theme: ThemeColors) -> None:
        self._theme = theme
        self.update()

    def _update_tooltip(self) -> None:
        tooltips = {
            "minimize": "Minimize",
            "maximize": "Maximize",
            "restore": "Restore",
            "close": "Close",
        }
        self.setToolTip(tooltips.get(self._kind, ""))

    def sizeHint(self) -> QSize:
        return QSize(28, 28)

    def enterEvent(self, event: QEvent) -> None:
        self._hovered = True
        self.update()
        super().enterEvent(event)

    def leaveEvent(self, event: QEvent) -> None:
        self._hovered = False
        self.update()
        super().leaveEvent(event)

    def paintEvent(self, event) -> None:
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)

        bg: QColor | None = None
        fg = self._theme.foreground
        is_close = self._kind == "close"

        if self.isDown():
            bg = self._theme.close_pressed if is_close else self._theme.button_pressed
            if is_close:
                fg = self._theme.close_hover_fg
        elif self._hovered:
            bg = self._theme.close_hover if is_close else self._theme.button_hover
            if is_close:
                fg = self._theme.close_hover_fg

        if bg is not None:
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(bg)
            painter.drawEllipse(QRectF(1.0, 1.0, self.width() - 2.0, self.height() - 2.0))

        pen = QPen(fg, 1.4, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap, Qt.PenJoinStyle.RoundJoin)
        painter.setPen(pen)
        painter.setBrush(Qt.BrushStyle.NoBrush)

        cx = self.width() / 2.0
        cy = self.height() / 2.0

        if self._kind == "minimize":
            painter.drawLine(QPointF(cx - 4.5, cy + 0.5), QPointF(cx + 4.5, cy + 0.5))
        elif self._kind == "maximize":
            painter.drawRoundedRect(QRectF(cx - 4.5, cy - 4.5, 9.0, 9.0), 1.2, 1.2)
        elif self._kind == "restore":
            front = QRectF(cx - 4.5, cy - 2.5, 7.0, 7.0)
            painter.drawRoundedRect(front, 1.0, 1.0)

            back = QPainterPath()
            back.moveTo(cx - 2.5, cy - 2.5)
            back.lineTo(cx - 2.5, cy - 4.5)
            back.lineTo(cx + 4.5, cy - 4.5)
            back.lineTo(cx + 4.5, cy + 2.5)
            back.lineTo(cx + 2.5, cy + 2.5)
            painter.drawPath(back)
        elif self._kind == "close":
            offset = 4.2
            painter.drawLine(
                QPointF(cx - offset, cy - offset),
                QPointF(cx + offset, cy + offset),
            )
            painter.drawLine(
                QPointF(cx + offset, cy - offset),
                QPointF(cx - offset, cy + offset),
            )


class PillTooltip(QWidget):
    """Themed, pill-shaped in-window tooltip overlay (Wayland-safe, crisp antialiased pill)."""

    SHADOW_PAD = 6
    PILL_HEIGHT = 28
    H_PAD = 12
    MAX_WIDTH = 240
    SHOW_DELAY_MS = 320
    CHAIN_GRACE_SEC = 0.25

    def __init__(self, parent: QWidget) -> None:
        super().__init__(parent)
        self._theme = LIGHT_THEME
        self._text = ""
        self._display_text = ""
        self._target: QWidget | None = None
        self._placement = "below"
        self._last_hidden_at = 0.0

        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)
        self.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating, True)
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
        self.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.setVisible(False)

        self._font = QFont(self.font())
        self._font.setPixelSize(12)
        self._font.setWeight(QFont.Weight.Medium)

        self._show_timer = QTimer(self)
        self._show_timer.setSingleShot(True)
        self._show_timer.setInterval(self.SHOW_DELAY_MS)
        self._show_timer.timeout.connect(self._reveal_pending)

    def set_theme(self, theme: ThemeColors) -> None:
        self._theme = theme
        if self.isVisible():
            self.update()

    def schedule_for(self, target: QWidget, text: str, placement: str = "below") -> None:
        cleaned = text.strip()
        if not cleaned:
            self.hide_for(target)
            return
        self._target = target
        self._text = cleaned
        self._placement = placement
        if self.isVisible() or (time.monotonic() - self._last_hidden_at) <= self.CHAIN_GRACE_SEC:
            self._show_timer.stop()
            self._reveal_pending()
        else:
            self._show_timer.start()

    def update_text_for(self, target: QWidget, text: str) -> None:
        if self._target is not target:
            return
        cleaned = text.strip()
        if not cleaned:
            self.hide_for(target)
            return
        self._text = cleaned
        if self.isVisible():
            self._reveal_pending()

    def hide_for(self, target: QWidget | None = None) -> None:
        if target is not None and self._target is not target:
            return
        self._show_timer.stop()
        self._target = None
        if self.isVisible():
            self.setVisible(False)
            self._last_hidden_at = time.monotonic()

    def _reveal_pending(self) -> None:
        target = self._target
        parent = self.parentWidget()
        if target is None or parent is None or not self._text:
            return
        try:
            if not target.isVisible() or not target.underMouse():
                self._target = None
                return
            anchor = QRect(target.mapTo(parent, QPoint(0, 0)), target.size())
        except RuntimeError:
            self._target = None
            return

        fm = QFontMetrics(self._font)
        max_text_w = self.MAX_WIDTH - self.H_PAD * 2
        self._display_text = fm.elidedText(self._text, Qt.TextElideMode.ElideRight, max_text_w)
        text_w = fm.horizontalAdvance(self._display_text)
        pill_w = max(self.PILL_HEIGHT, text_w + self.H_PAD * 2)
        pill_h = self.PILL_HEIGHT
        pad = self.SHADOW_PAD

        margin = 10
        if self._placement == "right":
            pill_x = anchor.right() + 10
            pill_y = anchor.center().y() - pill_h // 2
        else:
            pill_x = anchor.center().x() - pill_w // 2
            pill_y = anchor.bottom() + 6

        max_x = max(margin, parent.width() - pill_w - margin)
        max_y = max(margin, parent.height() - pill_h - margin)
        pill_x = max(margin, min(pill_x, max_x))
        pill_y = max(margin, min(pill_y, max_y))

        self.setGeometry(pill_x - pad, pill_y - pad, pill_w + pad * 2, pill_h + pad * 2)
        self.raise_()
        self.setVisible(True)
        self.update()

    def paintEvent(self, event) -> None:
        if not self._display_text:
            return
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)

        pad = float(self.SHADOW_PAD)
        pill_rect = QRectF(
            pad + 0.5,
            pad + 0.5,
            self.width() - pad * 2.0 - 1.0,
            self.height() - pad * 2.0 - 1.0,
        )
        radius = pill_rect.height() / 2.0

        is_dark = self._theme.background.lightness() < 128
        shadow_outer = QColor(0, 0, 0, 56 if is_dark else 22)
        shadow_inner = QColor(0, 0, 0, 82 if is_dark else 34)
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(shadow_outer)
        painter.drawRoundedRect(pill_rect.adjusted(-1.0, 1.0, 1.0, 3.0), radius + 1.0, radius + 1.0)
        painter.setBrush(shadow_inner)
        painter.drawRoundedRect(pill_rect.adjusted(0.0, 0.5, 0.0, 1.5), radius, radius)

        painter.setBrush(self._theme.toolbar_bg)
        painter.setPen(QPen(self._theme.border, 1.0))
        painter.drawRoundedRect(pill_rect, radius, radius)

        painter.setFont(self._font)
        painter.setPen(self._theme.foreground)
        painter.drawText(pill_rect, Qt.AlignmentFlag.AlignCenter, self._display_text)


def _show_pill_tooltip(widget: QWidget, text: str, placement: str = "below") -> None:
    win = widget.window()
    tooltip = getattr(win, "_pill_tooltip", None)
    if isinstance(tooltip, PillTooltip):
        tooltip.schedule_for(widget, text, placement)


def _update_pill_tooltip(widget: QWidget, text: str) -> None:
    win = widget.window()
    tooltip = getattr(win, "_pill_tooltip", None)
    if isinstance(tooltip, PillTooltip):
        tooltip.update_text_for(widget, text)


def _hide_pill_tooltip(widget: QWidget | None = None, owner: QWidget | None = None) -> None:
    ref = widget or owner
    if ref is None:
        return
    win = ref.window()
    tooltip = getattr(win, "_pill_tooltip", None)
    if isinstance(tooltip, PillTooltip):
        tooltip.hide_for(widget)


class LinkPreviewPill(QWidget):
    """Subtle bottom-left pill showing the destination URL of hovered links."""

    SHADOW_PAD = 5
    PILL_HEIGHT = 24
    H_PAD = 10

    def __init__(self, parent: QWidget) -> None:
        super().__init__(parent)
        self._theme = LIGHT_THEME
        self._url = ""
        self._display_text = ""

        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)
        self.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating, True)
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
        self.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.setVisible(False)

        self._font = QFont(self.font())
        self._font.setPixelSize(11)

    def set_theme(self, theme: ThemeColors) -> None:
        self._theme = theme
        if self.isVisible():
            self.update()

    def show_url(self, url: str, container: QWidget) -> None:
        cleaned = url.strip()
        if not cleaned:
            self.hide_preview()
            return
        parent = self.parentWidget()
        if parent is None or not container.isVisible():
            return
        self._url = cleaned
        box = QRect(container.mapTo(parent, QPoint(0, 0)), container.size())
        max_pill_w = max(120, min(460, box.width() - 28))
        fm = QFontMetrics(self._font)
        self._display_text = fm.elidedText(
            cleaned,
            Qt.TextElideMode.ElideMiddle,
            max_pill_w - self.H_PAD * 2,
        )
        pill_w = min(max_pill_w, fm.horizontalAdvance(self._display_text) + self.H_PAD * 2)
        pill_h = self.PILL_HEIGHT
        pad = self.SHADOW_PAD
        x = box.left() + 10
        y = box.bottom() - pill_h - 8
        self.setGeometry(x - pad, y - pad, pill_w + pad * 2, pill_h + pad * 2)
        self.raise_()
        self.setVisible(True)
        self.update()

    def hide_preview(self) -> None:
        self._url = ""
        self._display_text = ""
        if self.isVisible():
            self.setVisible(False)

    def paintEvent(self, event) -> None:
        if not self._display_text:
            return
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        pad = float(self.SHADOW_PAD)
        rect = QRectF(
            pad + 0.5,
            pad + 0.5,
            self.width() - pad * 2.0 - 1.0,
            self.height() - pad * 2.0 - 1.0,
        )
        r = rect.height() / 2.0
        is_dark = self._theme.background.lightness() < 128
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(QColor(0, 0, 0, 50 if is_dark else 20))
        painter.drawRoundedRect(rect.adjusted(-0.5, 1.0, 0.5, 2.0), r + 0.5, r + 0.5)

        painter.setBrush(self._theme.toolbar_bg)
        painter.setPen(QPen(self._theme.border, 1.0))
        painter.drawRoundedRect(rect, r, r)

        painter.setFont(self._font)
        painter.setPen(self._theme.muted_foreground)
        painter.drawText(rect, Qt.AlignmentFlag.AlignCenter, self._display_text)


class _FindNavButton(QAbstractButton):
    def __init__(self, kind: str, tooltip: str, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._kind = kind
        self._theme = LIGHT_THEME
        self._hovered = False
        self.setFixedSize(24, 24)
        self.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.setMouseTracking(True)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setToolTip(tooltip)

    def set_theme(self, theme: ThemeColors) -> None:
        self._theme = theme
        self.update()

    def enterEvent(self, event: QEvent) -> None:
        self._hovered = True
        self.update()
        super().enterEvent(event)

    def leaveEvent(self, event: QEvent) -> None:
        self._hovered = False
        self.update()
        super().leaveEvent(event)

    def paintEvent(self, event) -> None:
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        if self.isDown():
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(self._theme.button_pressed)
            painter.drawEllipse(QRectF(1.0, 1.0, self.width() - 2.0, self.height() - 2.0))
        elif self._hovered:
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(self._theme.button_hover)
            painter.drawEllipse(QRectF(1.0, 1.0, self.width() - 2.0, self.height() - 2.0))

        fg = self._theme.foreground if self._hovered else self._theme.muted_foreground
        pen = QPen(fg, 1.45, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap, Qt.PenJoinStyle.RoundJoin)
        painter.setPen(pen)
        painter.setBrush(Qt.BrushStyle.NoBrush)
        cx = self.width() / 2.0
        cy = self.height() / 2.0
        if self._kind == "prev":
            p = QPainterPath()
            p.moveTo(cx - 4.0, cy + 1.8)
            p.lineTo(cx, cy - 2.2)
            p.lineTo(cx + 4.0, cy + 1.8)
            painter.drawPath(p)
        elif self._kind == "next":
            p = QPainterPath()
            p.moveTo(cx - 4.0, cy - 1.8)
            p.lineTo(cx, cy + 2.2)
            p.lineTo(cx + 4.0, cy - 1.8)
            painter.drawPath(p)
        elif self._kind == "close":
            d = 3.6
            painter.drawLine(QPointF(cx - d, cy - d), QPointF(cx + d, cy + d))
            painter.drawLine(QPointF(cx + d, cy - d), QPointF(cx - d, cy + d))


class FindBar(QWidget):
    """Floating themed Find-in-Page pill bar anchored top-right inside the webview."""

    find_requested = pyqtSignal(str, bool)  # text, backward
    closed = pyqtSignal()

    SHADOW_PAD = 8

    def __init__(self, parent: QWidget) -> None:
        super().__init__(parent)
        self._theme = LIGHT_THEME
        self._anchor_container: QWidget | None = None

        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
        self.setVisible(False)

        pad = self.SHADOW_PAD
        layout = QHBoxLayout(self)
        layout.setContentsMargins(pad + 12, pad + 6, pad + 8, pad + 6)
        layout.setSpacing(4)

        self.line_edit = QLineEdit(self)
        self.line_edit.setFrame(False)
        self.line_edit.setPlaceholderText("Find in page")
        self.line_edit.setFixedWidth(175)
        self.line_edit.installEventFilter(self)
        self.line_edit.textChanged.connect(self._on_text_changed)

        self._count_label = QLabel("", self)
        self._count_label.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
        self._count_label.setMinimumWidth(42)
        cfont = QFont(self._count_label.font())
        cfont.setPixelSize(11)
        self._count_label.setFont(cfont)

        self._prev_btn = _FindNavButton("prev", "Previous match (Shift+Enter)", self)
        self._prev_btn.clicked.connect(lambda _c=False: self.find_requested.emit(self.line_edit.text(), True))

        self._next_btn = _FindNavButton("next", "Next match (Enter)", self)
        self._next_btn.clicked.connect(lambda _c=False: self.find_requested.emit(self.line_edit.text(), False))

        self._close_btn = _FindNavButton("close", "Close (Esc)", self)
        self._close_btn.clicked.connect(self.close_bar)

        layout.addWidget(self.line_edit, 1)
        layout.addWidget(self._count_label, 0, Qt.AlignmentFlag.AlignVCenter)
        layout.addWidget(self._prev_btn, 0, Qt.AlignmentFlag.AlignVCenter)
        layout.addWidget(self._next_btn, 0, Qt.AlignmentFlag.AlignVCenter)
        layout.addWidget(self._close_btn, 0, Qt.AlignmentFlag.AlignVCenter)

        self.setFixedSize(336 + pad * 2, 38 + pad * 2)
        self.set_theme(self._theme)

    def set_theme(self, theme: ThemeColors) -> None:
        self._theme = theme
        self.line_edit.setStyleSheet(
            f"QLineEdit {{ background: transparent; border: none; color: {theme.foreground.name()}; "
            f"selection-background-color: {theme.accent.name()}; selection-color: #ffffff; font-size: 13px; }}"
        )
        self._count_label.setStyleSheet(f"color: {theme.muted_foreground.name()}; background: transparent;")
        self._prev_btn.set_theme(theme)
        self._next_btn.set_theme(theme)
        self._close_btn.set_theme(theme)
        self.update()

    def open_bar(self, container: QWidget) -> None:
        self._anchor_container = container
        self.reposition()
        self.raise_()
        self.setVisible(True)
        self.line_edit.setFocus()
        self.line_edit.selectAll()
        if self.line_edit.text():
            self.find_requested.emit(self.line_edit.text(), False)

    def reposition(self) -> None:
        parent = self.parentWidget()
        container = self._anchor_container
        if parent is None or container is None or not container.isVisible():
            return
        box = QRect(container.mapTo(parent, QPoint(0, 0)), container.size())
        pad = self.SHADOW_PAD
        x = max(8, box.right() - (self.width() - pad * 2) - 14)
        y = box.top() + 10
        self.move(x - pad, y - pad)
        if self.isVisible():
            self.raise_()

    def close_bar(self) -> None:
        if self.isVisible():
            self.setVisible(False)
            self._count_label.setText("")
            self.closed.emit()

    def set_match_result(self, active: int, total: int) -> None:
        if not self.line_edit.text():
            self._count_label.setText("")
        elif total <= 0:
            self._count_label.setText("0 / 0")
        else:
            self._count_label.setText(f"{active} / {total}")

    def _on_text_changed(self, text: str) -> None:
        if not text:
            self._count_label.setText("")
        self.find_requested.emit(text, False)

    def eventFilter(self, watched: QObject, event: QEvent) -> bool:
        if watched is self.line_edit and event.type() == QEvent.Type.KeyPress and isinstance(event, QKeyEvent):
            if event.key() == Qt.Key.Key_Escape:
                self.close_bar()
                return True
            if event.key() in (Qt.Key.Key_Return, Qt.Key.Key_Enter):
                backward = bool(event.modifiers() & Qt.KeyboardModifier.ShiftModifier)
                self.find_requested.emit(self.line_edit.text(), backward)
                return True
        return super().eventFilter(watched, event)

    def paintEvent(self, event) -> None:
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        pad = float(self.SHADOW_PAD)
        rect = QRectF(
            pad + 0.5,
            pad + 0.5,
            self.width() - pad * 2.0 - 1.0,
            self.height() - pad * 2.0 - 1.0,
        )
        r = rect.height() / 2.0
        is_dark = self._theme.background.lightness() < 128
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(QColor(0, 0, 0, 62 if is_dark else 24))
        painter.drawRoundedRect(rect.adjusted(-1.5, 2.0, 1.5, 4.5), r + 1.5, r + 1.5)
        painter.setBrush(QColor(0, 0, 0, 90 if is_dark else 36))
        painter.drawRoundedRect(rect.adjusted(-0.5, 1.0, 0.5, 2.0), r + 0.5, r + 0.5)

        painter.setBrush(self._theme.toolbar_bg)
        painter.setPen(QPen(self._theme.border, 1.0))
        painter.drawRoundedRect(rect, r, r)


class SiteInfoPopover(QWidget):
    """Themed in-window popover showing HTTPS status, per-site tracker toggle, and cookie clearing."""

    site_tracker_toggled = pyqtSignal(str, bool)  # host, protect_site
    clear_site_cookies_requested = pyqtSignal(str)  # host

    SHADOW_PAD = 8

    def __init__(self, parent: QWidget) -> None:
        super().__init__(parent)
        self._theme = LIGHT_THEME
        self._host = ""
        self._is_https = False

        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
        self.setVisible(False)

        pad = self.SHADOW_PAD
        root = QVBoxLayout(self)
        root.setContentsMargins(pad + 14, pad + 12, pad + 14, pad + 12)
        root.setSpacing(10)

        self._host_label = QLabel("", self)
        hfont = QFont(self._host_label.font())
        hfont.setPixelSize(13)
        hfont.setWeight(QFont.Weight.DemiBold)
        self._host_label.setFont(hfont)

        self._status_label = QLabel("", self)
        sfont = QFont(self._status_label.font())
        sfont.setPixelSize(11)
        self._status_label.setFont(sfont)

        self._divider = QWidget(self)
        self._divider.setFixedHeight(1)

        tracker_row = QHBoxLayout()
        tracker_row.setContentsMargins(0, 0, 0, 0)
        tracker_row.setSpacing(8)
        self._tracker_label = QLabel("Tracker blocking", self)
        tfont = QFont(self._tracker_label.font())
        tfont.setPixelSize(12)
        self._tracker_label.setFont(tfont)
        self._tracker_toggle = ToggleSwitch(True, self)
        self._tracker_toggle.clicked.connect(self._on_tracker_clicked)
        tracker_row.addWidget(self._tracker_label, 1, Qt.AlignmentFlag.AlignVCenter)
        tracker_row.addWidget(self._tracker_toggle, 0, Qt.AlignmentFlag.AlignVCenter)

        self._clear_cookies_btn = QPushButton("Clear cookies for this site", self)
        self._clear_cookies_btn.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self._clear_cookies_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self._clear_cookies_btn.clicked.connect(self._on_clear_cookies)

        root.addWidget(self._host_label)
        root.addWidget(self._status_label)
        root.addWidget(self._divider)
        root.addLayout(tracker_row)
        root.addWidget(self._clear_cookies_btn)

        self.setFixedWidth(268 + pad * 2)
        self.set_theme(self._theme)

    def set_theme(self, theme: ThemeColors) -> None:
        self._theme = theme
        self._host_label.setStyleSheet(f"color: {theme.foreground.name()}; background: transparent;")
        status_color = theme.accent.name() if self._is_https else theme.close_hover.name()
        self._status_label.setStyleSheet(f"color: {status_color}; background: transparent;")
        self._divider.setStyleSheet(f"background-color: {theme.tab_divider.name()};")
        self._tracker_label.setStyleSheet(f"color: {theme.foreground.name()}; background: transparent;")
        self._tracker_toggle.set_theme(theme)
        self._clear_cookies_btn.setStyleSheet(
            f"""
            QPushButton {{
                background-color: {theme.search_bg.name()};
                color: {theme.foreground.name()};
                border: 1px solid {theme.tab_divider.name()};
                border-radius: 8px;
                padding: 7px 10px;
                font-size: 12px;
                font-weight: 500;
            }}
            QPushButton:hover {{
                background-color: {theme.search_hover_bg.name()};
            }}
            QPushButton:pressed {{
                background-color: {theme.tab_divider.name()};
            }}
            """
        )
        self.update()

    def open_for(
        self,
        anchor: QWidget,
        url: QUrl,
        global_blocking_on: bool,
        site_protected: bool,
    ) -> None:
        parent = self.parentWidget()
        if parent is None:
            return
        scheme = url.scheme().lower()
        host = url.host().lower()
        self._host = host
        self._is_https = scheme == "https"
        self._host_label.setText(host or url.toString() or "Local page")
        if self._is_https:
            self._status_label.setText("Connection is secure (HTTPS)")
        elif scheme == "http":
            self._status_label.setText("Connection is not secure (HTTP)")
        else:
            self._status_label.setText("Browser page")
        status_color = self._theme.accent.name() if self._is_https else self._theme.close_hover.name()
        self._status_label.setStyleSheet(f"color: {status_color}; background: transparent;")

        self._tracker_toggle.setEnabled(bool(host) and global_blocking_on)
        self._tracker_toggle.setChecked(site_protected if global_blocking_on else False)
        self._clear_cookies_btn.setEnabled(bool(host))
        self._clear_cookies_btn.setText("Clear cookies for this site")

        self.adjustSize()
        anchor_rect = QRect(anchor.mapTo(parent, QPoint(0, 0)), anchor.size())
        pad = self.SHADOW_PAD
        x = max(10, min(anchor_rect.left(), parent.width() - (self.width() - pad * 2) - 10))
        y = anchor_rect.bottom() + 6
        self.move(x - pad, y - pad)
        self.raise_()
        self.setVisible(True)
        self.update()

    def _on_tracker_clicked(self) -> None:
        if self._host:
            self.site_tracker_toggled.emit(self._host, self._tracker_toggle.isChecked())

    def _on_clear_cookies(self) -> None:
        if self._host:
            self.clear_site_cookies_requested.emit(self._host)
            self._clear_cookies_btn.setText("Cookies & site data cleared")
            QTimer.singleShot(1400, self.hide)

    def paintEvent(self, event) -> None:
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        pad = float(self.SHADOW_PAD)
        rect = QRectF(
            pad + 0.5,
            pad + 0.5,
            self.width() - pad * 2.0 - 1.0,
            self.height() - pad * 2.0 - 1.0,
        )
        r = 14.0
        is_dark = self._theme.background.lightness() < 128
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(QColor(0, 0, 0, 62 if is_dark else 24))
        painter.drawRoundedRect(rect.adjusted(-1.5, 2.0, 1.5, 5.0), r + 1.5, r + 1.5)
        painter.setBrush(QColor(0, 0, 0, 92 if is_dark else 38))
        painter.drawRoundedRect(rect.adjusted(-0.5, 1.0, 0.5, 2.5), r + 0.5, r + 0.5)

        painter.setBrush(self._theme.toolbar_bg)
        painter.setPen(QPen(self._theme.border, 1.0))
        painter.drawRoundedRect(rect, r, r)


class SitePermissionDialog(QDialog):
    def __init__(self, origin_host: str, feature_label: str, theme: ThemeColors, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._theme = theme
        self.setWindowFlags(Qt.WindowType.Dialog | Qt.WindowType.FramelessWindowHint)
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
        self.setModal(True)
        self.setFixedWidth(360)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(20, 18, 20, 18)
        layout.setSpacing(10)

        title = QLabel(f"Allow {origin_host}?", self)
        tfont = QFont(title.font())
        tfont.setPixelSize(15)
        tfont.setWeight(QFont.Weight.DemiBold)
        title.setFont(tfont)
        title.setStyleSheet(f"color: {theme.foreground.name()}; background: transparent;")
        title.setWordWrap(True)

        body = QLabel(f"This site wants permission to access your {feature_label}.", self)
        bfont = QFont(body.font())
        bfont.setPixelSize(12)
        body.setFont(bfont)
        body.setStyleSheet(f"color: {theme.muted_foreground.name()}; background: transparent;")
        body.setWordWrap(True)

        btn_row = QHBoxLayout()
        btn_row.setContentsMargins(0, 6, 0, 0)
        btn_row.setSpacing(8)
        btn_row.addStretch(1)

        block_btn = QPushButton("Block", self)
        block_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        block_btn.setStyleSheet(
            f"""
            QPushButton {{
                background-color: {theme.search_bg.name()};
                color: {theme.foreground.name()};
                border: 1px solid {theme.tab_divider.name()};
                border-radius: 8px;
                padding: 7px 16px;
                font-size: 12px;
                font-weight: 600;
            }}
            QPushButton:hover {{ background-color: {theme.search_hover_bg.name()}; }}
            """
        )
        block_btn.clicked.connect(self.reject)

        allow_btn = QPushButton("Allow", self)
        allow_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        allow_btn.setStyleSheet(
            f"""
            QPushButton {{
                background-color: {theme.accent.name()};
                color: #ffffff;
                border: none;
                border-radius: 8px;
                padding: 7px 16px;
                font-size: 12px;
                font-weight: 600;
            }}
            QPushButton:hover {{ background-color: {theme.accent.darker(110).name()}; }}
            """
        )
        allow_btn.clicked.connect(self.accept)

        btn_row.addWidget(block_btn)
        btn_row.addWidget(allow_btn)

        layout.addWidget(title)
        layout.addWidget(body)
        layout.addLayout(btn_row)

    def paintEvent(self, event) -> None:
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        rect = QRectF(0.5, 0.5, self.width() - 1.0, self.height() - 1.0)
        painter.setPen(QPen(self._theme.border, 1.0))
        painter.setBrush(self._theme.toolbar_bg)
        painter.drawRoundedRect(rect, 14.0, 14.0)


class DevToolsWindow(QMainWindow):
    """On-demand Chromium DevTools window that frees all resources when closed."""

    closed = pyqtSignal()

    def __init__(self, inspected_page: QWebEnginePage, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._inspected_page: QWebEnginePage | None = inspected_page
        self.setWindowTitle("Ember Developer Tools")
        self.resize(920, 620)
        app_icon = _get_app_icon()
        if not app_icon.isNull():
            self.setWindowIcon(app_icon)

        self.view = QWebEngineView(self)
        self.setCentralWidget(self.view)
        self.attach_page(inspected_page)

    def attach_page(self, page: QWebEnginePage) -> None:
        if self._inspected_page is not None and self._inspected_page is not page:
            try:
                self._inspected_page.setDevToolsPage(None)
            except RuntimeError:
                pass
        self._inspected_page = page
        try:
            page.setDevToolsPage(self.view.page())
        except RuntimeError:
            pass

    def closeEvent(self, event) -> None:
        if self._inspected_page is not None:
            try:
                self._inspected_page.setDevToolsPage(None)
            except RuntimeError:
                pass
            self._inspected_page = None
        self.closed.emit()
        self.deleteLater()
        super().closeEvent(event)


class SidebarFilterBar(QWidget):
    """Compact themed filter box for History, Favourites, and Passwords sidebars."""

    text_changed = pyqtSignal(str)

    def __init__(self, placeholder: str, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._theme = LIGHT_THEME
        self.setFixedHeight(32)

        layout = QHBoxLayout(self)
        layout.setContentsMargins(10, 0, 8, 0)
        layout.setSpacing(6)

        self._icon = SearchIcon(self)
        self.line_edit = QLineEdit(self)
        self.line_edit.setFrame(False)
        self.line_edit.setPlaceholderText(placeholder)
        self.line_edit.textChanged.connect(self._on_text_changed)

        self._clear_btn = _FindNavButton("close", "Clear filter", self)
        self._clear_btn.setFixedSize(20, 20)
        self._clear_btn.setVisible(False)
        self._clear_btn.clicked.connect(self.line_edit.clear)

        layout.addWidget(self._icon, 0, Qt.AlignmentFlag.AlignVCenter)
        layout.addWidget(self.line_edit, 1)
        layout.addWidget(self._clear_btn, 0, Qt.AlignmentFlag.AlignVCenter)
        self.set_theme(self._theme)

    def text(self) -> str:
        return self.line_edit.text().strip()

    def clear(self) -> None:
        self.line_edit.clear()

    def _on_text_changed(self, text: str) -> None:
        self._clear_btn.setVisible(bool(text))
        self.text_changed.emit(text.strip())

    def set_theme(self, theme: ThemeColors) -> None:
        self._theme = theme
        self._icon.set_color(theme.muted_foreground)
        self._clear_btn.set_theme(theme)
        self.line_edit.setStyleSheet(
            f"QLineEdit {{ background: transparent; border: none; color: {theme.foreground.name()}; "
            f"selection-background-color: {theme.accent.name()}; selection-color: #ffffff; font-size: 12px; }}"
        )
        self.update()

    def paintEvent(self, event) -> None:
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        rect = QRectF(0.5, 0.5, self.width() - 1.0, self.height() - 1.0)
        r = rect.height() / 2.0
        painter.setPen(QPen(self._theme.tab_divider, 1.0))
        painter.setBrush(self._theme.toolbar_bg)
        painter.drawRoundedRect(rect, r, r)


class SearchSuggestionsPopup(QWidget):
    """Google-style themed search suggestions dropdown overlay (Wayland-safe)."""

    suggestion_activated = pyqtSignal(object)  # SearchSuggestion
    suggestion_filled = pyqtSignal(str)

    SHADOW_PAD = 8
    CORNER_RADIUS = 14
    ROW_HEIGHT = 36
    V_PAD = 6
    FILL_BTN_WIDTH = 34

    def __init__(self, parent: QWidget) -> None:
        super().__init__(parent)
        self._theme = LIGHT_THEME
        self._query = ""
        self._items: list[SearchSuggestion] = []
        self._selected_index = -1
        self._hovered_index = -1
        self._hovered_fill = False
        self._anchor: QWidget | None = None

        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
        self.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating, True)
        self.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.setMouseTracking(True)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setVisible(False)

        self._font_regular = QFont(self.font())
        self._font_regular.setPixelSize(13)
        self._font_regular.setWeight(QFont.Weight.Normal)

        self._font_medium = QFont(self.font())
        self._font_medium.setPixelSize(13)
        self._font_medium.setWeight(QFont.Weight.Medium)

        self._font_bold = QFont(self.font())
        self._font_bold.setPixelSize(13)
        self._font_bold.setWeight(QFont.Weight.DemiBold)

        self._font_sub = QFont(self.font())
        self._font_sub.setPixelSize(12)
        self._font_sub.setWeight(QFont.Weight.Normal)

    def set_theme(self, theme: ThemeColors) -> None:
        self._theme = theme
        if self.isVisible():
            self.update()

    def set_suggestions(
        self,
        anchor: QWidget,
        query: str,
        items: list[SearchSuggestion],
    ) -> None:
        if not items:
            self.clear_and_hide()
            return
        self._anchor = anchor
        self._query = query.strip()
        self._items = list(items)
        self._selected_index = -1
        self._hovered_index = -1
        self._hovered_fill = False
        self._update_geometry()
        self.raise_()
        self.setVisible(True)
        self.update()

    def reposition(self) -> None:
        if self.isVisible() and self._anchor is not None and self._items:
            self._update_geometry()
            self.raise_()

    def clear_and_hide(self) -> None:
        self._items.clear()
        self._query = ""
        self._selected_index = -1
        self._hovered_index = -1
        self._hovered_fill = False
        if self.isVisible():
            self.setVisible(False)

    def selected_suggestion(self) -> SearchSuggestion | None:
        if 0 <= self._selected_index < len(self._items):
            return self._items[self._selected_index]
        return None

    def first_suggestion(self) -> SearchSuggestion | None:
        return self._items[0] if self._items else None

    def step_selection(self, delta: int) -> SearchSuggestion | None:
        count = len(self._items)
        if count == 0:
            return None
        if self._selected_index < 0:
            self._selected_index = 0 if delta > 0 else count - 1
        else:
            nxt = self._selected_index + delta
            if nxt < 0 or nxt >= count:
                self._selected_index = -1
            else:
                self._selected_index = nxt
        self.update()
        return self.selected_suggestion()

    def _update_geometry(self) -> None:
        parent = self.parentWidget()
        anchor = self._anchor
        if parent is None or anchor is None:
            return
        anchor_rect = QRect(anchor.mapTo(parent, QPoint(0, 0)), anchor.size())
        card_w = max(240, anchor_rect.width())
        max_card_h = max(self.ROW_HEIGHT + self.V_PAD * 2, parent.height() - anchor_rect.bottom() - 24)
        visible_rows = min(len(self._items), max(1, (max_card_h - self.V_PAD * 2) // self.ROW_HEIGHT))
        if visible_rows < len(self._items):
            self._items = self._items[:visible_rows]
        card_h = self.V_PAD * 2 + len(self._items) * self.ROW_HEIGHT

        card_x = max(10, min(anchor_rect.left(), parent.width() - card_w - 10))
        card_y = anchor_rect.bottom() + 4
        pad = self.SHADOW_PAD
        self.setGeometry(card_x - pad, card_y - pad, card_w + pad * 2, card_h + pad * 2)

    def _card_rect(self) -> QRectF:
        pad = float(self.SHADOW_PAD)
        return QRectF(
            pad + 0.5,
            pad + 0.5,
            self.width() - pad * 2.0 - 1.0,
            self.height() - pad * 2.0 - 1.0,
        )

    def _row_rect(self, index: int) -> QRectF:
        card = self._card_rect()
        y = card.top() + self.V_PAD + index * self.ROW_HEIGHT
        return QRectF(card.left() + 6.0, y, card.width() - 12.0, float(self.ROW_HEIGHT))

    def _fill_button_rect(self, row_rect: QRectF) -> QRectF:
        return QRectF(
            row_rect.right() - float(self.FILL_BTN_WIDTH),
            row_rect.top(),
            float(self.FILL_BTN_WIDTH),
            row_rect.height(),
        )

    def _hit_test(self, pos: QPointF) -> tuple[int, bool]:
        for i, item in enumerate(self._items):
            rr = self._row_rect(i)
            if rr.contains(pos):
                over_fill = item.kind == "search" and self._fill_button_rect(rr).contains(pos)
                return i, over_fill
        return -1, False

    def mouseMoveEvent(self, event: QMouseEvent) -> None:
        idx, over_fill = self._hit_test(event.position())
        if idx != self._hovered_index or over_fill != self._hovered_fill:
            self._hovered_index = idx
            self._hovered_fill = over_fill
            self.update()
        super().mouseMoveEvent(event)

    def leaveEvent(self, event: QEvent) -> None:
        if self._hovered_index != -1 or self._hovered_fill:
            self._hovered_index = -1
            self._hovered_fill = False
            self.update()
        super().leaveEvent(event)

    def contains_card_point(self, pos: QPointF) -> bool:
        return self._card_rect().contains(pos)

    def handle_left_press(self, pos: QPointF) -> bool:
        idx, over_fill = self._hit_test(pos)
        if 0 <= idx < len(self._items):
            item = self._items[idx]
            if over_fill:
                self.suggestion_filled.emit(item.text)
            else:
                self.suggestion_activated.emit(item)
            return True
        return self.contains_card_point(pos)

    def mousePressEvent(self, event: QMouseEvent) -> None:
        if event.button() == Qt.MouseButton.LeftButton:
            if self.handle_left_press(event.position()):
                event.accept()
                return
        super().mousePressEvent(event)

    def paintEvent(self, event) -> None:
        if not self._items:
            return
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)

        card = self._card_rect()
        r = float(self.CORNER_RADIUS)

        # Layered drop shadow
        is_dark = self._theme.background.lightness() < 128
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(QColor(0, 0, 0, 62 if is_dark else 24))
        painter.drawRoundedRect(card.adjusted(-2.0, 2.0, 2.0, 5.0), r + 2.0, r + 2.0)
        painter.setBrush(QColor(0, 0, 0, 92 if is_dark else 38))
        painter.drawRoundedRect(card.adjusted(-0.5, 1.0, 0.5, 2.5), r + 0.5, r + 0.5)

        # Card surface and border
        painter.setBrush(self._theme.toolbar_bg)
        painter.setPen(QPen(self._theme.border, 1.0))
        painter.drawRoundedRect(card, r, r)

        query_lower = self._query.lower()
        fm_reg = QFontMetrics(self._font_regular)
        fm_med = QFontMetrics(self._font_medium)
        fm_bold = QFontMetrics(self._font_bold)
        fm_sub = QFontMetrics(self._font_sub)

        for i, item in enumerate(self._items):
            rr = self._row_rect(i)
            is_selected = i == self._selected_index
            is_hovered = i == self._hovered_index

            if is_selected:
                sel_bg = QColor(self._theme.accent)
                sel_bg.setAlpha(36 if is_dark else 24)
                painter.setPen(Qt.PenStyle.NoPen)
                painter.setBrush(sel_bg)
                painter.drawRoundedRect(rr, 8.0, 8.0)
                # Left accent indicator bar
                painter.setBrush(self._theme.accent)
                painter.drawRoundedRect(
                    QRectF(rr.left() + 1.0, rr.center().y() - 9.0, 3.0, 18.0),
                    1.5,
                    1.5,
                )
            elif is_hovered:
                painter.setPen(Qt.PenStyle.NoPen)
                painter.setBrush(self._theme.button_hover)
                painter.drawRoundedRect(rr, 8.0, 8.0)

            # Left icon
            icon_cx = rr.left() + 20.0
            icon_cy = rr.center().y()
            if item.kind == "bang":
                badge_text = item.icon_data or "!"
                badge_font = QFont(self.font())
                badge_font.setPixelSize(11)
                badge_font.setWeight(QFont.Weight.DemiBold)
                badge_w = max(34, QFontMetrics(badge_font).horizontalAdvance(badge_text) + 12)
                badge_rect = QRectF(rr.left() + 10.0, rr.center().y() - 10.0, float(badge_w), 20.0)
                badge_bg = QColor(self._theme.accent)
                badge_bg.setAlpha(40 if is_dark else 26)
                painter.setPen(Qt.PenStyle.NoPen)
                painter.setBrush(badge_bg)
                painter.drawRoundedRect(badge_rect, 10.0, 10.0)
                painter.setFont(badge_font)
                painter.setPen(self._theme.accent)
                painter.drawText(badge_rect, Qt.AlignmentFlag.AlignCenter, badge_text)
                text_left = badge_rect.right() + 10.0
            elif item.kind == "search":
                icon_color = self._theme.foreground if is_selected else self._theme.muted_foreground
                pen = QPen(
                    icon_color,
                    1.45,
                    Qt.PenStyle.SolidLine,
                    Qt.PenCapStyle.RoundCap,
                    Qt.PenJoinStyle.RoundJoin,
                )
                painter.setPen(pen)
                painter.setBrush(Qt.BrushStyle.NoBrush)
                gx = icon_cx - 1.1
                gy = icon_cy - 1.1
                painter.drawEllipse(QPointF(gx, gy), 4.2, 4.2)
                painter.drawLine(QPointF(gx + 3.0, gy + 3.0), QPointF(gx + 6.0, gy + 6.0))
                text_left = rr.left() + 38.0
            else:
                icon = _base64_to_icon(item.icon_data)
                if icon is not None and not icon.isNull():
                    painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform, True)
                    icon.paint(
                        painter,
                        QRect(int(icon_cx - 8.0), int(icon_cy - 8.0), 16, 16),
                        Qt.AlignmentFlag.AlignCenter,
                    )
                elif item.kind == "favourite":
                    star = _star_path(icon_cx, icon_cy, 6.0, 2.6)
                    painter.setPen(Qt.PenStyle.NoPen)
                    painter.setBrush(self._theme.accent)
                    painter.drawPath(star)
                else:
                    _draw_globe_icon(painter, QPointF(icon_cx, icon_cy), self._theme.muted_foreground, radius=5.6)
                text_left = rr.left() + 38.0

            text_right = rr.right() - (float(self.FILL_BTN_WIDTH) + 4.0 if item.kind == "search" else 26.0)
            avail_w = max(40, int(text_right - text_left))

            if item.kind == "search":
                text = item.text
                if query_lower and text.lower().startswith(query_lower) and len(text) > len(query_lower):
                    prefix = text[: len(query_lower)]
                    suffix = text[len(query_lower) :]
                    prefix_w = fm_reg.horizontalAdvance(prefix)
                    if prefix_w >= avail_w - 10:
                        elided = fm_reg.elidedText(text, Qt.TextElideMode.ElideRight, avail_w)
                        painter.setFont(self._font_regular)
                        painter.setPen(self._theme.foreground)
                        painter.drawText(
                            QRectF(text_left, rr.top(), float(avail_w), rr.height()),
                            Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter,
                            elided,
                        )
                    else:
                        painter.setFont(self._font_regular)
                        painter.setPen(self._theme.foreground)
                        painter.drawText(
                            QRectF(text_left, rr.top(), float(prefix_w + 2), rr.height()),
                            Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter,
                            prefix,
                        )
                        elided_suffix = fm_bold.elidedText(
                            suffix,
                            Qt.TextElideMode.ElideRight,
                            max(10, avail_w - prefix_w),
                        )
                        painter.setFont(self._font_bold)
                        painter.drawText(
                            QRectF(text_left + prefix_w, rr.top(), float(avail_w - prefix_w), rr.height()),
                            Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter,
                            elided_suffix,
                        )
                else:
                    elided = fm_reg.elidedText(text, Qt.TextElideMode.ElideRight, avail_w)
                    painter.setFont(self._font_regular)
                    painter.setPen(self._theme.foreground)
                    painter.drawText(
                        QRectF(text_left, rr.top(), float(avail_w), rr.height()),
                        Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter,
                        elided,
                    )

                # Right-side diagonal fill-in arrow on hovered/selected search rows
                if is_hovered or is_selected:
                    fill_rect = self._fill_button_rect(rr)
                    fcx = fill_rect.center().x()
                    fcy = fill_rect.center().y()
                    if is_hovered and self._hovered_fill:
                        painter.setPen(Qt.PenStyle.NoPen)
                        painter.setBrush(self._theme.button_pressed)
                        painter.drawEllipse(QPointF(fcx, fcy), 11.0, 11.0)
                    arrow_color = self._theme.foreground if (is_hovered and self._hovered_fill) else self._theme.muted_foreground
                    arrow_pen = QPen(
                        arrow_color,
                        1.4,
                        Qt.PenStyle.SolidLine,
                        Qt.PenCapStyle.RoundCap,
                        Qt.PenJoinStyle.RoundJoin,
                    )
                    painter.setPen(arrow_pen)
                    painter.setBrush(Qt.BrushStyle.NoBrush)
                    painter.drawLine(QPointF(fcx + 3.6, fcy + 3.6), QPointF(fcx - 3.6, fcy - 3.6))
                    painter.drawLine(QPointF(fcx - 3.6, fcy - 3.6), QPointF(fcx + 1.4, fcy - 3.6))
                    painter.drawLine(QPointF(fcx - 3.6, fcy - 3.6), QPointF(fcx - 3.6, fcy + 1.4))
            else:
                # Favourite / History row: title + muted separator + URL/host
                title = item.text
                sub = item.subtitle
                if sub:
                    max_title_w = max(80, int(avail_w * 0.52))
                    elided_title = fm_med.elidedText(title, Qt.TextElideMode.ElideRight, max_title_w)
                    title_w = fm_med.horizontalAdvance(elided_title)
                    painter.setFont(self._font_medium)
                    painter.setPen(self._theme.foreground)
                    painter.drawText(
                        QRectF(text_left, rr.top(), float(title_w + 4), rr.height()),
                        Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter,
                        elided_title,
                    )
                    rem_w = avail_w - title_w
                    if rem_w > 30:
                        sep_sub = f" — {sub}"
                        elided_sub = fm_sub.elidedText(sep_sub, Qt.TextElideMode.ElideRight, rem_w)
                        painter.setFont(self._font_sub)
                        painter.setPen(self._theme.muted_foreground)
                        painter.drawText(
                            QRectF(text_left + title_w, rr.top(), float(rem_w), rr.height()),
                            Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter,
                            elided_sub,
                        )
                else:
                    elided_title = fm_med.elidedText(title, Qt.TextElideMode.ElideRight, avail_w)
                    painter.setFont(self._font_medium)
                    painter.setPen(self._theme.foreground)
                    painter.drawText(
                        QRectF(text_left, rr.top(), float(avail_w), rr.height()),
                        Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter,
                        elided_title,
                    )

                if item.kind == "favourite":
                    star = _star_path(rr.right() - 14.0, rr.center().y(), 4.8, 2.1)
                    painter.setPen(Qt.PenStyle.NoPen)
                    painter.setBrush(self._theme.accent)
                    painter.drawPath(star)


class ToolbarIconButton(QAbstractButton):
    TOOLTIPS = {
        "sidebar_left": "Shortcuts sidebar",
        "back": "Back",
        "forward": "Forward",
        "refresh": "Refresh",
        "stop": "Stop loading",
        "home": "Home",
        "favourites": "Favourites",
        "downloads": "Downloads",
        "history": "History",
        "menu": "Menu",
    }

    def __init__(self, kind: str, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._kind = kind
        self._hovered = False
        self._active = False
        self._theme = LIGHT_THEME
        self._tooltip_text = self.TOOLTIPS.get(kind, "")

        self.setFixedSize(32, 32)
        self.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.setMouseTracking(True)

    def set_kind(self, kind: str) -> None:
        if self._kind != kind:
            self._kind = kind
            self._tooltip_text = self.TOOLTIPS.get(kind, "")
            if self._hovered:
                _update_pill_tooltip(self, self._tooltip_text)
            self.update()

    def kind(self) -> str:
        return self._kind

    def set_theme(self, theme: ThemeColors) -> None:
        self._theme = theme
        self.update()

    def set_active(self, active: bool) -> None:
        if self._active != active:
            self._active = active
            self.update()

    def sizeHint(self) -> QSize:
        return QSize(32, 32)

    def enterEvent(self, event: QEvent) -> None:
        self._hovered = True
        self.update()
        if self.isEnabled():
            _show_pill_tooltip(self, self._tooltip_text, "below")
        super().enterEvent(event)

    def leaveEvent(self, event: QEvent) -> None:
        self._hovered = False
        _hide_pill_tooltip(self)
        self.update()
        super().leaveEvent(event)

    def mousePressEvent(self, event: QMouseEvent) -> None:
        _hide_pill_tooltip(self)
        super().mousePressEvent(event)

    def hideEvent(self, event) -> None:
        _hide_pill_tooltip(self)
        super().hideEvent(event)

    def paintEvent(self, event) -> None:
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)

        bg: QColor | None = None
        if self.isEnabled():
            if self.isDown():
                bg = self._theme.button_pressed
            elif self._hovered or self._active:
                bg = self._theme.button_hover

        if bg is not None:
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(bg)
            painter.drawEllipse(QRectF(1.0, 1.0, self.width() - 2.0, self.height() - 2.0))

        if not self.isEnabled():
            fg = self._theme.muted_foreground
        elif self._active:
            fg = self._theme.accent
        else:
            fg = self._theme.foreground
        pen = QPen(fg, 1.55, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap, Qt.PenJoinStyle.RoundJoin)
        painter.setPen(pen)
        painter.setBrush(Qt.BrushStyle.NoBrush)

        cx = self.width() / 2.0
        cy = self.height() / 2.0

        if self._kind == "sidebar_left":
            outer = QRectF(cx - 6.0, cy - 4.8, 12.0, 9.6)
            if self._active:
                fill_color = QColor(fg)
                fill_color.setAlpha(45)
                painter.setBrush(fill_color)
                painter.setPen(Qt.PenStyle.NoPen)
                painter.drawRoundedRect(QRectF(cx - 6.0, cy - 4.8, 4.2, 9.6), 1.6, 1.6)
                painter.setPen(pen)
                painter.setBrush(Qt.BrushStyle.NoBrush)
            painter.drawRoundedRect(outer, 2.0, 2.0)
            painter.drawLine(QPointF(cx - 1.8, cy - 4.8), QPointF(cx - 1.8, cy + 4.8))

        elif self._kind == "back":
            painter.drawLine(QPointF(cx + 5.2, cy), QPointF(cx - 5.2, cy))
            path = QPainterPath()
            path.moveTo(cx - 0.8, cy - 4.4)
            path.lineTo(cx - 5.2, cy)
            path.lineTo(cx - 0.8, cy + 4.4)
            painter.drawPath(path)

        elif self._kind == "forward":
            painter.drawLine(QPointF(cx - 5.2, cy), QPointF(cx + 5.2, cy))
            path = QPainterPath()
            path.moveTo(cx + 0.8, cy - 4.4)
            path.lineTo(cx + 5.2, cy)
            path.lineTo(cx + 0.8, cy + 4.4)
            painter.drawPath(path)

        elif self._kind == "refresh":
            r = 5.2
            painter.drawArc(QRectF(cx - r, cy - r, r * 2.0, r * 2.0), 45 * 16, 295 * 16)
            tx = cx + r * math.cos(math.radians(45))
            ty = cy - r * math.sin(math.radians(45))
            arrow = QPainterPath()
            arrow.moveTo(tx, ty - 3.0)
            arrow.lineTo(tx, ty)
            arrow.lineTo(tx - 3.0, ty)
            painter.drawPath(arrow)

        elif self._kind == "stop":
            d = 4.6
            painter.drawLine(QPointF(cx - d, cy - d), QPointF(cx + d, cy + d))
            painter.drawLine(QPointF(cx + d, cy - d), QPointF(cx - d, cy + d))

        elif self._kind == "home":
            roof = QPainterPath()
            roof.moveTo(cx - 6.0, cy - 0.6)
            roof.lineTo(cx, cy - 5.8)
            roof.lineTo(cx + 6.0, cy - 0.6)
            painter.drawPath(roof)

            body = QPainterPath()
            body.moveTo(cx - 4.4, cy - 1.5)
            body.lineTo(cx - 4.4, cy + 5.3)
            body.lineTo(cx - 1.5, cy + 5.3)
            body.lineTo(cx - 1.5, cy + 1.8)
            body.lineTo(cx + 1.5, cy + 1.8)
            body.lineTo(cx + 1.5, cy + 5.3)
            body.lineTo(cx + 4.4, cy + 5.3)
            body.lineTo(cx + 4.4, cy - 1.5)
            painter.drawPath(body)

        elif self._kind == "favourites":
            outer_r = 6.2
            inner_r = 2.7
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
            painter.drawPath(star)

        elif self._kind == "downloads":
            painter.drawLine(QPointF(cx, cy - 5.4), QPointF(cx, cy + 2.0))
            head = QPainterPath()
            head.moveTo(cx - 3.2, cy - 1.1)
            head.lineTo(cx, cy + 2.0)
            head.lineTo(cx + 3.2, cy - 1.1)
            painter.drawPath(head)

            tray = QPainterPath()
            tray.moveTo(cx - 5.4, cy + 2.8)
            tray.lineTo(cx - 5.4, cy + 5.2)
            tray.lineTo(cx + 5.4, cy + 5.2)
            tray.lineTo(cx + 5.4, cy + 2.8)
            painter.drawPath(tray)

        elif self._kind == "history":
            r = 5.4
            painter.drawArc(QRectF(cx - r, cy - r, r * 2.0, r * 2.0), 135 * 16, -295 * 16)
            tx = cx + r * math.cos(math.radians(135))
            ty = cy - r * math.sin(math.radians(135))
            arrow = QPainterPath()
            arrow.moveTo(tx + 2.8, ty)
            arrow.lineTo(tx, ty)
            arrow.lineTo(tx, ty - 2.8)
            painter.drawPath(arrow)

            hands = QPainterPath()
            hands.moveTo(cx, cy - 2.8)
            hands.lineTo(cx, cy)
            hands.lineTo(cx + 2.4, cy + 1.4)
            painter.drawPath(hands)

        elif self._kind == "menu":
            for dy in (-4.0, 0.0, 4.0):
                painter.drawLine(QPointF(cx - 5.2, cy + dy), QPointF(cx + 5.2, cy + dy))


class SearchIcon(QWidget):
    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._color = LIGHT_THEME.muted_foreground
        self.setFixedSize(16, 16)
        self.setMouseTracking(True)

    def set_color(self, color: QColor) -> None:
        self._color = color
        self.update()

    def paintEvent(self, event) -> None:
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)

        pen = QPen(self._color, 1.5, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap, Qt.PenJoinStyle.RoundJoin)
        painter.setPen(pen)
        painter.setBrush(Qt.BrushStyle.NoBrush)

        cx = self.width() / 2.0 - 1.2
        cy = self.height() / 2.0 - 1.2
        r = 4.3
        painter.drawEllipse(QPointF(cx, cy), r, r)
        painter.drawLine(QPointF(cx + 3.1, cy + 3.1), QPointF(cx + 6.4, cy + 6.4))


class SearchFavouriteButton(QAbstractButton):
    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._theme = LIGHT_THEME
        self._hovered = False
        self._favourited = False

        self.setFixedSize(26, 26)
        self.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.setMouseTracking(True)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self._update_tooltip()

    def set_theme(self, theme: ThemeColors) -> None:
        self._theme = theme
        self.update()

    def set_favourited(self, favourited: bool) -> None:
        if self._favourited != favourited:
            self._favourited = favourited
            self._update_tooltip()
            self.update()

    def _update_tooltip(self) -> None:
        self._tooltip_text = "Remove from favourites" if self._favourited else "Add to favourites"
        if self._hovered:
            _update_pill_tooltip(self, self._tooltip_text)

    def sizeHint(self) -> QSize:
        return QSize(26, 26)

    def enterEvent(self, event: QEvent) -> None:
        self._hovered = True
        self.update()
        _show_pill_tooltip(self, self._tooltip_text, "below")
        super().enterEvent(event)

    def leaveEvent(self, event: QEvent) -> None:
        self._hovered = False
        _hide_pill_tooltip(self)
        self.update()
        super().leaveEvent(event)

    def mousePressEvent(self, event: QMouseEvent) -> None:
        _hide_pill_tooltip(self)
        super().mousePressEvent(event)

    def hideEvent(self, event) -> None:
        _hide_pill_tooltip(self)
        super().hideEvent(event)

    def paintEvent(self, event) -> None:
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)

        bg: QColor | None = None
        if self.isDown():
            bg = self._theme.button_pressed
        elif self._hovered:
            bg = self._theme.button_hover

        if bg is not None:
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(bg)
            painter.drawEllipse(QRectF(1.0, 1.0, self.width() - 2.0, self.height() - 2.0))

        star = _star_path(self.width() / 2.0, self.height() / 2.0, 5.8, 2.5)
        if self._favourited:
            painter.setPen(QPen(self._theme.accent, 1.2, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap, Qt.PenJoinStyle.RoundJoin))
            painter.setBrush(self._theme.accent)
        else:
            fg = self._theme.foreground if self._hovered else self._theme.muted_foreground
            painter.setPen(QPen(fg, 1.45, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap, Qt.PenJoinStyle.RoundJoin))
            painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.drawPath(star)


class SiteInfoButton(QAbstractButton):
    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._theme = LIGHT_THEME
        self._hovered = False
        self._secure = True
        self._tooltip_text = "Site information"

        self.setFixedSize(24, 24)
        self.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.setMouseTracking(True)
        self.setCursor(Qt.CursorShape.PointingHandCursor)

    def set_theme(self, theme: ThemeColors) -> None:
        self._theme = theme
        self.update()

    def set_secure(self, secure: bool) -> None:
        self._secure = secure
        self._tooltip_text = "Connection is secure — Site info" if secure else "Not secure (HTTP) — Site info"
        if self._hovered:
            _update_pill_tooltip(self, self._tooltip_text)
        self.update()

    def enterEvent(self, event: QEvent) -> None:
        self._hovered = True
        self.update()
        _show_pill_tooltip(self, self._tooltip_text, "below")
        super().enterEvent(event)

    def leaveEvent(self, event: QEvent) -> None:
        self._hovered = False
        _hide_pill_tooltip(self)
        self.update()
        super().leaveEvent(event)

    def mousePressEvent(self, event: QMouseEvent) -> None:
        _hide_pill_tooltip(self)
        super().mousePressEvent(event)

    def hideEvent(self, event) -> None:
        _hide_pill_tooltip(self)
        super().hideEvent(event)

    def paintEvent(self, event) -> None:
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        if self.isDown():
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(self._theme.button_pressed)
            painter.drawEllipse(QRectF(1.0, 1.0, self.width() - 2.0, self.height() - 2.0))
        elif self._hovered:
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(self._theme.button_hover)
            painter.drawEllipse(QRectF(1.0, 1.0, self.width() - 2.0, self.height() - 2.0))

        cx = self.width() / 2.0
        cy = self.height() / 2.0
        if self._secure:
            fg = self._theme.foreground if self._hovered else self._theme.muted_foreground
            pen = QPen(fg, 1.35, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap, Qt.PenJoinStyle.RoundJoin)
            painter.setPen(pen)
            painter.setBrush(Qt.BrushStyle.NoBrush)
            painter.drawRoundedRect(QRectF(cx - 4.0, cy - 0.5, 8.0, 5.8), 1.4, 1.4)
            painter.drawArc(QRectF(cx - 2.6, cy - 4.8, 5.2, 5.8), 0, 180 * 16)
        else:
            fg = self._theme.close_hover
            pen = QPen(fg, 1.4, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap, Qt.PenJoinStyle.RoundJoin)
            painter.setPen(pen)
            painter.setBrush(Qt.BrushStyle.NoBrush)
            tri = QPainterPath()
            tri.moveTo(cx, cy - 5.2)
            tri.lineTo(cx + 5.2, cy + 4.4)
            tri.lineTo(cx - 5.2, cy + 4.4)
            tri.closeSubpath()
            painter.drawPath(tri)
            painter.drawLine(QPointF(cx, cy - 1.8), QPointF(cx, cy + 1.1))
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(fg)
            painter.drawEllipse(QPointF(cx, cy + 2.8), 0.9, 0.9)


class ReaderModeButton(QAbstractButton):
    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._theme = LIGHT_THEME
        self._hovered = False
        self._active = False
        self._tooltip_text = "Reader mode"

        self.setFixedSize(26, 26)
        self.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.setMouseTracking(True)
        self.setCursor(Qt.CursorShape.PointingHandCursor)

    def set_theme(self, theme: ThemeColors) -> None:
        self._theme = theme
        self.update()

    def set_active(self, active: bool) -> None:
        if self._active != active:
            self._active = active
            self._tooltip_text = "Exit reader mode" if active else "Reader mode"
            if self._hovered:
                _update_pill_tooltip(self, self._tooltip_text)
            self.update()

    def is_active(self) -> bool:
        return self._active

    def enterEvent(self, event: QEvent) -> None:
        self._hovered = True
        self.update()
        _show_pill_tooltip(self, self._tooltip_text, "below")
        super().enterEvent(event)

    def leaveEvent(self, event: QEvent) -> None:
        self._hovered = False
        _hide_pill_tooltip(self)
        self.update()
        super().leaveEvent(event)

    def mousePressEvent(self, event: QMouseEvent) -> None:
        _hide_pill_tooltip(self)
        super().mousePressEvent(event)

    def hideEvent(self, event) -> None:
        _hide_pill_tooltip(self)
        super().hideEvent(event)

    def paintEvent(self, event) -> None:
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        bg: QColor | None = None
        if self.isDown():
            bg = self._theme.button_pressed
        elif self._hovered or self._active:
            bg = self._theme.button_hover
        if bg is not None:
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(bg)
            painter.drawEllipse(QRectF(1.0, 1.0, self.width() - 2.0, self.height() - 2.0))

        fg = self._theme.accent if self._active else (self._theme.foreground if self._hovered else self._theme.muted_foreground)
        pen = QPen(fg, 1.4, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap, Qt.PenJoinStyle.RoundJoin)
        painter.setPen(pen)
        painter.setBrush(Qt.BrushStyle.NoBrush)
        cx = self.width() / 2.0
        cy = self.height() / 2.0
        painter.drawRoundedRect(QRectF(cx - 5.2, cy - 5.6, 10.4, 11.2), 1.8, 1.8)
        painter.drawLine(QPointF(cx - 2.8, cy - 2.4), QPointF(cx + 2.8, cy - 2.4))
        painter.drawLine(QPointF(cx - 2.8, cy + 0.2), QPointF(cx + 2.8, cy + 0.2))
        painter.drawLine(QPointF(cx - 2.8, cy + 2.8), QPointF(cx + 1.0, cy + 2.8))


class SearchBar(QWidget):
    favourite_toggled = pyqtSignal()
    site_info_requested = pyqtSignal()
    reader_mode_toggled = pyqtSignal()
    query_edited = pyqtSignal(str)
    focus_lost = pyqtSignal()

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._theme = LIGHT_THEME
        self._hovered = False
        self._focused = False
        self._pending_select_all = False
        self._select_all_on_release = False

        self.setFixedHeight(34)
        self.setMouseTracking(True)
        self.setCursor(Qt.CursorShape.IBeamCursor)

        layout = QHBoxLayout(self)
        layout.setContentsMargins(10, 0, 6, 0)
        layout.setSpacing(6)

        self.icon = SearchIcon(self)
        self.site_info_button = SiteInfoButton(self)
        self.site_info_button.setVisible(False)
        self.site_info_button.clicked.connect(self.site_info_requested.emit)

        self.line_edit = QLineEdit(self)
        self.line_edit.setFrame(False)
        self.line_edit.setFocusPolicy(Qt.FocusPolicy.ClickFocus)
        self.line_edit.setPlaceholderText("Search or enter address")
        self.line_edit.setMouseTracking(True)
        self.line_edit.installEventFilter(self)
        self.line_edit.textEdited.connect(self.query_edited.emit)

        self.reader_button = ReaderModeButton(self)
        self.reader_button.setVisible(False)
        self.reader_button.clicked.connect(self.reader_mode_toggled.emit)

        self.favourite_button = SearchFavouriteButton(self)
        self.favourite_button.setVisible(False)
        self.favourite_button.clicked.connect(self.favourite_toggled.emit)

        layout.addWidget(self.icon, 0, Qt.AlignmentFlag.AlignVCenter)
        layout.addWidget(self.site_info_button, 0, Qt.AlignmentFlag.AlignVCenter)
        layout.addWidget(self.line_edit, 1)
        layout.addWidget(self.reader_button, 0, Qt.AlignmentFlag.AlignVCenter)
        layout.addWidget(self.favourite_button, 0, Qt.AlignmentFlag.AlignVCenter)

        self.set_theme(self._theme)

    def set_favourited(self, favourited: bool) -> None:
        self.favourite_button.set_favourited(favourited)

    def set_site_security(self, scheme: str) -> None:
        lower = scheme.lower()
        if lower in ("http", "https"):
            self.site_info_button.set_secure(lower == "https")
            self.site_info_button.setVisible(True)
        else:
            self.site_info_button.setVisible(False)

    def set_reader_mode(self, active: bool) -> None:
        self.reader_button.set_active(active)
        self.reader_button.setVisible(active or self._hovered)

    def set_engine_name(self, name: str) -> None:
        self.line_edit.setPlaceholderText(f"Search {name} or enter address")

    def set_theme(self, theme: ThemeColors) -> None:
        self._theme = theme
        self._sync_icon_color()
        self.site_info_button.set_theme(theme)
        self.reader_button.set_theme(theme)
        self.favourite_button.set_theme(theme)

        palette = self.line_edit.palette()
        palette.setColor(QPalette.ColorRole.Text, theme.foreground)
        palette.setColor(QPalette.ColorRole.PlaceholderText, theme.muted_foreground)
        palette.setColor(QPalette.ColorRole.Highlight, theme.accent)
        palette.setColor(QPalette.ColorRole.HighlightedText, QColor("#ffffff"))
        self.line_edit.setPalette(palette)
        self.line_edit.setStyleSheet(
            f"""
            QLineEdit {{
                background: transparent;
                border: none;
                color: {theme.foreground.name()};
                selection-background-color: {theme.accent.name()};
                selection-color: #ffffff;
                font-size: 13px;
            }}
            """
        )
        self.update()

    def _sync_icon_color(self) -> None:
        self.icon.set_color(
            self._theme.foreground if self._focused else self._theme.muted_foreground
        )

    def enterEvent(self, event: QEvent) -> None:
        self._hovered = True
        self.favourite_button.setVisible(True)
        self.reader_button.setVisible(True)
        self.update()
        super().enterEvent(event)

    def leaveEvent(self, event: QEvent) -> None:
        self._hovered = False
        self.favourite_button.setVisible(False)
        self.reader_button.setVisible(self.reader_button.is_active())
        self.update()
        super().leaveEvent(event)

    def _select_all_if_focused(self) -> None:
        if self._pending_select_all and self._focused and self.line_edit.hasFocus():
            self._pending_select_all = False
            self.line_edit.selectAll()

    def set_query_text(self, text: str) -> None:
        self._pending_select_all = False
        self._select_all_on_release = False
        self.line_edit.setText(text)
        self.line_edit.setCursorPosition(len(text))
        if not self.line_edit.hasFocus():
            self.line_edit.setFocus()
            self._pending_select_all = False
            self._select_all_on_release = False

    def mousePressEvent(self, event: QMouseEvent) -> None:
        if event.button() == Qt.MouseButton.LeftButton:
            if not self.line_edit.hasFocus():
                self.line_edit.setFocus(Qt.FocusReason.MouseFocusReason)
                self._pending_select_all = False
                self.line_edit.selectAll()
            event.accept()
            return
        super().mousePressEvent(event)

    def eventFilter(self, watched: QObject, event: QEvent) -> bool:
        if watched is self.line_edit:
            event_type = event.type()
            if event_type == QEvent.Type.FocusIn:
                self._focused = True
                self._pending_select_all = True
                self._select_all_on_release = True
                self._sync_icon_color()
                self.update()
                QTimer.singleShot(0, self._select_all_if_focused)
            elif event_type == QEvent.Type.FocusOut:
                self._focused = False
                self._pending_select_all = False
                self._select_all_on_release = False
                self._sync_icon_color()
                self.update()
                self.focus_lost.emit()
            elif event_type == QEvent.Type.MouseMove and isinstance(event, QMouseEvent):
                if event.buttons() & Qt.MouseButton.LeftButton:
                    self._pending_select_all = False
                    self._select_all_on_release = False
            elif event_type == QEvent.Type.MouseButtonRelease and isinstance(event, QMouseEvent):
                if event.button() == Qt.MouseButton.LeftButton and self._select_all_on_release:
                    self._select_all_on_release = False
                    if not self.line_edit.hasSelectedText():
                        self._pending_select_all = True
                        QTimer.singleShot(0, self._select_all_if_focused)
            elif event_type == QEvent.Type.KeyPress and isinstance(event, QKeyEvent):
                if self._pending_select_all:
                    self._pending_select_all = False
                    self._select_all_on_release = False
                    self.line_edit.selectAll()
                else:
                    self._select_all_on_release = False
                handler = getattr(self.window(), "_handle_search_bar_key", None)
                if callable(handler) and handler(event):
                    return True
                if event.key() == Qt.Key.Key_Escape:
                    self.line_edit.clearFocus()
                    self.window().setFocus()
                    return True
        return super().eventFilter(watched, event)

    def paintEvent(self, event) -> None:
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)

        if self._focused:
            bg = self._theme.search_focus_bg
            pen = QPen(self._theme.accent, 1.5)
            inset = 1.0
        elif self._hovered:
            bg = self._theme.search_hover_bg
            pen = QPen(self._theme.search_border, 1.0)
            inset = 0.5
        else:
            bg = self._theme.search_bg
            pen = QPen(self._theme.search_border, 1.0)
            inset = 0.5

        rect = QRectF(inset, inset, self.width() - inset * 2.0, self.height() - inset * 2.0)
        radius = rect.height() / 2.0
        painter.setPen(pen)
        painter.setBrush(bg)
        painter.drawRoundedRect(rect, radius, radius)


class TopBar(QWidget):
    TOP_CORNER_RADIUS = 10.0

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._theme = LIGHT_THEME
        self.setFixedHeight(40)
        self.setMouseTracking(True)

        layout = QHBoxLayout(self)
        layout.setContentsMargins(10, 6, 10, 0)
        layout.setSpacing(12)

        left_layout = QHBoxLayout()
        left_layout.setContentsMargins(0, 0, 0, 0)
        left_layout.setSpacing(2)

        self.sidebar_button = ToolbarIconButton("sidebar_left", self)
        self.back_button = ToolbarIconButton("back", self)
        self.forward_button = ToolbarIconButton("forward", self)
        self.refresh_button = ToolbarIconButton("refresh", self)
        self.home_button = ToolbarIconButton("home", self)

        for button in (
            self.sidebar_button,
            self.back_button,
            self.forward_button,
            self.refresh_button,
            self.home_button,
        ):
            left_layout.addWidget(button, 0, Qt.AlignmentFlag.AlignVCenter)

        self.search_bar = SearchBar(self)

        right_layout = QHBoxLayout()
        right_layout.setContentsMargins(0, 0, 0, 0)
        right_layout.setSpacing(2)

        self.favourites_button = ToolbarIconButton("favourites", self)
        self.downloads_button = ToolbarIconButton("downloads", self)
        self.history_button = ToolbarIconButton("history", self)
        self.menu_button = ToolbarIconButton("menu", self)

        for button in (
            self.favourites_button,
            self.downloads_button,
            self.history_button,
            self.menu_button,
        ):
            right_layout.addWidget(button, 0, Qt.AlignmentFlag.AlignVCenter)

        layout.addLayout(left_layout)
        layout.addWidget(self.search_bar, 1, Qt.AlignmentFlag.AlignVCenter)
        layout.addLayout(right_layout)

        self._buttons = (
            self.sidebar_button,
            self.back_button,
            self.forward_button,
            self.refresh_button,
            self.home_button,
            self.favourites_button,
            self.downloads_button,
            self.history_button,
            self.menu_button,
        )

    def set_theme(self, theme: ThemeColors) -> None:
        self._theme = theme
        for button in self._buttons:
            button.set_theme(theme)
        self.search_bar.set_theme(theme)
        self.update()

    def paintEvent(self, event) -> None:
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)

        w = float(self.width())
        h = float(self.height())
        r = min(self.TOP_CORNER_RADIUS, max(0.0, (w - 1.0) / 2.0), h)

        tl_rect = QRectF(0.5, -0.5, 2.0 * r, 2.0 * r)
        tr_rect = QRectF(w - 0.5 - 2.0 * r, -0.5, 2.0 * r, 2.0 * r)

        fill = QPainterPath()
        fill.moveTo(0.0, h)
        fill.lineTo(0.0, r - 0.5)
        fill.lineTo(0.5, r - 0.5)
        fill.arcTo(tl_rect, 180.0, -90.0)
        fill.lineTo(w - 0.5 - r, -0.5)
        fill.arcTo(tr_rect, 90.0, -90.0)
        fill.lineTo(w, r - 0.5)
        fill.lineTo(w, h)
        fill.closeSubpath()

        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(self._theme.toolbar_bg)
        painter.drawPath(fill)

        corners = QPainterPath()
        corners.moveTo(0.5, r - 0.5)
        corners.arcTo(tl_rect, 180.0, -90.0)
        corners.moveTo(w - 0.5 - r, -0.5)
        corners.arcTo(tr_rect, 90.0, -90.0)

        painter.setPen(QPen(self._theme.tab_divider, 1.0))
        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.drawPath(corners)


class WindowSurface(QWidget):
    def __init__(self, corner_radius: int = 15, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._corner_radius = corner_radius
        self._theme = LIGHT_THEME
        self._maximized_or_full = False
        self.setMouseTracking(True)

    def set_appearance(self, theme: ThemeColors, maximized_or_full: bool) -> None:
        self._theme = theme
        self._maximized_or_full = maximized_or_full
        self.update()

    def paintEvent(self, event) -> None:
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)

        if self._maximized_or_full:
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(self._theme.background)
            painter.drawRect(self.rect())
            return

        rect = QRectF(0.5, 0.5, self.width() - 1.0, self.height() - 1.0)
        radius = float(self._corner_radius)
        painter.setPen(QPen(self._theme.border, 1.0))
        painter.setBrush(self._theme.background)
        painter.drawRoundedRect(rect, radius, radius)


@dataclass
class BrowserTab:
    title: str = "New tab"
    icon: QIcon | None = None
    pinned: bool = False
    audible: bool = False
    muted: bool = False
    sleeping: bool = False


class TitleBar(QWidget):
    TAB_TOP = 8.0
    TAB_TOP_RADIUS = 10.0
    TAB_BOTTOM_RADIUS = 10.0
    TOOLBAR_CORNER_RADIUS = TopBar.TOP_CORNER_RADIUS
    TAB_START_X = 21.0
    PINNED_TAB_WIDTH = 42.0
    MAX_TAB_WIDTH = 220.0
    MIN_TAB_WIDTH = 72.0
    NEW_TAB_BUTTON_SIZE = 28.0
    NEW_TAB_GAP = 10.0
    DRAG_RESERVE = 48.0
    CONTROLS_RESERVE = 116.0

    tab_added = pyqtSignal(int)
    tab_closed = pyqtSignal(int)
    active_tab_changed = pyqtSignal(int)
    tab_moved = pyqtSignal(int, int)
    tab_mute_toggled = pyqtSignal(int)
    tab_context_menu_requested = pyqtSignal(int, QPoint)
    last_tab_closed = pyqtSignal()

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._theme = LIGHT_THEME
        self._drag_origin: QPoint | None = None
        self._dragging = False
        self._drag_tab_index: int | None = None
        self._drag_tab_start_x: float = 0.0

        self._tabs: list[BrowserTab] = []
        self._active_index = -1
        self._split_partner_index: int | None = None
        self._hovered_tab: int | None = None
        self._hovered_close: int | None = None
        self._pressed_close: int | None = None
        self._hovered_audio: int | None = None
        self._pressed_audio: int | None = None
        self._hovered_new_tab = False
        self._pressed_new_tab = False

        self.setFixedHeight(44)
        self.setMouseTracking(True)

        layout = QHBoxLayout(self)
        layout.setContentsMargins(10, 0, 10, 0)
        layout.setSpacing(6)
        layout.addStretch(1)

        self.minimize_button = WindowControlButton("minimize", self)
        self.maximize_button = WindowControlButton("maximize", self)
        self.close_button = WindowControlButton("close", self)

        layout.addWidget(self.minimize_button, 0, Qt.AlignmentFlag.AlignVCenter)
        layout.addWidget(self.maximize_button, 0, Qt.AlignmentFlag.AlignVCenter)
        layout.addWidget(self.close_button, 0, Qt.AlignmentFlag.AlignVCenter)

    def set_theme(self, theme: ThemeColors) -> None:
        self._theme = theme
        self.minimize_button.set_theme(theme)
        self.maximize_button.set_theme(theme)
        self.close_button.set_theme(theme)
        self.update()

    def set_maximized(self, maximized: bool) -> None:
        self.maximize_button.set_kind("restore" if maximized else "maximize")

    def add_tab(self, title: str = "New tab", activate: bool = True) -> int:
        self._tabs.append(BrowserTab(title))
        index = len(self._tabs) - 1
        self.tab_added.emit(index)
        if activate:
            self._active_index = index
            self.active_tab_changed.emit(index)
        self.update()
        return index

    def set_tab_title(self, index: int, title: str) -> None:
        if 0 <= index < len(self._tabs):
            cleaned = title.strip() or "New tab"
            if self._tabs[index].title != cleaned:
                self._tabs[index].title = cleaned
                self.update()

    def set_tab_icon(self, index: int, icon: QIcon) -> None:
        if 0 <= index < len(self._tabs):
            self._tabs[index].icon = icon if not icon.isNull() else None
            self.update()

    def tab_count(self) -> int:
        return len(self._tabs)

    def active_index(self) -> int:
        return self._active_index

    def is_tab_pinned(self, index: int) -> bool:
        return 0 <= index < len(self._tabs) and self._tabs[index].pinned

    def tab_title(self, index: int) -> str:
        if 0 <= index < len(self._tabs):
            return self._tabs[index].title
        return ""

    def select_tab(self, index: int) -> None:
        if 0 <= index < len(self._tabs) and index != self._active_index:
            self._active_index = index
            self.active_tab_changed.emit(index)
            self.update()

    def set_tab_audio(self, index: int, audible: bool, muted: bool) -> None:
        if 0 <= index < len(self._tabs):
            tab = self._tabs[index]
            if tab.audible != audible or tab.muted != muted:
                tab.audible = audible
                tab.muted = muted
                self.update()

    def set_tab_sleeping(self, index: int, sleeping: bool) -> None:
        if 0 <= index < len(self._tabs):
            if self._tabs[index].sleeping != sleeping:
                self._tabs[index].sleeping = sleeping
                self.update()

    def set_split_partner(self, index: int | None) -> None:
        if self._split_partner_index != index:
            self._split_partner_index = index
            self.update()

    def move_tab(self, from_index: int, to_index: int) -> None:
        if (
            from_index == to_index
            or not (0 <= from_index < len(self._tabs))
            or not (0 <= to_index < len(self._tabs))
        ):
            return
        tab = self._tabs.pop(from_index)
        self._tabs.insert(to_index, tab)
        if self._active_index == from_index:
            self._active_index = to_index
        elif from_index < self._active_index <= to_index:
            self._active_index -= 1
        elif to_index <= self._active_index < from_index:
            self._active_index += 1
        self.tab_moved.emit(from_index, to_index)
        self.update()

    def set_tab_pinned(self, index: int, pinned: bool) -> int:
        if not (0 <= index < len(self._tabs)):
            return index
        if self._tabs[index].pinned == pinned:
            return index
        self._tabs[index].pinned = pinned
        pinned_count = sum(1 for i, t in enumerate(self._tabs) if t.pinned and i != index)
        target = pinned_count if pinned else max(0, pinned_count)
        if target != index:
            self.move_tab(index, target)
            return target
        self.update()
        return index

    def close_tab(self, index: int) -> None:
        if not (0 <= index < len(self._tabs)):
            return
        if len(self._tabs) == 1:
            self.last_tab_closed.emit()
            return

        self._tabs.pop(index)
        if self._active_index >= len(self._tabs):
            self._active_index = len(self._tabs) - 1
        elif index < self._active_index:
            self._active_index -= 1

        self._hovered_tab = None
        self._hovered_close = None
        self._pressed_close = None
        self._hovered_audio = None
        self._pressed_audio = None
        self.tab_closed.emit(index)
        self.active_tab_changed.emit(self._active_index)
        self.update()

    def _compute_layout(self) -> tuple[list[QRectF], QRectF]:
        pinned_count = sum(1 for t in self._tabs if t.pinned)
        normal_count = max(0, len(self._tabs) - pinned_count)
        pinned_total = pinned_count * self.PINNED_TAB_WIDTH
        available = max(
            self.MIN_TAB_WIDTH,
            float(self.width())
            - self.TAB_START_X
            - pinned_total
            - self.CONTROLS_RESERVE
            - self.DRAG_RESERVE
            - self.NEW_TAB_GAP
            - self.NEW_TAB_BUTTON_SIZE,
        )
        tab_w = min(self.MAX_TAB_WIDTH, available / max(1, normal_count))
        tab_w = max(44.0, tab_w)

        tab_h = float(self.height()) - self.TAB_TOP
        tab_rects: list[QRectF] = []
        x = self.TAB_START_X
        for tab in self._tabs:
            w = self.PINNED_TAB_WIDTH if tab.pinned else tab_w
            tab_rects.append(QRectF(x, self.TAB_TOP, w, tab_h))
            x += w

        max_btn_x = float(self.width()) - self.CONTROLS_RESERVE - self.NEW_TAB_BUTTON_SIZE
        btn_x = min(x + self.NEW_TAB_GAP, max_btn_x)
        btn_y = self.TAB_TOP + (tab_h - self.NEW_TAB_BUTTON_SIZE) / 2.0
        new_tab_rect = QRectF(btn_x, btn_y, self.NEW_TAB_BUTTON_SIZE, self.NEW_TAB_BUTTON_SIZE)
        return tab_rects, new_tab_rect

    @staticmethod
    def _close_rect_for_tab(tab_rect: QRectF) -> QRectF:
        size = 18.0
        x = tab_rect.right() - size - 8.0
        y = tab_rect.top() + (tab_rect.height() - size) / 2.0
        return QRectF(x, y, size, size)

    def _audio_rect_for_tab(self, index: int, tab_rect: QRectF) -> QRectF | None:
        tab = self._tabs[index]
        if not (tab.audible or tab.muted):
            return None
        if tab.pinned:
            return QRectF(tab_rect.right() - 15.0, tab_rect.bottom() - 15.0, 14.0, 14.0)
        size = 18.0
        if self._show_close_button(index, tab_rect):
            close_r = self._close_rect_for_tab(tab_rect)
            x = close_r.left() - size - 3.0
        else:
            x = tab_rect.right() - size - 8.0
        y = tab_rect.top() + (tab_rect.height() - size) / 2.0
        return QRectF(x, y, size, size)

    def _show_close_button(self, index: int, tab_rect: QRectF) -> bool:
        if self._tabs[index].pinned:
            return False
        if index == self._active_index:
            return True
        if index == self._hovered_tab:
            return True
        return tab_rect.width() >= 130.0

    def _build_active_tab_paths(self, tab_rect: QRectF) -> tuple[QPainterPath, QPainterPath]:
        h = float(self.height())
        w = float(self.width())
        y_div = h - 0.5
        y_top = round(tab_rect.top()) + 0.5
        x1 = round(tab_rect.left()) + 0.5
        x2 = round(tab_rect.right()) - 0.5

        r_top = min(self.TAB_TOP_RADIUS, (x2 - x1) / 2.0, (y_div - y_top) / 2.0)
        r_bot = min(self.TAB_BOTTOM_RADIUS, max(0.0, x1), (y_div - y_top) - r_top)

        bl_rect = QRectF(x1 - 2.0 * r_bot, y_div - 2.0 * r_bot, 2.0 * r_bot, 2.0 * r_bot)
        tl_rect = QRectF(x1, y_top, 2.0 * r_top, 2.0 * r_top)
        tr_rect = QRectF(x2 - 2.0 * r_top, y_top, 2.0 * r_top, 2.0 * r_top)
        br_rect = QRectF(x2, y_div - 2.0 * r_bot, 2.0 * r_bot, 2.0 * r_bot)

        # Fill path extends 0.5px to the bottom edge so active tab merges seamlessly into TopBar
        fill = QPainterPath()
        fill.moveTo(x1 - r_bot, h)
        fill.lineTo(x1 - r_bot, y_div)
        fill.arcTo(bl_rect, 270.0, 90.0)
        fill.lineTo(x1, y_top + r_top)
        fill.arcTo(tl_rect, 180.0, -90.0)
        fill.lineTo(x2 - r_top, y_top)
        fill.arcTo(tr_rect, 90.0, -90.0)
        fill.lineTo(x2, y_div - r_bot)
        fill.arcTo(br_rect, 180.0, 90.0)
        fill.lineTo(x2 + r_bot, h)
        fill.closeSubpath()

        # Continuous divider + active tab outline matching the exact bottom fillets and top-bar outer corners
        r_edge_l = min(self.TOOLBAR_CORNER_RADIUS, max(0.0, (x1 - r_bot) - 0.5))
        r_edge_r = min(self.TOOLBAR_CORNER_RADIUS, max(0.0, (w - 0.5) - (x2 + r_bot)))
        tl_outer = QRectF(0.5, y_div, 2.0 * r_edge_l, 2.0 * r_edge_l)
        tr_outer = QRectF(w - 0.5 - 2.0 * r_edge_r, y_div, 2.0 * r_edge_r, 2.0 * r_edge_r)

        divider = QPainterPath()
        if r_edge_l > 0.0:
            divider.moveTo(0.5, y_div + r_edge_l)
            divider.arcTo(tl_outer, 180.0, -90.0)
        else:
            divider.moveTo(0.0, y_div)
        divider.lineTo(x1 - r_bot, y_div)
        divider.arcTo(bl_rect, 270.0, 90.0)
        divider.lineTo(x1, y_top + r_top)
        divider.arcTo(tl_rect, 180.0, -90.0)
        divider.lineTo(x2 - r_top, y_top)
        divider.arcTo(tr_rect, 90.0, -90.0)
        divider.lineTo(x2, y_div - r_bot)
        divider.arcTo(br_rect, 180.0, 90.0)
        if r_edge_r > 0.0:
            divider.lineTo(w - 0.5 - r_edge_r, y_div)
            divider.arcTo(tr_outer, 90.0, -90.0)
        else:
            divider.lineTo(w, y_div)

        return fill, divider

    def _draw_tab_icon(self, painter: QPainter, center: QPointF, color: QColor) -> None:
        r = 6.0
        pen = QPen(color, 1.3, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap, Qt.PenJoinStyle.RoundJoin)
        painter.setPen(pen)
        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.drawEllipse(center, r, r)
        painter.drawEllipse(center, r * 0.48, r)
        painter.drawLine(QPointF(center.x() - r + 0.6, center.y()), QPointF(center.x() + r - 0.6, center.y()))

    def _draw_audio_icon(self, painter: QPainter, rect: QRectF, muted: bool, hovered: bool) -> None:
        if hovered:
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(self._theme.button_hover)
            painter.drawEllipse(rect)
        fg = self._theme.muted_foreground if muted else self._theme.accent
        if hovered:
            fg = self._theme.foreground
        pen = QPen(fg, 1.3, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap, Qt.PenJoinStyle.RoundJoin)
        painter.setPen(pen)
        painter.setBrush(Qt.BrushStyle.NoBrush)
        cx = rect.center().x()
        cy = rect.center().y()
        spk = QPainterPath()
        spk.moveTo(cx - 4.2, cy - 1.6)
        spk.lineTo(cx - 2.2, cy - 1.6)
        spk.lineTo(cx + 0.4, cy - 3.8)
        spk.lineTo(cx + 0.4, cy + 3.8)
        spk.lineTo(cx - 2.2, cy + 1.6)
        spk.lineTo(cx - 4.2, cy + 1.6)
        spk.closeSubpath()
        painter.drawPath(spk)
        if muted:
            painter.drawLine(QPointF(cx + 2.0, cy - 2.2), QPointF(cx + 5.0, cy + 2.2))
            painter.drawLine(QPointF(cx + 5.0, cy - 2.2), QPointF(cx + 2.0, cy + 2.2))
        else:
            painter.drawArc(QRectF(cx - 0.8, cy - 3.0, 4.4, 6.0), -50 * 16, 100 * 16)

    def _draw_tab_content(self, painter: QPainter, index: int, tab_rect: QRectF) -> None:
        tab = self._tabs[index]
        is_active = index == self._active_index
        show_close = self._show_close_button(index, tab_rect)
        close_rect = self._close_rect_for_tab(tab_rect)
        audio_rect = self._audio_rect_for_tab(index, tab_rect)

        fg = self._theme.foreground if is_active else self._theme.muted_foreground
        if tab.sleeping and not is_active:
            fg = QColor(fg)
            fg.setAlpha(155)

        icon_center = QPointF(
            tab_rect.center().x() if tab.pinned else (tab_rect.left() + 18.0),
            tab_rect.center().y(),
        )
        tab_icon = tab.icon
        painter.save()
        if tab.sleeping and not is_active:
            painter.setOpacity(0.55)
        if tab_icon is not None and not tab_icon.isNull():
            painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform, True)
            icon_rect = QRect(
                int(round(icon_center.x() - 8.0)),
                int(round(icon_center.y() - 8.0)),
                16,
                16,
            )
            tab_icon.paint(painter, icon_rect, Qt.AlignmentFlag.AlignCenter)
        else:
            self._draw_tab_icon(painter, icon_center, fg)
        painter.restore()

        if tab.sleeping and not is_active:
            badge_cx = icon_center.x() + 6.0
            badge_cy = icon_center.y() + 5.5
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(self._theme.background)
            painter.drawEllipse(QPointF(badge_cx, badge_cy), 3.6, 3.6)
            painter.setPen(QPen(self._theme.muted_foreground, 1.1))
            painter.setBrush(Qt.BrushStyle.NoBrush)
            painter.drawArc(
                QRectF(badge_cx - 2.3, badge_cy - 2.3, 4.6, 4.6),
                40 * 16,
                240 * 16,
            )

        if not tab.pinned:
            text_left = tab_rect.left() + 31.0
            if audio_rect is not None:
                text_right = audio_rect.left() - 4.0
            elif show_close:
                text_right = close_rect.left() - 6.0
            else:
                text_right = tab_rect.right() - 10.0
            if text_right > text_left + 8.0:
                font = QFont(self.font())
                font.setPixelSize(12)
                painter.setFont(font)
                metrics = QFontMetrics(font)
                elided = metrics.elidedText(
                    tab.title,
                    Qt.TextElideMode.ElideRight,
                    int(text_right - text_left),
                )
                painter.setPen(fg)
                text_rect = QRectF(text_left, tab_rect.top(), text_right - text_left, tab_rect.height())
                painter.drawText(
                    text_rect,
                    Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft,
                    elided,
                )

        if audio_rect is not None:
            self._draw_audio_icon(painter, audio_rect, tab.muted, self._hovered_audio == index)

        if show_close:
            bg: QColor | None = None
            if self._pressed_close == index:
                bg = self._theme.button_pressed
            elif self._hovered_close == index:
                bg = self._theme.button_hover
            if bg is not None:
                painter.setPen(Qt.PenStyle.NoPen)
                painter.setBrush(bg)
                painter.drawEllipse(close_rect)

            close_fg = self._theme.foreground if (is_active or self._hovered_close == index) else self._theme.muted_foreground
            pen = QPen(close_fg, 1.35, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap)
            painter.setPen(pen)
            cx = close_rect.center().x()
            cy = close_rect.center().y()
            d = 3.3
            painter.drawLine(QPointF(cx - d, cy - d), QPointF(cx + d, cy + d))
            painter.drawLine(QPointF(cx + d, cy - d), QPointF(cx - d, cy + d))

    def paintEvent(self, event) -> None:
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)

        tab_rects, new_tab_rect = self._compute_layout()

        # Draw inactive tabs (hover background + vertical separators + contents)
        for i, rect in enumerate(tab_rects):
            if i == self._active_index:
                continue

            if i == self._hovered_tab:
                hover_rect = QRectF(rect.left() + 3.0, rect.top() + 2.0, rect.width() - 6.0, rect.height() - 6.0)
                painter.setPen(Qt.PenStyle.NoPen)
                painter.setBrush(self._theme.tab_hover_bg)
                painter.drawRoundedRect(hover_rect, 8.0, 8.0)

            if i == self._split_partner_index:
                split_bg = QColor(self._theme.accent)
                split_bg.setAlpha(28)
                split_rect = QRectF(rect.left() + 3.0, rect.top() + 2.0, rect.width() - 6.0, rect.height() - 6.0)
                painter.setPen(Qt.PenStyle.NoPen)
                painter.setBrush(split_bg)
                painter.drawRoundedRect(split_rect, 8.0, 8.0)
                painter.setBrush(self._theme.accent)
                painter.drawRoundedRect(
                    QRectF(rect.left() + 10.0, rect.bottom() - 3.5, max(8.0, rect.width() - 20.0), 2.5),
                    1.25,
                    1.25,
                )

            self._draw_tab_content(painter, i, rect)

            # Separator between adjacent inactive, non-hovered tabs
            if (
                i + 1 < len(tab_rects)
                and i + 1 != self._active_index
                and i != self._hovered_tab
                and (i + 1) != self._hovered_tab
            ):
                sx = round(rect.right()) + 0.5
                painter.setPen(QPen(self._theme.tab_separator, 1.0))
                painter.drawLine(QPointF(sx, rect.top() + 10.0), QPointF(sx, rect.bottom() - 10.0))

        # Draw active tab fill + full-width bottom divider line with matching concave fillets
        if 0 <= self._active_index < len(tab_rects):
            active_rect = tab_rects[self._active_index]
            fill_path, divider_path = self._build_active_tab_paths(active_rect)

            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(self._theme.toolbar_bg)
            painter.drawPath(fill_path)

            painter.setPen(QPen(self._theme.tab_divider, 1.0))
            painter.setBrush(Qt.BrushStyle.NoBrush)
            painter.drawPath(divider_path)

            self._draw_tab_content(painter, self._active_index, active_rect)
        else:
            y_div = self.height() - 0.5
            w = float(self.width())
            r_edge = min(self.TOOLBAR_CORNER_RADIUS, max(0.0, (w - 1.0) / 2.0))
            tl_outer = QRectF(0.5, y_div, 2.0 * r_edge, 2.0 * r_edge)
            tr_outer = QRectF(w - 0.5 - 2.0 * r_edge, y_div, 2.0 * r_edge, 2.0 * r_edge)
            fallback_div = QPainterPath()
            fallback_div.moveTo(0.5, y_div + r_edge)
            fallback_div.arcTo(tl_outer, 180.0, -90.0)
            fallback_div.lineTo(w - 0.5 - r_edge, y_div)
            fallback_div.arcTo(tr_outer, 90.0, -90.0)
            painter.setPen(QPen(self._theme.tab_divider, 1.0))
            painter.setBrush(Qt.BrushStyle.NoBrush)
            painter.drawPath(fallback_div)

        # Draw '+' new tab button
        new_bg: QColor | None = None
        if self._pressed_new_tab:
            new_bg = self._theme.button_pressed
        elif self._hovered_new_tab:
            new_bg = self._theme.button_hover
        if new_bg is not None:
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(new_bg)
            painter.drawEllipse(new_tab_rect)

        plus_pen = QPen(self._theme.foreground, 1.5, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap)
        painter.setPen(plus_pen)
        pcx = new_tab_rect.center().x()
        pcy = new_tab_rect.center().y()
        painter.drawLine(QPointF(pcx - 4.5, pcy), QPointF(pcx + 4.5, pcy))
        painter.drawLine(QPointF(pcx, pcy - 4.5), QPointF(pcx, pcy + 4.5))

    def _hit_test(self, pos: QPointF) -> tuple[str, int | None]:
        tab_rects, new_tab_rect = self._compute_layout()
        if new_tab_rect.contains(pos):
            return ("new_tab", None)
        for i, rect in enumerate(tab_rects):
            if rect.contains(pos):
                if self._show_close_button(i, rect) and self._close_rect_for_tab(rect).contains(pos):
                    return ("close", i)
                audio_rect = self._audio_rect_for_tab(i, rect)
                if audio_rect is not None and audio_rect.contains(pos):
                    return ("audio", i)
                return ("tab", i)
        return ("empty", None)

    def _update_hover(self, pos: QPointF) -> None:
        kind, idx = self._hit_test(pos)
        new_hovered_tab = idx if kind in ("tab", "close", "audio") else None
        new_hovered_close = idx if kind == "close" else None
        new_hovered_audio = idx if kind == "audio" else None
        new_hovered_new_tab = kind == "new_tab"

        if (
            new_hovered_tab != self._hovered_tab
            or new_hovered_close != self._hovered_close
            or new_hovered_audio != self._hovered_audio
            or new_hovered_new_tab != self._hovered_new_tab
        ):
            self._hovered_tab = new_hovered_tab
            self._hovered_close = new_hovered_close
            self._hovered_audio = new_hovered_audio
            self._hovered_new_tab = new_hovered_new_tab
            self.update()

    def leaveEvent(self, event: QEvent) -> None:
        if (
            self._hovered_tab is not None
            or self._hovered_close is not None
            or self._hovered_audio is not None
            or self._hovered_new_tab
        ):
            self._hovered_tab = None
            self._hovered_close = None
            self._hovered_audio = None
            self._hovered_new_tab = False
            self.update()
        super().leaveEvent(event)

    def contextMenuEvent(self, event) -> None:
        pos = QPointF(event.pos())
        kind, idx = self._hit_test(pos)
        if kind in ("tab", "close", "audio") and idx is not None:
            self.tab_context_menu_requested.emit(idx, event.globalPos())
            event.accept()
            return
        super().contextMenuEvent(event)

    def mousePressEvent(self, event: QMouseEvent) -> None:
        pos = event.position()
        kind, idx = self._hit_test(pos)

        if event.button() == Qt.MouseButton.MiddleButton and kind in ("tab", "close", "audio") and idx is not None:
            self.close_tab(idx)
            event.accept()
            return

        if event.button() == Qt.MouseButton.LeftButton:
            if kind == "new_tab":
                self._pressed_new_tab = True
                self.update()
                event.accept()
                return
            if kind == "close" and idx is not None:
                self._pressed_close = idx
                self.update()
                event.accept()
                return
            if kind == "audio" and idx is not None:
                self._pressed_audio = idx
                self.update()
                event.accept()
                return
            if kind == "tab" and idx is not None:
                if idx != self._active_index:
                    self._active_index = idx
                    self.active_tab_changed.emit(idx)
                    self.update()
                self._drag_tab_index = idx
                self._drag_tab_start_x = pos.x()
                event.accept()
                return

            self._drag_origin = event.position().toPoint()
            self._dragging = False
            event.accept()
            return

        super().mousePressEvent(event)

    def mouseMoveEvent(self, event: QMouseEvent) -> None:
        pos = event.position()
        if self._drag_tab_index is not None and (event.buttons() & Qt.MouseButton.LeftButton):
            idx = self._drag_tab_index
            if 0 <= idx < len(self._tabs) and abs(pos.x() - self._drag_tab_start_x) >= 8.0:
                tab_rects, _ = self._compute_layout()
                is_pinned = self._tabs[idx].pinned
                for other_idx, other_rect in enumerate(tab_rects):
                    if other_idx == idx or self._tabs[other_idx].pinned != is_pinned:
                        continue
                    if other_idx < idx and pos.x() < other_rect.center().x():
                        self.move_tab(idx, other_idx)
                        self._drag_tab_index = other_idx
                        self._drag_tab_start_x = pos.x()
                        event.accept()
                        return
                    if other_idx > idx and pos.x() > other_rect.center().x():
                        self.move_tab(idx, other_idx)
                        self._drag_tab_index = other_idx
                        self._drag_tab_start_x = pos.x()
                        event.accept()
                        return
            self._update_hover(pos)
            event.accept()
            return

        self._update_hover(pos)
        if (
            self._drag_origin is not None
            and not self._dragging
            and (event.buttons() & Qt.MouseButton.LeftButton)
        ):
            delta = event.position().toPoint() - self._drag_origin
            if delta.manhattanLength() >= QApplication.startDragDistance():
                self._dragging = True
                self._drag_origin = None
                handle = self.window().windowHandle()
                if handle is not None:
                    handle.startSystemMove()
                event.accept()
                return
        super().mouseMoveEvent(event)

    def mouseReleaseEvent(self, event: QMouseEvent) -> None:
        if event.button() == Qt.MouseButton.LeftButton:
            kind, idx = self._hit_test(event.position())
            self._drag_tab_index = None
            if self._pressed_new_tab:
                self._pressed_new_tab = False
                if kind == "new_tab":
                    self.add_tab()
                else:
                    self.update()
                event.accept()
                return
            if self._pressed_close is not None:
                target = self._pressed_close
                self._pressed_close = None
                if kind == "close" and idx == target:
                    self.close_tab(target)
                else:
                    self.update()
                event.accept()
                return
            if self._pressed_audio is not None:
                target = self._pressed_audio
                self._pressed_audio = None
                if kind == "audio" and idx == target:
                    self.tab_mute_toggled.emit(target)
                else:
                    self.update()
                event.accept()
                return

        self._drag_origin = None
        self._dragging = False
        self._drag_tab_index = None
        super().mouseReleaseEvent(event)

    def mouseDoubleClickEvent(self, event: QMouseEvent) -> None:
        if event.button() == Qt.MouseButton.LeftButton:
            kind, _ = self._hit_test(event.position())
            if kind != "empty":
                event.accept()
                return
            self._drag_origin = None
            self._dragging = False
            win = self.window()
            if win.isMaximized():
                win.showNormal()
            else:
                win.showMaximized()
            event.accept()
            return
        super().mouseDoubleClickEvent(event)


class RoundedContentArea(QWidget):
    def __init__(self, corner_radius: int = 14, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._corner_radius = corner_radius
        self._theme = LIGHT_THEME
        self._rounded = True
        self.setMouseTracking(True)

    def set_appearance(self, theme: ThemeColors, rounded: bool) -> None:
        self._theme = theme
        self._rounded = rounded
        self.update()

    def paintEvent(self, event) -> None:
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(self._theme.toolbar_bg)

        if not self._rounded:
            painter.drawRect(self.rect())
            return

        w = float(self.width())
        h = float(self.height())
        r = min(float(self._corner_radius), w / 2.0, h / 2.0)

        path = QPainterPath()
        path.moveTo(0.0, 0.0)
        path.lineTo(w, 0.0)
        path.lineTo(w, h - r)
        path.arcTo(QRectF(w - 2.0 * r, h - 2.0 * r, 2.0 * r, 2.0 * r), 0.0, -90.0)
        path.lineTo(r, h)
        path.arcTo(QRectF(0.0, h - 2.0 * r, 2.0 * r, 2.0 * r), 270.0, -90.0)
        path.closeSubpath()
        painter.drawPath(path)


class _LoadProgressOverlay(QWidget):
    def __init__(self, parent: QWidget) -> None:
        super().__init__(parent)
        self._theme = LIGHT_THEME
        self._progress = 0
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
        self.setVisible(False)

    def set_theme(self, theme: ThemeColors) -> None:
        self._theme = theme
        if self.isVisible():
            self.update()

    def set_progress(self, progress: int) -> None:
        clamped = max(0, min(100, int(progress)))
        self._progress = clamped
        if 0 < clamped < 100:
            self.raise_()
            self.setVisible(True)
            self.update()
        else:
            self.setVisible(False)

    def paintEvent(self, event) -> None:
        if self._progress <= 0 or self._progress >= 100:
            return
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        w = max(8.0, self.width() * (self._progress / 100.0))
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(self._theme.accent)
        painter.drawRoundedRect(QRectF(0.0, 0.0, w, float(self.height())), 1.0, 1.0)


class _SplitPaneFrame(QWidget):
    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._theme = LIGHT_THEME
        self._active = False
        self._view: QWidget | None = None
        self._layout = QVBoxLayout(self)
        self._layout.setContentsMargins(2, 2, 2, 2)
        self._layout.setSpacing(0)

    def view(self) -> QWidget | None:
        return self._view

    def set_view(self, view: QWidget) -> None:
        self.take_view()
        self._view = view
        self._layout.addWidget(view)
        view.show()

    def take_view(self) -> QWidget | None:
        view = self._view
        self._view = None
        if view is not None:
            self._layout.removeWidget(view)
        return view

    def set_state(self, theme: ThemeColors, active: bool) -> None:
        self._theme = theme
        self._active = active
        self.update()

    def paintEvent(self, event) -> None:
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        if self._active:
            rect = QRectF(1.0, 1.0, self.width() - 2.0, self.height() - 2.0)
            painter.setPen(QPen(self._theme.accent, 2.0))
        else:
            rect = QRectF(0.5, 0.5, self.width() - 1.0, self.height() - 1.0)
            painter.setPen(QPen(self._theme.tab_divider, 1.0))
        painter.setBrush(self._theme.background)
        painter.drawRoundedRect(rect, 7.0, 7.0)


class WebViewContainer(QWidget):
    def __init__(self, corner_radius: int = 10, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._corner_radius = corner_radius
        self._theme = LIGHT_THEME
        self._is_split = False

        layout = QVBoxLayout(self)
        layout.setContentsMargins(1, 1, 1, 1)
        layout.setSpacing(0)

        self._mode_stack = QStackedWidget(self)
        self._mode_stack.installEventFilter(self)
        layout.addWidget(self._mode_stack)

        self.web_stack = QStackedWidget(self._mode_stack)
        self._mode_stack.addWidget(self.web_stack)

        self._splitter = QSplitter(Qt.Orientation.Horizontal, self._mode_stack)
        self._splitter.setHandleWidth(6)
        self._splitter.setChildrenCollapsible(False)
        self._left_pane = _SplitPaneFrame(self._splitter)
        self._right_pane = _SplitPaneFrame(self._splitter)
        self._splitter.addWidget(self._left_pane)
        self._splitter.addWidget(self._right_pane)
        self._mode_stack.addWidget(self._splitter)
        self._mode_stack.setCurrentWidget(self.web_stack)

        self._progress_bar = _LoadProgressOverlay(self)

    def is_split(self) -> bool:
        return self._is_split

    def split_views(self) -> tuple[QWidget | None, QWidget | None]:
        if not self._is_split:
            return None, None
        return self._left_pane.view(), self._right_pane.view()

    def enter_split(self, left_view: QWidget, right_view: QWidget, active_view: QWidget) -> None:
        if left_view is right_view:
            return
        if self._is_split:
            self._left_pane.take_view()
            self._right_pane.take_view()
        if self.web_stack.indexOf(left_view) >= 0:
            self.web_stack.removeWidget(left_view)
        if self.web_stack.indexOf(right_view) >= 0:
            self.web_stack.removeWidget(right_view)
        self._left_pane.set_view(left_view)
        self._right_pane.set_view(right_view)
        self._is_split = True
        self._mode_stack.setCurrentWidget(self._splitter)
        half = max(200, self.width() // 2)
        self._splitter.setSizes([half, half])
        self.set_split_active(active_view)
        self._apply_stack_mask()

    def set_split_active(self, active_view: QWidget | None) -> None:
        self._left_pane.set_state(self._theme, active_view is self._left_pane.view())
        self._right_pane.set_state(self._theme, active_view is self._right_pane.view())

    def swap_split(self) -> tuple[QWidget | None, QWidget | None]:
        if not self._is_split:
            return None, None
        left = self._left_pane.take_view()
        right = self._right_pane.take_view()
        if right is not None:
            self._left_pane.set_view(right)
        if left is not None:
            self._right_pane.set_view(left)
        return self._left_pane.view(), self._right_pane.view()

    def exit_split(self, ordered_views: list[QWidget], current_view: QWidget | None) -> None:
        if not self._is_split:
            return
        self._left_pane.take_view()
        self._right_pane.take_view()
        self._is_split = False
        while self.web_stack.count():
            self.web_stack.removeWidget(self.web_stack.widget(0))
        for view in ordered_views:
            self.web_stack.addWidget(view)
        if current_view is not None and self.web_stack.indexOf(current_view) >= 0:
            self.web_stack.setCurrentWidget(current_view)
        self._mode_stack.setCurrentWidget(self.web_stack)
        self._apply_stack_mask()

    def set_theme(self, theme: ThemeColors) -> None:
        self._theme = theme
        self._progress_bar.set_theme(theme)
        self._splitter.setStyleSheet(
            f"QSplitter {{ background: {theme.toolbar_bg.name()}; }} "
            f"QSplitter::handle {{ background: {theme.toolbar_bg.name()}; }}"
        )
        self._left_pane.set_state(theme, self._left_pane._active)
        self._right_pane.set_state(theme, self._right_pane._active)
        self.update()

    def set_load_progress(self, progress: int) -> None:
        self._sync_progress_geometry()
        self._progress_bar.set_progress(progress)

    def _sync_progress_geometry(self) -> None:
        inset = max(4, self._corner_radius - 3)
        self._progress_bar.setGeometry(inset, 1, max(0, self.width() - inset * 2), 2)

    def resizeEvent(self, event) -> None:
        super().resizeEvent(event)
        self._sync_progress_geometry()

    def eventFilter(self, watched: QObject, event: QEvent) -> bool:
        if watched is self._mode_stack and event.type() == QEvent.Type.Resize:
            self._apply_stack_mask()
        return super().eventFilter(watched, event)

    def _apply_stack_mask(self) -> None:
        rect = self._mode_stack.rect()
        if rect.width() <= 0 or rect.height() <= 0:
            self._mode_stack.clearMask()
            return

        w = float(rect.width())
        h = float(rect.height())
        r = min(float(max(0, self._corner_radius - 1)), w / 2.0, h / 2.0)

        path = QPainterPath()
        path.addRoundedRect(QRectF(0.0, 0.0, w, h), r, r)
        self._mode_stack.setMask(QRegion(path.toFillPolygon().toPolygon()))

    def paintEvent(self, event) -> None:
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)

        rect = QRectF(0.5, 0.5, self.width() - 1.0, self.height() - 1.0)
        radius = float(self._corner_radius)
        painter.setPen(QPen(self._theme.tab_divider, 1.0))
        painter.setBrush(self._theme.background)
        painter.drawRoundedRect(rect, radius, radius)


class SidebarCloseButton(QAbstractButton):
    def __init__(self, tooltip: str = "Close", parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._theme = LIGHT_THEME
        self._hovered = False
        self.setFixedSize(26, 26)
        self.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.setMouseTracking(True)
        self.setToolTip(tooltip)

    def set_theme(self, theme: ThemeColors) -> None:
        self._theme = theme
        self.update()

    def sizeHint(self) -> QSize:
        return QSize(26, 26)

    def enterEvent(self, event: QEvent) -> None:
        self._hovered = True
        self.update()
        super().enterEvent(event)

    def leaveEvent(self, event: QEvent) -> None:
        self._hovered = False
        self.update()
        super().leaveEvent(event)

    def paintEvent(self, event) -> None:
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)

        bg: QColor | None = None
        if self.isDown():
            bg = self._theme.button_pressed
        elif self._hovered:
            bg = self._theme.button_hover
        if bg is not None:
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(bg)
            painter.drawEllipse(QRectF(1.0, 1.0, self.width() - 2.0, self.height() - 2.0))

        pen = QPen(self._theme.foreground, 1.4, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap)
        painter.setPen(pen)
        cx = self.width() / 2.0
        cy = self.height() / 2.0
        d = 4.0
        painter.drawLine(QPointF(cx - d, cy - d), QPointF(cx + d, cy + d))
        painter.drawLine(QPointF(cx + d, cy - d), QPointF(cx - d, cy + d))


class FavouriteRowWidget(QWidget):
    open_requested = pyqtSignal(str)
    remove_requested = pyqtSignal(str)

    def __init__(self, item: FavouriteItem, theme: ThemeColors, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._item = item
        self._icon = _base64_to_icon(item.icon_data)
        self._theme = theme
        self._hovered = False
        self._hovered_remove = False
        self._pressed = False
        self._pressed_remove = False

        self.setFixedHeight(48)
        self.setMouseTracking(True)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setToolTip(item.url)

    def set_theme(self, theme: ThemeColors) -> None:
        self._theme = theme
        self.update()

    def _remove_rect(self) -> QRectF:
        size = 22.0
        return QRectF(self.width() - size - 6.0, (self.height() - size) / 2.0, size, size)

    def _display_url(self) -> str:
        url = self._item.url
        for prefix in ("https://", "http://"):
            if url.startswith(prefix):
                url = url[len(prefix):]
                break
        return url.rstrip("/")

    def enterEvent(self, event: QEvent) -> None:
        self._hovered = True
        self.update()
        super().enterEvent(event)

    def leaveEvent(self, event: QEvent) -> None:
        self._hovered = False
        self._hovered_remove = False
        self._pressed = False
        self._pressed_remove = False
        self.update()
        super().leaveEvent(event)

    def mouseMoveEvent(self, event: QMouseEvent) -> None:
        over_remove = self._remove_rect().contains(event.position())
        if over_remove != self._hovered_remove:
            self._hovered_remove = over_remove
            self.update()
        super().mouseMoveEvent(event)

    def mousePressEvent(self, event: QMouseEvent) -> None:
        if event.button() == Qt.MouseButton.LeftButton:
            if self._remove_rect().contains(event.position()):
                self._pressed_remove = True
            else:
                self._pressed = True
            self.update()
            event.accept()
            return
        super().mousePressEvent(event)

    def mouseReleaseEvent(self, event: QMouseEvent) -> None:
        if event.button() == Qt.MouseButton.LeftButton:
            in_remove = self._remove_rect().contains(event.position())
            in_row = self.rect().contains(event.position().toPoint())
            was_remove = self._pressed_remove
            was_row = self._pressed
            self._pressed = False
            self._pressed_remove = False
            self.update()

            if was_remove and in_remove:
                self.remove_requested.emit(self._item.url)
            elif was_row and in_row and not in_remove:
                self.open_requested.emit(self._item.url)
            event.accept()
            return
        super().mouseReleaseEvent(event)

    def paintEvent(self, event) -> None:
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)

        if self._pressed:
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(self._theme.button_pressed)
            painter.drawRoundedRect(QRectF(0.0, 0.0, self.width(), self.height()), 8.0, 8.0)
        elif self._hovered:
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(self._theme.tab_hover_bg)
            painter.drawRoundedRect(QRectF(0.0, 0.0, self.width(), self.height()), 8.0, 8.0)

        icon_center = QPointF(18.0, self.height() / 2.0)
        if self._icon is not None and not self._icon.isNull():
            painter.save()
            painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform, True)
            icon_rect = QRect(
                int(round(icon_center.x() - 8.0)),
                int(round(icon_center.y() - 8.0)),
                16,
                16,
            )
            self._icon.paint(painter, icon_rect, Qt.AlignmentFlag.AlignCenter)
            painter.restore()
        else:
            _draw_globe_icon(painter, icon_center, self._theme.muted_foreground, radius=6.5)

        remove_rect = self._remove_rect()
        text_left = 34.0
        text_right = (remove_rect.left() - 6.0) if self._hovered else (self.width() - 10.0)
        text_width = max(0, int(text_right - text_left))

        if text_width > 0:
            title_font = QFont(self.font())
            title_font.setPixelSize(13)
            painter.setFont(title_font)
            title_elided = QFontMetrics(title_font).elidedText(
                self._item.title, Qt.TextElideMode.ElideRight, text_width
            )
            painter.setPen(self._theme.foreground)
            painter.drawText(
                QRectF(text_left, 7.0, float(text_width), 18.0),
                Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter,
                title_elided,
            )

            url_font = QFont(self.font())
            url_font.setPixelSize(11)
            painter.setFont(url_font)
            url_elided = QFontMetrics(url_font).elidedText(
                self._display_url(), Qt.TextElideMode.ElideRight, text_width
            )
            painter.setPen(self._theme.muted_foreground)
            painter.drawText(
                QRectF(text_left, 25.0, float(text_width), 16.0),
                Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter,
                url_elided,
            )

        if self._hovered:
            if self._pressed_remove:
                painter.setPen(Qt.PenStyle.NoPen)
                painter.setBrush(self._theme.button_pressed)
                painter.drawEllipse(remove_rect)
            elif self._hovered_remove:
                painter.setPen(Qt.PenStyle.NoPen)
                painter.setBrush(self._theme.button_hover)
                painter.drawEllipse(remove_rect)

            pen = QPen(
                self._theme.foreground if self._hovered_remove else self._theme.muted_foreground,
                1.35,
                Qt.PenStyle.SolidLine,
                Qt.PenCapStyle.RoundCap,
            )
            painter.setPen(pen)
            cx = remove_rect.center().x()
            cy = remove_rect.center().y()
            d = 3.3
            painter.drawLine(QPointF(cx - d, cy - d), QPointF(cx + d, cy + d))
            painter.drawLine(QPointF(cx + d, cy - d), QPointF(cx - d, cy + d))


class FavouritesSidebar(QWidget):
    open_requested = pyqtSignal(str)
    close_requested = pyqtSignal()

    def __init__(self, store: FavouritesStore, corner_radius: int = 10, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._store = store
        self._corner_radius = corner_radius
        self._theme = LIGHT_THEME
        self._rows: list[FavouriteRowWidget] = []
        self._dirty = True

        self.setFixedWidth(280)
        self.setMouseTracking(True)

        root_layout = QVBoxLayout(self)
        root_layout.setContentsMargins(1, 1, 1, 1)
        root_layout.setSpacing(0)

        header = QWidget(self)
        header.setFixedHeight(44)
        header.setMouseTracking(True)
        header_layout = QHBoxLayout(header)
        header_layout.setContentsMargins(14, 0, 10, 0)
        header_layout.setSpacing(8)

        self._title_label = QLabel("Favourites", header)
        title_font = QFont(self._title_label.font())
        title_font.setPixelSize(14)
        title_font.setWeight(QFont.Weight.DemiBold)
        self._title_label.setFont(title_font)

        self._close_button = SidebarCloseButton("Close favourites", header)
        self._close_button.clicked.connect(self.close_requested.emit)

        header_layout.addWidget(self._title_label, 1, Qt.AlignmentFlag.AlignVCenter)
        header_layout.addWidget(self._close_button, 0, Qt.AlignmentFlag.AlignVCenter)

        self._header_divider = QWidget(self)
        self._header_divider.setFixedHeight(1)

        self._scroll_area = QScrollArea(self)
        self._scroll_area.setWidgetResizable(True)
        self._scroll_area.setFrameShape(QFrame.Shape.NoFrame)
        self._scroll_area.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self._scroll_area.setMouseTracking(True)

        self._list_container = QWidget(self._scroll_area)
        self._list_container.setMouseTracking(True)
        self._list_layout = QVBoxLayout(self._list_container)
        self._list_layout.setContentsMargins(8, 8, 8, 8)
        self._list_layout.setSpacing(4)
        self._scroll_area.setWidget(self._list_container)

        self._filter_wrap = QWidget(self)
        filter_layout = QVBoxLayout(self._filter_wrap)
        filter_layout.setContentsMargins(8, 8, 8, 2)
        filter_layout.setSpacing(0)
        self._filter_bar = SidebarFilterBar("Filter favourites...", self._filter_wrap)
        self._filter_bar.text_changed.connect(self._on_filter_changed)
        filter_layout.addWidget(self._filter_bar)

        root_layout.addWidget(header)
        root_layout.addWidget(self._header_divider)
        root_layout.addWidget(self._filter_wrap)
        root_layout.addWidget(self._scroll_area, 1)

        self._store.changed.connect(self._mark_dirty_or_refresh)

    def _on_filter_changed(self, _text: str) -> None:
        self._mark_dirty_or_refresh()

    def _mark_dirty_or_refresh(self) -> None:
        if self.isVisible():
            self._dirty = False
            self.refresh()
        else:
            self._dirty = True

    def showEvent(self, event) -> None:
        super().showEvent(event)
        if self._dirty:
            self._dirty = False
            self.refresh()

    def set_theme(self, theme: ThemeColors) -> None:
        self._theme = theme
        self._title_label.setStyleSheet(f"color: {theme.foreground.name()}; background: transparent;")
        self._close_button.set_theme(theme)
        self._header_divider.setStyleSheet(f"background-color: {theme.tab_divider.name()};")
        self._filter_wrap.setStyleSheet("background: transparent;")
        self._filter_bar.set_theme(theme)
        self._scroll_area.viewport().setStyleSheet("background: transparent;")
        self._list_container.setStyleSheet("background: transparent;")
        handle_color = theme.tab_separator.name()
        self._scroll_area.setStyleSheet(
            f"""
            QScrollArea {{
                background: transparent;
                border: none;
            }}
            QScrollBar:vertical {{
                background: transparent;
                width: 8px;
                margin: 4px 2px 4px 0px;
            }}
            QScrollBar::handle:vertical {{
                background: {handle_color};
                border-radius: 3px;
                min-height: 24px;
            }}
            QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical {{
                height: 0px;
            }}
            """
        )
        self._mark_dirty_or_refresh()
        self.update()

    def refresh(self) -> None:
        self._dirty = False
        self._rows.clear()
        while self._list_layout.count():
            item = self._list_layout.takeAt(0)
            widget = item.widget()
            if widget is not None:
                widget.deleteLater()

        favourites = self._store.items()
        q = self._filter_bar.text().lower()
        if q:
            favourites = [
                f for f in favourites
                if q in f.title.lower() or q in f.url.lower()
            ]
        if not favourites:
            empty_label = QLabel(
                "No matching favourites."
                if q
                else "No favourites yet.\nHover the search bar and click the star to save a page.",
                self._list_container,
            )
            empty_label.setWordWrap(True)
            empty_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
            empty_label.setStyleSheet(
                f"color: {self._theme.muted_foreground.name()}; font-size: 12px; padding: 24px 12px; background: transparent;"
            )
            self._list_layout.addStretch(1)
            self._list_layout.addWidget(empty_label)
            self._list_layout.addStretch(2)
            return

        for fav in favourites:
            row = FavouriteRowWidget(fav, self._theme, self._list_container)
            row.open_requested.connect(self.open_requested.emit)
            row.remove_requested.connect(self._store.remove)
            self._rows.append(row)
            self._list_layout.addWidget(row)
        self._list_layout.addStretch(1)

    def paintEvent(self, event) -> None:
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)

        rect = QRectF(0.5, 0.5, self.width() - 1.0, self.height() - 1.0)
        radius = float(self._corner_radius)
        painter.setPen(QPen(self._theme.tab_divider, 1.0))
        painter.setBrush(self._theme.background)
        painter.drawRoundedRect(rect, radius, radius)


class DownloadRowWidget(QWidget):
    open_requested = pyqtSignal(str)
    show_in_folder_requested = pyqtSignal(str)
    cancel_requested = pyqtSignal(str)
    remove_requested = pyqtSignal(str)

    def __init__(self, item: DownloadItem, theme: ThemeColors, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._item = item
        self._theme = theme
        self._hovered = False
        self._hovered_action = False
        self._hovered_folder = False
        self._pressed = False
        self._pressed_action = False
        self._pressed_folder = False
        self._indeterminate_phase = 0.0

        self.setFixedHeight(60)
        self.setMouseTracking(True)
        self._sync_cursor_and_tooltip()

    def set_theme(self, theme: ThemeColors) -> None:
        self._theme = theme
        self.update()

    def set_indeterminate_phase(self, phase: float) -> None:
        if self._item.state == "downloading" and self._item.total_bytes <= 0:
            self._indeterminate_phase = phase
            self.update()

    def _is_downloading(self) -> bool:
        return self._item.state == "downloading"

    def _show_action_button(self) -> bool:
        return self._is_downloading() or self._hovered

    def _show_folder_button(self) -> bool:
        return self._hovered and self._item.state == "completed" and bool(self._item.file_path)

    def _action_rect(self) -> QRectF:
        size = 24.0
        return QRectF(self.width() - size - 6.0, (self.height() - size) / 2.0, size, size)

    def _folder_rect(self) -> QRectF:
        action = self._action_rect()
        size = 24.0
        return QRectF(action.left() - size - 2.0, (self.height() - size) / 2.0, size, size)

    def _sync_cursor_and_tooltip(self) -> None:
        if self._hovered_action:
            self.setCursor(Qt.CursorShape.PointingHandCursor)
            self.setToolTip("Cancel download" if self._is_downloading() else "Remove from list")
        elif self._hovered_folder:
            self.setCursor(Qt.CursorShape.PointingHandCursor)
            self.setToolTip("Show in folder")
        elif self._item.state == "completed" and self._item.file_path:
            self.setCursor(Qt.CursorShape.PointingHandCursor)
            self.setToolTip(self._item.file_path)
        else:
            self.setCursor(Qt.CursorShape.ArrowCursor)
            self.setToolTip(self._item.file_path or self._item.filename)

    def enterEvent(self, event: QEvent) -> None:
        self._hovered = True
        self._sync_cursor_and_tooltip()
        self.update()
        super().enterEvent(event)

    def leaveEvent(self, event: QEvent) -> None:
        self._hovered = False
        self._hovered_action = False
        self._hovered_folder = False
        self._pressed = False
        self._pressed_action = False
        self._pressed_folder = False
        self._sync_cursor_and_tooltip()
        self.update()
        super().leaveEvent(event)

    def mouseMoveEvent(self, event: QMouseEvent) -> None:
        pos = event.position()
        over_action = self._show_action_button() and self._action_rect().contains(pos)
        over_folder = self._show_folder_button() and self._folder_rect().contains(pos)
        if over_action != self._hovered_action or over_folder != self._hovered_folder:
            self._hovered_action = over_action
            self._hovered_folder = over_folder
            self._sync_cursor_and_tooltip()
            self.update()
        super().mouseMoveEvent(event)

    def mousePressEvent(self, event: QMouseEvent) -> None:
        if event.button() == Qt.MouseButton.LeftButton:
            pos = event.position()
            if self._show_action_button() and self._action_rect().contains(pos):
                self._pressed_action = True
            elif self._show_folder_button() and self._folder_rect().contains(pos):
                self._pressed_folder = True
            elif self._item.state == "completed" and self._item.file_path:
                self._pressed = True
            self.update()
            event.accept()
            return
        super().mousePressEvent(event)

    def mouseReleaseEvent(self, event: QMouseEvent) -> None:
        if event.button() == Qt.MouseButton.LeftButton:
            pos = event.position()
            in_action = self._show_action_button() and self._action_rect().contains(pos)
            in_folder = self._show_folder_button() and self._folder_rect().contains(pos)
            in_row = self.rect().contains(pos.toPoint())
            was_action = self._pressed_action
            was_folder = self._pressed_folder
            was_row = self._pressed
            self._pressed = False
            self._pressed_action = False
            self._pressed_folder = False
            self.update()

            if was_action and in_action:
                if self._is_downloading():
                    self.cancel_requested.emit(self._item.id)
                else:
                    self.remove_requested.emit(self._item.id)
            elif was_folder and in_folder:
                self.show_in_folder_requested.emit(self._item.file_path)
            elif was_row and in_row and not in_action and not in_folder and self._item.state == "completed":
                self.open_requested.emit(self._item.file_path)
            event.accept()
            return
        super().mouseReleaseEvent(event)

    def _details_text(self) -> str:
        item = self._item
        if item.state == "downloading":
            received = _format_bytes(item.received_bytes)
            if item.total_bytes > 0:
                total = _format_bytes(item.total_bytes)
                pct = min(100, int((item.received_bytes / item.total_bytes) * 100))
                return f"{received} / {total} · {pct}%"
            return f"{received} · Downloading..." if received else "Downloading..."
        if item.state == "cancelled":
            return "Cancelled"
        if item.state == "interrupted":
            return "Download failed"
        size_text = _format_bytes(item.total_bytes if item.total_bytes >= 0 else item.received_bytes)
        ext = Path(item.filename).suffix.lstrip(".").upper()
        if size_text and ext:
            return f"{size_text} · {ext}"
        return size_text or "Completed"

    def paintEvent(self, event) -> None:
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)

        if self._pressed:
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(self._theme.button_pressed)
            painter.drawRoundedRect(QRectF(0.0, 0.0, self.width(), self.height()), 8.0, 8.0)
        elif self._hovered:
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(self._theme.tab_hover_bg)
            painter.drawRoundedRect(QRectF(0.0, 0.0, self.width(), self.height()), 8.0, 8.0)

        icon_rect = QRectF(10.0, (self.height() - 32.0) / 2.0, 26.0, 32.0)
        _draw_filetype_icon(painter, icon_rect, self._item.filename, self._theme)

        show_action = self._show_action_button()
        show_folder = self._show_folder_button()
        action_rect = self._action_rect()
        folder_rect = self._folder_rect()
        text_left = 46.0
        if show_folder:
            text_right = folder_rect.left() - 6.0
        elif show_action:
            text_right = action_rect.left() - 8.0
        else:
            text_right = self.width() - 10.0
        text_width = max(0, int(text_right - text_left))

        if text_width > 0:
            name_font = QFont(self.font())
            name_font.setPixelSize(13)
            painter.setFont(name_font)
            name_elided = QFontMetrics(name_font).elidedText(
                self._item.filename,
                Qt.TextElideMode.ElideMiddle,
                text_width,
            )
            painter.setPen(self._theme.foreground)

            if self._is_downloading():
                painter.drawText(
                    QRectF(text_left, 8.0, float(text_width), 18.0),
                    Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter,
                    name_elided,
                )

                # Progress bar below the file name
                bar_rect = QRectF(text_left, 30.0, float(text_width), 5.0)
                painter.setPen(Qt.PenStyle.NoPen)
                painter.setBrush(self._theme.tab_divider)
                painter.drawRoundedRect(bar_rect, 2.5, 2.5)

                painter.setBrush(self._theme.accent)
                if self._item.total_bytes > 0:
                    ratio = max(0.0, min(1.0, self._item.received_bytes / self._item.total_bytes))
                    fill_w = max(5.0 if ratio > 0 else 0.0, bar_rect.width() * ratio)
                    if fill_w > 0.0:
                        painter.drawRoundedRect(
                            QRectF(bar_rect.left(), bar_rect.top(), min(bar_rect.width(), fill_w), bar_rect.height()),
                            2.5,
                            2.5,
                        )
                else:
                    seg_w = bar_rect.width() * 0.34
                    travel = bar_rect.width() - seg_w
                    seg_x = bar_rect.left() + travel * (0.5 - 0.5 * math.cos(self._indeterminate_phase * 2.0 * math.pi))
                    painter.drawRoundedRect(
                        QRectF(seg_x, bar_rect.top(), seg_w, bar_rect.height()),
                        2.5,
                        2.5,
                    )

                details_font = QFont(self.font())
                details_font.setPixelSize(11)
                painter.setFont(details_font)
                details_elided = QFontMetrics(details_font).elidedText(
                    self._details_text(),
                    Qt.TextElideMode.ElideRight,
                    text_width,
                )
                painter.setPen(self._theme.muted_foreground)
                painter.drawText(
                    QRectF(text_left, 39.0, float(text_width), 15.0),
                    Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter,
                    details_elided,
                )
            else:
                painter.drawText(
                    QRectF(text_left, 12.0, float(text_width), 18.0),
                    Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter,
                    name_elided,
                )

                details_font = QFont(self.font())
                details_font.setPixelSize(11)
                painter.setFont(details_font)
                details_elided = QFontMetrics(details_font).elidedText(
                    self._details_text(),
                    Qt.TextElideMode.ElideRight,
                    text_width,
                )
                painter.setPen(self._theme.muted_foreground)
                painter.drawText(
                    QRectF(text_left, 32.0, float(text_width), 16.0),
                    Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter,
                    details_elided,
                )

        if show_folder:
            if self._pressed_folder:
                painter.setPen(Qt.PenStyle.NoPen)
                painter.setBrush(self._theme.button_pressed)
                painter.drawEllipse(folder_rect)
            elif self._hovered_folder:
                painter.setPen(Qt.PenStyle.NoPen)
                painter.setBrush(self._theme.button_hover)
                painter.drawEllipse(folder_rect)

            fpen = QPen(
                self._theme.foreground if self._hovered_folder else self._theme.muted_foreground,
                1.3,
                Qt.PenStyle.SolidLine,
                Qt.PenCapStyle.RoundCap,
                Qt.PenJoinStyle.RoundJoin,
            )
            painter.setPen(fpen)
            painter.setBrush(Qt.BrushStyle.NoBrush)
            fcx = folder_rect.center().x()
            fcy = folder_rect.center().y()
            folder_path = QPainterPath()
            folder_path.moveTo(fcx - 5.2, fcy - 3.6)
            folder_path.lineTo(fcx - 1.2, fcy - 3.6)
            folder_path.lineTo(fcx + 0.2, fcy - 2.2)
            folder_path.lineTo(fcx + 5.2, fcy - 2.2)
            folder_path.lineTo(fcx + 5.2, fcy + 4.0)
            folder_path.lineTo(fcx - 5.2, fcy + 4.0)
            folder_path.closeSubpath()
            painter.drawPath(folder_path)

        if show_action:
            if self._pressed_action:
                painter.setPen(Qt.PenStyle.NoPen)
                painter.setBrush(self._theme.button_pressed)
                painter.drawEllipse(action_rect)
            elif self._hovered_action:
                painter.setPen(Qt.PenStyle.NoPen)
                painter.setBrush(self._theme.button_hover)
                painter.drawEllipse(action_rect)

            pen = QPen(
                self._theme.foreground if (self._hovered_action or self._is_downloading()) else self._theme.muted_foreground,
                1.4,
                Qt.PenStyle.SolidLine,
                Qt.PenCapStyle.RoundCap,
            )
            painter.setPen(pen)
            cx = action_rect.center().x()
            cy = action_rect.center().y()
            d = 3.5
            painter.drawLine(QPointF(cx - d, cy - d), QPointF(cx + d, cy + d))
            painter.drawLine(QPointF(cx + d, cy - d), QPointF(cx - d, cy + d))


class DownloadsSidebar(QWidget):
    open_requested = pyqtSignal(str)
    show_in_folder_requested = pyqtSignal(str)
    close_requested = pyqtSignal()

    def __init__(self, store: DownloadsStore, corner_radius: int = 10, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._store = store
        self._corner_radius = corner_radius
        self._theme = LIGHT_THEME
        self._rows: dict[str, DownloadRowWidget] = {}
        self._anim_phase = 0.0
        self._dirty = True

        self.setFixedWidth(280)
        self.setMouseTracking(True)

        root_layout = QVBoxLayout(self)
        root_layout.setContentsMargins(1, 1, 1, 1)
        root_layout.setSpacing(0)

        header = QWidget(self)
        header.setFixedHeight(44)
        header.setMouseTracking(True)
        header_layout = QHBoxLayout(header)
        header_layout.setContentsMargins(14, 0, 10, 0)
        header_layout.setSpacing(6)

        self._title_label = QLabel("Downloads", header)
        title_font = QFont(self._title_label.font())
        title_font.setPixelSize(14)
        title_font.setWeight(QFont.Weight.DemiBold)
        self._title_label.setFont(title_font)

        self._clear_finished_btn = QPushButton("Clear", header)
        self._clear_finished_btn.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self._clear_finished_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self._clear_finished_btn.setToolTip("Clear finished downloads")
        self._clear_finished_btn.setVisible(False)
        self._clear_finished_btn.clicked.connect(self._store.clear_finished)

        self._close_button = SidebarCloseButton("Close downloads", header)
        self._close_button.clicked.connect(self.close_requested.emit)

        header_layout.addWidget(self._title_label, 1, Qt.AlignmentFlag.AlignVCenter)
        header_layout.addWidget(self._clear_finished_btn, 0, Qt.AlignmentFlag.AlignVCenter)
        header_layout.addWidget(self._close_button, 0, Qt.AlignmentFlag.AlignVCenter)

        self._header_divider = QWidget(self)
        self._header_divider.setFixedHeight(1)

        self._scroll_area = QScrollArea(self)
        self._scroll_area.setWidgetResizable(True)
        self._scroll_area.setFrameShape(QFrame.Shape.NoFrame)
        self._scroll_area.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self._scroll_area.setMouseTracking(True)

        self._list_container = QWidget(self._scroll_area)
        self._list_container.setMouseTracking(True)
        self._list_layout = QVBoxLayout(self._list_container)
        self._list_layout.setContentsMargins(8, 8, 8, 8)
        self._list_layout.setSpacing(4)
        self._scroll_area.setWidget(self._list_container)

        root_layout.addWidget(header)
        root_layout.addWidget(self._header_divider)
        root_layout.addWidget(self._scroll_area, 1)

        self._anim_timer = QTimer(self)
        self._anim_timer.setInterval(40)
        self._anim_timer.timeout.connect(self._tick_animation)

        self._store.changed.connect(self._mark_dirty_or_refresh)
        self._store.item_updated.connect(self._on_item_updated)

    def _mark_dirty_or_refresh(self) -> None:
        if self.isVisible():
            self._dirty = False
            self.refresh()
        else:
            self._dirty = True

    def showEvent(self, event) -> None:
        super().showEvent(event)
        if self._dirty:
            self._dirty = False
            self.refresh()
        else:
            self._sync_animation_timer()

    def hideEvent(self, event) -> None:
        if self._anim_timer.isActive():
            self._anim_timer.stop()
        super().hideEvent(event)

    def set_theme(self, theme: ThemeColors) -> None:
        self._theme = theme
        self._title_label.setStyleSheet(f"color: {theme.foreground.name()}; background: transparent;")
        self._clear_finished_btn.setStyleSheet(
            f"""
            QPushButton {{
                background: transparent;
                color: {theme.muted_foreground.name()};
                border: 1px solid {theme.tab_divider.name()};
                border-radius: 10px;
                padding: 3px 9px;
                font-size: 11px;
                font-weight: 500;
            }}
            QPushButton:hover {{
                background-color: {theme.search_hover_bg.name()};
                color: {theme.foreground.name()};
            }}
            """
        )
        self._close_button.set_theme(theme)
        self._header_divider.setStyleSheet(f"background-color: {theme.tab_divider.name()};")
        self._scroll_area.viewport().setStyleSheet("background: transparent;")
        self._list_container.setStyleSheet("background: transparent;")
        handle_color = theme.tab_separator.name()
        self._scroll_area.setStyleSheet(
            f"""
            QScrollArea {{
                background: transparent;
                border: none;
            }}
            QScrollBar:vertical {{
                background: transparent;
                width: 8px;
                margin: 4px 2px 4px 0px;
            }}
            QScrollBar::handle:vertical {{
                background: {handle_color};
                border-radius: 3px;
                min-height: 24px;
            }}
            QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical {{
                height: 0px;
            }}
            """
        )
        self._mark_dirty_or_refresh()
        self.update()

    def _sync_animation_timer(self) -> None:
        if self.isVisible() and self._store.has_indeterminate_downloads():
            if not self._anim_timer.isActive():
                self._anim_timer.start()
        elif self._anim_timer.isActive():
            self._anim_timer.stop()

    def _tick_animation(self) -> None:
        self._anim_phase = (self._anim_phase + 0.025) % 1.0
        for row in self._rows.values():
            row.set_indeterminate_phase(self._anim_phase)

    def _on_item_updated(self, item_id: str) -> None:
        if not self.isVisible():
            self._dirty = True
            return
        row = self._rows.get(item_id)
        if row is not None:
            row.update()
        self._sync_animation_timer()

    def refresh(self) -> None:
        self._dirty = False
        self._rows.clear()
        while self._list_layout.count():
            item = self._list_layout.takeAt(0)
            widget = item.widget()
            if widget is not None:
                widget.deleteLater()

        downloads = self._store.items()
        self._clear_finished_btn.setVisible(self._store.has_finished_downloads())
        if not downloads:
            empty_label = QLabel(
                "No recent downloads.",
                self._list_container,
            )
            empty_label.setWordWrap(True)
            empty_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
            empty_label.setStyleSheet(
                f"color: {self._theme.muted_foreground.name()}; font-size: 12px; padding: 24px 12px; background: transparent;"
            )
            self._list_layout.addStretch(1)
            self._list_layout.addWidget(empty_label)
            self._list_layout.addStretch(2)
            self._sync_animation_timer()
            return

        for dl in downloads:
            row = DownloadRowWidget(dl, self._theme, self._list_container)
            row.open_requested.connect(self.open_requested.emit)
            row.show_in_folder_requested.connect(self.show_in_folder_requested.emit)
            row.cancel_requested.connect(self._store.cancel)
            row.remove_requested.connect(self._store.remove)
            self._rows[dl.id] = row
            self._list_layout.addWidget(row)
        self._list_layout.addStretch(1)
        self._sync_animation_timer()

    def paintEvent(self, event) -> None:
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)

        rect = QRectF(0.5, 0.5, self.width() - 1.0, self.height() - 1.0)
        radius = float(self._corner_radius)
        painter.setPen(QPen(self._theme.tab_divider, 1.0))
        painter.setBrush(self._theme.background)
        painter.drawRoundedRect(rect, radius, radius)


class PaginationButton(QAbstractButton):
    def __init__(self, direction: str, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._direction = direction
        self._theme = LIGHT_THEME
        self._hovered = False

        self.setFixedSize(26, 26)
        self.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.setMouseTracking(True)
        self.setToolTip("Previous page" if direction == "prev" else "Next page")
        self._sync_cursor()

    def set_theme(self, theme: ThemeColors) -> None:
        self._theme = theme
        self.update()

    def _sync_cursor(self) -> None:
        self.setCursor(
            Qt.CursorShape.PointingHandCursor if self.isEnabled() else Qt.CursorShape.ArrowCursor
        )

    def changeEvent(self, event: QEvent) -> None:
        if event.type() == QEvent.Type.EnabledChange:
            self._sync_cursor()
            self.update()
        super().changeEvent(event)

    def enterEvent(self, event: QEvent) -> None:
        self._hovered = True
        self.update()
        super().enterEvent(event)

    def leaveEvent(self, event: QEvent) -> None:
        self._hovered = False
        self.update()
        super().leaveEvent(event)

    def sizeHint(self) -> QSize:
        return QSize(26, 26)

    def paintEvent(self, event) -> None:
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)

        if self.isEnabled():
            bg: QColor | None = None
            if self.isDown():
                bg = self._theme.button_pressed
            elif self._hovered:
                bg = self._theme.button_hover
            if bg is not None:
                painter.setPen(Qt.PenStyle.NoPen)
                painter.setBrush(bg)
                painter.drawEllipse(QRectF(1.0, 1.0, self.width() - 2.0, self.height() - 2.0))

        fg = self._theme.foreground if self.isEnabled() else self._theme.muted_foreground
        pen = QPen(fg, 1.5, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap, Qt.PenJoinStyle.RoundJoin)
        painter.setPen(pen)
        painter.setBrush(Qt.BrushStyle.NoBrush)

        cx = self.width() / 2.0
        cy = self.height() / 2.0
        path = QPainterPath()
        if self._direction == "prev":
            path.moveTo(cx + 2.2, cy - 4.2)
            path.lineTo(cx - 2.2, cy)
            path.lineTo(cx + 2.2, cy + 4.2)
        else:
            path.moveTo(cx - 2.2, cy - 4.2)
            path.lineTo(cx + 2.2, cy)
            path.lineTo(cx - 2.2, cy + 4.2)
        painter.drawPath(path)


class HistoryRowWidget(QWidget):
    open_requested = pyqtSignal(str)
    remove_requested = pyqtSignal(str)

    def __init__(self, entry: HistoryEntry, theme: ThemeColors, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._entry = entry
        self._icon = _base64_to_icon(entry.icon_data)
        self._theme = theme
        self._hovered = False
        self._hovered_remove = False
        self._pressed = False
        self._pressed_remove = False

        self.setFixedHeight(50)
        self.setMouseTracking(True)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setToolTip(entry.url)

    def _remove_rect(self) -> QRectF:
        size = 22.0
        return QRectF(self.width() - size - 6.0, (self.height() - size) / 2.0, size, size)

    def _subtitle_text(self) -> str:
        host = urlparse(self._entry.url).netloc or self._entry.url
        when = _format_history_timestamp(self._entry.visited_at)
        return f"{host} · {when}" if when else host

    def enterEvent(self, event: QEvent) -> None:
        self._hovered = True
        self.update()
        super().enterEvent(event)

    def leaveEvent(self, event: QEvent) -> None:
        self._hovered = False
        self._hovered_remove = False
        self._pressed = False
        self._pressed_remove = False
        self.update()
        super().leaveEvent(event)

    def mouseMoveEvent(self, event: QMouseEvent) -> None:
        over_remove = self._remove_rect().contains(event.position())
        if over_remove != self._hovered_remove:
            self._hovered_remove = over_remove
            self.setToolTip("Remove from history" if over_remove else self._entry.url)
            self.update()
        super().mouseMoveEvent(event)

    def mousePressEvent(self, event: QMouseEvent) -> None:
        if event.button() == Qt.MouseButton.LeftButton:
            if self._remove_rect().contains(event.position()):
                self._pressed_remove = True
            else:
                self._pressed = True
            self.update()
            event.accept()
            return
        super().mousePressEvent(event)

    def mouseReleaseEvent(self, event: QMouseEvent) -> None:
        if event.button() == Qt.MouseButton.LeftButton:
            in_remove = self._remove_rect().contains(event.position())
            in_row = self.rect().contains(event.position().toPoint())
            was_remove = self._pressed_remove
            was_row = self._pressed
            self._pressed = False
            self._pressed_remove = False
            self.update()

            if was_remove and in_remove:
                self.remove_requested.emit(self._entry.id)
            elif was_row and in_row and not in_remove:
                self.open_requested.emit(self._entry.url)
            event.accept()
            return
        super().mouseReleaseEvent(event)

    def paintEvent(self, event) -> None:
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)

        if self._pressed:
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(self._theme.button_pressed)
            painter.drawRoundedRect(QRectF(0.0, 0.0, self.width(), self.height()), 8.0, 8.0)
        elif self._hovered:
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(self._theme.tab_hover_bg)
            painter.drawRoundedRect(QRectF(0.0, 0.0, self.width(), self.height()), 8.0, 8.0)

        icon_center = QPointF(18.0, self.height() / 2.0)
        if self._icon is not None and not self._icon.isNull():
            painter.save()
            painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform, True)
            icon_rect = QRect(
                int(round(icon_center.x() - 8.0)),
                int(round(icon_center.y() - 8.0)),
                16,
                16,
            )
            self._icon.paint(painter, icon_rect, Qt.AlignmentFlag.AlignCenter)
            painter.restore()
        else:
            _draw_globe_icon(painter, icon_center, self._theme.muted_foreground, radius=6.5)

        remove_rect = self._remove_rect()
        text_left = 34.0
        text_right = (remove_rect.left() - 6.0) if self._hovered else (self.width() - 10.0)
        text_width = max(0, int(text_right - text_left))

        if text_width > 0:
            title_font = QFont(self.font())
            title_font.setPixelSize(13)
            painter.setFont(title_font)
            title_elided = QFontMetrics(title_font).elidedText(
                self._entry.title, Qt.TextElideMode.ElideRight, text_width
            )
            painter.setPen(self._theme.foreground)
            painter.drawText(
                QRectF(text_left, 8.0, float(text_width), 18.0),
                Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter,
                title_elided,
            )

            sub_font = QFont(self.font())
            sub_font.setPixelSize(11)
            painter.setFont(sub_font)
            sub_elided = QFontMetrics(sub_font).elidedText(
                self._subtitle_text(), Qt.TextElideMode.ElideRight, text_width
            )
            painter.setPen(self._theme.muted_foreground)
            painter.drawText(
                QRectF(text_left, 26.0, float(text_width), 16.0),
                Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter,
                sub_elided,
            )

        if self._hovered:
            if self._pressed_remove:
                painter.setPen(Qt.PenStyle.NoPen)
                painter.setBrush(self._theme.button_pressed)
                painter.drawEllipse(remove_rect)
            elif self._hovered_remove:
                painter.setPen(Qt.PenStyle.NoPen)
                painter.setBrush(self._theme.button_hover)
                painter.drawEllipse(remove_rect)

            pen = QPen(
                self._theme.foreground if self._hovered_remove else self._theme.muted_foreground,
                1.35,
                Qt.PenStyle.SolidLine,
                Qt.PenCapStyle.RoundCap,
            )
            painter.setPen(pen)
            cx = remove_rect.center().x()
            cy = remove_rect.center().y()
            d = 3.3
            painter.drawLine(QPointF(cx - d, cy - d), QPointF(cx + d, cy + d))
            painter.drawLine(QPointF(cx + d, cy - d), QPointF(cx - d, cy + d))


class HistorySidebar(QWidget):
    PAGE_SIZE = 15

    open_requested = pyqtSignal(str)
    close_requested = pyqtSignal()

    def __init__(self, store: HistoryStore, corner_radius: int = 10, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._store = store
        self._corner_radius = corner_radius
        self._theme = LIGHT_THEME
        self._current_page = 0
        self._dirty = True

        self.setFixedWidth(280)
        self.setMouseTracking(True)

        root_layout = QVBoxLayout(self)
        root_layout.setContentsMargins(1, 1, 1, 1)
        root_layout.setSpacing(0)

        header = QWidget(self)
        header.setFixedHeight(44)
        header.setMouseTracking(True)
        header_layout = QHBoxLayout(header)
        header_layout.setContentsMargins(14, 0, 10, 0)
        header_layout.setSpacing(8)

        self._title_label = QLabel("History", header)
        title_font = QFont(self._title_label.font())
        title_font.setPixelSize(14)
        title_font.setWeight(QFont.Weight.DemiBold)
        self._title_label.setFont(title_font)

        self._range_label = QLabel("Last 7 days", header)
        range_font = QFont(self._range_label.font())
        range_font.setPixelSize(11)
        self._range_label.setFont(range_font)

        self._close_button = SidebarCloseButton("Close history", header)
        self._close_button.clicked.connect(self.close_requested.emit)

        header_layout.addWidget(self._title_label, 0, Qt.AlignmentFlag.AlignVCenter)
        header_layout.addWidget(self._range_label, 1, Qt.AlignmentFlag.AlignVCenter)
        header_layout.addWidget(self._close_button, 0, Qt.AlignmentFlag.AlignVCenter)

        self._header_divider = QWidget(self)
        self._header_divider.setFixedHeight(1)

        self._scroll_area = QScrollArea(self)
        self._scroll_area.setWidgetResizable(True)
        self._scroll_area.setFrameShape(QFrame.Shape.NoFrame)
        self._scroll_area.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self._scroll_area.setMouseTracking(True)

        self._list_container = QWidget(self._scroll_area)
        self._list_container.setMouseTracking(True)
        self._list_layout = QVBoxLayout(self._list_container)
        self._list_layout.setContentsMargins(8, 8, 8, 8)
        self._list_layout.setSpacing(4)
        self._scroll_area.setWidget(self._list_container)

        self._footer_divider = QWidget(self)
        self._footer_divider.setFixedHeight(1)

        self._footer = QWidget(self)
        self._footer.setFixedHeight(40)
        self._footer.setMouseTracking(True)
        footer_layout = QHBoxLayout(self._footer)
        footer_layout.setContentsMargins(10, 0, 10, 0)
        footer_layout.setSpacing(8)

        self._prev_button = PaginationButton("prev", self._footer)
        self._prev_button.clicked.connect(self._prev_page)

        self._page_label = QLabel("Page 1 of 1", self._footer)
        self._page_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        page_font = QFont(self._page_label.font())
        page_font.setPixelSize(12)
        self._page_label.setFont(page_font)

        self._next_button = PaginationButton("next", self._footer)
        self._next_button.clicked.connect(self._next_page)

        footer_layout.addWidget(self._prev_button, 0, Qt.AlignmentFlag.AlignVCenter)
        footer_layout.addWidget(self._page_label, 1, Qt.AlignmentFlag.AlignVCenter)
        footer_layout.addWidget(self._next_button, 0, Qt.AlignmentFlag.AlignVCenter)

        self._filter_wrap = QWidget(self)
        filter_layout = QVBoxLayout(self._filter_wrap)
        filter_layout.setContentsMargins(8, 8, 8, 2)
        filter_layout.setSpacing(0)
        self._filter_bar = SidebarFilterBar("Filter history...", self._filter_wrap)
        self._filter_bar.text_changed.connect(self._on_filter_changed)
        filter_layout.addWidget(self._filter_bar)

        root_layout.addWidget(header)
        root_layout.addWidget(self._header_divider)
        root_layout.addWidget(self._filter_wrap)
        root_layout.addWidget(self._scroll_area, 1)
        root_layout.addWidget(self._footer_divider)
        root_layout.addWidget(self._footer)

        self._store.changed.connect(self._mark_dirty_or_refresh)

    def _on_filter_changed(self, _text: str) -> None:
        self._current_page = 0
        self._mark_dirty_or_refresh()

    def _filtered_entries(self) -> list[HistoryEntry]:
        entries = self._store.entries()
        q = self._filter_bar.text().lower()
        if q:
            return [e for e in entries if q in e.title.lower() or q in e.url.lower()]
        return entries

    def _mark_dirty_or_refresh(self) -> None:
        if self.isVisible():
            self._dirty = False
            self.refresh()
        else:
            self._dirty = True

    def showEvent(self, event) -> None:
        super().showEvent(event)
        if self._dirty:
            self._dirty = False
            self.refresh()

    def reset_to_first_page(self) -> None:
        self._current_page = 0
        self._mark_dirty_or_refresh()

    def _prev_page(self) -> None:
        if self._current_page > 0:
            self._current_page -= 1
            self.refresh()
            self._scroll_area.verticalScrollBar().setValue(0)

    def _next_page(self) -> None:
        total_pages = self._total_pages(len(self._filtered_entries()))
        if self._current_page + 1 < total_pages:
            self._current_page += 1
            self.refresh()
            self._scroll_area.verticalScrollBar().setValue(0)

    def _total_pages(self, count: int) -> int:
        return max(1, math.ceil(count / self.PAGE_SIZE))

    def set_theme(self, theme: ThemeColors) -> None:
        self._theme = theme
        self._title_label.setStyleSheet(f"color: {theme.foreground.name()}; background: transparent;")
        self._range_label.setStyleSheet(f"color: {theme.muted_foreground.name()}; background: transparent;")
        self._close_button.set_theme(theme)
        self._header_divider.setStyleSheet(f"background-color: {theme.tab_divider.name()};")
        self._filter_wrap.setStyleSheet("background: transparent;")
        self._filter_bar.set_theme(theme)
        self._footer_divider.setStyleSheet(f"background-color: {theme.tab_divider.name()};")
        self._page_label.setStyleSheet(f"color: {theme.muted_foreground.name()}; background: transparent;")
        self._prev_button.set_theme(theme)
        self._next_button.set_theme(theme)
        self._scroll_area.viewport().setStyleSheet("background: transparent;")
        self._list_container.setStyleSheet("background: transparent;")
        handle_color = theme.tab_separator.name()
        self._scroll_area.setStyleSheet(
            f"""
            QScrollArea {{
                background: transparent;
                border: none;
            }}
            QScrollBar:vertical {{
                background: transparent;
                width: 8px;
                margin: 4px 2px 4px 0px;
            }}
            QScrollBar::handle:vertical {{
                background: {handle_color};
                border-radius: 3px;
                min-height: 24px;
            }}
            QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical {{
                height: 0px;
            }}
            """
        )
        self._mark_dirty_or_refresh()
        self.update()

    def refresh(self) -> None:
        self._dirty = False
        while self._list_layout.count():
            item = self._list_layout.takeAt(0)
            widget = item.widget()
            if widget is not None:
                widget.deleteLater()

        entries = self._filtered_entries()
        q = self._filter_bar.text()
        total_pages = self._total_pages(len(entries))
        if self._current_page >= total_pages:
            self._current_page = total_pages - 1

        if not entries:
            empty_label = QLabel(
                "No matching history entries." if q else "No browsing history in the last 7 days.",
                self._list_container,
            )
            empty_label.setWordWrap(True)
            empty_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
            empty_label.setStyleSheet(
                f"color: {self._theme.muted_foreground.name()}; font-size: 12px; padding: 24px 12px; background: transparent;"
            )
            self._list_layout.addStretch(1)
            self._list_layout.addWidget(empty_label)
            self._list_layout.addStretch(2)
            self._footer.setVisible(False)
            self._footer_divider.setVisible(False)
            return

        start = self._current_page * self.PAGE_SIZE
        page_entries = entries[start : start + self.PAGE_SIZE]
        for entry in page_entries:
            row = HistoryRowWidget(entry, self._theme, self._list_container)
            row.open_requested.connect(self.open_requested.emit)
            row.remove_requested.connect(self._store.remove)
            self._list_layout.addWidget(row)
        self._list_layout.addStretch(1)

        self._footer.setVisible(True)
        self._footer_divider.setVisible(True)
        self._page_label.setText(f"Page {self._current_page + 1} of {total_pages}")
        self._prev_button.setEnabled(self._current_page > 0)
        self._next_button.setEnabled(self._current_page + 1 < total_pages)

    def paintEvent(self, event) -> None:
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)

        rect = QRectF(0.5, 0.5, self.width() - 1.0, self.height() - 1.0)
        radius = float(self._corner_radius)
        painter.setPen(QPen(self._theme.tab_divider, 1.0))
        painter.setBrush(self._theme.background)
        painter.drawRoundedRect(rect, radius, radius)


def _draw_menu_icon(painter: QPainter, kind: str, cx: float, cy: float, color: QColor) -> None:
    pen = QPen(color, 1.45, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap, Qt.PenJoinStyle.RoundJoin)
    painter.setPen(pen)
    painter.setBrush(Qt.BrushStyle.NoBrush)

    if kind == "new_tab":
        painter.drawRoundedRect(QRectF(cx - 6.0, cy - 4.8, 12.0, 9.6), 2.0, 2.0)
        painter.drawLine(QPointF(cx - 6.0, cy - 1.4), QPointF(cx + 6.0, cy - 1.4))
    elif kind == "new_window":
        path = QPainterPath()
        path.moveTo(cx + 1.0, cy - 5.2)
        path.lineTo(cx - 4.5, cy - 5.2)
        path.quadTo(cx - 6.0, cy - 5.2, cx - 6.0, cy - 3.7)
        path.lineTo(cx - 6.0, cy + 3.7)
        path.quadTo(cx - 6.0, cy + 5.2, cx - 4.5, cy + 5.2)
        path.lineTo(cx + 4.5, cy + 5.2)
        path.quadTo(cx + 6.0, cy + 5.2, cx + 6.0, cy + 3.7)
        path.lineTo(cx + 6.0, cy - 0.5)
        painter.drawPath(path)
        painter.drawLine(QPointF(cx + 4.2, cy - 6.2), QPointF(cx + 4.2, cy - 1.8))
        painter.drawLine(QPointF(cx + 2.0, cy - 4.0), QPointF(cx + 6.4, cy - 4.0))
    elif kind == "incognito":
        # Hat crown + brim + glasses
        hat = QPainterPath()
        hat.moveTo(cx - 4.2, cy - 0.6)
        hat.lineTo(cx - 2.6, cy - 5.2)
        hat.lineTo(cx + 2.6, cy - 5.2)
        hat.lineTo(cx + 4.2, cy - 0.6)
        painter.drawPath(hat)
        painter.drawLine(QPointF(cx - 6.4, cy - 0.6), QPointF(cx + 6.4, cy - 0.6))
        painter.drawEllipse(QPointF(cx - 3.1, cy + 3.0), 2.1, 2.1)
        painter.drawEllipse(QPointF(cx + 3.1, cy + 3.0), 2.1, 2.1)
        painter.drawLine(QPointF(cx - 1.0, cy + 3.0), QPointF(cx + 1.0, cy + 3.0))
    elif kind == "history":
        r = 5.2
        painter.drawArc(QRectF(cx - r, cy - r, r * 2.0, r * 2.0), 135 * 16, -295 * 16)
        tx = cx + r * math.cos(math.radians(135))
        ty = cy - r * math.sin(math.radians(135))
        arrow = QPainterPath()
        arrow.moveTo(tx + 2.6, ty)
        arrow.lineTo(tx, ty)
        arrow.lineTo(tx, ty - 2.6)
        painter.drawPath(arrow)
        hands = QPainterPath()
        hands.moveTo(cx, cy - 2.6)
        hands.lineTo(cx, cy)
        hands.lineTo(cx + 2.2, cy + 1.3)
        painter.drawPath(hands)
    elif kind == "downloads":
        painter.drawLine(QPointF(cx, cy - 5.2), QPointF(cx, cy + 1.8))
        head = QPainterPath()
        head.moveTo(cx - 3.0, cy - 1.1)
        head.lineTo(cx, cy + 1.8)
        head.lineTo(cx + 3.0, cy - 1.1)
        painter.drawPath(head)
        tray = QPainterPath()
        tray.moveTo(cx - 5.2, cy + 2.6)
        tray.lineTo(cx - 5.2, cy + 5.0)
        tray.lineTo(cx + 5.2, cy + 5.0)
        tray.lineTo(cx + 5.2, cy + 2.6)
        painter.drawPath(tray)
    elif kind == "favourites":
        painter.drawPath(_star_path(cx, cy, 5.8, 2.5))
    elif kind == "key":
        painter.drawEllipse(QPointF(cx - 2.8, cy), 2.8, 2.8)
        painter.drawLine(QPointF(cx, cy), QPointF(cx + 6.0, cy))
        painter.drawLine(QPointF(cx + 3.4, cy), QPointF(cx + 3.4, cy + 2.4))
        painter.drawLine(QPointF(cx + 5.6, cy), QPointF(cx + 5.6, cy + 2.8))
    elif kind == "shield":
        shield = QPainterPath()
        shield.moveTo(cx, cy - 5.8)
        shield.lineTo(cx + 5.0, cy - 3.8)
        shield.lineTo(cx + 5.0, cy + 0.3)
        shield.quadTo(cx + 5.0, cy + 4.0, cx, cy + 5.8)
        shield.quadTo(cx - 5.0, cy + 4.0, cx - 5.0, cy + 0.3)
        shield.lineTo(cx - 5.0, cy - 3.8)
        shield.closeSubpath()
        painter.drawPath(shield)
        check = QPainterPath()
        check.moveTo(cx - 2.2, cy + 0.2)
        check.lineTo(cx - 0.5, cy + 1.9)
        check.lineTo(cx + 2.5, cy - 1.5)
        painter.drawPath(check)
    elif kind == "palette":
        # Artist palette outline with paint dots
        painter.drawEllipse(QPointF(cx, cy), 5.6, 5.2)
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(color)
        for dx, dy in ((-2.4, -1.6), (0.0, -2.5), (2.4, -1.2), (-2.0, 1.6)):
            painter.drawEllipse(QPointF(cx + dx, cy + dy), 0.9, 0.9)
        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.setPen(pen)
        painter.drawEllipse(QPointF(cx + 2.0, cy + 1.8), 1.2, 1.2)
    elif kind == "trash":
        painter.drawLine(QPointF(cx - 5.4, cy - 3.4), QPointF(cx + 5.4, cy - 3.4))
        painter.drawLine(QPointF(cx - 2.0, cy - 5.4), QPointF(cx + 2.0, cy - 5.4))
        painter.drawLine(QPointF(cx - 2.0, cy - 5.4), QPointF(cx - 2.4, cy - 3.4))
        painter.drawLine(QPointF(cx + 2.0, cy - 5.4), QPointF(cx + 2.4, cy - 3.4))
        body = QPainterPath()
        body.moveTo(cx - 4.2, cy - 3.4)
        body.lineTo(cx - 3.5, cy + 5.2)
        body.lineTo(cx + 3.5, cy + 5.2)
        body.lineTo(cx + 4.2, cy - 3.4)
        painter.drawPath(body)
        painter.drawLine(QPointF(cx - 1.4, cy - 1.0), QPointF(cx - 1.2, cy + 3.0))
        painter.drawLine(QPointF(cx + 1.4, cy - 1.0), QPointF(cx + 1.2, cy + 3.0))
    elif kind == "zoom":
        painter.drawEllipse(QPointF(cx - 1.4, cy - 1.4), 4.2, 4.2)
        painter.drawLine(QPointF(cx + 1.7, cy + 1.7), QPointF(cx + 5.2, cy + 5.2))
    elif kind == "print":
        painter.drawRect(QRectF(cx - 3.6, cy - 5.6, 7.2, 3.2))
        painter.drawRoundedRect(QRectF(cx - 5.8, cy - 2.4, 11.6, 5.8), 1.5, 1.5)
        painter.drawRect(QRectF(cx - 3.6, cy + 1.4, 7.2, 4.2))
    elif kind == "save":
        painter.drawRoundedRect(QRectF(cx - 5.2, cy - 5.2, 10.4, 10.4), 1.5, 1.5)
        painter.drawRect(QRectF(cx - 2.6, cy - 5.2, 5.2, 3.4))
        painter.drawRect(QRectF(cx - 3.0, cy + 0.6, 6.0, 4.6))
    elif kind == "source":
        left = QPainterPath()
        left.moveTo(cx - 2.2, cy - 3.8)
        left.lineTo(cx - 5.8, cy)
        left.lineTo(cx - 2.2, cy + 3.8)
        painter.drawPath(left)
        right = QPainterPath()
        right.moveTo(cx + 2.2, cy - 3.8)
        right.lineTo(cx + 5.8, cy)
        right.lineTo(cx + 2.2, cy + 3.8)
        painter.drawPath(right)
        painter.drawLine(QPointF(cx + 0.8, cy - 4.4), QPointF(cx - 0.8, cy + 4.4))
    elif kind == "refresh":
        r = 5.0
        painter.drawArc(QRectF(cx - r, cy - r, r * 2.0, r * 2.0), 45 * 16, 295 * 16)
        tx = cx + r * math.cos(math.radians(45))
        ty = cy - r * math.sin(math.radians(45))
        arrow = QPainterPath()
        arrow.moveTo(tx, ty - 2.8)
        arrow.lineTo(tx, ty)
        arrow.lineTo(tx - 2.8, ty)
        painter.drawPath(arrow)
    elif kind == "exit":
        door = QPainterPath()
        door.moveTo(cx - 0.5, cy - 5.2)
        door.lineTo(cx - 4.8, cy - 5.2)
        door.lineTo(cx - 4.8, cy + 5.2)
        door.lineTo(cx - 0.5, cy + 5.2)
        painter.drawPath(door)
        painter.drawLine(QPointF(cx - 1.4, cy), QPointF(cx + 5.2, cy))
        head = QPainterPath()
        head.moveTo(cx + 2.2, cy - 3.0)
        head.lineTo(cx + 5.2, cy)
        head.lineTo(cx + 2.2, cy + 3.0)
        painter.drawPath(head)


class MenuQuickTile(QAbstractButton):
    def __init__(self, icon_kind: str, label: str, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._icon_kind = icon_kind
        self._label = label
        self._theme = LIGHT_THEME
        self._hovered = False

        self.setFixedHeight(58)
        self.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.setMouseTracking(True)
        self.setCursor(Qt.CursorShape.PointingHandCursor)

    def set_theme(self, theme: ThemeColors) -> None:
        self._theme = theme
        self.update()

    def enterEvent(self, event: QEvent) -> None:
        self._hovered = True
        self.update()
        super().enterEvent(event)

    def leaveEvent(self, event: QEvent) -> None:
        self._hovered = False
        self.update()
        super().leaveEvent(event)

    def paintEvent(self, event) -> None:
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)

        if self.isDown():
            bg = self._theme.button_pressed
        elif self._hovered:
            bg = self._theme.toolbar_bg
        else:
            bg = self._theme.background

        rect = QRectF(0.5, 0.5, self.width() - 1.0, self.height() - 1.0)
        painter.setPen(QPen(self._theme.tab_separator, 1.0))
        painter.setBrush(bg)
        painter.drawRoundedRect(rect, 10.0, 10.0)

        cx = self.width() / 2.0
        _draw_menu_icon(painter, self._icon_kind, cx, 21.0, self._theme.foreground)

        font = QFont(self.font())
        font.setPixelSize(11)
        painter.setFont(font)
        painter.setPen(self._theme.foreground)
        painter.drawText(
            QRectF(4.0, 34.0, self.width() - 8.0, 18.0),
            Qt.AlignmentFlag.AlignCenter,
            self._label,
        )


class MenuRowButton(QAbstractButton):
    def __init__(
        self,
        icon_kind: str,
        label: str,
        shortcut: str = "",
        chevron: bool = False,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self._icon_kind = icon_kind
        self._label = label
        self._shortcut = shortcut
        self._chevron = chevron
        self._theme = LIGHT_THEME
        self._hovered = False

        self.setFixedHeight(38)
        self.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.setMouseTracking(True)
        self.setCursor(Qt.CursorShape.PointingHandCursor)

    def set_theme(self, theme: ThemeColors) -> None:
        self._theme = theme
        self.update()

    def set_shortcut(self, shortcut: str) -> None:
        if self._shortcut != shortcut:
            self._shortcut = shortcut
            self.update()

    def enterEvent(self, event: QEvent) -> None:
        self._hovered = True
        self.update()
        super().enterEvent(event)

    def leaveEvent(self, event: QEvent) -> None:
        self._hovered = False
        self.update()
        super().leaveEvent(event)

    def paintEvent(self, event) -> None:
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)

        if self.isDown():
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(self._theme.button_pressed)
            painter.drawRoundedRect(QRectF(4.0, 2.0, self.width() - 8.0, self.height() - 4.0), 7.0, 7.0)
        elif self._hovered:
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(self._theme.tab_hover_bg)
            painter.drawRoundedRect(QRectF(4.0, 2.0, self.width() - 8.0, self.height() - 4.0), 7.0, 7.0)

        cy = self.height() / 2.0
        _draw_menu_icon(painter, self._icon_kind, 20.0, cy, self._theme.foreground)

        right_bound = float(self.width()) - 14.0
        if self._chevron:
            pen = QPen(self._theme.muted_foreground, 1.4, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap, Qt.PenJoinStyle.RoundJoin)
            painter.setPen(pen)
            painter.setBrush(Qt.BrushStyle.NoBrush)
            cx = float(self.width()) - 16.0
            chev = QPainterPath()
            chev.moveTo(cx - 2.0, cy - 3.6)
            chev.lineTo(cx + 1.8, cy)
            chev.lineTo(cx - 2.0, cy + 3.6)
            painter.drawPath(chev)
            right_bound = cx - 10.0
        if self._shortcut:
            sc_font = QFont(self.font())
            sc_font.setPixelSize(11)
            painter.setFont(sc_font)
            sc_w = QFontMetrics(sc_font).horizontalAdvance(self._shortcut)
            painter.setPen(self._theme.muted_foreground)
            painter.drawText(
                QRectF(right_bound - sc_w, 0.0, float(sc_w), float(self.height())),
                Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter,
                self._shortcut,
            )
            right_bound -= sc_w + 10.0

        text_left = 38.0
        text_width = max(0, int(right_bound - text_left))
        if text_width > 0:
            font = QFont(self.font())
            font.setPixelSize(12)
            painter.setFont(font)
            elided = QFontMetrics(font).elidedText(self._label, Qt.TextElideMode.ElideRight, text_width)
            painter.setPen(self._theme.foreground)
            painter.drawText(
                QRectF(text_left, 0.0, float(text_width), float(self.height())),
                Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter,
                elided,
            )


class MenuCard(QWidget):
    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._theme = LIGHT_THEME
        self.setMouseTracking(True)

        self.card_layout = QVBoxLayout(self)
        self.card_layout.setContentsMargins(0, 4, 0, 4)
        self.card_layout.setSpacing(0)

    def set_theme(self, theme: ThemeColors) -> None:
        self._theme = theme
        self.update()

    def paintEvent(self, event) -> None:
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        rect = QRectF(0.5, 0.5, self.width() - 1.0, self.height() - 1.0)
        painter.setPen(QPen(self._theme.tab_divider, 1.0))
        painter.setBrush(self._theme.toolbar_bg)
        painter.drawRoundedRect(rect, 10.0, 10.0)


class ZoomToolButton(QAbstractButton):
    def __init__(self, kind: str, tooltip: str, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._kind = kind
        self._theme = LIGHT_THEME
        self._hovered = False

        self.setFixedSize(26, 26)
        self.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.setMouseTracking(True)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setToolTip(tooltip)

    def set_theme(self, theme: ThemeColors) -> None:
        self._theme = theme
        self.update()

    def enterEvent(self, event: QEvent) -> None:
        self._hovered = True
        self.update()
        super().enterEvent(event)

    def leaveEvent(self, event: QEvent) -> None:
        self._hovered = False
        self.update()
        super().leaveEvent(event)

    def paintEvent(self, event) -> None:
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)

        if self.isDown():
            bg = self._theme.button_pressed
        elif self._hovered:
            bg = self._theme.button_hover
        else:
            bg = self._theme.tab_hover_bg

        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(bg)
        painter.drawEllipse(QRectF(1.0, 1.0, self.width() - 2.0, self.height() - 2.0))

        pen = QPen(self._theme.foreground, 1.5, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap, Qt.PenJoinStyle.RoundJoin)
        painter.setPen(pen)
        painter.setBrush(Qt.BrushStyle.NoBrush)

        cx = self.width() / 2.0
        cy = self.height() / 2.0
        if self._kind == "minus":
            painter.drawLine(QPointF(cx - 4.0, cy), QPointF(cx + 4.0, cy))
        elif self._kind == "plus":
            painter.drawLine(QPointF(cx - 4.0, cy), QPointF(cx + 4.0, cy))
            painter.drawLine(QPointF(cx, cy - 4.0), QPointF(cx, cy + 4.0))
        elif self._kind == "fullscreen":
            d = 4.6
            arm = 2.6
            for sx, sy in ((-1, -1), (1, -1), (1, 1), (-1, 1)):
                corner = QPainterPath()
                corner.moveTo(cx + sx * d, cy + sy * (d - arm))
                corner.lineTo(cx + sx * d, cy + sy * d)
                corner.lineTo(cx + sx * (d - arm), cy + sy * d)
                painter.drawPath(corner)


class ZoomPercentButton(QAbstractButton):
    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._theme = LIGHT_THEME
        self._percent = 100
        self._hovered = False

        self.setFixedSize(44, 26)
        self.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.setMouseTracking(True)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setToolTip("Reset zoom (Ctrl+0)")

    def set_theme(self, theme: ThemeColors) -> None:
        self._theme = theme
        self.update()

    def set_percent(self, percent: int) -> None:
        if self._percent != percent:
            self._percent = percent
            self.update()

    def enterEvent(self, event: QEvent) -> None:
        self._hovered = True
        self.update()
        super().enterEvent(event)

    def leaveEvent(self, event: QEvent) -> None:
        self._hovered = False
        self.update()
        super().leaveEvent(event)

    def paintEvent(self, event) -> None:
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        if self.isDown():
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(self._theme.button_pressed)
            painter.drawRoundedRect(QRectF(1.0, 1.0, self.width() - 2.0, self.height() - 2.0), 6.0, 6.0)
        elif self._hovered:
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(self._theme.button_hover)
            painter.drawRoundedRect(QRectF(1.0, 1.0, self.width() - 2.0, self.height() - 2.0), 6.0, 6.0)

        font = QFont(self.font())
        font.setPixelSize(12)
        painter.setFont(font)
        painter.setPen(self._theme.foreground)
        painter.drawText(self.rect(), Qt.AlignmentFlag.AlignCenter, f"{self._percent}%")


class MenuZoomCard(QWidget):
    zoom_out_requested = pyqtSignal()
    zoom_in_requested = pyqtSignal()
    zoom_reset_requested = pyqtSignal()
    fullscreen_requested = pyqtSignal()

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._theme = LIGHT_THEME

        self.setFixedHeight(46)
        self.setMouseTracking(True)

        layout = QHBoxLayout(self)
        layout.setContentsMargins(38, 0, 10, 0)
        layout.setSpacing(6)

        self._label = QLabel("Zoom", self)
        label_font = QFont(self._label.font())
        label_font.setPixelSize(12)
        self._label.setFont(label_font)

        self._minus_btn = ZoomToolButton("minus", "Zoom out (Ctrl+-)", self)
        self._minus_btn.clicked.connect(self.zoom_out_requested.emit)

        self._percent_btn = ZoomPercentButton(self)
        self._percent_btn.clicked.connect(self.zoom_reset_requested.emit)

        self._plus_btn = ZoomToolButton("plus", "Zoom in (Ctrl++)", self)
        self._plus_btn.clicked.connect(self.zoom_in_requested.emit)

        self._sep = QWidget(self)
        self._sep.setFixedSize(1, 18)

        self._fullscreen_btn = ZoomToolButton("fullscreen", "Toggle fullscreen (F11)", self)
        self._fullscreen_btn.clicked.connect(self.fullscreen_requested.emit)

        layout.addWidget(self._label, 1, Qt.AlignmentFlag.AlignVCenter)
        layout.addWidget(self._minus_btn, 0, Qt.AlignmentFlag.AlignVCenter)
        layout.addWidget(self._percent_btn, 0, Qt.AlignmentFlag.AlignVCenter)
        layout.addWidget(self._plus_btn, 0, Qt.AlignmentFlag.AlignVCenter)
        layout.addWidget(self._sep, 0, Qt.AlignmentFlag.AlignVCenter)
        layout.addWidget(self._fullscreen_btn, 0, Qt.AlignmentFlag.AlignVCenter)

    def set_zoom_percent(self, percent: int) -> None:
        self._percent_btn.set_percent(percent)

    def set_theme(self, theme: ThemeColors) -> None:
        self._theme = theme
        self._label.setStyleSheet(f"color: {theme.foreground.name()}; background: transparent;")
        self._sep.setStyleSheet(f"background-color: {theme.tab_separator.name()};")
        self._minus_btn.set_theme(theme)
        self._percent_btn.set_theme(theme)
        self._plus_btn.set_theme(theme)
        self._fullscreen_btn.set_theme(theme)
        self.update()

    def paintEvent(self, event) -> None:
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)

        rect = QRectF(0.5, 0.5, self.width() - 1.0, self.height() - 1.0)
        painter.setPen(QPen(self._theme.tab_divider, 1.0))
        painter.setBrush(self._theme.toolbar_bg)
        painter.drawRoundedRect(rect, 10.0, 10.0)

        _draw_menu_icon(painter, "zoom", 20.0, self.height() / 2.0, self._theme.foreground)


class DefaultBrowserButton(QAbstractButton):
    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._theme = LIGHT_THEME
        self._hovered = False

        self.setFixedHeight(38)
        self.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.setMouseTracking(True)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setToolTip("Set Ember Browser as your system default web browser")

    def set_theme(self, theme: ThemeColors) -> None:
        self._theme = theme
        self.update()

    def enterEvent(self, event: QEvent) -> None:
        self._hovered = True
        self.update()
        super().enterEvent(event)

    def leaveEvent(self, event: QEvent) -> None:
        self._hovered = False
        self.update()
        super().leaveEvent(event)

    def paintEvent(self, event) -> None:
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)

        bg = QColor(self._theme.accent)
        if self.isDown():
            bg.setAlpha(72)
        elif self._hovered:
            bg.setAlpha(52)
        else:
            bg.setAlpha(30)

        border = QColor(self._theme.accent)
        border.setAlpha(150 if self._hovered else 110)

        rect = QRectF(0.5, 0.5, self.width() - 1.0, self.height() - 1.0)
        painter.setPen(QPen(border, 1.0))
        painter.setBrush(bg)
        painter.drawRoundedRect(rect, 10.0, 10.0)

        font = QFont(self.font())
        font.setPixelSize(12)
        font.setWeight(QFont.Weight.DemiBold)
        painter.setFont(font)

        label = "Set as default browser?"
        text_w = QFontMetrics(font).horizontalAdvance(label)
        icon_d = 12.0
        gap = 8.0
        total_w = icon_d + gap + text_w
        start_x = (self.width() - total_w) / 2.0
        cy = self.height() / 2.0

        _draw_globe_icon(painter, QPointF(start_x + icon_d / 2.0, cy), self._theme.accent, radius=6.0)

        painter.setPen(self._theme.foreground)
        painter.drawText(
            QRectF(start_x + icon_d + gap, 0.0, float(text_w + 2), float(self.height())),
            Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter,
            label,
        )


class MenuSidebar(QWidget):
    set_default_browser_requested = pyqtSignal()
    new_tab_requested = pyqtSignal()
    new_window_requested = pyqtSignal()
    incognito_requested = pyqtSignal()
    history_requested = pyqtSignal()
    downloads_requested = pyqtSignal()
    favourites_requested = pyqtSignal()
    passwords_requested = pyqtSignal()
    privacy_requested = pyqtSignal()
    themes_requested = pyqtSignal()
    search_engine_requested = pyqtSignal()
    clear_data_requested = pyqtSignal()
    zoom_out_requested = pyqtSignal()
    zoom_in_requested = pyqtSignal()
    zoom_reset_requested = pyqtSignal()
    fullscreen_requested = pyqtSignal()
    print_requested = pyqtSignal()
    save_page_requested = pyqtSignal()
    view_source_requested = pyqtSignal()
    find_in_page_requested = pyqtSignal()
    split_view_requested = pyqtSignal()
    devtools_requested = pyqtSignal()
    reload_requested = pyqtSignal()
    quit_requested = pyqtSignal()
    close_requested = pyqtSignal()

    def __init__(self, corner_radius: int = 10, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._corner_radius = corner_radius
        self._theme = LIGHT_THEME
        self._section_labels: list[QLabel] = []
        self._cards: list[MenuCard] = []
        self._rows: list[MenuRowButton] = []
        self._tiles: list[MenuQuickTile] = []

        self.setFixedWidth(300)
        self.setMouseTracking(True)

        root_layout = QVBoxLayout(self)
        root_layout.setContentsMargins(1, 1, 1, 1)
        root_layout.setSpacing(0)

        header = QWidget(self)
        header.setFixedHeight(44)
        header.setMouseTracking(True)
        header_layout = QHBoxLayout(header)
        header_layout.setContentsMargins(14, 0, 10, 0)
        header_layout.setSpacing(8)

        self._title_label = QLabel("Menu", header)
        title_font = QFont(self._title_label.font())
        title_font.setPixelSize(14)
        title_font.setWeight(QFont.Weight.DemiBold)
        self._title_label.setFont(title_font)

        self._close_button = SidebarCloseButton("Close menu", header)
        self._close_button.clicked.connect(self.close_requested.emit)

        header_layout.addWidget(self._title_label, 1, Qt.AlignmentFlag.AlignVCenter)
        header_layout.addWidget(self._close_button, 0, Qt.AlignmentFlag.AlignVCenter)

        self._header_divider = QWidget(self)
        self._header_divider.setFixedHeight(1)

        self._scroll_area = QScrollArea(self)
        self._scroll_area.setWidgetResizable(True)
        self._scroll_area.setFrameShape(QFrame.Shape.NoFrame)
        self._scroll_area.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self._scroll_area.setMouseTracking(True)

        self._body = QWidget(self._scroll_area)
        self._body.setMouseTracking(True)
        body_layout = QVBoxLayout(self._body)
        body_layout.setContentsMargins(10, 10, 10, 12)
        body_layout.setSpacing(10)

        # Quick action tiles (New tab, New window, Incognito)
        tiles_layout = QHBoxLayout()
        tiles_layout.setContentsMargins(0, 0, 0, 0)
        tiles_layout.setSpacing(8)

        new_tab_tile = MenuQuickTile("new_tab", "New tab", self._body)
        new_tab_tile.clicked.connect(self.new_tab_requested.emit)
        new_win_tile = MenuQuickTile("new_window", "New window", self._body)
        new_win_tile.clicked.connect(self.new_window_requested.emit)
        incognito_tile = MenuQuickTile("incognito", "Incognito", self._body)
        incognito_tile.clicked.connect(self.incognito_requested.emit)

        for tile in (new_tab_tile, new_win_tile, incognito_tile):
            self._tiles.append(tile)
            tiles_layout.addWidget(tile, 1)

        body_layout.addLayout(tiles_layout)

        self._default_browser_button = DefaultBrowserButton(self._body)
        self._default_browser_button.clicked.connect(self.set_default_browser_requested.emit)
        self._default_browser_button.setVisible(False)
        body_layout.addWidget(self._default_browser_button)

        # Section: Your Ember
        body_layout.addWidget(self._make_section_label("Your Ember"))

        ember_card = MenuCard(self._body)
        self._cards.append(ember_card)
        self._add_card_row(ember_card, "history", "History", shortcut="Ctrl+H", chevron=True, signal=self.history_requested)
        self._add_card_row(ember_card, "downloads", "Downloads", shortcut="Ctrl+J", signal=self.downloads_requested)
        self._add_card_row(ember_card, "favourites", "Favourites", chevron=True, signal=self.favourites_requested)
        self._add_card_row(ember_card, "key", "Passwords", chevron=True, signal=self.passwords_requested)
        self._privacy_row = self._add_card_row(
            ember_card,
            "shield",
            "Tracker blocking",
            shortcut="On",
            chevron=True,
            signal=self.privacy_requested,
        )
        self._themes_row = self._add_card_row(
            ember_card,
            "palette",
            "Themes",
            shortcut="Default",
            chevron=True,
            signal=self.themes_requested,
        )
        self._search_engine_row = self._add_card_row(
            ember_card,
            "zoom",
            "Search engine",
            shortcut="Google",
            chevron=True,
            signal=self.search_engine_requested,
        )
        self._add_card_row(ember_card, "trash", "Delete browsing data", shortcut="Ctrl+Shift+Del", signal=self.clear_data_requested)
        body_layout.addWidget(ember_card)

        # Section: Tools and actions
        body_layout.addWidget(self._make_section_label("Tools and actions"))

        self.zoom_card = MenuZoomCard(self._body)
        self.zoom_card.zoom_out_requested.connect(self.zoom_out_requested.emit)
        self.zoom_card.zoom_in_requested.connect(self.zoom_in_requested.emit)
        self.zoom_card.zoom_reset_requested.connect(self.zoom_reset_requested.emit)
        self.zoom_card.fullscreen_requested.connect(self.fullscreen_requested.emit)
        body_layout.addWidget(self.zoom_card)

        tools_card = MenuCard(self._body)
        self._cards.append(tools_card)
        self._add_card_row(tools_card, "zoom", "Find in page", shortcut="Ctrl+F", signal=self.find_in_page_requested)
        self._add_card_row(tools_card, "new_window", "Split view", shortcut="Ctrl+Shift+L", signal=self.split_view_requested)
        self._add_card_row(tools_card, "print", "Print", shortcut="Ctrl+P", signal=self.print_requested)
        self._add_card_row(tools_card, "save", "Save page", shortcut="Ctrl+S", signal=self.save_page_requested)
        self._add_card_row(tools_card, "source", "View page source", shortcut="Ctrl+U", signal=self.view_source_requested)
        self._add_card_row(tools_card, "source", "Developer tools", shortcut="F12", signal=self.devtools_requested)
        self._add_card_row(tools_card, "refresh", "Reload page", shortcut="Ctrl+R", signal=self.reload_requested)
        self._add_card_row(tools_card, "exit", "Exit", shortcut="Ctrl+Q", signal=self.quit_requested)
        body_layout.addWidget(tools_card)

        body_layout.addStretch(1)
        self._scroll_area.setWidget(self._body)

        root_layout.addWidget(header)
        root_layout.addWidget(self._header_divider)
        root_layout.addWidget(self._scroll_area, 1)

    def _make_section_label(self, text: str) -> QLabel:
        label = QLabel(text, self._body)
        font = QFont(label.font())
        font.setPixelSize(13)
        font.setWeight(QFont.Weight.DemiBold)
        label.setFont(font)
        label.setContentsMargins(4, 4, 0, 0)
        self._section_labels.append(label)
        return label

    def _add_card_row(
        self,
        card: MenuCard,
        icon_kind: str,
        label: str,
        shortcut: str = "",
        chevron: bool = False,
        signal=None,
    ) -> MenuRowButton:
        row = MenuRowButton(icon_kind, label, shortcut=shortcut, chevron=chevron, parent=card)
        if signal is not None:
            row.clicked.connect(signal.emit)
        self._rows.append(row)
        card.card_layout.addWidget(row)
        return row

    def set_zoom_percent(self, percent: int) -> None:
        self.zoom_card.set_zoom_percent(percent)

    def set_tracker_blocking_status(self, enabled: bool) -> None:
        self._privacy_row.set_shortcut("On" if enabled else "Off")

    def set_theme_name(self, name: str) -> None:
        self._themes_row.set_shortcut(name)

    def set_search_engine_name(self, name: str) -> None:
        self._search_engine_row.set_shortcut(name)

    def set_is_default_browser(self, is_default: bool) -> None:
        self._default_browser_button.setVisible(not is_default)

    def set_theme(self, theme: ThemeColors) -> None:
        self._theme = theme
        self._title_label.setStyleSheet(f"color: {theme.foreground.name()}; background: transparent;")
        self._close_button.set_theme(theme)
        self._header_divider.setStyleSheet(f"background-color: {theme.tab_divider.name()};")
        self._default_browser_button.set_theme(theme)
        for label in self._section_labels:
            label.setStyleSheet(f"color: {theme.foreground.name()}; background: transparent;")
        for tile in self._tiles:
            tile.set_theme(theme)
        for card in self._cards:
            card.set_theme(theme)
        for row in self._rows:
            row.set_theme(theme)
        self.zoom_card.set_theme(theme)

        self._scroll_area.viewport().setStyleSheet("background: transparent;")
        self._body.setStyleSheet("background: transparent;")
        handle_color = theme.tab_separator.name()
        self._scroll_area.setStyleSheet(
            f"""
            QScrollArea {{
                background: transparent;
                border: none;
            }}
            QScrollBar:vertical {{
                background: transparent;
                width: 8px;
                margin: 4px 2px 4px 0px;
            }}
            QScrollBar::handle:vertical {{
                background: {handle_color};
                border-radius: 3px;
                min-height: 24px;
            }}
            QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical {{
                height: 0px;
            }}
            """
        )
        self.update()

    def paintEvent(self, event) -> None:
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)

        rect = QRectF(0.5, 0.5, self.width() - 1.0, self.height() - 1.0)
        radius = float(self._corner_radius)
        painter.setPen(QPen(self._theme.tab_divider, 1.0))
        painter.setBrush(self._theme.background)
        painter.drawRoundedRect(rect, radius, radius)


class MiniIconButton(QAbstractButton):
    def __init__(self, kind: str, tooltip: str = "", parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._kind = kind
        self._theme = LIGHT_THEME
        self._hovered = False
        self._restore_kind = kind
        self._restore_tooltip = tooltip

        self._flash_timer = QTimer(self)
        self._flash_timer.setSingleShot(True)
        self._flash_timer.timeout.connect(self._restore_after_flash)

        self.setFixedSize(24, 24)
        self.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.setMouseTracking(True)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setToolTip(tooltip)

    def set_kind(self, kind: str, tooltip: str | None = None) -> None:
        self._kind = kind
        if tooltip is not None:
            self.setToolTip(tooltip)
        self.update()

    def flash_copied(self, original_tooltip: str) -> None:
        self._restore_kind = "copy"
        self._restore_tooltip = original_tooltip
        self.set_kind("check", "Copied")
        self._flash_timer.start(1200)

    def _restore_after_flash(self) -> None:
        self.set_kind(self._restore_kind, self._restore_tooltip)

    def set_theme(self, theme: ThemeColors) -> None:
        self._theme = theme
        self.update()

    def enterEvent(self, event: QEvent) -> None:
        self._hovered = True
        self.update()
        super().enterEvent(event)

    def leaveEvent(self, event: QEvent) -> None:
        self._hovered = False
        self.update()
        super().leaveEvent(event)

    def paintEvent(self, event) -> None:
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)

        if self.isDown():
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(self._theme.button_pressed)
            painter.drawEllipse(QRectF(1.0, 1.0, self.width() - 2.0, self.height() - 2.0))
        elif self._hovered:
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(self._theme.button_hover)
            painter.drawEllipse(QRectF(1.0, 1.0, self.width() - 2.0, self.height() - 2.0))

        fg = self._theme.accent if self._kind == "check" else (
            self._theme.foreground if self._hovered else self._theme.muted_foreground
        )
        pen = QPen(fg, 1.35, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap, Qt.PenJoinStyle.RoundJoin)
        painter.setPen(pen)
        painter.setBrush(Qt.BrushStyle.NoBrush)

        cx = self.width() / 2.0
        cy = self.height() / 2.0

        if self._kind == "eye":
            eye = QPainterPath()
            eye.moveTo(cx - 5.5, cy)
            eye.quadTo(cx, cy - 4.4, cx + 5.5, cy)
            eye.quadTo(cx, cy + 4.4, cx - 5.5, cy)
            painter.drawPath(eye)
            painter.drawEllipse(QPointF(cx, cy), 1.6, 1.6)
        elif self._kind == "eye_off":
            eye = QPainterPath()
            eye.moveTo(cx - 5.5, cy)
            eye.quadTo(cx, cy - 4.4, cx + 5.5, cy)
            eye.quadTo(cx, cy + 4.4, cx - 5.5, cy)
            painter.drawPath(eye)
            painter.drawLine(QPointF(cx - 4.5, cy + 4.5), QPointF(cx + 4.5, cy - 4.5))
        elif self._kind == "copy":
            painter.drawRoundedRect(QRectF(cx - 2.2, cy - 4.6, 6.4, 7.2), 1.2, 1.2)
            back = QPainterPath()
            back.moveTo(cx - 2.2, cy - 2.4)
            back.lineTo(cx - 4.2, cy - 2.4)
            back.lineTo(cx - 4.2, cy + 4.8)
            back.lineTo(cx + 2.0, cy + 4.8)
            back.lineTo(cx + 2.0, cy + 2.6)
            painter.drawPath(back)
        elif self._kind == "check":
            path = QPainterPath()
            path.moveTo(cx - 4.2, cy + 0.2)
            path.lineTo(cx - 1.2, cy + 3.2)
            path.lineTo(cx + 4.5, cy - 3.0)
            painter.drawPath(path)
        elif self._kind == "close":
            d = 3.3
            painter.drawLine(QPointF(cx - d, cy - d), QPointF(cx + d, cy + d))
            painter.drawLine(QPointF(cx + d, cy - d), QPointF(cx - d, cy + d))


class SavePasswordDialog(QDialog):
    def __init__(
        self,
        site: str,
        username: str,
        password: str,
        is_update: bool,
        theme: ThemeColors,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self._theme = theme
        self._password_visible = False

        self.setModal(True)
        self.setWindowFlags(Qt.WindowType.Dialog | Qt.WindowType.FramelessWindowHint)
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
        self.setFixedWidth(360)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(20, 20, 20, 18)
        layout.setSpacing(10)

        title = QLabel("Update saved password?" if is_update else "Save password?", self)
        title_font = QFont(title.font())
        title_font.setPixelSize(15)
        title_font.setWeight(QFont.Weight.DemiBold)
        title.setFont(title_font)
        title.setStyleSheet(f"color: {theme.foreground.name()}; background: transparent;")

        site_label = QLabel(site, self)
        site_font = QFont(site_label.font())
        site_font.setPixelSize(12)
        site_label.setFont(site_font)
        site_label.setStyleSheet(f"color: {theme.muted_foreground.name()}; background: transparent;")

        field_style = (
            f"QLineEdit {{"
            f"  background-color: {theme.toolbar_bg.name()};"
            f"  color: {theme.foreground.name()};"
            f"  border: 1px solid {theme.tab_separator.name()};"
            f"  border-radius: 8px;"
            f"  padding: 7px 10px;"
            f"  font-size: 12px;"
            f"}}"
            f"QLineEdit:focus {{"
            f"  border: 1px solid {theme.accent.name()};"
            f"}}"
        )

        user_caption = QLabel("Email, phone, or username", self)
        user_caption.setStyleSheet(f"color: {theme.muted_foreground.name()}; font-size: 11px; background: transparent;")

        self.username_edit = QLineEdit(username, self)
        self.username_edit.setPlaceholderText("Email, phone, or username")
        self.username_edit.setStyleSheet(field_style)

        pw_caption = QLabel("Password", self)
        pw_caption.setStyleSheet(f"color: {theme.muted_foreground.name()}; font-size: 11px; background: transparent;")

        pw_row = QHBoxLayout()
        pw_row.setContentsMargins(0, 0, 0, 0)
        pw_row.setSpacing(6)

        self.password_edit = QLineEdit(password, self)
        self.password_edit.setEchoMode(QLineEdit.EchoMode.Password)
        self.password_edit.setStyleSheet(field_style)

        self._eye_btn = MiniIconButton("eye", "Show password", self)
        self._eye_btn.set_theme(theme)
        self._eye_btn.clicked.connect(self._toggle_password_visibility)

        pw_row.addWidget(self.password_edit, 1)
        pw_row.addWidget(self._eye_btn, 0, Qt.AlignmentFlag.AlignVCenter)

        buttons_layout = QHBoxLayout()
        buttons_layout.setContentsMargins(0, 8, 0, 0)
        buttons_layout.setSpacing(8)
        buttons_layout.addStretch(1)

        cancel_btn = QPushButton("Not now", self)
        cancel_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        cancel_btn.setAutoDefault(False)
        cancel_btn.setStyleSheet(
            f"""
            QPushButton {{
                background-color: {theme.toolbar_bg.name()};
                color: {theme.foreground.name()};
                border: 1px solid {theme.tab_separator.name()};
                border-radius: 8px;
                padding: 7px 16px;
                font-size: 12px;
                font-weight: 500;
            }}
            QPushButton:hover {{
                background-color: {theme.search_hover_bg.name()};
            }}
            QPushButton:pressed {{
                background-color: {theme.tab_divider.name()};
            }}
            """
        )
        cancel_btn.clicked.connect(self.reject)

        save_btn = QPushButton("Update" if is_update else "Save", self)
        save_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        save_btn.setDefault(True)
        save_btn.setAutoDefault(True)
        save_btn.setStyleSheet(
            f"""
            QPushButton {{
                background-color: {theme.accent.name()};
                color: #ffffff;
                border: none;
                border-radius: 8px;
                padding: 7px 18px;
                font-size: 12px;
                font-weight: 600;
            }}
            QPushButton:hover {{
                background-color: {theme.accent.darker(110).name()};
            }}
            QPushButton:pressed {{
                background-color: {theme.accent.darker(125).name()};
            }}
            """
        )
        save_btn.clicked.connect(self.accept)

        buttons_layout.addWidget(cancel_btn)
        buttons_layout.addWidget(save_btn)

        layout.addWidget(title)
        layout.addWidget(site_label)
        layout.addWidget(user_caption)
        layout.addWidget(self.username_edit)
        layout.addWidget(pw_caption)
        layout.addLayout(pw_row)
        layout.addLayout(buttons_layout)

        save_btn.setFocus()

    def _toggle_password_visibility(self) -> None:
        self._password_visible = not self._password_visible
        if self._password_visible:
            self.password_edit.setEchoMode(QLineEdit.EchoMode.Normal)
            self._eye_btn.set_kind("eye_off", "Hide password")
        else:
            self.password_edit.setEchoMode(QLineEdit.EchoMode.Password)
            self._eye_btn.set_kind("eye", "Show password")

    def credentials(self) -> tuple[str, str]:
        return self.username_edit.text().strip(), self.password_edit.text()

    def paintEvent(self, event) -> None:
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        rect = QRectF(0.5, 0.5, self.width() - 1.0, self.height() - 1.0)
        painter.setPen(QPen(self._theme.border, 1.0))
        painter.setBrush(self._theme.background)
        painter.drawRoundedRect(rect, 15.0, 15.0)


class _SiteFaviconWidget(QWidget):
    def __init__(self, icon: QIcon | None, theme: ThemeColors, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._icon = icon
        self._theme = theme
        self.setFixedSize(18, 18)

    def set_theme(self, theme: ThemeColors) -> None:
        self._theme = theme
        self.update()

    def paintEvent(self, event) -> None:
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        if self._icon is not None and not self._icon.isNull():
            painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform, True)
            self._icon.paint(painter, QRect(1, 1, 16, 16), Qt.AlignmentFlag.AlignCenter)
        else:
            _draw_globe_icon(painter, QPointF(9.0, 9.0), self._theme.muted_foreground, radius=6.0)


class PasswordRowWidget(QWidget):
    open_requested = pyqtSignal(str)
    remove_requested = pyqtSignal(str)

    def __init__(self, entry: PasswordEntry, theme: ThemeColors, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._entry = entry
        self._icon = _base64_to_icon(entry.icon_data)
        self._theme = theme
        self._revealed = False

        self.setMouseTracking(True)

        root = QVBoxLayout(self)
        root.setContentsMargins(10, 8, 8, 8)
        root.setSpacing(4)

        # Header row: favicon + site domain + delete button
        top_row = QHBoxLayout()
        top_row.setContentsMargins(0, 0, 0, 0)
        top_row.setSpacing(8)

        self._icon_holder = _SiteFaviconWidget(self._icon, theme, self)

        self._site_label = QLabel(entry.site, self)
        self._site_label.setCursor(Qt.CursorShape.PointingHandCursor)
        self._site_label.setToolTip(entry.url)
        site_font = QFont(self._site_label.font())
        site_font.setPixelSize(13)
        site_font.setWeight(QFont.Weight.DemiBold)
        self._site_label.setFont(site_font)
        self._site_label.installEventFilter(self)

        self._delete_btn = MiniIconButton("close", "Delete saved password", self)
        self._delete_btn.clicked.connect(lambda: self.remove_requested.emit(self._entry.id))

        top_row.addWidget(self._icon_holder, 0, Qt.AlignmentFlag.AlignVCenter)
        top_row.addWidget(self._site_label, 1, Qt.AlignmentFlag.AlignVCenter)
        top_row.addWidget(self._delete_btn, 0, Qt.AlignmentFlag.AlignVCenter)

        # Username / Email / Phone row
        user_row = QHBoxLayout()
        user_row.setContentsMargins(26, 0, 0, 0)
        user_row.setSpacing(4)

        user_display = entry.username or "(no username)"
        self._user_label = QLabel(user_display, self)
        self._user_label.setToolTip(entry.username)
        user_font = QFont(self._user_label.font())
        user_font.setPixelSize(12)
        self._user_label.setFont(user_font)

        self._copy_user_btn = MiniIconButton("copy", "Copy username", self)
        self._copy_user_btn.setVisible(bool(entry.username))
        self._copy_user_btn.clicked.connect(lambda: self._copy_value(entry.username, self._copy_user_btn, "Copy username"))

        user_row.addWidget(self._user_label, 1, Qt.AlignmentFlag.AlignVCenter)
        user_row.addWidget(self._copy_user_btn, 0, Qt.AlignmentFlag.AlignVCenter)

        # Password row
        pw_row = QHBoxLayout()
        pw_row.setContentsMargins(26, 0, 0, 0)
        pw_row.setSpacing(4)

        self._pw_label = QLabel(self._masked_password(), self)
        pw_font = QFont(self._pw_label.font())
        pw_font.setPixelSize(12)
        self._pw_label.setFont(pw_font)

        self._eye_btn = MiniIconButton("eye", "Show password", self)
        self._eye_btn.clicked.connect(self._toggle_reveal)

        self._copy_pw_btn = MiniIconButton("copy", "Copy password", self)
        self._copy_pw_btn.clicked.connect(lambda: self._copy_value(entry.password, self._copy_pw_btn, "Copy password"))

        pw_row.addWidget(self._pw_label, 1, Qt.AlignmentFlag.AlignVCenter)
        pw_row.addWidget(self._eye_btn, 0, Qt.AlignmentFlag.AlignVCenter)
        pw_row.addWidget(self._copy_pw_btn, 0, Qt.AlignmentFlag.AlignVCenter)

        root.addLayout(top_row)
        root.addLayout(user_row)
        root.addLayout(pw_row)

        self.set_theme(theme)

    def _masked_password(self) -> str:
        return "•" * max(8, min(14, len(self._entry.password)))

    def eventFilter(self, watched: QObject, event: QEvent) -> bool:
        if watched is self._site_label and event.type() == QEvent.Type.MouseButtonPress and isinstance(event, QMouseEvent):
            if event.button() == Qt.MouseButton.LeftButton:
                self.open_requested.emit(self._entry.url)
                return True
        return super().eventFilter(watched, event)

    def _toggle_reveal(self) -> None:
        self._revealed = not self._revealed
        if self._revealed:
            self._pw_label.setText(self._entry.password)
            self._eye_btn.set_kind("eye_off", "Hide password")
        else:
            self._pw_label.setText(self._masked_password())
            self._eye_btn.set_kind("eye", "Show password")

    def _copy_value(self, value: str, button: MiniIconButton, original_tooltip: str) -> None:
        clipboard = QApplication.clipboard()
        if clipboard is not None:
            clipboard.setText(value)
        button.flash_copied(original_tooltip)

    def set_theme(self, theme: ThemeColors) -> None:
        self._theme = theme
        self._site_label.setStyleSheet(f"color: {theme.foreground.name()}; background: transparent;")
        user_color = theme.foreground.name() if self._entry.username else theme.muted_foreground.name()
        self._user_label.setStyleSheet(f"color: {user_color}; background: transparent;")
        self._pw_label.setStyleSheet(f"color: {theme.muted_foreground.name()}; background: transparent;")
        self._delete_btn.set_theme(theme)
        self._copy_user_btn.set_theme(theme)
        self._eye_btn.set_theme(theme)
        self._copy_pw_btn.set_theme(theme)
        self._icon_holder.set_theme(theme)
        self.update()

    def paintEvent(self, event) -> None:
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        rect = QRectF(0.5, 0.5, self.width() - 1.0, self.height() - 1.0)
        painter.setPen(QPen(self._theme.tab_divider, 1.0))
        painter.setBrush(self._theme.toolbar_bg)
        painter.drawRoundedRect(rect, 10.0, 10.0)


class PasswordsSidebar(QWidget):
    open_requested = pyqtSignal(str)
    close_requested = pyqtSignal()

    def __init__(self, store: PasswordsStore, corner_radius: int = 10, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._store = store
        self._corner_radius = corner_radius
        self._theme = LIGHT_THEME
        self._dirty = True

        self.setFixedWidth(280)
        self.setMouseTracking(True)

        root_layout = QVBoxLayout(self)
        root_layout.setContentsMargins(1, 1, 1, 1)
        root_layout.setSpacing(0)

        header = QWidget(self)
        header.setFixedHeight(44)
        header.setMouseTracking(True)
        header_layout = QHBoxLayout(header)
        header_layout.setContentsMargins(14, 0, 10, 0)
        header_layout.setSpacing(8)

        self._title_label = QLabel("Passwords", header)
        title_font = QFont(self._title_label.font())
        title_font.setPixelSize(14)
        title_font.setWeight(QFont.Weight.DemiBold)
        self._title_label.setFont(title_font)

        self._close_button = SidebarCloseButton("Close passwords", header)
        self._close_button.clicked.connect(self.close_requested.emit)

        header_layout.addWidget(self._title_label, 1, Qt.AlignmentFlag.AlignVCenter)
        header_layout.addWidget(self._close_button, 0, Qt.AlignmentFlag.AlignVCenter)

        self._header_divider = QWidget(self)
        self._header_divider.setFixedHeight(1)

        self._scroll_area = QScrollArea(self)
        self._scroll_area.setWidgetResizable(True)
        self._scroll_area.setFrameShape(QFrame.Shape.NoFrame)
        self._scroll_area.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self._scroll_area.setMouseTracking(True)

        self._list_container = QWidget(self._scroll_area)
        self._list_container.setMouseTracking(True)
        self._list_layout = QVBoxLayout(self._list_container)
        self._list_layout.setContentsMargins(8, 8, 8, 8)
        self._list_layout.setSpacing(8)
        self._scroll_area.setWidget(self._list_container)

        self._filter_wrap = QWidget(self)
        filter_layout = QVBoxLayout(self._filter_wrap)
        filter_layout.setContentsMargins(8, 8, 8, 2)
        filter_layout.setSpacing(0)
        self._filter_bar = SidebarFilterBar("Filter passwords...", self._filter_wrap)
        self._filter_bar.text_changed.connect(self._on_filter_changed)
        filter_layout.addWidget(self._filter_bar)

        root_layout.addWidget(header)
        root_layout.addWidget(self._header_divider)
        root_layout.addWidget(self._filter_wrap)
        root_layout.addWidget(self._scroll_area, 1)

        self._store.changed.connect(self._mark_dirty_or_refresh)

    def _on_filter_changed(self, _text: str) -> None:
        self._mark_dirty_or_refresh()

    def _mark_dirty_or_refresh(self) -> None:
        if self.isVisible():
            self._dirty = False
            self.refresh()
        else:
            self._dirty = True

    def showEvent(self, event) -> None:
        super().showEvent(event)
        if self._dirty:
            self._dirty = False
            self.refresh()

    def set_theme(self, theme: ThemeColors) -> None:
        self._theme = theme
        self._title_label.setStyleSheet(f"color: {theme.foreground.name()}; background: transparent;")
        self._close_button.set_theme(theme)
        self._header_divider.setStyleSheet(f"background-color: {theme.tab_divider.name()};")
        self._filter_wrap.setStyleSheet("background: transparent;")
        self._filter_bar.set_theme(theme)
        self._scroll_area.viewport().setStyleSheet("background: transparent;")
        self._list_container.setStyleSheet("background: transparent;")
        handle_color = theme.tab_separator.name()
        self._scroll_area.setStyleSheet(
            f"""
            QScrollArea {{
                background: transparent;
                border: none;
            }}
            QScrollBar:vertical {{
                background: transparent;
                width: 8px;
                margin: 4px 2px 4px 0px;
            }}
            QScrollBar::handle:vertical {{
                background: {handle_color};
                border-radius: 3px;
                min-height: 24px;
            }}
            QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical {{
                height: 0px;
            }}
            """
        )
        self._mark_dirty_or_refresh()
        self.update()

    def refresh(self) -> None:
        self._dirty = False
        while self._list_layout.count():
            item = self._list_layout.takeAt(0)
            widget = item.widget()
            if widget is not None:
                widget.deleteLater()

        entries = self._store.entries()
        q = self._filter_bar.text().lower()
        if q:
            entries = [
                e for e in entries
                if q in e.site.lower() or q in e.username.lower() or q in e.url.lower()
            ]
        if not entries:
            empty_label = QLabel(
                "No matching passwords."
                if q
                else "No saved passwords yet.\nSign in on a website to save your login details here.",
                self._list_container,
            )
            empty_label.setWordWrap(True)
            empty_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
            empty_label.setStyleSheet(
                f"color: {self._theme.muted_foreground.name()}; font-size: 12px; padding: 24px 12px; background: transparent;"
            )
            self._list_layout.addStretch(1)
            self._list_layout.addWidget(empty_label)
            self._list_layout.addStretch(2)
            return

        for entry in entries:
            row = PasswordRowWidget(entry, self._theme, self._list_container)
            row.open_requested.connect(self.open_requested.emit)
            row.remove_requested.connect(self._store.remove)
            self._list_layout.addWidget(row)
        self._list_layout.addStretch(1)

    def paintEvent(self, event) -> None:
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)

        rect = QRectF(0.5, 0.5, self.width() - 1.0, self.height() - 1.0)
        radius = float(self._corner_radius)
        painter.setPen(QPen(self._theme.tab_divider, 1.0))
        painter.setBrush(self._theme.background)
        painter.drawRoundedRect(rect, radius, radius)


class ToggleSwitch(QAbstractButton):
    def __init__(self, checked: bool = True, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._theme = LIGHT_THEME
        self.setCheckable(True)
        self.setChecked(checked)
        self.setFixedSize(38, 22)
        self.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.setCursor(Qt.CursorShape.PointingHandCursor)

    def set_theme(self, theme: ThemeColors) -> None:
        self._theme = theme
        self.update()

    def sizeHint(self) -> QSize:
        return QSize(38, 22)

    def paintEvent(self, event) -> None:
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)

        if not self.isEnabled():
            track = self._theme.tab_divider
        elif self.isChecked():
            track = self._theme.accent
        else:
            track = self._theme.tab_separator

        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(track)
        painter.drawRoundedRect(QRectF(0.0, 0.0, self.width(), self.height()), 11.0, 11.0)

        knob_d = 16.0
        knob_x = (self.width() - knob_d - 3.0) if self.isChecked() else 3.0
        painter.setBrush(QColor("#ffffff"))
        painter.drawEllipse(QRectF(knob_x, 3.0, knob_d, knob_d))


class PrivacySidebar(QWidget):
    global_toggled = pyqtSignal(bool)
    site_toggled = pyqtSignal(str, bool)  # host, protect_site
    close_requested = pyqtSignal()

    def __init__(self, blocker: TrackerBlocker, corner_radius: int = 10, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._blocker = blocker
        self._corner_radius = corner_radius
        self._theme = LIGHT_THEME
        self._current_host = ""
        self._current_blocked: dict[tuple[str, str], int] = {}

        self.setFixedWidth(280)
        self.setMouseTracking(True)

        root_layout = QVBoxLayout(self)
        root_layout.setContentsMargins(1, 1, 1, 1)
        root_layout.setSpacing(0)

        header = QWidget(self)
        header.setFixedHeight(44)
        header.setMouseTracking(True)
        header_layout = QHBoxLayout(header)
        header_layout.setContentsMargins(14, 0, 10, 0)
        header_layout.setSpacing(8)

        self._title_label = QLabel("Tracker Blocking", header)
        title_font = QFont(self._title_label.font())
        title_font.setPixelSize(14)
        title_font.setWeight(QFont.Weight.DemiBold)
        self._title_label.setFont(title_font)

        self._close_button = SidebarCloseButton("Close tracker blocking", header)
        self._close_button.clicked.connect(self.close_requested.emit)

        header_layout.addWidget(self._title_label, 1, Qt.AlignmentFlag.AlignVCenter)
        header_layout.addWidget(self._close_button, 0, Qt.AlignmentFlag.AlignVCenter)

        self._header_divider = QWidget(self)
        self._header_divider.setFixedHeight(1)

        self._scroll_area = QScrollArea(self)
        self._scroll_area.setWidgetResizable(True)
        self._scroll_area.setFrameShape(QFrame.Shape.NoFrame)
        self._scroll_area.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self._scroll_area.setMouseTracking(True)

        self._body = QWidget(self._scroll_area)
        self._body.setMouseTracking(True)
        body_layout = QVBoxLayout(self._body)
        body_layout.setContentsMargins(10, 10, 10, 12)
        body_layout.setSpacing(10)

        # Global protection card
        self._global_card = MenuCard(self._body)
        self._global_card.card_layout.setContentsMargins(12, 10, 12, 10)
        self._global_card.card_layout.setSpacing(6)

        global_top = QHBoxLayout()
        global_top.setContentsMargins(0, 0, 0, 0)
        global_top.setSpacing(8)

        self._global_label = QLabel("Block trackers", self._global_card)
        gl_font = QFont(self._global_label.font())
        gl_font.setPixelSize(13)
        gl_font.setWeight(QFont.Weight.DemiBold)
        self._global_label.setFont(gl_font)

        self._global_switch = ToggleSwitch(self._blocker.is_enabled(), self._global_card)
        self._global_switch.clicked.connect(self._on_global_clicked)

        global_top.addWidget(self._global_label, 1, Qt.AlignmentFlag.AlignVCenter)
        global_top.addWidget(self._global_switch, 0, Qt.AlignmentFlag.AlignVCenter)

        self._global_desc = QLabel(
            "Blocks ad, analytics, social, and fingerprinting trackers and sends Sec-GPC & DNT headers.",
            self._global_card,
        )
        self._global_desc.setWordWrap(True)
        desc_font = QFont(self._global_desc.font())
        desc_font.setPixelSize(11)
        self._global_desc.setFont(desc_font)

        self._total_label = QLabel("", self._global_card)
        total_font = QFont(self._total_label.font())
        total_font.setPixelSize(11)
        total_font.setWeight(QFont.Weight.DemiBold)
        self._total_label.setFont(total_font)

        self._global_card.card_layout.addLayout(global_top)
        self._global_card.card_layout.addWidget(self._global_desc)
        self._global_card.card_layout.addWidget(self._total_label)

        # Current site card
        self._site_card = MenuCard(self._body)
        self._site_card.card_layout.setContentsMargins(12, 10, 12, 10)
        self._site_card.card_layout.setSpacing(6)

        site_top = QHBoxLayout()
        site_top.setContentsMargins(0, 0, 0, 0)
        site_top.setSpacing(8)

        self._site_name_label = QLabel("Current site", self._site_card)
        sn_font = QFont(self._site_name_label.font())
        sn_font.setPixelSize(13)
        sn_font.setWeight(QFont.Weight.DemiBold)
        self._site_name_label.setFont(sn_font)

        self._site_switch = ToggleSwitch(True, self._site_card)
        self._site_switch.clicked.connect(self._on_site_clicked)

        site_top.addWidget(self._site_name_label, 1, Qt.AlignmentFlag.AlignVCenter)
        site_top.addWidget(self._site_switch, 0, Qt.AlignmentFlag.AlignVCenter)

        self._site_count_label = QLabel("0 trackers blocked on this page", self._site_card)
        sc_font = QFont(self._site_count_label.font())
        sc_font.setPixelSize(11)
        self._site_count_label.setFont(sc_font)

        self._site_card.card_layout.addLayout(site_top)
        self._site_card.card_layout.addWidget(self._site_count_label)

        # Blocked trackers section
        self._blocked_heading = QLabel("Blocked on this page", self._body)
        bh_font = QFont(self._blocked_heading.font())
        bh_font.setPixelSize(12)
        bh_font.setWeight(QFont.Weight.DemiBold)
        self._blocked_heading.setFont(bh_font)
        self._blocked_heading.setContentsMargins(4, 2, 0, 0)

        self._blocked_list_card = MenuCard(self._body)
        self._blocked_list_card.card_layout.setContentsMargins(10, 8, 10, 8)
        self._blocked_list_card.card_layout.setSpacing(6)

        body_layout.addWidget(self._global_card)
        body_layout.addWidget(self._site_card)
        body_layout.addWidget(self._blocked_heading)
        body_layout.addWidget(self._blocked_list_card)
        body_layout.addStretch(1)

        self._scroll_area.setWidget(self._body)

        root_layout.addWidget(header)
        root_layout.addWidget(self._header_divider)
        root_layout.addWidget(self._scroll_area, 1)

        self.refresh_state("", {})

    def _on_global_clicked(self) -> None:
        self.global_toggled.emit(self._global_switch.isChecked())

    def _on_site_clicked(self) -> None:
        if self._current_host:
            self.site_toggled.emit(self._current_host, self._site_switch.isChecked())

    def refresh_state(self, host: str, blocked_counts: dict[tuple[str, str], int]) -> None:
        self._current_host = host
        self._current_blocked = dict(blocked_counts)

        global_on = self._blocker.is_enabled()
        self._global_switch.setChecked(global_on)

        total = self._blocker.total_blocked()
        self._total_label.setText(f"{total:,} total tracker{'s' if total != 1 else ''} blocked")

        has_host = bool(host)
        self._site_card.setVisible(has_host)
        if has_host:
            self._site_name_label.setText(host)
            site_protected = global_on and not self._blocker.is_site_allowed(host)
            self._site_switch.setEnabled(global_on)
            self._site_switch.setChecked(site_protected)
            page_total = sum(blocked_counts.values())
            if not global_on:
                self._site_count_label.setText("Tracker blocking is turned off")
            elif not site_protected:
                self._site_count_label.setText("Paused on this site")
            else:
                self._site_count_label.setText(
                    f"{page_total} tracker{'s' if page_total != 1 else ''} blocked on this page"
                )

        while self._blocked_list_card.card_layout.count():
            item = self._blocked_list_card.card_layout.takeAt(0)
            widget = item.widget()
            if widget is not None:
                widget.deleteLater()

        if not blocked_counts:
            empty = QLabel("No trackers blocked on this page yet.", self._blocked_list_card)
            empty.setWordWrap(True)
            empty.setStyleSheet(
                f"color: {self._theme.muted_foreground.name()}; font-size: 11px; padding: 6px 2px; background: transparent;"
            )
            self._blocked_list_card.card_layout.addWidget(empty)
            return

        sorted_items = sorted(blocked_counts.items(), key=lambda kv: (-kv[1], kv[0][0]))
        for (blocked_host, category), count in sorted_items[:30]:
            row = QWidget(self._blocked_list_card)
            row_layout = QHBoxLayout(row)
            row_layout.setContentsMargins(2, 2, 2, 2)
            row_layout.setSpacing(6)

            host_lbl = QLabel(blocked_host, row)
            host_lbl.setToolTip(f"{blocked_host} ({category})")
            host_lbl.setStyleSheet(
                f"color: {self._theme.foreground.name()}; font-size: 11px; background: transparent;"
            )
            meta_text = f"{category} ×{count}" if count > 1 else category
            meta_lbl = QLabel(meta_text, row)
            meta_lbl.setStyleSheet(
                f"color: {self._theme.muted_foreground.name()}; font-size: 10px; background: transparent;"
            )

            row_layout.addWidget(host_lbl, 1)
            row_layout.addWidget(meta_lbl, 0)
            self._blocked_list_card.card_layout.addWidget(row)

    def set_theme(self, theme: ThemeColors) -> None:
        self._theme = theme
        self._title_label.setStyleSheet(f"color: {theme.foreground.name()}; background: transparent;")
        self._close_button.set_theme(theme)
        self._header_divider.setStyleSheet(f"background-color: {theme.tab_divider.name()};")
        self._global_card.set_theme(theme)
        self._site_card.set_theme(theme)
        self._blocked_list_card.set_theme(theme)
        self._global_label.setStyleSheet(f"color: {theme.foreground.name()}; background: transparent;")
        self._global_desc.setStyleSheet(f"color: {theme.muted_foreground.name()}; background: transparent;")
        self._total_label.setStyleSheet(f"color: {theme.accent.name()}; background: transparent;")
        self._site_name_label.setStyleSheet(f"color: {theme.foreground.name()}; background: transparent;")
        self._site_count_label.setStyleSheet(f"color: {theme.muted_foreground.name()}; background: transparent;")
        self._blocked_heading.setStyleSheet(f"color: {theme.foreground.name()}; background: transparent;")
        self._global_switch.set_theme(theme)
        self._site_switch.set_theme(theme)
        self._scroll_area.viewport().setStyleSheet("background: transparent;")
        self._body.setStyleSheet("background: transparent;")
        handle_color = theme.tab_separator.name()
        self._scroll_area.setStyleSheet(
            f"""
            QScrollArea {{
                background: transparent;
                border: none;
            }}
            QScrollBar:vertical {{
                background: transparent;
                width: 8px;
                margin: 4px 2px 4px 0px;
            }}
            QScrollBar::handle:vertical {{
                background: {handle_color};
                border-radius: 3px;
                min-height: 24px;
            }}
            QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical {{
                height: 0px;
            }}
            """
        )
        self.refresh_state(self._current_host, self._current_blocked)
        self.update()

    def paintEvent(self, event) -> None:
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)

        rect = QRectF(0.5, 0.5, self.width() - 1.0, self.height() - 1.0)
        radius = float(self._corner_radius)
        painter.setPen(QPen(self._theme.tab_divider, 1.0))
        painter.setBrush(self._theme.background)
        painter.drawRoundedRect(rect, radius, radius)


class ThemePresetCard(QAbstractButton):
    def __init__(self, preset: ThemePreset, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._preset = preset
        self._theme = LIGHT_THEME
        self._dark_mode = False
        self._selected = False
        self._hovered = False

        self.setFixedHeight(62)
        self.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.setMouseTracking(True)
        self.setCursor(Qt.CursorShape.PointingHandCursor)

    def preset_key(self) -> str:
        return self._preset.key

    def set_state(self, theme: ThemeColors, dark_mode: bool, selected: bool) -> None:
        self._theme = theme
        self._dark_mode = dark_mode
        self._selected = selected
        self.update()

    def enterEvent(self, event: QEvent) -> None:
        self._hovered = True
        self.update()
        super().enterEvent(event)

    def leaveEvent(self, event: QEvent) -> None:
        self._hovered = False
        self.update()
        super().leaveEvent(event)

    def paintEvent(self, event) -> None:
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)

        if self.isDown():
            bg = self._theme.button_pressed
        elif self._hovered:
            bg = self._theme.search_hover_bg
        else:
            bg = self._theme.toolbar_bg

        border_color = self._theme.accent if self._selected else self._theme.tab_divider
        border_width = 1.6 if self._selected else 1.0
        inset = border_width / 2.0
        rect = QRectF(inset, inset, self.width() - border_width, self.height() - border_width)
        painter.setPen(QPen(border_color, border_width))
        painter.setBrush(bg)
        painter.drawRoundedRect(rect, 10.0, 10.0)

        # Mini browser preview swatch showing this preset's active light/dark tones
        preview = self._preset.dark if self._dark_mode else self._preset.light
        swatch = QRectF(10.0, 12.0, 54.0, 38.0)

        swatch_clip = QPainterPath()
        swatch_clip.addRoundedRect(swatch, 6.0, 6.0)
        painter.save()
        painter.setClipPath(swatch_clip)

        # Title bar strip
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(preview.background)
        painter.drawRect(swatch)

        # Elevated toolbar + active tab
        toolbar_top = swatch.top() + 13.0
        painter.setBrush(preview.toolbar_bg)
        painter.drawRect(QRectF(swatch.left(), toolbar_top, swatch.width(), swatch.bottom() - toolbar_top))
        painter.drawRoundedRect(QRectF(swatch.left() + 6.0, swatch.top() + 4.0, 22.0, 12.0), 3.0, 3.0)

        # Mini pill search bar + accent dot
        painter.setBrush(preview.search_bg)
        painter.drawRoundedRect(QRectF(swatch.left() + 6.0, toolbar_top + 6.0, swatch.width() - 12.0, 9.0), 4.5, 4.5)
        painter.setBrush(preview.accent)
        painter.drawEllipse(QPointF(swatch.right() - 10.5, toolbar_top + 10.5), 2.5, 2.5)
        painter.restore()

        painter.setPen(QPen(preview.border, 1.0))
        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.drawRoundedRect(swatch, 6.0, 6.0)

        # Text column
        text_left = 74.0
        text_right = float(self.width()) - (34.0 if self._selected else 12.0)
        text_width = max(0, int(text_right - text_left))
        if text_width > 0:
            name_font = QFont(self.font())
            name_font.setPixelSize(13)
            name_font.setWeight(QFont.Weight.DemiBold)
            painter.setFont(name_font)
            name_elided = QFontMetrics(name_font).elidedText(
                self._preset.name, Qt.TextElideMode.ElideRight, text_width
            )
            painter.setPen(self._theme.foreground)
            painter.drawText(
                QRectF(text_left, 13.0, float(text_width), 18.0),
                Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter,
                name_elided,
            )

            desc_font = QFont(self.font())
            desc_font.setPixelSize(11)
            painter.setFont(desc_font)
            desc_elided = QFontMetrics(desc_font).elidedText(
                self._preset.description, Qt.TextElideMode.ElideRight, text_width
            )
            painter.setPen(self._theme.muted_foreground)
            painter.drawText(
                QRectF(text_left, 32.0, float(text_width), 16.0),
                Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter,
                desc_elided,
            )

        if self._selected:
            cx = float(self.width()) - 20.0
            cy = self.height() / 2.0
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(self._theme.accent)
            painter.drawEllipse(QPointF(cx, cy), 9.0, 9.0)

            check_pen = QPen(QColor("#ffffff"), 1.6, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap, Qt.PenJoinStyle.RoundJoin)
            painter.setPen(check_pen)
            painter.setBrush(Qt.BrushStyle.NoBrush)
            check = QPainterPath()
            check.moveTo(cx - 3.6, cy + 0.2)
            check.lineTo(cx - 1.0, cy + 2.8)
            check.lineTo(cx + 3.8, cy - 2.6)
            painter.drawPath(check)


class ThemeModeSelector(QWidget):
    mode_selected = pyqtSignal(str)

    OPTIONS: tuple[tuple[str, str], ...] = (
        ("system", "System"),
        ("light", "Light"),
        ("dark", "Dark"),
    )

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._theme = LIGHT_THEME
        self._mode = "system"
        self._hovered_idx = -1

        self.setFixedHeight(34)
        self.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.setMouseTracking(True)
        self.setCursor(Qt.CursorShape.PointingHandCursor)

    def set_state(self, theme: ThemeColors, mode: str) -> None:
        self._theme = theme
        self._mode = mode
        self.update()

    def _segment_rect(self, index: int) -> QRectF:
        pad = 3.0
        inner_w = max(1.0, float(self.width()) - pad * 2.0)
        seg_w = inner_w / len(self.OPTIONS)
        return QRectF(pad + index * seg_w, pad, seg_w, float(self.height()) - pad * 2.0)

    def _index_at(self, pos: QPointF) -> int:
        for i in range(len(self.OPTIONS)):
            if self._segment_rect(i).contains(pos):
                return i
        return -1

    def mouseMoveEvent(self, event: QMouseEvent) -> None:
        idx = self._index_at(event.position())
        if idx != self._hovered_idx:
            self._hovered_idx = idx
            self.update()
        super().mouseMoveEvent(event)

    def leaveEvent(self, event: QEvent) -> None:
        if self._hovered_idx != -1:
            self._hovered_idx = -1
            self.update()
        super().leaveEvent(event)

    def mousePressEvent(self, event: QMouseEvent) -> None:
        if event.button() == Qt.MouseButton.LeftButton:
            idx = self._index_at(event.position())
            if 0 <= idx < len(self.OPTIONS):
                key = self.OPTIONS[idx][0]
                if key != self._mode:
                    self._mode = key
                    self.update()
                    self.mode_selected.emit(key)
                event.accept()
                return
        super().mousePressEvent(event)

    def paintEvent(self, event) -> None:
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)

        outer = QRectF(0.5, 0.5, self.width() - 1.0, self.height() - 1.0)
        painter.setPen(QPen(self._theme.tab_divider, 1.0))
        painter.setBrush(self._theme.search_bg)
        painter.drawRoundedRect(outer, 10.0, 10.0)

        font = QFont(self.font())
        font.setPixelSize(12)
        for i, (key, label) in enumerate(self.OPTIONS):
            seg = self._segment_rect(i)
            is_active = key == self._mode
            is_hovered = i == self._hovered_idx

            if is_active:
                painter.setPen(Qt.PenStyle.NoPen)
                painter.setBrush(self._theme.accent)
                painter.drawRoundedRect(seg, 7.0, 7.0)
                font.setWeight(QFont.Weight.DemiBold)
                painter.setPen(QColor("#ffffff"))
            else:
                if is_hovered:
                    painter.setPen(Qt.PenStyle.NoPen)
                    painter.setBrush(self._theme.button_hover)
                    painter.drawRoundedRect(seg, 7.0, 7.0)
                font.setWeight(QFont.Weight.Medium)
                painter.setPen(self._theme.foreground if is_hovered else self._theme.muted_foreground)

            painter.setFont(font)
            painter.drawText(seg, Qt.AlignmentFlag.AlignCenter, label)


class ThemesSidebar(QWidget):
    theme_selected = pyqtSignal(str)
    mode_selected = pyqtSignal(str)
    close_requested = pyqtSignal()

    def __init__(self, store: ThemeStore, corner_radius: int = 10, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._store = store
        self._corner_radius = corner_radius
        self._theme = LIGHT_THEME
        self._dark_mode = False
        self._mode = "system"
        self._cards: list[ThemePresetCard] = []

        self.setFixedWidth(280)
        self.setMouseTracking(True)

        root_layout = QVBoxLayout(self)
        root_layout.setContentsMargins(1, 1, 1, 1)
        root_layout.setSpacing(0)

        header = QWidget(self)
        header.setFixedHeight(44)
        header.setMouseTracking(True)
        header_layout = QHBoxLayout(header)
        header_layout.setContentsMargins(14, 0, 10, 0)
        header_layout.setSpacing(8)

        self._title_label = QLabel("Themes", header)
        title_font = QFont(self._title_label.font())
        title_font.setPixelSize(14)
        title_font.setWeight(QFont.Weight.DemiBold)
        self._title_label.setFont(title_font)

        self._mode_label = QLabel("System Light", header)
        mode_font = QFont(self._mode_label.font())
        mode_font.setPixelSize(11)
        self._mode_label.setFont(mode_font)

        self._close_button = SidebarCloseButton("Close themes", header)
        self._close_button.clicked.connect(self.close_requested.emit)

        header_layout.addWidget(self._title_label, 0, Qt.AlignmentFlag.AlignVCenter)
        header_layout.addWidget(self._mode_label, 1, Qt.AlignmentFlag.AlignVCenter)
        header_layout.addWidget(self._close_button, 0, Qt.AlignmentFlag.AlignVCenter)

        self._header_divider = QWidget(self)
        self._header_divider.setFixedHeight(1)

        self._scroll_area = QScrollArea(self)
        self._scroll_area.setWidgetResizable(True)
        self._scroll_area.setFrameShape(QFrame.Shape.NoFrame)
        self._scroll_area.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self._scroll_area.setMouseTracking(True)

        self._list_container = QWidget(self._scroll_area)
        self._list_container.setMouseTracking(True)
        list_layout = QVBoxLayout(self._list_container)
        list_layout.setContentsMargins(10, 10, 10, 12)
        list_layout.setSpacing(8)

        self._mode_selector = ThemeModeSelector(self._list_container)
        self._mode_selector.mode_selected.connect(self.mode_selected.emit)
        list_layout.addWidget(self._mode_selector)

        self._hint_label = QLabel(
            "Choose System to follow your OS theme, or pick Light or Dark for any palette below.",
            self._list_container,
        )
        self._hint_label.setWordWrap(True)
        hint_font = QFont(self._hint_label.font())
        hint_font.setPixelSize(11)
        self._hint_label.setFont(hint_font)
        self._hint_label.setContentsMargins(2, 0, 2, 4)
        list_layout.addWidget(self._hint_label)

        for preset in THEME_PRESETS:
            card = ThemePresetCard(preset, self._list_container)
            card.clicked.connect(lambda _checked=False, k=preset.key: self.theme_selected.emit(k))
            self._cards.append(card)
            list_layout.addWidget(card)
        list_layout.addStretch(1)

        self._scroll_area.setWidget(self._list_container)

        root_layout.addWidget(header)
        root_layout.addWidget(self._header_divider)
        root_layout.addWidget(self._scroll_area, 1)

    def set_theme(self, theme: ThemeColors, dark_mode: bool, mode: str = "system") -> None:
        self._theme = theme
        self._dark_mode = dark_mode
        self._mode = mode
        selected_key = self._store.preset_key()

        self._title_label.setStyleSheet(f"color: {theme.foreground.name()}; background: transparent;")
        if mode == "light":
            badge = "Light"
        elif mode == "dark":
            badge = "Dark"
        else:
            badge = "System Dark" if dark_mode else "System Light"
        self._mode_label.setText(badge)
        self._mode_label.setStyleSheet(f"color: {theme.muted_foreground.name()}; background: transparent;")
        self._mode_selector.set_state(theme, mode)
        self._hint_label.setStyleSheet(f"color: {theme.muted_foreground.name()}; background: transparent;")
        self._close_button.set_theme(theme)
        self._header_divider.setStyleSheet(f"background-color: {theme.tab_divider.name()};")
        self._scroll_area.viewport().setStyleSheet("background: transparent;")
        self._list_container.setStyleSheet("background: transparent;")
        handle_color = theme.tab_separator.name()
        self._scroll_area.setStyleSheet(
            f"""
            QScrollArea {{
                background: transparent;
                border: none;
            }}
            QScrollBar:vertical {{
                background: transparent;
                width: 8px;
                margin: 4px 2px 4px 0px;
            }}
            QScrollBar::handle:vertical {{
                background: {handle_color};
                border-radius: 3px;
                min-height: 24px;
            }}
            QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical {{
                height: 0px;
            }}
            """
        )
        for card in self._cards:
            card.set_state(theme, dark_mode, card.preset_key() == selected_key)
        self.update()

    def paintEvent(self, event) -> None:
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)

        rect = QRectF(0.5, 0.5, self.width() - 1.0, self.height() - 1.0)
        radius = float(self._corner_radius)
        painter.setPen(QPen(self._theme.tab_divider, 1.0))
        painter.setBrush(self._theme.background)
        painter.drawRoundedRect(rect, radius, radius)


class ShortcutIconButton(QAbstractButton):
    open_requested = pyqtSignal(str)
    remove_requested = pyqtSignal(str)

    def __init__(self, item: ShortcutItem, theme: ThemeColors, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._item = item
        self._icon = _base64_to_icon(item.icon_data)
        self._theme = theme
        self._hovered = False
        self._tooltip_text = item.title.strip() or urlparse(item.url).netloc or item.url

        self.setFixedSize(36, 36)
        self.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.setMouseTracking(True)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.clicked.connect(lambda: self.open_requested.emit(self._item.url))

    def set_theme(self, theme: ThemeColors) -> None:
        self._theme = theme
        self.update()

    def sizeHint(self) -> QSize:
        return QSize(36, 36)

    def enterEvent(self, event: QEvent) -> None:
        self._hovered = True
        self.update()
        _show_pill_tooltip(self, self._tooltip_text, "right")
        super().enterEvent(event)

    def leaveEvent(self, event: QEvent) -> None:
        self._hovered = False
        _hide_pill_tooltip(self)
        self.update()
        super().leaveEvent(event)

    def mousePressEvent(self, event: QMouseEvent) -> None:
        _hide_pill_tooltip(self)
        super().mousePressEvent(event)

    def hideEvent(self, event) -> None:
        _hide_pill_tooltip(self)
        super().hideEvent(event)

    def contextMenuEvent(self, event) -> None:
        _hide_pill_tooltip(self)
        menu = QMenu(self)
        _style_context_menu(menu, self._theme)
        remove_action = menu.addAction("Remove")
        chosen = menu.exec(event.globalPos())
        if chosen is remove_action:
            self.remove_requested.emit(self._item.id)

    def paintEvent(self, event) -> None:
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)

        if self.isDown():
            bg = self._theme.button_pressed
        elif self._hovered:
            bg = self._theme.button_hover
        else:
            bg = self._theme.background

        circle = QRectF(1.0, 1.0, self.width() - 2.0, self.height() - 2.0)
        painter.setPen(QPen(self._theme.tab_divider, 1.0))
        painter.setBrush(bg)
        painter.drawEllipse(circle)

        if self._icon is not None and not self._icon.isNull():
            painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform, True)
            self._icon.paint(painter, QRect(8, 8, 20, 20), Qt.AlignmentFlag.AlignCenter)
        else:
            _draw_globe_icon(painter, QPointF(self.width() / 2.0, self.height() / 2.0), self._theme.muted_foreground, radius=7.5)


class AddShortcutButton(QAbstractButton):
    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._theme = LIGHT_THEME
        self._hovered = False
        self._tooltip_text = "Add current page to shortcuts"

        self.setFixedSize(36, 36)
        self.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.setMouseTracking(True)
        self.setCursor(Qt.CursorShape.PointingHandCursor)

    def set_theme(self, theme: ThemeColors) -> None:
        self._theme = theme
        self.update()

    def sizeHint(self) -> QSize:
        return QSize(36, 36)

    def enterEvent(self, event: QEvent) -> None:
        self._hovered = True
        self.update()
        _show_pill_tooltip(self, self._tooltip_text, "right")
        super().enterEvent(event)

    def leaveEvent(self, event: QEvent) -> None:
        self._hovered = False
        _hide_pill_tooltip(self)
        self.update()
        super().leaveEvent(event)

    def mousePressEvent(self, event: QMouseEvent) -> None:
        _hide_pill_tooltip(self)
        super().mousePressEvent(event)

    def hideEvent(self, event) -> None:
        _hide_pill_tooltip(self)
        super().hideEvent(event)

    def paintEvent(self, event) -> None:
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)

        bg: QColor | None = None
        if self.isDown():
            bg = self._theme.button_pressed
        elif self._hovered:
            bg = self._theme.button_hover

        circle = QRectF(1.5, 1.5, self.width() - 3.0, self.height() - 3.0)
        border_color = self._theme.foreground if self._hovered else self._theme.muted_foreground
        dash_pen = QPen(border_color, 1.4, Qt.PenStyle.CustomDashLine, Qt.PenCapStyle.RoundCap)
        dash_pen.setDashPattern([3.2, 3.2])
        painter.setPen(dash_pen)
        painter.setBrush(bg if bg is not None else Qt.BrushStyle.NoBrush)
        painter.drawEllipse(circle)

        plus_pen = QPen(border_color, 1.6, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap)
        painter.setPen(plus_pen)
        cx = self.width() / 2.0
        cy = self.height() / 2.0
        painter.drawLine(QPointF(cx - 5.0, cy), QPointF(cx + 5.0, cy))
        painter.drawLine(QPointF(cx, cy - 5.0), QPointF(cx, cy + 5.0))


class ShortcutsSidebar(QWidget):
    open_requested = pyqtSignal(str)
    add_current_requested = pyqtSignal()

    def __init__(self, store: ShortcutsStore, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._store = store
        self._theme = LIGHT_THEME
        self._buttons: list[ShortcutIconButton] = []
        self._dirty = True

        self.setFixedWidth(44)
        self.setMouseTracking(True)
        self.setStyleSheet("background: transparent; border: none;")

        outer_layout = QVBoxLayout(self)
        outer_layout.setContentsMargins(0, 0, 0, 0)
        outer_layout.setSpacing(0)

        self._scroll_area = QScrollArea(self)
        self._scroll_area.setWidgetResizable(True)
        self._scroll_area.setFrameShape(QFrame.Shape.NoFrame)
        self._scroll_area.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self._scroll_area.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self._scroll_area.setMouseTracking(True)
        self._scroll_area.setStyleSheet("background: transparent; border: none;")
        self._scroll_area.viewport().setStyleSheet("background: transparent;")

        self._container = QWidget(self._scroll_area)
        self._container.setMouseTracking(True)
        self._container.setStyleSheet("background: transparent;")

        self._layout = QVBoxLayout(self._container)
        self._layout.setContentsMargins(0, 4, 0, 4)
        self._layout.setSpacing(10)

        self._add_button = AddShortcutButton(self._container)
        self._add_button.clicked.connect(self.add_current_requested.emit)

        self._scroll_area.setWidget(self._container)
        self._scroll_area.verticalScrollBar().valueChanged.connect(
            lambda _v: _hide_pill_tooltip(None, self)
        )
        outer_layout.addWidget(self._scroll_area)

        self._store.changed.connect(self._mark_dirty_or_refresh)

    def _mark_dirty_or_refresh(self) -> None:
        if self.isVisible():
            self._dirty = False
            self.refresh()
        else:
            self._dirty = True

    def showEvent(self, event) -> None:
        super().showEvent(event)
        if self._dirty:
            self._dirty = False
            self.refresh()

    def set_theme(self, theme: ThemeColors) -> None:
        self._theme = theme
        self._add_button.set_theme(theme)
        if self.isVisible():
            for btn in self._buttons:
                btn.set_theme(theme)
            self.update()
        else:
            self._dirty = True

    def refresh(self) -> None:
        self._dirty = False
        # Detach the persistent '+' button before clearing layout items
        self._buttons.clear()
        while self._layout.count():
            item = self._layout.takeAt(0)
            widget = item.widget()
            if widget is not None and widget is not self._add_button:
                widget.deleteLater()

        self._layout.addStretch(1)
        for shortcut in self._store.items():
            btn = ShortcutIconButton(shortcut, self._theme, self._container)
            btn.open_requested.connect(self.open_requested.emit)
            btn.remove_requested.connect(self._store.remove)
            self._buttons.append(btn)
            self._layout.addWidget(btn, 0, Qt.AlignmentFlag.AlignHCenter)

        self._add_button.set_theme(self._theme)
        self._layout.addWidget(self._add_button, 0, Qt.AlignmentFlag.AlignHCenter)
        self._layout.addStretch(1)


class SearchEngineCard(QAbstractButton):
    def __init__(self, engine: SearchEngine, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._engine = engine
        self._icon: QIcon | None = None
        self._theme = LIGHT_THEME
        self._selected = False
        self._hovered = False

        self.setFixedHeight(52)
        self.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.setMouseTracking(True)
        self.setCursor(Qt.CursorShape.PointingHandCursor)

    def engine_key(self) -> str:
        return self._engine.key

    def set_icon(self, icon: QIcon | None) -> None:
        self._icon = icon
        self.update()

    def set_state(self, theme: ThemeColors, selected: bool) -> None:
        self._theme = theme
        self._selected = selected
        self.update()

    def enterEvent(self, event: QEvent) -> None:
        self._hovered = True
        self.update()
        super().enterEvent(event)

    def leaveEvent(self, event: QEvent) -> None:
        self._hovered = False
        self.update()
        super().leaveEvent(event)

    def paintEvent(self, event) -> None:
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)

        if self.isDown():
            bg = self._theme.button_pressed
        elif self._hovered:
            bg = self._theme.search_hover_bg
        else:
            bg = self._theme.toolbar_bg

        border_color = self._theme.accent if self._selected else self._theme.tab_divider
        border_width = 1.6 if self._selected else 1.0
        inset = border_width / 2.0
        rect = QRectF(inset, inset, self.width() - border_width, self.height() - border_width)
        painter.setPen(QPen(border_color, border_width))
        painter.setBrush(bg)
        painter.drawRoundedRect(rect, 10.0, 10.0)

        # Site favicon inside a subtle circular container (fallback to globe while loading)
        badge_rect = QRectF(12.0, (self.height() - 28.0) / 2.0, 28.0, 28.0)
        painter.setPen(QPen(self._theme.tab_divider, 1.0))
        painter.setBrush(self._theme.background)
        painter.drawEllipse(badge_rect)

        if self._icon is not None and not self._icon.isNull():
            painter.save()
            painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform, True)
            icon_rect = QRect(
                int(round(badge_rect.center().x() - 9.0)),
                int(round(badge_rect.center().y() - 9.0)),
                18,
                18,
            )
            self._icon.paint(painter, icon_rect, Qt.AlignmentFlag.AlignCenter)
            painter.restore()
        else:
            _draw_globe_icon(painter, badge_rect.center(), self._theme.muted_foreground, radius=7.0)

        text_left = 50.0
        text_right = float(self.width()) - (34.0 if self._selected else 12.0)
        text_width = max(0, int(text_right - text_left))
        if text_width > 0:
            name_font = QFont(self.font())
            name_font.setPixelSize(13)
            name_font.setWeight(QFont.Weight.DemiBold)
            painter.setFont(name_font)
            name_elided = QFontMetrics(name_font).elidedText(
                self._engine.name, Qt.TextElideMode.ElideRight, text_width
            )
            painter.setPen(self._theme.foreground)
            painter.drawText(
                QRectF(text_left, 8.0, float(text_width), 18.0),
                Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter,
                name_elided,
            )

            dom_font = QFont(self.font())
            dom_font.setPixelSize(11)
            painter.setFont(dom_font)
            dom_elided = QFontMetrics(dom_font).elidedText(
                self._engine.domain(), Qt.TextElideMode.ElideRight, text_width
            )
            painter.setPen(self._theme.muted_foreground)
            painter.drawText(
                QRectF(text_left, 26.0, float(text_width), 16.0),
                Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter,
                dom_elided,
            )

        if self._selected:
            cx = float(self.width()) - 20.0
            cy = self.height() / 2.0
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(self._theme.accent)
            painter.drawEllipse(QPointF(cx, cy), 9.0, 9.0)

            check_pen = QPen(QColor("#ffffff"), 1.6, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap, Qt.PenJoinStyle.RoundJoin)
            painter.setPen(check_pen)
            painter.setBrush(Qt.BrushStyle.NoBrush)
            check = QPainterPath()
            check.moveTo(cx - 3.6, cy + 0.2)
            check.lineTo(cx - 1.0, cy + 2.8)
            check.lineTo(cx + 3.8, cy - 2.6)
            painter.drawPath(check)


class SearchEngineSidebar(QWidget):
    close_requested = pyqtSignal()

    def __init__(self, store: SearchEngineStore, corner_radius: int = 10, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._store = store
        self._corner_radius = corner_radius
        self._theme = LIGHT_THEME
        self._cards: list[SearchEngineCard] = []

        self.setFixedWidth(280)
        self.setMouseTracking(True)

        root_layout = QVBoxLayout(self)
        root_layout.setContentsMargins(1, 1, 1, 1)
        root_layout.setSpacing(0)

        header = QWidget(self)
        header.setFixedHeight(44)
        header.setMouseTracking(True)
        header_layout = QHBoxLayout(header)
        header_layout.setContentsMargins(14, 0, 10, 0)
        header_layout.setSpacing(8)

        self._title_label = QLabel("Search Engine", header)
        title_font = QFont(self._title_label.font())
        title_font.setPixelSize(14)
        title_font.setWeight(QFont.Weight.DemiBold)
        self._title_label.setFont(title_font)

        self._close_button = SidebarCloseButton("Close search engine", header)
        self._close_button.clicked.connect(self.close_requested.emit)

        header_layout.addWidget(self._title_label, 1, Qt.AlignmentFlag.AlignVCenter)
        header_layout.addWidget(self._close_button, 0, Qt.AlignmentFlag.AlignVCenter)

        self._header_divider = QWidget(self)
        self._header_divider.setFixedHeight(1)

        self._scroll_area = QScrollArea(self)
        self._scroll_area.setWidgetResizable(True)
        self._scroll_area.setFrameShape(QFrame.Shape.NoFrame)
        self._scroll_area.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self._scroll_area.setMouseTracking(True)

        self._body = QWidget(self._scroll_area)
        self._body.setMouseTracking(True)
        body_layout = QVBoxLayout(self._body)
        body_layout.setContentsMargins(10, 10, 10, 12)
        body_layout.setSpacing(8)

        self._hint_label = QLabel(
            "Choose the default search engine used by the address bar, new tabs, and home button.",
            self._body,
        )
        self._hint_label.setWordWrap(True)
        hint_font = QFont(self._hint_label.font())
        hint_font.setPixelSize(11)
        self._hint_label.setFont(hint_font)
        self._hint_label.setContentsMargins(2, 0, 2, 4)
        body_layout.addWidget(self._hint_label)

        for engine in SEARCH_ENGINES:
            card = SearchEngineCard(engine, self._body)
            card.clicked.connect(lambda _checked=False, k=engine.key: self._store.set_preset(k))
            self._cards.append(card)
            body_layout.addWidget(card)

        # Custom search engine card
        self._custom_heading = QLabel("Custom search engine", self._body)
        ch_font = QFont(self._custom_heading.font())
        ch_font.setPixelSize(12)
        ch_font.setWeight(QFont.Weight.DemiBold)
        self._custom_heading.setFont(ch_font)
        self._custom_heading.setContentsMargins(4, 6, 0, 0)
        body_layout.addWidget(self._custom_heading)

        self._custom_card = MenuCard(self._body)
        self._custom_card.card_layout.setContentsMargins(10, 10, 10, 10)
        self._custom_card.card_layout.setSpacing(8)

        custom_name, custom_template = self._store.custom_values()
        self._custom_name_edit = QLineEdit(custom_name, self._custom_card)
        self._custom_name_edit.setPlaceholderText("Engine name (e.g. SearXNG)")
        self._custom_name_edit.setFocusPolicy(Qt.FocusPolicy.ClickFocus)

        self._custom_url_edit = QLineEdit(custom_template, self._custom_card)
        self._custom_url_edit.setPlaceholderText("https://example.com/search?q=%s")
        self._custom_url_edit.setFocusPolicy(Qt.FocusPolicy.ClickFocus)

        self._custom_status = QLabel("", self._custom_card)
        self._custom_status.setWordWrap(True)
        self._custom_status.setVisible(False)

        self._apply_custom_btn = QPushButton("Use custom engine", self._custom_card)
        self._apply_custom_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self._apply_custom_btn.clicked.connect(self._on_apply_custom)

        self._custom_card.card_layout.addWidget(self._custom_name_edit)
        self._custom_card.card_layout.addWidget(self._custom_url_edit)
        self._custom_card.card_layout.addWidget(self._custom_status)
        self._custom_card.card_layout.addWidget(self._apply_custom_btn)

        body_layout.addWidget(self._custom_card)
        body_layout.addStretch(1)

        self._scroll_area.setWidget(self._body)

        root_layout.addWidget(header)
        root_layout.addWidget(self._header_divider)
        root_layout.addWidget(self._scroll_area, 1)

        self._store.changed.connect(self._sync_selection)
        self._store.icons_changed.connect(self._sync_icons)
        self._sync_icons()

    def _sync_icons(self) -> None:
        for card in self._cards:
            card.set_icon(self._store.icon_for(card.engine_key()))

    def _on_apply_custom(self) -> None:
        ok, err = self._store.set_custom(
            self._custom_name_edit.text(),
            self._custom_url_edit.text(),
        )
        if ok:
            self._custom_status.setText(f"Active: {self._store.current_engine().name}")
            self._custom_status.setStyleSheet(
                f"color: {self._theme.accent.name()}; font-size: 11px; background: transparent;"
            )
            self._custom_status.setVisible(True)
        else:
            self._custom_status.setText(err)
            self._custom_status.setStyleSheet(
                f"color: {self._theme.close_hover.name()}; font-size: 11px; background: transparent;"
            )
            self._custom_status.setVisible(True)

    def _sync_selection(self) -> None:
        active_key = self._store.current_key()
        for card in self._cards:
            card.set_state(self._theme, card.engine_key() == active_key)
        if active_key == "custom":
            self._custom_status.setText(f"Active: {self._store.current_engine().name}")
            self._custom_status.setStyleSheet(
                f"color: {self._theme.accent.name()}; font-size: 11px; background: transparent;"
            )
            self._custom_status.setVisible(True)
        else:
            self._custom_status.setVisible(False)

    def set_theme(self, theme: ThemeColors) -> None:
        self._theme = theme
        self._title_label.setStyleSheet(f"color: {theme.foreground.name()}; background: transparent;")
        self._hint_label.setStyleSheet(f"color: {theme.muted_foreground.name()}; background: transparent;")
        self._custom_heading.setStyleSheet(f"color: {theme.foreground.name()}; background: transparent;")
        self._close_button.set_theme(theme)
        self._header_divider.setStyleSheet(f"background-color: {theme.tab_divider.name()};")
        self._custom_card.set_theme(theme)

        field_style = (
            f"QLineEdit {{"
            f"  background-color: {theme.background.name()};"
            f"  color: {theme.foreground.name()};"
            f"  border: 1px solid {theme.tab_separator.name()};"
            f"  border-radius: 7px;"
            f"  padding: 6px 8px;"
            f"  font-size: 12px;"
            f"}}"
            f"QLineEdit:focus {{"
            f"  border: 1px solid {theme.accent.name()};"
            f"}}"
        )
        self._custom_name_edit.setStyleSheet(field_style)
        self._custom_url_edit.setStyleSheet(field_style)
        self._apply_custom_btn.setStyleSheet(
            f"""
            QPushButton {{
                background-color: {theme.accent.name()};
                color: #ffffff;
                border: none;
                border-radius: 7px;
                padding: 7px 12px;
                font-size: 12px;
                font-weight: 600;
            }}
            QPushButton:hover {{
                background-color: {theme.accent.darker(110).name()};
            }}
            QPushButton:pressed {{
                background-color: {theme.accent.darker(125).name()};
            }}
            """
        )

        self._scroll_area.viewport().setStyleSheet("background: transparent;")
        self._body.setStyleSheet("background: transparent;")
        handle_color = theme.tab_separator.name()
        self._scroll_area.setStyleSheet(
            f"""
            QScrollArea {{
                background: transparent;
                border: none;
            }}
            QScrollBar:vertical {{
                background: transparent;
                width: 8px;
                margin: 4px 2px 4px 0px;
            }}
            QScrollBar::handle:vertical {{
                background: {handle_color};
                border-radius: 3px;
                min-height: 24px;
            }}
            QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical {{
                height: 0px;
            }}
            """
        )
        self._sync_selection()
        self.update()

    def paintEvent(self, event) -> None:
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)

        rect = QRectF(0.5, 0.5, self.width() - 1.0, self.height() - 1.0)
        radius = float(self._corner_radius)
        painter.setPen(QPen(self._theme.tab_divider, 1.0))
        painter.setBrush(self._theme.background)
        painter.drawRoundedRect(rect, radius, radius)


class ClearBrowsingDataDialog(QDialog):
    def __init__(self, theme: ThemeColors, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._theme = theme

        self.setModal(True)
        self.setWindowFlags(Qt.WindowType.Dialog | Qt.WindowType.FramelessWindowHint)
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
        self.setFixedWidth(360)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(20, 20, 20, 18)
        layout.setSpacing(10)

        title = QLabel("Delete browsing data?", self)
        title_font = QFont(title.font())
        title_font.setPixelSize(15)
        title_font.setWeight(QFont.Weight.DemiBold)
        title.setFont(title_font)
        title.setStyleSheet(f"color: {theme.foreground.name()}; background: transparent;")

        message = QLabel(
            "This will permanently delete your browsing history, cached files, and cookies. "
            "This action cannot be undone.",
            self,
        )
        message.setWordWrap(True)
        message_font = QFont(message.font())
        message_font.setPixelSize(12)
        message.setFont(message_font)
        message.setStyleSheet(f"color: {theme.muted_foreground.name()}; background: transparent;")

        buttons_layout = QHBoxLayout()
        buttons_layout.setContentsMargins(0, 8, 0, 0)
        buttons_layout.setSpacing(8)
        buttons_layout.addStretch(1)

        cancel_btn = QPushButton("Cancel", self)
        cancel_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        cancel_btn.setDefault(True)
        cancel_btn.setAutoDefault(True)
        cancel_btn.setStyleSheet(
            f"""
            QPushButton {{
                background-color: {theme.toolbar_bg.name()};
                color: {theme.foreground.name()};
                border: 1px solid {theme.tab_separator.name()};
                border-radius: 8px;
                padding: 7px 16px;
                font-size: 12px;
                font-weight: 500;
            }}
            QPushButton:hover {{
                background-color: {theme.search_hover_bg.name()};
            }}
            QPushButton:pressed {{
                background-color: {theme.tab_divider.name()};
            }}
            """
        )
        cancel_btn.clicked.connect(self.reject)

        delete_btn = QPushButton("Delete", self)
        delete_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        delete_btn.setAutoDefault(False)
        delete_btn.setStyleSheet(
            f"""
            QPushButton {{
                background-color: {theme.close_hover.name()};
                color: #ffffff;
                border: none;
                border-radius: 8px;
                padding: 7px 16px;
                font-size: 12px;
                font-weight: 600;
            }}
            QPushButton:hover {{
                background-color: {theme.close_pressed.name()};
            }}
            QPushButton:pressed {{
                background-color: #a51d2d;
            }}
            """
        )
        delete_btn.clicked.connect(self.accept)

        buttons_layout.addWidget(cancel_btn)
        buttons_layout.addWidget(delete_btn)

        layout.addWidget(title)
        layout.addWidget(message)
        layout.addLayout(buttons_layout)

        cancel_btn.setFocus()

    def paintEvent(self, event) -> None:
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        rect = QRectF(0.5, 0.5, self.width() - 1.0, self.height() - 1.0)
        painter.setPen(QPen(self._theme.border, 1.0))
        painter.setBrush(self._theme.background)
        painter.drawRoundedRect(rect, 15.0, 15.0)


_APP_ICON: QIcon | None = None


def _get_app_icon() -> QIcon:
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


_OPEN_WINDOWS: list[EmberWindow] = []


class EmberWindow(QMainWindow):
    CORNER_RADIUS = 15
    RESIZE_MARGIN = 7
    TAB_FREEZE_AFTER_SECONDS = 180.0
    TAB_DISCARD_AFTER_SECONDS = 900.0

    def __init__(self, incognito: bool = False, initial_urls: list[str] | None = None) -> None:
        super().__init__()
        self._incognito = incognito
        self._theme_store = _get_theme_store()
        self._search_engine_store = _get_search_engine_store()
        self._zoom_store = _get_zoom_store()
        self._dark_mode = False
        self._theme = LIGHT_THEME
        self._applying_theme = False
        self._last_menu_qss = ""
        self._resize_cursor_active = False
        self._tracker_blocker = _get_tracker_blocker()
        if incognito:
            self._profile = QWebEngineProfile(self)
            self._profile.setUrlRequestInterceptor(self._tracker_blocker)
            _configure_profile_settings(self._profile)
        else:
            self._profile = _get_shared_profile()
        _install_auth_detector(self._profile)
        self._skip_next_tab_home = False
        self._password_prompt_open = False
        self._last_prompt_sig = ("", "", "")
        self._last_prompt_at = 0.0
        self._auto_auth_attempts: dict[tuple[str, int, str], float] = {}
        self._blocked_by_host: dict[str, dict[tuple[str, str], int]] = {}
        self._tab_views: list[EmberWebEngineView] = []
        self._current_view: EmberWebEngineView | None = None
        self._newtab_views: set[QWebEngineView] = set()
        self._tab_last_active: dict[QWebEngineView, float] = {}
        self._closed_tabs: list[tuple[str, str]] = []
        self._lazy_urls: dict[QWebEngineView, str] = {}
        self._loading_tabs: dict[QWebEngineView, int] = {}
        self._reader_tabs: set[QWebEngineView] = set()
        self._devtools_window: DevToolsWindow | None = None
        self._tab_context_menu: QMenu | None = None
        self._video_fullscreen_active = False
        self._pre_video_fullscreen_state: dict[str, object] = {}
        self._lifecycle_timer = QTimer(self)
        self._lifecycle_timer.setInterval(30_000)
        self._lifecycle_timer.timeout.connect(self._manage_tab_lifecycles)
        self._lifecycle_timer.start()
        _OPEN_WINDOWS.append(self)

        self.setWindowFlags(
            Qt.WindowType.Window
            | Qt.WindowType.FramelessWindowHint
            | Qt.WindowType.WindowMinimizeButtonHint
            | Qt.WindowType.WindowMaximizeButtonHint
        )
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
        self.setAttribute(Qt.WidgetAttribute.WA_Hover, True)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.setWindowTitle("Ember Browser")
        app_icon = _get_app_icon()
        if not app_icon.isNull():
            self.setWindowIcon(app_icon)
        self.setMinimumSize(800, 700)
        self.resize(960, 720)

        self._root = WindowSurface(corner_radius=self.CORNER_RADIUS, parent=self)
        self._root.setObjectName("windowRoot")

        self._root_layout = QVBoxLayout(self._root)
        self._root_layout.setContentsMargins(1, 1, 1, 1)
        self._root_layout.setSpacing(0)

        self.title_bar = TitleBar(self._root)
        self.title_bar.setObjectName("titleBar")
        self.main_area = QWidget(self._root)
        self.main_area.setObjectName("mainArea")
        self.main_area.setMouseTracking(True)

        main_layout = QVBoxLayout(self.main_area)
        main_layout.setContentsMargins(0, 0, 0, 0)
        main_layout.setSpacing(0)

        self.top_bar = TopBar(self.main_area)
        self.top_bar.setObjectName("topBar")
        self.content_area = RoundedContentArea(
            corner_radius=self.CORNER_RADIUS - 1,
            parent=self.main_area,
        )
        self.content_area.setObjectName("contentArea")

        self.favourites_store = FavouritesStore(parent=self)
        self.downloads_store = DownloadsStore(parent=self)
        self.history_store = HistoryStore(parent=self)
        self.passwords_store = PasswordsStore(parent=self)
        self.shortcuts_store = ShortcutsStore(parent=self)

        self._content_layout = QHBoxLayout(self.content_area)
        self._content_layout.setContentsMargins(10, 10, 10, 10)
        self._content_layout.setSpacing(10)
        content_layout = self._content_layout

        self.shortcuts_sidebar = ShortcutsSidebar(
            self.shortcuts_store,
            parent=self.content_area,
        )
        self.shortcuts_sidebar.setObjectName("shortcutsSidebar")
        self.shortcuts_sidebar.setVisible(False)
        self.shortcuts_sidebar.open_requested.connect(self._open_url_in_current_tab)
        self.shortcuts_sidebar.add_current_requested.connect(self._add_current_page_to_shortcuts)

        self.web_container = WebViewContainer(corner_radius=10, parent=self.content_area)
        self.web_container.setObjectName("webContainer")
        self.web_stack = self.web_container.web_stack

        self.favourites_sidebar = FavouritesSidebar(
            self.favourites_store,
            corner_radius=10,
            parent=self.content_area,
        )
        self.favourites_sidebar.setObjectName("favouritesSidebar")
        self.favourites_sidebar.setVisible(False)
        self.favourites_sidebar.open_requested.connect(self._open_url_in_current_tab)
        self.favourites_sidebar.close_requested.connect(lambda: self._set_active_sidebar(None))

        self.downloads_sidebar = DownloadsSidebar(
            self.downloads_store,
            corner_radius=10,
            parent=self.content_area,
        )
        self.downloads_sidebar.setObjectName("downloadsSidebar")
        self.downloads_sidebar.setVisible(False)
        self.downloads_sidebar.open_requested.connect(self._open_downloaded_file)
        self.downloads_sidebar.show_in_folder_requested.connect(self._show_downloaded_in_folder)
        self.downloads_sidebar.close_requested.connect(lambda: self._set_active_sidebar(None))

        self.history_sidebar = HistorySidebar(
            self.history_store,
            corner_radius=10,
            parent=self.content_area,
        )
        self.history_sidebar.setObjectName("historySidebar")
        self.history_sidebar.setVisible(False)
        self.history_sidebar.open_requested.connect(self._open_url_in_current_tab)
        self.history_sidebar.close_requested.connect(lambda: self._set_active_sidebar(None))

        self.passwords_sidebar = PasswordsSidebar(
            self.passwords_store,
            corner_radius=10,
            parent=self.content_area,
        )
        self.passwords_sidebar.setObjectName("passwordsSidebar")
        self.passwords_sidebar.setVisible(False)
        self.passwords_sidebar.open_requested.connect(self._open_url_in_current_tab)
        self.passwords_sidebar.close_requested.connect(lambda: self._set_active_sidebar(None))

        self.privacy_sidebar = PrivacySidebar(
            self._tracker_blocker,
            corner_radius=10,
            parent=self.content_area,
        )
        self.privacy_sidebar.setObjectName("privacySidebar")
        self.privacy_sidebar.setVisible(False)
        self.privacy_sidebar.global_toggled.connect(self._on_tracker_blocking_toggled)
        self.privacy_sidebar.site_toggled.connect(self._on_site_tracker_toggled)
        self.privacy_sidebar.close_requested.connect(lambda: self._set_active_sidebar(None))

        self.themes_sidebar = ThemesSidebar(
            self._theme_store,
            corner_radius=10,
            parent=self.content_area,
        )
        self.themes_sidebar.setObjectName("themesSidebar")
        self.themes_sidebar.setVisible(False)
        self.themes_sidebar.theme_selected.connect(self._on_theme_selected)
        self.themes_sidebar.mode_selected.connect(self._on_theme_mode_selected)
        self.themes_sidebar.close_requested.connect(lambda: self._set_active_sidebar(None))

        self.search_engine_sidebar = SearchEngineSidebar(
            self._search_engine_store,
            corner_radius=10,
            parent=self.content_area,
        )
        self.search_engine_sidebar.setObjectName("searchEngineSidebar")
        self.search_engine_sidebar.setVisible(False)
        self.search_engine_sidebar.close_requested.connect(lambda: self._set_active_sidebar(None))

        self.menu_sidebar = MenuSidebar(
            corner_radius=10,
            parent=self.content_area,
        )
        self.menu_sidebar.setObjectName("menuSidebar")
        self.menu_sidebar.setVisible(False)
        self.menu_sidebar.close_requested.connect(lambda: self._set_active_sidebar(None))
        self.menu_sidebar.set_default_browser_requested.connect(self._set_as_default_browser)
        self.menu_sidebar.new_tab_requested.connect(self._menu_new_tab)
        self.menu_sidebar.new_window_requested.connect(self._open_new_window)
        self.menu_sidebar.incognito_requested.connect(self._open_incognito_window)
        self.menu_sidebar.history_requested.connect(self._open_history_sidebar)
        self.menu_sidebar.downloads_requested.connect(lambda: self._set_active_sidebar("downloads"))
        self.menu_sidebar.favourites_requested.connect(lambda: self._set_active_sidebar("favourites"))
        self.menu_sidebar.passwords_requested.connect(lambda: self._set_active_sidebar("passwords"))
        self.menu_sidebar.privacy_requested.connect(self._open_privacy_sidebar)
        self.menu_sidebar.themes_requested.connect(lambda: self._set_active_sidebar("themes"))
        self.menu_sidebar.search_engine_requested.connect(lambda: self._set_active_sidebar("search_engine"))
        self.menu_sidebar.clear_data_requested.connect(self._clear_browsing_data)
        self.menu_sidebar.zoom_out_requested.connect(self._zoom_out)
        self.menu_sidebar.zoom_in_requested.connect(self._zoom_in)
        self.menu_sidebar.zoom_reset_requested.connect(self._zoom_reset)
        self.menu_sidebar.fullscreen_requested.connect(self._toggle_fullscreen)
        self.menu_sidebar.print_requested.connect(self._print_current_page)
        self.menu_sidebar.save_page_requested.connect(self._save_current_page)
        self.menu_sidebar.view_source_requested.connect(self._view_page_source)
        self.menu_sidebar.find_in_page_requested.connect(self._open_find_bar)
        self.menu_sidebar.split_view_requested.connect(self._toggle_split_view)
        self.menu_sidebar.devtools_requested.connect(self._toggle_devtools)
        self.menu_sidebar.reload_requested.connect(self._reload_page)
        self.menu_sidebar.quit_requested.connect(self.close)

        content_layout.addWidget(self.shortcuts_sidebar, 0)
        content_layout.addWidget(self.web_container, 1)
        content_layout.addWidget(self.favourites_sidebar, 0)
        content_layout.addWidget(self.downloads_sidebar, 0)
        content_layout.addWidget(self.history_sidebar, 0)
        content_layout.addWidget(self.passwords_sidebar, 0)
        content_layout.addWidget(self.privacy_sidebar, 0)
        content_layout.addWidget(self.themes_sidebar, 0)
        content_layout.addWidget(self.search_engine_sidebar, 0)
        content_layout.addWidget(self.menu_sidebar, 0)

        main_layout.addWidget(self.top_bar)
        main_layout.addWidget(self.content_area, 1)

        self._root_layout.addWidget(self.title_bar)
        self._root_layout.addWidget(self.main_area, 1)

        self.setCentralWidget(self._root)
        self._suggestion_provider = SearchSuggestionProvider(parent=self)
        self._search_suggestions = SearchSuggestionsPopup(self)
        self._typed_search_query = ""
        self._find_bar = FindBar(self)
        self._find_bar.find_requested.connect(self._on_find_requested)
        self._find_bar.closed.connect(self._on_find_closed)
        self._link_preview = LinkPreviewPill(self)
        self._site_info_popover = SiteInfoPopover(self)
        self._site_info_popover.site_tracker_toggled.connect(self._on_site_tracker_toggled)
        self._site_info_popover.clear_site_cookies_requested.connect(self._clear_site_cookies)
        self._pill_tooltip = PillTooltip(self)

        self.title_bar.minimize_button.clicked.connect(self.showMinimized)
        self.title_bar.maximize_button.clicked.connect(self._toggle_maximize)
        self.title_bar.close_button.clicked.connect(self.close)
        self.title_bar.tab_added.connect(self._on_tab_added)
        self.title_bar.tab_closed.connect(self._on_tab_closed)
        self.title_bar.active_tab_changed.connect(self._on_active_tab_changed)
        self.title_bar.tab_moved.connect(self._on_tab_moved)
        self.title_bar.tab_mute_toggled.connect(self._toggle_tab_mute)
        self.title_bar.tab_context_menu_requested.connect(self._on_tab_context_menu)
        self.title_bar.last_tab_closed.connect(self.close)

        self.top_bar.sidebar_button.clicked.connect(self._toggle_shortcuts_sidebar)
        self.top_bar.back_button.clicked.connect(self._navigate_back)
        self.top_bar.forward_button.clicked.connect(self._navigate_forward)
        self.top_bar.refresh_button.clicked.connect(self._reload_or_stop_page)
        self.top_bar.home_button.clicked.connect(self._navigate_home)
        self.top_bar.favourites_button.clicked.connect(self._toggle_favourites_sidebar)
        self.top_bar.downloads_button.clicked.connect(self._toggle_downloads_sidebar)
        self.top_bar.history_button.clicked.connect(self._toggle_history_sidebar)
        self.top_bar.menu_button.clicked.connect(self._toggle_menu_sidebar)
        self.top_bar.search_bar.line_edit.returnPressed.connect(self._navigate_from_search)
        self.top_bar.search_bar.favourite_toggled.connect(self._toggle_current_favourite)
        self.top_bar.search_bar.site_info_requested.connect(self._toggle_site_info_popover)
        self.top_bar.search_bar.reader_mode_toggled.connect(self._toggle_reader_mode)
        self.top_bar.search_bar.query_edited.connect(self._on_search_query_edited)
        self.top_bar.search_bar.focus_lost.connect(self._on_search_bar_focus_lost)
        self._suggestion_provider.suggestions_ready.connect(self._on_remote_suggestions_ready)
        self._search_suggestions.suggestion_activated.connect(self._on_suggestion_activated)
        self._search_suggestions.suggestion_filled.connect(self._on_suggestion_filled)
        self.favourites_store.changed.connect(self._sync_favourite_star)
        self.favourites_store.changed.connect(self._refresh_open_newtabs)
        self.shortcuts_store.changed.connect(self._refresh_open_newtabs)
        self._tracker_blocker.tracker_blocked.connect(self._on_tracker_blocked)
        self._tracker_blocker.settings_changed.connect(self._sync_privacy_ui)
        self._theme_store.changed.connect(self._on_theme_store_changed)
        self._search_engine_store.changed.connect(self._sync_search_engine_ui)
        self._search_engine_store.changed.connect(self._refresh_open_newtabs)
        self.menu_sidebar.set_tracker_blocking_status(self._tracker_blocker.is_enabled())
        self._sync_search_engine_ui()

        if self._profile is not None:
            self._profile.downloadRequested.connect(self._on_download_requested)

        self._setup_shortcuts()

        app = QGuiApplication.instance()
        if app is not None:
            app.installEventFilter(self)
            app.styleHints().colorSchemeChanged.connect(self._on_color_scheme_changed)

        self.apply_system_theme()
        if initial_urls:
            for url_arg in initial_urls:
                self._skip_next_tab_home = True
                try:
                    self.title_bar.add_tab("Incognito" if self._incognito else "New tab")
                finally:
                    self._skip_next_tab_home = False
                view = self.current_webview()
                if view is not None:
                    view.setUrl(resolve_url(url_arg, self._search_engine_store.current_engine()))
        elif not self._incognito and len(_OPEN_WINDOWS) == 1 and self._restore_saved_session():
            pass
        else:
            self.title_bar.add_tab("Incognito" if self._incognito else "New tab")
        self.setFocus()

    def _restore_saved_session(self) -> bool:
        saved_tabs, active_idx = SessionStore.load()
        if not saved_tabs:
            return False
        pinned_entries = [t for t in saved_tabs if t.get("pinned")]
        normal_entries = [t for t in saved_tabs if not t.get("pinned")]
        ordered = pinned_entries + normal_entries
        active_entry = saved_tabs[active_idx] if 0 <= active_idx < len(saved_tabs) else ordered[0]
        target_active = ordered.index(active_entry) if active_entry in ordered else 0

        for i, entry in enumerate(ordered):
            title = str(entry.get("title", "New tab"))
            url = str(entry.get("url", ""))
            is_pinned = bool(entry.get("pinned", False))
            self._skip_next_tab_home = True
            try:
                idx = self.title_bar.add_tab(title, activate=(i == target_active))
            finally:
                self._skip_next_tab_home = False
            if is_pinned:
                idx = self.title_bar.set_tab_pinned(idx, True)
            widget = self._view_at(idx)
            if isinstance(widget, QWebEngineView):
                if i == target_active:
                    widget.setUrl(QUrl(url))
                else:
                    self._lazy_urls[widget] = url
                    self.title_bar.set_tab_sleeping(idx, True)
        self.title_bar.select_tab(target_active)
        self._sync_toolbar_for_active_view()
        return True

    def _setup_shortcuts(self) -> None:
        bindings = [
            ("Ctrl+T", lambda: self.title_bar.add_tab("Incognito" if self._incognito else "New tab")),
            ("Ctrl+Shift+T", self._reopen_closed_tab),
            ("Ctrl+W", self._close_current_tab),
            ("Ctrl+L", self._focus_search_bar),
            ("Alt+D", self._focus_search_bar),
            ("Ctrl+F", self._open_find_bar),
            ("Ctrl+D", self._toggle_current_favourite),
            ("Ctrl+Tab", self._next_tab),
            ("Ctrl+Shift+Tab", self._prev_tab),
            ("Alt+Left", self._navigate_back),
            ("Alt+Right", self._navigate_forward),
            ("Ctrl+N", self._open_new_window),
            ("Ctrl+Shift+N", self._open_incognito_window),
            ("Ctrl+H", self._toggle_history_sidebar),
            ("Ctrl+J", self._toggle_downloads_sidebar),
            ("Ctrl+Shift+Del", self._clear_browsing_data),
            ("Ctrl++", self._zoom_in),
            ("Ctrl+=", self._zoom_in),
            ("Ctrl+-", self._zoom_out),
            ("Ctrl+0", self._zoom_reset),
            ("F11", self._toggle_fullscreen),
            ("Ctrl+P", self._print_current_page),
            ("Ctrl+S", self._save_current_page),
            ("Ctrl+U", self._view_page_source),
            ("Ctrl+R", self._reload_page),
            ("F5", self._reload_page),
            ("Ctrl+Shift+R", self._hard_reload_page),
            ("F12", self._toggle_devtools),
            ("Ctrl+Shift+I", self._toggle_devtools),
            ("Ctrl+Shift+L", self._toggle_split_view),
            ("Ctrl+Q", self.close),
        ]
        for n in range(1, 10):
            bindings.append((f"Ctrl+{n}", lambda num=n: self._select_tab_by_number(num)))
        self._shortcuts: list[QShortcut] = []
        for seq, handler in bindings:
            shortcut = QShortcut(QKeySequence(seq), self)
            shortcut.activated.connect(handler)
            self._shortcuts.append(shortcut)
        self._escape_fullscreen_shortcut = QShortcut(QKeySequence("Escape"), self)
        self._escape_fullscreen_shortcut.setEnabled(False)
        self._escape_fullscreen_shortcut.activated.connect(
            lambda: self._exit_video_fullscreen(trigger_page=True)
        )

    def _view_at(self, index: int) -> EmberWebEngineView | None:
        if 0 <= index < len(self._tab_views):
            return self._tab_views[index]
        return None

    def _index_of_view(self, view: QWidget | None) -> int:
        if view is None:
            return -1
        for i, v in enumerate(self._tab_views):
            if v is view:
                return i
        return -1

    def current_webview(self) -> QWebEngineView | None:
        if self._current_view is not None and self._current_view in self._tab_views:
            return self._current_view
        widget = self.web_stack.currentWidget()
        return widget if isinstance(widget, QWebEngineView) else None

    def _load_newtab_page(self, view: QWebEngineView) -> None:
        self._newtab_views.add(view)
        self._reader_tabs.discard(view)
        html_doc = _build_newtab_html(
            self._theme,
            self._search_engine_store.current_engine(),
            self.shortcuts_store.items(),
            self.favourites_store.items(),
            incognito=self._incognito,
        )
        view.setHtml(html_doc, QUrl(NEWTAB_URL))
        idx = self._index_of_view(view)
        if idx >= 0:
            self.title_bar.set_tab_title(idx, "Incognito" if self._incognito else "New tab")
            self.title_bar.set_tab_icon(idx, QIcon())
        if view is self.current_webview():
            line_edit = self.top_bar.search_bar.line_edit
            if not line_edit.hasFocus():
                line_edit.clear()
            self.top_bar.search_bar.set_site_security("")
            self.top_bar.search_bar.set_reader_mode(False)

    def _refresh_open_newtabs(self) -> None:
        for view in list(self._newtab_views):
            if view in self._tab_views:
                self._load_newtab_page(view)
            else:
                self._newtab_views.discard(view)

    def _on_newtab_navigate(self, view: QWebEngineView, query: str) -> None:
        self._newtab_views.discard(view)
        url = resolve_url(query, self._search_engine_store.current_engine())
        if url.toString() == NEWTAB_URL:
            self._load_newtab_page(view)
            return
        view.setUrl(url)
        view.setFocus()

    def _on_tab_added(self, _index: int) -> None:
        view = EmberWebEngineView(self.web_stack)
        view.set_theme(self._theme)
        page = EmberWebEnginePage(self._profile, view) if self._profile is not None else EmberWebEnginePage(view)
        page.auth_submitted.connect(
            lambda site, origin, user, pw, v=view: self._on_auth_submitted(v, site, origin, user, pw)
        )
        page.auto_auth_triggered.connect(
            lambda step, origin, v=view: self._on_auto_auth_triggered(v, step, origin)
        )
        page.newtab_navigate_requested.connect(
            lambda q, v=view: self._on_newtab_navigate(v, q)
        )
        page.newWindowRequested.connect(self._on_new_window_requested)
        page.windowCloseRequested.connect(lambda v=view: self._on_page_close_requested(v))
        page.linkHovered.connect(lambda url, v=view: self._on_view_link_hovered(v, url))
        page.recentlyAudibleChanged.connect(lambda _a, v=view: self._sync_tab_audio(v))
        page.audioMutedChanged.connect(lambda _m, v=view: self._sync_tab_audio(v))
        page.lifecycleStateChanged.connect(lambda _s, v=view: self._sync_tab_sleeping(v))
        page.findTextFinished.connect(lambda res, v=view: self._on_find_text_finished(v, res))
        page.fullScreenRequested.connect(lambda req, v=view: self._on_fullscreen_requested(v, req))
        page.permissionRequested.connect(lambda perm, v=view: self._on_permission_requested(v, perm))
        view.setPage(page)
        view.page().setBackgroundColor(self._theme.background)
        view.urlChanged.connect(lambda url, v=view: self._on_view_url_changed(v, url))
        view.titleChanged.connect(lambda title, v=view: self._on_view_title_changed(v, title))
        view.iconChanged.connect(lambda icon, v=view: self._on_view_icon_changed(v, icon))
        view.loadStarted.connect(lambda v=view: self._on_view_load_started(v))
        view.loadProgress.connect(lambda p, v=view: self._on_view_load_progress(v, p))
        view.loadFinished.connect(lambda ok, v=view: self._on_view_load_finished(v, ok))
        self._tab_views.append(view)
        self._tab_last_active[view] = time.monotonic()
        self.web_stack.addWidget(view)
        if not self._skip_next_tab_home:
            self._load_newtab_page(view)

    def _on_new_window_requested(self, request: QWebEngineNewWindowRequest) -> None:
        dest = request.destination()
        activate = dest != QWebEngineNewWindowRequest.DestinationType.InNewBackgroundTab
        self._skip_next_tab_home = True
        try:
            idx = self.title_bar.add_tab("New tab", activate=activate)
        finally:
            self._skip_next_tab_home = False

        widget = self._view_at(idx)
        if isinstance(widget, QWebEngineView):
            page = widget.page()
            if page is not None:
                request.openIn(page)

    def _on_page_close_requested(self, view: QWebEngineView) -> None:
        idx = self._index_of_view(view)
        if idx >= 0 and len(self._tab_views) > 1:
            self.title_bar.close_tab(idx)

    def _on_auto_auth_triggered(self, view: QWebEngineView, step: str, origin: str) -> None:
        now = time.time()
        view_id = id(view)
        if step == "full":
            self._auto_auth_attempts[("user", view_id, origin)] = now
            self._auto_auth_attempts[("pw", view_id, origin)] = now
        else:
            self._auto_auth_attempts[(step, view_id, origin)] = now

    def _try_auto_authenticate(self, view: QWebEngineView, url: QUrl) -> None:
        if self._incognito:
            return
        if self._index_of_view(view) < 0:
            return
        url_str = url.toString().strip()
        if not url_str:
            return
        entry = self.passwords_store.find_for_url(url_str)
        if entry is None or not entry.password:
            return

        parsed = urlparse(url_str)
        origin = f"{parsed.scheme}://{parsed.netloc}"
        now = time.time()
        cooldown = 45.0
        view_id = id(view)

        allow_user = (now - self._auto_auth_attempts.get(("user", view_id, origin), 0.0)) >= cooldown
        allow_pw = (now - self._auto_auth_attempts.get(("pw", view_id, origin), 0.0)) >= cooldown
        if not allow_user and not allow_pw:
            return

        js = _build_auto_auth_js(entry.username, entry.password, allow_user, allow_pw)
        view.page().runJavaScript(js)

    def _on_auth_submitted(
        self,
        view: QWebEngineView,
        site: str,
        origin: str,
        username: str,
        password: str,
    ) -> None:
        if self._incognito or not site or not password:
            return
        if self.passwords_store.has_exact(site, username, password):
            return
        now = time.time()
        sig = (site.lower(), username, password)
        if sig == self._last_prompt_sig and (now - self._last_prompt_at) < 3.0:
            return
        self._last_prompt_sig = sig
        self._last_prompt_at = now
        QTimer.singleShot(
            250,
            lambda v=view, s=site, o=origin, u=username, p=password: self._prompt_save_password(
                v, s, o, u, p
            ),
        )

    def _prompt_save_password(
        self,
        view: QWebEngineView,
        site: str,
        origin: str,
        username: str,
        password: str,
    ) -> None:
        if self._password_prompt_open or not self.isVisible():
            return
        if self.passwords_store.has_exact(site, username, password):
            return
        self._password_prompt_open = True
        try:
            is_update = self.passwords_store.has_account(site, username)
            dialog = SavePasswordDialog(site, username, password, is_update, self._theme, parent=self)
            if dialog.exec() == QDialog.DialogCode.Accepted:
                final_user, final_pw = dialog.credentials()
                if final_pw:
                    icon = None
                    if self._index_of_view(view) >= 0:
                        icon = view.icon()
                    self.passwords_store.save_entry(site, origin, final_user, final_pw, icon)
        finally:
            self._password_prompt_open = False

    def _sync_split_partner_indicator(self) -> None:
        if not self.web_container.is_split():
            self.title_bar.set_split_partner(None)
            return
        left, right = self.web_container.split_views()
        partner = right if self._current_view is left else left
        p_idx = self._index_of_view(partner)
        self.title_bar.set_split_partner(p_idx if p_idx >= 0 else None)

    def _wake_tab_view(self, view: EmberWebEngineView) -> None:
        idx = self._index_of_view(view)
        lazy_url = self._lazy_urls.pop(view, None)
        if lazy_url:
            if idx >= 0:
                self.title_bar.set_tab_sleeping(idx, False)
            view.setUrl(QUrl(lazy_url))
        page = view.page()
        if page is not None and page.lifecycleState() != QWebEnginePage.LifecycleState.Active:
            page.setLifecycleState(QWebEnginePage.LifecycleState.Active)
        if not lazy_url:
            self._apply_scrollbar_theme_to_view(view)
        self._tab_last_active[view] = time.monotonic()

    def _enter_split_view(self, left_index: int, right_index: int, focus_index: int | None = None) -> None:
        left_view = self._view_at(left_index)
        right_view = self._view_at(right_index)
        if left_view is None or right_view is None or left_view is right_view:
            return
        self._wake_tab_view(left_view)
        self._wake_tab_view(right_view)
        active_idx = right_index if focus_index is None else focus_index
        active_view = self._view_at(active_idx) or left_view
        self._current_view = active_view
        self.web_container.enter_split(left_view, right_view, active_view)
        if self.title_bar.active_index() != active_idx:
            self.title_bar.select_tab(active_idx)
        self._sync_split_partner_indicator()
        self._sync_toolbar_for_active_view()

    def _exit_split_view(self, target_view: EmberWebEngineView | None = None) -> None:
        if not self.web_container.is_split():
            return
        chosen = target_view if (target_view is not None and target_view in self._tab_views) else self._current_view
        if chosen is None and self._tab_views:
            chosen = self._tab_views[0]
        self.web_container.exit_split(list(self._tab_views), chosen)
        self._current_view = chosen
        self.title_bar.set_split_partner(None)

    def _swap_split_panes(self) -> None:
        if not self.web_container.is_split():
            return
        self.web_container.swap_split()
        self.web_container.set_split_active(self._current_view)
        self._sync_split_partner_indicator()

    def _focus_split_pane(self, view: EmberWebEngineView) -> None:
        if not self.web_container.is_split() or view is self._current_view:
            return
        left, right = self.web_container.split_views()
        if view is not left and view is not right:
            return
        self._current_view = view
        self.web_container.set_split_active(view)
        idx = self._index_of_view(view)
        if idx >= 0 and self.title_bar.active_index() != idx:
            self.title_bar.select_tab(idx)
        self._sync_split_partner_indicator()
        self._sync_toolbar_for_active_view()

    def _split_with_new_tab(self, left_index: int | None = None) -> None:
        base_idx = self.title_bar.active_index() if left_index is None else left_index
        if base_idx < 0:
            return
        new_idx = self.title_bar.add_tab("Incognito" if self._incognito else "New tab", activate=False)
        self._enter_split_view(base_idx, new_idx, focus_index=new_idx)

    def _toggle_split_view(self) -> None:
        self._set_active_sidebar(None)
        if self.web_container.is_split():
            self._exit_split_view(self._current_view)
            self._sync_toolbar_for_active_view()
            return
        cur = self.title_bar.active_index()
        if cur < 0:
            return
        count = len(self._tab_views)
        if count >= 2:
            other = cur + 1 if cur + 1 < count else cur - 1
            self._enter_split_view(cur, other, focus_index=cur)
        else:
            self._split_with_new_tab(cur)

    def _on_tab_closed(self, index: int) -> None:
        widget = self._view_at(index)
        if widget is None:
            return
        if self.web_container.is_split():
            left, right = self.web_container.split_views()
            if widget is left or widget is right:
                survivor = right if widget is left else left
                self._exit_split_view(survivor if isinstance(survivor, EmberWebEngineView) else None)
        self._tab_views.pop(index)
        lazy_url = self._lazy_urls.pop(widget, None)
        self._newtab_views.discard(widget)
        url_str = lazy_url or widget.url().toString().strip()
        title_str = widget.title().strip() or url_str
        parsed = urlparse(url_str)
        if parsed.scheme in ("http", "https") and parsed.netloc:
            self._closed_tabs.append((url_str, title_str))
            if len(self._closed_tabs) > 15:
                self._closed_tabs.pop(0)
        self._tab_last_active.pop(widget, None)
        self._loading_tabs.pop(widget, None)
        self._reader_tabs.discard(widget)
        if self._current_view is widget:
            self._current_view = None
        if (
            self._devtools_window is not None
            and self._devtools_window._inspected_page is widget.page()
        ):
            self._devtools_window.close()
        widget_id = id(widget)
        stale_keys = [k for k in self._auto_auth_attempts if k[1] == widget_id]
        for k in stale_keys:
            self._auto_auth_attempts.pop(k, None)
        if self.web_stack.indexOf(widget) >= 0:
            self.web_stack.removeWidget(widget)
        widget.deleteLater()
        if self.web_container.is_split():
            self._sync_split_partner_indicator()

    def _on_tab_moved(self, from_index: int, to_index: int) -> None:
        if not (0 <= from_index < len(self._tab_views)) or not (0 <= to_index < len(self._tab_views)):
            return
        widget = self._tab_views.pop(from_index)
        self._tab_views.insert(to_index, widget)
        if not self.web_container.is_split():
            was_current = widget is self.web_stack.currentWidget()
            if self.web_stack.indexOf(widget) >= 0:
                self.web_stack.removeWidget(widget)
            self.web_stack.insertWidget(to_index, widget)
            if was_current:
                self.web_stack.setCurrentWidget(widget)
        else:
            self._sync_split_partner_indicator()

    def _on_active_tab_changed(self, index: int) -> None:
        self._hide_search_suggestions()
        self._site_info_popover.hide()
        self._link_preview.hide_preview()
        now = time.monotonic()
        prev = self.current_webview()
        if prev is not None:
            self._tab_last_active[prev] = now

        target = self._view_at(index)
        if target is None:
            return

        if self.web_container.is_split():
            left, right = self.web_container.split_views()
            if target is left or target is right:
                self._current_view = target
                self.web_container.set_split_active(target)
                self._sync_split_partner_indicator()
            else:
                self._exit_split_view(target)
        else:
            self._current_view = target
            if self.web_stack.indexOf(target) >= 0:
                self.web_stack.setCurrentWidget(target)

        self._wake_tab_view(target)
        if self._find_bar.isVisible() and self._find_bar.line_edit.text():
            self._on_find_requested(self._find_bar.line_edit.text(), False)
        self._sync_toolbar_for_active_view()

    def _manage_tab_lifecycles(self) -> None:
        now = time.monotonic()
        current = self.current_webview()
        split_left, split_right = self.web_container.split_views()
        for i, view in enumerate(self._tab_views):
            if view in self._lazy_urls or view in self._newtab_views:
                continue
            if view is current or view is split_left or view is split_right:
                self._tab_last_active[view] = now
                continue
            page = view.page()
            if page is None:
                continue
            if page.recentlyAudible():
                self._tab_last_active[view] = now
                continue
            idle = now - self._tab_last_active.get(view, now)
            state = page.lifecycleState()
            is_pinned = self.title_bar.is_tab_pinned(i)
            if idle >= self.TAB_DISCARD_AFTER_SECONDS and not is_pinned:
                if state == QWebEnginePage.LifecycleState.Active:
                    page.setLifecycleState(QWebEnginePage.LifecycleState.Frozen)
                elif state == QWebEnginePage.LifecycleState.Frozen:
                    page.setLifecycleState(QWebEnginePage.LifecycleState.Discarded)
            elif idle >= self.TAB_FREEZE_AFTER_SECONDS:
                if state == QWebEnginePage.LifecycleState.Active:
                    page.setLifecycleState(QWebEnginePage.LifecycleState.Frozen)

    def _sync_tab_audio(self, view: QWebEngineView) -> None:
        idx = self._index_of_view(view)
        if idx < 0:
            return
        page = view.page()
        if page is None:
            return
        self.title_bar.set_tab_audio(idx, page.recentlyAudible(), page.isAudioMuted())

    def _sync_tab_sleeping(self, view: QWebEngineView) -> None:
        idx = self._index_of_view(view)
        if idx < 0:
            return
        page = view.page()
        if page is None:
            return
        is_sleeping = (
            view in self._lazy_urls
            or page.lifecycleState() != QWebEnginePage.LifecycleState.Active
        )
        self.title_bar.set_tab_sleeping(idx, is_sleeping)

    def _toggle_tab_mute(self, index: int) -> None:
        widget = self._view_at(index)
        if isinstance(widget, QWebEngineView):
            page = widget.page()
            if page is not None:
                page.setAudioMuted(not page.isAudioMuted())
                self._sync_tab_audio(widget)

    def _duplicate_tab(self, index: int) -> None:
        widget = self._view_at(index)
        if not isinstance(widget, QWebEngineView):
            return
        if widget in self._newtab_views:
            self.title_bar.add_tab("Incognito" if self._incognito else "New tab")
            return
        url_str = self._lazy_urls.get(widget) or widget.url().toString().strip()
        self._skip_next_tab_home = True
        try:
            self.title_bar.add_tab(widget.title() or "New tab")
        finally:
            self._skip_next_tab_home = False
        new_view = self.current_webview()
        if new_view is not None and url_str:
            new_view.setUrl(QUrl(url_str))

    def _unload_tab(self, index: int) -> None:
        widget = self._view_at(index)
        split_left, split_right = self.web_container.split_views()
        if (
            not isinstance(widget, QWebEngineView)
            or widget is self.current_webview()
            or widget is split_left
            or widget is split_right
        ):
            return
        page = widget.page()
        if page is None:
            return
        if page.lifecycleState() == QWebEnginePage.LifecycleState.Active:
            page.setLifecycleState(QWebEnginePage.LifecycleState.Frozen)
        if page.lifecycleState() == QWebEnginePage.LifecycleState.Frozen:
            page.setLifecycleState(QWebEnginePage.LifecycleState.Discarded)
        self._sync_tab_sleeping(widget)

    def _close_other_tabs(self, keep_index: int) -> None:
        for i in range(self.title_bar.tab_count() - 1, -1, -1):
            if i != keep_index and not self.title_bar.is_tab_pinned(i):
                self.title_bar.close_tab(i)

    def _close_tabs_to_right(self, from_index: int) -> None:
        for i in range(self.title_bar.tab_count() - 1, from_index, -1):
            if not self.title_bar.is_tab_pinned(i):
                self.title_bar.close_tab(i)

    def _reopen_closed_tab(self) -> None:
        if not self._closed_tabs:
            return
        url_str, title = self._closed_tabs.pop()
        self._skip_next_tab_home = True
        try:
            self.title_bar.add_tab(title or "New tab")
        finally:
            self._skip_next_tab_home = False
        view = self.current_webview()
        if view is not None:
            view.setUrl(QUrl(url_str))

    def _on_tab_context_menu(self, index: int, global_pos: QPoint) -> None:
        widget = self._view_at(index)
        if not isinstance(widget, QWebEngineView):
            return
        menu = QMenu(self)
        _style_context_menu(menu, self._theme)
        is_pinned = self.title_bar.is_tab_pinned(index)
        page = widget.page()
        is_muted = bool(page is not None and page.isAudioMuted())
        split_left, split_right = self.web_container.split_views()
        active_idx = self.title_bar.active_index()

        if self.web_container.is_split():
            swap_act = menu.addAction("Swap split panes")
            swap_act.triggered.connect(lambda _c=False: self._swap_split_panes())
            exit_split_act = menu.addAction("Exit split view\tCtrl+Shift+L")
            exit_split_act.triggered.connect(lambda _c=False: self._toggle_split_view())
            menu.addSeparator()
        elif index != active_idx and active_idx >= 0:
            split_act = menu.addAction("Open in split view")
            split_act.triggered.connect(lambda _c=False: self._enter_split_view(active_idx, index, focus_index=index))
            menu.addSeparator()
        else:
            split_new_act = menu.addAction("Split with new tab\tCtrl+Shift+L")
            split_new_act.triggered.connect(lambda _c=False: self._split_with_new_tab(index))
            menu.addSeparator()

        pin_act = menu.addAction("Unpin tab" if is_pinned else "Pin tab")
        pin_act.triggered.connect(lambda _c=False: self.title_bar.set_tab_pinned(index, not is_pinned))

        dup_act = menu.addAction("Duplicate tab")
        dup_act.triggered.connect(lambda _c=False: self._duplicate_tab(index))

        mute_act = menu.addAction("Unmute tab" if is_muted else "Mute tab")
        mute_act.triggered.connect(lambda _c=False: self._toggle_tab_mute(index))

        unload_act = menu.addAction("Unload tab (free RAM)")
        unload_act.setEnabled(
            widget is not self.current_webview()
            and widget is not split_left
            and widget is not split_right
            and widget not in self._lazy_urls
            and widget not in self._newtab_views
        )
        unload_act.triggered.connect(lambda _c=False: self._unload_tab(index))

        menu.addSeparator()

        reopen_act = menu.addAction("Reopen closed tab\tCtrl+Shift+T")
        reopen_act.setEnabled(bool(self._closed_tabs))
        reopen_act.triggered.connect(lambda _c=False: self._reopen_closed_tab())

        close_others_act = menu.addAction("Close other tabs")
        close_others_act.setEnabled(self.title_bar.tab_count() > 1)
        close_others_act.triggered.connect(lambda _c=False: self._close_other_tabs(index))

        close_right_act = menu.addAction("Close tabs to the right")
        close_right_act.setEnabled(index < self.title_bar.tab_count() - 1)
        close_right_act.triggered.connect(lambda _c=False: self._close_tabs_to_right(index))

        close_act = menu.addAction("Close tab")
        close_act.triggered.connect(lambda _c=False: self.title_bar.close_tab(index))

        self._tab_context_menu = menu

        def _cleanup(m: QMenu = menu) -> None:
            if self._tab_context_menu is m:
                self._tab_context_menu = None
            m.deleteLater()

        menu.aboutToHide.connect(_cleanup)
        menu.popup(global_pos)

    def _close_current_tab(self) -> None:
        idx = self.title_bar.active_index()
        if idx >= 0:
            self.title_bar.close_tab(idx)

    def _next_tab(self) -> None:
        count = self.title_bar.tab_count()
        if count > 1:
            self.title_bar.select_tab((self.title_bar.active_index() + 1) % count)

    def _prev_tab(self) -> None:
        count = self.title_bar.tab_count()
        if count > 1:
            self.title_bar.select_tab((self.title_bar.active_index() - 1) % count)

    def _select_tab_by_number(self, num: int) -> None:
        count = self.title_bar.tab_count()
        if count <= 0:
            return
        idx = count - 1 if num == 9 else min(num - 1, count - 1)
        self.title_bar.select_tab(idx)

    def _focus_search_bar(self) -> None:
        line_edit = self.top_bar.search_bar.line_edit
        line_edit.setFocus(Qt.FocusReason.ShortcutFocusReason)
        line_edit.selectAll()

    def _on_view_link_hovered(self, view: QWebEngineView, url: str) -> None:
        if view is self.current_webview() and not self._video_fullscreen_active:
            self._link_preview.show_url(url, self.web_container)

    def _on_view_load_started(self, view: QWebEngineView) -> None:
        self._loading_tabs[view] = 10
        self._reader_tabs.discard(view)
        if view is self.current_webview():
            self.web_container.set_load_progress(10)
            self.top_bar.refresh_button.set_kind("stop")
            self.top_bar.search_bar.set_reader_mode(False)

    def _on_view_load_progress(self, view: QWebEngineView, progress: int) -> None:
        self._loading_tabs[view] = progress
        if view is self.current_webview():
            self.web_container.set_load_progress(progress)

    def _on_find_text_finished(self, view: QWebEngineView, result: QWebEngineFindTextResult) -> None:
        if view is self.current_webview() and self._find_bar.isVisible():
            self._find_bar.set_match_result(result.activeMatch(), result.numberOfMatches())

    def _open_find_bar(self) -> None:
        self._hide_search_suggestions()
        self._site_info_popover.hide()
        self._set_active_sidebar(None)
        self._find_bar.open_bar(self.web_container)

    def _on_find_requested(self, text: str, backward: bool) -> None:
        view = self.current_webview()
        if view is None:
            return
        page = view.page()
        if page is None:
            return
        if backward:
            page.findText(text, QWebEnginePage.FindFlag.FindBackward)
        else:
            page.findText(text)

    def _on_find_closed(self) -> None:
        view = self.current_webview()
        if view is not None:
            page = view.page()
            if page is not None:
                page.findText("")
            view.setFocus()

    def _on_fullscreen_requested(self, view: QWebEngineView, request: QWebEngineFullScreenRequest) -> None:
        if view is not self.current_webview():
            request.reject()
            return
        request.accept()
        if request.toggleOn():
            if not self._video_fullscreen_active:
                active_sidebar = None
                for name, bar in (
                    ("favourites", self.favourites_sidebar),
                    ("downloads", self.downloads_sidebar),
                    ("history", self.history_sidebar),
                    ("passwords", self.passwords_sidebar),
                    ("privacy", self.privacy_sidebar),
                    ("themes", self.themes_sidebar),
                    ("search_engine", self.search_engine_sidebar),
                    ("menu", self.menu_sidebar),
                ):
                    if bar.isVisible():
                        active_sidebar = name
                        break
                self._pre_video_fullscreen_state = {
                    "was_maximized": self.isMaximized(),
                    "was_fullscreen": self.isFullScreen(),
                    "shortcuts_visible": self.shortcuts_sidebar.isVisible(),
                    "active_sidebar": active_sidebar,
                }
                self._video_fullscreen_active = True
                self._escape_fullscreen_shortcut.setEnabled(True)
                if self.web_container.is_split():
                    self._exit_split_view(view)
                self._hide_search_suggestions()
                self._site_info_popover.hide()
                self._link_preview.hide_preview()
                self._find_bar.close_bar()
                self._pill_tooltip.hide_for()
                self.title_bar.setVisible(False)
                self.top_bar.setVisible(False)
                self.shortcuts_sidebar.setVisible(False)
                self._set_active_sidebar(None)
                self._content_layout.setContentsMargins(0, 0, 0, 0)
                self._content_layout.setSpacing(0)
                self.showFullScreen()
        elif self._video_fullscreen_active:
            self._exit_video_fullscreen(trigger_page=False)

    def _exit_video_fullscreen(self, trigger_page: bool = False) -> None:
        if not self._video_fullscreen_active:
            return
        self._video_fullscreen_active = False
        self._escape_fullscreen_shortcut.setEnabled(False)
        if trigger_page:
            view = self.current_webview()
            if view is not None and view.page() is not None:
                view.page().triggerAction(QWebEnginePage.WebAction.ExitFullScreen)
        state = self._pre_video_fullscreen_state
        self._pre_video_fullscreen_state = {}
        self.title_bar.setVisible(True)
        self.top_bar.setVisible(True)
        self._content_layout.setContentsMargins(10, 10, 10, 10)
        self._content_layout.setSpacing(10)
        if state.get("shortcuts_visible"):
            self.shortcuts_sidebar.setVisible(True)
            self.top_bar.sidebar_button.set_active(True)
        active_sidebar = state.get("active_sidebar")
        if isinstance(active_sidebar, str):
            self._set_active_sidebar(active_sidebar)
        if state.get("was_fullscreen"):
            self.showFullScreen()
        elif state.get("was_maximized"):
            self.showMaximized()
        else:
            self.showNormal()

    def _on_permission_requested(self, _view: QWebEngineView, permission: QWebEnginePermission) -> None:
        labels = {
            QWebEnginePermission.PermissionType.MediaAudioCapture: "microphone",
            QWebEnginePermission.PermissionType.MediaVideoCapture: "camera",
            QWebEnginePermission.PermissionType.MediaAudioVideoCapture: "camera and microphone",
            QWebEnginePermission.PermissionType.DesktopVideoCapture: "screen sharing",
            QWebEnginePermission.PermissionType.DesktopAudioVideoCapture: "screen and audio sharing",
            QWebEnginePermission.PermissionType.MouseLock: "mouse pointer lock",
            QWebEnginePermission.PermissionType.Notifications: "notifications",
            QWebEnginePermission.PermissionType.Geolocation: "location",
            QWebEnginePermission.PermissionType.ClipboardReadWrite: "clipboard",
            QWebEnginePermission.PermissionType.LocalFontsAccess: "local fonts",
        }
        host = permission.origin().host() or permission.origin().toString() or "This site"
        label = labels.get(permission.permissionType(), "requested feature")
        dialog = SitePermissionDialog(host, label, self._theme, parent=self)
        if dialog.exec() == QDialog.DialogCode.Accepted:
            permission.grant()
        else:
            permission.deny()

    def _toggle_site_info_popover(self) -> None:
        if self._site_info_popover.isVisible():
            self._site_info_popover.hide()
            return
        view = self.current_webview()
        if view is None:
            return
        url = view.url()
        host = url.host().lower()
        global_on = self._tracker_blocker.is_enabled()
        site_protected = not self._tracker_blocker.is_site_allowed(host) if host else True
        self._hide_search_suggestions()
        self._site_info_popover.open_for(
            self.top_bar.search_bar.site_info_button,
            url,
            global_on,
            site_protected,
        )

    def _clear_site_cookies(self, host: str) -> None:
        clean_host = host.strip().lower().removeprefix("www.")
        base = _base_domain(clean_host)
        if self._profile is not None:
            cookie_store = self._profile.cookieStore()
            if cookie_store is not None:
                def _on_cookie(cookie: QNetworkCookie) -> None:
                    dom = cookie.domain().lstrip(".").lower()
                    if dom == clean_host or (base and (dom == base or dom.endswith(f".{base}"))):
                        cookie_store.deleteCookie(cookie)

                cookie_store.cookieAdded.connect(_on_cookie)
                cookie_store.loadAllCookies()

                def _detach() -> None:
                    try:
                        cookie_store.cookieAdded.disconnect(_on_cookie)
                    except (TypeError, RuntimeError):
                        pass

                QTimer.singleShot(350, _detach)

        view = self.current_webview()
        if view is not None and view.page() is not None:
            view.page().runJavaScript(
                "try { localStorage.clear(); sessionStorage.clear(); } catch(e) {}",
                QWebEngineScript.ScriptWorldId.ApplicationWorld,
            )

    def _toggle_reader_mode(self) -> None:
        view = self.current_webview()
        if view is None or view.page() is None:
            return
        url = view.url()
        if url.scheme().lower() not in ("http", "https"):
            return
        if view in self._reader_tabs:
            self._reader_tabs.discard(view)
            self.top_bar.search_bar.set_reader_mode(False)
            view.reload()
        else:
            self._reader_tabs.add(view)
            self.top_bar.search_bar.set_reader_mode(True)
            view.page().runJavaScript(
                _build_reader_mode_js(self._theme),
                QWebEngineScript.ScriptWorldId.ApplicationWorld,
            )

    def _toggle_devtools(self) -> None:
        if self._devtools_window is not None:
            self._devtools_window.close()
            self._devtools_window = None
            return
        view = self.current_webview()
        if view is None or view.page() is None:
            return
        win = DevToolsWindow(view.page(), parent=None)
        win.closed.connect(self._on_devtools_closed)
        self._devtools_window = win
        self._set_active_sidebar(None)
        win.show()

    def _on_devtools_closed(self) -> None:
        self._devtools_window = None

    def _apply_saved_zoom_for_view(self, view: QWebEngineView) -> None:
        host = view.url().host().lower()
        if not host:
            return
        saved = self._zoom_store.factor_for(host)
        if abs(view.zoomFactor() - saved) > 0.005:
            view.setZoomFactor(saved)
        if view is self.current_webview():
            self.menu_sidebar.set_zoom_percent(round(saved * 100))

    def _on_view_url_changed(self, view: QWebEngineView, url: QUrl) -> None:
        url_str = url.toString().strip()
        is_newtab = url_str.rstrip("/") == NEWTAB_URL
        if not is_newtab:
            self._newtab_views.discard(view)
        host = url.host().lower()
        if host and not is_newtab:
            self._blocked_by_host[host] = {}
        if url_str and not is_newtab and not self._incognito:
            self.history_store.record(url_str, view.title(), view.icon())
            QTimer.singleShot(
                400,
                lambda v=view, u=QUrl(url): self._try_auto_authenticate(v, u),
            )
        if view is self.current_webview():
            line_edit = self.top_bar.search_bar.line_edit
            if not line_edit.hasFocus():
                line_edit.setText("" if is_newtab else url_str)
            self.top_bar.search_bar.set_site_security("" if is_newtab else url.scheme())
            self._sync_nav_buttons(view)
            self._sync_favourite_star()
            if self.privacy_sidebar.isVisible():
                self._sync_privacy_ui()
        if not is_newtab:
            self._apply_saved_zoom_for_view(view)

    def _on_view_title_changed(self, view: QWebEngineView, title: str) -> None:
        index = self._index_of_view(view)
        if index >= 0:
            self.title_bar.set_tab_title(index, title)
        url_str = view.url().toString().strip()
        if url_str and url_str.rstrip("/") != NEWTAB_URL and not self._incognito:
            self.history_store.update_title(url_str, title)

    def _on_view_icon_changed(self, view: QWebEngineView, icon: QIcon) -> None:
        index = self._index_of_view(view)
        if index >= 0:
            self.title_bar.set_tab_icon(index, icon)
        url = view.url().toString().strip()
        if url and url.rstrip("/") != NEWTAB_URL:
            if not self._incognito:
                self.history_store.update_icon(url, icon)
            self.passwords_store.update_icon(url, icon)
            self.shortcuts_store.update_icon(url, icon)
            if self.favourites_store.is_favourite(url):
                self.favourites_store.update_icon(url, icon)

    def _on_view_load_finished(self, view: QWebEngineView, ok: bool) -> None:
        self._loading_tabs.pop(view, None)
        if view is self.current_webview():
            self.web_container.set_load_progress(0)
            self.top_bar.refresh_button.set_kind("refresh")
            self._sync_nav_buttons(view)
            self.top_bar.search_bar.set_site_security(view.url().scheme())
        if ok:
            self._apply_scrollbar_theme_to_view(view, force=True)
            self._apply_saved_zoom_for_view(view)
            self._try_auto_authenticate(view, view.url())

    def _sync_toolbar_for_active_view(self) -> None:
        view = self.current_webview()
        line_edit = self.top_bar.search_bar.line_edit
        if view is None:
            line_edit.clear()
            self.top_bar.back_button.setEnabled(False)
            self.top_bar.forward_button.setEnabled(False)
            self.top_bar.refresh_button.set_kind("refresh")
            self.web_container.set_load_progress(0)
            self.top_bar.search_bar.set_favourited(False)
            self.top_bar.search_bar.set_site_security("")
            self.top_bar.search_bar.set_reader_mode(False)
            return

        url = view.url()
        url_str = self._lazy_urls.get(view) or url.toString()
        is_newtab = view in self._newtab_views or url_str.rstrip("/") == NEWTAB_URL
        if not line_edit.hasFocus():
            line_edit.setText("" if is_newtab else url_str)
        self.top_bar.search_bar.set_site_security("" if is_newtab else QUrl(url_str).scheme())
        self.top_bar.search_bar.set_reader_mode(view in self._reader_tabs)
        progress = self._loading_tabs.get(view, 0)
        self.web_container.set_load_progress(progress)
        self.top_bar.refresh_button.set_kind("stop" if 0 < progress < 100 else "refresh")
        self._sync_nav_buttons(view)
        self._sync_favourite_star()
        self.menu_sidebar.set_zoom_percent(round(view.zoomFactor() * 100))
        if self.privacy_sidebar.isVisible():
            self._sync_privacy_ui()

    def _sync_favourite_star(self) -> None:
        view = self.current_webview()
        url = view.url().toString() if view is not None else ""
        self.top_bar.search_bar.set_favourited(self.favourites_store.is_favourite(url))

    def _toggle_current_favourite(self) -> None:
        view = self.current_webview()
        if view is None:
            return
        url = view.url().toString().strip()
        if not url:
            return
        title = view.title().strip() or url
        self.favourites_store.toggle(title, url, view.icon())

    def _toggle_shortcuts_sidebar(self) -> None:
        visible = not self.shortcuts_sidebar.isVisible()
        self.shortcuts_sidebar.setVisible(visible)
        self.top_bar.sidebar_button.set_active(visible)
        if self._search_suggestions.isVisible():
            QTimer.singleShot(0, self._search_suggestions.reposition)
        if self._find_bar.isVisible():
            QTimer.singleShot(0, self._find_bar.reposition)

    def _add_current_page_to_shortcuts(self) -> None:
        view = self.current_webview()
        if view is None:
            return
        url = view.url().toString().strip()
        if not url:
            return
        title = view.title().strip() or url
        self.shortcuts_store.add(title, url, view.icon())

    def _set_active_sidebar(self, name: str | None) -> None:
        show_fav = name == "favourites"
        show_dl = name == "downloads"
        show_hist = name == "history"
        show_pw = name == "passwords"
        show_priv = name == "privacy"
        show_themes = name == "themes"
        show_engine = name == "search_engine"
        show_menu = name == "menu"
        self.favourites_sidebar.setVisible(show_fav)
        self.downloads_sidebar.setVisible(show_dl)
        self.history_sidebar.setVisible(show_hist)
        self.passwords_sidebar.setVisible(show_pw)
        self.privacy_sidebar.setVisible(show_priv)
        self.themes_sidebar.setVisible(show_themes)
        self.search_engine_sidebar.setVisible(show_engine)
        self.menu_sidebar.setVisible(show_menu)
        self.top_bar.favourites_button.set_active(show_fav)
        self.top_bar.downloads_button.set_active(show_dl)
        self.top_bar.history_button.set_active(show_hist)
        self.top_bar.menu_button.set_active(
            show_menu or show_pw or show_priv or show_themes or show_engine
        )
        if self._find_bar.isVisible():
            QTimer.singleShot(0, self._find_bar.reposition)

    def _sync_search_engine_ui(self) -> None:
        engine = self._search_engine_store.current_engine()
        self.menu_sidebar.set_search_engine_name(engine.name)
        self.top_bar.search_bar.set_engine_name(engine.name)

    def _on_theme_selected(self, key: str) -> None:
        self._theme_store.set_preset(key)

    def _on_theme_mode_selected(self, mode: str) -> None:
        self._theme_store.set_mode(mode)

    def _on_theme_store_changed(self, _key: str) -> None:
        self.apply_system_theme()

    def _open_privacy_sidebar(self) -> None:
        self._sync_privacy_ui()
        self._set_active_sidebar("privacy")

    def _on_tracker_blocked(self, first_party_host: str, blocked_host: str, category: str) -> None:
        fp = first_party_host.lower()
        bucket = self._blocked_by_host.setdefault(fp, {})
        key = (blocked_host, category)
        bucket[key] = bucket.get(key, 0) + 1
        if self.privacy_sidebar.isVisible():
            view = self.current_webview()
            current_host = view.url().host().lower() if view is not None else ""
            if current_host == fp or not current_host:
                self._sync_privacy_ui()

    def _on_tracker_blocking_toggled(self, enabled: bool) -> None:
        self._tracker_blocker.set_enabled(enabled)
        self._reload_page()

    def _on_site_tracker_toggled(self, host: str, protect_site: bool) -> None:
        self._tracker_blocker.set_site_allowed(host, not protect_site)
        self._reload_page()

    def _sync_privacy_ui(self) -> None:
        self.menu_sidebar.set_tracker_blocking_status(self._tracker_blocker.is_enabled())
        view = self.current_webview()
        host = view.url().host().lower() if view is not None else ""
        blocked = self._blocked_by_host.get(host, {}) if host else {}
        self.privacy_sidebar.refresh_state(host, blocked)

    def _toggle_favourites_sidebar(self) -> None:
        self._set_active_sidebar(None if self.favourites_sidebar.isVisible() else "favourites")

    def _toggle_downloads_sidebar(self) -> None:
        self._set_active_sidebar(None if self.downloads_sidebar.isVisible() else "downloads")

    def _open_history_sidebar(self) -> None:
        self.history_sidebar.reset_to_first_page()
        self._set_active_sidebar("history")

    def _toggle_history_sidebar(self) -> None:
        if self.history_sidebar.isVisible():
            self._set_active_sidebar(None)
        else:
            self._open_history_sidebar()

    def _toggle_menu_sidebar(self) -> None:
        if self.menu_sidebar.isVisible():
            self._set_active_sidebar(None)
        else:
            self._refresh_default_browser_status()
            view = self.current_webview()
            if view is not None:
                self.menu_sidebar.set_zoom_percent(round(view.zoomFactor() * 100))
            self._set_active_sidebar("menu")

    def _refresh_default_browser_status(self) -> None:
        self.menu_sidebar.set_is_default_browser(is_default_browser())

    def _set_as_default_browser(self) -> None:
        is_default = set_as_default_browser()
        for win in _OPEN_WINDOWS:
            win.menu_sidebar.set_is_default_browser(is_default)

    def _menu_new_tab(self) -> None:
        self.title_bar.add_tab("Incognito" if self._incognito else "New tab")
        self._set_active_sidebar(None)

    def _open_new_window(self) -> None:
        win = EmberWindow(incognito=False)
        win.show()
        self._set_active_sidebar(None)

    def _open_incognito_window(self) -> None:
        win = EmberWindow(incognito=True)
        win.show()
        self._set_active_sidebar(None)

    def _clear_browsing_data(self) -> None:
        dialog = ClearBrowsingDataDialog(self._theme, parent=self)
        if dialog.exec() != QDialog.DialogCode.Accepted:
            return
        self.history_store.clear()
        if self._profile is not None:
            self._profile.clearHttpCache()
            cookie_store = self._profile.cookieStore()
            if cookie_store is not None:
                cookie_store.deleteAllCookies()

    def _set_zoom(self, factor: float) -> None:
        view = self.current_webview()
        if view is None:
            return
        clamped = max(0.25, min(3.0, round(factor, 2)))
        view.setZoomFactor(clamped)
        host = view.url().host().lower()
        if host and not self._incognito:
            self._zoom_store.set_factor(host, clamped)
        self.menu_sidebar.set_zoom_percent(round(clamped * 100))

    def _zoom_in(self) -> None:
        view = self.current_webview()
        if view is not None:
            self._set_zoom(view.zoomFactor() + 0.1)

    def _zoom_out(self) -> None:
        view = self.current_webview()
        if view is not None:
            self._set_zoom(view.zoomFactor() - 0.1)

    def _zoom_reset(self) -> None:
        self._set_zoom(1.0)

    def _toggle_fullscreen(self) -> None:
        if self.isFullScreen():
            self.showNormal()
        else:
            self.showFullScreen()

    def _print_current_page(self) -> None:
        view = self.current_webview()
        if view is None:
            return
        DOWNLOADS_DIR.mkdir(parents=True, exist_ok=True)
        safe_title = "".join(c if c.isalnum() or c in (" ", "-", "_") else "_" for c in (view.title() or "page")).strip() or "page"
        out_path = DOWNLOADS_DIR / f"{safe_title}.pdf"
        counter = 1
        while out_path.exists():
            out_path = DOWNLOADS_DIR / f"{safe_title} ({counter}).pdf"
            counter += 1
        view.page().printToPdf(str(out_path))
        self._set_active_sidebar(None)

    def _save_current_page(self) -> None:
        view = self.current_webview()
        if view is None:
            return
        DOWNLOADS_DIR.mkdir(parents=True, exist_ok=True)
        safe_title = "".join(c if c.isalnum() or c in (" ", "-", "_") else "_" for c in (view.title() or "page")).strip() or "page"
        out_path = DOWNLOADS_DIR / f"{safe_title}.html"
        counter = 1
        while out_path.exists():
            out_path = DOWNLOADS_DIR / f"{safe_title} ({counter}).html"
            counter += 1
        view.page().save(str(out_path))
        self._set_active_sidebar(None)

    def _view_page_source(self) -> None:
        view = self.current_webview()
        if view is None:
            return
        url = view.url().toString().strip()
        if not url or url.startswith("view-source:"):
            return
        self._skip_next_tab_home = True
        try:
            self.title_bar.add_tab("Source")
        finally:
            self._skip_next_tab_home = False
        new_view = self.current_webview()
        if new_view is not None:
            new_view.setUrl(QUrl(f"view-source:{url}"))
        self._set_active_sidebar(None)

    def _on_download_requested(self, download: QWebEngineDownloadRequest) -> None:
        page = download.page()
        if page is not None:
            owns_page = any(v.page() is page for v in self._tab_views)
            if not owns_page:
                return
        self.downloads_store.add_download(download)
        self._set_active_sidebar("downloads")

    def _open_downloaded_file(self, file_path: str) -> None:
        if file_path and Path(file_path).exists():
            QDesktopServices.openUrl(QUrl.fromLocalFile(file_path))

    def _show_downloaded_in_folder(self, file_path: str) -> None:
        target = Path(file_path).parent if file_path else DOWNLOADS_DIR
        if not target.is_dir():
            target = DOWNLOADS_DIR
        if target.is_dir():
            QDesktopServices.openUrl(QUrl.fromLocalFile(str(target)))

    def _open_url_in_current_tab(self, url: str) -> None:
        view = self.current_webview()
        if view is not None:
            view.setUrl(QUrl(url))
            view.setFocus()

    def _sync_nav_buttons(self, view: QWebEngineView) -> None:
        history = view.history()
        self.top_bar.back_button.setEnabled(history.canGoBack())
        self.top_bar.forward_button.setEnabled(history.canGoForward())

    def _navigate_back(self) -> None:
        view = self.current_webview()
        if view is not None:
            view.back()

    def _navigate_forward(self) -> None:
        view = self.current_webview()
        if view is not None:
            view.forward()

    def _reload_page(self) -> None:
        view = self.current_webview()
        if view is not None:
            view.reload()

    def _reload_or_stop_page(self) -> None:
        view = self.current_webview()
        if view is None:
            return
        if self.top_bar.refresh_button.kind() == "stop":
            view.stop()
        else:
            view.reload()

    def _hard_reload_page(self) -> None:
        view = self.current_webview()
        if view is not None and view.page() is not None:
            view.page().triggerAction(QWebEnginePage.WebAction.ReloadAndBypassCache)

    def _navigate_home(self) -> None:
        view = self.current_webview()
        if view is not None:
            self._load_newtab_page(view)

    def _navigate_from_search(self) -> None:
        self._hide_search_suggestions()
        view = self.current_webview()
        if view is None:
            return
        line_edit = self.top_bar.search_bar.line_edit
        url = resolve_url(line_edit.text(), self._search_engine_store.current_engine())
        line_edit.clearFocus()
        if url.toString() == NEWTAB_URL:
            self._load_newtab_page(view)
        else:
            self._newtab_views.discard(view)
            view.setUrl(url)
        view.setFocus()

    def _hide_search_suggestions(self) -> None:
        self._suggestion_provider.cancel()
        self._search_suggestions.clear_and_hide()

    def _on_search_query_edited(self, text: str) -> None:
        self._typed_search_query = text
        stripped = text.strip()
        if not stripped:
            self._hide_search_suggestions()
            return

        if stripped.startswith("!"):
            self._suggestion_provider.cancel()
            self._refresh_search_suggestions(stripped, [])
            return

        engine_key = self._search_engine_store.current_engine().key
        cached = self._suggestion_provider.cached_for(stripped, engine_key)
        self._refresh_search_suggestions(stripped, cached or [])
        if cached is None:
            self._suggestion_provider.request(stripped, engine_key)
        else:
            self._suggestion_provider.cancel()

    def _on_remote_suggestions_ready(self, query: str, items: list[str]) -> None:
        if not self.top_bar.search_bar.line_edit.hasFocus():
            return
        if self._typed_search_query.strip() != query:
            return
        self._refresh_search_suggestions(query, items)

    @staticmethod
    def _format_suggestion_url(url: str) -> str:
        parsed = urlparse(url)
        host = parsed.netloc.removeprefix("www.")
        path = parsed.path.rstrip("/")
        display = f"{host}{path}" if host else url
        if len(display) > 58:
            display = display[:55] + "..."
        return display

    def _build_local_suggestions(self, query: str, limit: int = 3) -> list[SearchSuggestion]:
        if self._incognito:
            return []
        q = query.lower()
        scored: list[tuple[int, float, SearchSuggestion]] = []
        seen_urls: set[str] = set()

        for fav in self.favourites_store.items():
            norm = _normalize_url(fav.url)
            if norm in seen_urls:
                continue
            host = urlparse(fav.url).netloc.lower().removeprefix("www.")
            title_l = fav.title.lower()
            url_l = fav.url.lower()
            score = 0
            if host.startswith(q) or title_l.startswith(q):
                score = 5
            elif q in host or q in title_l or q in url_l:
                score = 3
            if score > 0:
                seen_urls.add(norm)
                scored.append(
                    (
                        score,
                        0.0,
                        SearchSuggestion(
                            kind="favourite",
                            text=fav.title or host or fav.url,
                            url=fav.url,
                            subtitle=self._format_suggestion_url(fav.url),
                            icon_data=fav.icon_data,
                        ),
                    )
                )

        for entry in self.history_store.entries():
            norm = _normalize_url(entry.url)
            if norm in seen_urls:
                continue
            host = urlparse(entry.url).netloc.lower().removeprefix("www.")
            title_l = entry.title.lower()
            url_l = entry.url.lower()
            score = 0
            if host.startswith(q) or title_l.startswith(q):
                score = 4
            elif q in host or q in title_l or q in url_l:
                score = 2
            if score > 0:
                seen_urls.add(norm)
                scored.append(
                    (
                        score,
                        entry.visited_at,
                        SearchSuggestion(
                            kind="history",
                            text=entry.title or host or entry.url,
                            url=entry.url,
                            subtitle=self._format_suggestion_url(entry.url),
                            icon_data=entry.icon_data,
                        ),
                    )
                )

        scored.sort(key=lambda item: (item[0], item[1]), reverse=True)
        return [item[2] for item in scored[:limit]]

    @staticmethod
    def _build_bang_suggestions(query: str) -> list[SearchSuggestion]:
        stripped = query.strip()
        if not stripped.startswith("!"):
            return []
        matched = match_search_bang(stripped)
        if matched is not None:
            bang, bang_query = matched
            label = (
                f"Search {bang.name} for \"{bang_query}\""
                if bang_query
                else f"Open {bang.name}"
            )
            return [
                SearchSuggestion(
                    kind="bang",
                    text=label,
                    url=bang.build_url(bang_query),
                    subtitle=f"!{bang.keyword}",
                    icon_data=f"!{bang.keyword}",
                )
            ]

        prefix = stripped[1:].lower()
        results: list[SearchSuggestion] = []
        for bang in SEARCH_BANGS:
            if not prefix or bang.keyword.startswith(prefix) or prefix in bang.name.lower():
                results.append(
                    SearchSuggestion(
                        kind="bang",
                        text=bang.name,
                        url="",
                        subtitle=f"!{bang.keyword} <query>",
                        icon_data=f"!{bang.keyword}",
                    )
                )
                if len(results) >= 6:
                    break
        return results

    def _refresh_search_suggestions(self, query: str, remote_queries: list[str]) -> None:
        if query.startswith("!"):
            bangs = self._build_bang_suggestions(query)
            if not bangs:
                self._search_suggestions.clear_and_hide()
                return
            self._search_suggestions.set_suggestions(self.top_bar.search_bar, query, bangs)
            return

        local = self._build_local_suggestions(query, limit=3)
        combined: list[SearchSuggestion] = list(local)
        seen_search: set[str] = set()
        for q_text in remote_queries:
            key = q_text.strip().lower()
            if not key or key in seen_search:
                continue
            seen_search.add(key)
            combined.append(SearchSuggestion(kind="search", text=q_text))
            if len(combined) >= 8:
                break

        if not combined:
            self._search_suggestions.clear_and_hide()
            return
        self._search_suggestions.set_suggestions(self.top_bar.search_bar, query, combined)

    def _preview_suggestion_in_bar(self, item: SearchSuggestion | None) -> None:
        line_edit = self.top_bar.search_bar.line_edit
        if item is None:
            text = self._typed_search_query
        elif item.kind == "bang" and not item.url and item.icon_data:
            text = f"{item.icon_data} "
        elif item.kind == "bang" and item.url:
            text = self._typed_search_query
        elif item.kind != "search" and item.url:
            text = item.url
        else:
            text = item.text
        line_edit.setText(text)
        line_edit.setCursorPosition(len(text))

    def _handle_search_bar_key(self, event: QKeyEvent) -> bool:
        key = event.key()
        line_edit = self.top_bar.search_bar.line_edit
        if key == Qt.Key.Key_Down:
            if self._search_suggestions.isVisible():
                item = self._search_suggestions.step_selection(1)
                self._preview_suggestion_in_bar(item)
                return True
            if line_edit.text().strip():
                self._on_search_query_edited(line_edit.text())
                return True
            return False
        if key == Qt.Key.Key_Up:
            if self._search_suggestions.isVisible():
                item = self._search_suggestions.step_selection(-1)
                self._preview_suggestion_in_bar(item)
                return True
            return False
        if key == Qt.Key.Key_Tab:
            if self._search_suggestions.isVisible():
                item = (
                    self._search_suggestions.selected_suggestion()
                    or self._search_suggestions.first_suggestion()
                )
                if item is not None:
                    fill = item.url if item.kind != "search" and item.url else item.text
                    self._on_suggestion_filled(fill)
                    return True
            return False
        if key in (Qt.Key.Key_Return, Qt.Key.Key_Enter):
            if self._search_suggestions.isVisible():
                item = self._search_suggestions.selected_suggestion()
                if item is not None:
                    self._on_suggestion_activated(item)
                    return True
                self._hide_search_suggestions()
            return False
        if key == Qt.Key.Key_Escape:
            if self._search_suggestions.isVisible():
                if self._search_suggestions.selected_suggestion() is not None:
                    line_edit.setText(self._typed_search_query)
                    line_edit.setCursorPosition(len(self._typed_search_query))
                self._hide_search_suggestions()
                return True
            return False
        return False

    def _on_suggestion_activated(self, item: SearchSuggestion) -> None:
        if item.kind == "bang" and not item.url and item.icon_data:
            self._on_suggestion_filled(f"{item.icon_data} ")
            return
        self._hide_search_suggestions()
        view = self.current_webview()
        if view is None:
            return
        line_edit = self.top_bar.search_bar.line_edit
        if item.kind != "search" and item.url:
            target_url = QUrl(item.url)
            line_edit.setText(item.url)
        else:
            engine = self._search_engine_store.current_engine()
            target_url = QUrl(engine.build_search_url(item.text))
            line_edit.setText(item.text)
        line_edit.clearFocus()
        self._newtab_views.discard(view)
        view.setUrl(target_url)
        view.setFocus()

    def _on_search_bar_focus_lost(self) -> None:
        QTimer.singleShot(0, self._hide_suggestions_if_unfocused)

    def _hide_suggestions_if_unfocused(self) -> None:
        if not self.top_bar.search_bar.line_edit.hasFocus():
            self._hide_search_suggestions()

    def _on_suggestion_filled(self, text: str) -> None:
        self.top_bar.search_bar.set_query_text(text)
        self._on_search_query_edited(text)

    def _toggle_maximize(self) -> None:
        if self.isMaximized():
            self.showNormal()
        else:
            self.showMaximized()

    def _on_color_scheme_changed(self, _scheme: Qt.ColorScheme) -> None:
        self.apply_system_theme()

    def apply_system_theme(self) -> None:
        if self._applying_theme:
            return
        self._applying_theme = True
        try:
            app = QGuiApplication.instance()
            system_dark = is_system_dark_mode(app) if app is not None else False
            self._dark_mode = self._theme_store.effective_dark(system_dark)
            self._theme = self._theme_store.colors_for(self._dark_mode)
            self._update_appearance()
        finally:
            self._applying_theme = False

    def _apply_scrollbar_theme_to_view(self, view: QWebEngineView, force: bool = False) -> None:
        if view in self._lazy_urls:
            return
        page = view.page()
        if page is None or page.lifecycleState() != QWebEnginePage.LifecycleState.Active:
            return
        sig = _scrollbar_theme_colors(self._theme)
        if not force and getattr(view, "_scrollbar_theme_sig", None) == sig:
            return
        view._scrollbar_theme_sig = sig
        page.runJavaScript(
            _build_scrollbar_theme_js(self._theme),
            QWebEngineScript.ScriptWorldId.ApplicationWorld,
        )

    def _update_appearance(self) -> None:
        maximized_or_full = self.isMaximized() or self.isFullScreen()
        margin = 0 if maximized_or_full else 1
        self._root_layout.setContentsMargins(margin, margin, margin, margin)
        self._root.set_appearance(self._theme, maximized_or_full)
        self.content_area.set_appearance(self._theme, not maximized_or_full)
        self.web_container.set_theme(self._theme)
        self.shortcuts_sidebar.set_theme(self._theme)
        self.favourites_sidebar.set_theme(self._theme)
        self.downloads_sidebar.set_theme(self._theme)
        self.history_sidebar.set_theme(self._theme)
        self.passwords_sidebar.set_theme(self._theme)
        self.privacy_sidebar.set_theme(self._theme)
        self.themes_sidebar.set_theme(self._theme, self._dark_mode, self._theme_store.mode())
        self.search_engine_sidebar.set_theme(self._theme)
        self.menu_sidebar.set_theme(self._theme)
        self.menu_sidebar.set_theme_name(self._theme_store.current_preset().name)
        self.title_bar.set_theme(self._theme)
        self.top_bar.set_theme(self._theme)
        self._search_suggestions.set_theme(self._theme)
        self._find_bar.set_theme(self._theme)
        self._link_preview.set_theme(self._theme)
        self._site_info_popover.set_theme(self._theme)
        self._pill_tooltip.set_theme(self._theme)
        menu_qss = _menu_stylesheet(self._theme)
        if menu_qss != self._last_menu_qss:
            self._last_menu_qss = menu_qss
            self.setStyleSheet(menu_qss)
        _install_scrollbar_theme(self._profile, self._theme)
        for widget in self._tab_views:
            widget.set_theme(self._theme)
            widget.page().setBackgroundColor(self._theme.background)
            self._apply_scrollbar_theme_to_view(widget)
        self._refresh_open_newtabs()

    def _resize_edges_at(self, pos: QPoint) -> Qt.Edge | None:
        m = self.RESIZE_MARGIN
        w = self.width()
        h = self.height()

        edges: Qt.Edge | None = None
        if pos.x() <= m:
            edges = Qt.Edge.LeftEdge
        elif pos.x() >= w - m:
            edges = Qt.Edge.RightEdge

        if pos.y() <= m:
            edges = Qt.Edge.TopEdge if edges is None else edges | Qt.Edge.TopEdge
        elif pos.y() >= h - m:
            edges = Qt.Edge.BottomEdge if edges is None else edges | Qt.Edge.BottomEdge

        return edges

    @staticmethod
    def _cursor_for_edges(edges: Qt.Edge) -> Qt.CursorShape:
        left = bool(edges & Qt.Edge.LeftEdge)
        right = bool(edges & Qt.Edge.RightEdge)
        top = bool(edges & Qt.Edge.TopEdge)
        bottom = bool(edges & Qt.Edge.BottomEdge)

        if (left and top) or (right and bottom):
            return Qt.CursorShape.SizeFDiagCursor
        if (right and top) or (left and bottom):
            return Qt.CursorShape.SizeBDiagCursor
        if left or right:
            return Qt.CursorShape.SizeHorCursor
        return Qt.CursorShape.SizeVerCursor

    def _update_resize_cursor(self, edges: Qt.Edge | None) -> None:
        if edges is None:
            if self._resize_cursor_active:
                self.unsetCursor()
                self._resize_cursor_active = False
        else:
            shape = self._cursor_for_edges(edges)
            if not self._resize_cursor_active or self.cursor().shape() != shape:
                self.setCursor(shape)
                self._resize_cursor_active = True

    def eventFilter(self, watched: QObject, event: QEvent) -> bool:
        event_type = event.type()
        if event_type not in (
            QEvent.Type.MouseMove,
            QEvent.Type.HoverMove,
            QEvent.Type.MouseButtonPress,
            QEvent.Type.Leave,
        ):
            return False

        if not isinstance(watched, QWidget) or watched.window() is not self:
            return False

        if event_type == QEvent.Type.MouseButtonPress and isinstance(event, QMouseEvent):
            if self.web_container.is_split():
                left_v, right_v = self.web_container.split_views()
                for pane_v in (left_v, right_v):
                    if isinstance(pane_v, EmberWebEngineView) and (
                        watched is pane_v or pane_v.isAncestorOf(watched)
                    ):
                        self._focus_split_pane(pane_v)
                        break
            if (
                self._site_info_popover.isVisible()
                and watched is not self._site_info_popover
                and not self._site_info_popover.isAncestorOf(watched)
                and watched is not self.top_bar.search_bar.site_info_button
            ):
                self._site_info_popover.hide()
            search_bar = self.top_bar.search_bar
            in_suggestions = (
                watched is self._search_suggestions
                or self._search_suggestions.isAncestorOf(watched)
            )
            if in_suggestions and self._search_suggestions.isVisible():
                pos = (
                    event.position()
                    if watched is self._search_suggestions
                    else QPointF(watched.mapTo(self._search_suggestions, event.position().toPoint()))
                )
                if event.button() == Qt.MouseButton.LeftButton:
                    if self._search_suggestions.handle_left_press(pos):
                        event.accept()
                        return True
                elif self._search_suggestions.contains_card_point(pos):
                    event.accept()
                    return True
                self._hide_search_suggestions()
            in_search_ui = (
                watched is search_bar
                or search_bar.isAncestorOf(watched)
                or in_suggestions
            )
            if not in_search_ui:
                if self._search_suggestions.isVisible():
                    self._hide_search_suggestions()
                if search_bar.line_edit.hasFocus():
                    search_bar.line_edit.clearFocus()
                    if watched is not self.web_container and not self.web_container.isAncestorOf(watched):
                        self.setFocus()

        if self.isMaximized() or self.isFullScreen():
            if self._resize_cursor_active:
                self._update_resize_cursor(None)
            return False

        if event_type == QEvent.Type.MouseButtonPress and isinstance(event, QMouseEvent):
            if event.button() == Qt.MouseButton.LeftButton:
                if watched is not self.web_container and not self.web_container.isAncestorOf(watched):
                    pos = watched.mapTo(self, event.position().toPoint())
                    edges = self._resize_edges_at(pos)
                    if edges is not None:
                        handle = self.windowHandle()
                        if handle is not None and handle.startSystemResize(edges):
                            return True
        elif event_type in (QEvent.Type.MouseMove, QEvent.Type.HoverMove):
            if watched is self.web_container or self.web_container.isAncestorOf(watched):
                if self._resize_cursor_active:
                    self._update_resize_cursor(None)
                return False
            if QApplication.mouseButtons() == Qt.MouseButton.NoButton:
                if isinstance(event, (QMouseEvent, QHoverEvent)):
                    pos = watched.mapTo(self, event.position().toPoint())
                    self._update_resize_cursor(self._resize_edges_at(pos))
        elif event_type == QEvent.Type.Leave and watched is self:
            self._update_resize_cursor(None)

        return False

    def resizeEvent(self, event) -> None:
        self._pill_tooltip.hide_for()
        self._hide_search_suggestions()
        self._site_info_popover.hide()
        self._link_preview.hide_preview()
        if self._find_bar.isVisible():
            self._find_bar.reposition()
        super().resizeEvent(event)

    def changeEvent(self, event: QEvent) -> None:
        event_type = event.type()
        if event_type == QEvent.Type.WindowStateChange:
            self._pill_tooltip.hide_for()
            self._hide_search_suggestions()
            self._site_info_popover.hide()
            self._link_preview.hide_preview()
            self.title_bar.set_maximized(self.isMaximized())
            self._update_appearance()
            if self._find_bar.isVisible():
                QTimer.singleShot(0, self._find_bar.reposition)
        elif event_type == QEvent.Type.WindowDeactivate:
            self._pill_tooltip.hide_for()
            self._hide_search_suggestions()
            self._site_info_popover.hide()
            self._link_preview.hide_preview()
        elif event_type == QEvent.Type.ApplicationPaletteChange:
            self.apply_system_theme()
        elif event_type == QEvent.Type.WindowActivate:
            if self.menu_sidebar.isVisible():
                self._refresh_default_browser_status()
        super().changeEvent(event)


    def closeEvent(self, event) -> None:
        self._pill_tooltip.hide_for()
        self._hide_search_suggestions()
        self._site_info_popover.hide()
        self._link_preview.hide_preview()
        self._find_bar.close_bar()
        if self._devtools_window is not None:
            self._devtools_window.close()
            self._devtools_window = None
        if not self._incognito:
            session_tabs: list[dict[str, object]] = []
            for i, widget in enumerate(self._tab_views):
                if widget in self._newtab_views:
                    continue
                url_str = self._lazy_urls.get(widget) or widget.url().toString().strip()
                title_str = self.title_bar.tab_title(i) or widget.title().strip() or url_str
                session_tabs.append(
                    {
                        "url": url_str,
                        "title": title_str,
                        "pinned": self.title_bar.is_tab_pinned(i),
                    }
                )
            SessionStore.save(session_tabs, self.title_bar.active_index())
        if self.web_container.is_split():
            self._exit_split_view()
        self._lifecycle_timer.stop()
        self._tab_last_active.clear()
        self._lazy_urls.clear()
        self._loading_tabs.clear()
        self._reader_tabs.clear()
        self._newtab_views.clear()
        self.history_store.flush()
        self._tracker_blocker.flush()
        for widget in list(self._tab_views):
            if self.web_stack.indexOf(widget) >= 0:
                self.web_stack.removeWidget(widget)
            widget.deleteLater()
        self._tab_views.clear()
        self._current_view = None
        if self in _OPEN_WINDOWS:
            _OPEN_WINDOWS.remove(self)
        super().closeEvent(event)


def _flush_shared_stores() -> None:
    if _SHARED_TRACKER_BLOCKER is not None:
        _SHARED_TRACKER_BLOCKER.flush()
    for win in list(_OPEN_WINDOWS):
        win.history_store.flush()


def main() -> int:
    _configure_chromium_flags()
    app = QApplication(sys.argv)
    app.setApplicationName("Ember Browser")
    app.setApplicationDisplayName("Ember Browser")
    app.setDesktopFileName("ember-browser")
    app.aboutToQuit.connect(_flush_shared_stores)
    app_icon = _get_app_icon()
    if not app_icon.isNull():
        app.setWindowIcon(app_icon)
    args = sys.argv[1:]
    incognito = any(arg in ("--incognito", "--private", "-i") for arg in args)
    initial_urls = [arg for arg in args if arg and not arg.startswith("-")]
    window = EmberWindow(incognito=incognito, initial_urls=initial_urls or None)
    window.show()
    return app.exec()


if __name__ == "__main__":
    raise SystemExit(main())
