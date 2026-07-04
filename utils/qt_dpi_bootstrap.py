"""Qt DPI 启动配置：须在 QApplication 构造之前调用。"""

from __future__ import annotations

import os
import sys

_MODE_ENV = "XTOOLS_UI_SCALE_MODE"
_DEFAULT_MODE = "fixed100"


def ui_scale_mode() -> str:
    """fixed100：不跟随系统缩放，按 100% 设计密度渲染；system：跟随 OS 缩放。"""
    return os.environ.get(_MODE_ENV, _DEFAULT_MODE).strip().lower()


def _windows_logical_scale() -> float:
    if sys.platform != "win32":
        return 1.0
    try:
        import ctypes

        user32 = ctypes.windll.user32
        hdc = user32.GetDC(0)
        try:
            dpi = ctypes.windll.gdi32.GetDeviceCaps(hdc, 88)
        finally:
            user32.ReleaseDC(0, hdc)
        return max(1.0, float(dpi) / 96.0)
    except Exception:
        return 1.0


def bootstrap_qt_dpi_environment() -> None:
    """写入 Qt 高 DPI 相关环境变量（创建 QApplication 之前）。"""
    os.environ.setdefault("QT_SCALE_FACTOR_ROUNDING_POLICY", "PassThrough")

    mode = ui_scale_mode()
    if mode in ("system", "native", "follow"):
        os.environ.setdefault("QT_AUTO_SCREEN_SCALE_FACTOR", "1")
        return

    os.environ.setdefault("QT_AUTO_SCREEN_SCALE_FACTOR", "0")
    os.environ.setdefault("QT_FONT_DPI", "96")

    logical = _windows_logical_scale()
    if logical > 1.0:
        os.environ.setdefault("QT_SCALE_FACTOR", str(round(1.0 / logical, 4)))
    else:
        os.environ.setdefault("QT_SCALE_FACTOR", "1")
