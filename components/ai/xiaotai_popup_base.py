from __future__ import annotations

from typing import TYPE_CHECKING

from PyQt6.QtCore import QEvent, QObject, QPoint, Qt
from PyQt6.QtGui import QColor
from PyQt6.QtWidgets import QGraphicsDropShadowEffect, QWidget

from components.common.draggable_popup import (
    DraggablePopupHeader,
    DraggablePopupMixin,
    clamp_popup_to_screen,
)

from components.alm.theme_bridge.component_styles import (
    xiaotai_input_popup_stylesheet,
    xiaotai_reply_popup_stylesheet,
)
from components.alm.theme_bridge import global_theme_manager

if TYPE_CHECKING:
    from components.ai.xiaotai_chat_controller import XiaotaiChatController


def _apply_popup_shadow(widget: QWidget) -> None:
    effect = QGraphicsDropShadowEffect(widget)
    effect.setBlurRadius(28)
    effect.setOffset(0, 8)
    alpha = 90 if global_theme_manager.is_dark else 50
    effect.setColor(QColor(0, 0, 0, alpha))
    widget.setGraphicsEffect(effect)


class _XiaotaiHostWindowBridge(QObject):
    """主窗口最小化/隐藏时同步收起悬浮 AI，移动时重排位置。"""

    def __init__(self, controller: "XiaotaiChatController"):
        super().__init__(controller.host)
        self._controller = controller
        controller.host.installEventFilter(self)

    def eventFilter(self, watched: QObject, event: QEvent) -> bool:
        if watched is not self._controller.host:
            return False
        event_type = event.type()
        if event_type == QEvent.Type.WindowStateChange:
            if self._controller.host.isMinimized():
                if not self._controller._is_desktop_floating_anchor():
                    self._controller._suppress_popups_for_host()
            else:
                self._controller._restore_popups_for_host()
        elif event_type in (QEvent.Type.Hide, QEvent.Type.Close):
            if (
                not self._controller.host.isVisible()
                and not self._controller._is_desktop_floating_anchor()
            ):
                self._controller._suppress_popups_for_host()
        elif event_type == QEvent.Type.Show:
            if (
                self._controller.host.isVisible()
                and not self._controller.host.isMinimized()
            ):
                self._controller._restore_popups_for_host()
        elif event_type in (QEvent.Type.Move, QEvent.Type.Resize):
            floating = getattr(self._controller.host, "ai_floating_icon", None)
            try:
                if floating is not None and not floating.is_desktop_floating():
                    floating.clamp_in_parent()
                    floating.raise_()
            except RuntimeError:
                pass
            if not self._controller._is_desktop_floating_anchor():
                self._controller.relayout_popups()
        return False

class _XiaotaiPopupBase(DraggablePopupMixin, QWidget):
    def __init__(
        self,
        anchor: QWidget,
        owner: QWidget,
        *,
        object_name: str = "XiaotaiChatPopup",
    ):
        super().__init__(owner)
        self._anchor = anchor
        self._init_drag_state()
        self.setObjectName(object_name)
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        self.setWindowFlags(
            Qt.WindowType.Tool | Qt.WindowType.FramelessWindowHint
        )
        self.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating, False)
        global_theme_manager.theme_changed.connect(self.apply_theme)

    def _resolve_drag_position(self, pos: QPoint) -> QPoint:
        controller = getattr(self, "_controller", None)
        if controller is not None:
            return controller.clamp_popup_top_left(self, pos)
        return clamp_popup_to_screen(self, pos)

    def apply_theme(self, _theme: str = "") -> None:
        name = self.objectName()
        if name == "XiaotaiReplyPopup":
            self.setStyleSheet(xiaotai_reply_popup_stylesheet())
        else:
            self.setStyleSheet(xiaotai_input_popup_stylesheet())

    def showEvent(self, event) -> None:
        super().showEvent(event)
        self._reposition()

    def _reposition(self) -> None:
        self.adjustSize()


_DraggableHeader = DraggablePopupHeader
