"""兼容 re-export：拖拽弹层已迁至 components.common.popup_drag。"""

from components.common.popup_drag import *  # noqa: F403
from components.common.popup_drag import (
    DraggablePopupHeader,
    DraggablePopupMixin,
    PopupDragController,
    clamp_popup_to_host_window,
    clamp_popup_to_screen,
    position_popup_below_anchor,
)

__all__ = [
    "PopupDragController",
    "DraggablePopupMixin",
    "DraggablePopupHeader",
    "clamp_popup_to_screen",
    "clamp_popup_to_host_window",
    "position_popup_below_anchor",
]
