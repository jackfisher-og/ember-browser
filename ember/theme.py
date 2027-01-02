from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path

from PyQt6.QtCore import QObject, Qt, pyqtSignal
from PyQt6.QtGui import QColor, QGuiApplication, QIcon, QPalette
from PyQt6.QtWidgets import QApplication, QMenu

from .constants import THEME_PATH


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


def get_theme_store() -> ThemeStore:
    global _SHARED_THEME_STORE
    if _SHARED_THEME_STORE is None:
        _SHARED_THEME_STORE = ThemeStore(parent=QApplication.instance())
    return _SHARED_THEME_STORE


def is_system_dark_mode(app: QGuiApplication) -> bool:
    scheme = app.styleHints().colorScheme()
    if scheme == Qt.ColorScheme.Dark:
        return True
    if scheme == Qt.ColorScheme.Light:
        return False
    return app.palette().color(QPalette.ColorRole.Window).lightness() < 128


def menu_stylesheet(theme: ThemeColors) -> str:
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


def style_context_menu(menu: QMenu, theme: ThemeColors, strip_icons: bool = False) -> None:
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
    menu.setStyleSheet(menu_stylesheet(theme))

    if strip_icons:
        for action in menu.actions():
            action.setIcon(QIcon())
            sub = action.menu()
            if sub is not None:
                style_context_menu(sub, theme, strip_icons=True)


def sidebar_scroll_stylesheet(theme: ThemeColors) -> str:
    handle_color = theme.tab_separator.name()
    return f"""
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
