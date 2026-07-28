"""轻量 UI 动效：壳层淡入、偏好开关、快速连点跳过。

不对测点表等重控件长期挂载 graphics effect；淡入结束后立即移除 effect。
"""

from __future__ import annotations

import json
import os
import time
from collections.abc import Callable
from typing import Optional

from PyQt6.QtCore import QEasingCurve, QObject, QPropertyAnimation, QRect, Qt
from PyQt6.QtWidgets import QGraphicsOpacityEffect, QWidget

TAB_FADE_MS = 160
SLIDE_MS = 220
EASE_IN = QEasingCurve.Type.OutCubic
EASE_OUT = QEasingCurve.Type.InCubic
_ATTR_GEO_ANIM = "_ui_motion_geo_anim"

_MOTION_PREF_KEY = "ui_motion"
_MOTION_ON = "on"
_MOTION_OFF = "off"

_BURST_WINDOW_MS = 500.0
_BURST_COUNT = 3

_ATTR_ANIM = "_ui_motion_anim"
_ATTR_GEN = "_ui_motion_gen"
_ATTR_EFFECT = "_ui_motion_effect"
_ATTR_TARGET = "_ui_motion_target"

_burst_times: list[float] = []
_pref_cache: Optional[str] = None


def motion_duration(name: str = "tab") -> int:
    try:
        from utils.design_tokens import motion_duration as token_duration

        return int(token_duration(name))  # type: ignore[arg-type]
    except Exception:
        if name == "capsule_slide":
            return SLIDE_MS
        return TAB_FADE_MS


def _config_path() -> str:
    from utils.path_manager import global_path_manager

    return os.path.join(global_path_manager.get_config_path(), "app_preferences.json")


def _load_motion_pref() -> str:
    global _pref_cache
    if _pref_cache is not None:
        return _pref_cache
    path = _config_path()
    value = _MOTION_ON
    if os.path.exists(path):
        try:
            with open(path, "r", encoding="utf-8") as file:
                data = json.load(file)
            if isinstance(data, dict):
                raw = str(data.get(_MOTION_PREF_KEY, _MOTION_ON)).strip().lower()
                if raw in (_MOTION_ON, _MOTION_OFF):
                    value = raw
        except (OSError, json.JSONDecodeError, TypeError, ValueError):
            value = _MOTION_ON
    _pref_cache = value
    return value


def invalidate_motion_pref_cache() -> None:
    """测试或外部写入偏好后刷新缓存。"""
    global _pref_cache
    _pref_cache = None


def set_motion_preference(value: str) -> None:
    """写入 ui_motion 偏好（合并现有 JSON，不覆盖其它键）。"""
    normalized = _MOTION_ON if str(value).strip().lower() != _MOTION_OFF else _MOTION_OFF
    path = _config_path()
    data: dict = {}
    if os.path.exists(path):
        try:
            with open(path, "r", encoding="utf-8") as file:
                loaded = json.load(file)
            if isinstance(loaded, dict):
                data = loaded
        except (OSError, json.JSONDecodeError):
            data = {}
    data[_MOTION_PREF_KEY] = normalized
    try:
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "w", encoding="utf-8") as file:
            json.dump(data, file, ensure_ascii=False, indent=2)
    except OSError:
        pass
    invalidate_motion_pref_cache()


def motion_enabled() -> bool:
    return _load_motion_pref() != _MOTION_OFF


def note_tab_switch_burst() -> bool:
    """记录一次 Tab 切换；若处于连点 burst 则返回 True（应跳过动画）。"""
    global _burst_times
    now = time.monotonic() * 1000.0
    _burst_times = [t for t in _burst_times if now - t < _BURST_WINDOW_MS]
    _burst_times.append(now)
    return len(_burst_times) >= _BURST_COUNT


def is_tab_switch_burst() -> bool:
    """当前是否处于连点 burst（不追加记录）。"""
    now = time.monotonic() * 1000.0
    active = [t for t in _burst_times if now - t < _BURST_WINDOW_MS]
    return len(active) >= _BURST_COUNT


def reset_tab_switch_burst() -> None:
    """测试用：清空 burst 窗口。"""
    global _burst_times
    _burst_times = []


def _safe_stop_anim(anim: Optional[QObject]) -> None:
    if anim is None:
        return
    try:
        from PyQt6 import sip

        if sip.isdeleted(anim):
            return
    except Exception:
        pass
    try:
        if isinstance(anim, QPropertyAnimation):
            anim.stop()
    except RuntimeError:
        pass


def clear_shell_opacity(widget: Optional[QWidget]) -> None:
    """移除壳层 opacity effect，避免表格长期走离屏合成。"""
    if widget is None:
        return
    try:
        from PyQt6 import sip

        if sip.isdeleted(widget):
            return
    except Exception:
        pass
    try:
        widget.setGraphicsEffect(None)
    except RuntimeError:
        pass
    if hasattr(widget, _ATTR_EFFECT):
        try:
            delattr(widget, _ATTR_EFFECT)
        except Exception:
            pass


def cancel_running(owner: Optional[QObject]) -> None:
    """取消 owner 上未完成的壳层淡入，并将目标控件恢复为不透明。"""
    if owner is None:
        return
    anim = getattr(owner, _ATTR_ANIM, None)
    target = getattr(owner, _ATTR_TARGET, None)
    if anim is not None:
        _safe_stop_anim(anim)
        try:
            setattr(owner, _ATTR_ANIM, None)
        except Exception:
            pass
    try:
        setattr(owner, _ATTR_TARGET, None)
    except Exception:
        pass
    if isinstance(target, QWidget):
        clear_shell_opacity(target)


def fade_in_widget(
    widget: QWidget,
    *,
    owner: Optional[QObject] = None,
    duration_ms: Optional[int] = None,
    generation: Optional[int] = None,
    on_done: Optional[Callable[[], None]] = None,
) -> Optional[QPropertyAnimation]:
    """对壳层控件短淡入；结束后移除 graphics effect。"""
    if widget is None:
        return None
    try:
        from PyQt6 import sip

        if sip.isdeleted(widget):
            return None
    except Exception:
        pass

    host = owner if owner is not None else widget
    cancel_running(host)

    duration = int(duration_ms if duration_ms is not None else motion_duration("tab"))
    if duration <= 0:
        clear_shell_opacity(widget)
        if on_done is not None:
            on_done()
        return None

    effect = QGraphicsOpacityEffect(widget)
    effect.setOpacity(0.0)
    widget.setGraphicsEffect(effect)
    setattr(widget, _ATTR_EFFECT, effect)

    anim = QPropertyAnimation(effect, b"opacity", host)
    anim.setDuration(duration)
    anim.setStartValue(0.0)
    anim.setEndValue(1.0)
    anim.setEasingCurve(EASE_IN)
    setattr(host, _ATTR_ANIM, anim)
    setattr(host, _ATTR_TARGET, widget)

    gen = generation
    if gen is None:
        gen = int(getattr(host, _ATTR_GEN, 0)) + 1
        setattr(host, _ATTR_GEN, gen)
    else:
        setattr(host, _ATTR_GEN, gen)

    def _finish() -> None:
        if int(getattr(host, _ATTR_GEN, 0)) != gen:
            return
        try:
            if getattr(host, _ATTR_ANIM, None) is anim:
                setattr(host, _ATTR_ANIM, None)
            setattr(host, _ATTR_TARGET, None)
        except Exception:
            pass
        clear_shell_opacity(widget)
        if on_done is not None:
            on_done()

    anim.finished.connect(_finish, Qt.ConnectionType.SingleShotConnection)
    anim.start()
    return anim


def should_animate_tab_present(*, already_created: bool, page_data: Optional[dict] = None) -> bool:
    """工作区 Tab 进场是否允许动效（偏好 / burst / 首创 / loading）。

    调用方应先 ``note_tab_switch_burst()`` 再调用本函数。
    """
    if not motion_enabled():
        return False
    if not already_created:
        return False
    if page_data is not None and page_data.get("is_loading"):
        return False
    if is_tab_switch_burst():
        return False
    return True


def stop_geometry_animation(widget: Optional[QWidget]) -> None:
    """停止挂在 widget 上的 geometry 动画。"""
    if widget is None:
        return
    anim = getattr(widget, _ATTR_GEO_ANIM, None)
    _safe_stop_anim(anim)
    try:
        setattr(widget, _ATTR_GEO_ANIM, None)
    except Exception:
        pass


def animate_geometry(
    widget: QWidget,
    target: QRect,
    *,
    owner: Optional[QObject] = None,
    duration_ms: Optional[int] = None,
    animated: bool = True,
    easing: QEasingCurve.Type = EASE_IN,
) -> Optional[QPropertyAnimation]:
    """将控件 geometry 滑到 target（与内层胶囊指示器同款 OutCubic）。

    ``animated=False`` 或 ``motion_enabled()`` 关闭时直接 setGeometry。
    """
    if widget is None or target.isNull() or target.width() <= 0 or target.height() <= 0:
        return None
    try:
        from PyQt6 import sip

        if sip.isdeleted(widget):
            return None
    except Exception:
        pass

    stop_geometry_animation(widget)
    duration = int(
        duration_ms if duration_ms is not None else motion_duration("capsule_slide")
    )
    if (
        not animated
        or not motion_enabled()
        or duration <= 0
        or not widget.isVisible()
    ):
        widget.setGeometry(target)
        return None

    host = owner if owner is not None else widget
    anim = QPropertyAnimation(widget, b"geometry", host)
    anim.setDuration(duration)
    anim.setEasingCurve(easing)
    anim.setStartValue(widget.geometry())
    anim.setEndValue(QRect(target))

    def _clear() -> None:
        try:
            if getattr(widget, _ATTR_GEO_ANIM, None) is anim:
                setattr(widget, _ATTR_GEO_ANIM, None)
        except Exception:
            pass

    anim.finished.connect(_clear, Qt.ConnectionType.SingleShotConnection)
    setattr(widget, _ATTR_GEO_ANIM, anim)
    anim.start()
    return anim
