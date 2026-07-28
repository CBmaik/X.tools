"""无边框弹窗拖拽与贴边夹紧（ALM / Dialog / MQTT 共用）。"""

from __future__ import annotations

from typing import TYPE_CHECKING, Callable

from PyQt6.QtCore import QPoint, Qt
from PyQt6.QtGui import QMouseEvent
from PyQt6.QtWidgets import QApplication, QFrame, QWidget

if TYPE_CHECKING:
    from components.common.popup_drag import DraggablePopupMixin


def clamp_popup_to_screen(widget: QWidget, pos: QPoint, *, margin: int = 8) -> QPoint:
    screen = QApplication.screenAt(pos) or QApplication.primaryScreen()
    geo = screen.availableGeometry() if screen else None
    if geo is None:
        return pos
    width = max(int(widget.width()), int(widget.sizeHint().width()), 1)
    height = max(int(widget.height()), int(widget.sizeHint().height()), 1)
    x = max(geo.left() + margin, min(pos.x(), geo.right() - width - margin))
    y = max(geo.top() + margin, min(pos.y(), geo.bottom() - height - margin))
    return QPoint(x, y)


def _popup_size(popup: QWidget) -> tuple[int, int]:
    """Prefer laid-out size; fall back to sizeHint / minimum for pre-show popups."""
    popup.ensurePolished()
    hint = popup.sizeHint()
    width = max(int(popup.width()), int(hint.width()), int(popup.minimumWidth() or 0), 1)
    height = max(int(popup.height()), int(hint.height()), int(popup.minimumHeight() or 0), 1)
    return width, height


def clamp_popup_to_host_window(
    popup: QWidget,
    pos: QPoint,
    host: QWidget | None,
    *,
    margin: int = 6,
) -> QPoint:
    """Clamp popup top-left so it stays inside the host's top-level window client area."""
    if host is None:
        return clamp_popup_to_screen(popup, pos, margin=margin)
    win = host.window()
    if win is None:
        return clamp_popup_to_screen(popup, pos, margin=margin)

    width, height = _popup_size(popup)
    top_left = win.mapToGlobal(QPoint(0, 0))
    bottom_right = win.mapToGlobal(QPoint(win.width(), win.height()))
    x = min(max(pos.x(), top_left.x() + margin), bottom_right.x() - width - margin)
    y = min(max(pos.y(), top_left.y() + margin), bottom_right.y() - height - margin)
    return QPoint(int(x), int(y))


def position_popup_below_anchor(
    popup: QWidget,
    anchor: QWidget,
    *,
    gap: int = 5,
    margin: int = 6,
) -> QPoint:
    """Prefer below the anchor; flip above if needed; then clamp to the main window."""
    width, height = _popup_size(popup)
    anchor_bottom_left = anchor.mapToGlobal(anchor.rect().bottomLeft())
    x = anchor_bottom_left.x()
    y = anchor_bottom_left.y() + gap

    win = anchor.window()
    if win is not None:
        bottom = win.mapToGlobal(QPoint(0, win.height())).y()
        if y + height + margin > bottom:
            anchor_top = anchor.mapToGlobal(anchor.rect().topLeft()).y()
            y = anchor_top - height - gap

    return clamp_popup_to_host_window(popup, QPoint(x, y), anchor, margin=margin)


class PopupDragController:
    """Moves a target widget while dragging; optional position resolver (e.g. clamp)."""

    def __init__(
        self,
        target: QWidget,
        *,
        resolve_position: Callable[[QPoint], QPoint] | None = None,
    ) -> None:
        self._target = target
        self._resolve_position = resolve_position
        self._dragging = False
        self._drag_offset = QPoint()

    @property
    def dragging(self) -> bool:
        return self._dragging

    def start(self, global_pos: QPoint) -> None:
        self._dragging = True
        self._drag_offset = global_pos - self._target.frameGeometry().topLeft()

    def update(self, global_pos: QPoint) -> None:
        if not self._dragging:
            return
        pos = global_pos - self._drag_offset
        if self._resolve_position is not None:
            pos = self._resolve_position(pos)
        self._target.move(pos)

    def stop(self) -> None:
        self._dragging = False


class DraggablePopupMixin:
    """为无边框 Tool 弹窗提供统一的拖拽状态与移动处理。"""

    def _init_drag_state(self) -> None:
        self._dragging = False  # compat for subclasses reading the flag
        self._drag_offset = QPoint()
        self._popup_drag = PopupDragController(
            self,  # type: ignore[arg-type]
            resolve_position=self._resolve_drag_position,
        )

    def start_drag(self, global_pos: QPoint) -> None:
        if not hasattr(self, "_popup_drag"):
            self._init_drag_state()
        self._popup_drag.start(global_pos)
        self._dragging = True
        self._drag_offset = global_pos - self.frameGeometry().topLeft()  # type: ignore[attr-defined]

    def update_drag(self, global_pos: QPoint) -> None:
        if hasattr(self, "_popup_drag"):
            self._popup_drag.update(global_pos)

    def stop_drag(self) -> None:
        if hasattr(self, "_popup_drag"):
            self._popup_drag.stop()
        self._dragging = False

    def _resolve_drag_position(self, pos: QPoint) -> QPoint:
        return pos


class DraggablePopupHeader(QFrame):
    def __init__(self, popup: "DraggablePopupMixin", parent: QWidget | None = None):
        super().__init__(parent or popup)  # type: ignore[arg-type]
        self._popup = popup
        self.setCursor(Qt.CursorShape.SizeAllCursor)
        self.setStyleSheet("background: transparent;")

    def mousePressEvent(self, event: QMouseEvent) -> None:
        if event.button() == Qt.MouseButton.LeftButton:
            self._popup.start_drag(event.globalPosition().toPoint())
            event.accept()
            return
        super().mousePressEvent(event)

    def mouseMoveEvent(self, event: QMouseEvent) -> None:
        if event.buttons() & Qt.MouseButton.LeftButton:
            self._popup.update_drag(event.globalPosition().toPoint())
            event.accept()
            return
        super().mouseMoveEvent(event)

    def mouseReleaseEvent(self, event: QMouseEvent) -> None:
        if event.button() == Qt.MouseButton.LeftButton:
            self._popup.stop_drag()
            event.accept()
            return
        super().mouseReleaseEvent(event)
