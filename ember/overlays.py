from __future__ import annotations

import time
from typing import TYPE_CHECKING

from PyQt6.QtCore import QEvent, QObject, QPoint, QPointF, QRect, QRectF, QSize, Qt, QTimer, QUrl, pyqtSignal
from PyQt6.QtGui import QColor, QFont, QFontMetrics, QKeyEvent, QMouseEvent, QPainter, QPainterPath, QPen
from PyQt6.QtWidgets import QAbstractButton, QDialog, QHBoxLayout, QLabel, QLineEdit, QPushButton, QVBoxLayout, QWidget

from .constants import base64_to_icon, draw_globe_icon, star_path
from .theme import LIGHT_THEME, ThemeColors

if TYPE_CHECKING:
    from .stores import SearchSuggestion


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

        fg = (
            self._theme.accent
            if self._kind == "check"
            else (self._theme.foreground if self._hovered else self._theme.muted_foreground)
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


class PillTooltip(QWidget):
    """Themed, pill-shaped in-window tooltip overlay (Wayland-safe)."""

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


def show_pill_tooltip(widget: QWidget, text: str, placement: str = "below") -> None:
    win = widget.window()
    tooltip = getattr(win, "_pill_tooltip", None)
    if isinstance(tooltip, PillTooltip):
        tooltip.schedule_for(widget, text, placement)


def update_pill_tooltip(widget: QWidget, text: str) -> None:
    win = widget.window()
    tooltip = getattr(win, "_pill_tooltip", None)
    if isinstance(tooltip, PillTooltip):
        tooltip.update_text_for(widget, text)


def hide_pill_tooltip(widget: QWidget | None = None, owner: QWidget | None = None) -> None:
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

    site_tracker_toggled = pyqtSignal(str, bool)
    clear_site_cookies_requested = pyqtSignal(str)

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

        is_dark = self._theme.background.lightness() < 128
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(QColor(0, 0, 0, 62 if is_dark else 24))
        painter.drawRoundedRect(card.adjusted(-2.0, 2.0, 2.0, 5.0), r + 2.0, r + 2.0)
        painter.setBrush(QColor(0, 0, 0, 92 if is_dark else 38))
        painter.drawRoundedRect(card.adjusted(-0.5, 1.0, 0.5, 2.5), r + 0.5, r + 0.5)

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
                icon = base64_to_icon(item.icon_data)
                if icon is not None and not icon.isNull():
                    painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform, True)
                    icon.paint(
                        painter,
                        QRect(int(icon_cx - 8.0), int(icon_cy - 8.0), 16, 16),
                        Qt.AlignmentFlag.AlignCenter,
                    )
                elif item.kind == "favourite":
                    star = star_path(icon_cx, icon_cy, 6.0, 2.6)
                    painter.setPen(Qt.PenStyle.NoPen)
                    painter.setBrush(self._theme.accent)
                    painter.drawPath(star)
                else:
                    draw_globe_icon(painter, QPointF(icon_cx, icon_cy), self._theme.muted_foreground, radius=5.6)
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

                if is_hovered or is_selected:
                    fill_rect = self._fill_button_rect(rr)
                    fcx = fill_rect.center().x()
                    fcy = fill_rect.center().y()
                    if is_hovered and self._hovered_fill:
                        painter.setPen(Qt.PenStyle.NoPen)
                        painter.setBrush(self._theme.button_pressed)
                        painter.drawEllipse(QPointF(fcx, fcy), 11.0, 11.0)
                    arrow_color = (
                        self._theme.foreground
                        if (is_hovered and self._hovered_fill)
                        else self._theme.muted_foreground
                    )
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
                    star = star_path(rr.right() - 14.0, rr.center().y(), 4.8, 2.1)
                    painter.setPen(Qt.PenStyle.NoPen)
                    painter.setBrush(self._theme.accent)
                    painter.drawPath(star)
