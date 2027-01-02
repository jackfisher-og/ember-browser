from __future__ import annotations

import math
from pathlib import Path
from urllib.parse import urlparse

from PyQt6.QtCore import QEvent, QObject, QPointF, QRect, QRectF, QSize, Qt, QTimer, pyqtSignal
from PyQt6.QtGui import QColor, QFont, QFontMetrics, QIcon, QMouseEvent, QPainter, QPainterPath, QPen
from PyQt6.QtWidgets import (
    QAbstractButton,
    QApplication,
    QFrame,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMenu,
    QPushButton,
    QScrollArea,
    QVBoxLayout,
    QWidget,
)

from .constants import (
    base64_to_icon,
    draw_filetype_icon,
    draw_globe_icon,
    format_bytes,
    format_history_timestamp,
    star_path,
)
from .overlays import (
    MiniIconButton,
    SidebarCloseButton,
    SidebarFilterBar,
    ToggleSwitch,
    hide_pill_tooltip,
    show_pill_tooltip,
)
from .stores import (
    SEARCH_ENGINES,
    DownloadItem,
    DownloadsStore,
    FavouriteItem,
    FavouritesStore,
    HistoryEntry,
    HistoryStore,
    PasswordEntry,
    PasswordsStore,
    SearchEngine,
    SearchEngineStore,
    ShortcutItem,
    ShortcutsStore,
)
from .theme import (
    LIGHT_THEME,
    THEME_PRESETS,
    ThemeColors,
    ThemePreset,
    ThemeStore,
    sidebar_scroll_stylesheet,
    style_context_menu,
)
from .web_engine import TrackerBlocker


class FavouriteRowWidget(QWidget):
    open_requested = pyqtSignal(str)
    remove_requested = pyqtSignal(str)

    def __init__(self, item: FavouriteItem, theme: ThemeColors, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._item = item
        self._icon = base64_to_icon(item.icon_data)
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
            draw_globe_icon(painter, icon_center, self._theme.muted_foreground, radius=6.5)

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
        self._scroll_area.setStyleSheet(sidebar_scroll_stylesheet(theme))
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
            favourites = [f for f in favourites if q in f.title.lower() or q in f.url.lower()]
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
            received = format_bytes(item.received_bytes)
            if item.total_bytes > 0:
                total = format_bytes(item.total_bytes)
                pct = min(100, int((item.received_bytes / item.total_bytes) * 100))
                return f"{received} / {total} · {pct}%"
            return f"{received} · Downloading..." if received else "Downloading..."
        if item.state == "cancelled":
            return "Cancelled"
        if item.state == "interrupted":
            return "Download failed"
        size_text = format_bytes(item.total_bytes if item.total_bytes >= 0 else item.received_bytes)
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
        draw_filetype_icon(painter, icon_rect, self._item.filename, self._theme)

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
                    seg_x = bar_rect.left() + travel * (
                        0.5 - 0.5 * math.cos(self._indeterminate_phase * 2.0 * math.pi)
                    )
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
        self._scroll_area.setStyleSheet(sidebar_scroll_stylesheet(theme))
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
            empty_label = QLabel("No recent downloads.", self._list_container)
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
        self._icon = base64_to_icon(entry.icon_data)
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
        when = format_history_timestamp(self._entry.visited_at)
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
            draw_globe_icon(painter, icon_center, self._theme.muted_foreground, radius=6.5)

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
        self._scroll_area.setStyleSheet(sidebar_scroll_stylesheet(theme))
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
        painter.drawPath(star_path(cx, cy, 5.8, 2.5))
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
            pen = QPen(
                self._theme.muted_foreground,
                1.4,
                Qt.PenStyle.SolidLine,
                Qt.PenCapStyle.RoundCap,
                Qt.PenJoinStyle.RoundJoin,
            )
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

        draw_globe_icon(painter, QPointF(start_x + icon_d / 2.0, cy), self._theme.accent, radius=6.0)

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
        self._add_card_row(
            ember_card,
            "trash",
            "Delete browsing data",
            shortcut="Ctrl+Shift+Del",
            signal=self.clear_data_requested,
        )
        body_layout.addWidget(ember_card)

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
        self._scroll_area.setStyleSheet(sidebar_scroll_stylesheet(theme))
        self.update()

    def paintEvent(self, event) -> None:
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)

        rect = QRectF(0.5, 0.5, self.width() - 1.0, self.height() - 1.0)
        radius = float(self._corner_radius)
        painter.setPen(QPen(self._theme.tab_divider, 1.0))
        painter.setBrush(self._theme.background)
        painter.drawRoundedRect(rect, radius, radius)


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
            draw_globe_icon(painter, QPointF(9.0, 9.0), self._theme.muted_foreground, radius=6.0)


class PasswordRowWidget(QWidget):
    open_requested = pyqtSignal(str)
    remove_requested = pyqtSignal(str)

    def __init__(self, entry: PasswordEntry, theme: ThemeColors, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._entry = entry
        self._icon = base64_to_icon(entry.icon_data)
        self._theme = theme
        self._revealed = False

        self.setMouseTracking(True)

        root = QVBoxLayout(self)
        root.setContentsMargins(10, 8, 8, 8)
        root.setSpacing(4)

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
        self._copy_user_btn.clicked.connect(
            lambda: self._copy_value(entry.username, self._copy_user_btn, "Copy username")
        )

        user_row.addWidget(self._user_label, 1, Qt.AlignmentFlag.AlignVCenter)
        user_row.addWidget(self._copy_user_btn, 0, Qt.AlignmentFlag.AlignVCenter)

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
        self._copy_pw_btn.clicked.connect(
            lambda: self._copy_value(entry.password, self._copy_pw_btn, "Copy password")
        )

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
        self._scroll_area.setStyleSheet(sidebar_scroll_stylesheet(theme))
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
                e for e in entries if q in e.site.lower() or q in e.username.lower() or q in e.url.lower()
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


class PrivacySidebar(QWidget):
    global_toggled = pyqtSignal(bool)
    site_toggled = pyqtSignal(str, bool)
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
        self._scroll_area.setStyleSheet(sidebar_scroll_stylesheet(theme))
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

        preview = self._preset.dark if self._dark_mode else self._preset.light
        swatch = QRectF(10.0, 12.0, 54.0, 38.0)

        swatch_clip = QPainterPath()
        swatch_clip.addRoundedRect(swatch, 6.0, 6.0)
        painter.save()
        painter.setClipPath(swatch_clip)

        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(preview.background)
        painter.drawRect(swatch)

        toolbar_top = swatch.top() + 13.0
        painter.setBrush(preview.toolbar_bg)
        painter.drawRect(QRectF(swatch.left(), toolbar_top, swatch.width(), swatch.bottom() - toolbar_top))
        painter.drawRoundedRect(QRectF(swatch.left() + 6.0, swatch.top() + 4.0, 22.0, 12.0), 3.0, 3.0)

        painter.setBrush(preview.search_bg)
        painter.drawRoundedRect(QRectF(swatch.left() + 6.0, toolbar_top + 6.0, swatch.width() - 12.0, 9.0), 4.5, 4.5)
        painter.setBrush(preview.accent)
        painter.drawEllipse(QPointF(swatch.right() - 10.5, toolbar_top + 10.5), 2.5, 2.5)
        painter.restore()

        painter.setPen(QPen(preview.border, 1.0))
        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.drawRoundedRect(swatch, 6.0, 6.0)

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

            check_pen = QPen(
                QColor("#ffffff"),
                1.6,
                Qt.PenStyle.SolidLine,
                Qt.PenCapStyle.RoundCap,
                Qt.PenJoinStyle.RoundJoin,
            )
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
        self._scroll_area.setStyleSheet(sidebar_scroll_stylesheet(theme))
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
        self._icon = base64_to_icon(item.icon_data)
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
        show_pill_tooltip(self, self._tooltip_text, "right")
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

    def contextMenuEvent(self, event) -> None:
        hide_pill_tooltip(self)
        menu = QMenu(self)
        style_context_menu(menu, self._theme)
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
            draw_globe_icon(
                painter,
                QPointF(self.width() / 2.0, self.height() / 2.0),
                self._theme.muted_foreground,
                radius=7.5,
            )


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
        show_pill_tooltip(self, self._tooltip_text, "right")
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
            lambda _v: hide_pill_tooltip(None, self)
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
            draw_globe_icon(painter, badge_rect.center(), self._theme.muted_foreground, radius=7.0)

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

            check_pen = QPen(
                QColor("#ffffff"),
                1.6,
                Qt.PenStyle.SolidLine,
                Qt.PenCapStyle.RoundCap,
                Qt.PenJoinStyle.RoundJoin,
            )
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
        self._store.ensure_icons_fetched()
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
        self._scroll_area.setStyleSheet(sidebar_scroll_stylesheet(theme))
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
