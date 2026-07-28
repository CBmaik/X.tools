from __future__ import annotations

import hashlib
import json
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
from .alm_task_db_schema import get_alm_task_db_path

# 与 extract_task_snapshot_fields 键名一致；通过 ALTER 增量迁移，raw_json 仍保留完整响应。
SNAPSHOT_STRUCTURED_COLUMN_DEFS: dict[str, str] = {
    "assign_uuid": "TEXT",
    "assign_key": "TEXT",
    "assign_name": "TEXT",
    "task_name": "TEXT",
    "create_time_raw": "TEXT",
    "deadline": "TEXT",
    "server_update_stamp": "TEXT",
    "task_number": "TEXT",
    "status_uuid": "TEXT",
    "status_name": "TEXT",
    "status_category": "TEXT",
    "project_uuid": "TEXT",
    "project_name": "TEXT",
    "project_key": "TEXT",
    "owner_uuid": "TEXT",
    "owner_key": "TEXT",
    "owner_name": "TEXT",
    "priority_uuid": "TEXT",
    "priority_value": "TEXT",
    "priority_bg_color": "TEXT",
    "priority_color": "TEXT",
    "priority_position": "TEXT",
    "sprint_uuid": "TEXT",
    "sprint_name": "TEXT",
    "sprint_key": "TEXT",
    "issue_type_uuid": "TEXT",
    "issue_type_scope_uuid": "TEXT",
    "issue_type_manhour_mode": "TEXT",
    "sub_issue_type_uuid": "TEXT",
    "sub_issue_type_manhour_mode": "TEXT",
    "parent_uuid": "TEXT",
    "path": "TEXT",
    "position": "TEXT",
    "estimated_hours": "TEXT",
    "remaining_manhour": "TEXT",
    "total_estimated_hours": "TEXT",
    "total_manhour": "TEXT",
    "total_remaining_hours": "TEXT",
    "sub_task_count": "TEXT",
    "sub_task_done_count": "TEXT",
    "important_fields_json": "TEXT",
    "description_text": "TEXT",
    "rdm_project_number": "TEXT",
    "completed_item_appear_time_raw": "TEXT",
    "defect_software_type_value": "TEXT",
    "defect_software_type_bg_color": "TEXT",
    "defect_software_type_color": "TEXT",
    "defect_level_value": "TEXT",
    "defect_level_bg_color": "TEXT",
    "defect_level_color": "TEXT",
    "defect_quality_value": "TEXT",
    "defect_quality_bg_color": "TEXT",
    "defect_quality_color": "TEXT",
    "defect_pending_regression_time_raw": "TEXT",
    "defect_regression_fail_stay_count": "TEXT",
    "defect_software_problem_category_value": "TEXT",
    "defect_software_problem_category_bg_color": "TEXT",
    "defect_software_problem_category_color": "TEXT",
    "defect_stage_value": "TEXT",
    "defect_stage_bg_color": "TEXT",
    "defect_stage_color": "TEXT",
}

SNAPSHOT_STRUCTURED_FIELD_KEYS: tuple[str, ...] = tuple(
    key
    for key in SNAPSHOT_STRUCTURED_COLUMN_DEFS
    if key not in {"assign_name", "task_name", "create_time_raw", "status_name"}
)


def _member_record_from_owner_fields(owner_uuid: str, owner_name: str) -> dict[str, str] | None:
    text = str(owner_name or "").strip()
    if not text:
        return None
    key_match = re.match(r"^(.+?)\((\d+)\)$", text)
    if key_match:
        record = {
            "name": key_match.group(1).strip(),
            "key": key_match.group(2).strip(),
            "uuid": str(owner_uuid or "").strip(),
            MEMBER_KIND_KEY: MEMBER_KIND_MEMBER,
        }
    else:
        record = {
            "name": text.split("(", 1)[0].strip() or text,
            "key": "",
            "uuid": str(owner_uuid or "").strip(),
            MEMBER_KIND_KEY: MEMBER_KIND_MEMBER,
        }
    return normalize_member_record(record)

def normalize_alm_time_raw(value: Any) -> str:
    """ALM 时间字段落库：空/None/无效值 → ''，否则统一为毫秒字符串。"""
    if value is None:
        return ""
    text = str(value).strip()
    if not text or text.lower() == "none":
        return ""
    normalized_ms = _normalize_create_time_to_ms(value)
    if normalized_ms is not None:
        return str(normalized_ms)
    return text if text.isdigit() else ""


def _normalize_create_time_to_ms(value: Any) -> int | None:
    """ALM createTime 多为微秒时间戳，统一为毫秒便于与筛选日期比较。"""
    text = str(value or "").strip()
    if not text.isdigit():
        return None
    try:
        number = int(text)
    except ValueError:
        return None
    if number <= 0:
        return None
    if number >= 100_000_000_000_000:
        return number // 1000
    return number

def _create_time_raw_for_task(task: dict[str, Any]) -> str:
    normalized_ms = _normalize_create_time_to_ms(task.get("createTime"))
    if normalized_ms is not None:
        return str(normalized_ms)
    return str(task.get("createTime", "")).strip()

def _create_time_ms_sql_expr(column: str = "create_time_raw") -> str:
    """将 create_time_raw 统一为毫秒：微秒/毫秒/秒（ALM 测试用例历史数据多为秒）。"""
    return f"""(
        CASE
            WHEN CAST(NULLIF(TRIM({column}), '') AS INTEGER) >= 100000000000000
            THEN CAST(NULLIF(TRIM({column}), '') AS INTEGER) / 1000
            WHEN CAST(NULLIF(TRIM({column}), '') AS INTEGER) < 1000000000000
            THEN CAST(NULLIF(TRIM({column}), '') AS INTEGER) * 1000
            ELSE CAST(NULLIF(TRIM({column}), '') AS INTEGER)
        END
    )"""

def _date_bound_ms(value: str, *, end: bool) -> int | None:
    text = str(value or "").strip()
    if not text:
        return None
    try:
        day = datetime.strptime(text, "%Y-%m-%d").date()
    except ValueError:
        return None
    if end:
        bound = datetime.combine(day, time(23, 59, 59, 999000))
    else:
        bound = datetime.combine(day, time.min)
    return int(bound.timestamp() * 1000)

def _latest_snapshot_row_clause(table: str, *, uuid_column: str = "task_uuid") -> str:
    """仅保留每个实体 uuid 最新一条（按 fetched_at、id 降序）。"""
    return f"""{table}.id IN (
        SELECT id FROM (
            SELECT id,
                ROW_NUMBER() OVER (
                    PARTITION BY {uuid_column}
                    ORDER BY fetched_at DESC, id DESC
                ) AS _rn
            FROM {table}
            WHERE TRIM(COALESCE({uuid_column}, '')) != ''
        ) WHERE _rn = 1
    )"""

def _defect_snapshot_filter_clause(
    *,
    owner_uuids: list[str] | None = None,
    owner_names: list[str] | None = None,
    status_categories: list[str] | None = None,
    create_time_start: str = "",
    create_time_end: str = "",
    keyword: str = "",
) -> tuple[str, list[Any]]:
    clauses = [
        _latest_snapshot_row_clause("alm_defect_snapshots"),
        "TRIM(COALESCE(owner_name, '')) != ''",
    ]
    params: list[Any] = []

    selected_statuses = [
        category
        for category in STATUS_CATEGORY_ORDER
        if category in {str(value).strip() for value in (status_categories or []) if str(value).strip()}
    ]
    if selected_statuses:
        placeholders = ", ".join("?" * len(selected_statuses))
        clauses.append(f"status_category IN ({placeholders})")
        params.extend(selected_statuses)

    create_time_ms = _create_time_ms_sql_expr()
    start_ms = _date_bound_ms(create_time_start, end=False)
    end_ms = _date_bound_ms(create_time_end, end=True)
    if start_ms is not None:
        clauses.append(f"({create_time_ms} >= ?)")
        params.append(start_ms)
    if end_ms is not None:
        clauses.append(f"({create_time_ms} <= ?)")
        params.append(end_ms)

    concrete_owners = [
        str(value).strip()
        for value in (owner_uuids or [])
        if str(value).strip() and not str(value).strip().startswith("$")
    ]
    if concrete_owners:
        placeholders = ", ".join("?" * len(concrete_owners))
        clauses.append(f"owner_uuid IN ({placeholders})")
        params.extend(concrete_owners)
    else:
        concrete_owner_names = [
            str(value).strip()
            for value in (owner_names or [])
            if str(value).strip()
        ]
        if concrete_owner_names:
            _append_person_name_filters(clauses, params, "owner_name", concrete_owner_names)

    _append_keyword_filters(
        clauses,
        params,
        keyword=keyword,
        columns=(
            "task_name",
            "task_number",
            "project_name",
            "sprint_name",
            "description_text",
        ),
    )

    return " AND ".join(clauses), params

def _member_record_from_assign_fields(assign_uuid: str, assign_name: str) -> dict[str, str] | None:
    text = str(assign_name or "").strip()
    if not text:
        return None
    key_match = re.match(r"^(.+?)\((\d+)\)$", text)
    if key_match:
        record = {
            "name": key_match.group(1).strip(),
            "key": key_match.group(2).strip(),
            "uuid": str(assign_uuid or "").strip(),
            MEMBER_KIND_KEY: MEMBER_KIND_MEMBER,
        }
    else:
        record = {
            "name": text.split("(", 1)[0].strip() or text,
            "key": "",
            "uuid": str(assign_uuid or "").strip(),
            MEMBER_KIND_KEY: MEMBER_KIND_MEMBER,
        }
    return normalize_member_record(record)

def _append_keyword_filters(
    clauses: list[str],
    params: list[Any],
    *,
    keyword: str,
    columns: tuple[str, ...],
) -> None:
    needle = str(keyword or "").strip()
    if not needle or not columns:
        return
    like = f"%{needle}%"
    parts = [f"TRIM(COALESCE({column}, '')) LIKE ?" for column in columns]
    clauses.append(f"({' OR '.join(parts)})")
    params.extend([like] * len(parts))


def _append_person_name_filters(
    clauses: list[str],
    params: list[Any],
    column: str,
    names: list[str],
) -> None:
    """按负责人/创建人姓名筛选；支持「罗丹煜」匹配库内「罗丹煜(工号)」。"""
    concrete_names = [str(value).strip() for value in names if str(value).strip()]
    if not concrete_names:
        return
    name_parts: list[str] = []
    for name in concrete_names:
        if "(" in name:
            name_parts.append(f"{column} = ?")
            params.append(name)
        else:
            name_parts.append(f"({column} LIKE ? OR {column} LIKE ? OR {column} = ?)")
            params.extend([f"%{name}%", f"{name}(%", name])
    clauses.append(f"({' OR '.join(name_parts)})")


def _work_item_snapshot_filter_clause(
    *,
    assign_uuids: list[str] | None = None,
    assign_names: list[str] | None = None,
    status_categories: list[str] | None = None,
    create_time_start: str = "",
    create_time_end: str = "",
    keyword: str = "",
) -> tuple[str, list[Any]]:
    clauses = [
        _latest_snapshot_row_clause("alm_task_snapshots"),
        "TRIM(COALESCE(assign_name, '')) != ''",
    ]
    params: list[Any] = []

    selected_statuses = [
        category
        for category in STATUS_CATEGORY_ORDER
        if category in {str(value).strip() for value in (status_categories or []) if str(value).strip()}
    ]
    if selected_statuses:
        placeholders = ", ".join("?" * len(selected_statuses))
        clauses.append(f"status_category IN ({placeholders})")
        params.extend(selected_statuses)

    create_time_ms = _create_time_ms_sql_expr()
    start_ms = _date_bound_ms(create_time_start, end=False)
    end_ms = _date_bound_ms(create_time_end, end=True)
    if start_ms is not None:
        clauses.append(f"({create_time_ms} >= ?)")
        params.append(start_ms)
    if end_ms is not None:
        clauses.append(f"({create_time_ms} <= ?)")
        params.append(end_ms)

    concrete_assignees = [
        str(value).strip()
        for value in (assign_uuids or [])
        if str(value).strip() and not str(value).strip().startswith("$")
    ]
    if concrete_assignees:
        placeholders = ", ".join("?" * len(concrete_assignees))
        clauses.append(f"assign_uuid IN ({placeholders})")
        params.extend(concrete_assignees)
    else:
        concrete_assign_names = [
            str(value).strip()
            for value in (assign_names or [])
            if str(value).strip()
        ]
        if concrete_assign_names:
            _append_person_name_filters(clauses, params, "assign_name", concrete_assign_names)

    _append_keyword_filters(
        clauses,
        params,
        keyword=keyword,
        columns=(
            "task_name",
            "task_number",
            "project_name",
            "sprint_name",
            "description_text",
        ),
    )

    return " AND ".join(clauses), params

def _priority_colors_from_task(task: dict[str, Any]) -> tuple[str, str, str]:
    value, bg, fg, _uuid = task_priority_visual(task)
    return value, bg, fg
