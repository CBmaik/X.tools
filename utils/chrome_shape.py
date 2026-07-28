"""主窗 chrome 内容区几何：阴影 pad 内的圆角可视区。"""

from __future__ import annotations

from PyQt6.QtCore import QRect, QRectF
from PyQt6.QtGui import QPainterPath, QRegion
from PyQt6.QtWidgets import QWidget


def chrome_shadow_pad(host: QWidget | None) -> int:
    if host is None:
        return 0
    getter = getattr(host, "_chrome_shadow_pad", None)
    if callable(getter):
        try:
            return max(0, int(getter()))
        except Exception:
            pass
    return 0


def chrome_corner_radius(host: QWidget | None) -> int:
    if host is None:
        return 0
    getter = getattr(host, "_window_corner_radius", None)
    if callable(getter):
        try:
            return max(0, int(getter()))
        except Exception:
            pass
    return 0


def chrome_content_rect(host: QWidget) -> QRect:
    """主窗客户区内不透明圆角内容区（扣除阴影 pad）。"""
    pad = chrome_shadow_pad(host)
    return host.rect().adjusted(pad, pad, -pad, -pad)


def chrome_content_path(host: QWidget) -> QPainterPath:
    """用于蒙版 / 启动页裁剪的圆角路径（宿主坐标）。"""
    content = chrome_content_rect(host)
    radius = chrome_corner_radius(host)
    path = QPainterPath()
    if radius > 0:
        path.addRoundedRect(QRectF(content), float(radius), float(radius))
    else:
        path.addRect(QRectF(content))
    return path


def chrome_content_region(host: QWidget) -> QRegion:
    """用于 setMask，使圆角外不接收鼠标与绘制溢出。"""
    path = chrome_content_path(host)
    return QRegion(path.toFillPolygon().toPolygon())
