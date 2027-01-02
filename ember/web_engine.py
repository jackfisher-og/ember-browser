from __future__ import annotations

import html
import json
import os
import re
import threading
from dataclasses import dataclass
from pathlib import Path
from typing import TYPE_CHECKING
from urllib.parse import urlparse

from PyQt6.QtCore import QEvent, QObject, QRectF, QTimer, Qt, pyqtSignal
from PyQt6.QtGui import QPainter, QPainterPath, QPen, QRegion
from PyQt6.QtWidgets import QApplication, QMainWindow, QMenu, QSplitter, QStackedWidget, QVBoxLayout, QWidget

try:
    from PyQt6.QtWebEngineCore import (
        QWebEngineLoadingInfo,
        QWebEnginePage,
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

from .constants import (
    AUTH_MSG_PREFIX,
    AUTO_AUTH_MSG_PREFIX,
    CACHE_DIR,
    ERROR_ACTION_MSG_PREFIX,
    ERROR_PAGE_URL,
    IS_FLATPAK,
    NEWTAB_NAV_MSG_PREFIX,
    PRIVACY_PATH,
    PROFILE_DIR,
    base_domain,
    get_app_icon,
    normalize_url,
)
from .theme import LIGHT_THEME, ThemeColors, style_context_menu

if TYPE_CHECKING:
    from .stores import FavouriteItem, SearchEngine, ShortcutItem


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


def install_auth_detector(profile: QWebEngineProfile | None) -> None:
    if profile is None:
        return
    scripts = profile.scripts()
    if scripts is None or scripts.find("ember_auth_detector"):
        return
    script = QWebEngineScript()
    script.setName("ember_auth_detector")
    script.setInjectionPoint(QWebEngineScript.InjectionPoint.DocumentReady)
    script.setWorldId(QWebEngineScript.ScriptWorldId.ApplicationWorld)
    # Main frame only to avoid spinning up ApplicationWorld V8 contexts in every iframe.
    script.setRunsOnSubFrames(False)
    script.setSourceCode(AUTH_DETECTOR_JS)
    scripts.insert(script)


SCROLLBAR_SCRIPT_NAME = "ember_scrollbar_theme"


def scrollbar_theme_colors(theme: ThemeColors) -> tuple[str, str, str]:
    handle = theme.tab_separator.name()
    hover = theme.muted_foreground.name()
    is_dark = theme.background.lightness() < 128
    active = (
        theme.muted_foreground.lighter(118).name()
        if is_dark
        else theme.muted_foreground.darker(118).name()
    )
    return handle, hover, active


def build_scrollbar_theme_css(theme: ThemeColors) -> str:
    handle, hover, active = scrollbar_theme_colors(theme)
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


def build_scrollbar_theme_js(theme: ThemeColors) -> str:
    css_js = json.dumps(build_scrollbar_theme_css(theme))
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


def install_scrollbar_theme(profile: QWebEngineProfile | None, theme: ThemeColors) -> None:
    if profile is None:
        return
    scripts = profile.scripts()
    if scripts is None:
        return
    source = build_scrollbar_theme_js(theme)
    existing = list(scripts.find(SCROLLBAR_SCRIPT_NAME))
    if len(existing) == 1 and existing[0].sourceCode() == source:
        return
    for old in existing:
        scripts.remove(old)
    script = QWebEngineScript()
    script.setName(SCROLLBAR_SCRIPT_NAME)
    script.setInjectionPoint(QWebEngineScript.InjectionPoint.DocumentReady)
    script.setWorldId(QWebEngineScript.ScriptWorldId.ApplicationWorld)
    # Main frame only to avoid spinning up ApplicationWorld V8 contexts in every iframe.
    script.setRunsOnSubFrames(False)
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
        category = _match_tracker_domain(req_host)
        if category is not None:
            return category

        req_root = base_domain(req_host)
        fp_root = base_domain(fp_host) if fp_host else ""
        is_third_party = bool(fp_root and req_root and req_root != fp_root)

        first_label = req_host.split(".", 1)[0]
        sub_cat = _TRACKER_SUBDOMAIN_PREFIXES.get(first_label)
        if sub_cat is not None and (
            is_third_party
            or res_type
            in (
                QWebEngineUrlRequestInfo.ResourceType.ResourceTypePing,
                QWebEngineUrlRequestInfo.ResourceType.ResourceTypeScript,
                QWebEngineUrlRequestInfo.ResourceType.ResourceTypeXhr,
                QWebEngineUrlRequestInfo.ResourceType.ResourceTypeImage,
            )
        ):
            return sub_cat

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
                self._allowlist = {
                    str(h).strip().lower().removeprefix("www.") for h in allow if str(h).strip()
                }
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


def get_tracker_blocker() -> TrackerBlocker:
    global _SHARED_TRACKER_BLOCKER
    if _SHARED_TRACKER_BLOCKER is None:
        _SHARED_TRACKER_BLOCKER = TrackerBlocker(parent=QApplication.instance())
    return _SHARED_TRACKER_BLOCKER


def flush_tracker_blocker() -> None:
    if _SHARED_TRACKER_BLOCKER is not None:
        _SHARED_TRACKER_BLOCKER.flush()


_DEFAULT_CHROMIUM_FLAGS = (
    "--disable-background-networking",
    "--disable-component-update",
    "--disable-domain-reliability",
    "--disable-sync",
    "--disable-speech-api",
    "--renderer-process-limit=2",
    "--js-flags=--max-old-space-size=256",
    "--enable-gpu-rasterization",
    "--enable-zero-copy",
    "--enable-features=VaapiVideoDecodeLinuxGL,VaapiVideoDecoder",
)


def configure_chromium_flags() -> None:
    if IS_FLATPAK:
        os.environ.setdefault("QTWEBENGINE_DISABLE_SANDBOX", "1")
    existing_raw = os.environ.get("QTWEBENGINE_CHROMIUM_FLAGS", "").strip()
    existing_tokens = existing_raw.split() if existing_raw else []
    existing_keys = {tok.split("=", 1)[0] for tok in existing_tokens}
    merged = list(existing_tokens)
    for flag in _DEFAULT_CHROMIUM_FLAGS:
        if flag.split("=", 1)[0] not in existing_keys:
            merged.append(flag)
    os.environ["QTWEBENGINE_CHROMIUM_FLAGS"] = " ".join(merged)


def configure_profile_settings(profile: QWebEngineProfile) -> None:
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
        settings.setAttribute(QWebEngineSettings.WebAttribute.BackForwardCacheEnabled, False)
        settings.setAttribute(QWebEngineSettings.WebAttribute.ErrorPageEnabled, False)


def get_shared_profile() -> QWebEngineProfile:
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
        profile.setUrlRequestInterceptor(get_tracker_blocker())
        configure_profile_settings(profile)
        install_auth_detector(profile)
        _SHARED_PROFILE = profile
    return _SHARED_PROFILE


def build_auto_auth_js(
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


def build_reader_mode_js(theme: ThemeColors) -> str:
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


def build_newtab_html(
    theme: ThemeColors,
    engine: SearchEngine,
    shortcuts: list[ShortcutItem],
    favourites: list[FavouriteItem],
    incognito: bool = False,
) -> str:
    tiles: list[tuple[str, str, str]] = []
    seen: set[str] = set()
    for sc in shortcuts:
        norm = normalize_url(sc.url)
        if norm and norm not in seen:
            seen.add(norm)
            tiles.append((sc.title, sc.url, sc.icon_data))
        if len(tiles) >= 8:
            break
    if len(tiles) < 8:
        for fav in favourites:
            norm = normalize_url(fav.url)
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
            f"</a>"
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


@dataclass(frozen=True)
class ErrorPageState:
    url: str
    tab_title: str
    heading: str
    message: str
    details: str
    kind: str  # "offline", "dns", "connection", "ssl", "crash", "generic"
    tips: tuple[str, ...]


_OFFLINE_ERROR_CODES = {-106, -21, -109, -137}
_TIMEOUT_ERROR_CODES = {-7, -118}
_DNS_ERROR_CODES = {-105, -800, -801, -802, -803, -804, -805, -806}
_IGNORED_ERROR_CODES = {0, -3}  # OK / ERR_ABORTED (user stop, redirect, download handoff)


def classify_load_error(info: QWebEngineLoadingInfo) -> ErrorPageState | None:
    if info.status() != QWebEngineLoadingInfo.LoadStatus.LoadFailedStatus:
        return None
    if info.isDownload():
        return None

    domain = info.errorDomain()
    if domain in (
        QWebEngineLoadingInfo.ErrorDomain.NoErrorDomain,
        QWebEngineLoadingInfo.ErrorDomain.HttpStatusCodeDomain,
    ):
        return None

    code = info.errorCode()
    if code in _IGNORED_ERROR_CODES:
        return None

    url_obj = info.url()
    url_str = url_obj.toString().strip()
    scheme = url_obj.scheme().lower()
    if not url_str or scheme in ("ember", "about", "data", "chrome-error"):
        return None

    host = url_obj.host() or url_str
    err_str = (info.errorString() or "").strip()
    upper_err = err_str.upper()

    if code in _OFFLINE_ERROR_CODES or "INTERNET_DISCONNECTED" in upper_err or "NETWORK_CHANGED" in upper_err:
        details = err_str or f"ERR_INTERNET_DISCONNECTED ({code})"
        return ErrorPageState(
            url=url_str,
            tab_title="Offline",
            heading="You're offline",
            message=f"Ember couldn't reach {host} because there is no internet connection.",
            details=details,
            kind="offline",
            tips=(
                "Check your Wi-Fi or Ethernet connection.",
                "Verify that airplane mode is turned off or reconnect your VPN.",
                "This page will automatically retry as soon as your connection returns.",
            ),
        )

    if domain == QWebEngineLoadingInfo.ErrorDomain.CertificateErrorDomain or "CERT_" in upper_err or "SSL_" in upper_err:
        details = err_str or f"SSL_CERTIFICATE_ERROR ({code})"
        return ErrorPageState(
            url=url_str,
            tab_title="Connection not private",
            heading="Your connection isn't private",
            message=f"Ember couldn't verify the security certificate for {host}.",
            details=details,
            kind="ssl",
            tips=(
                "Check that your system date and time are set accurately.",
                "Public Wi-Fi networks sometimes require signing in on a captive portal first.",
                "The site's certificate may have expired or be misconfigured.",
            ),
        )

    if domain == QWebEngineLoadingInfo.ErrorDomain.DnsErrorDomain or code in _DNS_ERROR_CODES or "NAME_NOT_RESOLVED" in upper_err:
        details = err_str or f"ERR_NAME_NOT_RESOLVED ({code})"
        return ErrorPageState(
            url=url_str,
            tab_title=f"{host} — Not found",
            heading="This site can't be reached",
            message=f"{host}'s server address could not be found.",
            details=details,
            kind="dns",
            tips=(
                "Double-check the web address for typos.",
                "Check your DNS settings, VPN, or local network connection.",
            ),
        )

    if code in _TIMEOUT_ERROR_CODES or "TIMED_OUT" in upper_err:
        details = err_str or f"ERR_CONNECTION_TIMED_OUT ({code})"
        return ErrorPageState(
            url=url_str,
            tab_title=f"{host} — Timed out",
            heading="Connection timed out",
            message=f"{host} took too long to respond.",
            details=details,
            kind="connection",
            tips=(
                "The website may be temporarily overloaded or down.",
                "Check your firewall, proxy, or VPN configuration.",
            ),
        )

    if domain == QWebEngineLoadingInfo.ErrorDomain.ConnectionErrorDomain or "CONNECTION_" in upper_err:
        details = err_str or f"ERR_CONNECTION_FAILED ({code})"
        return ErrorPageState(
            url=url_str,
            tab_title=f"{host} — Unable to connect",
            heading="Unable to connect",
            message=f"Ember couldn't establish a connection to {host}.",
            details=details,
            kind="connection",
            tips=(
                "The site may be temporarily unavailable or refusing connections.",
                "If this is a local address, verify the server is running.",
            ),
        )

    details = err_str or f"LOAD_ERROR ({code})"
    return ErrorPageState(
        url=url_str,
        tab_title="Page load error",
        heading="Page couldn't be loaded",
        message=f"Something went wrong while trying to load {host}.",
        details=details,
        kind="generic",
        tips=(
            "Try reloading the page.",
            "Check your network connection and verify the address.",
        ),
    )


def build_crash_error_state(url: str) -> ErrorPageState:
    cleaned = url.strip()
    host = urlparse(cleaned).netloc or cleaned or "this page"
    return ErrorPageState(
        url=cleaned,
        tab_title="Tab crashed",
        heading="This tab ran into a problem",
        message=f"The page process stopped unexpectedly while displaying {host}.",
        details="RENDER_PROCESS_TERMINATED",
        kind="crash",
        tips=(
            "Reload the tab to restore the page.",
            "If this keeps happening, closing unused tabs can free up memory.",
        ),
    )


def _error_icon_svg(kind: str) -> str:
    if kind == "offline":
        return (
            '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" '
            'stroke-linecap="round" stroke-linejoin="round">'
            '<line x1="2" y1="2" x2="22" y2="22"></line>'
            '<path d="M8.5 16.5a5 5 0 0 1 7 0"></path>'
            '<path d="M2 8.82a15 15 0 0 1 4.17-2.65"></path>'
            '<path d="M10.66 5c4.01-.36 8.14.9 11.34 3.76"></path>'
            '<path d="M16.85 11.25a10 10 0 0 1 2.22 1.68"></path>'
            '<path d="M5 13a10 10 0 0 1 5.24-2.76"></path>'
            '<line x1="12" y1="20" x2="12.01" y2="20"></line>'
            "</svg>"
        )
    if kind == "ssl":
        return (
            '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" '
            'stroke-linecap="round" stroke-linejoin="round">'
            '<path d="M12 22s8-4 8-10V5l-8-3-8 3v7c0 6 8 10 8 10z"></path>'
            '<line x1="12" y1="8" x2="12" y2="12"></line>'
            '<line x1="12" y1="16" x2="12.01" y2="16"></line>'
            "</svg>"
        )
    if kind == "dns":
        return (
            '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" '
            'stroke-linecap="round" stroke-linejoin="round">'
            '<circle cx="12" cy="12" r="9"></circle>'
            '<path d="M3.6 9h16.8"></path>'
            '<path d="M3.6 15h16.8"></path>'
            '<path d="M11.5 3a17 17 0 0 0 0 18"></path>'
            '<path d="M12.5 3a17 17 0 0 1 0 18"></path>'
            "</svg>"
        )
    if kind == "crash":
        return (
            '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" '
            'stroke-linecap="round" stroke-linejoin="round">'
            '<path d="M10.29 3.86L1.82 18a2 2 0 0 0 1.71 3h16.94a2 2 0 0 0 1.71-3L13.71 3.86a2 2 0 0 0-3.42 0z"></path>'
            '<line x1="12" y1="9" x2="12" y2="13"></line>'
            '<line x1="12" y1="17" x2="12.01" y2="17"></line>'
            "</svg>"
        )
    return (
        '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" '
        'stroke-linecap="round" stroke-linejoin="round">'
        '<circle cx="12" cy="12" r="9"></circle>'
        '<line x1="12" y1="8" x2="12" y2="12"></line>'
        '<line x1="12" y1="16" x2="12.01" y2="16"></line>'
        "</svg>"
    )


def build_error_page_html(
    theme: ThemeColors,
    state: ErrorPageState,
    can_go_back: bool = False,
) -> str:
    is_danger = state.kind in ("ssl", "crash")
    icon_tint = theme.close_hover.name() if is_danger else theme.accent.name()
    safe_title = html.escape(state.tab_title)
    safe_heading = html.escape(state.heading)
    safe_message = html.escape(state.message)
    safe_details = html.escape(state.details)
    safe_url = html.escape(state.url)
    tips_html = "".join(f"<li>{html.escape(tip)}</li>" for tip in state.tips)
    back_btn = (
        '<button type="button" class="btn secondary" data-action="back">Go back</button>'
        if can_go_back
        else ""
    )
    prefix_js = json.dumps(ERROR_ACTION_MSG_PREFIX)
    auto_retry_js = "true" if state.kind == "offline" else "false"

    return f"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8">
<title>{safe_title}</title>
<style>
  * {{ box-sizing: border-box; }}
  html, body {{
    margin: 0; padding: 0; min-height: 100%; height: 100%;
    background: {theme.background.name()};
    color: {theme.foreground.name()};
    font-family: -apple-system, BlinkMacSystemFont, "Inter", "Segoe UI", system-ui, sans-serif;
    -webkit-font-smoothing: antialiased;
  }}
  .wrap {{
    min-height: 100%;
    display: flex; align-items: center; justify-content: center;
    padding: 32px 24px;
  }}
  .card {{
    width: 100%; max-width: 520px;
    background: {theme.toolbar_bg.name()};
    border: 1px solid {theme.border.name()};
    border-radius: 18px;
    padding: 32px 30px 28px;
  }}
  .icon-badge {{
    width: 48px; height: 48px;
    border-radius: 14px;
    background: {icon_tint}22;
    border: 1px solid {icon_tint}44;
    color: {icon_tint};
    display: flex; align-items: center; justify-content: center;
    margin-bottom: 18px;
  }}
  .icon-badge svg {{ width: 24px; height: 24px; }}
  h1 {{
    margin: 0 0 8px;
    font-size: 22px; font-weight: 650; letter-spacing: -0.3px;
    color: {theme.foreground.name()};
  }}
  .msg {{
    margin: 0 0 18px;
    font-size: 14px; line-height: 1.55;
    color: {theme.muted_foreground.name()};
    word-break: break-word;
  }}
  .tips {{
    margin: 0 0 22px;
    padding: 14px 16px 14px 32px;
    background: {theme.background.name()};
    border: 1px solid {theme.tab_divider.name()};
    border-radius: 12px;
    font-size: 12.5px; line-height: 1.6;
    color: {theme.muted_foreground.name()};
  }}
  .tips li {{ margin-bottom: 4px; }}
  .tips li:last-child {{ margin-bottom: 0; }}
  .actions {{
    display: flex; flex-wrap: wrap; align-items: center; gap: 10px;
    margin-bottom: 20px;
  }}
  .btn {{
    appearance: none;
    border-radius: 999px;
    padding: 9px 18px;
    font-size: 13px; font-weight: 600;
    cursor: pointer;
    transition: opacity 0.12s ease, background 0.12s ease, border-color 0.12s ease;
  }}
  .btn.primary {{
    background: {theme.accent.name()};
    color: #ffffff;
    border: 1px solid {theme.accent.name()};
  }}
  .btn.primary:hover {{ opacity: 0.9; }}
  .btn.secondary {{
    background: {theme.background.name()};
    color: {theme.foreground.name()};
    border: 1px solid {theme.tab_separator.name()};
  }}
  .btn.secondary:hover {{ border-color: {theme.accent.name()}; }}
  .meta {{
    display: flex; flex-direction: column; gap: 4px;
    padding-top: 14px;
    border-top: 1px solid {theme.tab_divider.name()};
    font-size: 11px;
    color: {theme.muted_foreground.name()};
  }}
  .code {{
    font-family: ui-monospace, "SFMono-Regular", Menlo, Consolas, monospace;
    font-size: 11px;
    color: {theme.muted_foreground.name()};
    opacity: 0.85;
  }}
  .url {{
    overflow: hidden; text-overflow: ellipsis; white-space: nowrap;
    opacity: 0.72;
  }}
</style>
</head>
<body>
  <main class="wrap">
    <section class="card">
      <div class="icon-badge">{_error_icon_svg(state.kind)}</div>
      <h1>{safe_heading}</h1>
      <p class="msg">{safe_message}</p>
      <ul class="tips">{tips_html}</ul>
      <div class="actions">
        <button type="button" class="btn primary" data-action="retry" autofocus>Try again</button>
        {back_btn}
        <button type="button" class="btn secondary" data-action="home">New tab</button>
      </div>
      <div class="meta">
        <div class="code">{safe_details}</div>
        <div class="url" title="{safe_url}">{safe_url}</div>
      </div>
    </section>
  </main>
<script>
(function() {{
  const PREFIX = {prefix_js};
  const AUTO_RETRY = {auto_retry_js};
  function send(action) {{
    console.debug(PREFIX + action);
  }}
  document.querySelectorAll("[data-action]").forEach(function(btn) {{
    btn.addEventListener("click", function() {{
      send(btn.getAttribute("data-action") || "retry");
    }});
  }});
  document.addEventListener("keydown", function(ev) {{
    if (ev.key === "Enter" && document.activeElement === document.body) {{
      send("retry");
    }}
  }});
  if (AUTO_RETRY) {{
    window.addEventListener("online", function() {{
      setTimeout(function() {{ send("retry"); }}, 300);
    }});
  }}
}})();
</script>
</body>
</html>"""


class LazyTabPlaceholder(QWidget):
    """Zero-cost placeholder for restored background tabs until activated (no Chromium page allocated)."""

    def __init__(self, url_str: str, title_str: str, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.url_str = url_str
        self.title_str = title_str
        self._theme = LIGHT_THEME

    def set_theme(self, theme: ThemeColors) -> None:
        self._theme = theme
        self.update()

    def paintEvent(self, event) -> None:
        painter = QPainter(self)
        painter.fillRect(self.rect(), self._theme.background)


class EmberWebEnginePage(QWebEnginePage):
    auth_submitted = pyqtSignal(str, str, str, str)
    auto_auth_triggered = pyqtSignal(str, str)
    newtab_navigate_requested = pyqtSignal(str)
    error_action_requested = pyqtSignal(str)

    def javaScriptConsoleMessage(
        self,
        level: QWebEnginePage.JavaScriptConsoleMessageLevel,
        message: str | None,
        lineNumber: int,
        sourceID: str | None,
    ) -> None:
        if message and message.startswith(ERROR_ACTION_MSG_PREFIX):
            action = message[len(ERROR_ACTION_MSG_PREFIX):].strip()
            if action:
                self.error_action_requested.emit(action)
            return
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


class EmberWebEngineView(QWebEngineView):
    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._theme = LIGHT_THEME
        self._context_menu: QMenu | None = None
        self._scrollbar_theme_sig: tuple[str, str, str] | None = None

    def set_theme(self, theme: ThemeColors) -> None:
        self._theme = theme

    def contextMenuEvent(self, event) -> None:
        menu = self.createStandardContextMenu()
        if menu is None:
            return
        style_context_menu(menu, self._theme, strip_icons=True)
        self._context_menu = menu

        def _cleanup(m: QMenu = menu) -> None:
            if self._context_menu is m:
                self._context_menu = None
            m.deleteLater()

        menu.aboutToHide.connect(_cleanup)
        menu.popup(event.globalPos())


class DevToolsWindow(QMainWindow):
    """On-demand Chromium DevTools window that frees all resources when closed."""

    closed = pyqtSignal()

    def __init__(self, inspected_page: QWebEnginePage, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._inspected_page: QWebEnginePage | None = inspected_page
        self.setWindowTitle("Ember Developer Tools")
        self.resize(920, 620)
        app_icon = get_app_icon()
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
