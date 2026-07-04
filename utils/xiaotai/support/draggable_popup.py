"""无边框锚点弹窗的拖拽逻辑与可拖动标题栏。"""

from __future__ import annotations

from typing import TYPE_CHECKING

from PyQt6.QtCore import QPoint, Qt
from PyQt6.QtGui import QMouseEvent
from PyQt6.QtWidgets import QApplication, QFrame, QWidget

if TYPE_CHECKING:
    from utils.xiaotai.support.draggable_popup import DraggablePopupMixin


def clamp_popup_to_screen(
    pos: QPoint,
    width: int,
    height: int,
    *,
    margin: int = 8,
    anchor_point: QPoint | None = None,
) -> QPoint:
    """将位置限制在屏幕可用区域内。
    
    Args:
        pos: 目标位置
        width: 弹窗宽度
        height: 弹窗高度
        margin: 边缘边距（默认8像素）
        anchor_point: 可选的锚点位置，用于确定使用哪个屏幕
    
    Returns:
        限制后的位置
    """
    target = anchor_point if anchor_point is not None else pos
    screen = QApplication.screenAt(target) or QApplication.primaryScreen()
    geo = screen.availableGeometry() if screen else None
    if geo is None:
        return pos
    x = max(geo.left() + margin, min(pos.x(), geo.right() - width - margin))
    y = max(geo.top() + margin, min(pos.y(), geo.bottom() - height - margin))
    return QPoint(x, y)


class DraggablePopupMixin:
    """为无边框 Tool 弹窗提供统一的拖拽状态与移动处理。"""

    def _init_drag_state(self) -> None:
        self._dragging = False
        self._drag_offset = QPoint()

    def start_drag(self, global_pos: QPoint) -> None:
        self._dragging = True
        self._drag_offset = global_pos - self.frameGeometry().topLeft()

    def update_drag(self, global_pos: QPoint) -> None:
        if self._dragging:
            self.move(self._resolve_drag_position(global_pos - self._drag_offset))

    def stop_drag(self) -> None:
        self._dragging = False

    def _resolve_drag_position(self, pos: QPoint) -> QPoint:
        return clamp_popup_to_screen(pos, self.width(), self.height())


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
