"""Windows：隐藏工具窗口在任务栏与 Alt+Tab 预览中的独立条目。"""

from __future__ import annotations

import sys
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from PyQt6.QtWidgets import QWidget

_GWL_EXSTYLE = -20
_GWLP_HWNDPARENT = -8
_WS_EX_TOOLWINDOW = 0x00000080
_WS_EX_APPWINDOW = 0x00040000
_SWP_NOMOVE = 0x0002
_SWP_NOSIZE = 0x0001
_SWP_NOZORDER = 0x0004
_SWP_NOACTIVATE = 0x0010
_SWP_FRAMECHANGED = 0x0020


def apply_no_taskbar(widget: QWidget, *, owner: QWidget | None = None) -> None:
    """将顶层工具窗设为 owned tool window，避免任务栏出现第二个预览。"""
    if sys.platform != "win32":
        return
    hwnd = int(widget.winId())
    if hwnd <= 0:
        return
    try:
        import ctypes

        user32 = ctypes.windll.user32
        if owner is not None:
            owner_hwnd = int(owner.winId())
            if owner_hwnd > 0:
                user32.SetWindowLongPtrW(hwnd, _GWLP_HWNDPARENT, owner_hwnd)

        ex_style = user32.GetWindowLongW(hwnd, _GWL_EXSTYLE)
        ex_style = (ex_style | _WS_EX_TOOLWINDOW) & ~_WS_EX_APPWINDOW
        user32.SetWindowLongW(hwnd, _GWL_EXSTYLE, ex_style)
        user32.SetWindowPos(
            hwnd,
            0,
            0,
            0,
            0,
            0,
            _SWP_NOMOVE | _SWP_NOSIZE | _SWP_NOZORDER | _SWP_NOACTIVATE | _SWP_FRAMECHANGED,
        )
    except Exception:
        pass
