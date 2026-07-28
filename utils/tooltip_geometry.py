from __future__ import annotations

from PyQt6.QtCore import QPoint, QRect
from PyQt6.QtWidgets import QApplication


def clamp_point_to_rect(bounds: QRect, x: int, y: int, width: int, height: int) -> QPoint:
    if x + width > bounds.right():
        x = bounds.right() - width
    if y + height > bounds.bottom():
        y = bounds.bottom() - height
    x = max(bounds.left(), x)
    y = max(bounds.top(), y)
    return QPoint(x, y)


def clamp_rect_to_rect(rect: QRect, bounds: QRect) -> QRect:
    width = rect.width()
    height = rect.height()
    point = clamp_point_to_rect(bounds, rect.x(), rect.y(), width, height)
    if width > bounds.width():
        point.setX(bounds.left())
    if height > bounds.height():
        point.setY(bounds.top())
    return QRect(point.x(), point.y(), width, height)


def available_screen_geometry_at(point: QPoint) -> QRect:
    screen = QApplication.screenAt(point) or QApplication.primaryScreen()
    if screen is None:
        return QRect(0, 0, 1920, 1080)
    return screen.availableGeometry()