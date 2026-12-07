"""The transparent window a companion lives in.

Important Windows behavior:
- ``FramelessWindowHint`` removes the title bar and border.
- ``WA_TranslucentBackground`` makes the unpainted pixels fully transparent.
- ``Qt.Tool`` keeps the pet out of the taskbar and Alt-Tab list.
- ``WindowStaysOnTopHint`` is applied only when the user wants it.

The window is deliberately "dumb": it paints whatever pixmap it is given and
reports mouse events as signals.  The engine decides what those events mean.
"""

from __future__ import annotations

from PySide6.QtCore import QPoint, QPointF, QRect, QSize, Qt, Signal
from PySide6.QtGui import QColor, QCursor, QGuiApplication, QMouseEvent, QPainter, QPixmap
from PySide6.QtWidgets import QApplication, QWidget


class PetWindow(QWidget):
    clicked = Signal()
    double_clicked = Signal()
    hovered = Signal()
    drag_started = Signal()
    drag_finished = Signal()
    context_requested = Signal(QPoint)
    closed = Signal()

    def __init__(self, parent: QWidget | None = None) -> None:
        flags = (
            Qt.WindowType.FramelessWindowHint
            | Qt.WindowType.Tool
            | Qt.WindowType.WindowStaysOnTopHint
            | Qt.WindowType.NoDropShadowWindowHint
        )
        super().__init__(parent, flags)
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
        self.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating, True)
        self.setAttribute(Qt.WidgetAttribute.WA_NoSystemBackground, True)
        self.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.setMouseTracking(True)
        self.setCursor(Qt.CursorShape.OpenHandCursor)

        self._pixmap: QPixmap | None = None
        self._overlay: QPixmap | None = None
        self._offset = QPoint()
        self._overlay_offset = QPoint()
        self._shadow_enabled = False
        self._press_global: QPoint | None = None
        self._press_offset = QPoint()
        self._dragging = False

    # -- rendering -----------------------------------------------------

    def set_frame(self, pixmap: QPixmap) -> None:
        self._pixmap = pixmap
        self.update()

    def set_frame_offset(self, offset: QPoint) -> None:
        if offset == self._offset:
            return
        self._offset = QPoint(offset)
        self.update()

    def set_overlay(self, pixmap: QPixmap | None) -> None:
        self._overlay = pixmap
        self.update()

    def set_overlay_offset(self, offset: QPoint) -> None:
        if offset == self._overlay_offset:
            return
        self._overlay_offset = QPoint(offset)
        self.update()

    def set_shadow_enabled(self, enabled: bool) -> None:
        if enabled == self._shadow_enabled:
            return
        self._shadow_enabled = enabled
        self.update()

    def set_canvas_size(self, size: QSize) -> None:
        size = QSize(max(1, size.width()), max(1, size.height()))
        if size == self.size():
            return

        was_visible = self.isVisible()
        bottom_center = QPoint(self.x() + self.width() // 2, self.y() + self.height())
        self.resize(size)
        if was_visible:
            self.move(self._clamp_to_screen(QPoint(bottom_center.x() - size.width() // 2, bottom_center.y() - size.height())))

    def paintEvent(self, event) -> None:  # noqa: N802 - Qt naming
        painter = QPainter(self)
        painter.setRenderHints(
            QPainter.RenderHint.Antialiasing | QPainter.RenderHint.SmoothPixmapTransform
        )

        if self._shadow_enabled:
            shadow_width = max(8.0, self.width() * 0.5)
            shadow_height = max(4.0, self.height() * 0.045)
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(QColor(0, 0, 0, 55))
            painter.drawEllipse(
                QPointF(self.width() / 2.0, self.height() - shadow_height / 2.0),
                shadow_width / 2.0,
                shadow_height / 2.0,
            )

        pixmap = self._pixmap
        if pixmap is not None and not pixmap.isNull():
            ratio = pixmap.devicePixelRatio() or 1.0
            width = pixmap.width() / ratio
            height = pixmap.height() / ratio
            x = (self.width() - width) / 2.0 + self._offset.x()
            y = self.height() - height + self._offset.y()
            painter.drawPixmap(QPointF(x, y), pixmap)

        overlay = self._overlay
        if overlay is not None and not overlay.isNull():
            ratio = overlay.devicePixelRatio() or 1.0
            width = overlay.width() / ratio
            height = overlay.height() / ratio
            x = (self.width() - width) / 2.0 + self._overlay_offset.x()
            y = self.height() - height + self._overlay_offset.y()
            painter.drawPixmap(QPointF(x, y), overlay)

    # -- window behavior -----------------------------------------------

    def set_always_on_top(self, enabled: bool) -> None:
        currently_enabled = bool(self.windowFlags() & Qt.WindowType.WindowStaysOnTopHint)
        if currently_enabled == enabled:
            return

        was_visible = self.isVisible()
        position = self.pos()
        self.setWindowFlag(Qt.WindowType.WindowStaysOnTopHint, enabled)
        if was_visible:
            self.show()
            self.move(position)

    # -- PetViewport protocol ------------------------------------------

    def viewport_position(self) -> QPoint:
        return self.pos()

    def viewport_size(self) -> QSize:
        return self.size()

    def available_screen(self) -> QRect:
        screen = self.screen() or QGuiApplication.primaryScreen()
        if screen is None:
            return QRect(0, 0, 1920, 1080)
        return screen.availableGeometry()

    def place_pet(self, position: QPoint) -> None:
        self.move(position)

    def device_pixel_ratio(self) -> float:
        return float(self.devicePixelRatioF())

    def cursor_position(self) -> QPoint:
        return QCursor.pos()

    # -- mouse input ---------------------------------------------------

    def mousePressEvent(self, event: QMouseEvent) -> None:  # noqa: N802
        if event.button() == Qt.MouseButton.LeftButton:
            self._press_global = event.globalPosition().toPoint()
            self._press_offset = self._press_global - self.pos()
            self._dragging = False
            event.accept()
            return
        super().mousePressEvent(event)

    def mouseMoveEvent(self, event: QMouseEvent) -> None:  # noqa: N802
        if self._press_global is None or not (event.buttons() & Qt.MouseButton.LeftButton):
            super().mouseMoveEvent(event)
            return

        global_position = event.globalPosition().toPoint()
        if not self._dragging:
            distance = (global_position - self._press_global).manhattanLength()
            if distance >= QApplication.startDragDistance():
                self._dragging = True
                self.setCursor(Qt.CursorShape.ClosedHandCursor)
                self.drag_started.emit()

        if self._dragging:
            self.move(self._clamp_to_screen(global_position - self._press_offset))
        event.accept()

    def mouseReleaseEvent(self, event: QMouseEvent) -> None:  # noqa: N802
        if event.button() != Qt.MouseButton.LeftButton or self._press_global is None:
            super().mouseReleaseEvent(event)
            return

        was_dragging = self._dragging
        self._reset_drag()
        if was_dragging:
            self.drag_finished.emit()
        else:
            self.clicked.emit()
        event.accept()

    def mouseDoubleClickEvent(self, event: QMouseEvent) -> None:  # noqa: N802
        if event.button() == Qt.MouseButton.LeftButton:
            self.double_clicked.emit()
            event.accept()
            return
        super().mouseDoubleClickEvent(event)

    def contextMenuEvent(self, event) -> None:  # noqa: N802
        self.context_requested.emit(event.globalPos())
        event.accept()

    def enterEvent(self, event) -> None:  # noqa: N802
        if self._press_global is None:
            self.hovered.emit()
        super().enterEvent(event)

    def closeEvent(self, event) -> None:  # noqa: N802
        self.closed.emit()
        event.accept()

    # -- helpers -------------------------------------------------------

    def _reset_drag(self) -> None:
        self._press_global = None
        self._dragging = False
        self.setCursor(Qt.CursorShape.OpenHandCursor)

    def _clamp_to_screen(self, position: QPoint) -> QPoint:
        screen = self.available_screen()
        max_x = max(screen.left(), screen.right() - self.width() + 1)
        max_y = max(screen.top(), screen.bottom() - self.height() + 1)
        return QPoint(
            min(max(position.x(), screen.left()), max_x),
            min(max(position.y(), screen.top()), max_y),
        )
