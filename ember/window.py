from __future__ import annotations

import sys
import time
from pathlib import Path
from typing import TYPE_CHECKING
from urllib.parse import urlparse

from PyQt6.QtCore import QEvent, QObject, QPoint, QPointF, Qt, QTimer, QUrl
from PyQt6.QtGui import QDesktopServices, QGuiApplication, QHoverEvent, QIcon, QKeyEvent, QKeySequence, QMouseEvent, QShortcut
from PyQt6.QtNetwork import QNetworkCookie
from PyQt6.QtWebEngineCore import (
    QWebEngineDownloadRequest,
    QWebEngineFindTextResult,
    QWebEngineFullScreenRequest,
    QWebEngineLoadingInfo,
    QWebEngineNewWindowRequest,
    QWebEnginePage,
    QWebEnginePermission,
    QWebEngineProfile,
    QWebEngineScript,
)
from PyQt6.QtWebEngineWidgets import QWebEngineView
from PyQt6.QtWidgets import QApplication, QDialog, QHBoxLayout, QMainWindow, QMenu, QVBoxLayout, QWidget

from .chrome import RoundedContentArea, TitleBar, TopBar, WindowSurface
from .constants import (
    DOWNLOADS_DIR,
    ERROR_PAGE_URL,
    FLATPAK_ID,
    NEWTAB_URL,
    base_domain,
    get_app_icon,
    is_default_browser,
    normalize_url,
    set_as_default_browser,
)
from .overlays import (
    ClearBrowsingDataDialog,
    FindBar,
    LinkPreviewPill,
    PillTooltip,
    SavePasswordDialog,
    SearchSuggestionsPopup,
    SiteInfoPopover,
    SitePermissionDialog,
)
from .stores import (
    SEARCH_BANGS,
    SearchSuggestion,
    SearchSuggestionProvider,
    SessionStore,
    flush_shared_stores,
    get_downloads_store,
    get_favourites_store,
    get_history_store,
    get_passwords_store,
    get_search_engine_store,
    get_shortcuts_store,
    get_zoom_store,
    match_search_bang,
    resolve_url,
)
from .theme import (
    LIGHT_THEME,
    get_theme_store,
    is_system_dark_mode,
    menu_stylesheet,
    style_context_menu,
)
from .web_engine import (
    DevToolsWindow,
    EmberWebEnginePage,
    EmberWebEngineView,
    ErrorPageState,
    LazyTabPlaceholder,
    WebViewContainer,
    build_auto_auth_js,
    build_crash_error_state,
    build_error_page_html,
    build_newtab_html,
    build_reader_mode_js,
    build_scrollbar_theme_js,
    classify_load_error,
    configure_chromium_flags,
    configure_profile_settings,
    flush_tracker_blocker,
    get_shared_profile,
    get_tracker_blocker,
    install_auth_detector,
    install_scrollbar_theme,
    scrollbar_theme_colors,
)

if TYPE_CHECKING:
    from .sidebars import ShortcutsSidebar


_OPEN_WINDOWS: list[EmberWindow] = []


class EmberWindow(QMainWindow):
    CORNER_RADIUS = 15
    RESIZE_MARGIN = 7
    TAB_FREEZE_AFTER_SECONDS = 60.0
    TAB_DISCARD_AFTER_SECONDS = 300.0
    MAX_ACTIVE_TABS = 3

    def __init__(self, incognito: bool = False, initial_urls: list[str] | None = None) -> None:
        super().__init__()
        self._incognito = incognito
        self._theme_store = get_theme_store()
        self._search_engine_store = get_search_engine_store()
        self._zoom_store = get_zoom_store()
        self.favourites_store = get_favourites_store()
        self.downloads_store = get_downloads_store()
        self.history_store = get_history_store()
        self.passwords_store = get_passwords_store()
        self.shortcuts_store = get_shortcuts_store()

        self._dark_mode = False
        self._theme = LIGHT_THEME
        self._applying_theme = False
        self._last_menu_qss = ""
        self._resize_cursor_active = False
        self._tracker_blocker = get_tracker_blocker()
        if incognito:
            self._profile = QWebEngineProfile(self)
            self._profile.setUrlRequestInterceptor(self._tracker_blocker)
            configure_profile_settings(self._profile)
            install_auth_detector(self._profile)
        else:
            self._profile = get_shared_profile()

        self._skip_next_tab_home = False
        self._next_tab_lazy: tuple[str, str] | None = None
        self._password_prompt_open = False
        self._last_prompt_sig = ("", "", "")
        self._last_prompt_at = 0.0
        self._auto_auth_attempts: dict[tuple[str, int, str], float] = {}
        self._blocked_by_host: dict[str, dict[tuple[str, str], int]] = {}
        self._tab_views: list[EmberWebEngineView | LazyTabPlaceholder] = []
        self._current_view: EmberWebEngineView | None = None
        self._newtab_views: set[QWebEngineView] = set()
        self._error_pages: dict[QWebEngineView, ErrorPageState] = {}
        self._tab_last_active: dict[QWebEngineView, float] = {}
        self._closed_tabs: list[tuple[str, str]] = []
        self._loading_tabs: dict[QWebEngineView, int] = {}
        self._reader_tabs: set[QWebEngineView] = set()
        self._devtools_window: DevToolsWindow | None = None
        self._tab_context_menu: QMenu | None = None
        self._video_fullscreen_active = False
        self._pre_video_fullscreen_state: dict[str, object] = {}

        # Sidebars are constructed lazily on first open to trim startup RAM & time.
        self._shortcuts_sidebar: ShortcutsSidebar | None = None
        self._sidebars: dict[str, QWidget] = {}
        self._active_sidebar_name: str | None = None
        self._is_default_browser = True

        self._lifecycle_timer = QTimer(self)
        self._lifecycle_timer.setInterval(20_000)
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
        self.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose, True)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.setWindowTitle("Ember Browser")
        app_icon = get_app_icon()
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

        self._content_layout = QHBoxLayout(self.content_area)
        self._content_layout.setContentsMargins(10, 10, 10, 10)
        self._content_layout.setSpacing(10)

        self.web_container = WebViewContainer(corner_radius=10, parent=self.content_area)
        self.web_container.setObjectName("webContainer")
        self.web_stack = self.web_container.web_stack
        self._content_layout.addWidget(self.web_container, 1)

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

    # ------------------------------------------------------------------
    # Lazy sidebar creation
    # ------------------------------------------------------------------

    def _ensure_shortcuts_sidebar(self) -> ShortcutsSidebar:
        if self._shortcuts_sidebar is None:
            from .sidebars import ShortcutsSidebar

            bar = ShortcutsSidebar(self.shortcuts_store, parent=self.content_area)
            bar.setObjectName("shortcutsSidebar")
            bar.setVisible(False)
            bar.open_requested.connect(self._open_url_in_current_tab)
            bar.add_current_requested.connect(self._add_current_page_to_shortcuts)
            bar.set_theme(self._theme)
            self._content_layout.insertWidget(0, bar, 0)
            self._shortcuts_sidebar = bar
        return self._shortcuts_sidebar

    def _ensure_sidebar(self, name: str) -> QWidget:
        existing = self._sidebars.get(name)
        if existing is not None:
            return existing

        from .sidebars import (
            DownloadsSidebar,
            FavouritesSidebar,
            HistorySidebar,
            MenuSidebar,
            PasswordsSidebar,
            PrivacySidebar,
            SearchEngineSidebar,
            ThemesSidebar,
        )

        bar: QWidget
        if name == "favourites":
            bar = FavouritesSidebar(self.favourites_store, corner_radius=10, parent=self.content_area)
            bar.setObjectName("favouritesSidebar")
            bar.open_requested.connect(self._open_url_in_current_tab)
            bar.close_requested.connect(lambda: self._set_active_sidebar(None))
            bar.set_theme(self._theme)
        elif name == "downloads":
            bar = DownloadsSidebar(self.downloads_store, corner_radius=10, parent=self.content_area)
            bar.setObjectName("downloadsSidebar")
            bar.open_requested.connect(self._open_downloaded_file)
            bar.show_in_folder_requested.connect(self._show_downloaded_in_folder)
            bar.close_requested.connect(lambda: self._set_active_sidebar(None))
            bar.set_theme(self._theme)
        elif name == "history":
            bar = HistorySidebar(self.history_store, corner_radius=10, parent=self.content_area)
            bar.setObjectName("historySidebar")
            bar.open_requested.connect(self._open_url_in_current_tab)
            bar.close_requested.connect(lambda: self._set_active_sidebar(None))
            bar.set_theme(self._theme)
        elif name == "passwords":
            bar = PasswordsSidebar(self.passwords_store, corner_radius=10, parent=self.content_area)
            bar.setObjectName("passwordsSidebar")
            bar.open_requested.connect(self._open_url_in_current_tab)
            bar.close_requested.connect(lambda: self._set_active_sidebar(None))
            bar.set_theme(self._theme)
        elif name == "privacy":
            bar = PrivacySidebar(self._tracker_blocker, corner_radius=10, parent=self.content_area)
            bar.setObjectName("privacySidebar")
            bar.global_toggled.connect(self._on_tracker_blocking_toggled)
            bar.site_toggled.connect(self._on_site_tracker_toggled)
            bar.close_requested.connect(lambda: self._set_active_sidebar(None))
            bar.set_theme(self._theme)
        elif name == "themes":
            bar = ThemesSidebar(self._theme_store, corner_radius=10, parent=self.content_area)
            bar.setObjectName("themesSidebar")
            bar.theme_selected.connect(self._on_theme_selected)
            bar.mode_selected.connect(self._on_theme_mode_selected)
            bar.close_requested.connect(lambda: self._set_active_sidebar(None))
            bar.set_theme(self._theme, self._dark_mode, self._theme_store.mode())
        elif name == "search_engine":
            bar = SearchEngineSidebar(self._search_engine_store, corner_radius=10, parent=self.content_area)
            bar.setObjectName("searchEngineSidebar")
            bar.close_requested.connect(lambda: self._set_active_sidebar(None))
            bar.set_theme(self._theme)
        elif name == "menu":
            bar = MenuSidebar(corner_radius=10, parent=self.content_area)
            bar.setObjectName("menuSidebar")
            bar.close_requested.connect(lambda: self._set_active_sidebar(None))
            bar.set_default_browser_requested.connect(self._set_as_default_browser)
            bar.new_tab_requested.connect(self._menu_new_tab)
            bar.new_window_requested.connect(self._open_new_window)
            bar.incognito_requested.connect(self._open_incognito_window)
            bar.history_requested.connect(self._open_history_sidebar)
            bar.downloads_requested.connect(lambda: self._set_active_sidebar("downloads"))
            bar.favourites_requested.connect(lambda: self._set_active_sidebar("favourites"))
            bar.passwords_requested.connect(lambda: self._set_active_sidebar("passwords"))
            bar.privacy_requested.connect(self._open_privacy_sidebar)
            bar.themes_requested.connect(lambda: self._set_active_sidebar("themes"))
            bar.search_engine_requested.connect(lambda: self._set_active_sidebar("search_engine"))
            bar.clear_data_requested.connect(self._clear_browsing_data)
            bar.zoom_out_requested.connect(self._zoom_out)
            bar.zoom_in_requested.connect(self._zoom_in)
            bar.zoom_reset_requested.connect(self._zoom_reset)
            bar.fullscreen_requested.connect(self._toggle_fullscreen)
            bar.print_requested.connect(self._print_current_page)
            bar.save_page_requested.connect(self._save_current_page)
            bar.view_source_requested.connect(self._view_page_source)
            bar.find_in_page_requested.connect(self._open_find_bar)
            bar.split_view_requested.connect(self._toggle_split_view)
            bar.devtools_requested.connect(self._toggle_devtools)
            bar.reload_requested.connect(self._reload_page)
            bar.quit_requested.connect(self.close)
            bar.set_theme(self._theme)
            bar.set_theme_name(self._theme_store.current_preset().name)
            bar.set_search_engine_name(self._search_engine_store.current_engine().name)
            bar.set_tracker_blocking_status(self._tracker_blocker.is_enabled())
            bar.set_is_default_browser(self._is_default_browser)
            view = self.current_webview()
            if view is not None:
                bar.set_zoom_percent(round(view.zoomFactor() * 100))
        else:
            raise ValueError(f"Unknown sidebar: {name}")

        bar.setVisible(False)
        self._content_layout.addWidget(bar, 0)
        self._sidebars[name] = bar
        return bar

    # ------------------------------------------------------------------
    # Session restore & shortcuts
    # ------------------------------------------------------------------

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
            is_active = i == target_active
            self._skip_next_tab_home = True
            self._next_tab_lazy = None if is_active else (url, title)
            try:
                idx = self.title_bar.add_tab(title, activate=is_active)
            finally:
                self._skip_next_tab_home = False
                self._next_tab_lazy = None
            if is_pinned:
                idx = self.title_bar.set_tab_pinned(idx, True)
            if is_active:
                widget = self._view_at(idx)
                if isinstance(widget, EmberWebEngineView):
                    widget.setUrl(QUrl(url))
            else:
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

    # ------------------------------------------------------------------
    # Tab management & zero-cost lazy tab materialization
    # ------------------------------------------------------------------

    def _view_at(self, index: int) -> EmberWebEngineView | LazyTabPlaceholder | None:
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

    def current_webview(self) -> EmberWebEngineView | None:
        if self._current_view is not None and self._current_view in self._tab_views:
            return self._current_view
        widget = self.web_stack.currentWidget()
        return widget if isinstance(widget, EmberWebEngineView) else None

    def _create_webview(self) -> EmberWebEngineView:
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
        page.error_action_requested.connect(
            lambda action, v=view: self._on_error_page_action(v, action)
        )
        page.loadingChanged.connect(
            lambda info, v=view: self._on_page_loading_changed(v, info)
        )
        page.renderProcessTerminated.connect(
            lambda status, code, v=view: self._on_render_process_terminated(v, status, code)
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
        return view

    def _materialize_tab(self, index: int) -> EmberWebEngineView | None:
        widget = self._view_at(index)
        if widget is None:
            return None
        if isinstance(widget, EmberWebEngineView):
            return widget

        view = self._create_webview()
        self._tab_views[index] = view
        self._tab_last_active[view] = time.monotonic()

        stack_idx = self.web_stack.indexOf(widget)
        if stack_idx >= 0:
            self.web_stack.removeWidget(widget)
            self.web_stack.insertWidget(stack_idx, view)
        else:
            self.web_stack.addWidget(view)

        url_str = widget.url_str
        widget.deleteLater()
        self.title_bar.set_tab_sleeping(index, False)
        if url_str:
            view.setUrl(QUrl(url_str))
        else:
            self._load_newtab_page(view)
        return view

    def _load_newtab_page(self, view: QWebEngineView) -> None:
        self._error_pages.pop(view, None)
        self._newtab_views.add(view)
        self._reader_tabs.discard(view)
        html_doc = build_newtab_html(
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

    def _show_error_page(self, view: QWebEngineView, state: ErrorPageState) -> None:
        if view not in self._tab_views:
            return
        self._newtab_views.discard(view)
        self._reader_tabs.discard(view)
        self._loading_tabs.pop(view, None)
        self._error_pages[view] = state
        can_go_back = view.history().canGoBack()
        html_doc = build_error_page_html(self._theme, state, can_go_back=can_go_back)
        view.setHtml(html_doc, QUrl(ERROR_PAGE_URL))
        idx = self._index_of_view(view)
        if idx >= 0:
            self.title_bar.set_tab_title(idx, state.tab_title)
            self.title_bar.set_tab_icon(idx, QIcon())
        if view is self.current_webview():
            self.web_container.set_load_progress(0)
            self.top_bar.refresh_button.set_kind("refresh")
            line_edit = self.top_bar.search_bar.line_edit
            if not line_edit.hasFocus():
                line_edit.setText(state.url)
            self.top_bar.search_bar.set_site_security("")
            self.top_bar.search_bar.set_reader_mode(False)
            self._sync_nav_buttons(view)
            self._sync_favourite_star()

    def _refresh_open_error_pages(self) -> None:
        for view, state in list(self._error_pages.items()):
            if view in self._tab_views:
                self._show_error_page(view, state)
            else:
                self._error_pages.pop(view, None)

    def _on_page_loading_changed(self, view: QWebEngineView, info: QWebEngineLoadingInfo) -> None:
        state = classify_load_error(info)
        if state is None:
            return
        QTimer.singleShot(0, lambda v=view, s=state: self._show_error_page(v, s))

    def _on_render_process_terminated(
        self,
        view: QWebEngineView,
        status: QWebEnginePage.RenderProcessTerminationStatus,
        _exit_code: int,
    ) -> None:
        if status == QWebEnginePage.RenderProcessTerminationStatus.NormalTerminationStatus:
            return
        err_state = self._error_pages.get(view)
        failed_url = err_state.url if err_state is not None else view.url().toString().strip()
        if not failed_url or failed_url.rstrip("/") in (NEWTAB_URL, ERROR_PAGE_URL):
            QTimer.singleShot(0, lambda v=view: self._load_newtab_page(v))
            return
        crash_state = build_crash_error_state(failed_url)
        QTimer.singleShot(0, lambda v=view, s=crash_state: self._show_error_page(v, s))

    def _on_error_page_action(self, view: QWebEngineView, action: str) -> None:
        state = self._error_pages.get(view)
        if action == "retry":
            if state is not None and state.url:
                target = state.url
                self._error_pages.pop(view, None)
                view.setUrl(QUrl(target))
            else:
                view.reload()
        elif action == "back":
            self._error_pages.pop(view, None)
            if view.history().canGoBack():
                view.back()
            else:
                self._load_newtab_page(view)
        elif action == "home":
            self._load_newtab_page(view)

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
        if self._next_tab_lazy is not None:
            lazy_url, lazy_title = self._next_tab_lazy
            placeholder = LazyTabPlaceholder(lazy_url, lazy_title, self.web_stack)
            placeholder.set_theme(self._theme)
            self._tab_views.append(placeholder)
            self.web_stack.addWidget(placeholder)
            return

        view = self._create_webview()
        self._tab_views.append(view)
        self._tab_last_active[view] = time.monotonic()
        self.web_stack.addWidget(view)
        if not self._skip_next_tab_home:
            self._load_newtab_page(view)
            self._enforce_active_tab_cap()

    def _on_new_window_requested(self, request: QWebEngineNewWindowRequest) -> None:
        dest = request.destination()
        activate = dest != QWebEngineNewWindowRequest.DestinationType.InNewBackgroundTab
        self._skip_next_tab_home = True
        try:
            idx = self.title_bar.add_tab("New tab", activate=activate)
        finally:
            self._skip_next_tab_home = False

        widget = self._view_at(idx)
        if isinstance(widget, EmberWebEngineView):
            page = widget.page()
            if page is not None:
                request.openIn(page)

    def _on_page_close_requested(self, view: QWebEngineView) -> None:
        idx = self._index_of_view(view)
        if idx >= 0 and len(self._tab_views) > 1:
            self.title_bar.close_tab(idx)

    # ------------------------------------------------------------------
    # Authentication autofill & save prompt
    # ------------------------------------------------------------------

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

        js = build_auto_auth_js(entry.username, entry.password, allow_user, allow_pw)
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

    # ------------------------------------------------------------------
    # Split view & tab lifecycle
    # ------------------------------------------------------------------

    def _sync_split_partner_indicator(self) -> None:
        if not self.web_container.is_split():
            self.title_bar.set_split_partner(None)
            return
        left, right = self.web_container.split_views()
        partner = right if self._current_view is left else left
        p_idx = self._index_of_view(partner)
        self.title_bar.set_split_partner(p_idx if p_idx >= 0 else None)

    def _wake_tab_view(self, index: int) -> EmberWebEngineView | None:
        was_placeholder = isinstance(self._view_at(index), LazyTabPlaceholder)
        view = self._materialize_tab(index)
        if view is None:
            return None
        page = view.page()
        if page is not None and page.lifecycleState() != QWebEnginePage.LifecycleState.Active:
            page.setLifecycleState(QWebEnginePage.LifecycleState.Active)
        if not was_placeholder:
            self._apply_scrollbar_theme_to_view(view)
        self._tab_last_active[view] = time.monotonic()
        return view

    def _enter_split_view(self, left_index: int, right_index: int, focus_index: int | None = None) -> None:
        if left_index == right_index:
            return
        left_view = self._wake_tab_view(left_index)
        right_view = self._wake_tab_view(right_index)
        if left_view is None or right_view is None or left_view is right_view:
            return
        active_idx = right_index if focus_index is None else focus_index
        active_view = self._view_at(active_idx)
        if not isinstance(active_view, EmberWebEngineView):
            active_view = left_view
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
        if chosen is None:
            for candidate in self._tab_views:
                if isinstance(candidate, EmberWebEngineView):
                    chosen = candidate
                    break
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

        if isinstance(widget, LazyTabPlaceholder):
            url_str = widget.url_str.strip()
            title_str = widget.title_str.strip() or url_str
        else:
            self._newtab_views.discard(widget)
            err_state = self._error_pages.pop(widget, None)
            url_str = err_state.url if err_state is not None else widget.url().toString().strip()
            title_str = widget.title().strip() or url_str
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

        parsed = urlparse(url_str)
        if parsed.scheme in ("http", "https") and parsed.netloc:
            self._closed_tabs.append((url_str, title_str))
            if len(self._closed_tabs) > 15:
                self._closed_tabs.pop(0)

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

        target = self._wake_tab_view(index)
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

        if self._find_bar.isVisible() and self._find_bar.line_edit.text():
            self._on_find_requested(self._find_bar.line_edit.text(), False)
        self._sync_toolbar_for_active_view()
        self._enforce_active_tab_cap()

    def _enforce_active_tab_cap(self) -> None:
        """Keep at most MAX_ACTIVE_TABS live non-pinned, non-audible tabs in RAM."""
        current = self.current_webview()
        split_left, split_right = self.web_container.split_views()
        protected = {v for v in (current, split_left, split_right) if v is not None}

        evictable: list[tuple[float, EmberWebEngineView]] = []
        active_count = 0
        for i, view in enumerate(self._tab_views):
            if not isinstance(view, EmberWebEngineView) or view in self._newtab_views or view in self._error_pages:
                continue
            page = view.page()
            if page is None or page.lifecycleState() == QWebEnginePage.LifecycleState.Discarded:
                continue
            active_count += 1
            if view in protected or self.title_bar.is_tab_pinned(i) or page.recentlyAudible():
                continue
            evictable.append((self._tab_last_active.get(view, 0.0), view))

        excess = active_count - self.MAX_ACTIVE_TABS
        if excess <= 0 or not evictable:
            return

        evictable.sort(key=lambda pair: pair[0])
        for _, view in evictable[:excess]:
            page = view.page()
            if page is None:
                continue
            if page.lifecycleState() == QWebEnginePage.LifecycleState.Active:
                page.setLifecycleState(QWebEnginePage.LifecycleState.Frozen)
            if page.lifecycleState() == QWebEnginePage.LifecycleState.Frozen:
                page.setLifecycleState(QWebEnginePage.LifecycleState.Discarded)
            self._sync_tab_sleeping(view)

    def _manage_tab_lifecycles(self) -> None:
        now = time.monotonic()
        current = self.current_webview()
        split_left, split_right = self.web_container.split_views()
        for i, view in enumerate(self._tab_views):
            if not isinstance(view, EmberWebEngineView) or view in self._newtab_views or view in self._error_pages:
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
                if page.lifecycleState() == QWebEnginePage.LifecycleState.Frozen:
                    page.setLifecycleState(QWebEnginePage.LifecycleState.Discarded)
            elif idle >= self.TAB_FREEZE_AFTER_SECONDS:
                if state == QWebEnginePage.LifecycleState.Active:
                    page.setLifecycleState(QWebEnginePage.LifecycleState.Frozen)
        self._enforce_active_tab_cap()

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
        is_sleeping = page.lifecycleState() != QWebEnginePage.LifecycleState.Active
        self.title_bar.set_tab_sleeping(idx, is_sleeping)

    def _toggle_tab_mute(self, index: int) -> None:
        widget = self._view_at(index)
        if isinstance(widget, EmberWebEngineView):
            page = widget.page()
            if page is not None:
                page.setAudioMuted(not page.isAudioMuted())
                self._sync_tab_audio(widget)

    def _duplicate_tab(self, index: int) -> None:
        widget = self._view_at(index)
        if widget is None:
            return
        if isinstance(widget, LazyTabPlaceholder):
            url_str = widget.url_str.strip()
            title_str = widget.title_str.strip() or "New tab"
        else:
            if widget in self._newtab_views:
                self.title_bar.add_tab("Incognito" if self._incognito else "New tab")
                return
            err_state = self._error_pages.get(widget)
            url_str = err_state.url if err_state is not None else widget.url().toString().strip()
            title_str = widget.title() or "New tab"

        self._skip_next_tab_home = True
        try:
            self.title_bar.add_tab(title_str)
        finally:
            self._skip_next_tab_home = False
        new_view = self.current_webview()
        if new_view is not None and url_str:
            new_view.setUrl(QUrl(url_str))

    def _unload_tab(self, index: int) -> None:
        widget = self._view_at(index)
        split_left, split_right = self.web_container.split_views()
        if (
            not isinstance(widget, EmberWebEngineView)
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
        if widget is None:
            return
        menu = QMenu(self)
        style_context_menu(menu, self._theme)
        is_pinned = self.title_bar.is_tab_pinned(index)
        is_real_view = isinstance(widget, EmberWebEngineView)
        page = widget.page() if is_real_view else None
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
        mute_act.setEnabled(is_real_view)
        mute_act.triggered.connect(lambda _c=False: self._toggle_tab_mute(index))

        unload_act = menu.addAction("Unload tab (free RAM)")
        unload_act.setEnabled(
            is_real_view
            and widget is not self.current_webview()
            and widget is not split_left
            and widget is not split_right
            and widget not in self._newtab_views
            and widget not in self._error_pages
            and (page is not None and page.lifecycleState() != QWebEnginePage.LifecycleState.Discarded)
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

    # ------------------------------------------------------------------
    # Page events, Find, Fullscreen, Permissions, Site Info, Reader, DevTools
    # ------------------------------------------------------------------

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
                self._pre_video_fullscreen_state = {
                    "was_maximized": self.isMaximized(),
                    "was_fullscreen": self.isFullScreen(),
                    "shortcuts_visible": bool(
                        self._shortcuts_sidebar is not None and self._shortcuts_sidebar.isVisible()
                    ),
                    "active_sidebar": self._active_sidebar_name,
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
                if self._shortcuts_sidebar is not None:
                    self._shortcuts_sidebar.setVisible(False)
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
            bar = self._ensure_shortcuts_sidebar()
            bar.setVisible(True)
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
        base = base_domain(clean_host)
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
                build_reader_mode_js(self._theme),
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
            menu = self._sidebars.get("menu")
            if menu is not None:
                menu.set_zoom_percent(round(saved * 100))

    def _on_view_url_changed(self, view: QWebEngineView, url: QUrl) -> None:
        url_str = url.toString().strip()
        is_newtab = url_str.rstrip("/") == NEWTAB_URL
        is_error = url_str.rstrip("/") == ERROR_PAGE_URL
        if not is_newtab:
            self._newtab_views.discard(view)
        if not is_error:
            self._error_pages.pop(view, None)
        err_state = self._error_pages.get(view) if is_error else None
        host = url.host().lower()
        if host and not is_newtab and not is_error:
            self._blocked_by_host[host] = {}
        if url_str and not is_newtab and not is_error and not self._incognito:
            self.history_store.record(url_str, view.title(), view.icon())
            QTimer.singleShot(
                400,
                lambda v=view, u=QUrl(url): self._try_auto_authenticate(v, u),
            )
        if view is self.current_webview():
            line_edit = self.top_bar.search_bar.line_edit
            if not line_edit.hasFocus():
                if is_newtab:
                    line_edit.setText("")
                elif err_state is not None:
                    line_edit.setText(err_state.url)
                else:
                    line_edit.setText(url_str)
            self.top_bar.search_bar.set_site_security("" if (is_newtab or is_error) else url.scheme())
            self._sync_nav_buttons(view)
            self._sync_favourite_star()
            priv = self._sidebars.get("privacy")
            if priv is not None and priv.isVisible():
                self._sync_privacy_ui()
        if not is_newtab and not is_error:
            self._apply_saved_zoom_for_view(view)

    def _on_view_title_changed(self, view: QWebEngineView, title: str) -> None:
        index = self._index_of_view(view)
        if index >= 0:
            self.title_bar.set_tab_title(index, title)
        url_str = view.url().toString().strip()
        if url_str and url_str.rstrip("/") not in (NEWTAB_URL, ERROR_PAGE_URL) and not self._incognito:
            self.history_store.update_title(url_str, title)

    def _on_view_icon_changed(self, view: QWebEngineView, icon: QIcon) -> None:
        index = self._index_of_view(view)
        if index >= 0:
            self.title_bar.set_tab_icon(index, icon)
        url = view.url().toString().strip()
        if url and url.rstrip("/") not in (NEWTAB_URL, ERROR_PAGE_URL):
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
        url_str = url.toString()
        is_newtab = view in self._newtab_views or url_str.rstrip("/") == NEWTAB_URL
        err_state = self._error_pages.get(view)
        is_error = err_state is not None or url_str.rstrip("/") == ERROR_PAGE_URL
        if not line_edit.hasFocus():
            if is_newtab:
                line_edit.setText("")
            elif err_state is not None:
                line_edit.setText(err_state.url)
            else:
                line_edit.setText(url_str)
        self.top_bar.search_bar.set_site_security("" if (is_newtab or is_error) else QUrl(url_str).scheme())
        self.top_bar.search_bar.set_reader_mode(view in self._reader_tabs)
        progress = self._loading_tabs.get(view, 0)
        self.web_container.set_load_progress(progress)
        self.top_bar.refresh_button.set_kind("stop" if 0 < progress < 100 else "refresh")
        self._sync_nav_buttons(view)
        self._sync_favourite_star()
        menu = self._sidebars.get("menu")
        if menu is not None:
            menu.set_zoom_percent(round(view.zoomFactor() * 100))
        priv = self._sidebars.get("privacy")
        if priv is not None and priv.isVisible():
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
        bar = self._ensure_shortcuts_sidebar()
        visible = not bar.isVisible()
        bar.setVisible(visible)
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
        if name is not None:
            self._ensure_sidebar(name)
        self._active_sidebar_name = name
        for key, bar in self._sidebars.items():
            bar.setVisible(key == name)
        self.top_bar.favourites_button.set_active(name == "favourites")
        self.top_bar.downloads_button.set_active(name == "downloads")
        self.top_bar.history_button.set_active(name == "history")
        self.top_bar.menu_button.set_active(
            name in ("menu", "passwords", "privacy", "themes", "search_engine")
        )
        if self._find_bar.isVisible():
            QTimer.singleShot(0, self._find_bar.reposition)

    def _sync_search_engine_ui(self) -> None:
        engine = self._search_engine_store.current_engine()
        menu = self._sidebars.get("menu")
        if menu is not None:
            menu.set_search_engine_name(engine.name)
        self.top_bar.search_bar.set_engine_name(engine.name)

    def _on_theme_selected(self, key: str) -> None:
        self._theme_store.set_preset(key)

    def _on_theme_mode_selected(self, mode: str) -> None:
        self._theme_store.set_mode(mode)

    def _on_theme_store_changed(self, _key: str) -> None:
        self.apply_system_theme()

    def _open_privacy_sidebar(self) -> None:
        self._ensure_sidebar("privacy")
        self._sync_privacy_ui()
        self._set_active_sidebar("privacy")

    def _on_tracker_blocked(self, first_party_host: str, blocked_host: str, category: str) -> None:
        fp = first_party_host.lower()
        bucket = self._blocked_by_host.setdefault(fp, {})
        key = (blocked_host, category)
        bucket[key] = bucket.get(key, 0) + 1
        priv = self._sidebars.get("privacy")
        if priv is not None and priv.isVisible():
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
        menu = self._sidebars.get("menu")
        if menu is not None:
            menu.set_tracker_blocking_status(self._tracker_blocker.is_enabled())
        priv = self._sidebars.get("privacy")
        if priv is not None:
            view = self.current_webview()
            host = view.url().host().lower() if view is not None else ""
            blocked = self._blocked_by_host.get(host, {}) if host else {}
            priv.refresh_state(host, blocked)

    def _toggle_favourites_sidebar(self) -> None:
        self._set_active_sidebar(None if self._active_sidebar_name == "favourites" else "favourites")

    def _toggle_downloads_sidebar(self) -> None:
        self._set_active_sidebar(None if self._active_sidebar_name == "downloads" else "downloads")

    def _open_history_sidebar(self) -> None:
        hist = self._ensure_sidebar("history")
        hist.reset_to_first_page()
        self._set_active_sidebar("history")

    def _toggle_history_sidebar(self) -> None:
        if self._active_sidebar_name == "history":
            self._set_active_sidebar(None)
        else:
            self._open_history_sidebar()

    def _toggle_menu_sidebar(self) -> None:
        if self._active_sidebar_name == "menu":
            self._set_active_sidebar(None)
        else:
            menu = self._ensure_sidebar("menu")
            self._refresh_default_browser_status()
            view = self.current_webview()
            if view is not None:
                menu.set_zoom_percent(round(view.zoomFactor() * 100))
            self._set_active_sidebar("menu")

    def _refresh_default_browser_status(self) -> None:
        self._is_default_browser = is_default_browser()
        menu = self._sidebars.get("menu")
        if menu is not None:
            menu.set_is_default_browser(self._is_default_browser)

    def _set_as_default_browser(self) -> None:
        is_default = set_as_default_browser()
        for win in _OPEN_WINDOWS:
            win._is_default_browser = is_default
            menu = win._sidebars.get("menu")
            if menu is not None:
                menu.set_is_default_browser(is_default)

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
        menu = self._sidebars.get("menu")
        if menu is not None:
            menu.set_zoom_percent(round(clamped * 100))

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
            owns_page = any(
                isinstance(v, EmberWebEngineView) and v.page() is page for v in self._tab_views
            )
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
        if view is None:
            return
        err_state = self._error_pages.pop(view, None)
        if err_state is not None and err_state.url:
            view.setUrl(QUrl(err_state.url))
        else:
            view.reload()

    def _reload_or_stop_page(self) -> None:
        view = self.current_webview()
        if view is None:
            return
        if self.top_bar.refresh_button.kind() == "stop":
            view.stop()
        else:
            self._reload_page()

    def _hard_reload_page(self) -> None:
        view = self.current_webview()
        if view is None:
            return
        err_state = self._error_pages.pop(view, None)
        if err_state is not None and err_state.url:
            view.setUrl(QUrl(err_state.url))
        elif view.page() is not None:
            view.page().triggerAction(QWebEnginePage.WebAction.ReloadAndBypassCache)

    def _navigate_home(self) -> None:
        view = self.current_webview()
        if view is not None:
            self._load_newtab_page(view)

    # ------------------------------------------------------------------
    # Search bar & suggestions
    # ------------------------------------------------------------------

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
            norm = normalize_url(fav.url)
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
            norm = normalize_url(entry.url)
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
            label = f'Search {bang.name} for "{bang_query}"' if bang_query else f"Open {bang.name}"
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

    # ------------------------------------------------------------------
    # Appearance, resize, events & shutdown
    # ------------------------------------------------------------------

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
        page = view.page()
        if page is None or page.lifecycleState() != QWebEnginePage.LifecycleState.Active:
            return
        sig = scrollbar_theme_colors(self._theme)
        if not force and getattr(view, "_scrollbar_theme_sig", None) == sig:
            return
        view._scrollbar_theme_sig = sig
        page.runJavaScript(
            build_scrollbar_theme_js(self._theme),
            QWebEngineScript.ScriptWorldId.ApplicationWorld,
        )

    def _update_appearance(self) -> None:
        maximized_or_full = self.isMaximized() or self.isFullScreen()
        margin = 0 if maximized_or_full else 1
        self._root_layout.setContentsMargins(margin, margin, margin, margin)
        self._root.set_appearance(self._theme, maximized_or_full)
        self.content_area.set_appearance(self._theme, not maximized_or_full)
        self.web_container.set_theme(self._theme)

        if self._shortcuts_sidebar is not None:
            self._shortcuts_sidebar.set_theme(self._theme)
        for name, bar in self._sidebars.items():
            if name == "themes":
                bar.set_theme(self._theme, self._dark_mode, self._theme_store.mode())
            else:
                bar.set_theme(self._theme)
                if name == "menu":
                    bar.set_theme_name(self._theme_store.current_preset().name)

        self.title_bar.set_theme(self._theme)
        self.top_bar.set_theme(self._theme)
        self._search_suggestions.set_theme(self._theme)
        self._find_bar.set_theme(self._theme)
        self._link_preview.set_theme(self._theme)
        self._site_info_popover.set_theme(self._theme)
        self._pill_tooltip.set_theme(self._theme)
        menu_qss = menu_stylesheet(self._theme)
        if menu_qss != self._last_menu_qss:
            self._last_menu_qss = menu_qss
            self.setStyleSheet(menu_qss)
        install_scrollbar_theme(self._profile, self._theme)
        for widget in self._tab_views:
            widget.set_theme(self._theme)
            if isinstance(widget, EmberWebEngineView):
                widget.page().setBackgroundColor(self._theme.background)
                self._apply_scrollbar_theme_to_view(widget)
        self._refresh_open_newtabs()
        self._refresh_open_error_pages()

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
            menu = self._sidebars.get("menu")
            if menu is not None and menu.isVisible():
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
                if isinstance(widget, LazyTabPlaceholder):
                    url_str = widget.url_str.strip()
                    title_str = self.title_bar.tab_title(i) or widget.title_str.strip() or url_str
                else:
                    if widget in self._newtab_views:
                        continue
                    err_state = self._error_pages.get(widget)
                    url_str = err_state.url if err_state is not None else widget.url().toString().strip()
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
        self._loading_tabs.clear()
        self._reader_tabs.clear()
        self._newtab_views.clear()
        self._error_pages.clear()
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


def _flush_all_stores() -> None:
    flush_tracker_blocker()
    flush_shared_stores()


def main() -> int:
    configure_chromium_flags()
    app = QApplication(sys.argv)
    app.setApplicationName("Ember Browser")
    app.setApplicationDisplayName("Ember Browser")
    app.setDesktopFileName(FLATPAK_ID or "ember-browser")
    app.aboutToQuit.connect(_flush_all_stores)
    app_icon = get_app_icon()
    if not app_icon.isNull():
        app.setWindowIcon(app_icon)
    args = sys.argv[1:]
    incognito = any(arg in ("--incognito", "--private", "-i") for arg in args)
    initial_urls = [arg for arg in args if arg and not arg.startswith("-")]
    window = EmberWindow(incognito=incognito, initial_urls=initial_urls or None)
    window.show()
    return app.exec()
