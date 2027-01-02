from __future__ import annotations

import math
from dataclasses import dataclass

from PyQt6.QtCore import QEvent, QObject, QPoint, QPointF, QRect, QRectF, QSize, Qt, QTimer, pyqtSignal
from PyQt6.QtGui import QColor, QFont, QFontMetrics, QIcon, QKeyEvent, QMouseEvent, QPainter, QPainterPath, QPalette, QPen
from PyQt6.QtWidgets import QAbstractButton, QApplication, QHBoxLayout, QLineEdit, QWidget

from .constants import star_path
from .overlays import SearchIcon, hide_pill_tooltip, show_pill_tooltip, update_pill_tooltip
from .theme import LIGHT_THEME, ThemeColors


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
                update_pill_tooltip(self, self._tooltip_text)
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
            show_pill_tooltip(self, self._tooltip_text, "below")
        super().enterEvent(event)

    def leaveEvent(self, event: QEvent) -> None:
        self._hovered = False
        hide_pill_tooltip(self)
        self.update()
        super().leaveEvent(event)

    def mousePressEvent(self, event: QMouseEvent) -> None:
        hide_pill_tooltip(self)
        super().mousePressEvent(event)

    def hideEvent(self, event) -> None:
        hide_pill_tooltip(self)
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
            painter.drawPath(star_path(cx, cy, 6.2, 2.7))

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
            update_pill_tooltip(self, self._tooltip_text)

    def sizeHint(self) -> QSize:
        return QSize(26, 26)

    def enterEvent(self, event: QEvent) -> None:
        self._hovered = True
        self.update()
        show_pill_tooltip(self, self._tooltip_text, "below")
        super().enterEvent(event)

    def leaveEvent(self, event: QEvent) -> None:
        self._hovered = False
        hide_pill_tooltip(self)
        self.update()
        super().leaveEvent(event)

    def mousePressEvent(self, event: QMouseEvent) -> None:
        hide_pill_tooltip(self)
        super().mousePressEvent(event)

    def hideEvent(self, event) -> None:
        hide_pill_tooltip(self)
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

        star = star_path(self.width() / 2.0, self.height() / 2.0, 5.8, 2.5)
        if self._favourited:
            painter.setPen(
                QPen(
                    self._theme.accent,
                    1.2,
                    Qt.PenStyle.SolidLine,
                    Qt.PenCapStyle.RoundCap,
                    Qt.PenJoinStyle.RoundJoin,
                )
            )
            painter.setBrush(self._theme.accent)
        else:
            fg = self._theme.foreground if self._hovered else self._theme.muted_foreground
            painter.setPen(
                QPen(
                    fg,
                    1.45,
                    Qt.PenStyle.SolidLine,
                    Qt.PenCapStyle.RoundCap,
                    Qt.PenJoinStyle.RoundJoin,
                )
            )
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
            update_pill_tooltip(self, self._tooltip_text)
        self.update()

    def enterEvent(self, event: QEvent) -> None:
        self._hovered = True
        self.update()
        show_pill_tooltip(self, self._tooltip_text, "below")
        super().enterEvent(event)

    def leaveEvent(self, event: QEvent) -> None:
        self._hovered = False
        hide_pill_tooltip(self)
        self.update()
        super().leaveEvent(event)

    def mousePressEvent(self, event: QMouseEvent) -> None:
        hide_pill_tooltip(self)
        super().mousePressEvent(event)

    def hideEvent(self, event) -> None:
        hide_pill_tooltip(self)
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
                update_pill_tooltip(self, self._tooltip_text)
            self.update()

    def is_active(self) -> bool:
        return self._active

    def enterEvent(self, event: QEvent) -> None:
        self._hovered = True
        self.update()
        show_pill_tooltip(self, self._tooltip_text, "below")
        super().enterEvent(event)

    def leaveEvent(self, event: QEvent) -> None:
        self._hovered = False
        hide_pill_tooltip(self)
        self.update()
        super().leaveEvent(event)

    def mousePressEvent(self, event: QMouseEvent) -> None:
        hide_pill_tooltip(self)
        super().mousePressEvent(event)

    def hideEvent(self, event) -> None:
        hide_pill_tooltip(self)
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

        fg = (
            self._theme.accent
            if self._active
            else (self._theme.foreground if self._hovered else self._theme.muted_foreground)
        )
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

            close_fg = (
                self._theme.foreground
                if (is_active or self._hovered_close == index)
                else self._theme.muted_foreground
            )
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

            if (
                i + 1 < len(tab_rects)
                and i + 1 != self._active_index
                and i != self._hovered_tab
                and (i + 1) != self._hovered_tab
            ):
                sx = round(rect.right()) + 0.5
                painter.setPen(QPen(self._theme.tab_separator, 1.0))
                painter.drawLine(QPointF(sx, rect.top() + 10.0), QPointF(sx, rect.bottom() - 10.0))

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
