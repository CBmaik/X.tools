"""托盘轮询专用 Win32 消息锚点：主窗口隐藏后仍可接收 PostMessage / SetTimer。"""
from __future__ import annotations

import sys

from PyQt6.QtCore import Qt
from PyQt6.QtWidgets import QWidget

from components.alm.support.alm_logger import global_logger


class AlmPollMessageAnchor(QWidget):
    """消息锚点：Win32 使用 Message 类隐藏窗口；非 Windows 回退 Qt 工具窗口。"""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(
            parent,
            Qt.WindowType.Tool | Qt.WindowType.FramelessWindowHint,
        )
        self.setAttribute(Qt.WidgetAttribute.WA_DontShowOnScreen, True)
        self.setFixedSize(1, 1)
        self._native_hwnd = 0

    def ensure_shown(self) -> int:
        if sys.platform == "win32":
            return self._ensure_win32_message_hwnd()
        if not self.isVisible():
            self.show()
            hwnd = int(self.winId())
            global_logger.info("[ALM] poll message anchor shown hwnd=%s", hwnd)
            return hwnd
        return int(self.winId())

    def _ensure_win32_message_hwnd(self) -> int:
        try:
            import ctypes

            user32 = ctypes.windll.user32
            prev = int(self._native_hwnd)
            if prev > 0 and user32.IsWindow(prev):
                return prev
            if prev > 0:
                try:
                    user32.DestroyWindow(prev)
                except Exception:
                    pass
            hwnd_message = ctypes.c_void_p(-3)
            hwnd = int(
                user32.CreateWindowExW(
                    0,
                    "Message",
                    "STAlmPollAnchor",
                    0,
                    0,
                    0,
                    0,
                    0,
                    hwnd_message,
                    None,
                    None,
                    None,
                )
            )
            if hwnd <= 0:
                global_logger.warning("[ALM] poll native hwnd CreateWindowEx failed")
                return 0
            self._native_hwnd = hwnd
            if prev > 0:
                global_logger.info("[ALM] poll native hwnd %s -> %s", prev, hwnd)
            else:
                global_logger.info("[ALM] poll native hwnd=%s", hwnd)
            return hwnd
        except Exception as exc:
            global_logger.warning("[ALM] poll native hwnd error: %s", exc)
            return 0

    def closeEvent(self, event) -> None:  # noqa: N802
        if getattr(self, "_allow_close", False):
            super().closeEvent(event)
            return
        event.ignore()

    def destroy_anchor(self) -> None:
        if sys.platform == "win32" and self._native_hwnd > 0:
            try:
                import ctypes

                hwnd = int(self._native_hwnd)
                if ctypes.windll.user32.IsWindow(hwnd):
                    ctypes.windll.user32.DestroyWindow(hwnd)
            except Exception:
                pass
            self._native_hwnd = 0
        self._allow_close = True
        self.close()
