"""侧栏主题偏好按钮：单钮循环深色 / 浅色 / 跟随系统。"""

from __future__ import annotations

import math

from PyQt6.QtCore import QPointF, QRectF, Qt
from PyQt6.QtGui import QBrush, QMouseEvent, QPainter, QPainterPath, QPen, QPaintEvent
from PyQt6.QtWidgets import QPushButton

from components.common.icon_paint_utils import apply_icon_render_hints, stroke_pen
from utils.color_utils import qcolor_from_css
from utils.theme_manager import global_theme_manager
from utils.theme_tokens import THEME_DARK, THEME_LIGHT, THEME_SYSTEM, THEME_PREFERENCE_CYCLE


class ThemePreferenceButton(QPushButton):
    """圆角芯片 + 主图标 + 三态指示点，一键循环切换主题偏好。"""

    _DOT_INDEX = {THEME_DARK: 0, THEME_LIGHT: 1, THEME_SYSTEM: 2}

    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        self.setObjectName("SidebarThemeButton")
        self.setFixedSize(40, 40)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.setFlat(True)
        self._hovered = False
        self.clicked.connect(self._on_clicked)
        global_theme_manager.theme_changed.connect(self._on_theme_changed)
        self._sync_tooltip()

    def _on_clicked(self) -> None:
        global_theme_manager.cycle_theme_preference()
        self._sync_tooltip()
        self.update()

    def _on_theme_changed(self, _preference: str) -> None:
        self._sync_tooltip()
        self.update()

    def refresh_theme(self) -> None:
        self._sync_tooltip()
        self.update()

    def _sync_tooltip(self) -> None:
        preference = global_theme_manager.preference
        if preference == THEME_SYSTEM:
            mode = "深色" if global_theme_manager.is_dark else "浅色"
            self.setToolTip(f"主题：跟随系统（当前 {mode}）\n点击切换为深色")
        elif preference == THEME_DARK:
            self.setToolTip("主题：深色\n点击切换为浅色")
        else:
            self.setToolTip("主题：浅色\n点击切换为跟随系统")

    def enterEvent(self, event) -> None:  # type: ignore[override]
        self._hovered = True
        self.update()
        super().enterEvent(event)

    def leaveEvent(self, event) -> None:  # type: ignore[override]
        self._hovered = False
        self.update()
        super().leaveEvent(event)

    def paintEvent(self, event: QPaintEvent | None) -> None:
        del event
        preference = global_theme_manager.preference
        t = global_theme_manager.tokens

        painter = QPainter(self)
        apply_icon_render_hints(painter)

        rect = QRectF(self.rect())
        radius = 10.0

        if preference == THEME_SYSTEM:
            fill = qcolor_from_css(t.accent_soft)
        elif self._hovered:
            fill = qcolor_from_css(t.icon_btn_hover_bg)
        else:
            fill = qcolor_from_css(t.alm_tab_btn_bg)

        if not fill.isValid():
            fill = qcolor_from_css(t.btn_bg)

        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(QBrush(fill))
        painter.drawRoundedRect(rect, radius, radius)

        icon_color = qcolor_from_css(t.text_primary)
        if self._hovered:
            icon_color = qcolor_from_css(t.accent)
        if not icon_color.isValid():
            icon_color = qcolor_from_css(t.icon_hover)

        cx = rect.center().x()
        icon_cy = rect.top() + rect.height() * 0.40
        icon_r = min(rect.width(), rect.height()) * 0.19

        painter.setPen(stroke_pen(icon_color, 1.45))
        painter.setBrush(Qt.BrushStyle.NoBrush)

        if preference == THEME_DARK:
            self._paint_sun(painter, cx, icon_cy, icon_r)
        elif preference == THEME_LIGHT:
            self._paint_moon(painter, cx, icon_cy, icon_r)
        else:
            self._paint_auto(painter, cx, icon_cy, icon_r, icon_color)

        self._paint_mode_dots(painter, rect, preference, t)
        painter.end()

    @staticmethod
    def _paint_sun(painter: QPainter, cx: float, cy: float, r: float) -> None:
        core = float(r) * 0.36
        painter.drawEllipse(QRectF(cx - core, cy - core, core * 2, core * 2))
        ray_in = core * 1.2
        ray_out = float(r) * 0.88
        for angle in range(0, 360, 45):
            rad = math.radians(angle)
            dx, dy = math.sin(rad), -math.cos(rad)
            painter.drawLine(
                QPointF(cx + dx * ray_in, cy + dy * ray_in),
                QPointF(cx + dx * ray_out, cy + dy * ray_out),
            )

    @staticmethod
    def _paint_moon(painter: QPainter, cx: float, cy: float, r: float) -> None:
        radius = float(r) * 0.78
        path = QPainterPath()
        path.addEllipse(QRectF(cx - radius, cy - radius, radius * 2, radius * 2))
        path.addEllipse(QRectF(cx - radius * 0.28, cy - radius, radius * 1.55, radius * 2))
        path.setFillRule(Qt.FillRule.OddEvenFill)
        painter.drawPath(path)

    @staticmethod
    def _paint_auto(painter: QPainter, cx: float, cy: float, r: float, color) -> None:
        radius = float(r) * 0.72
        box = QRectF(cx - radius, cy - radius, radius * 2, radius * 2)
        painter.setBrush(QBrush(color))
        painter.drawChord(box, 90 * 16, 180 * 16)
        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.drawEllipse(box)

    def _paint_mode_dots(
        self,
        painter: QPainter,
        rect: QRectF,
        preference: str,
        tokens,
    ) -> None:
        active_idx = self._DOT_INDEX.get(preference, 0)
        dot_y = rect.bottom() - 7.0
        spacing = 7.0
        start_x = rect.center().x() - spacing

        active_color = qcolor_from_css(tokens.accent)
        idle_color = qcolor_from_css(tokens.alm_filter_hint)
        if not idle_color.isValid():
            idle_color = qcolor_from_css(tokens.text_muted)

        for index in range(len(THEME_PREFERENCE_CYCLE)):
            cx = start_x + index * spacing
            is_active = index == active_idx
            radius = 2.6 if is_active else 2.0
            color = active_color if is_active else idle_color
            if not color.isValid():
                continue
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(QBrush(color))
            painter.drawEllipse(QRectF(cx - radius, dot_y - radius, radius * 2, radius * 2))
