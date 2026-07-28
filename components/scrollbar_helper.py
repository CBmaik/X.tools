"""项目滚动条统一入口：转发至 alm.support.scrollbar_helper。"""

from components.alm.support.scrollbar_helper import (  # noqa: F401
    GlobalScrollbarInstaller,
    cleanup_custom_scrollbars,
    install_combo_scrollbars,
    install_custom_scrollbars,
    install_global_scrollbars,
    suppress_extra_scrollbars,
    suppress_header_view_scrollbars,
    suppress_related_scrollbars,
    suppress_scroll_area_corner,
)

__all__ = [
    "GlobalScrollbarInstaller",
    "cleanup_custom_scrollbars",
    "install_combo_scrollbars",
    "install_custom_scrollbars",
    "install_global_scrollbars",
    "suppress_extra_scrollbars",
    "suppress_header_view_scrollbars",
    "suppress_related_scrollbars",
    "suppress_scroll_area_corner",
]
