"""App Shell 启动遮罩。

在主窗口以 shell_mode 显示时，覆盖在窗口客户区之上，绘制居中 Logo 与脉冲指示器，
给用户即时视觉反馈；重组件异步加载完成后调用 fade_out() 淡出并自动销毁。

设计为自包含：不依赖 global_app_theme_manager / style_manager 的初始化状态，
自带深色配色，确保主题尚未初始化时也能正确渲染。
"""

from __future__ import annotations

import os
from typing import Optional

from PyQt6.QtCore import (
    Qt,
    QEasingCurve,
    QEvent,
    QPointF,
    QPropertyAnimation,
    QRectF,
    QVariantAnimation,
    pyqtSignal,
)
from PyQt6.QtGui import (
    QColor,
    QFont,
    QPainter,
    QPen,
    QPixmap,
)
from PyQt6.QtWidgets import QGraphicsOpacityEffect, QWidget


_SPLASH_BG_DARK = QColor("#1e1e1e")
_SPLASH_BG_LIGHT = QColor("#f4f4f4")
_SPLASH_FG_DARK = QColor("#e6e6e6")
_SPLASH_FG_LIGHT = QColor("#222222")
_SPINNER_ACCENT = QColor("#4a9eff")

_LOGO_TARGET_PX = 96
_SPINNER_RADIUS = 18
_SPINNER_THICKNESS = 3
_SPINNER_PERIOD_MS = 1200
_LOGO_SPINNER_GAP = 28


def _resolve_logo_pixmap() -> Optional[QPixmap]:
    """尽量复用应用图标；找不到时返回 None，由绘制逻辑降级为文字 Logo。"""
    candidates = []
    try:
        from utils.path_manager import global_path_manager

        candidates.append(global_path_manager.get_resource_path("creatives/X.tools.png"))
    except Exception:
        pass
    # 直接相对当前文件定位（resource_base 在源码模式下即项目根）
    try:
        here = os.path.dirname(os.path.abspath(__file__))
        root = os.path.abspath(os.path.join(here, ".."))
        candidates.append(os.path.join(root, "creatives", "X.tools.png"))
    except Exception:
        pass

    for path in candidates:
        try:
            if path and os.path.isfile(path):
                pm = QPixmap(path)
                if not pm.isNull():
                    return pm
        except Exception:
            continue
    return None


class SplashOverlay(QWidget):
    """启动遮罩 widget：居中 Logo + 脉冲指示器，支持淡出。"""

    finished = pyqtSignal()  # 淡出动画结束信号

    def __init__(self, parent: QWidget, *, dark: bool = True) -> None:
        super().__init__(parent)
        self._dark = dark
        self._logo_pixmap = _resolve_logo_pixmap()
        self._angle = 0.0  # 旋转角度（度）
        self._pulse = 0.0  # 呼吸不透明度 0..1
        self._opacity_effect: Optional[QGraphicsOpacityEffect] = None
        self._fade_anim: Optional[QPropertyAnimation] = None
        self._is_fading = False

        # 遮罩不抢焦点；点击不透传（保持遮罩期间为加载态）
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, False)
        self.setFocusPolicy(Qt.FocusPolicy.NoFocus)

        # 旋转动画驱动 spinner
        self._spinner_anim = QVariantAnimation(self)
        self._spinner_anim.setStartValue(0.0)
        self._spinner_anim.setEndValue(360.0)
        self._spinner_anim.setDuration(_SPINNER_PERIOD_MS)
        self._spinner_anim.setLoopCount(-1)
        self._spinner_anim.valueChanged.connect(self._on_spinner_value)
        self._spinner_anim.start()

        # 呼吸动画（logo 轻微明暗变化）
        self._pulse_anim = QVariantAnimation(self)
        self._pulse_anim.setStartValue(0.35)
        self._pulse_anim.setEndValue(1.0)
        self._pulse_anim.setDuration(1100)
        self._pulse_anim.setLoopCount(-1)
        self._pulse_anim.setEasingCurve(QEasingCurve.Type.InOutSine)
        self._pulse_anim.valueChanged.connect(self._on_pulse_value)
        self._pulse_anim.start()

        # 跟随父窗口尺寸
        self._reposition_to_parent()
        if parent is not None:
            try:
                parent.installEventFilter(self)
            except Exception:
                pass

        self.show()
        self.raise_()

    # ------ 几何 ------

    def _reposition_to_parent(self) -> None:
        parent = self.parent()
        if parent is None:
            return
        try:
            self.setGeometry(parent.rect())
        except Exception:
            pass

    def eventFilter(self, watched, event):
        et = event.type()
        if et in (QEvent.Type.Resize, QEvent.Type.Show, QEvent.Type.Move):
            self._reposition_to_parent()
        return False

    # ------ 动画回调 ------

    def _on_spinner_value(self, value) -> None:
        try:
            self._angle = float(value)
            self.update()
        except Exception:
            pass

    def _on_pulse_value(self, value) -> None:
        try:
            self._pulse = float(value)
            self.update()
        except Exception:
            pass

    # ------ 淡出 ------

    def fade_out(self, duration_ms: int = 300) -> None:
        if self._is_fading:
            return
        self._is_fading = True
        try:
            self._spinner_anim.stop()
            self._pulse_anim.stop()
        except Exception:
            pass

        self._opacity_effect = QGraphicsOpacityEffect(self)
        self._opacity_effect.setOpacity(1.0)
        self.setGraphicsEffect(self._opacity_effect)

        self._fade_anim = QPropertyAnimation(self._opacity_effect, b"opacity", self)
        self._fade_anim.setStartValue(1.0)
        self._fade_anim.setEndValue(0.0)
        self._fade_anim.setDuration(max(50, int(duration_ms)))
        self._fade_anim.setEasingCurve(QEasingCurve.Type.OutCubic)
        self._fade_anim.finished.connect(self._on_fade_finished)
        self._fade_anim.start()

    def _on_fade_finished(self) -> None:
        try:
            self.finished.emit()
        except Exception:
            pass
        self.deleteLater()

    # ------ 绘制 ------

    def paintEvent(self, event) -> None:
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform, True)

        bg = _SPLASH_BG_DARK if self._dark else _SPLASH_BG_LIGHT
        fg = _SPLASH_FG_DARK if self._dark else _SPLASH_FG_LIGHT

        painter.fillRect(self.rect(), bg)

        cx = self.width() / 2.0
        cy = self.height() / 2.0

        # Logo
        logo_w = _LOGO_TARGET_PX
        logo_h = _LOGO_TARGET_PX
        logo_rect = QRectF(cx - logo_w / 2.0, cy - logo_h / 2.0 - _SPINNER_RADIUS - _LOGO_SPINNER_GAP, logo_w, logo_h)

        if self._logo_pixmap is not None and not self._logo_pixmap.isNull():
            painter.save()
            painter.setOpacity(max(0.15, min(1.0, 0.55 + 0.45 * self._pulse)))
            painter.drawPixmap(logo_rect.toRect(), self._logo_pixmap)
            painter.restore()
        else:
            # 降级：文字 Logo
            painter.save()
            painter.setPen(fg)
            font = QFont()
            font.setPointSize(28)
            font.setBold(True)
            painter.setFont(font)
            painter.drawText(logo_rect, Qt.AlignmentFlag.AlignCenter, "X.tools")
            painter.restore()

        # 脉冲指示器：旋转弧 + 呼吸点
        spinner_cy = cy + _SPINNER_RADIUS + _LOGO_SPINNER_GAP / 2.0
        spinner_cx = cx
        radius = float(_SPINNER_RADIUS)

        painter.save()
        painter.translate(QPointF(spinner_cx, spinner_cy))
        painter.rotate(self._angle)

        # 背景轨道
        track_pen = QPen(QColor(_SPINNER_ACCENT.red(), _SPINNER_ACCENT.green(), _SPINNER_ACCENT.blue(), 60), _SPINNER_THICKNESS)
        track_pen.setCapStyle(Qt.PenCapStyle.RoundCap)
        painter.setPen(track_pen)
        painter.drawArc(QRectF(-radius, -radius, radius * 2.0, radius * 2.0), 0, 360 * 16)

        # 旋转弧（约 110 度）
        arc_pen = QPen(_SPINNER_ACCENT, _SPINNER_THICKNESS)
        arc_pen.setCapStyle(Qt.PenCapStyle.RoundCap)
        painter.setPen(arc_pen)
        painter.drawArc(QRectF(-radius, -radius, radius * 2.0, radius * 2.0), 0, 110 * 16)
        painter.restore()

        # 中心呼吸点
        painter.save()
        dot_alpha = int(120 + 135 * self._pulse)
        dot_color = QColor(_SPINNER_ACCENT)
        dot_color.setAlpha(max(0, min(255, dot_alpha)))
        painter.setBrush(dot_color)
        painter.setPen(QPen(Qt.PenStyle.NoPen))
        dot_r = 3.0 + 1.2 * self._pulse
        painter.drawEllipse(QPointF(spinner_cx, spinner_cy), dot_r, dot_r)
        painter.restore()
