from __future__ import annotations

from PyQt6.QtCore import Qt
from PyQt6.QtWidgets import QWidget

POINTER_CURSOR = Qt.CursorShape.PointingHandCursor


def apply_pointer_cursor(widget: QWidget | None, *, recursive: bool = False) -> None:
    """为可点击控件设置手型光标；recursive 时同步子控件（避免 QLabel 覆盖父级光标）。"""
    if widget is None:
        return
    widget.setCursor(POINTER_CURSOR)
    if recursive:
        for child in widget.findChildren(QWidget):
            child.setCursor(POINTER_CURSOR)
