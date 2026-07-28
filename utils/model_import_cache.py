"""模型导入表单全局缓存：测点/事件/服务、所有页签共用。"""

from __future__ import annotations

from typing import Any, Dict, List

from utils.config_manager import global_config_manager

CONFIG_KEY = "model_import_cache"

FORM_FIELDS = (
    "environment_address",
    "model_uid",
    "spaceuid",
    "spacetype",
    "authorization",
)

_HISTORY_KEY = "environment_address_history"
_HISTORY_MAX = 8


def load() -> Dict[str, Any]:
    """加载全局导入表单缓存。"""
    try:
        data = global_config_manager.load_config(CONFIG_KEY) or {}
        return data if isinstance(data, dict) else {}
    except Exception:
        return {}


def _normalize_history(raw: Any, *, prefer: str = "") -> List[str]:
    items: List[str] = []
    if prefer:
        items.append(prefer)
    if isinstance(raw, list):
        for entry in raw:
            text = str(entry or "").strip()
            if text and text not in items:
                items.append(text)
    return items[:_HISTORY_MAX]


def save(form_values: Dict[str, Any] | None) -> bool:
    """保存表单非空字段，并维护环境地址历史。"""
    values = form_values or {}
    try:
        existing = load()
        next_cfg: Dict[str, Any] = {}

        for key in FORM_FIELDS:
            val = values.get(key)
            if val is None:
                continue
            text = str(val).strip()
            if text:
                next_cfg[key] = text

        # 保留未在本次提交中出现的旧字段（例如只改了部分输入）
        for key in FORM_FIELDS:
            if key not in next_cfg and existing.get(key) not in (None, ""):
                next_cfg[key] = existing[key]

        addr = str(next_cfg.get("environment_address") or "").strip()
        history = _normalize_history(existing.get(_HISTORY_KEY), prefer=addr)
        if history:
            next_cfg[_HISTORY_KEY] = history

        global_config_manager.invalidate_cache(CONFIG_KEY)
        return bool(global_config_manager.save_config(CONFIG_KEY, next_cfg))
    except Exception:
        return False


def environment_address_history(cache: Dict[str, Any] | None = None) -> List[str]:
    data = cache if isinstance(cache, dict) else load()
    return _normalize_history(data.get(_HISTORY_KEY), prefer=str(data.get("environment_address") or "").strip())
