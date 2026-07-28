"""
增强型弹窗基础类

提供标准化的弹窗体验，包含蒙版、动画、交互等完整功能。
所有自定义弹窗应继承 ModalDialog。
"""

from PyQt6.QtWidgets import QDialog, QWidget, QApplication
from PyQt6.QtCore import Qt, QTimer
from PyQt6.QtGui import QKeyEvent, QGuiApplication

from .dialog_overlay import (
    dialog_overlay_controller,
    parallel_fade_in,
    parallel_fade_out,
    ANIMATION_DURATION,
    OVERLAY_OPACITY,
)
from .rounded_dialog_shell import RoundedDialogShellMixin


class DialogMixin:
    """弹窗通用能力：居中、标题栏、蒙版生命周期、同步淡入淡出。"""

    overlay_enabled = True
    close_on_overlay_click = True
    animation_enabled = True

    ANIMATION_DURATION = ANIMATION_DURATION
    OVERLAY_OPACITY = OVERLAY_OPACITY

    def center_in_parent(self):
        ref = self.parentWidget()
        if ref is None:
            self.center_on_screen()
            return
        win = ref.window()
        if win is None or not win.isWindow():
            self.center_on_screen()
            return
        wf = win.frameGeometry()
        cx, cy = wf.center().x(), wf.center().y()
        self.move(cx - self.width() // 2, cy - self.height() // 2)

    def center_on_screen(self):
        screen = QGuiApplication.primaryScreen()
        aw = QApplication.activeWindow()
        if aw is not None:
            wh = aw.windowHandle()
            if wh is not None:
                s = wh.screen()
                if s is not None:
                    screen = s
        if screen:
            screen_rect = screen.availableGeometry()
            x = screen_rect.x() + (screen_rect.width() - self.width()) // 2
            y = screen_rect.y() + (screen_rect.height() - self.height()) // 2
            self.move(x, y)

    def set_titlebar_color_black(self):
        self.set_titlebar_color_theme()

    def set_titlebar_color_theme(self):
        """Windows 标题栏颜色随应用主题切换。"""
        try:
            import sys
            if sys.platform != 'win32':
                return

            import ctypes
            from ctypes import wintypes

            from utils.theme_palette import is_app_dark

            DWMWA_CAPTION_COLOR = 35
            dwmapi = ctypes.windll.dwmapi

            dwmapi.DwmSetWindowAttribute.restype = ctypes.c_long
            dwmapi.DwmSetWindowAttribute.argtypes = [
                wintypes.HWND,
                ctypes.c_uint,
                ctypes.c_void_p,
                ctypes.c_uint,
            ]

            hwnd = int(self.winId())
            # COLORREF 0x00BBGGRR
            caption = 0x00000000 if is_app_dark() else 0x00F5F5F5

            dwmapi.DwmSetWindowAttribute(
                hwnd,
                DWMWA_CAPTION_COLOR,
                ctypes.byref(ctypes.c_int(caption)),
                ctypes.sizeof(ctypes.c_int),
            )
        except Exception:
            pass

    def _resolve_overlay_host(self) -> QWidget | None:
        widget = self.parentWidget()
        while widget is not None:
            if widget.isWindow():
                return widget
            widget = widget.parentWidget()
        return QApplication.activeWindow()

    def _get_attached_overlay(self):
        host = getattr(self, '_overlay_host', None)
        if host is None:
            return None
        return dialog_overlay_controller.get_overlay(host)

    def _should_animate_overlay(self) -> bool:
        host = getattr(self, '_overlay_host', None)
        if host is None:
            return False
        return dialog_overlay_controller.is_sole_overlay_holder(host)

    def _attach_overlay(self) -> None:
        if not getattr(self, 'overlay_enabled', True):
            return
        if getattr(self, '_overlay_attached', False):
            return

        host = self._resolve_overlay_host()
        if host is None:
            return

        opacity = getattr(self, 'OVERLAY_OPACITY', OVERLAY_OPACITY)
        overlay = dialog_overlay_controller.acquire(host, target_opacity=opacity)
        self._overlay_host = host
        self._overlay_attached = True
        self._overlay_click_handler = self._on_overlay_clicked
        overlay.clicked.connect(self._overlay_click_handler)

    def _detach_overlay(self, *, immediate: bool = False) -> None:
        if not getattr(self, '_overlay_attached', False):
            return

        host = getattr(self, '_overlay_host', None)
        if host is not None:
            overlay = dialog_overlay_controller.get_overlay(host)
            handler = getattr(self, '_overlay_click_handler', None)
            if overlay is not None and handler is not None:
                try:
                    overlay.clicked.disconnect(handler)
                except (TypeError, RuntimeError):
                    pass
            dialog_overlay_controller.release(host, immediate=immediate)

        self._overlay_attached = False
        self._overlay_host = None
        self._overlay_click_handler = None

    def _stop_fade(self) -> None:
        group = getattr(self, '_fade_group', None)
        if group is not None:
            group.stop()
            self._fade_group = None
        overlay = self._get_attached_overlay()
        if overlay is not None:
            overlay.stop_animation()

    def _play_fade_in(self, on_finished=None) -> None:
        overlay = self._get_attached_overlay()
        duration = getattr(self, 'ANIMATION_DURATION', ANIMATION_DURATION)
        self._stop_fade()

        if not getattr(self, 'animation_enabled', True):
            self.setWindowOpacity(1.0)
            if overlay is not None:
                overlay.setOverlayOpacity(overlay._target_opacity)
            if on_finished is not None:
                on_finished()
            return

        include_overlay = self._should_animate_overlay()
        self.setWindowOpacity(0.0)
        self._fade_group = parallel_fade_in(
            self,
            overlay if include_overlay else None,
            duration,
            parent=self,
            on_finished=on_finished,
        )
        self._fade_group.start()

    def _play_fade_out(self, on_finished) -> None:
        overlay = self._get_attached_overlay()
        duration = getattr(self, 'ANIMATION_DURATION', ANIMATION_DURATION)
        self._stop_fade()

        if not getattr(self, 'animation_enabled', True):
            if on_finished is not None:
                on_finished()
            return

        include_overlay = self._should_animate_overlay()
        self._fade_group = parallel_fade_out(
            self,
            overlay if include_overlay else None,
            duration,
            parent=self,
            on_finished=on_finished,
        )
        self._fade_group.start()

    def _on_overlay_clicked(self) -> None:
        if not getattr(self, 'close_on_overlay_click', True):
            return
        start_close = getattr(self, '_start_close_animation', None)
        if start_close is not None:
            start_close()
        else:
            self.reject()

    def _raise_above_overlay(self) -> None:
        self.raise_()
        self.activateWindow()


class ModalDialog(RoundedDialogShellMixin, DialogMixin, QDialog):
    """带蒙版的标准模态弹窗，蒙版与弹窗透明度同步动画；统一圆角外壳。"""

    close_on_esc = True

    def __init__(self, parent=None):
        super().__init__(parent)
        self._overlay_attached = False
        self._overlay_host = None
        self._overlay_click_handler = None
        self._fade_group = None
        self._close_fade_fallback_timer = None
        self._is_showing = False
        self._is_closing = False
        self._finish_code = None
        self._init_rounded_shell()

    def _cancel_close_fade_fallback(self) -> None:
        timer = getattr(self, '_close_fade_fallback_timer', None)
        if timer is not None:
            try:
                timer.stop()
            except RuntimeError:
                pass
            self._close_fade_fallback_timer = None

    def _schedule_close_fade_fallback(self) -> None:
        """淡出动画被 stop 打断时兜底收尾，避免蒙版残留、exec 不返回。"""
        self._cancel_close_fade_fallback()
        duration = int(getattr(self, 'ANIMATION_DURATION', ANIMATION_DURATION))
        timer = QTimer(self)
        timer.setSingleShot(True)
        timer.timeout.connect(self._on_close_fade_fallback)
        timer.start(max(50, duration + 120))
        self._close_fade_fallback_timer = timer

    def _on_close_fade_fallback(self) -> None:
        self._close_fade_fallback_timer = None
        if not self._is_closing:
            return
        self._finalize_close()

    def showEvent(self, event):
        if not self._is_showing:
            self._is_showing = True
            self._attach_overlay()
            super().showEvent(event)
            self.center_in_parent()
            self._raise_above_overlay()
            self._play_fade_in()
        else:
            super().showEvent(event)

    def _start_close_animation(self) -> None:
        if self._is_closing:
            # 动画中断后 _is_closing 可能一直为 True，再次关闭须强制收尾
            QTimer.singleShot(0, self._finalize_close)
            return
        self._is_closing = True
        if self._finish_code is None:
            self._finish_code = QDialog.DialogCode.Rejected
        self._schedule_close_fade_fallback()

        def _on_fade_out_done():
            self._cancel_close_fade_fallback()
            self._finalize_close()

        self._play_fade_out(_on_fade_out_done)

    def _finalize_close(self) -> None:
        if not self._is_closing and not self._is_showing:
            return
        self._cancel_close_fade_fallback()
        self._stop_fade()
        self._is_showing = False
        self._is_closing = False

        code = self._finish_code
        self._finish_code = None
        self._detach_overlay(immediate=True)

        if code is not None:
            super().done(code)
        else:
            super().reject()

    def done(self, result: int) -> None:
        if self._is_showing and not self._is_closing:
            self._finish_code = result
            self._start_close_animation()
            return
        self._detach_overlay(immediate=True)
        super().done(result)

    def accept(self):
        if self._is_closing:
            QTimer.singleShot(0, self._finalize_close)
            return
        self._finish_code = QDialog.DialogCode.Accepted
        if self._is_showing:
            self._start_close_animation()
        else:
            super().accept()

    def reject(self):
        if self._is_closing:
            QTimer.singleShot(0, self._finalize_close)
            return
        self._finish_code = QDialog.DialogCode.Rejected
        if self._is_showing:
            self._start_close_animation()
        else:
            super().reject()

    def close(self) -> bool:
        if self._is_showing:
            self.reject()
            return False
        return super().close()

    def closeEvent(self, event):
        if self._is_showing and not self._is_closing:
            event.ignore()
            if self._finish_code is None:
                self._finish_code = QDialog.DialogCode.Rejected
            self._start_close_animation()
            return
        self._stop_fade()
        self._detach_overlay(immediate=True)
        super().closeEvent(event)

    def keyPressEvent(self, event: QKeyEvent):
        if event.key() == Qt.Key.Key_Escape and self.close_on_esc:
            self.reject()
        else:
            super().keyPressEvent(event)
