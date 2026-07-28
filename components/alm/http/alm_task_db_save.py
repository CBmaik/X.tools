from __future__ import annotations

import hashlib
import json
import os
import re
import sqlite3
from datetime import datetime, time
from typing import Any

from .alm_filter_store import (
    MEMBER_KIND_KEY,
    MEMBER_KIND_MEMBER,
    STATUS_CATEGORY_ORDER,
    member_record_identity,
    normalize_member_record,
)
from .alm_response_parse import (
    build_alm_task_row_tail_from_snapshot,
    extract_task_snapshot_fields,
    pack_alm_task_row,
    task_priority_visual,
    task_sprint_fields,
)
from .alm_ui_constants import AlmTaskRow
from utils.path_manager import global_path_manager


from .alm_task_db_schema import (
    SNAPSHOT_STRUCTURED_COLUMN_DEFS,
    SNAPSHOT_STRUCTURED_FIELD_KEYS,
    _connect,
    _ensure_defect_snapshots_table,
    _ensure_work_item_snapshots_table,
    _table_exists,
)
from .alm_task_db_sql import _create_time_raw_for_task, get_alm_task_db_path

# 与 summarize_snapshot_field_coverage 中 checks 键一致，用于落库质量统计。
_SNAPSHOT_COVERAGE_KEYS: tuple[str, ...] = (
    "task_uuid",
    "task_name",
    "task_number",
    "assign_name",
    "status_category",
    "project_name",
    "priority_value",
    "sprint_name",
    "owner_name",
    "parent_uuid",
    "issue_type_uuid",
    "important_fields_json",
    "description_text",
)

# 业务上常为空：多数工作项无父项 / 无描述，不参与「缺失率>=50%」告警。
SNAPSHOT_COVERAGE_OPTIONAL_KEYS: frozenset[str] = frozenset(
    {
        "parent_uuid",
        "description_text",
    }
)


def _canonical_json(value: Any) -> str:
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"))

def _content_hash(value: Any) -> str:
    return hashlib.sha256(_canonical_json(value).encode("utf-8")).hexdigest()

def _status_name(value: Any) -> str:
    if isinstance(value, dict):
        name = str(value.get("name", "")).strip()
        return name if name else _canonical_json(value)
    return "" if value is None else str(value).strip()

def _assign_name(value: Any) -> str:
    if isinstance(value, dict):
        return str(value.get("name", "")).strip()
    return ""

def _backfill_structured_fields(
    conn: sqlite3.Connection,
    table: str,
    *,
    force: bool = False,
) -> None:
    if not _table_exists(conn, table):
        return

    if force:
        rows = conn.execute(f"SELECT id, raw_json FROM {table}").fetchall()
    else:
        missing_checks = " OR ".join(
            f"({column} IS NULL OR TRIM({column}) = '')"
            for column in SNAPSHOT_STRUCTURED_FIELD_KEYS
        )
        rows = conn.execute(
            f"SELECT id, raw_json FROM {table} WHERE {missing_checks}",
        ).fetchall()

    set_clause = ", ".join(f"{column} = ?" for column in SNAPSHOT_STRUCTURED_FIELD_KEYS)
    for row_id, raw_json in rows:
        try:
            task = json.loads(raw_json)
        except (TypeError, json.JSONDecodeError):
            continue
        if not isinstance(task, dict):
            continue
        values = extract_task_snapshot_fields(task)
        conn.execute(
            f"UPDATE {table} SET {set_clause} WHERE id = ?",
            tuple(values.get(column, "") for column in SNAPSHOT_STRUCTURED_FIELD_KEYS)
            + (row_id,),
        )

def _snapshot_row_field_map(task: dict[str, Any]) -> dict[str, str]:
    fields = extract_task_snapshot_fields(task)
    fields["assign_name"] = _assign_name(task.get("assign"))
    fields["task_name"] = str(task.get("name", "")).strip()
    fields["create_time_raw"] = _create_time_raw_for_task(task)
    fields["status_name"] = _status_name(task.get("status"))
    return fields

def _upsert_snapshot_row(
    conn: sqlite3.Connection,
    table: str,
    task: dict[str, Any],
    *,
    fetched_at: str,
    defect: bool,
    existing_hash: str | None = None,
    hash_lookup: bool = True,
) -> str:
    """按 task_uuid 写入或覆盖；返回 inserted / updated / skipped。"""
    _ = defect  # 工作项与缺陷使用同一套结构化列
    task_uuid = str(task.get("uuid", "")).strip()
    if not task_uuid:
        return "skipped"

    digest = _content_hash(task)
    if not hash_lookup:
        if existing_hash == digest:
            return "skipped"
        existed = existing_hash is not None
    else:
        existing = conn.execute(
            f"SELECT content_hash FROM {table} WHERE task_uuid = ? LIMIT 1",
            (task_uuid,),
        ).fetchone()
        if existing is not None and str(existing[0] or "") == digest:
            return "skipped"
        existed = existing is not None

    field_map = _snapshot_row_field_map(task)
    structured_columns = list(SNAPSHOT_STRUCTURED_COLUMN_DEFS.keys())
    values: list[Any] = [
        task_uuid,
        str(task.get("key", "")).strip(),
        digest,
        *[field_map.get(column, "") for column in structured_columns],
        _canonical_json(task),
        fetched_at,
    ]
    column_list = (
        ["task_uuid", "task_key", "content_hash"]
        + structured_columns
        + ["raw_json", "fetched_at"]
    )
    placeholders = ", ".join("?" * len(column_list))
    update_assignments = ", ".join(
        f"{column} = excluded.{column}"
        for column in column_list
        if column != "task_uuid"
    )
    conn.execute(
        f"""
        INSERT INTO {table} ({", ".join(column_list)})
        VALUES ({placeholders})
        ON CONFLICT(task_uuid) DO UPDATE SET
            {update_assignments}
        """,
        values,
    )

    return "updated" if existed else "inserted"

def _load_existing_content_hashes(
    conn: sqlite3.Connection,
    table: str,
    task_uuids: list[str],
    *,
    chunk_size: int = 400,
) -> dict[str, str | None]:
    """批量读取已有 content_hash；未出现的 uuid 映射为 None。"""
    unique = [uuid for uuid in dict.fromkeys(task_uuids) if uuid]
    if not unique:
        return {}

    found: dict[str, str | None] = {uuid: None for uuid in unique}
    for start in range(0, len(unique), chunk_size):
        chunk = unique[start : start + chunk_size]
        placeholders = ", ".join("?" * len(chunk))
        rows = conn.execute(
            f"SELECT task_uuid, content_hash FROM {table} WHERE task_uuid IN ({placeholders})",
            chunk,
        ).fetchall()
        for row in rows:
            found[str(row[0])] = str(row[1] or "")
    return found

def summarize_snapshot_field_coverage(
    tasks: list[dict[str, Any]],
    *,
    defect: bool,
) -> dict[str, Any]:
    """统计本批 API 任务在结构化提取后的字段完整度，供持久化日志与 AI 数据质量核对。"""
    total = len(tasks)
    if total <= 0:
        return {"total": 0, "missing": {}, "missing_rate": {}}

    missing: dict[str, int] = {key: 0 for key in _SNAPSHOT_COVERAGE_KEYS}
    for task in tasks:
        if not isinstance(task, dict):
            for key in _SNAPSHOT_COVERAGE_KEYS:
                missing[key] += 1
            continue
        field_map = _snapshot_row_field_map(task)
        checks = {
            "task_uuid": str(task.get("uuid", "")).strip(),
            "task_name": field_map.get("task_name", ""),
            "task_number": field_map.get("task_number", ""),
            "assign_name": field_map.get("assign_name", ""),
            "status_category": field_map.get("status_category", ""),
            "project_name": field_map.get("project_name", ""),
            "priority_value": field_map.get("priority_value", ""),
            "sprint_name": field_map.get("sprint_name", ""),
            "owner_name": field_map.get("owner_name", ""),
            "parent_uuid": field_map.get("parent_uuid", ""),
            "issue_type_uuid": field_map.get("issue_type_uuid", ""),
            "important_fields_json": field_map.get("important_fields_json", ""),
        }
        for key, value in checks.items():
            if not str(value or "").strip():
                missing[key] += 1

    missing_rate = {
        key: round(missing[key] / total, 3) for key in _SNAPSHOT_COVERAGE_KEYS
    }
    return {"total": total, "missing": missing, "missing_rate": missing_rate}

def _save_snapshot_tasks(
    tasks: list[dict[str, Any]],
    *,
    table: str,
    defect: bool,
) -> dict[str, int | str]:
    if not tasks:
        with _connect() as conn:
            conn.commit()
        return {
            "inserted": 0,
            "updated": 0,
            "skipped": 0,
            "db_path": get_alm_task_db_path(),
            "field_coverage": summarize_snapshot_field_coverage(tasks, defect=defect),
        }

    fetched_at = datetime.now().isoformat(timespec="seconds")
    inserted = 0
    updated = 0
    skipped = 0

    with _connect() as conn:
        task_uuids = [str(task.get("uuid", "")).strip() for task in tasks if isinstance(task, dict)]
        existing_hashes = _load_existing_content_hashes(conn, table, task_uuids)
        for task in tasks:
            if not isinstance(task, dict):
                skipped += 1
                continue
            task_uuid = str(task.get("uuid", "")).strip()
            prior_hash = existing_hashes.get(task_uuid) if task_uuid else None
            outcome = _upsert_snapshot_row(
                conn,
                table,
                task,
                fetched_at=fetched_at,
                defect=defect,
                existing_hash=prior_hash,
                hash_lookup=False,
            )
            if outcome == "inserted":
                inserted += 1
            elif outcome == "updated":
                updated += 1
            else:
                skipped += 1
        conn.commit()

    coverage = summarize_snapshot_field_coverage(tasks, defect=defect)
    return {
        "inserted": inserted,
        "updated": updated,
        "skipped": skipped,
        "db_path": get_alm_task_db_path(),
        "field_coverage": coverage,
    }

def save_alm_task_snapshots(tasks: list[dict[str, Any]]) -> dict[str, int | str]:
    return _save_snapshot_tasks(tasks, table="alm_task_snapshots", defect=False)

def save_alm_defect_snapshots(tasks: list[dict[str, Any]]) -> dict[str, int | str]:
    return _save_snapshot_tasks(tasks, table="alm_defect_snapshots", defect=True)


# Full-sync 前清空的本地快照表（子表优先，避免残留关联数据）。
_ALM_SYNC_CLEAR_TABLES: tuple[str, ...] = (
    "alm_test_plan_case_step_snapshots",
    "alm_test_plan_case_snapshots",
    "alm_test_plan_snapshots",
    "alm_test_case_snapshots",
    "alm_defect_snapshots",
    "alm_task_snapshots",
)


def clear_alm_synced_snapshot_data() -> dict[str, int]:
    """清空本地 ALM 同步快照表，供全量同步前重建数据。"""
    deleted: dict[str, int] = {}
    with _connect() as conn:
        for table in _ALM_SYNC_CLEAR_TABLES:
            if not _table_exists(conn, table):
                deleted[table] = 0
                continue
            before = int(conn.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0] or 0)
            conn.execute(f"DELETE FROM {table}")
            deleted[table] = before
        conn.commit()
    return deleted


def patch_work_item_snapshot_assignee(
    task_uuid: str,
    *,
    assign_key: str,
    assign_uuid: str,
    assign_name: str,
) -> bool:
    token = str(task_uuid or "").strip()
    if not token:
        return False
    with _connect() as conn:
        cursor = conn.execute(
            """
            UPDATE alm_task_snapshots
            SET assign_key = ?, assign_uuid = ?, assign_name = ?
            WHERE task_uuid = ?
            """,
            (
                str(assign_key or "").strip(),
                str(assign_uuid or "").strip(),
                str(assign_name or "").strip(),
                token,
            ),
        )
        conn.commit()
        return cursor.rowcount > 0
