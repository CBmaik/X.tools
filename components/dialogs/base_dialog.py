"""
增强型弹窗基础类

提供标准化的弹窗体验，包含蒙版、动画、交互等完整功能。
所有自定义弹窗应继承此类或 ModalDialog。
"""

from PyQt6.QtWidgets import QDialog, QVBoxLayout, QWidget, QApplication
from PyQt6.QtCore import Qt, pyqtSignal
from PyQt6.QtGui import QKeyEvent, QGuiApplication

from .dialog_overlay import (
    dialog_overlay_controller,
    parallel_fade_in,
    parallel_fade_out,
    ANIMATION_DURATION,
    OVERLAY_OPACITY,
)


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
        try:
            import sys
            if sys.platform != 'win32':
                return

            import ctypes
            from ctypes import wintypes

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
            black_color = 0x00000000

            dwmapi.DwmSetWindowAttribute(
                hwnd,
                DWMWA_CAPTION_COLOR,
                ctypes.byref(ctypes.c_int(black_color)),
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
        if hasattr(self, 'close_dialog'):
            self.close_dialog()
        elif hasattr(self, '_start_close_animation'):
            self._start_close_animation()
        else:
            self.reject()

    def _raise_above_overlay(self) -> None:
        self.raise_()
        self.activateWindow()


class ModalDialog(DialogMixin, QDialog):
    """带蒙版的标准模态弹窗，蒙版与弹窗透明度同步动画。"""

    close_on_esc = True

    def __init__(self, parent=None):
        super().__init__(parent)
        self._overlay_attached = False
        self._overlay_host = None
        self._overlay_click_handler = None
        self._fade_group = None
        self._is_showing = False
        self._is_closing = False
        self._finish_code = None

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
            return
        self._is_closing = True
        self._play_fade_out(self._finalize_close)

    def _finalize_close(self) -> None:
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
            return
        self._finish_code = QDialog.DialogCode.Accepted
        if self._is_showing:
            self._start_close_animation()
        else:
            super().accept()

    def reject(self):
        if self._is_closing:
            return
        self._finish_code = QDialog.DialogCode.Rejected
        if self._is_showing:
            self._start_close_animation()
        else:
            super().reject()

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


class EnhancedDialogBase(DialogMixin, QDialog):
    """增强型弹窗：半透明无边框 + 蒙版与弹窗同步动画。"""

    shown = pyqtSignal()
    closed = pyqtSignal()

    def __init__(self, parent=None, modal=True):
        super().__init__(parent)

        self.close_on_esc = True
        self.lock_scroll = True
        self.overlay_enabled = True

        self._is_showing = False
        self._is_closing = False
        self._scroll_locked = False
        self._original_scroll_enabled = True
        self._finish_code = None
        self._overlay_attached = False
        self._overlay_host = None
        self._overlay_click_handler = None
        self._fade_group = None

        self._setup_window_flags(modal)

    def _setup_window_flags(self, modal: bool):
        flags = (
            Qt.WindowType.Dialog |
            Qt.WindowType.FramelessWindowHint |
            Qt.WindowType.WindowStaysOnTopHint
        )
        self.setWindowFlags(flags)
        self.setModal(modal)
        self.setWindowModality(
            Qt.WindowModality.ApplicationModal
            if modal
            else Qt.WindowModality.NonModal
        )
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        self.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose, False)

    def _on_close_animation_finished(self):
        self._is_closing = False
        self._is_showing = False
        self._unlock_scroll()
        self._detach_overlay(immediate=True)

        code = self._finish_code
        self._finish_code = None
        if code is not None:
            super().done(code)
        else:
            super().close()
        self.closed.emit()

    def showEvent(self, event):
        if not self._is_showing:
            self._is_showing = True
            if self.lock_scroll:
                self._lock_scroll()
            self._attach_overlay()
            super().showEvent(event)
            self.center_in_parent()
            self._raise_above_overlay()
            self._play_fade_in(on_finished=self.shown.emit)
        else:
            super().showEvent(event)

    def closeEvent(self, event):
        if self._is_showing and not self._is_closing:
            event.ignore()
            self.close_dialog()
        else:
            self._cleanup()
            self._detach_overlay(immediate=True)
            super().closeEvent(event)

    def close_dialog(self):
        if self._is_closing:
            return
        self._is_closing = True
        self._play_fade_out(self._on_close_animation_finished)

    def accept(self):
        if self._is_closing:
            return
        self._finish_code = QDialog.DialogCode.Accepted
        if self._is_showing:
            self.close_dialog()
        else:
            super().accept()

    def reject(self):
        if self._is_closing:
            return
        self._finish_code = QDialog.DialogCode.Rejected
        if self._is_showing:
            self.close_dialog()
        else:
            super().reject()

    def keyPressEvent(self, event: QKeyEvent):
        if event.key() == Qt.Key.Key_Escape and self.close_on_esc:
            self.reject()
        else:
            super().keyPressEvent(event)

    def _lock_scroll(self):
        if self.parent():
            parent = self.parent()
            if hasattr(parent, 'verticalScrollBar'):
                scrollbar = parent.verticalScrollBar()
                if scrollbar:
                    self._original_scroll_enabled = scrollbar.isEnabled()
                    scrollbar.setEnabled(False)
                    self._scroll_locked = True

    def _unlock_scroll(self):
        if self._scroll_locked and self.parent():
            parent = self.parent()
            if hasattr(parent, 'verticalScrollBar'):
                scrollbar = parent.verticalScrollBar()
                if scrollbar:
                    scrollbar.setEnabled(self._original_scroll_enabled)
            self._scroll_locked = False

    def _cleanup(self):
        self._stop_fade()
        self._unlock_scroll()

    def exec(self) -> int:
        return super().exec()

    def set_content_widget(self, widget: QWidget):
        if not self.layout():
            layout = QVBoxLayout(self)
            layout.setContentsMargins(0, 0, 0, 0)
            layout.setSpacing(0)

        while self.layout().count():
            item = self.layout().takeAt(0)
            if item.widget():
                item.widget().deleteLater()

        self.layout().addWidget(widget)
