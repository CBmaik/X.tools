"""侧栏功能码解锁持久化。"""

from __future__ import annotations

import json
import os
from typing import Any

from utils.path_manager import global_path_manager

_PREFS_FILE = "feature_unlocks.json"

ALWAYS_VISIBLE = ("mqtt", "test_mgmt")
GATED_TABS = ("alm", "perf", "bi")
TAB_FEATURE_CODES: dict[str, str] = {
    "alm": "xtools",
    "perf": "ymxn",
    "bi": "xtools",
}

_TAB_LABELS = {
    "alm": "ALM",
    "perf": "页面性能",
    "bi": "BI",
    "test_mgmt": "测试管理",
}


def _prefs_path() -> str:
    return os.path.join(global_path_manager.get_config_path(), _PREFS_FILE)


def _normalize_code(code: str) -> str:
    return str(code or "").strip().lower()


def load_unlocked_tabs() -> set[str]:
    path = _prefs_path()
    if not os.path.exists(path):
        return set()
    try:
        with open(path, "r", encoding="utf-8") as file:
            data = json.load(file)
    except (OSError, json.JSONDecodeError):
        return set()
    if not isinstance(data, dict):
        return set()
    raw = data.get("unlocked_tabs", [])
    if not isinstance(raw, list):
        return set()
    return {str(item).strip() for item in raw if str(item).strip() in GATED_TABS}


def _save_unlocked_tabs(tabs: set[str]) -> None:
    payload: dict[str, Any] = {
        "unlocked_tabs": sorted(t for t in tabs if t in GATED_TABS),
    }
    path = _prefs_path()
    try:
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "w", encoding="utf-8") as file:
            json.dump(payload, file, ensure_ascii=False, indent=2)
    except OSError:
        pass


def is_tab_unlocked(tab_id: str) -> bool:
    key = str(tab_id or "").strip()
    if key in ALWAYS_VISIBLE:
        return True
    if key not in GATED_TABS:
        return False
    return key in load_unlocked_tabs()


def unlock_by_feature_code(code: str) -> list[str]:
    """匹配功能码并持久化解锁。返回本次新解锁的 tab id 列表；无效码返回 []。"""
    normalized = _normalize_code(code)
    if not normalized:
        return []
    matched = [
        tab_id
        for tab_id, expected in TAB_FEATURE_CODES.items()
        if _normalize_code(expected) == normalized
    ]
    if not matched:
        return []
    current = load_unlocked_tabs()
    current.update(matched)
    _save_unlocked_tabs(current)
    return list(matched)


def format_unlocked_tab_labels(tab_ids: list[str]) -> str:
    labels = [_TAB_LABELS.get(t, t) for t in tab_ids]
    return " / ".join(labels)
