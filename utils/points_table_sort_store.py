"""测点/事件/服务表格列排序状态的持久化（按页签 + 文件名 + 数据类型区分）。"""

from __future__ import annotations

import hashlib
from typing import Any, Optional, Tuple

from components.table.sort_state_manager import SortStateManager

CONFIG_NAME = "points_table_sort_state"


def _entry_key(tab_title: str, file_name: str, kind: str) -> str:
    raw = f"{tab_title or ''}\0{file_name or ''}\0{kind}"
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()


def data_kind_for_table(table: Any) -> str:
    if getattr(table, "is_event_data", False):
        return "event"
    if getattr(table, "is_service_data", False):
        return "service"
    return "points"


def _sortable_columns_for_kind(kind: str) -> set:
    from components.table.points_table_sort_events import PointsTableSortEvents

    if kind == "event":
        return set(PointsTableSortEvents.SORTABLE_COLUMNS_EVENT)
    return set(PointsTableSortEvents.SORTABLE_COLUMNS_DEFAULT)


def load_persisted_sort(table: Any) -> Optional[Tuple[int, int]]:
    """读取已保存的排序列与方向；无效或缺失时返回 None。"""
    file_name = getattr(table, "file_name", None) or ""
    if not file_name:
        return None

    from utils.config_manager import global_config_manager

    cfg = global_config_manager.load_config(
        CONFIG_NAME, default_config={"version": 1, "entries": {}}
    )
    entries = cfg.get("entries") or {}
    if not isinstance(entries, dict):
        return None

    tab_title = getattr(table, "tab_title", None) or ""
    kind = data_kind_for_table(table)
    key = _entry_key(tab_title, file_name, kind)
    raw = entries.get(key)
    if not isinstance(raw, dict):
        return None

    try:
        column = int(raw["column"])
        order = int(raw["order"])
    except (KeyError, TypeError, ValueError):
        return None

    if column not in _sortable_columns_for_kind(kind):
        return None
    if order not in (SortStateManager.SORT_ASC, SortStateManager.SORT_DESC):
        return None

    return column, order


def save_persisted_sort(table: Any, column: int, order: int) -> None:
    """将当前表格的排序列与方向写入配置文件。"""
    file_name = getattr(table, "file_name", None) or ""
    if not file_name:
        return

    kind = data_kind_for_table(table)
    if column not in _sortable_columns_for_kind(kind):
        return
    if order not in (SortStateManager.SORT_ASC, SortStateManager.SORT_DESC):
        return

    from utils.config_manager import global_config_manager

    cfg = global_config_manager.load_config(
        CONFIG_NAME, default_config={"version": 1, "entries": {}}
    )
    if "entries" not in cfg or not isinstance(cfg["entries"], dict):
        cfg["entries"] = {}

    tab_title = getattr(table, "tab_title", None) or ""
    key = _entry_key(tab_title, file_name, kind)
    cfg["entries"][key] = {
        "column": column,
        "order": order,
        "tab_title": tab_title,
        "file_name": file_name,
        "kind": kind,
    }
    cfg["version"] = 1

    global_config_manager.save_config(CONFIG_NAME, cfg)
