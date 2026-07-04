"""
弹窗蒙版层组件

提供覆盖宿主窗口的半透明蒙版，支持淡入淡出动画与引用计数管理（嵌套弹窗）。
"""

from __future__ import annotations

import weakref
from typing import Callable, Optional

from PyQt6.QtWidgets import QWidget
from PyQt6.QtCore import (
    Qt,
    QEvent,
    QObject,
    QPropertyAnimation,
    QParallelAnimationGroup,
    QEasingCurve,
    pyqtSignal,
    pyqtProperty,
)
from PyQt6.QtGui import QPainter, QColor, QMouseEvent

ANIMATION_DURATION = 300
OVERLAY_OPACITY = 0.5
OVERLAY_EASE_IN = QEasingCurve.Type.OutCubic
OVERLAY_EASE_OUT = QEasingCurve.Type.InCubic


def _dialog_opacity_anim(
    dialog: QWidget,
    start: float,
    end: float,
    duration_ms: int,
    easing: QEasingCurve.Type,
) -> QPropertyAnimation:
    anim = QPropertyAnimation(dialog, b"windowOpacity")
    anim.setDuration(duration_ms)
    anim.setStartValue(start)
    anim.setEndValue(end)
    anim.setEasingCurve(easing)
    return anim


def parallel_fade_in(
    dialog: Optional[QWidget],
    overlay: Optional["DialogOverlay"],
    duration_ms: int,
    parent: Optional[QObject] = None,
    on_finished: Optional[Callable[[], None]] = None,
) -> QParallelAnimationGroup:
    group = QParallelAnimationGroup(parent)

    if overlay is not None:
        overlay.setOverlayOpacity(0.0)
        group.addAnimation(
            overlay.create_fade_animation(
                overlay._target_opacity,
                duration_ms=duration_ms,
                easing=OVERLAY_EASE_IN,
            )
        )

    if dialog is not None:
        dialog.setWindowOpacity(0.0)
        group.addAnimation(
            _dialog_opacity_anim(dialog, 0.0, 1.0, duration_ms, OVERLAY_EASE_IN)
        )

    if on_finished is not None:
        group.finished.connect(on_finished, Qt.ConnectionType.SingleShotConnection)

    return group


def parallel_fade_out(
    dialog: Optional[QWidget],
    overlay: Optional["DialogOverlay"],
    duration_ms: int,
    parent: Optional[QObject] = None,
    on_finished: Optional[Callable[[], None]] = None,
) -> QParallelAnimationGroup:
    group = QParallelAnimationGroup(parent)

    if overlay is not None:
        group.addAnimation(
            overlay.create_fade_animation(
                0.0,
                duration_ms=duration_ms,
                easing=OVERLAY_EASE_OUT,
            )
        )

    if dialog is not None:
        group.addAnimation(
            _dialog_opacity_anim(
                dialog,
                dialog.windowOpacity(),
                0.0,
                duration_ms,
                OVERLAY_EASE_OUT,
            )
        )

    if on_finished is not None:
        group.finished.connect(on_finished, Qt.ConnectionType.SingleShotConnection)

    return group


class DialogOverlay(QWidget):
    """覆盖宿主窗口客户区的半透明蒙版。"""

    clicked = pyqtSignal()

    def __init__(
        self,
        host: QWidget,
        target_opacity: float = OVERLAY_OPACITY,
    ):
        super().__init__(host)
        self._host = host
        self._target_opacity = target_opacity
        self._opacity = 0.0
        self._running_animation: Optional[QPropertyAnimation] = None

        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, False)
        self.setAttribute(Qt.WidgetAttribute.WA_NoSystemBackground, True)

        host.installEventFilter(self)

    def overlayOpacity(self) -> float:
        return self._opacity

    def setOverlayOpacity(self, value: float) -> None:
        self._opacity = max(0.0, min(1.0, value))
        self.update()

    overlayOpacity = pyqtProperty(float, overlayOpacity, setOverlayOpacity)

    def stop_animation(self) -> None:
        if self._running_animation is not None:
            self._running_animation.stop()
            self._running_animation = None

    def create_fade_animation(
        self,
        target: float,
        duration_ms: int = ANIMATION_DURATION,
        easing: QEasingCurve.Type = OVERLAY_EASE_IN,
    ) -> QPropertyAnimation:
        self.stop_animation()
        anim = QPropertyAnimation(self, b"overlayOpacity")
        anim.setDuration(duration_ms)
        anim.setStartValue(self._opacity)
        anim.setEndValue(max(0.0, min(1.0, target)))
        anim.setEasingCurve(easing)
        self._running_animation = anim
        anim.finished.connect(self._clear_running_animation)
        return anim

    def _clear_running_animation(self) -> None:
        self._running_animation = None

    def eventFilter(self, obj: QObject, event: QEvent) -> bool:
        if obj is self._host and event.type() in (
            QEvent.Type.Resize,
            QEvent.Type.Show,
        ):
            self._sync_geometry()
        return False

    def _sync_geometry(self) -> None:
        if self._host is None:
            return
        self.setGeometry(0, 0, self._host.width(), self._host.height())

    def prepare_for_show(self) -> None:
        self._sync_geometry()
        self.setOverlayOpacity(0.0)
        self.show()
        self.raise_()

    def paintEvent(self, event) -> None:
        painter = QPainter(self)
        alpha = int(255 * self._opacity)
        painter.fillRect(self.rect(), QColor(0, 0, 0, alpha))

    def mouseReleaseEvent(self, event: QMouseEvent) -> None:
        if event.button() == Qt.MouseButton.LeftButton:
            self.clicked.emit()
        super().mouseReleaseEvent(event)


class _HostOverlayState:
    __slots__ = ("refcount", "overlay")

    def __init__(self) -> None:
        self.refcount = 0
        self.overlay: Optional[DialogOverlay] = None


class DialogOverlayController:
    """按宿主窗口管理蒙版引用计数。"""

    def __init__(self) -> None:
        self._states: weakref.WeakKeyDictionary = weakref.WeakKeyDictionary()

    def _get_state(self, host: QWidget) -> _HostOverlayState:
        state = self._states.get(host)
        if state is None:
            state = _HostOverlayState()
            self._states[host] = state
            host.destroyed.connect(lambda *_a, h=host: self._force_cleanup(h))
        return state

    def acquire(
        self,
        host: QWidget,
        target_opacity: float = OVERLAY_OPACITY,
    ) -> DialogOverlay:
        state = self._get_state(host)
        if state.refcount == 0:
            state.overlay = DialogOverlay(host, target_opacity=target_opacity)
            state.overlay.prepare_for_show()
        state.refcount += 1
        return state.overlay

    def release(
        self,
        host: QWidget,
        *,
        immediate: bool = False,
        on_finished: Optional[Callable[[], None]] = None,
    ) -> None:
        state = self._states.get(host)
        if state is None or state.refcount <= 0:
            return

        state.refcount -= 1
        if state.refcount > 0:
            return

        overlay = state.overlay
        if overlay is None:
            return

        def _finish() -> None:
            overlay.hide()
            overlay.deleteLater()
            state.overlay = None
            if on_finished is not None:
                on_finished()

        if immediate:
            overlay.stop_animation()
            _finish()
        else:
            anim = overlay.create_fade_animation(0.0, easing=OVERLAY_EASE_OUT)
            anim.finished.connect(_finish, Qt.ConnectionType.SingleShotConnection)
            anim.start()

    def get_overlay(self, host: QWidget) -> Optional[DialogOverlay]:
        state = self._states.get(host)
        if state is None:
            return None
        return state.overlay

    def is_sole_overlay_holder(self, host: QWidget) -> bool:
        state = self._states.get(host)
        return state is not None and state.refcount == 1

    def _force_cleanup(self, host: QWidget) -> None:
        state = self._states.get(host)
        if state is None:
            return
        if state.overlay is not None:
            state.overlay.stop_animation()
            state.overlay.deleteLater()
            state.overlay = None
        state.refcount = 0


dialog_overlay_controller = DialogOverlayController()
