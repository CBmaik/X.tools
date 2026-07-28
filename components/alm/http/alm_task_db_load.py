from __future__ import annotations

import hashlib
import json
import os
import re
import sqlite3
from calendar import monthrange
from datetime import datetime, time
from typing import Any

from .alm_filter_store import (
    MEMBER_KIND_KEY,
    MEMBER_KIND_MEMBER,
    STATUS_CATEGORY_ORDER,
    STATUS_DONE,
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


from .alm_task_db_schema import _connect
from .alm_task_db_sql import (
    _append_person_name_filters,
    _create_time_ms_sql_expr,
    _date_bound_ms,
    _defect_snapshot_filter_clause,
    _latest_snapshot_row_clause,
    _member_record_from_assign_fields,
    _member_record_from_owner_fields,
    _priority_colors_from_task,
    _work_item_snapshot_filter_clause,
    get_alm_task_db_path,
)

def lookup_work_item_task_key(task_uuid: str) -> str:
    """按 task_uuid 从工作项快照库读取 ALM task key（如 task-Spb8vtHoMmOAe5x9）。"""
    uuid = str(task_uuid or "").strip()
    if not uuid:
        return ""
    with _connect() as conn:
        row = conn.execute(
            """
            SELECT task_key FROM alm_task_snapshots
            WHERE task_uuid = ?
            ORDER BY fetched_at DESC, id DESC
            LIMIT 1
            """,
            (uuid,),
        ).fetchone()
    if row is None:
        return ""
    return str(row[0] or "").strip()


def lookup_member_records_by_uuids(uuids: list[str]) -> list[dict[str, str]]:
    """按 ALM 用户 uuid 从本地快照库解析成员（工作项负责人 / 缺陷创建人 / 用例负责人）。"""
    from .alm_test_case_db import ALM_TEST_CASE_SNAPSHOT_TABLE

    ordered = [str(value).strip() for value in uuids if str(value).strip()]
    if not ordered:
        return []

    unique = list(dict.fromkeys(ordered))
    found: dict[str, dict[str, str]] = {}
    remaining = set(unique)

    sources: list[tuple[str, str, str, str | None, Any, str]] = [
        (
            "alm_task_snapshots",
            "task_uuid",
            "assign_uuid",
            "assign_name",
            "assign_key",
            _member_record_from_assign_fields,
        ),
        (
            "alm_defect_snapshots",
            "task_uuid",
            "owner_uuid",
            "owner_name",
            "owner_key",
            _member_record_from_owner_fields,
        ),
        (
            ALM_TEST_CASE_SNAPSHOT_TABLE,
            "case_uuid",
            "assign_uuid",
            "assign_name",
            None,
            _member_record_from_assign_fields,
        ),
    ]

    with _connect() as conn:
        for table, entity_uuid_column, member_uuid_column, name_column, key_column, build_record in sources:
            if not remaining:
                break
            placeholders = ", ".join("?" * len(remaining))
            latest_clause = _latest_snapshot_row_clause(table, uuid_column=entity_uuid_column)
            key_select_sql = f", {key_column}" if key_column else ""
            rows = conn.execute(
                f"""
                SELECT {member_uuid_column}, {name_column}{key_select_sql}
                FROM {table}
                WHERE {latest_clause}
                  AND TRIM(COALESCE({member_uuid_column}, '')) IN ({placeholders})
                  AND TRIM(COALESCE({name_column}, '')) != ''
                GROUP BY {member_uuid_column}, {name_column}{key_select_sql}
                """,
                list(remaining),
            ).fetchall()

            for row in rows:
                if key_column:
                    uuid_value, name_value, key_value = row[0], row[1], row[2]
                else:
                    uuid_value, name_value, key_value = row[0], row[1], ""
                record = build_record(str(uuid_value or ""), str(name_value or ""))
                if record is None:
                    continue
                if key_value and not str(record.get("key", "")).strip():
                    enriched = dict(record)
                    enriched["key"] = str(key_value or "").strip()
                    record = normalize_member_record(enriched) or record
                member_uuid = str(record.get("uuid", "")).strip()
                if not member_uuid or member_uuid in found:
                    continue
                found[member_uuid] = record
                remaining.discard(member_uuid)

    results: list[dict[str, str]] = []
    for member_uuid in ordered:
        record = found.get(member_uuid)
        if record is not None:
            results.append(record)
            continue
        fallback = normalize_member_record(
            {
                "name": member_uuid,
                "key": "",
                "uuid": member_uuid,
                MEMBER_KIND_KEY: MEMBER_KIND_MEMBER,
            }
        )
        if fallback is not None:
            results.append(fallback)
    return results


def load_defect_creator_member_cards(
    *,
    owner_uuids: list[str] | None = None,
    owner_names: list[str] | None = None,
    status_categories: list[str] | None = None,
    create_time_start: str = "",
    create_time_end: str = "",
) -> list[dict[str, Any]]:
    """按创建人（owner）聚合缺陷库记录，条件与缺陷 Tab 筛选面板一致。"""
    members: list[dict[str, Any]] = []
    seen: set[str] = set()
    where_clause, params = _defect_snapshot_filter_clause(
        owner_uuids=owner_uuids,
        owner_names=owner_names,
        status_categories=status_categories,
        create_time_start=create_time_start,
        create_time_end=create_time_end,
    )

    with _connect() as conn:
        rows = conn.execute(
            f"""
            SELECT owner_uuid, owner_name, COUNT(*) AS defect_count
            FROM alm_defect_snapshots
            WHERE {where_clause}
            GROUP BY owner_uuid, owner_name
            ORDER BY defect_count DESC, owner_name COLLATE NOCASE ASC
            """,
            params,
        ).fetchall()

    for owner_uuid, owner_name, defect_count in rows:
        record = _member_record_from_owner_fields(
            str(owner_uuid or ""),
            str(owner_name or ""),
        )
        if record is None:
            continue
        identity = member_record_identity(record)
        if identity in seen:
            continue
        seen.add(identity)
        members.append({**record, "defect_count": int(defect_count or 0)})

    return members

def load_work_item_assignee_member_cards(
    *,
    assign_uuids: list[str] | None = None,
    assign_names: list[str] | None = None,
    status_categories: list[str] | None = None,
    create_time_start: str = "",
    create_time_end: str = "",
) -> list[dict[str, Any]]:
    """按负责人（assign）聚合工作项库记录，条件与工作项 Tab 筛选面板一致。"""
    members: list[dict[str, Any]] = []
    seen: set[str] = set()
    where_clause, params = _work_item_snapshot_filter_clause(
        assign_uuids=assign_uuids,
        assign_names=assign_names,
        status_categories=status_categories,
        create_time_start=create_time_start,
        create_time_end=create_time_end,
    )

    with _connect() as conn:
        rows = conn.execute(
            f"""
            SELECT assign_uuid, assign_name, COUNT(*) AS task_count
            FROM alm_task_snapshots
            WHERE {where_clause}
            GROUP BY assign_uuid, assign_name
            ORDER BY task_count DESC, assign_name COLLATE NOCASE ASC
            """,
            params,
        ).fetchall()

    for assign_uuid, assign_name, task_count in rows:
        record = _member_record_from_assign_fields(
            str(assign_uuid or ""),
            str(assign_name or ""),
        )
        if record is None:
            continue
        identity = member_record_identity(record)
        if identity in seen:
            continue
        seen.add(identity)
        members.append({**record, "task_count": int(task_count or 0)})

    return members

def load_member_card_count_bundle(
    *,
    work_kwargs: dict[str, Any] | None = None,
    defect_kwargs: dict[str, Any] | None = None,
    test_case_kwargs: dict[str, Any] | None = None,
) -> tuple[list[dict[str, Any]], list[dict[str, Any]], list[dict[str, Any]]]:
    """单次 SQLite 连接聚合工作项/缺陷/测试用例成员数量。"""
    from .alm_test_case_db import (
        ALM_TEST_CASE_SNAPSHOT_TABLE,
        _ensure_test_case_snapshots_table,
        _test_case_snapshot_filter_clause,
    )

    work_kwargs = dict(work_kwargs or {})
    defect_kwargs = dict(defect_kwargs or {})
    test_case_kwargs = dict(test_case_kwargs or {})

    work_where, work_params = _work_item_snapshot_filter_clause(**work_kwargs)
    defect_where, defect_params = _defect_snapshot_filter_clause(**defect_kwargs)
    tc_where, tc_params = _test_case_snapshot_filter_clause(**test_case_kwargs)

    work_rows: list[tuple[Any, ...]] = []
    defect_rows: list[tuple[Any, ...]] = []
    test_case_rows: list[tuple[Any, ...]] = []

    with _connect() as conn:
        _ensure_test_case_snapshots_table(conn)
        work_rows = conn.execute(
            f"""
            SELECT assign_uuid, assign_name, COUNT(*) AS task_count
            FROM alm_task_snapshots
            WHERE {work_where}
            GROUP BY assign_uuid, assign_name
            ORDER BY task_count DESC, assign_name COLLATE NOCASE ASC
            """,
            work_params,
        ).fetchall()
        defect_rows = conn.execute(
            f"""
            SELECT owner_uuid, owner_name, COUNT(*) AS defect_count
            FROM alm_defect_snapshots
            WHERE {defect_where}
            GROUP BY owner_uuid, owner_name
            ORDER BY defect_count DESC, owner_name COLLATE NOCASE ASC
            """,
            defect_params,
        ).fetchall()
        test_case_rows = conn.execute(
            f"""
            SELECT assign_uuid, assign_name, COUNT(*) AS case_count
            FROM {ALM_TEST_CASE_SNAPSHOT_TABLE}
            WHERE {tc_where}
            GROUP BY assign_uuid, assign_name
            ORDER BY case_count DESC, assign_name COLLATE NOCASE ASC
            """,
            tc_params,
        ).fetchall()

    work_members: list[dict[str, Any]] = []
    work_seen: set[str] = set()
    for assign_uuid, assign_name, task_count in work_rows:
        record = _member_record_from_assign_fields(
            str(assign_uuid or ""),
            str(assign_name or ""),
        )
        if record is None:
            continue
        identity = member_record_identity(record)
        if identity in work_seen:
            continue
        work_seen.add(identity)
        work_members.append({**record, "task_count": int(task_count or 0)})

    defect_members: list[dict[str, Any]] = []
    defect_seen: set[str] = set()
    for owner_uuid, owner_name, defect_count in defect_rows:
        record = _member_record_from_owner_fields(
            str(owner_uuid or ""),
            str(owner_name or ""),
        )
        if record is None:
            continue
        identity = member_record_identity(record)
        if identity in defect_seen:
            continue
        defect_seen.add(identity)
        defect_members.append({**record, "defect_count": int(defect_count or 0)})

    test_case_members: list[dict[str, Any]] = []
    test_case_seen: set[str] = set()
    for assign_uuid, assign_name, case_count in test_case_rows:
        record = _member_record_from_assign_fields(
            str(assign_uuid or ""),
            str(assign_name or ""),
        )
        if record is None:
            continue
        identity = member_record_identity(record)
        if identity in test_case_seen:
            continue
        test_case_seen.add(identity)
        test_case_members.append({**record, "test_case_count": int(case_count or 0)})

    return work_members, defect_members, test_case_members

def load_alm_work_item_table_rows(
    *,
    assign_uuids: list[str] | None = None,
    assign_names: list[str] | None = None,
    status_categories: list[str] | None = None,
    create_time_start: str = "",
    create_time_end: str = "",
    keyword: str = "",
) -> list[AlmTaskRow]:
    """从工作项快照表加载行，结构与 API 解析的 AlmTaskRow 一致。"""
    where_clause, params = _work_item_snapshot_filter_clause(
        assign_uuids=assign_uuids,
        assign_names=assign_names,
        status_categories=status_categories,
        create_time_start=create_time_start,
        create_time_end=create_time_end,
        keyword=keyword,
    )

    rows: list[AlmTaskRow] = []
    with _connect() as conn:
        db_rows = conn.execute(
            f"""
            SELECT
                assign_name,
                owner_name,
                task_name,
                create_time_raw,
                status_name,
                status_category,
                project_name,
                sprint_name,
                priority_value,
                priority_bg_color,
                priority_color,
                task_uuid,
                task_number,
                parent_uuid,
                sub_task_done_count,
                sub_task_count,
                estimated_hours,
                remaining_manhour,
                total_manhour,
                deadline,
                server_update_stamp,
                description_text,
                rdm_project_number,
                completed_item_appear_time_raw,
                raw_json
            FROM alm_task_snapshots
            WHERE {where_clause}
            ORDER BY create_time_raw DESC, task_name COLLATE NOCASE ASC
            """,
            params,
        ).fetchall()

    for (
        assign_name,
        owner_name,
        task_name,
        create_time_raw,
        status_name,
        status_category,
        project_name,
        sprint_name,
        priority_value,
        priority_bg_color,
        priority_color,
        task_uuid,
        task_number,
        parent_uuid,
        sub_task_done_count,
        sub_task_count,
        estimated_hours,
        remaining_manhour,
        total_manhour,
        deadline,
        server_update_stamp,
        description_text,
        rdm_project_number,
        completed_item_appear_time_raw,
        raw_json,
    ) in db_rows:
        assign_text = str(assign_name or "").strip()
        owner_text = str(owner_name or "").strip()
        if not assign_text and owner_text:
            assign_text = owner_text
        priority_text = str(priority_value or "").strip()
        priority_bg = str(priority_bg_color or "").strip()
        priority_fg = str(priority_color or "").strip()
        sprint_text = str(sprint_name or "").strip()
        try:
            task = json.loads(raw_json)
        except (TypeError, json.JSONDecodeError):
            task = None
        if isinstance(task, dict):
            parsed_value, parsed_bg, parsed_fg, _priority_uuid = task_priority_visual(task)
            if parsed_value:
                priority_text = parsed_value
            if not priority_bg:
                priority_bg = parsed_bg
            if not priority_fg:
                priority_fg = parsed_fg
            if not sprint_text:
                _sprint_uuid, sprint_text, _sprint_key = task_sprint_fields(task)
        row_tail = build_alm_task_row_tail_from_snapshot(
            task_number=str(task_number or ""),
            parent_uuid=str(parent_uuid or ""),
            sub_task_done_count=str(sub_task_done_count or ""),
            sub_task_count=str(sub_task_count or ""),
            estimated_hours=str(estimated_hours or ""),
            remaining_manhour=str(remaining_manhour or ""),
            total_manhour=str(total_manhour or ""),
            deadline=str(deadline or ""),
            server_update_stamp=str(server_update_stamp or ""),
            description_text=str(description_text or ""),
            rdm_project_number=str(rdm_project_number or ""),
            completed_item_appear_time_raw=str(completed_item_appear_time_raw or ""),
            raw_task=task if isinstance(task, dict) else None,
        )
        rows.append(
            pack_alm_task_row(
                assign_text,
                owner_text,
                str(task_name or "").strip(),
                str(create_time_raw or "").strip(),
                str(status_name or "").strip(),
                str(status_category or "").strip(),
                str(project_name or "").strip(),
                sprint_text,
                priority_text,
                priority_bg,
                priority_fg,
                str(task_uuid or "").strip(),
                tail=row_tail,
            )
        )
    return rows


_DEFECT_SNAPSHOT_SELECT_SQL = """
    SELECT
        assign_name,
        owner_name,
        task_name,
        create_time_raw,
        status_name,
        status_category,
        project_name,
        sprint_name,
        priority_value,
        priority_bg_color,
        priority_color,
        task_uuid,
        task_number,
        parent_uuid,
        sub_task_done_count,
        sub_task_count,
        estimated_hours,
        remaining_manhour,
        total_manhour,
        deadline,
        server_update_stamp,
        description_text,
        defect_software_type_value,
        defect_software_type_bg_color,
        defect_software_type_color,
        defect_level_value,
        defect_level_bg_color,
        defect_level_color,
        defect_quality_value,
        defect_quality_bg_color,
        defect_quality_color,
        defect_pending_regression_time_raw,
        defect_regression_fail_stay_count,
        defect_software_problem_category_value,
        defect_software_problem_category_bg_color,
        defect_software_problem_category_color,
        defect_stage_value,
        defect_stage_bg_color,
        defect_stage_color,
        raw_json
    FROM alm_defect_snapshots
    WHERE {where_clause}
    ORDER BY create_time_raw DESC, task_name COLLATE NOCASE ASC
"""


def _materialize_defect_snapshot_db_rows(db_rows: list) -> list[AlmTaskRow]:
    rows: list[AlmTaskRow] = []
    for (
        assign_name,
        owner_name,
        task_name,
        create_time_raw,
        status_name,
        status_category,
        project_name,
        sprint_name,
        priority_value,
        priority_bg_color,
        priority_color,
        task_uuid,
        task_number,
        parent_uuid,
        sub_task_done_count,
        sub_task_count,
        estimated_hours,
        remaining_manhour,
        total_manhour,
        deadline,
        server_update_stamp,
        description_text,
        defect_software_type_value,
        defect_software_type_bg_color,
        defect_software_type_color,
        defect_level_value,
        defect_level_bg_color,
        defect_level_color,
        defect_quality_value,
        defect_quality_bg_color,
        defect_quality_color,
        defect_pending_regression_time_raw,
        defect_regression_fail_stay_count,
        defect_software_problem_category_value,
        defect_software_problem_category_bg_color,
        defect_software_problem_category_color,
        defect_stage_value,
        defect_stage_bg_color,
        defect_stage_color,
        raw_json,
    ) in db_rows:
        assign_text = str(assign_name or "").strip()
        owner_text = str(owner_name or "").strip()
        if not assign_text and owner_text:
            assign_text = owner_text
        priority_text = str(priority_value or "").strip()
        priority_bg = str(priority_bg_color or "").strip()
        priority_fg = str(priority_color or "").strip()
        sprint_text = str(sprint_name or "").strip()
        try:
            task = json.loads(raw_json)
        except (TypeError, json.JSONDecodeError):
            task = None
        if isinstance(task, dict):
            parsed_value, parsed_bg, parsed_fg, _priority_uuid = task_priority_visual(task)
            if parsed_value:
                priority_text = parsed_value
            if not priority_bg:
                priority_bg = parsed_bg
            if not priority_fg:
                priority_fg = parsed_fg
            if not sprint_text:
                _sprint_uuid, sprint_text, _sprint_key = task_sprint_fields(task)
        row_tail = build_alm_task_row_tail_from_snapshot(
            task_number=str(task_number or ""),
            parent_uuid=str(parent_uuid or ""),
            sub_task_done_count=str(sub_task_done_count or ""),
            sub_task_count=str(sub_task_count or ""),
            estimated_hours=str(estimated_hours or ""),
            remaining_manhour=str(remaining_manhour or ""),
            total_manhour=str(total_manhour or ""),
            deadline=str(deadline or ""),
            server_update_stamp=str(server_update_stamp or ""),
            description_text=str(description_text or ""),
            defect_software_type_value=str(defect_software_type_value or ""),
            defect_software_type_bg_color=str(defect_software_type_bg_color or ""),
            defect_software_type_color=str(defect_software_type_color or ""),
            defect_level_value=str(defect_level_value or ""),
            defect_level_bg_color=str(defect_level_bg_color or ""),
            defect_level_color=str(defect_level_color or ""),
            defect_quality_value=str(defect_quality_value or ""),
            defect_quality_bg_color=str(defect_quality_bg_color or ""),
            defect_quality_color=str(defect_quality_color or ""),
            defect_pending_regression_time_raw=str(defect_pending_regression_time_raw or ""),
            defect_regression_fail_stay_count=str(defect_regression_fail_stay_count or ""),
            defect_software_problem_category_value=str(defect_software_problem_category_value or ""),
            defect_software_problem_category_bg_color=str(
                defect_software_problem_category_bg_color or ""
            ),
            defect_software_problem_category_color=str(defect_software_problem_category_color or ""),
            defect_stage_value=str(defect_stage_value or ""),
            defect_stage_bg_color=str(defect_stage_bg_color or ""),
            defect_stage_color=str(defect_stage_color or ""),
            raw_task=task if isinstance(task, dict) else None,
        )
        rows.append(
            pack_alm_task_row(
                assign_text,
                owner_text,
                str(task_name or "").strip(),
                str(create_time_raw or "").strip(),
                str(status_name or "").strip(),
                str(status_category or "").strip(),
                str(project_name or "").strip(),
                sprint_text,
                priority_text,
                priority_bg,
                priority_fg,
                str(task_uuid or "").strip(),
                tail=row_tail,
            )
        )
    return rows


def load_alm_defect_table_rows(
    *,
    owner_uuids: list[str] | None = None,
    owner_names: list[str] | None = None,
    status_categories: list[str] | None = None,
    create_time_start: str = "",
    create_time_end: str = "",
    keyword: str = "",
) -> list[AlmTaskRow]:
    """从缺陷快照表加载行，结构与 API 解析的 AlmTaskRow 一致。"""
    where_clause, params = _defect_snapshot_filter_clause(
        owner_uuids=owner_uuids,
        owner_names=owner_names,
        status_categories=status_categories,
        create_time_start=create_time_start,
        create_time_end=create_time_end,
        keyword=keyword,
    )

    with _connect() as conn:
        db_rows = conn.execute(
            _DEFECT_SNAPSHOT_SELECT_SQL.format(where_clause=where_clause),
            params,
        ).fetchall()
    return _materialize_defect_snapshot_db_rows(db_rows)


def load_bi_scope_defect_table_rows(
    *,
    project_uuid: str = "",
    project_name: str = "",
    sprint_uuid: str = "",
    sprint_name: str = "",
    create_time_start: str = "",
    create_time_end: str = "",
    defect_level_value: str = "",
    defect_quality_value: str = "",
    regression_fail_stay_gt_zero: bool = False,
    fix_duration_lte_hours: float | None = None,
    fix_duration_gt_hours: float | None = None,
    require_pending_regression_time: bool = False,
    status_category_done: bool | None = None,
    owner_uuids: list[str] | None = None,
    owner_names: list[str] | None = None,
    software_problem_category_values: list[str] | None = None,
    defect_stage_values: list[str] | None = None,
    defect_level_values: list[str] | None = None,
    exclude_status_names: list[str] | None = None,
    exclude_sprint_names: list[str] | None = None,
) -> list[AlmTaskRow]:
    """按 BI 指标筛选条件加载缺陷列表（与指标聚合 where 一致）。"""
    db_path = get_alm_task_db_path()
    if not os.path.exists(db_path):
        return []

    where_clause, params = _bi_defect_scope_where_clause(
        project_uuid=project_uuid,
        project_name=project_name,
        sprint_uuid=sprint_uuid,
        sprint_name=sprint_name,
        create_time_start=create_time_start,
        create_time_end=create_time_end,
        defect_level_value=defect_level_value,
        defect_quality_value=defect_quality_value,
        regression_fail_stay_gt_zero=regression_fail_stay_gt_zero,
        fix_duration_lte_hours=fix_duration_lte_hours,
        fix_duration_gt_hours=fix_duration_gt_hours,
        require_pending_regression_time=require_pending_regression_time,
        status_category_done=status_category_done,
        owner_uuids=owner_uuids,
        owner_names=owner_names,
        software_problem_category_values=software_problem_category_values,
        defect_stage_values=defect_stage_values,
        defect_level_values=defect_level_values,
        exclude_status_names=exclude_status_names,
        exclude_sprint_names=exclude_sprint_names,
    )
    with _connect() as conn:
        db_rows = conn.execute(
            _DEFECT_SNAPSHOT_SELECT_SQL.format(where_clause=where_clause),
            params,
        ).fetchall()
    return _materialize_defect_snapshot_db_rows(db_rows)


def load_defect_project_options() -> list[dict[str, Any]]:
    """从缺陷快照库读取去重后的项目列表（project_uuid / project_name）。"""
    db_path = get_alm_task_db_path()
    if not os.path.exists(db_path):
        return []

    with _connect() as conn:
        rows = conn.execute(
            """
            SELECT
                TRIM(COALESCE(project_uuid, '')) AS project_uuid,
                TRIM(COALESCE(project_name, '')) AS project_name,
                COUNT(*) AS defect_count
            FROM alm_defect_snapshots
            WHERE TRIM(COALESCE(project_name, '')) != ''
            GROUP BY project_uuid, project_name
            ORDER BY project_name COLLATE NOCASE ASC
            """
        ).fetchall()

    options: list[dict[str, Any]] = []
    seen_uuid: set[str] = set()
    for row in rows:
        project_uuid = str(row[0] or "").strip()
        project_name = str(row[1] or "").strip()
        if not project_name:
            continue
        if project_uuid:
            if project_uuid in seen_uuid:
                continue
            seen_uuid.add(project_uuid)
        options.append(
            {
                "project_uuid": project_uuid,
                "project_name": project_name,
                "defect_count": int(row[2] or 0),
            }
        )
    return options


def load_defect_creator_options(
    *,
    project_uuid: str = "",
    project_name: str = "",
) -> list[dict[str, Any]]:
    """按项目从缺陷快照库读取去重后的创建人列表（owner_uuid / owner_name）。"""
    project_uuid = str(project_uuid or "").strip()
    project_name = str(project_name or "").strip()

    db_path = get_alm_task_db_path()
    if not os.path.exists(db_path):
        return []

    where_parts = ["TRIM(COALESCE(owner_name, '')) != ''"]
    params: list[str] = []

    if project_uuid:
        where_parts.append("TRIM(COALESCE(project_uuid, '')) = ?")
        params.append(project_uuid)
    elif project_name:
        where_parts.append("TRIM(COALESCE(project_name, '')) = ?")
        params.append(project_name)

    where_clause = " AND ".join(where_parts)

    with _connect() as conn:
        rows = conn.execute(
            f"""
            SELECT
                TRIM(COALESCE(owner_uuid, '')) AS owner_uuid,
                TRIM(COALESCE(owner_name, '')) AS owner_name,
                COUNT(*) AS defect_count
            FROM alm_defect_snapshots
            WHERE {where_clause}
            GROUP BY owner_uuid, owner_name
            ORDER BY defect_count DESC, owner_name COLLATE NOCASE ASC
            """,
            params,
        ).fetchall()

    options: list[dict[str, Any]] = []
    seen_uuid: set[str] = set()
    for row in rows:
        owner_uuid = str(row[0] or "").strip()
        owner_name = str(row[1] or "").strip()
        if not owner_name:
            continue
        if owner_uuid:
            if owner_uuid in seen_uuid:
                continue
            seen_uuid.add(owner_uuid)
        options.append(
            {
                "owner_uuid": owner_uuid,
                "owner_name": owner_name,
                "defect_count": int(row[2] or 0),
            }
        )
    return options


def load_work_item_assignee_options(
    *,
    project_uuid: str = "",
    project_name: str = "",
) -> list[dict[str, Any]]:
    """按项目从工作项快照库读取去重后的负责人列表（assign_uuid / assign_name）。"""
    project_uuid = str(project_uuid or "").strip()
    project_name = str(project_name or "").strip()

    db_path = get_alm_task_db_path()
    if not os.path.exists(db_path):
        return []

    where_parts = ["TRIM(COALESCE(assign_name, '')) != ''"]
    params: list[str] = []

    if project_uuid:
        where_parts.append("TRIM(COALESCE(project_uuid, '')) = ?")
        params.append(project_uuid)
    elif project_name:
        where_parts.append("TRIM(COALESCE(project_name, '')) = ?")
        params.append(project_name)

    where_clause = " AND ".join(where_parts)

    with _connect() as conn:
        rows = conn.execute(
            f"""
            SELECT
                TRIM(COALESCE(assign_uuid, '')) AS assign_uuid,
                TRIM(COALESCE(assign_name, '')) AS assign_name,
                COUNT(*) AS task_count
            FROM alm_task_snapshots
            WHERE {where_clause}
            GROUP BY assign_uuid, assign_name
            ORDER BY task_count DESC, assign_name COLLATE NOCASE ASC
            """,
            params,
        ).fetchall()

    options: list[dict[str, Any]] = []
    seen_uuid: set[str] = set()
    for row in rows:
        assign_uuid = str(row[0] or "").strip()
        assign_name = str(row[1] or "").strip()
        if not assign_name:
            continue
        if assign_uuid:
            if assign_uuid in seen_uuid:
                continue
            seen_uuid.add(assign_uuid)
        options.append(
            {
                "assign_uuid": assign_uuid,
                "assign_name": assign_name,
                "task_count": int(row[2] or 0),
            }
        )
    return options


def load_defect_sprint_options(
    *,
    project_uuid: str = "",
    project_name: str = "",
) -> list[dict[str, Any]]:
    """按项目从缺陷快照库读取去重后的迭代列表（sprint_uuid / sprint_name）。"""
    project_uuid = str(project_uuid or "").strip()
    project_name = str(project_name or "").strip()

    db_path = get_alm_task_db_path()
    if not os.path.exists(db_path):
        return []

    if project_uuid:
        project_clause = "TRIM(COALESCE(project_uuid, '')) = ?"
        project_params: list[str] = [project_uuid]
    elif project_name:
        project_clause = "TRIM(COALESCE(project_name, '')) = ?"
        project_params = [project_name]
    else:
        return []

    with _connect() as conn:
        rows = conn.execute(
            f"""
            SELECT
                TRIM(COALESCE(sprint_uuid, '')) AS sprint_uuid,
                TRIM(COALESCE(sprint_name, '')) AS sprint_name,
                COUNT(*) AS defect_count
            FROM alm_defect_snapshots
            WHERE TRIM(COALESCE(sprint_name, '')) != ''
              AND {project_clause}
            GROUP BY sprint_uuid, sprint_name
            ORDER BY sprint_name COLLATE NOCASE ASC
            """,
            project_params,
        ).fetchall()

    options: list[dict[str, Any]] = []
    seen_uuid: set[str] = set()
    for row in rows:
        sprint_uuid = str(row[0] or "").strip()
        sprint_name = str(row[1] or "").strip()
        if not sprint_name:
            continue
        if sprint_uuid:
            if sprint_uuid in seen_uuid:
                continue
            seen_uuid.add(sprint_uuid)
        options.append(
            {
                "sprint_uuid": sprint_uuid,
                "sprint_name": sprint_name,
                "defect_count": int(row[2] or 0),
            }
        )
    return options


def _load_defect_distinct_value_options(
    column: str,
    *,
    project_uuid: str = "",
    project_name: str = "",
) -> list[dict[str, Any]]:
    token = str(column or "").strip()
    if not token:
        return []
    project_uuid = str(project_uuid or "").strip()
    project_name = str(project_name or "").strip()
    db_path = get_alm_task_db_path()
    if not os.path.exists(db_path):
        return []

    where_parts = [f"TRIM(COALESCE({token}, '')) != ''"]
    params: list[str] = []
    if project_uuid:
        where_parts.append("TRIM(COALESCE(project_uuid, '')) = ?")
        params.append(project_uuid)
    elif project_name:
        where_parts.append("TRIM(COALESCE(project_name, '')) = ?")
        params.append(project_name)

    where_clause = " AND ".join(where_parts)
    with _connect() as conn:
        rows = conn.execute(
            f"""
            SELECT
                TRIM(COALESCE({token}, '')) AS option_value,
                COUNT(*) AS defect_count
            FROM alm_defect_snapshots
            WHERE {where_clause}
            GROUP BY option_value
            ORDER BY defect_count DESC, option_value COLLATE NOCASE ASC
            """,
            params,
        ).fetchall()

    options: list[dict[str, Any]] = []
    seen: set[str] = set()
    for row in rows:
        value = str(row[0] or "").strip()
        if not value or value in seen:
            continue
        seen.add(value)
        options.append({"value": value, "defect_count": int(row[1] or 0)})
    return options


def load_defect_software_problem_category_options(
    *,
    project_uuid: str = "",
    project_name: str = "",
) -> list[dict[str, Any]]:
    return _load_defect_distinct_value_options(
        "defect_software_problem_category_value",
        project_uuid=project_uuid,
        project_name=project_name,
    )


def load_defect_stage_options(
    *,
    project_uuid: str = "",
    project_name: str = "",
) -> list[dict[str, Any]]:
    return _load_defect_distinct_value_options(
        "defect_stage_value",
        project_uuid=project_uuid,
        project_name=project_name,
    )


def load_defect_level_options(
    *,
    project_uuid: str = "",
    project_name: str = "",
) -> list[dict[str, Any]]:
    return _load_defect_distinct_value_options(
        "defect_level_value",
        project_uuid=project_uuid,
        project_name=project_name,
    )


def load_defect_create_years(
    *,
    project_uuid: str = "",
    project_name: str = "",
    owner_uuids: list[str] | None = None,
    owner_names: list[str] | None = None,
) -> list[int]:
    """按项目/创建人范围列出缺陷创建年份（降序）。"""
    db_path = get_alm_task_db_path()
    if not os.path.exists(db_path):
        return []

    where_clause, params = _bi_defect_scope_where_clause(
        project_uuid=project_uuid,
        project_name=project_name,
        owner_uuids=owner_uuids,
        owner_names=owner_names,
        exclude_status_names=["关闭"],
    )
    year_expr = _bi_work_item_create_time_year_expr()
    query = f"""
        SELECT DISTINCT {year_expr} AS yr
        FROM alm_defect_snapshots
        WHERE {where_clause}
          AND TRIM(COALESCE(create_time_raw, '')) != ''
          AND {year_expr} IS NOT NULL
        ORDER BY yr DESC
    """
    with _connect() as conn:
        rows = conn.execute(query, params).fetchall()
    years: list[int] = []
    for row in rows or []:
        try:
            years.append(int(row[0]))
        except (TypeError, ValueError):
            continue
    return years


_ESCAPE_QUARTER_BOUNDS: dict[int, tuple[str, str]] = {
    1: ("01-01", "03-31"),
    2: ("04-01", "06-30"),
    3: ("07-01", "09-30"),
    4: ("10-01", "12-31"),
}


def _escape_quarter_buckets(
    years: list[int] | None,
    quarters: list[int] | None,
) -> list[tuple[str, str, str]]:
    """生成 (label, start_date, end_date) 有序桶；无年份时返回空。"""
    normalized_years = sorted(
        {
            int(value)
            for value in (years or [])
            if str(value).strip().isdigit()
        }
    )
    if not normalized_years:
        return []

    normalized_quarters = sorted(
        {
            int(value)
            for value in (quarters or [])
            if str(value).strip().isdigit() and 1 <= int(value) <= 4
        }
    )
    if not normalized_quarters:
        normalized_quarters = [1, 2, 3, 4]

    buckets: list[tuple[str, str, str]] = []
    for year in normalized_years:
        for quarter in normalized_quarters:
            start_suffix, end_suffix = _ESCAPE_QUARTER_BOUNDS[quarter]
            buckets.append(
                (
                    f"{year}-Q{quarter}",
                    f"{year}-{start_suffix}",
                    f"{year}-{end_suffix}",
                )
            )
    return buckets


build_escape_quarter_buckets = _escape_quarter_buckets


def load_bi_escape_metric_bundles_by_quarters(
    *,
    project_uuid: str = "",
    project_name: str = "",
    sprint_uuid: str = "",
    sprint_name: str = "",
    years: list[int] | None = None,
    quarters: list[int] | None = None,
    owner_uuids: list[str] | None = None,
    owner_names: list[str] | None = None,
    software_problem_category_values: list[str] | None = None,
    defect_stage_values: list[str] | None = None,
    defect_level_values: list[str] | None = None,
    severe_level_value: str | None = None,
    low_quality_value: str | None = None,
    threshold_hours: float | None = None,
) -> dict[str, dict[str, int | float]]:
    """按年×季度桶聚合逃逸率：filtered_count（分类/阶段/等级筛选）/ total（季度总数）。"""
    if severe_level_value is None:
        severe_level_value = BI_DEFECT_LEVEL_SEVERE
    if low_quality_value is None:
        low_quality_value = BI_DEFECT_QUALITY_LOW
    if threshold_hours is None:
        threshold_hours = float(BI_TIMELY_FIX_THRESHOLD_HOURS)

    buckets = _escape_quarter_buckets(years, quarters)
    result: dict[str, dict[str, int | float]] = {
        label: _empty_bi_metric_bundle(threshold_hours) for label, _, _ in buckets
    }
    if not buckets:
        return result

    filter_categories = [
        str(value).strip()
        for value in (software_problem_category_values or [])
        if str(value).strip()
    ]
    filter_stages = [
        str(value).strip()
        for value in (defect_stage_values or [])
        if str(value).strip()
    ]
    filter_levels = [
        str(value).strip()
        for value in (defect_level_values or [])
        if str(value).strip()
    ]

    db_path = get_alm_task_db_path()
    if not os.path.exists(db_path):
        return result

    duration_ms = _defect_fix_duration_ms_sql_expr()
    threshold_ms = int(float(threshold_hours) * _MS_PER_HOUR)

    filtered_predicates: list[str] = []
    filtered_params: list[Any] = []
    if filter_categories:
        placeholders = ", ".join("?" * len(filter_categories))
        filtered_predicates.append(
            f"TRIM(COALESCE(defect_software_problem_category_value, '')) IN ({placeholders})"
        )
        filtered_params.extend(filter_categories)
    if filter_stages:
        placeholders = ", ".join("?" * len(filter_stages))
        filtered_predicates.append(
            f"TRIM(COALESCE(defect_stage_value, '')) IN ({placeholders})"
        )
        filtered_params.extend(filter_stages)
    if filter_levels:
        placeholders = ", ".join("?" * len(filter_levels))
        filtered_predicates.append(
            f"TRIM(COALESCE(defect_level_value, '')) IN ({placeholders})"
        )
        filtered_params.extend(filter_levels)
    severe_level_predicate = "TRIM(COALESCE(defect_level_value, '')) = ?"
    if filtered_predicates:
        filtered_pred = " AND ".join(filtered_predicates)
        filtered_expr = f"SUM(CASE WHEN {filtered_pred} THEN 1 ELSE 0 END)"
        # 筛选 ∩ 严重：与分子同口径，勿用季度全量 severe_count
        filtered_severe_expr = (
            f"SUM(CASE WHEN {filtered_pred} AND {severe_level_predicate} THEN 1 ELSE 0 END)"
        )
    else:
        # 未选分类/阶段/等级时分子=分母；严重段与 severe_count 等价
        filtered_expr = "COUNT(*)"
        filtered_severe_expr = (
            f"SUM(CASE WHEN {severe_level_predicate} THEN 1 ELSE 0 END)"
        )

    for label, start_date, end_date in buckets:
        # 分母：项目/迭代/创建人/季度窗/排除关闭；并排除「生产环境告警问题」迭代
        where_clause, params = _bi_defect_scope_where_clause(
            project_uuid=project_uuid,
            project_name=project_name,
            sprint_uuid=sprint_uuid,
            sprint_name=sprint_name,
            create_time_start=start_date,
            create_time_end=end_date,
            owner_uuids=owner_uuids,
            owner_names=owner_names,
            exclude_status_names=["关闭"],
            exclude_sprint_names=list(BI_ESCAPE_EXCLUDED_SPRINT_NAMES),
        )
        query = f"""
            SELECT
                COUNT(*) AS total,
                SUM(CASE WHEN TRIM(COALESCE(status_category, '')) = ? THEN 1 ELSE 0 END) AS closed_count,
                SUM(CASE WHEN TRIM(COALESCE(defect_level_value, '')) = ? THEN 1 ELSE 0 END) AS severe_count,
                SUM(CASE
                    WHEN CAST(NULLIF(TRIM(COALESCE(defect_regression_fail_stay_count, '')), '') AS REAL) > 0
                    THEN 1 ELSE 0 END) AS regression_fail_count,
                SUM(CASE WHEN TRIM(COALESCE(defect_quality_value, '')) = ? THEN 1 ELSE 0 END) AS low_quality_count,
                SUM(CASE
                    WHEN TRIM(COALESCE(defect_pending_regression_time_raw, '')) != ''
                     AND TRIM(COALESCE(create_time_raw, '')) != ''
                     AND ({duration_ms}) >= 0
                     AND ({duration_ms}) <= ?
                    THEN 1 ELSE 0 END) AS timely_count,
                SUM(CASE
                    WHEN TRIM(COALESCE(defect_pending_regression_time_raw, '')) != ''
                     AND TRIM(COALESCE(create_time_raw, '')) != ''
                     AND ({duration_ms}) > ?
                    THEN 1 ELSE 0 END) AS slow_count,
                {filtered_expr} AS filtered_count,
                {filtered_severe_expr} AS filtered_severe_count
            FROM alm_defect_snapshots
            WHERE {where_clause}
        """
        # filtered_params 在 filtered_count 与 filtered_severe 中各用一次；
        # filtered_severe 额外绑定一次 severe_level_value
        query_params = [
            STATUS_DONE,
            severe_level_value,
            low_quality_value,
            threshold_ms,
            threshold_ms,
            *filtered_params,
            *filtered_params,
            severe_level_value,
            *params,
        ]
        with _connect() as conn:
            row = conn.execute(query, query_params).fetchone()
        if row is None:
            continue
        total = int(row[0] or 0)
        closed_count = int(row[1] or 0)
        filtered_count = int(row[7] or 0)
        filtered_severe_count = int(row[8] or 0)
        result[label] = {
            "total": total,
            "closed_count": closed_count,
            "unclosed_count": max(0, total - closed_count),
            "severe_count": int(row[2] or 0),
            "regression_fail_count": int(row[3] or 0),
            "low_quality_count": int(row[4] or 0),
            "timely_count": int(row[5] or 0),
            "slow_count": int(row[6] or 0),
            "filtered_count": filtered_count,
            "online_count": filtered_count,
            "filtered_severe_count": filtered_severe_count,
            "threshold_hours": threshold_hours,
        }
    return result


def _append_bi_defect_scope_filters(
    clauses: list[str],
    params: list[Any],
    *,
    project_uuid: str = "",
    project_name: str = "",
    sprint_uuid: str = "",
    sprint_name: str = "",
) -> None:
    project_uuid = str(project_uuid or "").strip()
    project_name = str(project_name or "").strip()
    if project_uuid:
        clauses.append("TRIM(COALESCE(project_uuid, '')) = ?")
        params.append(project_uuid)
    elif project_name:
        clauses.append("TRIM(COALESCE(project_name, '')) = ?")
        params.append(project_name)

    sprint_uuid = str(sprint_uuid or "").strip()
    sprint_name = str(sprint_name or "").strip()
    if sprint_uuid:
        clauses.append("TRIM(COALESCE(sprint_uuid, '')) = ?")
        params.append(sprint_uuid)
    elif sprint_name:
        clauses.append("TRIM(COALESCE(sprint_name, '')) = ?")
        params.append(sprint_name)


BI_DEFECT_LEVEL_SEVERE = "严重"
BI_DEFECT_QUALITY_LOW = "低"
BI_TIMELY_FIX_THRESHOLD_HOURS = 24
# 线上 BUG 逃逸率口径：排除运维告警类迭代（分子/分母/下钻一致）
BI_ESCAPE_EXCLUDED_SPRINT_NAMES: tuple[str, ...] = ("生产环境告警问题",)
_MS_PER_HOUR = 3_600_000


def _defect_pending_regression_ms_sql_expr(
    column: str = "defect_pending_regression_time_raw",
) -> str:
    """与 create_time_raw 相同规则，将切为待回归时间规范为毫秒。"""
    return _create_time_ms_sql_expr(column)


def _defect_fix_duration_ms_sql_expr() -> str:
    """切为待回归时间 − 创建时间（毫秒），两字段均需已规范化。"""
    pending_ms = _defect_pending_regression_ms_sql_expr()
    create_ms = _create_time_ms_sql_expr("create_time_raw")
    return f"(({pending_ms}) - ({create_ms}))"


def _append_defect_creator_filters(
    clauses: list[str],
    params: list[Any],
    *,
    owner_uuids: list[str] | None = None,
    owner_names: list[str] | None = None,
) -> None:
    concrete_uuids = [
        str(value).strip()
        for value in (owner_uuids or [])
        if str(value).strip()
    ]
    if concrete_uuids:
        placeholders = ", ".join("?" * len(concrete_uuids))
        clauses.append(f"TRIM(COALESCE(owner_uuid, '')) IN ({placeholders})")
        params.extend(concrete_uuids)
        return
    concrete_names = [
        str(value).strip()
        for value in (owner_names or [])
        if str(value).strip()
    ]
    if concrete_names:
        placeholders = ", ".join("?" * len(concrete_names))
        clauses.append(f"TRIM(COALESCE(owner_name, '')) IN ({placeholders})")
        params.extend(concrete_names)


def _append_defect_value_in_filter(
    clauses: list[str],
    params: list[Any],
    column: str,
    values: list[str] | None,
) -> None:
    token = str(column or "").strip()
    if not token:
        return
    concrete = [str(value).strip() for value in (values or []) if str(value).strip()]
    if not concrete:
        return
    placeholders = ", ".join("?" * len(concrete))
    clauses.append(f"TRIM(COALESCE({token}, '')) IN ({placeholders})")
    params.extend(concrete)


def _bi_defect_scope_where_clause(
    *,
    project_uuid: str = "",
    project_name: str = "",
    sprint_uuid: str = "",
    sprint_name: str = "",
    create_time_start: str = "",
    create_time_end: str = "",
    defect_level_value: str = "",
    defect_quality_value: str = "",
    regression_fail_stay_gt_zero: bool = False,
    fix_duration_lte_hours: float | None = None,
    fix_duration_gt_hours: float | None = None,
    require_pending_regression_time: bool = False,
    status_category_done: bool | None = None,
    owner_uuids: list[str] | None = None,
    owner_names: list[str] | None = None,
    exclude_status_names: list[str] | None = None,
    exclude_sprint_names: list[str] | None = None,
    software_problem_category_values: list[str] | None = None,
    defect_stage_values: list[str] | None = None,
    defect_level_values: list[str] | None = None,
) -> tuple[str, list[Any]]:
    clauses = [_latest_snapshot_row_clause("alm_defect_snapshots")]
    params: list[Any] = []
    _append_bi_defect_scope_filters(
        clauses,
        params,
        project_uuid=project_uuid,
        project_name=project_name,
        sprint_uuid=sprint_uuid,
        sprint_name=sprint_name,
    )
    _append_defect_creator_filters(
        clauses,
        params,
        owner_uuids=owner_uuids,
        owner_names=owner_names,
    )
    _append_defect_value_in_filter(
        clauses,
        params,
        "defect_software_problem_category_value",
        software_problem_category_values,
    )
    _append_defect_value_in_filter(
        clauses,
        params,
        "defect_stage_value",
        defect_stage_values,
    )
    _append_defect_value_in_filter(
        clauses,
        params,
        "defect_level_value",
        defect_level_values,
    )

    create_time_ms = _create_time_ms_sql_expr()
    start_ms = _date_bound_ms(create_time_start, end=False)
    end_ms = _date_bound_ms(create_time_end, end=True)
    if start_ms is not None:
        clauses.append(f"({create_time_ms} >= ?)")
        params.append(start_ms)
    if end_ms is not None:
        clauses.append(f"({create_time_ms} <= ?)")
        params.append(end_ms)

    level = str(defect_level_value or "").strip()
    has_level_list = any(
        str(value).strip() for value in (defect_level_values or []) if str(value).strip()
    )
    if level and not has_level_list:
        clauses.append("TRIM(COALESCE(defect_level_value, '')) = ?")
        params.append(level)

    quality = str(defect_quality_value or "").strip()
    if quality:
        clauses.append("TRIM(COALESCE(defect_quality_value, '')) = ?")
        params.append(quality)

    if regression_fail_stay_gt_zero:
        clauses.append(
            "("
            "CAST(NULLIF(TRIM(COALESCE(defect_regression_fail_stay_count, '')), '') AS REAL) > 0"
            ")"
        )

    if require_pending_regression_time or fix_duration_lte_hours is not None or fix_duration_gt_hours is not None:
        clauses.append("TRIM(COALESCE(defect_pending_regression_time_raw, '')) != ''")
        clauses.append("TRIM(COALESCE(create_time_raw, '')) != ''")

    duration_ms = _defect_fix_duration_ms_sql_expr()
    if fix_duration_lte_hours is not None:
        max_ms = int(float(fix_duration_lte_hours) * _MS_PER_HOUR)
        clauses.append(f"({duration_ms}) >= 0")
        clauses.append(f"({duration_ms}) <= ?")
        params.append(max_ms)
    if fix_duration_gt_hours is not None:
        min_ms = int(float(fix_duration_gt_hours) * _MS_PER_HOUR)
        clauses.append(f"({duration_ms}) > ?")
        params.append(min_ms)

    if status_category_done is True:
        clauses.append("TRIM(COALESCE(status_category, '')) = ?")
        params.append(STATUS_DONE)
    elif status_category_done is False:
        clauses.append("TRIM(COALESCE(status_category, '')) != ?")
        params.append(STATUS_DONE)

    if exclude_status_names:
        concrete_names = [str(name).strip() for name in exclude_status_names if str(name).strip()]
        if concrete_names:
            placeholders = ", ".join("?" * len(concrete_names))
            clauses.append(f"TRIM(COALESCE(status_name, '')) NOT IN ({placeholders})")
            params.extend(concrete_names)

    if exclude_sprint_names:
        excluded = [str(name).strip() for name in exclude_sprint_names if str(name).strip()]
        if excluded:
            placeholders = ", ".join("?" * len(excluded))
            clauses.append(f"TRIM(COALESCE(sprint_name, '')) NOT IN ({placeholders})")
            params.extend(excluded)

    return " AND ".join(clauses), params


def count_defect_snapshots_for_bi_scope(
    *,
    project_uuid: str = "",
    project_name: str = "",
    sprint_uuid: str = "",
    sprint_name: str = "",
    create_time_start: str = "",
    create_time_end: str = "",
    defect_level_value: str = "",
    defect_quality_value: str = "",
    regression_fail_stay_gt_zero: bool = False,
    fix_duration_lte_hours: float | None = None,
    fix_duration_gt_hours: float | None = None,
    require_pending_regression_time: bool = False,
    status_category_done: bool | None = None,
    owner_uuids: list[str] | None = None,
    owner_names: list[str] | None = None,
) -> int:
    """按 BI 筛选条件统计缺陷快照数量（创建时间、项目、迭代及可选衍生条件）。"""
    db_path = get_alm_task_db_path()
    if not os.path.exists(db_path):
        return 0

    where_clause, params = _bi_defect_scope_where_clause(
        project_uuid=project_uuid,
        project_name=project_name,
        sprint_uuid=sprint_uuid,
        sprint_name=sprint_name,
        create_time_start=create_time_start,
        create_time_end=create_time_end,
        defect_level_value=defect_level_value,
        defect_quality_value=defect_quality_value,
        regression_fail_stay_gt_zero=regression_fail_stay_gt_zero,
        fix_duration_lte_hours=fix_duration_lte_hours,
        fix_duration_gt_hours=fix_duration_gt_hours,
        require_pending_regression_time=require_pending_regression_time,
        status_category_done=status_category_done,
        owner_uuids=owner_uuids,
        owner_names=owner_names,
    )
    with _connect() as conn:
        row = conn.execute(
            f"SELECT COUNT(*) FROM alm_defect_snapshots WHERE {where_clause}",
            params,
        ).fetchone()
    return int(row[0] or 0) if row is not None else 0


def _bi_defect_scope_kwargs(
    *,
    project_uuid: str = "",
    project_name: str = "",
    sprint_uuid: str = "",
    sprint_name: str = "",
    create_time_start: str = "",
    create_time_end: str = "",
) -> dict[str, str]:
    return {
        "project_uuid": project_uuid,
        "project_name": project_name,
        "sprint_uuid": sprint_uuid,
        "sprint_name": sprint_name,
        "create_time_start": create_time_start,
        "create_time_end": create_time_end,
    }


def load_bi_scope_metric_bundle(
    *,
    project_uuid: str = "",
    project_name: str = "",
    sprint_uuid: str = "",
    sprint_name: str = "",
    create_time_start: str = "",
    create_time_end: str = "",
    severe_level_value: str = BI_DEFECT_LEVEL_SEVERE,
    low_quality_value: str = BI_DEFECT_QUALITY_LOW,
    threshold_hours: float = BI_TIMELY_FIX_THRESHOLD_HOURS,
    owner_uuids: list[str] | None = None,
    owner_names: list[str] | None = None,
    software_problem_category_values: list[str] | None = None,
    defect_stage_values: list[str] | None = None,
    defect_level_values: list[str] | None = None,
) -> dict[str, int | float]:
    """单次扫描缺陷快照，聚合 BI 指标所需的全部计数。"""
    db_path = get_alm_task_db_path()
    empty = {
        "total": 0,
        "closed_count": 0,
        "unclosed_count": 0,
        "severe_count": 0,
        "regression_fail_count": 0,
        "low_quality_count": 0,
        "timely_count": 0,
        "slow_count": 0,
        "threshold_hours": threshold_hours,
    }
    if not os.path.exists(db_path):
        return empty

    where_clause, params = _bi_defect_scope_where_clause(
        project_uuid=project_uuid,
        project_name=project_name,
        sprint_uuid=sprint_uuid,
        sprint_name=sprint_name,
        create_time_start=create_time_start,
        create_time_end=create_time_end,
        owner_uuids=owner_uuids,
        owner_names=owner_names,
        software_problem_category_values=software_problem_category_values,
        defect_stage_values=defect_stage_values,
        defect_level_values=defect_level_values,
        exclude_status_names=["关闭"],
    )
    duration_ms = _defect_fix_duration_ms_sql_expr()
    threshold_ms = int(float(threshold_hours) * _MS_PER_HOUR)
    query = f"""
        SELECT
            COUNT(*) AS total,
            SUM(CASE WHEN TRIM(COALESCE(status_category, '')) = ? THEN 1 ELSE 0 END) AS closed_count,
            SUM(CASE WHEN TRIM(COALESCE(defect_level_value, '')) = ? THEN 1 ELSE 0 END) AS severe_count,
            SUM(CASE
                WHEN CAST(NULLIF(TRIM(COALESCE(defect_regression_fail_stay_count, '')), '') AS REAL) > 0
                THEN 1 ELSE 0 END) AS regression_fail_count,
            SUM(CASE WHEN TRIM(COALESCE(defect_quality_value, '')) = ? THEN 1 ELSE 0 END) AS low_quality_count,
            SUM(CASE
                WHEN TRIM(COALESCE(defect_pending_regression_time_raw, '')) != ''
                 AND TRIM(COALESCE(create_time_raw, '')) != ''
                 AND ({duration_ms}) >= 0
                 AND ({duration_ms}) <= ?
                THEN 1 ELSE 0 END) AS timely_count,
            SUM(CASE
                WHEN TRIM(COALESCE(defect_pending_regression_time_raw, '')) != ''
                 AND TRIM(COALESCE(create_time_raw, '')) != ''
                 AND ({duration_ms}) > ?
                THEN 1 ELSE 0 END) AS slow_count
        FROM alm_defect_snapshots
        WHERE {where_clause}
    """
    query_params = [
        STATUS_DONE,
        severe_level_value,
        low_quality_value,
        threshold_ms,
        threshold_ms,
        *params,
    ]
    with _connect() as conn:
        row = conn.execute(query, query_params).fetchone()
    if row is None:
        return empty

    total = int(row[0] or 0)
    closed_count = int(row[1] or 0)
    return {
        "total": total,
        "closed_count": closed_count,
        "unclosed_count": max(0, total - closed_count),
        "severe_count": int(row[2] or 0),
        "regression_fail_count": int(row[3] or 0),
        "low_quality_count": int(row[4] or 0),
        "timely_count": int(row[5] or 0),
        "slow_count": int(row[6] or 0),
        "threshold_hours": threshold_hours,
    }


def _empty_bi_metric_bundle(threshold_hours: float = BI_TIMELY_FIX_THRESHOLD_HOURS) -> dict[str, int | float]:
    return {
        "total": 0,
        "closed_count": 0,
        "unclosed_count": 0,
        "severe_count": 0,
        "regression_fail_count": 0,
        "low_quality_count": 0,
        "timely_count": 0,
        "slow_count": 0,
        "filtered_count": 0,
        "online_count": 0,
        "filtered_severe_count": 0,
        "threshold_hours": threshold_hours,
    }


def _bi_sprint_scope_key(*, sprint_uuid: str = "", sprint_name: str = "") -> str:
    uuid = str(sprint_uuid or "").strip()
    name = str(sprint_name or "").strip()
    return f"uuid:{uuid}" if uuid else f"name:{name}"


def _match_sprint_scope_key(
    row_uuid: str,
    row_name: str,
    sprints: list[dict[str, str]],
) -> str | None:
    row_uuid = str(row_uuid or "").strip()
    row_name = str(row_name or "").strip()
    for sprint in sprints:
        req_uuid = str(sprint.get("sprint_uuid", "") or "").strip()
        req_name = str(sprint.get("sprint_name", "") or "").strip()
        if req_uuid and row_uuid and req_uuid == row_uuid:
            return _bi_sprint_scope_key(sprint_uuid=req_uuid, sprint_name=req_name)
        if not req_uuid and req_name and req_name == row_name:
            return _bi_sprint_scope_key(sprint_uuid=req_uuid, sprint_name=req_name)
        if req_uuid and not row_uuid and req_name and req_name == row_name:
            return _bi_sprint_scope_key(sprint_uuid=req_uuid, sprint_name=req_name)
    return None


def _build_multi_sprint_filter_clause(
    sprints: list[dict[str, str]],
) -> tuple[str, list[Any]]:
    uuids: list[str] = []
    names_only: list[str] = []
    for sprint in sprints:
        uuid = str(sprint.get("sprint_uuid", "") or "").strip()
        name = str(sprint.get("sprint_name", "") or "").strip()
        if uuid:
            uuids.append(uuid)
        elif name:
            names_only.append(name)

    parts: list[str] = []
    params: list[Any] = []
    if uuids:
        placeholders = ", ".join("?" * len(uuids))
        parts.append(f"TRIM(COALESCE(sprint_uuid, '')) IN ({placeholders})")
        params.extend(uuids)
    if names_only:
        placeholders = ", ".join("?" * len(names_only))
        parts.append(
            "("
            "TRIM(COALESCE(sprint_uuid, '')) = '' "
            f"AND TRIM(COALESCE(sprint_name, '')) IN ({placeholders})"
            ")"
        )
        params.extend(names_only)
    if not parts:
        return "1 = 0", []
    return f"({' OR '.join(parts)})", params


def load_bi_scope_metric_bundles_by_sprints(
    *,
    project_uuid: str = "",
    project_name: str = "",
    sprints: list[dict[str, str]],
    create_time_start: str = "",
    create_time_end: str = "",
    severe_level_value: str = BI_DEFECT_LEVEL_SEVERE,
    low_quality_value: str = BI_DEFECT_QUALITY_LOW,
    threshold_hours: float = BI_TIMELY_FIX_THRESHOLD_HOURS,
    owner_uuids: list[str] | None = None,
    owner_names: list[str] | None = None,
    software_problem_category_values: list[str] | None = None,
    defect_stage_values: list[str] | None = None,
    defect_level_values: list[str] | None = None,
) -> dict[str, dict[str, int | float]]:
    """单次扫描缺陷快照，按迭代分组聚合 BI 指标计数（趋势图多迭代对比）。"""
    sprint_items = [
        {
            "sprint_uuid": str(item.get("sprint_uuid", "") or "").strip(),
            "sprint_name": str(item.get("sprint_name", "") or "").strip(),
        }
        for item in (sprints or [])
        if isinstance(item, dict)
    ]
    result: dict[str, dict[str, int | float]] = {
        _bi_sprint_scope_key(
            sprint_uuid=item["sprint_uuid"],
            sprint_name=item["sprint_name"],
        ): _empty_bi_metric_bundle(threshold_hours)
        for item in sprint_items
        if item["sprint_uuid"] or item["sprint_name"]
    }
    if not result:
        return {}

    db_path = get_alm_task_db_path()
    if not os.path.exists(db_path):
        return result

    where_clause, params = _bi_defect_scope_where_clause(
        project_uuid=project_uuid,
        project_name=project_name,
        sprint_uuid="",
        sprint_name="",
        create_time_start=create_time_start,
        create_time_end=create_time_end,
        owner_uuids=owner_uuids,
        owner_names=owner_names,
        software_problem_category_values=software_problem_category_values,
        defect_stage_values=defect_stage_values,
        defect_level_values=defect_level_values,
    )
    sprint_clause, sprint_params = _build_multi_sprint_filter_clause(sprint_items)
    where_clause = f"{where_clause} AND {sprint_clause}"
    params = [*params, *sprint_params]

    duration_ms = _defect_fix_duration_ms_sql_expr()
    threshold_ms = int(float(threshold_hours) * _MS_PER_HOUR)
    query = f"""
        SELECT
            TRIM(COALESCE(sprint_uuid, '')) AS sprint_uuid,
            TRIM(COALESCE(sprint_name, '')) AS sprint_name,
            COUNT(*) AS total,
            SUM(CASE WHEN TRIM(COALESCE(status_category, '')) = ? THEN 1 ELSE 0 END) AS closed_count,
            SUM(CASE WHEN TRIM(COALESCE(defect_level_value, '')) = ? THEN 1 ELSE 0 END) AS severe_count,
            SUM(CASE
                WHEN CAST(NULLIF(TRIM(COALESCE(defect_regression_fail_stay_count, '')), '') AS REAL) > 0
                THEN 1 ELSE 0 END) AS regression_fail_count,
            SUM(CASE WHEN TRIM(COALESCE(defect_quality_value, '')) = ? THEN 1 ELSE 0 END) AS low_quality_count,
            SUM(CASE
                WHEN TRIM(COALESCE(defect_pending_regression_time_raw, '')) != ''
                 AND TRIM(COALESCE(create_time_raw, '')) != ''
                 AND ({duration_ms}) >= 0
                 AND ({duration_ms}) <= ?
                THEN 1 ELSE 0 END) AS timely_count,
            SUM(CASE
                WHEN TRIM(COALESCE(defect_pending_regression_time_raw, '')) != ''
                 AND TRIM(COALESCE(create_time_raw, '')) != ''
                 AND ({duration_ms}) > ?
                THEN 1 ELSE 0 END) AS slow_count
        FROM alm_defect_snapshots
        WHERE {where_clause}
        GROUP BY sprint_uuid, sprint_name
    """
    query_params = [
        STATUS_DONE,
        severe_level_value,
        low_quality_value,
        threshold_ms,
        threshold_ms,
        *params,
    ]
    with _connect() as conn:
        rows = conn.execute(query, query_params).fetchall()

    for row in rows or []:
        scope_key = _match_sprint_scope_key(str(row[0] or ""), str(row[1] or ""), sprint_items)
        if scope_key is None:
            continue
        total = int(row[2] or 0)
        closed_count = int(row[3] or 0)
        result[scope_key] = {
            "total": total,
            "closed_count": closed_count,
            "unclosed_count": max(0, total - closed_count),
            "severe_count": int(row[4] or 0),
            "regression_fail_count": int(row[5] or 0),
            "low_quality_count": int(row[6] or 0),
            "timely_count": int(row[7] or 0),
            "slow_count": int(row[8] or 0),
            "threshold_hours": threshold_hours,
        }
    return result


def _append_bi_work_item_assign_filters(
    clauses: list[str],
    params: list[Any],
    *,
    assign_uuids: list[str] | None = None,
    assign_names: list[str] | None = None,
) -> None:
    concrete_assignees = [
        str(value).strip()
        for value in (assign_uuids or [])
        if str(value).strip() and not str(value).strip().startswith("$")
    ]
    if concrete_assignees:
        placeholders = ", ".join("?" * len(concrete_assignees))
        clauses.append(f"TRIM(COALESCE(assign_uuid, '')) IN ({placeholders})")
        params.extend(concrete_assignees)
        return
    concrete_assign_names = [
        str(value).strip()
        for value in (assign_names or [])
        if str(value).strip()
    ]
    if concrete_assign_names:
        _append_person_name_filters(clauses, params, "assign_name", concrete_assign_names)


def _bi_work_item_create_time_year_expr() -> str:
    create_time_ms = _create_time_ms_sql_expr()
    return (
        f"CAST(strftime('%Y', datetime(({create_time_ms}) / 1000, 'unixepoch', 'localtime')) AS INTEGER)"
    )


def _bi_work_item_create_time_month_expr() -> str:
    create_time_ms = _create_time_ms_sql_expr()
    return (
        f"CAST(strftime('%m', datetime(({create_time_ms}) / 1000, 'unixepoch', 'localtime')) AS INTEGER)"
    )


def _append_bi_work_item_year_month_filters(
    clauses: list[str],
    params: list[Any],
    *,
    years: list[int] | None = None,
    months: list[int] | None = None,
) -> None:
    normalized_years = sorted(
        {
            int(value)
            for value in (years or [])
            if str(value).strip().isdigit()
        }
    )
    if not normalized_years:
        return

    normalized_months = sorted(
        {
            int(value)
            for value in (months or [])
            if str(value).strip().isdigit() and 1 <= int(value) <= 12
        }
    )
    if len(normalized_years) > 1:
        normalized_months = []

    create_time_ms = _create_time_ms_sql_expr()
    clauses.append("TRIM(COALESCE(create_time_raw, '')) != ''")

    if len(normalized_years) > 1:
        parts: list[str] = []
        for year in normalized_years:
            start_ms = _date_bound_ms(f"{year}-01-01", end=False)
            end_ms = _date_bound_ms(f"{year}-12-31", end=True)
            if start_ms is None or end_ms is None:
                continue
            parts.append(f"(({create_time_ms}) >= ? AND ({create_time_ms}) <= ?)")
            params.extend([start_ms, end_ms])
        if parts:
            clauses.append(f"({' OR '.join(parts)})")
        return

    year = normalized_years[0]
    if normalized_months:
        parts = []
        for month in normalized_months:
            start_ms = _date_bound_ms(f"{year}-{month:02d}-01", end=False)
            last_day = monthrange(year, month)[1]
            end_ms = _date_bound_ms(f"{year}-{month:02d}-{last_day:02d}", end=True)
            if start_ms is None or end_ms is None:
                continue
            parts.append(f"(({create_time_ms}) >= ? AND ({create_time_ms}) <= ?)")
            params.extend([start_ms, end_ms])
        if parts:
            clauses.append(f"({' OR '.join(parts)})")
        return

    start_ms = _date_bound_ms(f"{year}-01-01", end=False)
    end_ms = _date_bound_ms(f"{year}-12-31", end=True)
    if start_ms is not None and end_ms is not None:
        clauses.append(f"(({create_time_ms}) >= ? AND ({create_time_ms}) <= ?)")
        params.extend([start_ms, end_ms])


def _bi_work_item_scope_where_clause(
    *,
    project_uuid: str = "",
    project_name: str = "",
    sprint_uuid: str = "",
    sprint_name: str = "",
    assign_uuids: list[str] | None = None,
    assign_names: list[str] | None = None,
    years: list[int] | None = None,
    months: list[int] | None = None,
) -> tuple[str, list[Any]]:
    clauses = [_latest_snapshot_row_clause("alm_task_snapshots")]
    params: list[Any] = []
    _append_bi_defect_scope_filters(
        clauses,
        params,
        project_uuid=project_uuid,
        project_name=project_name,
        sprint_uuid=sprint_uuid,
        sprint_name=sprint_name,
    )
    _append_bi_work_item_assign_filters(
        clauses,
        params,
        assign_uuids=assign_uuids,
        assign_names=assign_names,
    )
    _append_bi_work_item_year_month_filters(
        clauses,
        params,
        years=years,
        months=months if len(list(years or [])) == 1 else None,
    )
    return " AND ".join(clauses), params


def load_bi_work_item_count(
    *,
    project_uuid: str = "",
    project_name: str = "",
    assign_uuids: list[str] | None = None,
    assign_names: list[str] | None = None,
    years: list[int] | None = None,
    months: list[int] | None = None,
) -> int:
    """统计当前项目/负责人/创建年月筛选下的工作项总数（不限迭代）。"""
    db_path = get_alm_task_db_path()
    if not os.path.exists(db_path):
        return 0

    where_clause, params = _bi_work_item_scope_where_clause(
        project_uuid=project_uuid,
        project_name=project_name,
        assign_uuids=assign_uuids,
        assign_names=assign_names,
        years=years,
        months=months,
    )
    query = f"""
        SELECT COUNT(*) AS total
        FROM alm_task_snapshots
        WHERE {where_clause}
    """
    with _connect() as conn:
        row = conn.execute(query, params).fetchone()
    return int(row[0] or 0) if row is not None else 0


def load_bi_work_item_create_years(
    *,
    project_uuid: str = "",
    project_name: str = "",
    assign_uuids: list[str] | None = None,
    assign_names: list[str] | None = None,
) -> list[int]:
    """按当前项目/负责人范围列出工作项创建年份（降序）。"""
    db_path = get_alm_task_db_path()
    if not os.path.exists(db_path):
        return []

    where_clause, params = _bi_work_item_scope_where_clause(
        project_uuid=project_uuid,
        project_name=project_name,
        assign_uuids=assign_uuids,
        assign_names=assign_names,
    )
    year_expr = _bi_work_item_create_time_year_expr()
    query = f"""
        SELECT DISTINCT {year_expr} AS yr
        FROM alm_task_snapshots
        WHERE {where_clause}
          AND TRIM(COALESCE(create_time_raw, '')) != ''
          AND {year_expr} IS NOT NULL
        ORDER BY yr DESC
    """
    with _connect() as conn:
        rows = conn.execute(query, params).fetchall()
    years: list[int] = []
    for row in rows or []:
        try:
            years.append(int(row[0]))
        except (TypeError, ValueError):
            continue
    return years


def load_bi_work_item_create_months(
    *,
    year: int,
    project_uuid: str = "",
    project_name: str = "",
    assign_uuids: list[str] | None = None,
    assign_names: list[str] | None = None,
) -> list[int]:
    """指定年份下，按当前项目/负责人范围列出工作项创建月份（升序）。"""
    if not str(year).isdigit():
        return []
    db_path = get_alm_task_db_path()
    if not os.path.exists(db_path):
        return []

    where_clause, params = _bi_work_item_scope_where_clause(
        project_uuid=project_uuid,
        project_name=project_name,
        assign_uuids=assign_uuids,
        assign_names=assign_names,
        years=[int(year)],
    )
    month_expr = _bi_work_item_create_time_month_expr()
    query = f"""
        SELECT DISTINCT {month_expr} AS mo
        FROM alm_task_snapshots
        WHERE {where_clause}
          AND TRIM(COALESCE(create_time_raw, '')) != ''
          AND {month_expr} IS NOT NULL
        ORDER BY mo ASC
    """
    with _connect() as conn:
        rows = conn.execute(query, params).fetchall()
    months: list[int] = []
    for row in rows or []:
        try:
            month = int(row[0])
        except (TypeError, ValueError):
            continue
        if 1 <= month <= 12:
            months.append(month)
    return months


_MONTH_LABELS = {
    1: "1月",
    2: "2月",
    3: "3月",
    4: "4月",
    5: "5月",
    6: "6月",
    7: "7月",
    8: "8月",
    9: "9月",
    10: "10月",
    11: "11月",
    12: "12月",
}


def load_bi_work_item_period_counts(
    *,
    project_uuid: str = "",
    project_name: str = "",
    assign_uuids: list[str] | None = None,
    assign_names: list[str] | None = None,
    years: list[int] | None = None,
    months: list[int] | None = None,
) -> list[tuple[str, int]]:
    """按创建年月筛选返回图表横轴标签与数量。"""
    normalized_years = sorted(
        {
            int(value)
            for value in (years or [])
            if str(value).strip().isdigit()
        }
    )
    normalized_months = sorted(
        {
            int(value)
            for value in (months or [])
            if str(value).strip().isdigit() and 1 <= int(value) <= 12
        }
    )
    if len(normalized_years) != 1:
        normalized_months = []

    db_path = get_alm_task_db_path()
    if not os.path.exists(db_path):
        return []

    where_clause, params = _bi_work_item_scope_where_clause(
        project_uuid=project_uuid,
        project_name=project_name,
        assign_uuids=assign_uuids,
        assign_names=assign_names,
        years=normalized_years,
        months=normalized_months,
    )

    if len(normalized_years) > 1:
        year_expr = _bi_work_item_create_time_year_expr()
        query = f"""
            SELECT {year_expr} AS yr, COUNT(*) AS total
            FROM alm_task_snapshots
            WHERE {where_clause}
            GROUP BY yr
            ORDER BY yr ASC
        """
        with _connect() as conn:
            rows = conn.execute(query, params).fetchall()
        return [
            (f"{int(row[0])}年", int(row[1] or 0))
            for row in rows or []
            if row[0] is not None
        ]

    if len(normalized_years) == 1 and normalized_months:
        month_expr = _bi_work_item_create_time_month_expr()
        query = f"""
            SELECT {month_expr} AS mo, COUNT(*) AS total
            FROM alm_task_snapshots
            WHERE {where_clause}
            GROUP BY mo
            ORDER BY mo ASC
        """
        with _connect() as conn:
            rows = conn.execute(query, params).fetchall()
        points: list[tuple[str, int]] = []
        for row in rows or []:
            if row[0] is None:
                continue
            month = int(row[0])
            points.append((_MONTH_LABELS.get(month, f"{month}月"), int(row[1] or 0)))
        return points

    label = project_name or "全部项目"
    if len(normalized_years) == 1:
        label = f"{normalized_years[0]}年"
    count = load_bi_work_item_count(
        project_uuid=project_uuid,
        project_name=project_name,
        assign_uuids=assign_uuids,
        assign_names=assign_names,
        years=normalized_years,
        months=normalized_months,
    )
    return [(label, count)]


def load_bi_work_item_counts_by_sprints(
    *,
    project_uuid: str = "",
    project_name: str = "",
    sprints: list[dict[str, str]],
    assign_uuids: list[str] | None = None,
    assign_names: list[str] | None = None,
) -> dict[str, int]:
    """按迭代聚合工作项数量（负责人 + 项目筛选）。"""
    sprint_items = [
        {
            "sprint_uuid": str(item.get("sprint_uuid", "") or "").strip(),
            "sprint_name": str(item.get("sprint_name", "") or "").strip(),
        }
        for item in (sprints or [])
        if isinstance(item, dict)
    ]
    result: dict[str, int] = {
        _bi_sprint_scope_key(
            sprint_uuid=item["sprint_uuid"],
            sprint_name=item["sprint_name"],
        ): 0
        for item in sprint_items
        if item["sprint_uuid"] or item["sprint_name"]
    }
    if not result:
        return {}

    db_path = get_alm_task_db_path()
    if not os.path.exists(db_path):
        return result

    where_clause, params = _bi_work_item_scope_where_clause(
        project_uuid=project_uuid,
        project_name=project_name,
        assign_uuids=assign_uuids,
        assign_names=assign_names,
    )
    sprint_clause, sprint_params = _build_multi_sprint_filter_clause(sprint_items)
    where_clause = f"{where_clause} AND {sprint_clause}"
    params = [*params, *sprint_params]

    query = f"""
        SELECT
            TRIM(COALESCE(sprint_uuid, '')) AS sprint_uuid,
            TRIM(COALESCE(sprint_name, '')) AS sprint_name,
            COUNT(*) AS total
        FROM alm_task_snapshots
        WHERE {where_clause}
        GROUP BY sprint_uuid, sprint_name
    """
    with _connect() as conn:
        rows = conn.execute(query, params).fetchall()

    for row in rows or []:
        scope_key = _match_sprint_scope_key(str(row[0] or ""), str(row[1] or ""), sprint_items)
        if scope_key is None:
            continue
        result[scope_key] = int(row[2] or 0)
    return result


def compute_severe_defect_rate_for_bi_scope(
    *,
    project_uuid: str = "",
    project_name: str = "",
    sprint_uuid: str = "",
    sprint_name: str = "",
    create_time_start: str = "",
    create_time_end: str = "",
    severe_level_value: str = BI_DEFECT_LEVEL_SEVERE,
) -> dict[str, int | float | None]:
    """严重缺陷率 = 缺陷等级为「严重」的数量 / 当前 BI 筛选缺陷总数。"""
    bundle = load_bi_scope_metric_bundle(
        project_uuid=project_uuid,
        project_name=project_name,
        sprint_uuid=sprint_uuid,
        sprint_name=sprint_name,
        create_time_start=create_time_start,
        create_time_end=create_time_end,
        severe_level_value=severe_level_value,
    )
    total = int(bundle["total"])
    severe = int(bundle["severe_count"])
    rate: float | None
    if total <= 0:
        rate = None
    else:
        rate = severe / total
    return {
        "total": total,
        "severe": severe,
        "rate": rate,
    }


def compute_regression_fail_rate_for_bi_scope(
    *,
    project_uuid: str = "",
    project_name: str = "",
    sprint_uuid: str = "",
    sprint_name: str = "",
    create_time_start: str = "",
    create_time_end: str = "",
) -> dict[str, int | float | None]:
    """回归不通过率 = 回归不通过停留次数 > 0 的缺陷数 / 当前 BI 筛选缺陷总数。"""
    bundle = load_bi_scope_metric_bundle(
        project_uuid=project_uuid,
        project_name=project_name,
        sprint_uuid=sprint_uuid,
        sprint_name=sprint_name,
        create_time_start=create_time_start,
        create_time_end=create_time_end,
    )
    total = int(bundle["total"])
    failed = int(bundle["regression_fail_count"])
    rate: float | None
    if total <= 0:
        rate = None
    else:
        rate = failed / total
    return {
        "total": total,
        "failed": failed,
        "rate": rate,
    }


def compute_timely_fix_rate_for_bi_scope(
    *,
    project_uuid: str = "",
    project_name: str = "",
    sprint_uuid: str = "",
    sprint_name: str = "",
    create_time_start: str = "",
    create_time_end: str = "",
    threshold_hours: float = BI_TIMELY_FIX_THRESHOLD_HOURS,
) -> dict[str, int | float | None]:
    """缺陷及时修复率 = 切为待回归时间与创建时间之差不超过阈值的缺陷数 / 筛选缺陷总数。

    修复历时 = 切为待回归时间 − 创建时间；仅统计两者均有值的缺陷参与「及时」判定。
    """
    bundle = load_bi_scope_metric_bundle(
        project_uuid=project_uuid,
        project_name=project_name,
        sprint_uuid=sprint_uuid,
        sprint_name=sprint_name,
        create_time_start=create_time_start,
        create_time_end=create_time_end,
        threshold_hours=threshold_hours,
    )
    total = int(bundle["total"])
    timely = int(bundle["timely_count"])
    slow = int(bundle["slow_count"])
    threshold_hours = float(bundle["threshold_hours"])
    rate: float | None
    if total <= 0:
        rate = None
    else:
        rate = timely / total
    return {
        "total": total,
        "timely": timely,
        "slow": slow,
        "rate": rate,
        "threshold_hours": threshold_hours,
    }


def compute_low_quality_defect_rate_for_bi_scope(
    *,
    project_uuid: str = "",
    project_name: str = "",
    sprint_uuid: str = "",
    sprint_name: str = "",
    create_time_start: str = "",
    create_time_end: str = "",
    low_quality_value: str = BI_DEFECT_QUALITY_LOW,
) -> dict[str, int | float | None]:
    """低质量缺陷率 = 缺陷质量为「低」的数量 / 当前 BI 筛选缺陷总数。"""
    bundle = load_bi_scope_metric_bundle(
        project_uuid=project_uuid,
        project_name=project_name,
        sprint_uuid=sprint_uuid,
        sprint_name=sprint_name,
        create_time_start=create_time_start,
        create_time_end=create_time_end,
        low_quality_value=low_quality_value,
    )
    total = int(bundle["total"])
    low_quality = int(bundle["low_quality_count"])
    rate: float | None
    if total <= 0:
        rate = None
    else:
        rate = low_quality / total
    return {
        "total": total,
        "low_quality": low_quality,
        "rate": rate,
    }
