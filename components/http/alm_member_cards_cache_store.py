"""左侧成员卡片数量快照：跨启动复用，避免每次冷启动全库 GROUP BY。"""
from __future__ import annotations

import json
import os
from datetime import datetime
from typing import Any

from utils.path_manager import global_path_manager

ALM_MEMBER_CARDS_CACHE_FILE = "alm_member_cards_cache.json"
_CACHE_DB_MTIME_KEY = "db_mtime"
_CACHE_FILTER_SIGNATURE_KEY = "filter_signature"
_CACHE_MEMBERS_KEY = "members"
_CACHE_UPDATED_AT_KEY = "updated_at"


def get_alm_member_cards_cache_path() -> str:
    return os.path.join(global_path_manager.get_config_path(), ALM_MEMBER_CARDS_CACHE_FILE)


def alm_task_db_mtime() -> float:
    from components.http.alm_task_store import get_alm_task_db_path

    try:
        return os.path.getmtime(get_alm_task_db_path())
    except OSError:
        return 0.0


def _read_json(path: str) -> dict[str, Any]:
    if not os.path.isfile(path):
        return {}
    try:
        with open(path, encoding="utf-8") as handle:
            payload = json.load(handle)
        return payload if isinstance(payload, dict) else {}
    except (OSError, json.JSONDecodeError, TypeError):
        return {}


def _write_json(path: str, payload: dict[str, Any]) -> None:
    directory = os.path.dirname(path)
    if directory:
        os.makedirs(directory, exist_ok=True)
    with open(path, "w", encoding="utf-8") as handle:
        json.dump(payload, handle, ensure_ascii=False, indent=2)


def _normalize_filter_signature(filter_signature: tuple) -> list[Any]:
    return list(filter_signature)


def load_alm_member_cards_disk_cache(
    filter_signature: tuple,
    *,
    db_mtime: float | None = None,
) -> list[dict[str, Any]] | None:
    """filter_signature 与 db 文件 mtime 均匹配时返回上次持久化的成员卡片列表。"""
    if db_mtime is None:
        db_mtime = alm_task_db_mtime()
    if db_mtime <= 0:
        return None

    payload = _read_json(get_alm_member_cards_cache_path())
    if not payload:
        return None
    if float(payload.get(_CACHE_DB_MTIME_KEY, 0) or 0) != float(db_mtime):
        return None
    if payload.get(_CACHE_FILTER_SIGNATURE_KEY) != _normalize_filter_signature(filter_signature):
        return None

    raw_members = payload.get(_CACHE_MEMBERS_KEY, [])
    if not isinstance(raw_members, list) or not raw_members:
        return None

    members: list[dict[str, Any]] = []
    for item in raw_members:
        if isinstance(item, dict) and str(item.get("name", "")).strip():
            members.append(dict(item))
    return members or None


def save_alm_member_cards_disk_cache(
    members: list[dict[str, Any]],
    *,
    filter_signature: tuple,
    db_mtime: float | None = None,
) -> None:
    if not members:
        return
    if db_mtime is None:
        db_mtime = alm_task_db_mtime()
    if db_mtime <= 0:
        return

    serializable: list[dict[str, Any]] = []
    for record in members:
        serializable.append(
            {
                "name": str(record.get("name", "")).strip(),
                "key": str(record.get("key", "")).strip(),
                "uuid": str(record.get("uuid", "")).strip(),
                "kind": str(record.get("kind", "")).strip(),
                "task_count": int(record.get("task_count", 0) or 0),
                "defect_count": int(record.get("defect_count", 0) or 0),
                "test_case_count": int(record.get("test_case_count", 0) or 0),
            }
        )

    _write_json(
        get_alm_member_cards_cache_path(),
        {
            _CACHE_DB_MTIME_KEY: db_mtime,
            _CACHE_FILTER_SIGNATURE_KEY: _normalize_filter_signature(filter_signature),
            _CACHE_MEMBERS_KEY: serializable,
            _CACHE_UPDATED_AT_KEY: datetime.now().isoformat(timespec="seconds"),
        },
    )
