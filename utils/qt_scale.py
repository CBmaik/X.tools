"""UI 缩放辅助：system 模式下按 DPI 换算布局尺寸；fixed100 模式下恒为 1.0。"""

from __future__ import annotations

from typing import Optional

from utils.qt_dpi_bootstrap import ui_scale_mode

_OVERRIDE: float | None = None


def set_ui_scale_factor_override(factor: float | None) -> None:
    """测试或调试时覆盖缩放系数。"""
    global _OVERRIDE
    _OVERRIDE = factor


def ui_scale_factor(widget=None) -> float:
    """相对 96 DPI 的 UI 缩放系数（100% ≈ 1.0，150% system 模式 ≈ 1.5）。"""
    if _OVERRIDE is not None:
        return max(1.0, float(_OVERRIDE))

    mode = ui_scale_mode()
    if mode not in ("system", "native", "follow"):
        return 1.0

    from PyQt6.QtWidgets import QApplication

    app = QApplication.instance()
    if app is None:
        return 1.0

    screen = widget.screen() if widget is not None else None
    if screen is None:
        screen = app.primaryScreen()
    if screen is None:
        return 1.0

    dpr = float(screen.devicePixelRatio())
    if dpr > 0:
        return max(1.0, dpr)

    dpi = float(screen.logicalDotsPerInch())
    if dpi > 0:
        return max(1.0, dpi / 96.0)
    return 1.0


def scaled(value: int | float, widget=None, *, minimum: int | None = None) -> int:
    """将设计稿像素换算为当前 DPI 下的布局像素。"""
    result = int(round(float(value) * ui_scale_factor(widget)))
    if minimum is not None:
        result = max(int(minimum), result)
    return result


def status_bar_height(widget=None) -> int:
    return scaled(22, widget, minimum=22)


def compute_show_log_toggle_y(
    *,
    container_height: int,
    label_height: int,
    status_bar_height_px: int,
    margin: int = 6,
) -> int:
    """「显示日志」pill 的 Y 坐标，保证位于状态栏上方。"""
    y = container_height - status_bar_height_px - label_height - margin
    return max(0, y)
