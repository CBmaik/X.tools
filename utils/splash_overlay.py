"""App shell startup overlay.

This overlay belongs to MainWindow shell mode. It paints a simple blocking startup
screen over the shell window until core content is ready.
"""

from __future__ import annotations

import os
import time
from typing import Optional

from PyQt6.QtCore import (
    QEasingCurve,
    QPropertyAnimation,
    QRect,
    QRectF,
    QSize,
    Qt,
    QTimer,
    pyqtSignal,
)
from PyQt6.QtGui import QColor, QFont, QPainter, QPen, QPixmap
from PyQt6.QtWidgets import QApplication, QGraphicsOpacityEffect, QWidget


_LOGO_TARGET_PX = 112
_SPINNER_RADIUS = 22
_SPINNER_THICKNESS = 3.5
_SPINNER_PERIOD_MS = 900
_SPINNER_TICK_MS = 16  # ~60fps
_SPINNER_FRAME_COUNT = 36  # 每 10° 预渲染一帧，绘制只做 blit
_LOGO_SPINNER_GAP = 36
_SPINNER_WIDGET_PAD = 4


def _pixmap_has_visible_pixels(pixmap: QPixmap) -> bool:
    """拒绝全透明占位图（否则会挡住文字回退且界面上看不到 logo）。"""
    if pixmap is None or pixmap.isNull() or pixmap.width() <= 0 or pixmap.height() <= 0:
        return False
    try:
        image = pixmap.toImage()
        if image.isNull():
            return False
        # 抽样网格 + 中心，避免整图扫描拖慢启动
        w, h = image.width(), image.height()
        samples = {
            (w // 2, h // 2),
            (w // 4, h // 4),
            (3 * w // 4, h // 4),
            (w // 4, 3 * h // 4),
            (3 * w // 4, 3 * h // 4),
            (w // 2, h // 4),
            (w // 2, 3 * h // 4),
        }
        for x in range(0, w, max(1, w // 16)):
            for y in range(0, h, max(1, h // 16)):
                samples.add((x, y))
        for x, y in samples:
            if image.pixelColor(x, y).alpha() > 16:
                return True
        return False
    except Exception:
        return not pixmap.isNull()


def _candidate_logo_paths() -> list[str]:
    paths: list[str] = []
    try:
        from utils.path_manager import global_path_manager

        paths.append(global_path_manager.get_resource_path("creatives/X.tools.png"))
        paths.append(global_path_manager.get_resource_path("creatives/X.tools.ico"))
    except Exception:
        pass
    try:
        here = os.path.dirname(os.path.abspath(__file__))
        root = os.path.abspath(os.path.join(here, ".."))
        paths.append(os.path.join(root, "creatives", "X.tools.png"))
        paths.append(os.path.join(root, "creatives", "X.tools.ico"))
    except Exception:
        pass
    # 去重保序
    seen: set[str] = set()
    ordered: list[str] = []
    for path in paths:
        if not path:
            continue
        key = os.path.normcase(os.path.abspath(path))
        if key in seen:
            continue
        seen.add(key)
        ordered.append(path)
    return ordered


def _load_raw_logo_pixmap() -> Optional[QPixmap]:
    for path in _candidate_logo_paths():
        try:
            if not path or not os.path.isfile(path):
                continue
            pixmap = QPixmap(path)
            if _pixmap_has_visible_pixels(pixmap):
                return pixmap
        except Exception:
            continue
    return None


def _prepare_logo_for_display(source: QPixmap, target_px: int) -> QPixmap:
    """按设备像素比高清缩放，避免启动页模糊或拉伸发虚。"""
    if source is None or source.isNull():
        return QPixmap()
    dpr = 1.0
    try:
        app = QApplication.instance()
        if app is not None:
            screen = app.primaryScreen()
            if screen is not None:
                dpr = float(screen.devicePixelRatio())
    except Exception:
        dpr = 1.0
    dpr = max(1.0, dpr)
    pixel_size = max(1, int(round(target_px * dpr)))
    scaled = source.scaled(
        QSize(pixel_size, pixel_size),
        Qt.AspectRatioMode.KeepAspectRatio,
        Qt.TransformationMode.SmoothTransformation,
    )
    scaled.setDevicePixelRatio(dpr)
    return scaled


def _resolve_logo_pixmap() -> Optional[QPixmap]:
    raw = _load_raw_logo_pixmap()
    if raw is None:
        return None
    prepared = _prepare_logo_for_display(raw, _LOGO_TARGET_PX)
    return prepared if _pixmap_has_visible_pixels(prepared) else None


def _splash_colors(dark: bool) -> tuple[QColor, QColor, QColor]:
    """背景 / 前景 / 旋转指示色，对齐设计令牌。"""
    try:
        from utils.design_tokens import color

        bg = QColor(color("background", dark=dark))
        fg = QColor(color("foreground", dark=dark))
        accent = QColor(color("primary", dark=dark))
        return bg, fg, accent
    except Exception:
        if dark:
            return QColor("#0F1419"), QColor("#e6e6e6"), QColor("#0D9488")
        return QColor("#F8FAFC"), QColor("#222222"), QColor("#0D9488")


def _render_spinner_frame_pixmaps(
    *,
    accent: QColor,
    background: QColor | None,
    logical_side: int,
) -> list[QPixmap]:
    """预渲染 spinner 帧。background=None 时透明底（供 Win32 layered 叠在启动页上）。"""
    dpr = 1.0
    try:
        app = QApplication.instance()
        if app is not None:
            screen = app.primaryScreen()
            if screen is not None:
                dpr = max(1.0, float(screen.devicePixelRatio()))
    except Exception:
        dpr = 1.0
    pixel = max(1, int(round(logical_side * dpr)))
    frames: list[QPixmap] = []
    for i in range(_SPINNER_FRAME_COUNT):
        angle = 360.0 * i / float(_SPINNER_FRAME_COUNT)
        pm = QPixmap(pixel, pixel)
        pm.setDevicePixelRatio(dpr)
        if background is None:
            pm.fill(Qt.GlobalColor.transparent)
        else:
            pm.fill(background)
        painter = QPainter(pm)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        cx = logical_side / 2.0
        cy = logical_side / 2.0
        radius = float(_SPINNER_RADIUS)
        spinner_rect = QRectF(-radius, -radius, radius * 2.0, radius * 2.0)
        painter.translate(cx, cy)
        painter.rotate(angle)

        track = QColor(accent)
        track.setAlpha(70)
        track_pen = QPen(track, _SPINNER_THICKNESS)
        track_pen.setCapStyle(Qt.PenCapStyle.RoundCap)
        painter.setPen(track_pen)
        painter.drawArc(spinner_rect, 0, 360 * 16)

        arc_pen = QPen(accent, _SPINNER_THICKNESS)
        arc_pen.setCapStyle(Qt.PenCapStyle.RoundCap)
        painter.setPen(arc_pen)
        painter.drawArc(spinner_rect, 0, 130 * 16)
        painter.end()
        frames.append(pm)
    return frames


class _SplashSpinner(QWidget):
    """不透明局部 spinner：墙钟角度 + 预渲染帧 blit（非 Windows / native 失败时回退）。"""

    def __init__(
        self,
        parent: QWidget,
        *,
        accent: QColor,
        background: QColor,
    ) -> None:
        super().__init__(parent)
        self._accent = QColor(accent)
        self._background = QColor(background)
        self._frames: list[QPixmap] = []
        self._t0 = time.perf_counter()
        side = int((_SPINNER_RADIUS + _SPINNER_THICKNESS + _SPINNER_WIDGET_PAD) * 2)
        self.setFixedSize(side, side)
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, False)
        self.setAttribute(Qt.WidgetAttribute.WA_OpaquePaintEvent, True)
        self.setAutoFillBackground(False)
        self._rebuild_frames()

        self._timer = QTimer(self)
        self._timer.setTimerType(Qt.TimerType.PreciseTimer)
        self._timer.setInterval(_SPINNER_TICK_MS)
        self._timer.timeout.connect(self.pulse)
        self._timer.start()

    def set_colors(self, *, accent: QColor, background: QColor) -> None:
        self._accent = QColor(accent)
        self._background = QColor(background)
        self._rebuild_frames()
        self.pulse()

    def stop(self) -> None:
        try:
            self._timer.stop()
        except Exception:
            pass

    def resume(self) -> None:
        """native 失败回退时重新启动 Qt 定时器。"""
        try:
            if not self._timer.isActive():
                self._t0 = time.perf_counter()
                self._timer.start()
            self.show()
            self.pulse()
        except Exception:
            pass

    def pulse(self) -> None:
        self.repaint()

    def _angle(self) -> float:
        elapsed = time.perf_counter() - self._t0
        return (elapsed * 1000.0 / float(_SPINNER_PERIOD_MS) * 360.0) % 360.0

    def _rebuild_frames(self) -> None:
        self._frames = _render_spinner_frame_pixmaps(
            accent=self._accent,
            background=self._background,
            logical_side=self.width(),
        )

    def paintEvent(self, event) -> None:  # noqa: N802
        del event
        painter = QPainter(self)
        if not self._frames:
            painter.fillRect(self.rect(), self._background)
            return
        idx = int(self._angle() / 360.0 * _SPINNER_FRAME_COUNT) % len(self._frames)
        painter.drawPixmap(0, 0, self._frames[idx])


class SplashOverlay(QWidget):
    """Centered logo and spinner overlay for App Shell startup."""

    finished = pyqtSignal()

    def __init__(self, parent: QWidget, *, dark: bool = True) -> None:
        super().__init__(parent)
        self._dark = bool(dark)
        self._logo_pixmap = _resolve_logo_pixmap()
        self._static_layer: Optional[QPixmap] = None
        self._static_size = QSize()
        self._static_dark: Optional[bool] = None
        self._opacity_effect: Optional[QGraphicsOpacityEffect] = None
        self._fade_anim: Optional[QPropertyAnimation] = None
        self._is_fading = False

        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, False)
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
        self.setAttribute(Qt.WidgetAttribute.WA_NoSystemBackground, True)
        self.setAttribute(Qt.WidgetAttribute.WA_OpaquePaintEvent, True)
        self.setFocusPolicy(Qt.FocusPolicy.NoFocus)

        bg, _fg, accent = _splash_colors(self._dark)
        self._spinner = _SplashSpinner(self, accent=accent, background=bg)
        self._native_spinner = None
        self._native_adopt_tries = 0

        self._reposition_to_parent()
        self.show()
        self.raise_()
        self._spinner.show()
        self._spinner.raise_()
        self._start_native_spinner(accent=accent)

    def _widget_global_physical_pos(self, widget: QWidget) -> tuple[int, int]:
        """Qt 逻辑坐标 → Win32 物理像素（高 DPI 下否则 loading 会偏出窗口）。"""
        top_left = widget.mapToGlobal(widget.rect().topLeft())
        dpr = 1.0
        try:
            screen = widget.screen()
            if screen is None:
                app = QApplication.instance()
                screen = app.primaryScreen() if app is not None else None
            if screen is not None:
                dpr = max(1.0, float(screen.devicePixelRatio()))
        except Exception:
            dpr = 1.0
        return int(round(top_left.x() * dpr)), int(round(top_left.y() * dpr))

    def _start_native_spinner(self, *, accent: QColor) -> None:
        self._stop_native_spinner()
        # Qt spinner 是 loading 的可靠来源，始终保持可见与动画。
        try:
            self._spinner.resume()
            self._spinner.raise_()
        except Exception:
            pass
        try:
            from utils.native_splash_spinner import try_start_native_spinner_from_qpixmaps

            side = self._spinner.width()
            frames = _render_spinner_frame_pixmaps(
                accent=accent,
                background=None,
                logical_side=side,
            )
            native = try_start_native_spinner_from_qpixmaps(
                frames, period_ms=_SPINNER_PERIOD_MS
            )
            if native is None:
                return
            self._native_spinner = native
            self._native_adopt_tries = 0
            self._sync_native_spinner_geometry()
            native.show()
            # 不再隐藏 Qt spinner：native 仅在主线程卡住时作为叠加保底，
            # 避免 hwnd/DPI/层级异常时启动页完全没有 loading。
            QTimer.singleShot(0, self._sync_native_spinner_geometry)
        except Exception:
            self._native_spinner = None
            try:
                self._spinner.resume()
            except Exception:
                pass

    def _try_adopt_native_spinner(self) -> None:
        """保留接口：仅同步 native 几何，绝不隐藏 Qt loading。"""
        if self._is_fading or self._native_spinner is None:
            return
        try:
            if self._native_spinner.is_failed:
                self._stop_native_spinner()
                return
            self._sync_native_spinner_geometry()
        except Exception:
            self._stop_native_spinner()

    def _stop_native_spinner(self) -> None:
        native = self._native_spinner
        self._native_spinner = None
        if native is None:
            return
        try:
            native.hide()
            native.stop()
        except Exception:
            pass

    def _sync_native_spinner_geometry(self) -> None:
        native = self._native_spinner
        if native is None:
            return
        try:
            x, y = self._widget_global_physical_pos(self._spinner)
            native.move_to(x, y)
        except Exception:
            pass

    def set_dark(self, dark: bool) -> None:
        """主题解析后同步启动页明暗，避免与主界面色跳。"""
        next_dark = bool(dark)
        if next_dark == self._dark:
            return
        self._dark = next_dark
        bg, _fg, accent = _splash_colors(self._dark)
        self._spinner.set_colors(accent=accent, background=bg)
        self._invalidate_static_layer()
        self.update()
        self._start_native_spinner(accent=accent)

    @property
    def is_dark(self) -> bool:
        return self._dark

    def pulse(self) -> None:
        """启动流程让出主线程时强制刷新 spinner（墙钟角度，避免卡顿感）。"""
        if self._is_fading:
            return
        self._sync_native_spinner_geometry()
        # Qt spinner 可见时始终刷新；native 未就绪时这是唯一 loading 来源
        try:
            if self._spinner.isVisible():
                self._spinner.pulse()
        except Exception:
            pass

    def _invalidate_static_layer(self) -> None:
        self._static_layer = None
        self._static_size = QSize()
        self._static_dark = None

    def _reposition_to_parent(self) -> None:
        parent = self.parent()
        if parent is None:
            return
        try:
            self.setGeometry(parent.rect())
            self._apply_chrome_mask()
            self._layout_spinner()
        except Exception:
            pass

    def _layout_spinner(self) -> None:
        cx = self.width() // 2
        cy = self.height() // 2
        # 与旧版 paint 几何对齐：spinner 圆心在 logo 下方
        spinner_cy = cy + _SPINNER_RADIUS + _LOGO_SPINNER_GAP // 2
        w = self._spinner.width()
        h = self._spinner.height()
        self._spinner.move(cx - w // 2, spinner_cy - h // 2)
        self._spinner.show()
        self._spinner.raise_()
        self._sync_native_spinner_geometry()

    def _apply_chrome_mask(self) -> None:
        parent = self.parent()
        if parent is None:
            return
        try:
            from utils.chrome_shape import chrome_content_region, chrome_shadow_pad

            if chrome_shadow_pad(parent) > 0 or callable(
                getattr(parent, "_window_corner_radius", None)
            ):
                self.setMask(chrome_content_region(parent))
            else:
                self.clearMask()
        except Exception:
            try:
                self.clearMask()
            except Exception:
                pass

    def resizeEvent(self, event) -> None:  # noqa: N802
        self._invalidate_static_layer()
        self._reposition_to_parent()
        self.raise_()
        if self._native_spinner is None:
            self._spinner.raise_()
        super().resizeEvent(event)

    def moveEvent(self, event) -> None:  # noqa: N802
        self._sync_native_spinner_geometry()
        super().moveEvent(event)

    def fade_out(self, duration_ms: int = 300) -> None:
        if self._is_fading:
            return
        self._is_fading = True
        self._stop_native_spinner()
        try:
            self._spinner.stop()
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

    def _ensure_static_layer(self) -> QPixmap:
        size = self.size()
        if (
            self._static_layer is not None
            and not self._static_layer.isNull()
            and self._static_size == size
            and self._static_dark is self._dark
        ):
            return self._static_layer

        dpr = max(1.0, float(self.devicePixelRatioF()))
        layer = QPixmap(int(size.width() * dpr), int(size.height() * dpr))
        layer.setDevicePixelRatio(dpr)
        layer.fill(Qt.GlobalColor.transparent)

        painter = QPainter(layer)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform, True)

        bg, fg, _accent = _splash_colors(self._dark)
        parent = self.parent()
        filled = False
        if parent is not None:
            try:
                from utils.chrome_shape import chrome_content_path

                path = chrome_content_path(parent)
                if path is not None and not path.isEmpty():
                    painter.fillPath(path, bg)
                    filled = True
            except Exception:
                filled = False
        if not filled:
            painter.fillRect(QRect(0, 0, size.width(), size.height()), bg)

        cx = size.width() / 2.0
        cy = size.height() / 2.0
        logo_rect = QRectF(
            cx - _LOGO_TARGET_PX / 2.0,
            cy - _LOGO_TARGET_PX / 2.0 - _SPINNER_RADIUS - _LOGO_SPINNER_GAP,
            _LOGO_TARGET_PX,
            _LOGO_TARGET_PX,
        )

        if self._logo_pixmap is not None and not self._logo_pixmap.isNull():
            painter.drawPixmap(logo_rect.toRect(), self._logo_pixmap)
        else:
            painter.setPen(fg)
            try:
                from utils.design_tokens import font_stack
                from utils.qt_font_utils import ensure_positive_point_size

                font = QFont()
                font.setFamilies(
                    [f.strip('"') for f in font_stack("ui").replace("'", "").split(", ")]
                )
                font.setPointSize(28)
                font.setBold(True)
                font = ensure_positive_point_size(font, default_pt=28)
            except Exception:
                font = QFont()
                font.setPointSize(28)
                font.setBold(True)
            painter.setFont(font)
            painter.drawText(logo_rect, Qt.AlignmentFlag.AlignCenter, "X.tools")

        painter.end()
        self._static_layer = layer
        self._static_size = QSize(size)
        self._static_dark = self._dark
        return layer

    def paintEvent(self, event) -> None:  # noqa: N802
        del event
        painter = QPainter(self)
        layer = self._ensure_static_layer()
        if layer is not None and not layer.isNull():
            painter.drawPixmap(0, 0, layer)
