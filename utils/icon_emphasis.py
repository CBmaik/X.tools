"""Sidebar nav icon emphasis: full-color active vs muted inactive PNG variants."""

from __future__ import annotations

from collections import OrderedDict

from PyQt6.QtCore import Qt, QSize
from PyQt6.QtGui import QIcon, QImage, QPixmap, QColor

_CACHE_MAX = 64
_png_icon_cache: OrderedDict[str, QIcon] = OrderedDict()


def _cache_key(path: str, size: QSize, *, active: bool, disabled: bool) -> str:
    state = "active" if active else ("disabled" if disabled else "muted")
    return f"{path}|{size.width()}x{size.height()}|{state}"


def _store_cache(key: str, icon: QIcon) -> QIcon:
    _png_icon_cache[key] = icon
    _png_icon_cache.move_to_end(key)
    while len(_png_icon_cache) > _CACHE_MAX:
        _png_icon_cache.popitem(last=False)
    return icon


def nav_png_icon(
    source_path: str,
    size: QSize,
    *,
    active: bool,
    disabled: bool = False,
) -> QIcon | None:
    """Return sidebar PNG icon for active (full color) or inactive/disabled (grey)."""
    if not source_path:
        return None

    key = _cache_key(source_path, size, active=active, disabled=disabled)
    cached = _png_icon_cache.get(key)
    if cached is not None:
        _png_icon_cache.move_to_end(key)
        return cached

    if active and not disabled:
        icon = QIcon(source_path)
        return _store_cache(key, icon)

    opacity = 0.32 if disabled else 0.52
    image = QImage(source_path)
    if image.isNull():
        return None
    image = image.convertToFormat(QImage.Format.Format_ARGB32)
    for y in range(image.height()):
        for x in range(image.width()):
            color = image.pixelColor(x, y)
            if color.alpha() == 0:
                continue
            gray = int(0.299 * color.red() + 0.587 * color.green() + 0.114 * color.blue())
            alpha = max(0, min(255, int(color.alpha() * opacity)))
            image.setPixelColor(x, y, QColor(gray, gray, gray, alpha))

    pixmap = QPixmap.fromImage(image).scaled(
        size,
        Qt.AspectRatioMode.KeepAspectRatio,
        Qt.TransformationMode.SmoothTransformation,
    )
    return _store_cache(key, QIcon(pixmap))
