"""侧栏主题切换：单图标循环 跟随系统 → 深色 → 浅色。"""

from __future__ import annotations

import math
from typing import Dict, Tuple

from PyQt6.QtCore import Qt, QSize, QRectF, QPointF
from PyQt6.QtGui import QIcon, QPainter, QPen, QColor, QPixmap, QBrush, QPainterPath
from PyQt6.QtWidgets import QPushButton

from utils.app_theme_manager import (
    THEME_DARK,
    THEME_LIGHT,
    THEME_SYSTEM,
    global_app_theme_manager,
)
from utils.theme_palette import chrome_icon_color

_ICON_CACHE: Dict[Tuple[str, int, str], QIcon] = {}

_PREFERENCE_LABELS = {
    THEME_SYSTEM: "跟随系统",
    THEME_DARK: "深色",
    THEME_LIGHT: "浅色",
}

_CYCLE_HINT = {
    THEME_SYSTEM: THEME_DARK,
    THEME_DARK: THEME_LIGHT,
    THEME_LIGHT: THEME_SYSTEM,
}


def clear_theme_toggle_icon_cache() -> None:
    _ICON_CACHE.clear()


def _tooltip_for(preference: str) -> str:
    label = _PREFERENCE_LABELS.get(preference, preference)
    next_pref = _CYCLE_HINT.get(preference, THEME_DARK)
    next_label = _PREFERENCE_LABELS.get(next_pref, next_pref)
    return f"主题：{label}（点击切换为{next_label}）"


def _theme_icon(preference: str, logical_size: int = 64) -> QIcon:
    color = chrome_icon_color()
    key = (preference, logical_size, color)
    if key in _ICON_CACHE:
        return _ICON_CACHE[key]

    pm = QPixmap(logical_size, logical_size)
    pm.fill(Qt.GlobalColor.transparent)
    painter = QPainter(pm)
    try:
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        pen = QPen(QColor(color))
        pen.setWidthF(max(1.25, logical_size / 22.0))
        pen.setCapStyle(Qt.PenCapStyle.RoundCap)
        painter.setPen(pen)
        brush = QBrush(QColor(color))

        s = float(logical_size)
        cx, cy = s * 0.5, s * 0.5
        r = s * 0.28

        if preference == THEME_LIGHT:
            painter.setBrush(brush)
            painter.drawEllipse(QRectF(cx - r, cy - r, 2 * r, 2 * r))
            painter.setBrush(Qt.BrushStyle.NoBrush)
            ray_len = s * 0.12
            gap = r + s * 0.06
            for i in range(8):
                angle_rad = math.radians(i * 45.0)
                inner = gap
                outer = gap + ray_len
                x1 = cx + inner * math.cos(angle_rad)
                y1 = cy - inner * math.sin(angle_rad)
                x2 = cx + outer * math.cos(angle_rad)
                y2 = cy - outer * math.sin(angle_rad)
                painter.drawLine(QPointF(x1, y1), QPointF(x2, y2))
        elif preference == THEME_DARK:
            moon = QPainterPath()
            moon.addEllipse(QRectF(cx - r, cy - r, 2 * r, 2 * r))
            cut = QPainterPath()
            cut.addEllipse(QRectF(cx + r * 0.35, cy - r * 0.95, r * 1.9, r * 1.9))
            crescent = moon.subtracted(cut)
            painter.fillPath(crescent, brush)
        else:
            painter.setBrush(Qt.BrushStyle.NoBrush)
            painter.drawEllipse(QRectF(cx - r, cy - r, 2 * r, 2 * r))
            painter.setBrush(brush)
            painter.drawPie(QRectF(cx - r, cy - r, 2 * r, 2 * r), 90 * 16, 180 * 16)
            painter.setBrush(Qt.BrushStyle.NoBrush)
            painter.drawLine(QPointF(cx, cy - r), QPointF(cx, cy + r))
    finally:
        painter.end()
    icon = QIcon(pm)
    _ICON_CACHE[key] = icon
    return icon


class ThemeToggleButton(QPushButton):
    """侧栏主题切换按钮：点击在 跟随系统 / 深色 / 浅色 间循环。"""

    _icon_logical = 64
    _icon_display = QSize(22, 22)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setFixedSize(35, 35)
        self.setIconSize(self._icon_display)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.setStyleSheet(
            "QPushButton { background: transparent; border: none; padding: 0; }"
            "QPushButton:hover { background: rgba(128,128,128,0.15); border-radius: 6px; }"
        )
        self.clicked.connect(self._on_clicked)
        global_app_theme_manager.preference_changed.connect(self._sync_from_preference)
        self._sync_from_preference(global_app_theme_manager.preference)

    def _on_clicked(self) -> None:
        global_app_theme_manager.cycle_preference()

    def _sync_from_preference(self, preference: str = "") -> None:
        pref = preference or global_app_theme_manager.preference
        self.setIcon(_theme_icon(pref, self._icon_logical))
        self.setToolTip(_tooltip_for(pref))

    def apply_theme(self) -> None:
        clear_theme_toggle_icon_cache()
        self._sync_from_preference()
