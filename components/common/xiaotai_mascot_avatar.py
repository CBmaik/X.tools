"""小泰形象：AI 轨道光弧 + 轻呼吸动效，供悬浮球与对话条复用。"""

from __future__ import annotations

import math
from enum import Enum

from PyQt6.QtCore import QPointF, QRectF, Qt, QTimer
from PyQt6.QtGui import QColor, QLinearGradient, QPainter, QPainterPath, QPen, QPixmap, QRadialGradient
from PyQt6.QtWidgets import QSizePolicy, QWidget

from components.common.ai_mascot import load_xiaotai_mascot_pixmap
from components.common.icon_paint_utils import apply_icon_render_hints
from components.alm.theme_bridge import global_theme_manager


class MascotVisualState(str, Enum):
    IDLE = "idle"
    HOVER = "hover"
    ACTIVE = "active"
    BUSY = "busy"


def _alpha(value: float) -> int:
    return max(0, min(255, int(round(value))))


class XiaotaiMascotAvatar(QWidget):
    """绘制小泰立绘：轨道光弧示意 AI，忙碌时扫描 + 旋转指示。"""

    _TICK_MS = 50

    def __init__(
        self,
        parent: QWidget | None = None,
        *,
        mascot_size: int = 56,
        padding: int = 10,
        halo_base: int | None = None,
        halo_padding: int | None = None,
        animate: bool = True,
        show_glow: bool = True,
        show_ai_ring: bool = True,
    ) -> None:
        super().__init__(parent)
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
        self.setSizePolicy(QSizePolicy.Policy.Fixed, QSizePolicy.Policy.Fixed)
        self._mascot_size = max(16, mascot_size)
        self._padding = max(0, padding)
        self._halo_base = halo_base
        self._halo_padding = halo_padding
        self._animate = animate
        self._show_glow = show_glow
        self._show_ai_ring = show_ai_ring
        self._state = MascotVisualState.IDLE
        self._hovered = False
        self._dragging = False
        self._phase = 0.0
        self._pixmap = load_xiaotai_mascot_pixmap(self._mascot_size, self._mascot_size)
        self._resync_geometry()

        self._timer = QTimer(self)
        self._timer.setInterval(self._TICK_MS)
        self._timer.timeout.connect(self._on_tick)

        global_theme_manager.theme_changed.connect(self._on_theme_changed)
        if self.isVisible():
            self._sync_timer()

    def _resync_geometry(self) -> None:
        side = self._mascot_size + self._padding * 2
        self.setFixedSize(side, side)

    def mascot_size(self) -> int:
        return self._mascot_size

    def set_visual_state(self, state: str | MascotVisualState) -> None:
        try:
            self._state = (
                state
                if isinstance(state, MascotVisualState)
                else MascotVisualState(str(state))
            )
        except ValueError:
            self._state = MascotVisualState.IDLE
        if self._state != MascotVisualState.HOVER:
            self._hovered = False
        self._sync_timer()
        self.update()

    def set_dragging(self, dragging: bool) -> None:
        self._dragging = bool(dragging)
        self._sync_timer()
        self.update()

    def _on_theme_changed(self, _theme: str = "") -> None:
        self.update()

    def _tick_speed(self, state: MascotVisualState) -> float:
        if state == MascotVisualState.BUSY:
            return 0.15
        if state == MascotVisualState.ACTIVE:
            return 0.078
        if state == MascotVisualState.HOVER:
            return 0.072
        return 0.048

    def _needs_animation(self, state: MascotVisualState | None = None) -> bool:
        if not self._animate or not self.isVisible() or self._dragging:
            return False
        state = state if state is not None else self._resolve_paint_state()
        return state != MascotVisualState.IDLE or self._hovered

    def _sync_timer(self) -> None:
        if self._needs_animation():
            if not self._timer.isActive():
                self._timer.start()
        elif self._timer.isActive():
            self._timer.stop()

    def _on_tick(self) -> None:
        if not self._needs_animation():
            self._sync_timer()
            return
        state = self._resolve_paint_state()
        speed = self._tick_speed(state)
        self._phase = (self._phase + speed) % (math.tau * 8)
        self.update()

    def showEvent(self, event) -> None:
        super().showEvent(event)
        self._sync_timer()

    def hideEvent(self, event) -> None:
        if self._timer.isActive():
            self._timer.stop()
        super().hideEvent(event)

    def enterEvent(self, event) -> None:
        self._hovered = True
        if self._state not in (MascotVisualState.ACTIVE, MascotVisualState.BUSY):
            self._state = MascotVisualState.HOVER
        self._sync_timer()
        self.update()
        super().enterEvent(event)

    def leaveEvent(self, event) -> None:
        self._hovered = False
        if self._state == MascotVisualState.HOVER:
            self._state = MascotVisualState.IDLE
        self._sync_timer()
        self.update()
        super().leaveEvent(event)

    def _resolve_paint_state(self) -> MascotVisualState:
        if self._dragging:
            return MascotVisualState.HOVER
        if self._hovered and self._state == MascotVisualState.IDLE:
            return MascotVisualState.HOVER
        return self._state

    def _motion(self, state: MascotVisualState) -> tuple[float, float, float, float, float]:
        """返回 (bob_y, bob_x, scale, glow_strength, tilt_deg)。"""
        if not self._animate or self._dragging:
            glow = 0.52 if state == MascotVisualState.ACTIVE else 0.4
            scale = 0.96 if self._dragging else 1.0
            return 0.0, 0.0, scale, glow, 0.0

        bob_amp_y = 2.0
        bob_amp_x = 0.55
        scale_amp = 0.028
        tilt_amp = 1.2
        if state == MascotVisualState.HOVER:
            bob_amp_y = 2.8
            bob_amp_x = 0.9
            scale_amp = 0.038
            tilt_amp = 1.8
        elif state == MascotVisualState.ACTIVE:
            bob_amp_y = 2.4
            bob_amp_x = 0.75
            scale_amp = 0.034
            tilt_amp = 1.4
        elif state == MascotVisualState.BUSY:
            bob_amp_y = 1.0
            bob_amp_x = 0.35
            scale_amp = 0.02
            tilt_amp = 0.6

        bob_y = math.sin(self._phase) * bob_amp_y
        bob_x = math.sin(self._phase * 0.73 + 0.6) * bob_amp_x
        scale = 1.0 + math.sin(self._phase * 0.88) * scale_amp
        glow = 0.42 + 0.12 * math.sin(self._phase * 0.85)
        if state == MascotVisualState.ACTIVE:
            glow = 0.52 + 0.18 * math.sin(self._phase * 1.25)
        elif state == MascotVisualState.BUSY:
            glow = 0.58 + 0.24 * math.sin(self._phase * 2.6)
        elif state == MascotVisualState.HOVER:
            glow = 0.54 + 0.1 * math.sin(self._phase * 1.1)
        tilt = math.sin(self._phase * 0.55) * tilt_amp
        return bob_y, bob_x, scale, glow, tilt

    def _halo_mascot_base(self) -> float:
        if self._halo_base is not None:
            return float(self._halo_base)
        return float(self._mascot_size)

    def _halo_pad(self) -> float:
        if self._halo_padding is not None:
            return float(self._halo_padding)
        return float(self._padding)

    def _orbit_rect(self, cx: float, cy: float) -> QRectF:
        base = self._halo_mascot_base()
        pad = self._halo_pad()
        radius = base * 0.54 + pad * 0.15
        return QRectF(cx - radius, cy - radius * 0.96, radius * 2, radius * 2 * 0.96)

    def paintEvent(self, _event) -> None:
        painter = QPainter(self)
        apply_icon_render_hints(painter)

        state = self._resolve_paint_state()
        bob_y, bob_x, scale, glow_strength, tilt_deg = self._motion(state)
        t = global_theme_manager.tokens
        accent = QColor(t.accent)
        soft = QColor(t.accent_soft)

        cx = self.width() * 0.5 + bob_x
        cy = self.height() * 0.5 + bob_y
        mascot_rect = self._mascot_target_rect(cx, cy, scale)

        if self._show_glow:
            self._paint_glow(painter, cx, cy, accent, soft, glow_strength)

        if (
            self._show_ai_ring
            and self._animate
            and not self._dragging
            and state != MascotVisualState.IDLE
        ):
            self._paint_ai_orbit(painter, cx, cy, accent, state)

        if not self._pixmap.isNull():
            painter.save()
            if abs(tilt_deg) > 0.05:
                painter.translate(cx, cy)
                painter.rotate(tilt_deg)
                painter.translate(-cx, -cy)
            painter.drawPixmap(mascot_rect.toRect(), self._pixmap)
            painter.restore()

        if state == MascotVisualState.BUSY and self._animate:
            self._paint_scan_band(painter, mascot_rect, accent)

        painter.end()

    def _mascot_target_rect(self, cx: float, cy: float, scale: float) -> QRectF:
        side = self._mascot_size * scale
        return QRectF(cx - side * 0.5, cy - side * 0.5, side, side)

    def _paint_glow(
        self,
        painter: QPainter,
        cx: float,
        cy: float,
        accent: QColor,
        soft: QColor,
        strength: float,
    ) -> None:
        base = self._halo_mascot_base()
        pad = self._halo_pad()
        radius = (base * 0.58) + pad * 0.3
        inner = QColor(soft)
        inner.setAlpha(_alpha(60 + 75 * strength))
        outer = QColor(accent)
        outer.setAlpha(_alpha(14 + 36 * strength))

        gradient = QRadialGradient(QPointF(cx, cy), radius)
        gradient.setColorAt(0.0, inner)
        gradient.setColorAt(0.6, outer)
        gradient.setColorAt(1.0, QColor(0, 0, 0, 0))

        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(gradient)
        painter.drawEllipse(QPointF(cx, cy), radius, radius * 0.92)

    def _paint_ai_orbit(
        self,
        painter: QPainter,
        cx: float,
        cy: float,
        accent: QColor,
        state: MascotVisualState,
    ) -> None:
        """轨道弧 — 仅在悬停 / 对话 / 忙碌时绘制。"""
        rect = self._orbit_rect(cx, cy)
        spin = math.degrees(self._phase) * (
            4.2 if state == MascotVisualState.BUSY else 1.65 if state == MascotVisualState.HOVER else 1.35
        )
        arc_span = 48 if state in (MascotVisualState.BUSY, MascotVisualState.ACTIVE) else 36
        base_alpha = 210 if state == MascotVisualState.BUSY else 155
        if state == MascotVisualState.HOVER:
            base_alpha = 125

        pen = QPen()
        pen.setCapStyle(Qt.PenCapStyle.RoundCap)
        ring_base = self._halo_mascot_base()
        pen.setWidthF(max(1.0, ring_base * 0.028))
        arc_count = 4 if state == MascotVisualState.BUSY else 3
        step_deg = 360 / arc_count

        for index in range(arc_count):
            color = QColor(accent)
            pulse = max(0.0, 0.5 + 0.5 * math.sin(self._phase * 1.35 + index * 1.9))
            color.setAlpha(_alpha(base_alpha * pulse))
            pen.setColor(color)
            painter.setPen(pen)
            painter.setBrush(Qt.BrushStyle.NoBrush)
            start = int((spin + index * step_deg) * 16)
            span = int(arc_span * 16)
            painter.drawArc(rect, start, span)

    def _paint_scan_band(
        self,
        painter: QPainter,
        mascot_rect: QRectF,
        accent: QColor,
    ) -> None:
        """生成中：立绘上扫描高光带。"""
        band_h = max(4.0, mascot_rect.height() * 0.2)
        travel = mascot_rect.height() + band_h
        offset = (self._phase / math.tau) % 1.0
        y = mascot_rect.top() - band_h + offset * travel

        grad = QLinearGradient(
            QPointF(mascot_rect.left(), y),
            QPointF(mascot_rect.left(), y + band_h),
        )
        hi = QColor(accent)
        hi.setAlpha(0)
        mid = QColor(accent)
        mid.setAlpha(78)
        grad.setColorAt(0.0, hi)
        grad.setColorAt(0.45, mid)
        grad.setColorAt(1.0, hi)

        path = QPainterPath()
        path.addRoundedRect(mascot_rect, 8, 8)
        painter.save()
        painter.setClipPath(path)
        painter.fillRect(
            QRectF(mascot_rect.left(), y, mascot_rect.width(), band_h),
            grad,
        )
        painter.restore()

    @classmethod
    def for_floating(cls, parent: QWidget | None = None) -> XiaotaiMascotAvatar:
        return cls(
            parent,
            mascot_size=86,
            padding=2,
            halo_base=54,
            halo_padding=11,
            animate=True,
            show_glow=True,
            show_ai_ring=True,
        )
