"""SVG 图标主题着色：浅色背景下将浅灰单色图标转为深灰。"""

from __future__ import annotations

import re
from pathlib import Path

from PyQt6.QtCore import QByteArray

_LIGHT_GRAY_FILLS: tuple[str, ...] = (
    "#e6e6e6",
    "#dbdbdb",
    "#d9d9d9",
    "#cccccc",
    "#c7c7c7",
    "#9da9b7",
    "#b0b0b0",
    "#a0a0a0",
)

_LIGHT_ICON_FILL = "#434343"


def recolor_svg_markup(svg_text: str, *, dark: bool | None = None) -> str:
    if dark is None:
        from utils.theme_palette import is_app_dark

        dark = is_app_dark()
    if dark or not svg_text:
        return svg_text

    result = svg_text
    for gray in _LIGHT_GRAY_FILLS:
        result = re.sub(
            rf'fill="{re.escape(gray)}"',
            f'fill="{_LIGHT_ICON_FILL}"',
            result,
            flags=re.IGNORECASE,
        )
        result = re.sub(
            rf"fill='{re.escape(gray)}'",
            f"fill='{_LIGHT_ICON_FILL}'",
            result,
            flags=re.IGNORECASE,
        )
    return result


def themed_svg_bytes(icon_path: str, *, dark: bool | None = None) -> QByteArray:
    path = Path(icon_path)
    text = path.read_text(encoding="utf-8")
    return QByteArray(recolor_svg_markup(text, dark=dark).encode("utf-8"))


def load_themed_svg_widget(widget, icon_path: str) -> None:
    widget.load(themed_svg_bytes(icon_path))
