"""小泰悬浮气泡：重要性分级、阅读时长估算与用户熟悉度自适应。"""

from __future__ import annotations

import json
import os
import re
from enum import Enum
from typing import Any

from utils.path_manager import global_path_manager

_HINT_STATE_FILE = "xiaotai_bubble_hints.json"
_MAX_KIND_COUNT = 48

# 每阅读单位毫秒（约 4.2 个汉字/秒 @10pt）
_MS_PER_READ_UNIT = 235
_LINE_BREAK_UNITS = 0.55
_PERCEIVE_LATENCY_MS = 380

# (最短 ms, 基准 ms, 阅读时长权重 0~1)
_IMPORTANCE_PROFILE: dict[str, tuple[int, int, float, int]] = {
    # kind -> min_ms, base_ms, read_weight, max_ms
    "instructional": (1600, 2800, 0.78, 5200),
    "routine": (3000, 4200, 0.82, 7200),
    "informational": (4200, 6200, 0.88, 14_000),
    "notice": (5600, 8200, 0.92, 18_000),
    "alert": (8000, 11_000, 0.95, 26_000),
}

_HOVER_SUPPRESS_VIEWS = 6
_HOVER_SUPPRESS_AFTER_CHAT = 2
_HOVER_EARLY_SUPPRESS_VIEWS = 3


class BubbleImportance(str, Enum):
    """气泡重要性：决定最短展示时间与阅读权重。"""

    INSTRUCTIONAL = "instructional"
    ROUTINE = "routine"
    INFORMATIONAL = "informational"
    NOTICE = "notice"
    ALERT = "alert"


_ALERT_MARKERS = (
    "失败",
    "错误",
    "异常",
    "不可用",
    "未同步",
    "断开",
    "离线",
    "无法",
    "缺少",
)
_NOTICE_MARKERS = ("【数据更新】", "【小泰提醒】", "变化", "新增", "更新")
_ROUTINE_MARKERS = ("【巡检】", "状态与上次一致", "一切平稳")


def _state_path() -> str:
    return os.path.join(global_path_manager.get_config_path(), _HINT_STATE_FILE)


def _default_state() -> dict[str, Any]:
    return {
        "hover_hint_views": 0,
        "chat_open_count": 0,
        "speech_kind_counts": {},
    }


def _load_state() -> dict[str, Any]:
    path = _state_path()
    if not os.path.exists(path):
        return _default_state()
    try:
        with open(path, "r", encoding="utf-8") as file:
            data = json.load(file)
    except (OSError, json.JSONDecodeError):
        return _default_state()
    if not isinstance(data, dict):
        return _default_state()
    merged = _default_state()
    merged.update(data)
    counts = merged.get("speech_kind_counts")
    if not isinstance(counts, dict):
        merged["speech_kind_counts"] = {}
    return merged


def _save_state(state: dict[str, Any]) -> None:
    path = _state_path()
    try:
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "w", encoding="utf-8") as file:
            json.dump(state, file, ensure_ascii=False, indent=2)
    except OSError:
        pass


def _kind_count(state: dict[str, Any], kind: str) -> int:
    counts = state.get("speech_kind_counts")
    if not isinstance(counts, dict):
        return 0
    try:
        return max(0, int(counts.get(kind, 0) or 0))
    except (TypeError, ValueError):
        return 0


def _bump_kind_count(state: dict[str, Any], kind: str) -> None:
    counts = state.setdefault("speech_kind_counts", {})
    if not isinstance(counts, dict):
        counts = {}
        state["speech_kind_counts"] = counts
    current = _kind_count(state, kind)
    counts[kind] = min(_MAX_KIND_COUNT, current + 1)


def reading_units(text: str) -> float:
    """估算阅读单位：汉字≈1，拉丁≈0.35，换行附加停顿。"""
    units = 0.0
    line_count = 1
    for ch in str(text or ""):
        if ch in "\r\n":
            line_count += 1
            continue
        if "\u4e00" <= ch <= "\u9fff":
            units += 1.0
        elif ch.isspace():
            units += 0.08
        elif ch.isalnum():
            units += 0.34
        else:
            units += 0.48
    units += max(0, line_count - 1) * _LINE_BREAK_UNITS
    return max(1.0, units)


def estimate_reading_duration_ms(text: str, *, font_point_size: int = 10) -> int:
    scale = 10.0 / max(8.0, float(font_point_size))
    units = reading_units(text)
    return int(units * _MS_PER_READ_UNIT * scale + _PERCEIVE_LATENCY_MS)


def familiarity_factor(
    importance: BubbleImportance,
    *,
    hover_views: int | None = None,
) -> float:
    """熟悉度系数：同类提示看得越多，展示越短（下限约 0.48）。"""
    if importance is BubbleImportance.INSTRUCTIONAL:
        views = hover_views if hover_views is not None else _load_state().get("hover_hint_views", 0)
        try:
            views = max(0, int(views))
        except (TypeError, ValueError):
            views = 0
        return max(0.48, 1.0 - views * 0.1)

    state = _load_state()
    seen = _kind_count(state, importance.value)
    if seen <= 0:
        return 1.0
    return max(0.48, 1.0 - seen * 0.11)


def should_show_hover_hint() -> bool:
    state = _load_state()
    try:
        views = max(0, int(state.get("hover_hint_views", 0) or 0))
        chats = max(0, int(state.get("chat_open_count", 0) or 0))
    except (TypeError, ValueError):
        views, chats = 0, 0
    if views >= _HOVER_SUPPRESS_VIEWS:
        return False
    if chats >= _HOVER_SUPPRESS_AFTER_CHAT and views >= _HOVER_EARLY_SUPPRESS_VIEWS:
        return False
    return True


def record_hover_hint_shown() -> None:
    state = _load_state()
    try:
        views = max(0, int(state.get("hover_hint_views", 0) or 0))
    except (TypeError, ValueError):
        views = 0
    state["hover_hint_views"] = views + 1
    _save_state(state)


def record_speech_shown(importance: BubbleImportance) -> None:
    state = _load_state()
    _bump_kind_count(state, importance.value)
    _save_state(state)


def record_xiaotai_chat_opened() -> None:
    state = _load_state()
    try:
        chats = max(0, int(state.get("chat_open_count", 0) or 0))
    except (TypeError, ValueError):
        chats = 0
    state["chat_open_count"] = chats + 1
    _save_state(state)


def classify_speech_importance(text: str) -> BubbleImportance:
    """根据话术内容推断重要性。"""
    body = str(text or "").strip()
    if not body:
        return BubbleImportance.INFORMATIONAL

    lower = body.lower()
    has_alert = any(marker in body for marker in _ALERT_MARKERS)
    if has_alert and (
        "本地库" in body
        or "未配" in body
        or "离线" in body
        or "断开" in body
        or "未同步" in body
    ):
        return BubbleImportance.ALERT

    if any(marker in body for marker in _ROUTINE_MARKERS):
        return BubbleImportance.ROUTINE

    if "【数据更新】" in body or "【小泰提醒】" in body or any(
        marker in body for marker in _NOTICE_MARKERS
    ):
        if has_alert:
            return BubbleImportance.NOTICE
        return BubbleImportance.NOTICE

    if has_alert:
        return BubbleImportance.NOTICE

    if "我是小泰" in body and len(body) <= 48:
        return BubbleImportance.ROUTINE

    if "我是小泰" in body or re.search(r"^(早上|上午|中午|下午|晚上|夜深)", body):
        return BubbleImportance.INFORMATIONAL

    line_count = body.count("\n") + 1
    if line_count >= 5 or len(body) > 220:
        return BubbleImportance.NOTICE

    if line_count >= 3 or len(body) > 120:
        return BubbleImportance.INFORMATIONAL

    return BubbleImportance.INFORMATIONAL


def compute_display_duration_ms(
    text: str,
    importance: BubbleImportance,
    *,
    font_point_size: int = 10,
    familiarity: float | None = None,
) -> int:
    """综合重要性、阅读时长与熟悉度，计算展示毫秒数。"""
    profile = _IMPORTANCE_PROFILE.get(importance.value, _IMPORTANCE_PROFILE["informational"])
    min_ms, base_ms, read_weight, max_ms = profile

    read_ms = estimate_reading_duration_ms(text, font_point_size=font_point_size)
    blended = int(base_ms * (1.0 - read_weight) + max(read_ms, min_ms) * read_weight)

    fam = familiarity if familiarity is not None else familiarity_factor(importance)
    fam = max(0.48, min(1.0, float(fam)))
    duration = int(blended * fam)

    floor_ms = int(min_ms * fam)
    duration = max(floor_ms, duration)
    return max(min_ms if fam >= 0.95 else int(min_ms * 0.72), min(duration, max_ms))


def compute_hover_duration_ms(
    text: str,
    *,
    font_point_size: int = 9,
) -> int:
    state = _load_state()
    try:
        views = max(0, int(state.get("hover_hint_views", 0) or 0))
    except (TypeError, ValueError):
        views = 0
    fam = familiarity_factor(BubbleImportance.INSTRUCTIONAL, hover_views=views)
    return compute_display_duration_ms(
        text,
        BubbleImportance.INSTRUCTIONAL,
        font_point_size=font_point_size,
        familiarity=fam,
    )


def compute_speech_duration_ms(
    text: str,
    importance: BubbleImportance | None = None,
    *,
    font_point_size: int = 10,
) -> int:
    kind = importance or classify_speech_importance(text)
    return compute_display_duration_ms(
        text,
        kind,
        font_point_size=font_point_size,
        familiarity=familiarity_factor(kind),
    )
