from __future__ import annotations

import json
import os
from datetime import datetime
from typing import Any

from components.common.alm_table_column_defs import (
    COLUMN_KEY_DEADLINE,
    COLUMN_KEY_PRIMARY,
    TABLE_KEY_TEST_CASES,
    TABLE_KEY_TEST_PLAN_DETAIL,
    default_column_order_for_table,
    default_hidden_keys_for_table,
    default_widths_by_key_for_table,
    normalize_column_order,
    normalize_hidden_keys,
)
from utils.path_manager import global_path_manager


ALM_TABLE_LAYOUT_FILE = "alm_table_layout.json"
ALM_TABLE_COLUMNS_KEY = "table_columns"
ALM_TABLE_LAYOUT_UPDATED_AT_KEY = "updated_at"


def get_alm_table_layout_path() -> str:
    return os.path.join(global_path_manager.get_config_path(), ALM_TABLE_LAYOUT_FILE)


def _read_json(path: str) -> dict[str, Any]:
    if not os.path.exists(path):
        return {}

    try:
        with open(path, "r", encoding="utf-8") as file:
            data = json.load(file)
    except (OSError, json.JSONDecodeError):
        return {}

    return data if isinstance(data, dict) else {}


def _write_json(path: str, payload: dict[str, Any]) -> None:
    os.makedirs(os.path.dirname(path), exist_ok=True)
    temp_path = f"{path}.tmp"
    with open(temp_path, "w", encoding="utf-8") as file:
        json.dump(payload, file, ensure_ascii=False, indent=2)
        file.write("\n")
    os.replace(temp_path, path)


def _normalize_widths_by_key(raw: Any) -> dict[str, int]:
    if not isinstance(raw, dict):
        return {}
    widths: dict[str, int] = {}
    for key, value in raw.items():
        token = str(key).strip()
        if not token:
            continue
        if isinstance(value, bool):
            continue
        if isinstance(value, int) and value > 0:
            widths[token] = value
        elif isinstance(value, float) and value.is_integer() and value > 0:
            widths[token] = int(value)
        elif isinstance(value, str) and value.strip().isdigit():
            widths[token] = int(value.strip())
    return widths


def _resolve_widths_by_key(table_key: str, saved: dict[str, int]) -> dict[str, int]:
    defaults = default_widths_by_key_for_table(table_key)
    if not defaults:
        return saved
    if (
        table_key == TABLE_KEY_TEST_PLAN_DETAIL
        and saved
        and all(width == 100 for width in saved.values())
    ):
        return dict(defaults)
    merged = dict(defaults)
    merged.update(saved)
    if (
        table_key == TABLE_KEY_TEST_PLAN_DETAIL
        and saved.get(COLUMN_KEY_PRIMARY) == 100
    ):
        merged[COLUMN_KEY_PRIMARY] = defaults[COLUMN_KEY_PRIMARY]
    if table_key == TABLE_KEY_TEST_CASES:
        deadline_default = defaults.get(COLUMN_KEY_DEADLINE)
        saved_deadline = saved.get(COLUMN_KEY_DEADLINE)
        if (
            deadline_default is not None
            and isinstance(saved_deadline, int)
            and saved_deadline > deadline_default + 80
        ):
            merged[COLUMN_KEY_DEADLINE] = deadline_default
    return merged


def load_alm_table_column_layout(table_key: str) -> dict[str, Any]:
    data = _read_json(get_alm_table_layout_path())
    tables = data.get(ALM_TABLE_COLUMNS_KEY, {})
    entry = tables.get(table_key, {}) if isinstance(tables, dict) else {}
    if not isinstance(entry, dict):
        entry = {}

    order = normalize_column_order(
        entry.get("order") if isinstance(entry.get("order"), list) else list(default_column_order_for_table(table_key)),
        table_key=table_key,
    )
    hidden = (
        normalize_hidden_keys(entry.get("hidden"))
        if isinstance(entry.get("hidden"), list)
        else default_hidden_keys_for_table(table_key)
    )
    widths_by_key = _resolve_widths_by_key(
        table_key,
        _normalize_widths_by_key(entry.get("widths_by_key")),
    )
    return {
        "order": order,
        "hidden": hidden,
        "widths_by_key": widths_by_key,
    }


def save_alm_table_column_layout(
    table_key: str,
    *,
    order: list[str],
    hidden: set[str] | list[str],
    widths_by_key: dict[str, int] | None = None,
) -> None:
    path = get_alm_table_layout_path()
    data = _read_json(path)
    tables = data.get(ALM_TABLE_COLUMNS_KEY, {})
    if not isinstance(tables, dict):
        tables = {}

    entry: dict[str, Any] = {
        "order": normalize_column_order(order, table_key=table_key),
        "hidden": sorted(normalize_hidden_keys(hidden)),
    }
    if widths_by_key is not None:
        entry["widths_by_key"] = _normalize_widths_by_key(widths_by_key)

    tables[table_key] = entry
    data[ALM_TABLE_COLUMNS_KEY] = tables
    data[ALM_TABLE_LAYOUT_UPDATED_AT_KEY] = datetime.now().isoformat(timespec="seconds")
    _write_json(path, data)
