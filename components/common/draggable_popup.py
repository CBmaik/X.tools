"""兼容别名：与 popup_drag 相同，供旧路径 `components.common.draggable_popup` 使用。"""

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
