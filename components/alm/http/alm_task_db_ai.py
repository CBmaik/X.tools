from __future__ import annotations

import hashlib
import json
import os
import re
import sqlite3
from datetime import datetime, time, timedelta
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


from .alm_task_db_schema import _connect, _table_exists
from .alm_filter_store import STATUS_DONE
from .alm_task_db_sql import (
    _create_time_ms_sql_expr,
    _date_bound_ms,
    _defect_snapshot_filter_clause,
    _latest_snapshot_row_clause,
    _work_item_snapshot_filter_clause,
    get_alm_task_db_path,
)

SNAPSHOT_AI_READ_COLUMNS: tuple[str, ...] = (
    "task_uuid",
    "task_key",
    "task_number",
    "task_name",
    "assign_name",
    "assign_uuid",
    "assign_key",
    "owner_name",
    "owner_uuid",
    "owner_key",
    "create_time_raw",
    "deadline",
    "server_update_stamp",
    "fetched_at",
    "status_name",
    "status_category",
    "status_uuid",
    "project_name",
    "project_uuid",
    "project_key",
    "sprint_name",
    "sprint_uuid",
    "sprint_key",
    "priority_value",
    "priority_uuid",
    "priority_position",
    "parent_uuid",
    "path",
    "position",
    "issue_type_uuid",
    "issue_type_scope_uuid",
    "issue_type_manhour_mode",
    "sub_issue_type_uuid",
    "sub_issue_type_manhour_mode",
    "estimated_hours",
    "remaining_manhour",
    "total_estimated_hours",
    "total_manhour",
    "total_remaining_hours",
    "sub_task_count",
    "sub_task_done_count",
    "important_fields_json",
    "description_text",
    "completed_item_appear_time_raw",
)

SNAPSHOT_COLUMN_HINTS_ZH: dict[str, str] = {
    "task_uuid": "任务唯一 ID",
    "task_key": "任务 key",
    "task_number": "编号",
    "task_name": "标题",
    "assign_name": "负责人姓名",
    "assign_uuid": "负责人 UUID",
    "owner_name": "创建人姓名",
    "owner_uuid": "创建人 UUID",
    "create_time_raw": "创建时间（原始时间戳）",
    "deadline": "截止时间（时间戳）",
    "server_update_stamp": "服务端更新时间戳",
    "description_text": "描述（纯文本）",
    "fetched_at": "本地同步时间",
    "status_name": "状态显示名",
    "status_category": "状态分类 to_do/in_progress/done",
    "project_name": "项目名称",
    "sprint_name": "迭代名称",
    "priority_value": "优先级",
    "parent_uuid": "父工作项 UUID",
    "path": "层级路径",
    "estimated_hours": "预估工时（微小时，100000=1h）",
    "remaining_manhour": "剩余工时",
    "total_manhour": "已登记总工时",
    "sub_task_count": "子任务总数",
    "sub_task_done_count": "已完成子任务数",
    "important_fields_json": "重要字段 JSON 列表",
    "completed_item_appear_time_raw": "已完成项出现时间（原始时间戳）",
}

_SEARCHABLE_SNAPSHOT_COLUMNS: tuple[str, ...] = tuple(
    column
    for column in (
        "task_name",
        "task_number",
        "task_key",
        "assign_name",
        "assign_key",
        "owner_name",
        "owner_key",
        "project_name",
        "project_key",
        "sprint_name",
        "sprint_key",
        "status_name",
        "priority_value",
        "parent_uuid",
        "path",
        "position",
        "important_fields_json",
        "description_text",
        "issue_type_uuid",
        "issue_type_scope_uuid",
    )
    if column in SNAPSHOT_AI_READ_COLUMNS
)


def _table_column_names(conn: sqlite3.Connection, table: str) -> set[str]:
    if not _table_exists(conn, table):
        return set()
    rows = conn.execute(f"PRAGMA table_info({table})").fetchall()
    return {str(row[1]) for row in rows}

def snapshot_select_columns_for_ai(conn: sqlite3.Connection, table: str) -> list[str]:
    existing = _table_column_names(conn, table)
    return [column for column in SNAPSHOT_AI_READ_COLUMNS if column in existing]

def describe_snapshot_schema_for_ai() -> str:
    """供 AI 工具说明可查询的结构化列（不含 raw_json 全文）。"""
    with _connect() as conn:
        work_cols = snapshot_select_columns_for_ai(conn, "alm_task_snapshots")
        defect_cols = snapshot_select_columns_for_ai(conn, "alm_defect_snapshots")
    columns = work_cols or list(SNAPSHOT_AI_READ_COLUMNS)
    hints = [
        f"{name}({SNAPSHOT_COLUMN_HINTS_ZH.get(name, name)})"
        for name in columns
    ]
    text = (
        "数据源：alm_task_snapshots（工作项）、alm_defect_snapshots（缺陷）；"
        "每个 task_uuid 仅保留 fetched_at 最新一条快照；不默认返回 raw_json。"
        f"可读列（{len(columns)}）：" + "；".join(hints[:18])
        + ("…" if len(hints) > 18 else "")
        + "。"
        "衍生字段：manhour_summary、sub_tasks、deadline（已格式化）、important_fields（解析 JSON）。"
        f"缺陷表可读列数：{len(defect_cols or columns)}。"
    )
    try:
        from components.ai.alm_test_plan_data_tools import describe_test_plan_schema_for_ai

        text += " " + describe_test_plan_schema_for_ai()
    except Exception:
        pass
    return text

def _append_snapshot_keyword_filter(
    clauses: list[str],
    params: list[Any],
    *,
    keyword: str,
    searchable_columns: tuple[str, ...] = _SEARCHABLE_SNAPSHOT_COLUMNS,
    search_fields: list[str] | None = None,
) -> None:
    needle = str(keyword or "").strip()
    if not needle:
        return
    columns = searchable_columns
    if search_fields:
        allowed = {str(item).strip() for item in search_fields if str(item).strip()}
        narrowed = tuple(column for column in searchable_columns if column in allowed)
        if narrowed:
            columns = narrowed
    like = f"%{needle}%"
    search_clause = " OR ".join(f"{column} LIKE ?" for column in columns)
    clauses.append(f"({search_clause})")
    params.extend([like] * len(columns))


def _deadline_ms_sql_expr(column: str = "deadline") -> str:
    return _create_time_ms_sql_expr(column)


def _append_snapshot_priority_filter(
    clauses: list[str],
    params: list[Any],
    *,
    priority_values: list[str] | None = None,
) -> None:
    values = [str(value).strip() for value in (priority_values or []) if str(value).strip()]
    if not values:
        return
    parts = [f"priority_value LIKE ?" for _ in values]
    clauses.append(f"({' OR '.join(parts)})")
    params.extend([f"%{value}%" for value in values])


def _append_snapshot_deadline_filter(
    clauses: list[str],
    params: list[Any],
    *,
    deadline_mode: str | None = None,
) -> None:
    mode = str(deadline_mode or "").strip()
    if not mode:
        return
    deadline_ms = _deadline_ms_sql_expr()
    if mode == "no_deadline":
        clauses.append("TRIM(COALESCE(deadline, '')) = ''")
        return
    if mode == "has_deadline":
        clauses.append("TRIM(COALESCE(deadline, '')) != ''")
        return
    now_ms = int(datetime.now().timestamp() * 1000)
    if mode == "overdue":
        clauses.append(
            f"(TRIM(COALESCE(deadline, '')) != '' "
            f"AND {deadline_ms} < ? "
            f"AND status_category != ?)"
        )
        params.extend([now_ms, STATUS_DONE])
        return
    if mode == "due_this_week":
        today = datetime.now().date()
        week_start = today - timedelta(days=today.weekday())
        week_end = week_start + timedelta(days=6)
        start_ms = _date_bound_ms(week_start.isoformat(), end=False)
        end_ms = _date_bound_ms(week_end.isoformat(), end=True)
        if start_ms is None or end_ms is None:
            return
        clauses.append(
            f"(TRIM(COALESCE(deadline, '')) != '' "
            f"AND {deadline_ms} >= ? AND {deadline_ms} <= ? "
            f"AND status_category != ?)"
        )
        params.extend([start_ms, end_ms, STATUS_DONE])


def _append_snapshot_name_filters(
    clauses: list[str],
    params: list[Any],
    *,
    project_names: list[str] | None = None,
    sprint_names: list[str] | None = None,
    project_match_fuzzy: bool = False,
    sprint_match_fuzzy: bool = False,
) -> None:
    projects = [str(value).strip() for value in (project_names or []) if str(value).strip()]
    if projects:
        if project_match_fuzzy and len(projects) == 1:
            clauses.append("project_name LIKE ?")
            params.append(f"%{projects[0]}%")
        else:
            placeholders = ", ".join("?" * len(projects))
            clauses.append(f"project_name IN ({placeholders})")
            params.extend(projects)
    sprints = [str(value).strip() for value in (sprint_names or []) if str(value).strip()]
    if sprints:
        if sprint_match_fuzzy and len(sprints) == 1:
            clauses.append("sprint_name LIKE ?")
            params.append(f"%{sprints[0]}%")
        else:
            placeholders = ", ".join("?" * len(sprints))
            clauses.append(f"sprint_name IN ({placeholders})")
            params.extend(sprints)

def count_latest_snapshots(
    table: str,
    where_clause: str,
    params: list[Any],
) -> int:
    with _connect() as conn:
        if not _table_exists(conn, table):
            return 0
        row = conn.execute(
            f"SELECT COUNT(*) AS c FROM {table} WHERE {where_clause}",
            params,
        ).fetchone()
        return int(row[0] if row else 0)

def fetch_latest_snapshots(
    table: str,
    where_clause: str,
    params: list[Any],
    *,
    limit: int = 20,
    offset: int = 0,
) -> list[dict[str, str]]:
    """按条件读取最新快照行的全部结构化字段。"""
    with _connect() as conn:
        if not _table_exists(conn, table):
            return []
        select_columns = snapshot_select_columns_for_ai(conn, table)
        if not select_columns:
            return []
        sql = f"""
            SELECT {", ".join(select_columns)}
            FROM {table}
            WHERE {where_clause}
            ORDER BY create_time_raw DESC, task_name COLLATE NOCASE ASC
            LIMIT ? OFFSET ?
        """
        query_params = list(params) + [max(1, int(limit)), max(0, int(offset))]
        rows: list[dict[str, str]] = []
        for record in conn.execute(sql, query_params).fetchall():
            rows.append(
                {
                    column: str(record[idx] or "").strip()
                    for idx, column in enumerate(select_columns)
                }
            )
        return rows

def build_work_item_snapshot_query(
    *,
    assign_uuids: list[str] | None = None,
    assign_names: list[str] | None = None,
    status_categories: list[str] | None = None,
    create_time_start: str = "",
    create_time_end: str = "",
    project_names: list[str] | None = None,
    sprint_names: list[str] | None = None,
    project_match_fuzzy: bool = False,
    sprint_match_fuzzy: bool = False,
    priority_values: list[str] | None = None,
    deadline_mode: str | None = None,
    keyword: str = "",
    search_fields: list[str] | None = None,
) -> tuple[str, list[Any]]:
    clauses, params = _work_item_snapshot_filter_clause(
        assign_uuids=assign_uuids,
        assign_names=assign_names,
        status_categories=status_categories,
        create_time_start=create_time_start,
        create_time_end=create_time_end,
    )
    clause_parts = [clauses]
    clause_params = list(params)
    _append_snapshot_name_filters(
        clause_parts,
        clause_params,
        project_names=project_names,
        sprint_names=sprint_names,
        project_match_fuzzy=project_match_fuzzy,
        sprint_match_fuzzy=sprint_match_fuzzy,
    )
    _append_snapshot_priority_filter(clause_parts, clause_params, priority_values=priority_values)
    _append_snapshot_deadline_filter(clause_parts, clause_params, deadline_mode=deadline_mode)
    _append_snapshot_keyword_filter(
        clause_parts,
        clause_params,
        keyword=keyword,
        search_fields=search_fields,
    )
    return " AND ".join(clause_parts), clause_params

def build_defect_snapshot_query(
    *,
    owner_uuids: list[str] | None = None,
    owner_names: list[str] | None = None,
    status_categories: list[str] | None = None,
    create_time_start: str = "",
    create_time_end: str = "",
    project_names: list[str] | None = None,
    sprint_names: list[str] | None = None,
    project_match_fuzzy: bool = False,
    sprint_match_fuzzy: bool = False,
    priority_values: list[str] | None = None,
    deadline_mode: str | None = None,
    keyword: str = "",
    search_fields: list[str] | None = None,
) -> tuple[str, list[Any]]:
    clauses, params = _defect_snapshot_filter_clause(
        owner_uuids=owner_uuids,
        owner_names=owner_names,
        status_categories=status_categories,
        create_time_start=create_time_start,
        create_time_end=create_time_end,
    )
    clause_parts = [clauses]
    clause_params = list(params)
    _append_snapshot_name_filters(
        clause_parts,
        clause_params,
        project_names=project_names,
        sprint_names=sprint_names,
        project_match_fuzzy=project_match_fuzzy,
        sprint_match_fuzzy=sprint_match_fuzzy,
    )
    _append_snapshot_priority_filter(clause_parts, clause_params, priority_values=priority_values)
    _append_snapshot_deadline_filter(clause_parts, clause_params, deadline_mode=deadline_mode)
    _append_snapshot_keyword_filter(
        clause_parts,
        clause_params,
        keyword=keyword,
        search_fields=search_fields,
    )
    return " AND ".join(clause_parts), clause_params

def search_snapshots_by_keyword(
    table: str,
    keyword: str,
    *,
    limit: int = 20,
    status_categories: list[str] | None = None,
) -> list[dict[str, str]]:
    """在快照表内按关键词检索（仅最新快照行）。"""
    needle = str(keyword or "").strip()
    if not needle:
        return []

    clauses = [_latest_snapshot_row_clause(table)]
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

    like = f"%{needle}%"
    search_clause = " OR ".join(f"{column} LIKE ?" for column in _SEARCHABLE_SNAPSHOT_COLUMNS)
    clauses.append(f"({search_clause})")
    params.extend([like] * len(_SEARCHABLE_SNAPSHOT_COLUMNS))

    where_sql = " AND ".join(clauses)
    query_params = list(params)
    with _connect() as conn:
        if not _table_exists(conn, table):
            return []
        select_columns = snapshot_select_columns_for_ai(conn, table)
        if not select_columns:
            return []
        sql = f"""
            SELECT {", ".join(select_columns)}
            FROM {table}
            WHERE {where_sql}
            ORDER BY create_time_raw DESC, task_name COLLATE NOCASE ASC
            LIMIT ?
        """
        query_params.append(max(1, int(limit)))
        rows: list[dict[str, str]] = []
        for record in conn.execute(sql, query_params).fetchall():
            rows.append(
                {
                    column: str(record[idx] or "").strip()
                    for idx, column in enumerate(select_columns)
                }
            )
        return rows
