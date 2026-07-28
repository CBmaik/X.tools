"""Compatibility re-export — canonical implementation is utils.rounded_tooltip."""

from utils.rounded_tooltip import (  # noqa: F401
    HoverTooltipController,
    PointedTooltipController,
    hide_pointed_tooltip,
    hide_pointed_tooltip_if_away,
    install_pointed_tooltip_filter,
    pointed_tooltip_visible,
    refresh_pointed_tooltip_theme,
    show_pointed_tooltip,
    show_pointed_tooltip_follow,
)

__all__ = [
    "HoverTooltipController",
    "PointedTooltipController",
    "hide_pointed_tooltip",
    "hide_pointed_tooltip_if_away",
    "install_pointed_tooltip_filter",
    "pointed_tooltip_visible",
    "refresh_pointed_tooltip_theme",
    "show_pointed_tooltip",
    "show_pointed_tooltip_follow",
]
