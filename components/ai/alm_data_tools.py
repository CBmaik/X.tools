from __future__ import annotations

import os
import re
import sqlite3
from datetime import datetime
from typing import Any

from components.alm.http.alm_filter_store import (
    STATUS_DONE,
    STATUS_IN_PROGRESS,
    STATUS_LABEL_BY_CATEGORY,
    STATUS_TO_DO,
)
from components.ai.alm_query_intent import AGGREGATE_DIMENSIONS
from components.ai.alm_snapshot_format import format_snapshot_record_for_ai
from components.alm.http.alm_task_store import (
    _latest_snapshot_row_clause,
    build_defect_snapshot_query,
    build_work_item_snapshot_query,
    count_latest_snapshots,
    describe_snapshot_schema_for_ai,
    fetch_latest_snapshots,
    get_alm_task_db_path,
    load_alm_defect_table_rows,
    load_alm_work_item_table_rows,
    load_defect_creator_member_cards,
    load_work_item_assignee_member_cards,
)

MAX_SAMPLE_ROWS = 10

_DB_OVERVIEW_CACHE: dict[str, Any] | None = None
_DB_OVERVIEW_CACHE_AT: float = 0.0
_DB_OVERVIEW_CACHE_TTL_SEC = 45.0


def invalidate_db_overview_cache() -> None:
    global _DB_OVERVIEW_CACHE, _DB_OVERVIEW_CACHE_AT
    _DB_OVERVIEW_CACHE = None
    _DB_OVERVIEW_CACHE_AT = 0.0
    invalidate_analysis_context_cache()
    from components.ai.alm_entity_resolver import invalidate_entity_catalog_cache

    invalidate_entity_catalog_cache()


_ANALYSIS_CONTEXT_CACHE: dict[tuple, tuple[float, dict[str, Any]]] = {}
_ANALYSIS_CONTEXT_CACHE_TTL_SEC = 45.0
_ANALYSIS_CONTEXT_CACHE_MAX_ENTRIES = 12


def invalidate_analysis_context_cache() -> None:
    _ANALYSIS_CONTEXT_CACHE.clear()


def _store_analysis_context_cache(cache_key: tuple, payload: dict[str, Any]) -> None:
    import time

    if len(_ANALYSIS_CONTEXT_CACHE) >= _ANALYSIS_CONTEXT_CACHE_MAX_ENTRIES:
        oldest_key = min(
            _ANALYSIS_CONTEXT_CACHE,
            key=lambda key: float(_ANALYSIS_CONTEXT_CACHE[key][0]),
        )
        _ANALYSIS_CONTEXT_CACHE.pop(oldest_key, None)
    _ANALYSIS_CONTEXT_CACHE[cache_key] = (time.monotonic(), dict(payload))


def _analysis_context_cache_key(
    *,
    status_categories: list[str] | None,
    sample_limit: int,
    deep: bool,
    scope: dict[str, Any] | None,
) -> tuple:
    scope_part = ()
    if scope:
        scope_part = (
            scope.get("dataset"),
            scope.get("tab_index"),
            tuple(scope.get("status_categories") or []),
            tuple(scope.get("assign_names") or []),
            str(scope.get("create_time_start", "")),
            str(scope.get("create_time_end", "")),
            str(scope.get("focused_member_name", "")),
        )
    return (
        tuple(status_categories or ()),
        int(sample_limit),
        bool(deep),
        scope_part,
    )


MAX_SNAPSHOT_SAMPLE_ROWS = 12


def format_sync_status_brief() -> str:
    overview = get_db_overview()
    if not overview.get("ok"):
        return "数据未同步"
    work = format_timestamp_label(str(overview.get("work_sync_at", "")))
    defect = format_timestamp_label(str(overview.get("defect_sync_at", "")))
    plan = format_timestamp_label(str(overview.get("test_plan_sync_at", "")))
    return f"工作项 {work} · 缺陷 {defect} · 测试计划 {plan}"


def _resolve_work_load_kwargs(
    scope: dict[str, Any] | None,
    *,
    status_categories: list[str] | None = None,
    assignee_names: list[str] | None = None,
    create_time_start: str = "",
    create_time_end: str = "",
) -> dict[str, Any]:
    status = status_categories
    names = assignee_names
    uuids: list[str] | None = None
    start = create_time_start
    end = create_time_end
    if scope:
        if status is None:
            status = scope.get("status_categories") or None
        if names is None:
            names = list(scope.get("assign_names") or []) or None
        if not names and scope.get("assign_uuids"):
            uuids = list(scope.get("assign_uuids") or [])
        if not start:
            start = str(scope.get("create_time_start", "")).strip()
        if not end:
            end = str(scope.get("create_time_end", "")).strip()
    return {
        "status_categories": status,
        "assign_names": names,
        "assign_uuids": uuids,
        "create_time_start": start,
        "create_time_end": end,
    }


def _resolve_defect_load_kwargs(
    scope: dict[str, Any] | None,
    *,
    status_categories: list[str] | None = None,
    assignee_names: list[str] | None = None,
    create_time_start: str = "",
    create_time_end: str = "",
) -> dict[str, Any]:
    work = _resolve_work_load_kwargs(
        scope,
        status_categories=status_categories,
        assignee_names=assignee_names,
        create_time_start=create_time_start,
        create_time_end=create_time_end,
    )
    return {
        "status_categories": work["status_categories"],
        "owner_names": work["assign_names"],
        "owner_uuids": work["assign_uuids"],
        "create_time_start": work["create_time_start"],
        "create_time_end": work["create_time_end"],
    }


def _member_display_name(record: dict[str, Any]) -> str:
    name = str(record.get("name") or "").strip()
    key = str(record.get("key") or "").strip()
    if name and key:
        return f"{name}({key})"
    return name or "（未指定负责人）"


def _short_member_name(name: str) -> str:
    text = str(name or "").strip()
    short = re.sub(r"\(\d+\)$", "", text).strip()
    return short or text


def _member_name_matches(display_name: str, focus: str) -> bool:
    short = _short_member_name(display_name)
    target = str(focus or "").strip()
    if not target:
        return False
    return target == short or target in display_name or display_name.startswith(f"{target}(")


def _workload_level(total: int, avg: float) -> str:
    if avg <= 0:
        return "—"
    ratio = total / avg
    if ratio >= 1.5:
        return "偏高"
    if ratio >= 1.1:
        return "中等偏上"
    if ratio >= 0.9:
        return "中等"
    if ratio >= 0.5:
        return "中等偏下"
    return "偏低"


def _scope_time_range_label(scope: dict[str, Any] | None) -> str:
    if not scope:
        return "全库"
    label = str(scope.get("time_range_label") or "").strip()
    if label:
        return label
    start = str(scope.get("create_time_start", "")).strip()
    end = str(scope.get("create_time_end", "")).strip()
    if start or end:
        from components.ai.alm_ui_context import format_time_range_label

        return format_time_range_label(start, end)
    return "全库"


def _sql_group_top(
    table: str,
    label_expr: str,
    where_clause: str,
    params: list[Any],
    *,
    top_n: int,
) -> tuple[int, list[dict[str, Any]]]:
    total = count_latest_snapshots(table, where_clause, params)
    if total <= 0:
        return 0, []
    with _connect_readonly() as conn:
        if not conn.execute(
            "SELECT 1 FROM sqlite_master WHERE type='table' AND name=?",
            (table,),
        ).fetchone():
            return 0, []
        rows = conn.execute(
            f"""
            SELECT {label_expr} AS label, COUNT(*) AS cnt
            FROM {table}
            WHERE {where_clause}
            GROUP BY label
            ORDER BY cnt DESC, label COLLATE NOCASE ASC
            LIMIT ?
            """,
            [*params, max(1, top_n)],
        ).fetchall()
    items = [
        {"name": str(label or "（未填）").strip() or "（未填）", "count": int(cnt or 0)}
        for label, cnt in rows
    ]
    return total, items


_MAX_TITLE_TERM_ROWS = 5000


def _fetch_snapshot_titles(
    table: str,
    where_clause: str,
    params: list[Any],
    *,
    max_rows: int = _MAX_TITLE_TERM_ROWS,
) -> tuple[int, list[str]]:
    total = count_latest_snapshots(table, where_clause, params)
    if total <= 0:
        return 0, []
    with _connect_readonly() as conn:
        if not conn.execute(
            "SELECT 1 FROM sqlite_master WHERE type='table' AND name=?",
            (table,),
        ).fetchone():
            return 0, []
        rows = conn.execute(
            f"""
            SELECT TRIM(task_name) AS title
            FROM {table}
            WHERE {where_clause} AND TRIM(COALESCE(task_name, '')) != ''
            LIMIT ?
            """,
            [*params, max(1, int(max_rows))],
        ).fetchall()
    titles = [str(row[0] or "").strip() for row in rows if str(row[0] or "").strip()]
    return total, titles


def aggregate_by_title_terms(
    dataset: str,
    *,
    status_categories: list[str] | None = None,
    top_n: int = 15,
    scope: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """统计快照标题中的高频词语。"""
    from components.ai.alm_title_terms import aggregate_title_term_counts

    ok, message = _db_available()
    if not ok:
        return {"ok": False, "error": message}

    if dataset == "defects":
        load_kwargs = _resolve_defect_load_kwargs(
            scope, status_categories=status_categories
        )
        where_clause, params = build_defect_snapshot_query(
            owner_uuids=load_kwargs.get("owner_uuids"),
            owner_names=load_kwargs.get("owner_names"),
            status_categories=load_kwargs.get("status_categories"),
            create_time_start=load_kwargs.get("create_time_start", ""),
            create_time_end=load_kwargs.get("create_time_end", ""),
        )
        table = "alm_defect_snapshots"
    else:
        load_kwargs = _resolve_work_load_kwargs(
            scope, status_categories=status_categories
        )
        where_clause, params = build_work_item_snapshot_query(
            assign_uuids=load_kwargs.get("assign_uuids"),
            assign_names=load_kwargs.get("assign_names"),
            status_categories=load_kwargs.get("status_categories"),
            create_time_start=load_kwargs.get("create_time_start", ""),
            create_time_end=load_kwargs.get("create_time_end", ""),
        )
        table = "alm_task_snapshots"

    total, titles = _fetch_snapshot_titles(table, where_clause, params)
    if total <= 0:
        return {
            "ok": True,
            "dataset": dataset,
            "total": 0,
            "titles_analyzed": 0,
            "top_terms": [],
            "time_range_label": _scope_time_range_label(scope),
            "truncated": False,
        }

    top_terms, analyzed = aggregate_title_term_counts(titles, top_n=max(1, min(20, int(top_n))))
    return {
        "ok": True,
        "dataset": dataset,
        "total": total,
        "titles_analyzed": analyzed,
        "top_terms": top_terms,
        "time_range_label": _scope_time_range_label(scope),
        "truncated": total > len(titles),
    }


def is_alm_db_available() -> tuple[bool, str]:
    """返回 (是否可用, 数据库路径或错误说明)。"""
    return _db_available()


def check_alm_db_has_records() -> tuple[bool, str | None]:
    """库文件存在但无快照数据时返回提示。"""
    ok, message = _db_available()
    if not ok:
        return False, f"【无法读取本地库】\n{message}"

    overview = get_db_overview()
    if not overview.get("ok"):
        return False, f"【无法读取本地库】\n{overview.get('error', '未知错误')}"

    work_total = int(overview.get("work_item_total") or 0)
    defect_total = int(overview.get("defect_total") or 0)
    if work_total <= 0 and defect_total <= 0:
        return (
            False,
            "【本地库暂无数据】\n"
            "数据库文件已存在，但还没有工作项或缺陷快照。请打开 ALM 页登录并点击同步后再提问。",
        )
    return True, None


def _db_available() -> tuple[bool, str]:
    path = get_alm_task_db_path()
    if not os.path.exists(path):
        return False, "本地数据库尚未生成，请先在 ALM 页面登录并同步任务数据。"
    return True, path


def _connect_readonly() -> sqlite3.Connection:
    from components.alm.http.alm_task_db_schema import _connect

    conn = _connect()
    conn.row_factory = sqlite3.Row
    return conn


def _table_exists(conn: sqlite3.Connection, table: str) -> bool:
    row = conn.execute(
        "SELECT 1 FROM sqlite_master WHERE type = 'table' AND name = ?",
        (table,),
    ).fetchone()
    return row is not None


def _count_latest(conn: sqlite3.Connection, table: str, *, uuid_column: str = "task_uuid") -> int:
    if not _table_exists(conn, table):
        return 0
    clause = _latest_snapshot_row_clause(table, uuid_column=uuid_column)
    row = conn.execute(f"SELECT COUNT(*) AS c FROM {table} WHERE {clause}").fetchone()
    return int(row["c"] if row else 0)


def _status_breakdown(conn: sqlite3.Connection, table: str, *, uuid_column: str = "task_uuid") -> dict[str, int]:
    if not _table_exists(conn, table):
        return {}
    clause = _latest_snapshot_row_clause(table, uuid_column=uuid_column)
    rows = conn.execute(
        f"""
        SELECT status_category, COUNT(*) AS c
        FROM {table}
        WHERE {clause}
        GROUP BY status_category
        """,
    ).fetchall()
    result: dict[str, int] = {}
    for row in rows:
        category = str(row["status_category"] or "").strip() or "unknown"
        result[category] = int(row["c"] or 0)
    return result


def _latest_fetched_at(conn: sqlite3.Connection, table: str, *, uuid_column: str = "task_uuid") -> str:
    if not _table_exists(conn, table):
        return ""
    clause = _latest_snapshot_row_clause(table, uuid_column=uuid_column)
    row = conn.execute(
        f"SELECT MAX(fetched_at) AS ts FROM {table} WHERE {clause}",
    ).fetchone()
    return str(row["ts"] if row else "").strip()


def _format_status_lines(breakdown: dict[str, int]) -> list[str]:
    lines: list[str] = []
    for category in (STATUS_TO_DO, STATUS_IN_PROGRESS, STATUS_DONE):
        count = breakdown.get(category, 0)
        if count <= 0:
            continue
        label = STATUS_LABEL_BY_CATEGORY.get(category, category)
        lines.append(f"  · {label}：{count} 条")
    for category, count in sorted(breakdown.items()):
        if category in {STATUS_TO_DO, STATUS_IN_PROGRESS, STATUS_DONE}:
            continue
        if count > 0:
            lines.append(f"  · {category}：{count} 条")
    return lines or ["  · （无状态分类数据）"]


def get_db_overview(*, force_refresh: bool = False) -> dict[str, Any]:
    global _DB_OVERVIEW_CACHE, _DB_OVERVIEW_CACHE_AT
    import time

    now = time.monotonic()
    if (
        not force_refresh
        and _DB_OVERVIEW_CACHE is not None
        and now - _DB_OVERVIEW_CACHE_AT < _DB_OVERVIEW_CACHE_TTL_SEC
    ):
        return dict(_DB_OVERVIEW_CACHE)

    ok, message = _db_available()
    if not ok:
        return {"ok": False, "error": message}

    with _connect_readonly() as conn:
        work_total = _count_latest(conn, "alm_task_snapshots")
        defect_total = _count_latest(conn, "alm_defect_snapshots")
        work_status = _status_breakdown(conn, "alm_task_snapshots")
        defect_status = _status_breakdown(conn, "alm_defect_snapshots")
        work_sync = _latest_fetched_at(conn, "alm_task_snapshots")
        defect_sync = _latest_fetched_at(conn, "alm_defect_snapshots")
        plan_total = _count_latest(conn, "alm_test_plan_snapshots", uuid_column="plan_uuid")
        plan_status = _status_breakdown(conn, "alm_test_plan_snapshots", uuid_column="plan_uuid")
        plan_sync = _latest_fetched_at(conn, "alm_test_plan_snapshots", uuid_column="plan_uuid")
        case_total = 0
        step_total = 0
        if _table_exists(conn, "alm_test_plan_case_snapshots"):
            row = conn.execute(
                "SELECT COUNT(*) AS c FROM alm_test_plan_case_snapshots"
            ).fetchone()
            case_total = int(row["c"] if row else 0)
        if _table_exists(conn, "alm_test_plan_case_step_snapshots"):
            row = conn.execute(
                "SELECT COUNT(*) AS c FROM alm_test_plan_case_step_snapshots"
            ).fetchone()
            step_total = int(row["c"] if row else 0)

    result = {
        "ok": True,
        "path": message,
        "work_item_total": work_total,
        "defect_total": defect_total,
        "work_status": work_status,
        "defect_status": defect_status,
        "work_sync_at": work_sync,
        "defect_sync_at": defect_sync,
        "test_plan_total": plan_total,
        "test_plan_status": plan_status,
        "test_plan_sync_at": plan_sync,
        "test_plan_case_total": case_total,
        "test_plan_step_total": step_total,
    }
    _DB_OVERVIEW_CACHE = result
    _DB_OVERVIEW_CACHE_AT = now
    return dict(result)


def get_snapshot_schema() -> dict[str, Any]:
    ok, message = _db_available()
    if not ok:
        return {"ok": False, "error": message}
    return {
        "ok": True,
        "schema": describe_snapshot_schema_for_ai(),
        "path": message,
    }


def _query_snapshots_once(
    dataset: str,
    *,
    status_categories: list[str] | None = None,
    assignee_names: list[str] | None = None,
    project_names: list[str] | None = None,
    sprint_names: list[str] | None = None,
    project_match_fuzzy: bool = False,
    sprint_match_fuzzy: bool = False,
    priority_values: list[str] | None = None,
    deadline_mode: str | None = None,
    keyword: str = "",
    search_fields: list[str] | None = None,
    select_fields: list[str] | None = None,
    limit: int = MAX_SNAPSHOT_SAMPLE_ROWS,
    scope: dict[str, Any] | None = None,
    entity_resolution: dict[str, Any] | None = None,
    enable_relaxation: bool = True,
) -> dict[str, Any]:
    """单次快照查询（含实体解析；可选零结果放宽）。"""
    from components.ai.alm_entity_resolver import resolve_snapshot_entities
    from components.ai.alm_query_relax import query_with_relaxation

    resolution = entity_resolution
    query_projects = list(project_names or [])
    query_sprints = list(sprint_names or [])
    query_assignees = list(assignee_names or [])
    fuzzy_project = project_match_fuzzy
    fuzzy_sprint = sprint_match_fuzzy

    if resolution is None and (query_projects or query_sprints or query_assignees):
        resolution = resolve_snapshot_entities(
            dataset,
            project_names=query_projects,
            sprint_names=query_sprints,
            assignee_names=query_assignees,
        )
    if resolution:
        if resolution.get("resolved_project_names"):
            query_projects = list(resolution["resolved_project_names"])
        if resolution.get("resolved_sprint_names"):
            query_sprints = list(resolution["resolved_sprint_names"])
        if resolution.get("resolved_assignee_names"):
            query_assignees = list(resolution["resolved_assignee_names"])
        if resolution.get("use_exact_match"):
            fuzzy_project = False
            fuzzy_sprint = False

    def _run(**overrides: Any) -> dict[str, Any]:
        params = {
            "dataset": dataset,
            "status_categories": status_categories,
            "assignee_names": query_assignees,
            "project_names": query_projects,
            "sprint_names": query_sprints,
            "project_match_fuzzy": fuzzy_project,
            "sprint_match_fuzzy": fuzzy_sprint,
            "priority_values": priority_values,
            "deadline_mode": deadline_mode,
            "keyword": keyword,
            "search_fields": search_fields,
            "select_fields": select_fields,
            "limit": limit,
            "scope": scope,
            "entity_resolution": resolution,
        }
        params.update(overrides)
        return _query_snapshots_core(**params)

    if enable_relaxation:
        base_kwargs = {
            "status_categories": status_categories,
            "assignee_names": query_assignees,
            "project_names": query_projects,
            "sprint_names": query_sprints,
            "project_match_fuzzy": fuzzy_project,
            "sprint_match_fuzzy": fuzzy_sprint,
            "priority_values": priority_values,
            "deadline_mode": deadline_mode,
            "keyword": keyword,
            "search_fields": search_fields,
            "select_fields": select_fields,
            "limit": limit,
            "scope": scope,
            "entity_resolution": resolution,
        }
        return query_with_relaxation(_run, kwargs=base_kwargs, entity_resolution=resolution)

    return _run()


def _query_snapshots_core(
    dataset: str,
    *,
    status_categories: list[str] | None = None,
    assignee_names: list[str] | None = None,
    project_names: list[str] | None = None,
    sprint_names: list[str] | None = None,
    project_match_fuzzy: bool = False,
    sprint_match_fuzzy: bool = False,
    priority_values: list[str] | None = None,
    deadline_mode: str | None = None,
    keyword: str = "",
    search_fields: list[str] | None = None,
    select_fields: list[str] | None = None,
    limit: int = MAX_SNAPSHOT_SAMPLE_ROWS,
    scope: dict[str, Any] | None = None,
    entity_resolution: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """从快照表读取全部结构化字段（核心实现，不含放宽重试）。"""
    from components.ai.alm_live_cache import try_query_live_snapshots

    live = try_query_live_snapshots(
        dataset,
        scope=scope,
        limit=limit,
        status_categories=status_categories,
        assignee_names=assignee_names,
    )
    explicit_assignees = [str(name).strip() for name in (assignee_names or []) if str(name).strip()]
    if live is not None and scope and scope.get("prefer_live_rows"):
        tab_index = scope.get("tab_index")
        from components.ai.alm_live_cache import _DATASET_TAB

        if tab_index == _DATASET_TAB.get(dataset) and int(live.get("total") or 0) > 0:
            if not explicit_assignees:
                return live
            scope_assignees = [
                str(name).strip() for name in (scope.get("assign_names") or []) if str(name).strip()
            ]
            if scope_assignees == explicit_assignees:
                return live

    ok, message = _db_available()
    if not ok:
        if live is not None:
            return live
        return {"ok": False, "error": message}

    is_defect = dataset == "defects"
    table = "alm_defect_snapshots" if is_defect else "alm_task_snapshots"
    if is_defect:
        load_kwargs = _resolve_defect_load_kwargs(
            scope,
            status_categories=status_categories,
            assignee_names=assignee_names,
        )
        where_clause, params = build_defect_snapshot_query(
            owner_uuids=load_kwargs.get("owner_uuids"),
            owner_names=load_kwargs.get("owner_names"),
            status_categories=load_kwargs.get("status_categories"),
            create_time_start=load_kwargs.get("create_time_start", ""),
            create_time_end=load_kwargs.get("create_time_end", ""),
            project_names=project_names,
            sprint_names=sprint_names,
            project_match_fuzzy=project_match_fuzzy,
            sprint_match_fuzzy=sprint_match_fuzzy,
            priority_values=priority_values,
            deadline_mode=deadline_mode,
            keyword=keyword,
            search_fields=search_fields,
        )
        assignee_key = "owner_names"
    else:
        load_kwargs = _resolve_work_load_kwargs(
            scope,
            status_categories=status_categories,
            assignee_names=assignee_names,
        )
        where_clause, params = build_work_item_snapshot_query(
            assign_uuids=load_kwargs.get("assign_uuids"),
            assign_names=load_kwargs.get("assign_names"),
            status_categories=load_kwargs.get("status_categories"),
            create_time_start=load_kwargs.get("create_time_start", ""),
            create_time_end=load_kwargs.get("create_time_end", ""),
            project_names=project_names,
            sprint_names=sprint_names,
            project_match_fuzzy=project_match_fuzzy,
            sprint_match_fuzzy=sprint_match_fuzzy,
            priority_values=priority_values,
            deadline_mode=deadline_mode,
            keyword=keyword,
            search_fields=search_fields,
        )
        assignee_key = "assign_names"

    row_limit = max(0, min(MAX_SNAPSHOT_SAMPLE_ROWS, int(limit)))
    total = count_latest_snapshots(table, where_clause, params)
    raw_rows = fetch_latest_snapshots(
        table,
        where_clause,
        params,
        limit=row_limit or 1,
    )
    samples = [format_snapshot_record_for_ai(row) for row in raw_rows[:row_limit]]
    payload = {
        "ok": True,
        "dataset": dataset,
        "total": total,
        "status_categories": load_kwargs.get("status_categories") or [],
        assignee_key: load_kwargs.get(assignee_key) or [],
        "project_names": project_names or [],
        "sprint_names": sprint_names or [],
        "priority_values": priority_values or [],
        "deadline_mode": str(deadline_mode or "").strip(),
        "keyword": str(keyword or "").strip(),
        "search_fields": search_fields or [],
        "select_fields": select_fields or [],
        "samples": samples,
        "truncated": row_limit > 0 and total > len(samples),
        "scope_applied": bool(scope),
        "schema_hint": describe_snapshot_schema_for_ai(),
    }
    if entity_resolution:
        payload["entity_resolution"] = entity_resolution
    return payload


def query_snapshots(
    dataset: str,
    *,
    status_categories: list[str] | None = None,
    assignee_names: list[str] | None = None,
    project_names: list[str] | None = None,
    sprint_names: list[str] | None = None,
    project_match_fuzzy: bool = False,
    sprint_match_fuzzy: bool = False,
    priority_values: list[str] | None = None,
    deadline_mode: str | None = None,
    keyword: str = "",
    search_fields: list[str] | None = None,
    select_fields: list[str] | None = None,
    limit: int = MAX_SNAPSHOT_SAMPLE_ROWS,
    scope: dict[str, Any] | None = None,
    enable_relaxation: bool = True,
) -> dict[str, Any]:
    """从快照表读取全部结构化字段，供自然语言问答与分析。"""
    return _query_snapshots_once(
        dataset,
        status_categories=status_categories,
        assignee_names=assignee_names,
        project_names=project_names,
        sprint_names=sprint_names,
        project_match_fuzzy=project_match_fuzzy,
        sprint_match_fuzzy=sprint_match_fuzzy,
        priority_values=priority_values,
        deadline_mode=deadline_mode,
        keyword=keyword,
        search_fields=search_fields,
        select_fields=select_fields,
        limit=limit,
        scope=scope,
        enable_relaxation=enable_relaxation,
    )


def query_work_items(
    *,
    status_categories: list[str] | None = None,
    assignee_names: list[str] | None = None,
    project_names: list[str] | None = None,
    sprint_names: list[str] | None = None,
    project_match_fuzzy: bool = False,
    sprint_match_fuzzy: bool = False,
    priority_values: list[str] | None = None,
    deadline_mode: str | None = None,
    keyword: str = "",
    search_fields: list[str] | None = None,
    select_fields: list[str] | None = None,
    limit: int = MAX_SAMPLE_ROWS,
    scope: dict[str, Any] | None = None,
) -> dict[str, Any]:
    result = query_snapshots(
        "work_items",
        status_categories=status_categories,
        assignee_names=assignee_names,
        project_names=project_names,
        sprint_names=sprint_names,
        project_match_fuzzy=project_match_fuzzy,
        sprint_match_fuzzy=sprint_match_fuzzy,
        priority_values=priority_values,
        deadline_mode=deadline_mode,
        keyword=keyword,
        search_fields=search_fields,
        select_fields=select_fields,
        limit=limit,
        scope=scope,
    )
    if result.get("ok"):
        result["assignee_names"] = result.get("assign_names") or []
    return result


def query_defects(
    *,
    status_categories: list[str] | None = None,
    assignee_names: list[str] | None = None,
    project_names: list[str] | None = None,
    sprint_names: list[str] | None = None,
    project_match_fuzzy: bool = False,
    sprint_match_fuzzy: bool = False,
    priority_values: list[str] | None = None,
    deadline_mode: str | None = None,
    keyword: str = "",
    search_fields: list[str] | None = None,
    select_fields: list[str] | None = None,
    limit: int = MAX_SAMPLE_ROWS,
    scope: dict[str, Any] | None = None,
) -> dict[str, Any]:
    result = query_snapshots(
        "defects",
        status_categories=status_categories,
        assignee_names=assignee_names,
        project_names=project_names,
        sprint_names=sprint_names,
        project_match_fuzzy=project_match_fuzzy,
        sprint_match_fuzzy=sprint_match_fuzzy,
        priority_values=priority_values,
        deadline_mode=deadline_mode,
        keyword=keyword,
        search_fields=search_fields,
        select_fields=select_fields,
        limit=limit,
        scope=scope,
    )
    if result.get("ok"):
        result["assignee_names"] = result.get("owner_names") or []
    return result


def query_scope_snapshot(scope: dict[str, Any] | None) -> dict[str, Any]:
    """按当前 UI 筛选范围统计（与 ALM 列表同源条件）。"""
    if not scope or not scope.get("supports_db_query"):
        return {
            "ok": False,
            "error": "当前页签暂不支持本地库查询。",
        }
    dataset = str(scope.get("dataset", "work_items"))
    if dataset == "defects":
        data = query_defects(scope=scope, limit=8)
    elif dataset == "test_plans":
        from .alm_test_plan_data_tools import query_test_plans

        data = query_test_plans(scope=scope, limit=8)
    elif dataset in {"test_plan_cases", "test_cases"}:
        from .alm_test_plan_data_tools import query_test_plan_cases

        data = query_test_plan_cases(scope=scope, limit=8)
    else:
        data = query_work_items(scope=scope, limit=8)
    if not data.get("ok"):
        return data
    return {
        "ok": True,
        "dataset": dataset,
        "tab_label": scope.get("tab_label", ""),
        "total": data.get("total", 0),
        "status_categories": data.get("status_categories", []),
        "samples": data.get("samples", []),
        "truncated": data.get("truncated", False),
    }


def aggregate_by_assignee(
    dataset: str,
    *,
    status_categories: list[str] | None = None,
    top_n: int = 5,
    scope: dict[str, Any] | None = None,
    person_role: str = "creator",
) -> dict[str, Any]:
    ok, message = _db_available()
    if not ok:
        return {"ok": False, "error": message}

    role = str(person_role or "creator").strip()
    if role not in {"creator", "assignee"}:
        role = "creator"

    if dataset == "defects":
        load_kwargs = _resolve_defect_load_kwargs(
            scope, status_categories=status_categories
        )
        if role == "creator":
            members = load_defect_creator_member_cards(**load_kwargs)
            where_clause, params = build_defect_snapshot_query(
                owner_uuids=load_kwargs.get("owner_uuids"),
                owner_names=load_kwargs.get("owner_names"),
                status_categories=load_kwargs.get("status_categories"),
                create_time_start=load_kwargs.get("create_time_start", ""),
                create_time_end=load_kwargs.get("create_time_end", ""),
            )
            total = count_latest_snapshots("alm_defect_snapshots", where_clause, params)
            top_assignees = [
                {
                    "name": _member_display_name(member),
                    "count": int(member.get("defect_count") or 0),
                }
                for member in members[: max(1, top_n)]
            ]
            return {
                "ok": True,
                "dataset": dataset,
                "total": total,
                "top_assignees": top_assignees,
                "person_role": role,
                "time_range_label": _scope_time_range_label(scope),
            }

        where_clause, params = build_defect_snapshot_query(
            owner_uuids=load_kwargs.get("owner_uuids"),
            owner_names=load_kwargs.get("owner_names"),
            status_categories=load_kwargs.get("status_categories"),
            create_time_start=load_kwargs.get("create_time_start", ""),
            create_time_end=load_kwargs.get("create_time_end", ""),
        )
        label_expr = """CASE
            WHEN TRIM(COALESCE(assign_name, '')) != '' THEN TRIM(assign_name)
            ELSE '（未指定负责人）'
        END"""
        table = "alm_defect_snapshots"
        total, top_assignees = _sql_group_top(
            table,
            label_expr,
            where_clause,
            params,
            top_n=top_n,
        )
        return {
            "ok": True,
            "dataset": dataset,
            "total": total,
            "top_assignees": top_assignees,
            "person_role": role,
            "time_range_label": _scope_time_range_label(scope),
        }
    else:
        load_kwargs = _resolve_work_load_kwargs(
            scope, status_categories=status_categories
        )
        members = load_work_item_assignee_member_cards(**load_kwargs)
        total = count_latest_snapshots(
            "alm_task_snapshots",
            *build_work_item_snapshot_query(
                assign_uuids=load_kwargs.get("assign_uuids"),
                assign_names=load_kwargs.get("assign_names"),
                status_categories=load_kwargs.get("status_categories"),
                create_time_start=load_kwargs.get("create_time_start", ""),
                create_time_end=load_kwargs.get("create_time_end", ""),
            ),
        )
        top_assignees = [
            {
                "name": _member_display_name(member),
                "count": int(member.get("task_count") or 0),
            }
            for member in members[: max(1, top_n)]
        ]
        return {
            "ok": True,
            "dataset": dataset,
            "total": total,
            "top_assignees": top_assignees,
            "time_range_label": _scope_time_range_label(scope),
        }


def aggregate_by_dimension(
    dataset: str,
    dimension: str,
    *,
    status_categories: list[str] | None = None,
    top_n: int = 8,
    scope: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """按字段维度聚合（类型/优先级/项目/迭代/状态等）。"""
    ok, message = _db_available()
    if not ok:
        return {"ok": False, "error": message}

    dim_key = str(dimension or "").strip()
    spec = AGGREGATE_DIMENSIONS.get(dim_key)
    if not spec:
        return {"ok": False, "error": f"不支持的分析维度: {dim_key}"}

    allowed = spec.get("datasets", "both")
    if allowed == "defects" and dataset != "defects":
        dataset = "defects"
    elif allowed == "work_items" and dataset != "work_items":
        dataset = "work_items"

    if dataset == "defects":
        load_kwargs = _resolve_defect_load_kwargs(
            scope, status_categories=status_categories
        )
        where_clause, params = build_defect_snapshot_query(
            owner_uuids=load_kwargs.get("owner_uuids"),
            owner_names=load_kwargs.get("owner_names"),
            status_categories=load_kwargs.get("status_categories"),
            create_time_start=load_kwargs.get("create_time_start", ""),
            create_time_end=load_kwargs.get("create_time_end", ""),
        )
        table = "alm_defect_snapshots"
    else:
        load_kwargs = _resolve_work_load_kwargs(
            scope, status_categories=status_categories
        )
        where_clause, params = build_work_item_snapshot_query(
            assign_uuids=load_kwargs.get("assign_uuids"),
            assign_names=load_kwargs.get("assign_names"),
            status_categories=load_kwargs.get("status_categories"),
            create_time_start=load_kwargs.get("create_time_start", ""),
            create_time_end=load_kwargs.get("create_time_end", ""),
        )
        table = "alm_task_snapshots"

    total, items = _sql_group_top(
        table,
        spec["expr"],
        where_clause,
        params,
        top_n=max(1, min(15, int(top_n))),
    )
    return {
        "ok": True,
        "dataset": dataset,
        "dimension": dim_key,
        "dimension_label": spec["label"],
        "total": total,
        "top_items": items,
        "time_range_label": _scope_time_range_label(scope),
    }


def search_items(
    dataset: str,
    keyword: str,
    *,
    status_categories: list[str] | None = None,
    project_names: list[str] | None = None,
    sprint_names: list[str] | None = None,
    project_match_fuzzy: bool = False,
    sprint_match_fuzzy: bool = False,
    priority_values: list[str] | None = None,
    deadline_mode: str | None = None,
    search_fields: list[str] | None = None,
    select_fields: list[str] | None = None,
    limit: int = MAX_SAMPLE_ROWS,
    scope: dict[str, Any] | None = None,
) -> dict[str, Any]:
    ok, message = _db_available()
    if not ok:
        return {"ok": False, "error": message}

    needle = str(keyword or "").strip()
    if not needle:
        return {"ok": False, "error": "搜索关键词不能为空"}

    load_kwargs = (
        _resolve_defect_load_kwargs(scope, status_categories=status_categories)
        if dataset == "defects"
        else _resolve_work_load_kwargs(scope, status_categories=status_categories)
    )
    table = "alm_defect_snapshots" if dataset == "defects" else "alm_task_snapshots"
    query_result = query_snapshots(
        dataset,
        status_categories=load_kwargs.get("status_categories"),
        assignee_names=load_kwargs.get("assign_names")
        if dataset != "defects"
        else load_kwargs.get("owner_names"),
        project_names=project_names,
        sprint_names=sprint_names,
        project_match_fuzzy=project_match_fuzzy,
        sprint_match_fuzzy=sprint_match_fuzzy,
        priority_values=priority_values,
        deadline_mode=deadline_mode,
        keyword=needle,
        search_fields=search_fields,
        select_fields=select_fields,
        limit=max(limit, MAX_SNAPSHOT_SAMPLE_ROWS),
        scope=scope,
    )
    if not query_result.get("ok"):
        return query_result
    total = int(query_result.get("total") or 0)
    samples = query_result.get("samples") or []
    row_limit = max(0, limit)
    return {
        "ok": True,
        "dataset": dataset,
        "keyword": keyword,
        "total": total,
        "status_categories": query_result.get("status_categories") or [],
        "samples": samples[:row_limit],
        "truncated": total > row_limit,
        "schema_hint": query_result.get("schema_hint") or describe_snapshot_schema_for_ai(),
    }


def format_overview_report(data: dict[str, Any]) -> str:
    """将 get_db_overview 结果格式化为可读文本。"""
    work_lines = _format_status_lines(data.get("work_status", {}))
    defect_lines = _format_status_lines(data.get("defect_status", {}))
    plan_lines = _format_status_lines(data.get("test_plan_status", {}))
    return "\n".join(
        [
            "【本地 ALM 数据库概览】",
            f"工作项快照：{data['work_item_total']} 条（最近同步 {format_timestamp_label(data['work_sync_at'])}）",
            "状态分布：",
            *work_lines,
            "",
            f"缺陷快照：{data['defect_total']} 条（最近同步 {format_timestamp_label(data['defect_sync_at'])}）",
            "状态分布：",
            *defect_lines,
            "",
            f"测试计划快照：{data.get('test_plan_total', 0)} 条（最近同步 {format_timestamp_label(data.get('test_plan_sync_at', ''))}）",
            "状态分布：",
            *(plan_lines or ["  · （无状态分类数据）"]),
            "",
            f"计划用例明细：{data.get('test_plan_case_total', 0)} 条；弹窗步骤：{data.get('test_plan_step_total', 0)} 条",
            "",
            "说明：工作项/缺陷/测试计划统计基于每个 UUID 的最新一条快照。",
        ]
    )


def get_analysis_context(
    *,
    status_categories: list[str] | None = None,
    sample_limit: int = 6,
    scope: dict[str, Any] | None = None,
    deep: bool = False,
    focus_dataset: str | None = None,
    include_test_plans: bool = False,
    force_refresh: bool = False,
) -> dict[str, Any]:
    """汇总多维度数据；deep=True 时附加状态/优先级/负荷/对比、测试面、规则 insights 与建议。"""
    import time

    cache_key = _analysis_context_cache_key(
        status_categories=status_categories,
        sample_limit=sample_limit,
        deep=deep,
        scope=scope,
    )
    cache_key = f"{cache_key}|tp={int(include_test_plans)}"
    if not force_refresh:
        cached = _ANALYSIS_CONTEXT_CACHE.get(cache_key)
        if cached is not None:
            cached_at, payload = cached
            if time.monotonic() - cached_at < _ANALYSIS_CONTEXT_CACHE_TTL_SEC:
                return dict(payload)

    overview = get_db_overview()
    if not overview.get("ok"):
        return overview

    work_all = query_work_items(
        status_categories=status_categories, limit=sample_limit, scope=scope
    )
    defect_all = query_defects(
        status_categories=status_categories, limit=sample_limit, scope=scope
    )
    work_projects = aggregate_by_project(
        "work_items", status_categories=status_categories, top_n=5, scope=scope
    )
    defect_projects = aggregate_by_project(
        "defects", status_categories=status_categories, top_n=5, scope=scope
    )
    work_assignees = aggregate_by_assignee(
        "work_items", status_categories=status_categories, top_n=5, scope=scope
    )
    defect_person_agg = aggregate_by_assignee(
        "defects",
        status_categories=status_categories,
        top_n=5,
        scope=scope,
        person_role="creator",
    )
    defect_creators = defect_person_agg.get("top_assignees", [])
    scope_snapshot = query_scope_snapshot(scope) if scope else None

    work_total = int(overview.get("work_item_total") or 0)
    defect_total = int(overview.get("defect_total") or 0)
    work_status = overview.get("work_status") or {}
    defect_status = overview.get("defect_status") or {}
    work_in_progress = int(work_status.get(STATUS_IN_PROGRESS, 0))
    defect_in_progress = int(defect_status.get(STATUS_IN_PROGRESS, 0))

    base: dict[str, Any] = {
        "ok": True,
        "overview": {
            "work_item_total": work_total,
            "defect_total": defect_total,
            "work_status": work_status,
            "defect_status": defect_status,
            "work_sync_at": overview.get("work_sync_at"),
            "defect_sync_at": overview.get("defect_sync_at"),
            "test_plan_total": int(overview.get("test_plan_total") or 0),
            "test_plan_status": overview.get("test_plan_status") or {},
            "test_plan_sync_at": overview.get("test_plan_sync_at"),
            "test_plan_case_total": int(overview.get("test_plan_case_total") or 0),
            "test_plan_step_total": int(overview.get("test_plan_step_total") or 0),
        },
        "metrics": {
            "work_in_progress": work_in_progress,
            "defect_in_progress": defect_in_progress,
            "work_in_progress_ratio": round(work_in_progress / work_total, 3)
            if work_total
            else 0,
            "defect_in_progress_ratio": round(defect_in_progress / defect_total, 3)
            if defect_total
            else 0,
            "defect_to_work_ratio": round(defect_total / work_total, 3)
            if work_total
            else 0,
        },
        "work_projects": work_projects.get("top_projects", []),
        "defect_projects": defect_projects.get("top_projects", []),
        "work_assignees": work_assignees.get("top_assignees", []),
        "defect_creators": defect_creators,
        "defect_person_role": "creator",
        "defect_assignees": defect_creators,
        "work_samples": work_all.get("samples", []),
        "defect_samples": defect_all.get("samples", []),
        "status_filter": status_categories or scope.get("status_categories", [])
        if scope
        else [],
        "ui_scope_snapshot": scope_snapshot if scope_snapshot and scope_snapshot.get("ok") else None,
        "ui_scope_hint": scope.get("tab_label") if scope else "",
        "focused_member": str(scope.get("focused_member_name") or "").strip()
        if scope
        else "",
    }

    if focus_dataset in {"work_items", "defects"}:
        base["focus_dataset"] = focus_dataset

    if not deep:
        _store_analysis_context_cache(cache_key, base)
        return base

    if include_test_plans or int(overview.get("test_plan_total") or 0) > 0:
        from components.ai.alm_test_plan_data_tools import (
            aggregate_test_plans_by_metric,
            aggregate_test_plans_by_status,
        )

        plan_status = aggregate_test_plans_by_status(
            status_categories=status_categories,
            scope=scope,
        )
        failed_rank = aggregate_test_plans_by_metric(
            metric="failed",
            status_categories=status_categories,
            top_n=5,
            scope=scope,
        )
        base["test_plan_summary"] = {
            "total": int(overview.get("test_plan_total") or 0),
            "case_total": int(overview.get("test_plan_case_total") or 0),
            "step_total": int(overview.get("test_plan_step_total") or 0),
            "status_breakdown": plan_status.get("items") or [],
            "top_failed_plans": failed_rank.get("items") or [],
        }

    base["status_detail"] = {
        "work_items": aggregate_by_status(
            "work_items", status_categories=status_categories, scope=scope
        ).get("status_breakdown", []),
        "defects": aggregate_by_status(
            "defects", status_categories=status_categories, scope=scope
        ).get("status_breakdown", []),
    }
    base["priority_breakdown"] = {
        "work_items": aggregate_by_priority(
            "work_items", status_categories=status_categories, scope=scope
        ).get("top_priorities", []),
        "defects": aggregate_by_priority(
            "defects", status_categories=status_categories, scope=scope
        ).get("top_priorities", []),
    }
    base["member_workload"] = get_member_workload(
        status_categories=status_categories, scope=scope
    ).get("top_members", [])
    base["member_workload_defect_role"] = "creator"
    compare = compare_work_and_defect(
        status_categories=status_categories, scope=scope
    )
    if compare.get("ok"):
        base["work_defect_compare"] = {
            "work_items": compare.get("work_items"),
            "defects": compare.get("defects"),
            "comparison_notes": compare.get("comparison_notes", []),
        }
    base["field_metrics"] = get_snapshot_field_metrics(
        status_categories=status_categories,
        scope=scope,
    )
    base["schema_hint"] = describe_snapshot_schema_for_ai()
    from components.ai.alm_db_insights import (
        build_analysis_insights,
        build_defect_analysis_insights,
        build_recommended_actions,
        build_test_plan_insights,
    )

    if focus_dataset == "defects":
        base["insights"] = build_defect_analysis_insights(base)
    else:
        base["insights"] = build_analysis_insights(base)
        if base.get("test_plan_summary"):
            base["insights"].extend(build_test_plan_insights(base))
            base["insights"] = base["insights"][:10]
    base["recommended_actions"] = build_recommended_actions(base)
    base["analysis_depth"] = "deep"
    if focus_dataset in {"work_items", "defects"}:
        base["focus_dataset"] = focus_dataset
    _store_analysis_context_cache(cache_key, base)
    return base


def get_snapshot_field_metrics(
    *,
    status_categories: list[str] | None = None,
    scope: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """跨工作项/缺陷快照的字段覆盖度与工时、子任务、截止时间等指标。"""
    ok, message = _db_available()
    if not ok:
        return {"ok": False, "error": message}

    metrics: dict[str, Any] = {"ok": True}
    for dataset, table, builder, assign_kw in (
        (
            "work_items",
            "alm_task_snapshots",
            build_work_item_snapshot_query,
            "assign_names",
        ),
        (
            "defects",
            "alm_defect_snapshots",
            build_defect_snapshot_query,
            "owner_names",
        ),
    ):
        if dataset == "work_items":
            load_kwargs = _resolve_work_load_kwargs(scope, status_categories=status_categories)
            where_clause, params = builder(
                assign_uuids=load_kwargs.get("assign_uuids"),
                assign_names=load_kwargs.get("assign_names"),
                status_categories=load_kwargs.get("status_categories"),
                create_time_start=load_kwargs.get("create_time_start", ""),
                create_time_end=load_kwargs.get("create_time_end", ""),
            )
        else:
            load_kwargs = _resolve_defect_load_kwargs(scope, status_categories=status_categories)
            where_clause, params = builder(
                owner_uuids=load_kwargs.get("owner_uuids"),
                owner_names=load_kwargs.get(assign_kw),
                status_categories=load_kwargs.get("status_categories"),
                create_time_start=load_kwargs.get("create_time_start", ""),
                create_time_end=load_kwargs.get("create_time_end", ""),
            )
        total = count_latest_snapshots(table, where_clause, params)
        block: dict[str, Any] = {"total": total}
        if total <= 0:
            metrics[dataset] = block
            continue
        with _connect_readonly() as conn:
            if not _table_exists(conn, table):
                metrics[dataset] = block
                continue
            row = conn.execute(
                f"""
                SELECT
                    SUM(CASE WHEN TRIM(COALESCE(deadline, '')) != '' THEN 1 ELSE 0 END) AS with_deadline,
                    SUM(CASE WHEN CAST(COALESCE(sub_task_count, '0') AS INTEGER) > 0 THEN 1 ELSE 0 END) AS with_subtasks,
                    SUM(
                        CASE
                            WHEN CAST(COALESCE(sub_task_count, '0') AS INTEGER)
                                > CAST(COALESCE(sub_task_done_count, '0') AS INTEGER)
                            THEN 1 ELSE 0
                        END
                    ) AS open_subtasks,
                    SUM(CASE WHEN TRIM(COALESCE(total_manhour, '')) NOT IN ('', '0') THEN 1 ELSE 0 END) AS with_logged_hours,
                    SUM(CASE WHEN TRIM(COALESCE(remaining_manhour, '')) NOT IN ('', '0') THEN 1 ELSE 0 END) AS with_remaining_hours,
                    SUM(CASE WHEN TRIM(COALESCE(parent_uuid, '')) != '' THEN 1 ELSE 0 END) AS with_parent
                FROM {table}
                WHERE {where_clause}
                """,
                params,
            ).fetchone()
        if row:
            block.update(
                {
                    "with_deadline": int(row["with_deadline"] or 0),
                    "with_subtasks": int(row["with_subtasks"] or 0),
                    "open_subtasks": int(row["open_subtasks"] or 0),
                    "with_logged_hours": int(row["with_logged_hours"] or 0),
                    "with_remaining_hours": int(row["with_remaining_hours"] or 0),
                    "with_parent": int(row["with_parent"] or 0),
                }
            )
        metrics[dataset] = block
    return metrics


def aggregate_by_status(
    dataset: str,
    *,
    status_categories: list[str] | None = None,
    scope: dict[str, Any] | None = None,
) -> dict[str, Any]:
    ok, message = _db_available()
    if not ok:
        return {"ok": False, "error": message}

    if dataset == "defects":
        load_kwargs = _resolve_defect_load_kwargs(
            scope, status_categories=status_categories
        )
        where_clause, params = build_defect_snapshot_query(
            owner_uuids=load_kwargs.get("owner_uuids"),
            owner_names=load_kwargs.get("owner_names"),
            status_categories=load_kwargs.get("status_categories"),
            create_time_start=load_kwargs.get("create_time_start", ""),
            create_time_end=load_kwargs.get("create_time_end", ""),
        )
        table = "alm_defect_snapshots"
    else:
        load_kwargs = _resolve_work_load_kwargs(
            scope, status_categories=status_categories
        )
        where_clause, params = build_work_item_snapshot_query(
            assign_uuids=load_kwargs.get("assign_uuids"),
            assign_names=load_kwargs.get("assign_names"),
            status_categories=load_kwargs.get("status_categories"),
            create_time_start=load_kwargs.get("create_time_start", ""),
            create_time_end=load_kwargs.get("create_time_end", ""),
        )
        table = "alm_task_snapshots"

    total = count_latest_snapshots(table, where_clause, params)
    breakdown: list[dict[str, Any]] = []
    if total > 0:
        with _connect_readonly() as conn:
            rows = conn.execute(
                f"""
                SELECT status_category AS cat, COUNT(*) AS cnt
                FROM {table}
                WHERE {where_clause}
                GROUP BY status_category
                ORDER BY cnt DESC
                """,
                params,
            ).fetchall()
        breakdown = [
            {
                "category": str(cat or "unknown"),
                "label": STATUS_LABEL_BY_CATEGORY.get(str(cat or ""), str(cat or "unknown")),
                "count": int(cnt or 0),
            }
            for cat, cnt in rows
        ]
    return {
        "ok": True,
        "dataset": dataset,
        "total": total,
        "status_breakdown": breakdown,
    }


def count_defect_filter_share(
    *,
    defect_level_values: list[str] | None = None,
    priority_values: list[str] | None = None,
    status_categories: list[str] | None = None,
    scope: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """统计满足缺陷等级/优先级筛选的数量及占全部缺陷的比例。"""
    ok, message = _db_available()
    if not ok:
        return {"ok": False, "error": message}

    levels = [str(value).strip() for value in (defect_level_values or []) if str(value).strip()]
    priorities = [str(value).strip() for value in (priority_values or []) if str(value).strip()]
    if not levels and not priorities:
        return {"ok": False, "error": "未指定缺陷等级或优先级筛选条件。"}

    load_kwargs = _resolve_defect_load_kwargs(
        scope, status_categories=status_categories
    )
    base_where, base_params = build_defect_snapshot_query(
        owner_uuids=load_kwargs.get("owner_uuids"),
        owner_names=load_kwargs.get("owner_names"),
        status_categories=load_kwargs.get("status_categories"),
        create_time_start=load_kwargs.get("create_time_start", ""),
        create_time_end=load_kwargs.get("create_time_end", ""),
    )
    table = "alm_defect_snapshots"
    total = count_latest_snapshots(table, base_where, base_params)

    matched_where = base_where
    matched_params = list(base_params)
    filter_label = ""
    if levels:
        placeholders = ", ".join("?" * len(levels))
        matched_where = f"{matched_where} AND TRIM(COALESCE(defect_level_value, '')) IN ({placeholders})"
        matched_params.extend(levels)
        filter_label = "、".join(levels)
    if priorities:
        parts = [f"priority_value LIKE ?" for _ in priorities]
        matched_where = f"{matched_where} AND ({' OR '.join(parts)})"
        matched_params.extend([f"%{value}%" for value in priorities])
        priority_label = "、".join(priorities)
        filter_label = f"{filter_label} · {priority_label}" if filter_label else priority_label

    matched = count_latest_snapshots(table, matched_where, matched_params)
    ratio = round(matched / total, 4) if total > 0 else 0.0
    return {
        "ok": True,
        "dataset": "defects",
        "filter_label": filter_label,
        "defect_level_values": levels,
        "priority_values": priorities,
        "matched_count": matched,
        "total": total,
        "ratio": ratio,
        "ratio_percent": round(ratio * 100, 1) if total > 0 else 0.0,
        "time_range_label": _scope_time_range_label(scope),
    }


def aggregate_by_priority(
    dataset: str,
    *,
    status_categories: list[str] | None = None,
    top_n: int = 6,
    scope: dict[str, Any] | None = None,
) -> dict[str, Any]:
    ok, message = _db_available()
    if not ok:
        return {"ok": False, "error": message}

    label_expr = "COALESCE(NULLIF(TRIM(priority_value), ''), '（未填优先级）')"
    if dataset == "defects":
        load_kwargs = _resolve_defect_load_kwargs(
            scope, status_categories=status_categories
        )
        where_clause, params = build_defect_snapshot_query(
            owner_uuids=load_kwargs.get("owner_uuids"),
            owner_names=load_kwargs.get("owner_names"),
            status_categories=load_kwargs.get("status_categories"),
            create_time_start=load_kwargs.get("create_time_start", ""),
            create_time_end=load_kwargs.get("create_time_end", ""),
        )
        table = "alm_defect_snapshots"
    else:
        load_kwargs = _resolve_work_load_kwargs(
            scope, status_categories=status_categories
        )
        where_clause, params = build_work_item_snapshot_query(
            assign_uuids=load_kwargs.get("assign_uuids"),
            assign_names=load_kwargs.get("assign_names"),
            status_categories=load_kwargs.get("status_categories"),
            create_time_start=load_kwargs.get("create_time_start", ""),
            create_time_end=load_kwargs.get("create_time_end", ""),
        )
        table = "alm_task_snapshots"

    total, items = _sql_group_top(
        table,
        label_expr,
        where_clause,
        params,
        top_n=top_n,
    )
    return {
        "ok": True,
        "dataset": dataset,
        "total": total,
        "top_priorities": items,
    }


def _build_member_workload(
    scope: dict[str, Any] | None,
    *,
    status_categories: list[str] | None,
    top_n: int,
    focus_name: str | None = None,
) -> dict[str, Any]:
    work_kwargs = _resolve_work_load_kwargs(
        scope, status_categories=status_categories
    )
    defect_kwargs = _resolve_defect_load_kwargs(
        scope, status_categories=status_categories
    )
    merged: dict[str, dict[str, int]] = {}
    for member in load_work_item_assignee_member_cards(**work_kwargs):
        name = _member_display_name(member)
        bucket = merged.setdefault(name, {"work_count": 0, "defect_count": 0})
        bucket["work_count"] += int(member.get("task_count") or 0)
    for member in load_defect_creator_member_cards(**defect_kwargs):
        name = _member_display_name(member)
        bucket = merged.setdefault(name, {"work_count": 0, "defect_count": 0})
        bucket["defect_count"] += int(member.get("defect_count") or 0)

    items = [
        {
            "name": name,
            "work_count": counts["work_count"],
            "defect_count": counts["defect_count"],
            "total": counts["work_count"] + counts["defect_count"],
        }
        for name, counts in merged.items()
    ]
    items.sort(key=lambda item: (-item["total"], item["name"]))
    for rank, item in enumerate(items, start=1):
        item["rank"] = rank
    totals = [int(item["total"] or 0) for item in items]
    avg_total = round(sum(totals) / len(totals), 1) if totals else 0.0

    focused: dict[str, Any] | None = None
    focus = str(focus_name or "").strip()
    if focus:
        for rank, item in enumerate(items, start=1):
            if _member_name_matches(str(item.get("name") or ""), focus):
                focused = {
                    **item,
                    "rank": rank,
                    "short_name": _short_member_name(str(item.get("name") or "")),
                    "avg_total": avg_total,
                    "level": _workload_level(int(item.get("total") or 0), avg_total),
                }
                break

    display_items = items[: max(1, top_n)]
    if focused:
        focused_row = next(
            (item for item in items if _member_name_matches(str(item.get("name") or ""), focus)),
            None,
        )
        if focused_row and focused_row not in display_items:
            display_items = display_items[:-1] + [focused_row]

    return {
        "ok": True,
        "total_members": len(items),
        "top_members": display_items,
        "focused_member": focused,
        "focus_name": focus,
        "scope_relaxed": bool(scope and scope.get("scope_relaxed")),
    }


def get_member_workload(
    *,
    status_categories: list[str] | None = None,
    top_n: int = 8,
    focus_name: str | None = None,
    scope: dict[str, Any] | None = None,
) -> dict[str, Any]:
    ok, message = _db_available()
    if not ok:
        return {"ok": False, "error": message}

    return _build_member_workload(
        scope,
        status_categories=status_categories,
        top_n=top_n,
        focus_name=focus_name,
    )


def compare_work_and_defect(
    *,
    status_categories: list[str] | None = None,
    scope: dict[str, Any] | None = None,
) -> dict[str, Any]:
    work_status = aggregate_by_status(
        "work_items", status_categories=status_categories, scope=scope
    )
    defect_status = aggregate_by_status(
        "defects", status_categories=status_categories, scope=scope
    )
    if not work_status.get("ok") or not defect_status.get("ok"):
        return {
            "ok": False,
            "error": work_status.get("error") or defect_status.get("error"),
        }

    work_total = int(work_status.get("total") or 0)
    defect_total = int(defect_status.get("total") or 0)

    def _in_progress_count(payload: dict[str, Any]) -> int:
        for item in payload.get("status_breakdown") or []:
            if item.get("category") == STATUS_IN_PROGRESS:
                return int(item.get("count") or 0)
        return 0

    work_ip = _in_progress_count(work_status)
    defect_ip = _in_progress_count(defect_status)
    notes: list[str] = []
    if work_total and defect_total:
        ratio = round(defect_total / work_total, 3)
        notes.append(f"缺陷/工作项数量比约为 {ratio}。")
    if work_ip and defect_ip:
        if defect_ip / max(defect_total, 1) > work_ip / max(work_total, 1) + 0.15:
            notes.append("缺陷的进行中占比高于工作项，质量闭环压力更大。")
        elif work_ip / max(work_total, 1) > defect_ip / max(defect_total, 1) + 0.15:
            notes.append("工作项的进行中占比高于缺陷，交付推进更活跃。")

    return {
        "ok": True,
        "work_items": {
            "total": work_total,
            "in_progress": work_ip,
            "status_breakdown": work_status.get("status_breakdown"),
        },
        "defects": {
            "total": defect_total,
            "in_progress": defect_ip,
            "status_breakdown": defect_status.get("status_breakdown"),
        },
        "comparison_notes": notes,
    }


def aggregate_by_project(
    dataset: str,
    *,
    status_categories: list[str] | None = None,
    top_n: int = 5,
    scope: dict[str, Any] | None = None,
) -> dict[str, Any]:
    ok, message = _db_available()
    if not ok:
        return {"ok": False, "error": message}

    label_expr = "COALESCE(NULLIF(TRIM(project_name), ''), '（未填项目）')"
    if dataset == "defects":
        load_kwargs = _resolve_defect_load_kwargs(
            scope, status_categories=status_categories
        )
        where_clause, params = build_defect_snapshot_query(
            owner_uuids=load_kwargs.get("owner_uuids"),
            owner_names=load_kwargs.get("owner_names"),
            status_categories=load_kwargs.get("status_categories"),
            create_time_start=load_kwargs.get("create_time_start", ""),
            create_time_end=load_kwargs.get("create_time_end", ""),
        )
        table = "alm_defect_snapshots"
    else:
        load_kwargs = _resolve_work_load_kwargs(
            scope, status_categories=status_categories
        )
        where_clause, params = build_work_item_snapshot_query(
            assign_uuids=load_kwargs.get("assign_uuids"),
            assign_names=load_kwargs.get("assign_names"),
            status_categories=load_kwargs.get("status_categories"),
            create_time_start=load_kwargs.get("create_time_start", ""),
            create_time_end=load_kwargs.get("create_time_end", ""),
        )
        table = "alm_task_snapshots"

    total, items = _sql_group_top(
        table,
        label_expr,
        where_clause,
        params,
        top_n=top_n,
    )
    return {
        "ok": True,
        "dataset": dataset,
        "total": total,
        "top_projects": items,
    }


def format_timestamp_label(raw: str) -> str:
    text = str(raw or "").strip()
    if not text:
        return "未知"
    for fmt in ("%Y-%m-%d %H:%M:%S", "%Y-%m-%dT%H:%M:%S"):
        try:
            return datetime.strptime(text[:19], fmt).strftime("%Y-%m-%d %H:%M")
        except ValueError:
            continue
    return text[:16]
