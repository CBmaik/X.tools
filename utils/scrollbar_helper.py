"""轻量滚动条安装：供小泰对话弹窗复用项目 CustomScrollBar。"""
from __future__ import annotations

from PyQt6.QtCore import Qt, QTimer
from PyQt6.QtWidgets import QAbstractScrollArea, QScrollBar

from components.custom_scrollbar import CustomScrollBar


def _already_installed(host: QAbstractScrollArea) -> bool:
    try:
        return isinstance(host.verticalScrollBar(), CustomScrollBar)
    except RuntimeError:
        return False


def install_custom_scrollbars(host: QAbstractScrollArea) -> bool:
    if getattr(host, "_custom_scrollbars_installed", False) or _already_installed(host):
        host._custom_scrollbars_installed = True
        return False

    vertical = CustomScrollBar(Qt.Orientation.Vertical, host)
    host.setVerticalScrollBar(vertical)
    horizontal = None
    if host.horizontalScrollBarPolicy() != Qt.ScrollBarPolicy.ScrollBarAlwaysOff:
        horizontal = CustomScrollBar(Qt.Orientation.Horizontal, host)
        host.setHorizontalScrollBar(horizontal)

    host._custom_vertical_scrollbar = vertical
    host._custom_horizontal_scrollbar = horizontal
    host._custom_scrollbars_installed = True
    QTimer.singleShot(0, lambda: vertical.update())
    return True
