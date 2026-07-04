"""小泰 AI 专用三角指向气泡：与全局 pointed_tooltip 隔离，互不抢占。"""

from __future__ import annotations

from PyQt6.QtCore import QObject, QPoint, QRect, QEvent
from PyQt6.QtGui import QCursor
from PyQt6.QtWidgets import QApplication, QWidget

from utils.xiaotai.support.pointed_tooltip_core import PointedTooltipController

_xiaotai_controller = PointedTooltipController()


def hide_xiaotai_pointed_tooltip() -> None:
    _xiaotai_controller.hide()


def show_xiaotai_pointed_tooltip(
    text: str,
    *,
    anchor_widget: QWidget | None = None,
    anchor_global_rect: QRect | None = None,
    target_global: QPoint | None = None,
    duration_ms: int = 0,
    max_width: int | None = None,
    pad_h: int | None = None,
    pad_v: int | None = None,
    font_point_size: int | None = None,
) -> bool:
    """显示小泰气泡；收起全局悬停提示以免重叠，但不影响已有小泰气泡。"""
    from utils.xiaotai.support.pointed_tooltip_core import hide_pointed_tooltip

    hide_pointed_tooltip()
    return _xiaotai_controller.show(
        text,
        anchor_widget=anchor_widget,
        anchor_global_rect=anchor_global_rect,
        target_global=target_global,
        duration_ms=duration_ms,
        max_width=max_width,
        pad_h=pad_h,
        pad_v=pad_v,
        font_point_size=font_point_size,
    )


def refresh_xiaotai_pointed_tooltip_theme() -> None:
    _xiaotai_controller.refresh_theme()


def xiaotai_pointed_tooltip_visible() -> bool:
    return _xiaotai_controller.visible()


def xiaotai_pointer_on_surface(global_pos: QPoint | None = None) -> bool:
    """指针是否在小泰锚点或气泡弹层上。"""
    pos = global_pos if global_pos is not None else QCursor.pos()
    return _xiaotai_controller.pointer_on_tooltip_surface(pos)


def install_xiaotai_pointed_tooltip_filter(app) -> None:
    """小泰气泡独立事件过滤：全局悬停/移出不会误关小泰气泡。"""
    if getattr(app, "_xiaotai_pointed_tooltip_filter_installed", False):
        return
    app.installEventFilter(_XiaotaiPointedTooltipAppFilter(app))
    app._xiaotai_pointed_tooltip_filter_installed = True


class _XiaotaiPointedTooltipAppFilter(QObject):
    def __init__(self, app) -> None:
        super().__init__(app)

    def eventFilter(self, watched, event) -> bool:  # noqa: N802
        del watched
        et = event.type()
        if et == QEvent.Type.MouseMove:
            from utils.xiaotai.components.speech_bubble import xiaotai_bubble_sync_pointer_state

            xiaotai_bubble_sync_pointer_state()
            return False

        if et in {
            QEvent.Type.Leave,
            QEvent.Type.Hide,
        }:
            from utils.xiaotai.components.speech_bubble import (
                hide_xiaotai_hover_bubble,
                xiaotai_bubble_mode,
                xiaotai_bubble_sync_pointer_state,
            )

            if xiaotai_bubble_mode() == "hover":
                xiaotai_bubble_sync_pointer_state()
            return False

        if et in {
            QEvent.Type.WindowDeactivate,
            QEvent.Type.ApplicationDeactivate,
        }:
            from utils.xiaotai.components.speech_bubble import (
                hide_xiaotai_hover_bubble,
                hide_xiaotai_speech,
                xiaotai_bubble_mode,
            )

            if xiaotai_bubble_mode() == "hover":
                hide_xiaotai_hover_bubble()
            elif xiaotai_bubble_mode() == "speech":
                hide_xiaotai_speech(restore_hover=False)
            return False

        return False
