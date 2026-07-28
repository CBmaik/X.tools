"""小泰悬浮气泡：悬停提示（跟随鼠标）与主动话术（定时消失）。"""

from __future__ import annotations

from PyQt6.QtCore import QPoint, QRect, QTimer
from PyQt6.QtGui import QCursor, QFont, QFontMetrics
from PyQt6.QtWidgets import QApplication, QWidget

from components.common.xiaotai_bubble_timing import (
    BubbleImportance,
    classify_speech_importance,
    compute_hover_duration_ms,
    compute_speech_duration_ms,
    record_hover_hint_shown,
    record_speech_shown,
    should_show_hover_hint,
)
from utils.xiaotai_pointed_tooltip import (
    hide_xiaotai_pointed_tooltip,
    show_xiaotai_pointed_tooltip,
    xiaotai_pointed_tooltip_visible,
)

_SPEECH_FONT_PT = 10
_SPEECH_PAD_H = 10
_SPEECH_PAD_V = 7
_SPEECH_MAX_WIDTH = 360
_SPEECH_MIN_WIDTH = 120

_HOVER_FONT_PT = 9
_HOVER_PAD_H = 12
_HOVER_PAD_V = 8
_HOVER_MAX_WIDTH = 280

_DEFAULT_HOVER_TEXT = "小泰 AI · 拖动移动 · 单击打开"

_mode: str | None = None  # "hover" | "speech"
_anchor: QWidget | None = None
_speech_timer: "_BubbleDismissTimer | None" = None
_hover_timer: "_BubbleDismissTimer | None" = None
_pointer_on_surface = False


class _BubbleDismissTimer:
    """可暂停/恢复的单次自动收起计时器。"""

    def __init__(self, on_timeout) -> None:
        self._on_timeout = on_timeout
        self._timer = QTimer()
        self._timer.setSingleShot(True)
        self._timer.timeout.connect(self._on_timeout)
        self._remaining_ms = 0
        self._paused = False

    def start(self, duration_ms: int) -> None:
        self._remaining_ms = max(1, int(duration_ms))
        self._paused = False
        self._timer.start(self._remaining_ms)

    def pause(self) -> None:
        if self._paused:
            return
        if self._timer.isActive():
            remaining = int(self._timer.remainingTime())
            if remaining > 0:
                self._remaining_ms = remaining
            self._timer.stop()
        self._paused = True

    def resume(self) -> None:
        if not self._paused:
            return
        self._paused = False
        self._timer.start(max(1, self._remaining_ms))

    def cancel(self) -> None:
        self._timer.stop()
        self._paused = False
        self._remaining_ms = 0

    def delete(self) -> None:
        self.cancel()
        self._timer.deleteLater()


def _active_dismiss_timer():
    if _mode == "speech":
        return _speech_timer
    if _mode == "hover":
        return _hover_timer
    return None


def _reset_pointer_tracking() -> None:
    global _pointer_on_surface
    _pointer_on_surface = False


def xiaotai_bubble_sync_pointer_state() -> None:
    """悬停提示：离开入口即收起；主动话术：在入口/气泡上暂停倒计时。"""
    global _pointer_on_surface

    if not xiaotai_pointed_tooltip_visible() or _mode is None:
        _pointer_on_surface = False
        return

    if _mode == "hover":
        anchor = _anchor
        if anchor is None or not _widget_contains_global(anchor, QCursor.pos()):
            hide_xiaotai_hover_bubble()
        else:
            _pointer_on_surface = True
        return

    if _mode != "speech":
        _pointer_on_surface = False
        return

    from utils.xiaotai_pointed_tooltip import xiaotai_pointer_on_surface

    on_surface = xiaotai_pointer_on_surface()
    timer = _active_dismiss_timer()
    if timer is None:
        _pointer_on_surface = on_surface
        return

    if on_surface:
        timer.pause()
        _pointer_on_surface = True
        return

    if _pointer_on_surface:
        timer.resume()
    _pointer_on_surface = False


def xiaotai_bubble_mode() -> str | None:
    return _mode


def _speech_max_width(message: str, anchor: QWidget) -> int:
    font = QFont()
    font.setPointSize(_SPEECH_FONT_PT)
    font.setWeight(QFont.Weight.Medium)
    metrics = QFontMetrics(font)
    lines = [line for line in message.split("\n") if line]
    longest = max((metrics.horizontalAdvance(line) for line in lines), default=0)
    content_cap = longest + _SPEECH_PAD_H * 2 + 16

    screen = QApplication.screenAt(anchor.mapToGlobal(QPoint(0, 0)))
    if screen is None:
        screen = QApplication.primaryScreen()
    screen_w = screen.availableGeometry().width() if screen is not None else 1280
    screen_cap = max(_SPEECH_MIN_WIDTH, int(screen_w * 0.42))

    return max(_SPEECH_MIN_WIDTH, min(_SPEECH_MAX_WIDTH, content_cap, screen_cap))


def _widget_contains_global(widget: QWidget, global_pos: QPoint) -> bool:
    if not widget.isVisible():
        return False
    if widget.parent() is None and widget.window() is widget:
        return widget.frameGeometry().contains(global_pos)
    target = QApplication.widgetAt(global_pos)
    current: QWidget | None = target
    while current is not None:
        if current is widget:
            return True
        current = current.parentWidget()
    return False


def _anchor_alive(anchor: QWidget | None) -> bool:
    if anchor is None:
        return False
    is_alive = getattr(anchor, "is_alive", None)
    if callable(is_alive):
        try:
            return bool(is_alive())
        except RuntimeError:
            return False
    try:
        anchor.objectName()
    except RuntimeError:
        return False
    return True


def _anchor_visible(anchor: QWidget | None) -> bool:
    if not _anchor_alive(anchor):
        return False
    try:
        return bool(anchor.isVisible())
    except RuntimeError:
        return False


def _resolve_anchor_host(anchor: QWidget | None) -> QWidget | None:
    if not _anchor_alive(anchor):
        return None
    host_getter = getattr(anchor, "host_widget", None)
    if callable(host_getter):
        try:
            host = host_getter()
        except RuntimeError:
            return None
        if host is not None:
            return host
    try:
        return anchor.parentWidget()
    except RuntimeError:
        return None


def _can_restore_hover(anchor: QWidget | None) -> bool:
    if not _anchor_visible(anchor):
        return False
    host = _resolve_anchor_host(anchor)
    if host is None or not host.isVisible() or host.isMinimized():
        return False
    if getattr(anchor, "_dragging", False):
        return False
    chat = getattr(host, "_xiaotai_chat", None)
    if chat is not None and chat.is_open:
        return False
    return _widget_contains_global(anchor, QCursor.pos())


def _cancel_speech_timer() -> None:
    global _speech_timer
    if _speech_timer is not None:
        _speech_timer.delete()
        _speech_timer = None


def _cancel_hover_timer() -> None:
    global _hover_timer
    if _hover_timer is not None:
        _hover_timer.delete()
        _hover_timer = None


def _pointed_target(anchor: QWidget, *, prefer_above: bool) -> QPoint:
    global_rect = QRect(anchor.mapToGlobal(QPoint(0, 0)), anchor.size())
    if prefer_above:
        return QPoint(global_rect.center().x(), global_rect.top() - 6)
    return global_rect.center()


def _show_pointed(
    anchor: QWidget,
    message: str,
    *,
    prefer_above: bool,
    max_width: int,
    pad_h: int,
    pad_v: int,
    font_point_size: int,
) -> bool:
    global_rect = QRect(anchor.mapToGlobal(QPoint(0, 0)), anchor.size())
    return show_xiaotai_pointed_tooltip(
        message,
        anchor_widget=anchor,
        anchor_global_rect=global_rect,
        target_global=_pointed_target(anchor, prefer_above=prefer_above),
        duration_ms=0,
        max_width=max_width,
        pad_h=pad_h,
        pad_v=pad_v,
        font_point_size=font_point_size,
    )


def hide_xiaotai_hover_bubble() -> None:
    global _mode, _anchor
    if _mode != "hover":
        return
    _cancel_hover_timer()
    _mode = None
    _anchor = None
    _reset_pointer_tracking()
    hide_xiaotai_pointed_tooltip()


def hide_xiaotai_speech(*, restore_hover: bool = True) -> None:
    """收起主动话术气泡；可选在指针仍位于悬浮入口时恢复悬停气泡。"""
    global _mode, _anchor
    was_speech = _mode == "speech"
    anchor = _anchor
    _cancel_speech_timer()
    _mode = None
    _anchor = None
    _reset_pointer_tracking()
    if was_speech or xiaotai_pointed_tooltip_visible():
        hide_xiaotai_pointed_tooltip()
    if restore_hover and was_speech and _can_restore_hover(anchor):
        show_xiaotai_hover_bubble(anchor)


def _finish_speech(anchor: QWidget) -> None:
    global _mode, _anchor
    if _mode != "speech" or _anchor is not anchor:
        return
    _mode = None
    _anchor = None
    hide_xiaotai_pointed_tooltip()
    if _can_restore_hover(anchor):
        show_xiaotai_hover_bubble(anchor)


def _finish_hover_auto(anchor: QWidget) -> None:
    global _mode, _anchor
    if _mode != "hover" or _anchor is not anchor:
        return
    setattr(anchor, "_xiaotai_hover_auto_dismissed", True)
    record_hover_hint_shown()
    hide_xiaotai_hover_bubble()


def show_xiaotai_hover_bubble(
    anchor: QWidget,
    message: str | None = None,
    *,
    prefer_above: bool = True,
) -> bool:
    """悬停气泡：按阅读时长自动收起；熟手用户逐步缩短直至不再打扰。"""
    global _mode, _anchor, _hover_timer
    text = str(message or _DEFAULT_HOVER_TEXT).strip()
    if not text or not _anchor_visible(anchor):
        return False
    if getattr(anchor, "_xiaotai_hover_auto_dismissed", False):
        return False
    if not should_show_hover_hint():
        return False
    if _mode == "speech":
        return False
    if getattr(anchor, "_dragging", False):
        return False
    host = _resolve_anchor_host(anchor)
    chat = getattr(host, "_xiaotai_chat", None) if host is not None else None
    if chat is not None and chat.is_open:
        return False

    _cancel_hover_timer()
    _mode = "hover"
    _anchor = anchor
    shown = _show_pointed(
        anchor,
        text,
        prefer_above=prefer_above,
        max_width=_HOVER_MAX_WIDTH,
        pad_h=_HOVER_PAD_H,
        pad_v=_HOVER_PAD_V,
        font_point_size=_HOVER_FONT_PT,
    )
    if not shown:
        _mode = None
        _anchor = None
        return False

    duration_ms = compute_hover_duration_ms(text, font_point_size=_HOVER_FONT_PT)
    timer = _BubbleDismissTimer(lambda a=anchor: _finish_hover_auto(a))
    timer.start(duration_ms)
    _hover_timer = timer
    xiaotai_bubble_sync_pointer_state()
    return _mode == "hover"


def show_xiaotai_speech(
    anchor: QWidget,
    message: str,
    *,
    duration_ms: int | None = None,
    importance: BubbleImportance | None = None,
    prefer_above: bool = True,
) -> bool:
    """主动话术气泡：按重要性与阅读时长智能停留，结束后可恢复悬停提示。"""
    global _mode, _anchor, _speech_timer
    text = str(message or "").strip()
    if not text or not _anchor_visible(anchor):
        return False

    kind = importance or classify_speech_importance(text)
    if duration_ms is None:
        duration_ms = compute_speech_duration_ms(
            text,
            kind,
            font_point_size=_SPEECH_FONT_PT,
        )

    hide_xiaotai_hover_bubble()
    _cancel_speech_timer()
    _mode = "speech"
    _anchor = anchor

    shown = _show_pointed(
        anchor,
        text,
        prefer_above=prefer_above,
        max_width=_speech_max_width(text, anchor),
        pad_h=_SPEECH_PAD_H,
        pad_v=_SPEECH_PAD_V,
        font_point_size=_SPEECH_FONT_PT,
    )
    if not shown:
        _mode = None
        _anchor = None
        return False

    record_speech_shown(kind)
    timer = _BubbleDismissTimer(lambda a=anchor: _finish_speech(a))
    timer.start(max(1200, int(duration_ms)))
    _speech_timer = timer
    xiaotai_bubble_sync_pointer_state()
    return True
