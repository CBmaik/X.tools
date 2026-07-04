"""MQTT 轻量概览（只读主窗口内存态，带 TTL 缓存）。"""

from __future__ import annotations

import time
from typing import Any

from components.http.alm_filter_store import STATUS_DONE, STATUS_IN_PROGRESS, STATUS_TO_DO

_DB_OVERVIEW_CACHE: dict[str, Any] | None = None
_DB_OVERVIEW_CACHE_AT: float = 0.0
_DB_OVERVIEW_CACHE_TTL_SEC = 45.0

_EMPTY_STATUS = {
    STATUS_TO_DO: 0,
    STATUS_IN_PROGRESS: 0,
    STATUS_DONE: 0,
}


def invalidate_db_overview_cache() -> None:
    global _DB_OVERVIEW_CACHE, _DB_OVERVIEW_CACHE_AT
    _DB_OVERVIEW_CACHE = None
    _DB_OVERVIEW_CACHE_AT = 0.0


def invalidate_analysis_context_cache() -> None:
    pass


def _build_mqtt_overview() -> dict[str, Any]:
    from utils.observability import get_registered_main_window

    host = get_registered_main_window()
    tab_count = 0
    tab_title = ""
    mqtt_status = "未知"
    if host is not None:
        from components.ai.alm_ui_context import resolve_alm_query_scope

        scope = resolve_alm_query_scope(host)
        tab_count = int(scope.get("tab_count") or 0)
        tab_title = str(scope.get("tab_label") or "")
        mqtt_status = str(scope.get("mqtt_status") or "未知")

    return {
        "ok": True,
        "mqtt_mode": True,
        "tab_count": tab_count,
        "tab_title": tab_title,
        "mqtt_status": mqtt_status,
        "work_item_total": tab_count,
        "defect_total": 0,
        "work_status": dict(_EMPTY_STATUS),
        "defect_status": dict(_EMPTY_STATUS),
        "work_sync_at": "",
        "defect_sync_at": "",
    }


def get_db_overview(*, force_refresh: bool = False) -> dict[str, Any]:
    global _DB_OVERVIEW_CACHE, _DB_OVERVIEW_CACHE_AT
    now = time.monotonic()
    if (
        not force_refresh
        and _DB_OVERVIEW_CACHE is not None
        and now - _DB_OVERVIEW_CACHE_AT < _DB_OVERVIEW_CACHE_TTL_SEC
    ):
        return dict(_DB_OVERVIEW_CACHE)
    payload = _build_mqtt_overview()
    _DB_OVERVIEW_CACHE = payload
    _DB_OVERVIEW_CACHE_AT = now
    return dict(payload)


def is_alm_db_available() -> tuple[bool, str]:
    """检查是否可以进行数据查询（MQTT模式下始终返回成功）"""
    return True, "MQTT 助手模式已就绪，可查询设备数据。"


def check_alm_db_has_records() -> tuple[bool, str]:
    """检查是否有设备数据"""
    from utils.observability import get_registered_main_window
    
    host = get_registered_main_window()
    if host is not None:
        tab_manager = getattr(host, "mqtt_tab_manager", None)
        if tab_manager:
            tab_count = len(tab_manager.tab_labels)
            if tab_count > 0:
                return True, f"当前有 {tab_count} 个页签"
    return True, "MQTT 助手模式，可直接操作设备数据"


def format_sync_status_brief() -> str:
    overview = get_db_overview()
    parts = [f"MQTT 页签 {overview.get('tab_count', 0)} 个"]
    title = str(overview.get("tab_title") or "").strip()
    if title:
        parts.append(f"当前「{title}」")
    status = str(overview.get("mqtt_status") or "").strip()
    if status:
        parts.append(status)
    return " · ".join(parts)


def aggregate_by_assignee(dataset: str, *, top_n: int = 5) -> dict[str, Any]:
    return {"top_assignees": []}
