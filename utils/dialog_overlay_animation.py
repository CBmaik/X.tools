from __future__ import annotations

from collections.abc import Callable
from typing import Optional

from PyQt6.QtCore import QEasingCurve, QObject, QParallelAnimationGroup, QPropertyAnimation, Qt
from PyQt6.QtWidgets import QWidget

ANIMATION_DURATION = 300
OVERLAY_OPACITY = 0.5
OVERLAY_EASE_IN = QEasingCurve.Type.OutCubic
OVERLAY_EASE_OUT = QEasingCurve.Type.InCubic


def dialog_opacity_anim(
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
    overlay,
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
        group.addAnimation(dialog_opacity_anim(dialog, 0.0, 1.0, duration_ms, OVERLAY_EASE_IN))
    if on_finished is not None:
        group.finished.connect(on_finished, Qt.ConnectionType.SingleShotConnection)
    return group


def parallel_fade_out(
    dialog: Optional[QWidget],
    overlay,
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
            dialog_opacity_anim(dialog, dialog.windowOpacity(), 0.0, duration_ms, OVERLAY_EASE_OUT)
        )
    if on_finished is not None:
        group.finished.connect(on_finished, Qt.ConnectionType.SingleShotConnection)
    return group