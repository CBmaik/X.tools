"""Win32 独立线程 layered spinner：主线程卡住时仍可旋转。

仅 Windows 生效；其它平台返回 None，由 Qt splash 回退绘制。
"""

from __future__ import annotations

import sys
import threading
import time
from typing import Optional, Sequence


class NativeSplashSpinner:
    """后台线程 UpdateLayeredWindow，不依赖 Qt 事件循环。"""

    def __init__(
        self,
        *,
        frame_bytes: Sequence[bytes],
        width: int,
        height: int,
        period_ms: int = 900,
    ) -> None:
        if sys.platform != "win32":
            raise RuntimeError("NativeSplashSpinner is Windows-only")
        if not frame_bytes:
            raise ValueError("frame_bytes required")
        self._frames = list(frame_bytes)
        self._width = max(1, int(width))
        self._height = max(1, int(height))
        self._period_ms = max(200, int(period_ms))
        self._tick_s = 1.0 / 60.0
        self._lock = threading.Lock()
        self._x = 0
        self._y = 0
        self._visible = False
        self._stop = threading.Event()
        self._thread = threading.Thread(
            target=self._run,
            name="native-splash-spinner",
            daemon=True,
        )
        self._hwnd = 0
        self._failed = False
        self._thread.start()

    @classmethod
    def from_qimages(cls, images, *, period_ms: int = 900) -> "NativeSplashSpinner":
        """从 QImage 列表构建（ARGB32 → 预乘 BGRA，供 UpdateLayeredWindow）。"""
        from PyQt6.QtGui import QImage

        frames: list[bytes] = []
        width = height = 0
        fmt = QImage.Format.Format_ARGB32_Premultiplied
        for img in images:
            converted = img.convertToFormat(fmt)
            width = int(converted.width())
            height = int(converted.height())
            ptr = converted.constBits()
            ptr.setsize(converted.sizeInBytes())
            bpl = int(converted.bytesPerLine())
            row_bytes = width * 4
            raw = bytes(ptr)
            if bpl == row_bytes:
                frames.append(raw)
            else:
                buf = bytearray(row_bytes * height)
                for y in range(height):
                    src = y * bpl
                    dst = y * row_bytes
                    buf[dst : dst + row_bytes] = raw[src : src + row_bytes]
                frames.append(bytes(buf))
        return cls(frame_bytes=frames, width=width, height=height, period_ms=period_ms)

    @property
    def is_ready(self) -> bool:
        """Win32 窗口已创建，可安全叠在启动页上。"""
        return int(self._hwnd) > 0

    @property
    def is_failed(self) -> bool:
        """创建失败，或线程已退出且未拿到有效 hwnd。"""
        if bool(self._failed):
            return True
        return (not self._thread.is_alive()) and int(self._hwnd) <= 0

    def move_to(self, screen_x: int, screen_y: int) -> None:
        with self._lock:
            self._x = int(screen_x)
            self._y = int(screen_y)

    def show(self) -> None:
        with self._lock:
            self._visible = True

    def hide(self) -> None:
        with self._lock:
            self._visible = False

    def stop(self) -> None:
        self._stop.set()
        with self._lock:
            self._visible = False
        try:
            self._thread.join(timeout=1.0)
        except Exception:
            pass

    def _run(self) -> None:
        import ctypes
        from ctypes import wintypes

        user32 = ctypes.windll.user32
        gdi32 = ctypes.windll.gdi32

        WS_POPUP = 0x80000000
        WS_EX_LAYERED = 0x00080000
        WS_EX_TRANSPARENT = 0x00000020
        WS_EX_TOOLWINDOW = 0x00000080
        WS_EX_TOPMOST = 0x00000008
        WS_EX_NOACTIVATE = 0x08000000
        HWND_TOPMOST = -1
        SWP_NOACTIVATE = 0x0010
        SWP_NOSIZE = 0x0001
        SWP_SHOWWINDOW = 0x0040
        SWP_HIDEWINDOW = 0x0080
        SWP_NOMOVE = 0x0002
        ULW_ALPHA = 0x00000002
        BI_RGB = 0
        DIB_RGB_COLORS = 0

        # 用系统 Static 类，避免自写 WndProc 在 64 位上的 LPARAM 溢出
        hwnd = user32.CreateWindowExW(
            WS_EX_LAYERED | WS_EX_TRANSPARENT | WS_EX_TOOLWINDOW | WS_EX_TOPMOST | WS_EX_NOACTIVATE,
            "Static",
            "X.tools Splash Spinner",
            WS_POPUP,
            0,
            0,
            self._width,
            self._height,
            None,
            None,
            None,
            None,
        )
        if not hwnd:
            self._failed = True
            self._hwnd = 0
            return
        self._hwnd = int(hwnd)

        class BITMAPINFOHEADER(ctypes.Structure):
            _fields_ = [
                ("biSize", wintypes.DWORD),
                ("biWidth", wintypes.LONG),
                ("biHeight", wintypes.LONG),
                ("biPlanes", wintypes.WORD),
                ("biBitCount", wintypes.WORD),
                ("biCompression", wintypes.DWORD),
                ("biSizeImage", wintypes.DWORD),
                ("biXPelsPerMeter", wintypes.LONG),
                ("biYPelsPerMeter", wintypes.LONG),
                ("biClrUsed", wintypes.DWORD),
                ("biClrImportant", wintypes.DWORD),
            ]

        class BITMAPINFO(ctypes.Structure):
            _fields_ = [("bmiHeader", BITMAPINFOHEADER), ("bmiColors", wintypes.DWORD * 3)]

        class SIZE(ctypes.Structure):
            _fields_ = [("cx", wintypes.LONG), ("cy", wintypes.LONG)]

        class POINT(ctypes.Structure):
            _fields_ = [("x", wintypes.LONG), ("y", wintypes.LONG)]

        class BLENDFUNCTION(ctypes.Structure):
            _fields_ = [
                ("BlendOp", ctypes.c_byte),
                ("BlendFlags", ctypes.c_byte),
                ("SourceConstantAlpha", ctypes.c_byte),
                ("AlphaFormat", ctypes.c_byte),
            ]

        hdc_screen = user32.GetDC(None)
        hdc_mem = gdi32.CreateCompatibleDC(hdc_screen)
        bmi = BITMAPINFO()
        bmi.bmiHeader.biSize = ctypes.sizeof(BITMAPINFOHEADER)
        bmi.bmiHeader.biWidth = self._width
        bmi.bmiHeader.biHeight = -self._height  # top-down
        bmi.bmiHeader.biPlanes = 1
        bmi.bmiHeader.biBitCount = 32
        bmi.bmiHeader.biCompression = BI_RGB
        bits_ptr = ctypes.c_void_p()
        hbmp = gdi32.CreateDIBSection(
            hdc_mem,
            ctypes.byref(bmi),
            DIB_RGB_COLORS,
            ctypes.byref(bits_ptr),
            None,
            0,
        )
        if not hbmp or not bits_ptr:
            user32.DestroyWindow(hwnd)
            return
        old = gdi32.SelectObject(hdc_mem, hbmp)

        size = SIZE(self._width, self._height)
        src = POINT(0, 0)
        blend = BLENDFUNCTION(0, 0, 255, 1)  # AC_SRC_OVER, AC_SRC_ALPHA
        buf_size = self._width * self._height * 4
        t0 = time.perf_counter()
        shown = False
        last_idx = -1

        try:
            while not self._stop.is_set():
                with self._lock:
                    x, y = self._x, self._y
                    visible = self._visible
                if visible:
                    elapsed = time.perf_counter() - t0
                    idx = int(elapsed * 1000.0 / self._period_ms * len(self._frames)) % len(
                        self._frames
                    )
                    if idx != last_idx:
                        ctypes.memmove(bits_ptr, self._frames[idx], buf_size)
                        last_idx = idx
                    pt = POINT(x, y)
                    user32.UpdateLayeredWindow(
                        hwnd,
                        hdc_screen,
                        ctypes.byref(pt),
                        ctypes.byref(size),
                        hdc_mem,
                        ctypes.byref(src),
                        0,
                        ctypes.byref(blend),
                        ULW_ALPHA,
                    )
                    flags = SWP_NOSIZE | SWP_NOACTIVATE
                    if not shown:
                        flags |= SWP_SHOWWINDOW
                        shown = True
                    user32.SetWindowPos(hwnd, HWND_TOPMOST, x, y, 0, 0, flags)
                elif shown:
                    user32.SetWindowPos(
                        hwnd,
                        HWND_TOPMOST,
                        0,
                        0,
                        0,
                        0,
                        SWP_NOMOVE | SWP_NOSIZE | SWP_NOACTIVATE | SWP_HIDEWINDOW,
                    )
                    shown = False
                time.sleep(self._tick_s)
        finally:
            try:
                gdi32.SelectObject(hdc_mem, old)
                gdi32.DeleteObject(hbmp)
                gdi32.DeleteDC(hdc_mem)
                user32.ReleaseDC(None, hdc_screen)
                if user32.IsWindow(hwnd):
                    user32.DestroyWindow(hwnd)
            except Exception:
                pass
            self._hwnd = 0


def try_start_native_spinner_from_qpixmaps(
    pixmaps,
    *,
    period_ms: int = 900,
) -> Optional[NativeSplashSpinner]:
    if sys.platform != "win32":
        return None
    try:
        images = [pm.toImage() for pm in pixmaps]
        spinner = NativeSplashSpinner.from_qimages(images, period_ms=period_ms)
        return spinner
    except Exception:
        return None
