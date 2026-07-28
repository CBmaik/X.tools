from __future__ import annotations

import re
import sqlite3
from typing import Any

from components.alm.http.alm_filter_store import STATUS_LABEL_BY_CATEGORY
from components.alm.http.alm_table_helpers import format_test_plan_case_result_label
from components.alm.http.alm_test_plan_case_db import (
    ALM_TEST_PLAN_CASE_SNAPSHOT_TABLE,
    _ensure_test_plan_case_snapshots_table,
)
from components.alm.http.alm_test_plan_case_step_db import (
    ALM_TEST_PLAN_CASE_STEP_TABLE,
    _ensure_test_plan_case_step_table,
    ensure_test_plan_case_step_db_ready,
    format_actual_result_step_stats,
)
from components.alm.http.alm_test_plan_db import (
    ALM_TEST_PLAN_SNAPSHOT_TABLE,
    _ensure_test_plan_snapshots_table,
    _test_plan_snapshot_filter_clause,
)
from components.alm.http.alm_task_store import _latest_snapshot_row_clause
from components.alm.http.alm_task_db_sql import _create_time_ms_sql_expr

from .alm_data_tools import MAX_SAMPLE_ROWS, _db_available, format_timestamp_label

TEST_PLAN_AI_COLUMNS: tuple[str, ...] = (
    "plan_uuid",
    "plan_name",
    "owner_name",
    "assign_names",
    "status_name",
    "status_category",
    "project_name",
    "sprint_name",
    "passed_case_count",
    "failed_case_count",
    "blocked_case_count",
    "skipped_case_count",
    "todo_case_count",
    "plan_date_raw",
)

TEST_PLAN_CASE_AI_COLUMNS: tuple[str, ...] = (
    "plan_uuid",
    "plan_case_key",
    "case_uuid",
    "case_id",
    "case_name",
    "result",
    "executor_name",
    "assign_name",
    "priority_value",
    "module_path",
    "executed_time_raw",
    "note",
)

TEST_PLAN_STEP_AI_COLUMNS: tuple[str, ...] = (
    "step_index",
    "step_desc",
    "expected_result",
    "actual_result",
    "step_result",
)


def _connect_readonly() -> sqlite3.Connection:
    from components.alm.http.alm_task_db_schema import _connect

    conn = _connect()
    conn.row_factory = sqlite3.Row
    return conn


def _resolve_test_plan_load_kwargs(
    scope: dict[str, Any] | None,
    *,
    status_categories: list[str] | None = None,
    owner_names: list[str] | None = None,
    create_time_start: str = "",
    create_time_end: str = "",
) -> dict[str, Any]:
    status = status_categories
    names = owner_names
    uuids: list[str] | None = None
    start = create_time_start
    end = create_time_end
    if scope:
        if status is None:
            status = list(scope.get("status_categories") or [])
        if not names:
            names = list(scope.get("assign_names") or [])
        if not uuids:
            uuids = list(scope.get("assign_uuids") or [])
    kwargs: dict[str, Any] = {
        "status_categories": status or [],
        "create_time_start": start,
        "create_time_end": end,
    }
    if uuids:
        kwargs["owner_uuids"] = uuids
        kwargs["assign_uuids"] = uuids
    if names:
        kwargs["owner_names"] = names
        kwargs["assign_names"] = names
    return kwargs


def _plan_uuid_from_scope(scope: dict[str, Any] | None) -> str:
    if not scope:
        return ""
    for key in ("plan_uuid", "detail_plan_uuid"):
        token = str(scope.get(key) or "").strip()
        if token:
            return token
    return ""


def _plan_name_from_scope(scope: dict[str, Any] | None) -> str:
    if not scope:
        return ""
    return str(scope.get("detail_plan_name") or scope.get("plan_name") or "").strip()


def resolve_test_plan_by_name(
    plan_name: str,
    *,
    scope: dict[str, Any] | None = None,
    limit: int = 5,
) -> list[dict[str, str]]:
    """按名称模糊匹配测试计划，返回 plan_uuid / plan_name 列表。"""
    needle = str(plan_name or "").strip()
    if not needle:
        detail = _plan_uuid_from_scope(scope)
        if detail:
            name = _plan_name_from_scope(scope)
            return [{"plan_uuid": detail, "plan_name": name or detail}]
        return []

    ok, message = _db_available()
    if not ok:
        return []

    where, params = _test_plan_snapshot_filter_clause(
        **_resolve_test_plan_load_kwargs(scope)
    )
    where = f"{where} AND plan_name LIKE ?"
    params = list(params) + [f"%{needle}%"]

    matches: list[dict[str, str]] = []
    with _connect_readonly() as conn:
        _ensure_test_plan_snapshots_table(conn)
        rows = conn.execute(
            f"""
            SELECT plan_uuid, plan_name
            FROM {ALM_TEST_PLAN_SNAPSHOT_TABLE}
            WHERE {where}
            ORDER BY
                CASE WHEN plan_name = ? THEN 0
                     WHEN plan_name LIKE ? THEN 1
                     ELSE 2 END,
                plan_name COLLATE NOCASE ASC
            LIMIT ?
            """,
            [*params, needle, f"{needle}%", max(1, min(limit, 10))],
        ).fetchall()
    for row in rows:
        token = str(row["plan_uuid"] or "").strip()
        if not token:
            continue
        matches.append(
            {
                "plan_uuid": token,
                "plan_name": str(row["plan_name"] or "").strip(),
            }
        )
    return matches


def _resolve_plan_uuid(
    *,
    plan_uuid: str = "",
    plan_name: str = "",
    scope: dict[str, Any] | None = None,
) -> tuple[str, str, str | None]:
    """返回 (plan_uuid, plan_name, error)。"""
    token = str(plan_uuid or "").strip() or _plan_uuid_from_scope(scope)
    if token:
        if not plan_name:
            matches = resolve_test_plan_by_name("", scope={"plan_uuid": token, **(scope or {})})
            if matches:
                return token, matches[0].get("plan_name", ""), None
        return token, str(plan_name or "").strip(), None

    name = str(plan_name or "").strip() or _plan_name_from_scope(scope)
    if not name:
        return "", "", "请指定测试计划名称，或在测试计划详情页提问。"

    matches = resolve_test_plan_by_name(name, scope=scope, limit=5)
    if not matches:
        return "", name, f"未找到名称含「{name}」的测试计划。"
    if len(matches) > 1 and not any(item.get("plan_name") == name for item in matches):
        labels = "、".join(item.get("plan_name", "") for item in matches[:3])
        return "", name, f"匹配到多个测试计划：{labels}，请说更完整的计划名称。"
    best = matches[0]
    return best.get("plan_uuid", ""), best.get("plan_name", name), None


def _format_plan_record(record: dict[str, Any]) -> dict[str, Any]:
    status_cat = str(record.get("status_category") or "").strip()
    status_label = str(record.get("status_name") or "").strip()
    if status_cat and not status_label:
        status_label = STATUS_LABEL_BY_CATEGORY.get(status_cat, status_cat)
    return {
        "plan_uuid": str(record.get("plan_uuid") or "").strip(),
        "plan_name": str(record.get("plan_name") or "").strip(),
        "owner_name": str(record.get("owner_name") or "").strip(),
        "assign_names": str(record.get("assign_names") or "").strip(),
        "status": status_label,
        "status_category": status_cat,
        "project_name": str(record.get("project_name") or "").strip(),
        "sprint_name": str(record.get("sprint_name") or "").strip(),
        "passed": str(record.get("passed_case_count") or "").strip(),
        "failed": str(record.get("failed_case_count") or "").strip(),
        "blocked": str(record.get("blocked_case_count") or "").strip(),
        "skipped": str(record.get("skipped_case_count") or "").strip(),
        "todo": str(record.get("todo_case_count") or "").strip(),
        "updated_at": str(record.get("plan_date_raw") or "").strip(),
    }


def _format_case_record(record: dict[str, Any], *, plan_name: str = "") -> dict[str, Any]:
    result_raw = str(record.get("result") or "").strip()
    return {
        "plan_uuid": str(record.get("plan_uuid") or "").strip(),
        "plan_name": plan_name,
        "plan_case_key": str(record.get("plan_case_key") or "").strip(),
        "case_uuid": str(record.get("case_uuid") or "").strip(),
        "case_id": str(record.get("case_id") or "").strip(),
        "case_name": str(record.get("case_name") or "").strip(),
        "result": format_test_plan_case_result_label(result_raw),
        "result_key": result_raw,
        "executor_name": str(record.get("executor_name") or "").strip(),
        "assign_name": str(record.get("assign_name") or "").strip(),
        "priority": str(record.get("priority_value") or "").strip(),
        "module_path": str(record.get("module_path") or "").strip(),
        "executed_time": str(record.get("executed_time_raw") or "").strip(),
        "note": str(record.get("note") or "").strip(),
    }


def _format_step_record(record: dict[str, Any]) -> dict[str, Any]:
    actual = str(record.get("actual_result") or "").strip()
    return {
        "step_index": str(record.get("step_index") or "").strip(),
        "step_desc": str(record.get("step_desc") or "").strip(),
        "expected_result": str(record.get("expected_result") or "").strip(),
        "actual_result": actual,
        "actual_filled": bool(actual),
        "step_result": str(record.get("step_result") or "").strip(),
    }


def _append_case_filters(
    clauses: list[str],
    params: list[Any],
    *,
    result_values: list[str] | None = None,
    executor_names: list[str] | None = None,
    keyword: str = "",
) -> None:
    results = [str(value).strip().lower() for value in (result_values or []) if str(value).strip()]
    if results:
        placeholders = ", ".join("?" * len(results))
        clauses.append(f"LOWER(COALESCE(result, '')) IN ({placeholders})")
        params.extend(results)

    executors = [str(value).strip() for value in (executor_names or []) if str(value).strip()]
    if executors:
        if len(executors) == 1:
            clauses.append("executor_name LIKE ?")
            params.append(f"%{executors[0]}%")
        else:
            placeholders = ", ".join("?" * len(executors))
            clauses.append(f"executor_name IN ({placeholders})")
            params.extend(executors)

    needle = str(keyword or "").strip()
    if needle:
        like = f"%{needle}%"
        clauses.append(
            "(case_name LIKE ? OR case_id LIKE ? OR note LIKE ? OR module_path LIKE ?)"
        )
        params.extend([like, like, like, like])


def _append_case_identifier_filter(
    clauses: list[str],
    params: list[Any],
    case_identifier: str,
) -> None:
    token = str(case_identifier or "").strip()
    if not token:
        return
    like = f"%{token}%"
    clauses.append(
        "(case_id LIKE ? OR case_name LIKE ? OR plan_case_key LIKE ? OR case_uuid LIKE ?)"
    )
    params.extend([like, like, like, like])


def query_test_plans(
    *,
    status_categories: list[str] | None = None,
    owner_names: list[str] | None = None,
    keyword: str = "",
    limit: int = MAX_SAMPLE_ROWS,
    scope: dict[str, Any] | None = None,
) -> dict[str, Any]:
    ok, message = _db_available()
    if not ok:
        return {"ok": False, "error": message}

    load_kwargs = _resolve_test_plan_load_kwargs(
        scope,
        status_categories=status_categories,
        owner_names=owner_names,
    )
    where, params = _test_plan_snapshot_filter_clause(**load_kwargs)
    if str(keyword or "").strip():
        like = f"%{str(keyword).strip()}%"
        where = f"{where} AND (plan_name LIKE ? OR project_name LIKE ? OR owner_name LIKE ?)"
        params = list(params) + [like, like, like]

    columns = ", ".join(TEST_PLAN_AI_COLUMNS)
    with _connect_readonly() as conn:
        _ensure_test_plan_snapshots_table(conn)
        total_row = conn.execute(
            f"SELECT COUNT(*) AS c FROM {ALM_TEST_PLAN_SNAPSHOT_TABLE} WHERE {where}",
            params,
        ).fetchone()
        total = int(total_row["c"] if total_row else 0)
        sample_limit = max(0, int(limit))
        samples: list[dict[str, Any]] = []
        if sample_limit > 0:
            rows = conn.execute(
                f"""
                SELECT {columns}
                FROM {ALM_TEST_PLAN_SNAPSHOT_TABLE}
                WHERE {where}
                ORDER BY {_create_time_ms_sql_expr("create_time_raw")} DESC, plan_name COLLATE NOCASE ASC
                LIMIT ?
                """,
                [*params, min(sample_limit, MAX_SAMPLE_ROWS)],
            ).fetchall()
            samples = [_format_plan_record(dict(row)) for row in rows]

    return {
        "ok": True,
        "dataset": "test_plans",
        "total": total,
        "samples": samples,
        "truncated": sample_limit > 0 and total > len(samples),
        "time_range_label": str((scope or {}).get("time_range_label") or "全库"),
    }


def query_test_plan_cases(
    *,
    plan_uuid: str = "",
    plan_name: str = "",
    result_values: list[str] | None = None,
    executor_names: list[str] | None = None,
    case_identifier: str = "",
    keyword: str = "",
    limit: int = MAX_SAMPLE_ROWS,
    scope: dict[str, Any] | None = None,
) -> dict[str, Any]:
    ok, message = _db_available()
    if not ok:
        return {"ok": False, "error": message}

    resolved_uuid, resolved_name, error = _resolve_plan_uuid(
        plan_uuid=plan_uuid,
        plan_name=plan_name,
        scope=scope,
    )
    if error:
        return {"ok": False, "error": error}

    clauses = ["plan_uuid = ?"]
    params: list[Any] = [resolved_uuid]
    _append_case_filters(
        clauses,
        params,
        result_values=result_values,
        executor_names=executor_names,
        keyword=keyword,
    )
    if case_identifier:
        _append_case_identifier_filter(clauses, params, case_identifier)

    where = " AND ".join(clauses)
    columns = ", ".join(TEST_PLAN_CASE_AI_COLUMNS)

    with _connect_readonly() as conn:
        _ensure_test_plan_case_snapshots_table(conn)
        total_row = conn.execute(
            f"SELECT COUNT(*) AS c FROM {ALM_TEST_PLAN_CASE_SNAPSHOT_TABLE} WHERE {where}",
            params,
        ).fetchone()
        total = int(total_row["c"] if total_row else 0)
        sample_limit = max(0, int(limit))
        samples: list[dict[str, Any]] = []
        if sample_limit > 0:
            rows = conn.execute(
                f"""
                SELECT {columns}
                FROM {ALM_TEST_PLAN_CASE_SNAPSHOT_TABLE}
                WHERE {where}
                ORDER BY executed_time_raw DESC, case_id COLLATE NOCASE ASC
                LIMIT ?
                """,
                [*params, min(sample_limit, MAX_SAMPLE_ROWS)],
            ).fetchall()
            samples = [
                _format_case_record(dict(row), plan_name=resolved_name)
                for row in rows
            ]

    return {
        "ok": True,
        "dataset": "test_plan_cases",
        "plan_uuid": resolved_uuid,
        "plan_name": resolved_name,
        "total": total,
        "samples": samples,
        "truncated": sample_limit > 0 and total > len(samples),
        "result_values": result_values or [],
    }


def query_test_plan_steps(
    *,
    plan_uuid: str = "",
    plan_name: str = "",
    case_identifier: str = "",
    limit: int = MAX_SAMPLE_ROWS,
    scope: dict[str, Any] | None = None,
) -> dict[str, Any]:
    ok, message = _db_available()
    if not ok:
        return {"ok": False, "error": message}

    resolved_uuid, resolved_name, error = _resolve_plan_uuid(
        plan_uuid=plan_uuid,
        plan_name=plan_name,
        scope=scope,
    )
    if error:
        return {"ok": False, "error": error}

    case_token = str(case_identifier or "").strip()
    if not case_token:
        return {"ok": False, "error": "请指定用例编号或名称以查询步骤详情。"}

    ensure_test_plan_case_step_db_ready()
    case_clauses = ["plan_uuid = ?"]
    case_params: list[Any] = [resolved_uuid]
    _append_case_identifier_filter(case_clauses, case_params, case_token)
    case_where = " AND ".join(case_clauses)

    with _connect_readonly() as conn:
        _ensure_test_plan_case_snapshots_table(conn)
        case_rows = conn.execute(
            f"""
            SELECT plan_case_key, case_uuid, case_id, case_name
            FROM {ALM_TEST_PLAN_CASE_SNAPSHOT_TABLE}
            WHERE {case_where}
            LIMIT 5
            """,
            case_params,
        ).fetchall()
        if not case_rows:
            return {
                "ok": False,
                "error": f"在计划「{resolved_name}」中未找到用例「{case_token}」。",
            }
        if len(case_rows) > 1:
            labels = "、".join(
                str(row["case_id"] or row["case_name"] or "").strip()
                for row in case_rows[:3]
            )
            return {
                "ok": False,
                "error": f"匹配到多个用例：{labels}，请说更具体的用例编号。",
            }

        case_row = case_rows[0]
        plan_case_key = str(case_row["plan_case_key"] or "").strip()
        case_id = str(case_row["case_id"] or "").strip()
        case_name = str(case_row["case_name"] or "").strip()

        _ensure_test_plan_case_step_table(conn)
        step_columns = ", ".join(["plan_case_key", *TEST_PLAN_STEP_AI_COLUMNS])
        step_rows = conn.execute(
            f"""
            SELECT {step_columns}
            FROM {ALM_TEST_PLAN_CASE_STEP_TABLE}
            WHERE plan_uuid = ? AND plan_case_key = ?
            ORDER BY CAST(step_index AS INTEGER) ASC, step_index ASC
            """,
            (resolved_uuid, plan_case_key),
        ).fetchall()

    steps = [_format_step_record(dict(row)) for row in step_rows]
    filled = sum(1 for step in steps if step.get("actual_filled"))
    total_steps = len(steps)
    sample_limit = max(0, int(limit))
    visible_steps = steps if sample_limit <= 0 else steps[: min(sample_limit, MAX_SAMPLE_ROWS)]

    return {
        "ok": True,
        "dataset": "test_plan_steps",
        "plan_uuid": resolved_uuid,
        "plan_name": resolved_name,
        "case_id": case_id,
        "case_name": case_name,
        "plan_case_key": plan_case_key,
        "total": total_steps,
        "actual_filled": filled,
        "actual_stats": format_actual_result_step_stats(filled=filled, total=total_steps),
        "samples": visible_steps,
        "truncated": sample_limit > 0 and total_steps > len(visible_steps),
        "all_actual_filled": total_steps > 0 and filled == total_steps,
    }


def aggregate_test_plans_by_status(
    *,
    status_categories: list[str] | None = None,
    scope: dict[str, Any] | None = None,
) -> dict[str, Any]:
    ok, message = _db_available()
    if not ok:
        return {"ok": False, "error": message}

    load_kwargs = _resolve_test_plan_load_kwargs(scope, status_categories=status_categories)
    where, params = _test_plan_snapshot_filter_clause(**load_kwargs)

    with _connect_readonly() as conn:
        _ensure_test_plan_snapshots_table(conn)
        total_row = conn.execute(
            f"SELECT COUNT(*) AS c FROM {ALM_TEST_PLAN_SNAPSHOT_TABLE} WHERE {where}",
            params,
        ).fetchone()
        total = int(total_row["c"] if total_row else 0)
        rows = conn.execute(
            f"""
            SELECT status_category, status_name, COUNT(*) AS c
            FROM {ALM_TEST_PLAN_SNAPSHOT_TABLE}
            WHERE {where}
            GROUP BY status_category, status_name
            ORDER BY c DESC
            """,
            params,
        ).fetchall()

    breakdown: dict[str, int] = {}
    items: list[dict[str, Any]] = []
    for row in rows:
        category = str(row["status_category"] or "").strip() or "unknown"
        label = str(row["status_name"] or "").strip() or STATUS_LABEL_BY_CATEGORY.get(category, category)
        count = int(row["c"] or 0)
        breakdown[category] = breakdown.get(category, 0) + count
        items.append({"name": label, "category": category, "count": count})

    return {
        "ok": True,
        "dataset": "test_plans",
        "total": total,
        "breakdown": breakdown,
        "items": items,
    }


def aggregate_test_plan_cases_by_result(
    *,
    plan_uuid: str = "",
    plan_name: str = "",
    scope: dict[str, Any] | None = None,
) -> dict[str, Any]:
    ok, message = _db_available()
    if not ok:
        return {"ok": False, "error": message}

    resolved_uuid, resolved_name, error = _resolve_plan_uuid(
        plan_uuid=plan_uuid,
        plan_name=plan_name,
        scope=scope,
    )
    if error and (plan_uuid or plan_name):
        return {"ok": False, "error": error}

    if resolved_uuid:
        where_parts = ["plan_uuid = ?"]
        params: list[Any] = [resolved_uuid]
    else:
        where_parts = ["1=1"]
        params = []

    where = " AND ".join(where_parts)
    with _connect_readonly() as conn:
        _ensure_test_plan_case_snapshots_table(conn)
        total_row = conn.execute(
            f"SELECT COUNT(*) AS c FROM {ALM_TEST_PLAN_CASE_SNAPSHOT_TABLE} WHERE {where}",
            params,
        ).fetchone()
        total = int(total_row["c"] if total_row else 0)
        rows = conn.execute(
            f"""
            SELECT LOWER(COALESCE(result, '')) AS result_key, COUNT(*) AS c
            FROM {ALM_TEST_PLAN_CASE_SNAPSHOT_TABLE}
            WHERE {where}
            GROUP BY LOWER(COALESCE(result, ''))
            ORDER BY c DESC
            """,
            params,
        ).fetchall()

    items = [
        {
            "name": format_test_plan_case_result_label(str(row["result_key"] or "")),
            "result_key": str(row["result_key"] or "").strip() or "todo",
            "count": int(row["c"] or 0),
        }
        for row in rows
    ]
    return {
        "ok": True,
        "dataset": "test_plan_cases",
        "plan_uuid": resolved_uuid,
        "plan_name": resolved_name,
        "total": total,
        "items": items,
    }


def aggregate_test_plans_by_metric(
    *,
    metric: str = "failed",
    top_n: int = 8,
    status_categories: list[str] | None = None,
    scope: dict[str, Any] | None = None,
) -> dict[str, Any]:
    ok, message = _db_available()
    if not ok:
        return {"ok": False, "error": message}

    metric_key = str(metric or "failed").strip().lower()
    column_map = {
        "failed": "failed_case_count",
        "passed": "passed_case_count",
        "blocked": "blocked_case_count",
        "skipped": "skipped_case_count",
        "todo": "todo_case_count",
    }
    column = column_map.get(metric_key, "failed_case_count")
    metric_labels = {
        "failed": "失败用例",
        "passed": "通过用例",
        "blocked": "阻塞用例",
        "skipped": "跳过用例",
        "todo": "未执行用例",
    }

    load_kwargs = _resolve_test_plan_load_kwargs(scope, status_categories=status_categories)
    where, params = _test_plan_snapshot_filter_clause(**load_kwargs)

    with _connect_readonly() as conn:
        _ensure_test_plan_snapshots_table(conn)
        rows = conn.execute(
            f"""
            SELECT plan_uuid, plan_name, {column} AS metric_value
            FROM {ALM_TEST_PLAN_SNAPSHOT_TABLE}
            WHERE {where}
            ORDER BY CAST(COALESCE({column}, '0') AS INTEGER) DESC,
                     plan_name COLLATE NOCASE ASC
            LIMIT ?
            """,
            [*params, max(1, min(int(top_n), 15))],
        ).fetchall()

    items = []
    for row in rows:
        count = int(re.sub(r"\D", "", str(row["metric_value"] or "0")) or "0")
        if count <= 0:
            continue
        items.append(
            {
                "plan_uuid": str(row["plan_uuid"] or "").strip(),
                "name": str(row["plan_name"] or "").strip(),
                "count": count,
            }
        )

    return {
        "ok": True,
        "dataset": "test_plans",
        "metric": metric_key,
        "metric_label": metric_labels.get(metric_key, metric_key),
        "items": items,
        "total_plans": len(items),
    }


def search_test_plan_cases(
    *,
    keyword: str,
    plan_uuid: str = "",
    plan_name: str = "",
    result_values: list[str] | None = None,
    limit: int = MAX_SAMPLE_ROWS,
    scope: dict[str, Any] | None = None,
) -> dict[str, Any]:
    needle = str(keyword or "").strip()
    if not needle:
        return {"ok": False, "error": "请提供搜索关键词。"}
    return query_test_plan_cases(
        plan_uuid=plan_uuid,
        plan_name=plan_name,
        result_values=result_values,
        keyword=needle,
        limit=limit,
        scope=scope,
    )


def count_test_plan_entities(scope: dict[str, Any] | None = None) -> dict[str, int]:
    """统计测试计划 / 用例 / 步骤快照数量。"""
    counts = {"test_plans": 0, "test_plan_cases": 0, "test_plan_steps": 0}
    try:
        with _connect_readonly() as conn:
            if _table_exists(conn, ALM_TEST_PLAN_SNAPSHOT_TABLE):
                clause = _latest_snapshot_row_clause(
                    ALM_TEST_PLAN_SNAPSHOT_TABLE, uuid_column="plan_uuid"
                )
                row = conn.execute(
                    f"SELECT COUNT(*) AS c FROM {ALM_TEST_PLAN_SNAPSHOT_TABLE} WHERE {clause}",
                ).fetchone()
                counts["test_plans"] = int(row["c"] if row else 0)
            if _table_exists(conn, ALM_TEST_PLAN_CASE_SNAPSHOT_TABLE):
                row = conn.execute(
                    f"SELECT COUNT(*) AS c FROM {ALM_TEST_PLAN_CASE_SNAPSHOT_TABLE}",
                ).fetchone()
                counts["test_plan_cases"] = int(row["c"] if row else 0)
            if _table_exists(conn, ALM_TEST_PLAN_CASE_STEP_TABLE):
                row = conn.execute(
                    f"SELECT COUNT(*) AS c FROM {ALM_TEST_PLAN_CASE_STEP_TABLE}",
                ).fetchone()
                counts["test_plan_steps"] = int(row["c"] if row else 0)
    except Exception:
        pass
    return counts


def _table_exists(conn: sqlite3.Connection, table: str) -> bool:
    row = conn.execute(
        "SELECT 1 FROM sqlite_master WHERE type = 'table' AND name = ?",
        (table,),
    ).fetchone()
    return row is not None


def _case_identifier_from_scope(scope: dict[str, Any] | None) -> str:
    if not scope:
        return ""
    for key in ("case_identifier", "detail_case_id"):
        token = str(scope.get(key) or "").strip()
        if token:
            return token
    return ""


def _plan_case_key_from_scope(scope: dict[str, Any] | None) -> str:
    if not scope:
        return ""
    return str(scope.get("detail_plan_case_key") or "").strip()


def _normalize_step_result_token(value: Any) -> str:
    token = str(value or "").strip().lower()
    if token in {"failed", "fail", "失败", "未通过"}:
        return "failed"
    if token in {"passed", "pass", "通过", "成功"}:
        return "passed"
    if token in {"blocked", "阻塞"}:
        return "blocked"
    return token


def _format_actual_result_record(
    step: dict[str, Any],
    *,
    case_id: str = "",
    case_name: str = "",
    plan_name: str = "",
) -> dict[str, Any]:
    actual = str(step.get("actual_result") or "").strip()
    step_result_raw = str(step.get("step_result") or "").strip()
    step_result_label = format_test_plan_case_result_label(step_result_raw)
    return {
        "case_id": case_id,
        "case_name": case_name,
        "plan_name": plan_name,
        "step_index": str(step.get("step_index") or "").strip(),
        "step_desc": str(step.get("step_desc") or "").strip(),
        "expected_result": str(step.get("expected_result") or "").strip(),
        "actual_result": actual,
        "actual_filled": bool(actual),
        "step_result": step_result_label,
        "step_result_key": _normalize_step_result_token(step_result_raw) or step_result_raw,
        "is_trivial_actual": actual in {"显示正确", "正确", "OK", "ok", "通过"},
    }


def _append_actual_result_filters(
    clauses: list[str],
    params: list[Any],
    *,
    actual_mode: str = "all",
    keyword: str = "",
    search_fields: list[str] | None = None,
    table_alias: str = "s",
) -> None:
    prefix = f"{table_alias}."
    mode = str(actual_mode or "all").strip().lower()
    if mode == "empty":
        clauses.append(f"TRIM(COALESCE({prefix}actual_result, '')) = ''")
    elif mode == "filled":
        clauses.append(f"TRIM(COALESCE({prefix}actual_result, '')) != ''")
    elif mode == "failed_step":
        clauses.append(
            f"(LOWER(COALESCE({prefix}step_result, '')) IN ('failed', 'fail') "
            f"OR {prefix}step_result LIKE '%失败%')"
        )
    elif mode == "non_trivial":
        clauses.append(f"TRIM(COALESCE({prefix}actual_result, '')) != ''")
        clauses.append(
            f"TRIM(COALESCE({prefix}actual_result, '')) NOT IN ('显示正确', '正确', 'OK', 'ok', '通过')"
        )

    needle = str(keyword or "").strip()
    if not needle:
        return
    fields = search_fields or ["actual_result", "step_desc", "expected_result"]
    allowed = {
        "actual_result": f"{prefix}actual_result",
        "step_desc": f"{prefix}step_desc",
        "expected_result": f"{prefix}expected_result",
    }
    columns = [allowed[name] for name in fields if name in allowed]
    if not columns:
        columns = list(allowed.values())
    like = f"%{needle}%"
    clauses.append("(" + " OR ".join(f"{column} LIKE ?" for column in columns) + ")")
    params.extend([like] * len(columns))


def query_actual_results(
    *,
    plan_uuid: str = "",
    plan_name: str = "",
    case_identifier: str = "",
    plan_case_key: str = "",
    actual_mode: str = "all",
    keyword: str = "",
    search_fields: list[str] | None = None,
    limit: int = MAX_SAMPLE_ROWS,
    scope: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """查询/搜索步骤级实际结果（可跨用例，支持未填/失败/关键词）。"""
    ok, message = _db_available()
    if not ok:
        return {"ok": False, "error": message}

    resolved_uuid, resolved_name, error = _resolve_plan_uuid(
        plan_uuid=plan_uuid,
        plan_name=plan_name,
        scope=scope,
    )
    if error:
        return {"ok": False, "error": error}

    case_token = str(case_identifier or "").strip() or _case_identifier_from_scope(scope)
    case_key = str(plan_case_key or "").strip() or _plan_case_key_from_scope(scope)

    ensure_test_plan_case_step_db_ready()
    clauses = [f"s.plan_uuid = ?"]
    params: list[Any] = [resolved_uuid]

    if case_key:
        clauses.append("s.plan_case_key = ?")
        params.append(case_key)
    elif case_token:
        like = f"%{case_token}%"
        clauses.append(
            "(c.case_id LIKE ? OR c.case_name LIKE ? OR c.plan_case_key LIKE ? OR c.case_uuid LIKE ?)"
        )
        params.extend([like, like, like, like])

    _append_actual_result_filters(
        clauses,
        params,
        actual_mode=actual_mode,
        keyword=keyword,
        search_fields=search_fields,
        table_alias="s",
    )
    where = " AND ".join(clauses)

    with _connect_readonly() as conn:
        _ensure_test_plan_case_step_table(conn)
        _ensure_test_plan_case_snapshots_table(conn)
        total_row = conn.execute(
            f"""
            SELECT COUNT(*) AS c
            FROM {ALM_TEST_PLAN_CASE_STEP_TABLE} s
            LEFT JOIN {ALM_TEST_PLAN_CASE_SNAPSHOT_TABLE} c
              ON c.plan_uuid = s.plan_uuid AND c.plan_case_key = s.plan_case_key
            WHERE {where}
            """,
            params,
        ).fetchone()
        total = int(total_row["c"] if total_row else 0)

        sample_limit = max(0, int(limit))
        samples: list[dict[str, Any]] = []
        if sample_limit > 0:
            rows = conn.execute(
                f"""
                SELECT s.step_index, s.step_desc, s.expected_result, s.actual_result, s.step_result,
                       c.case_id, c.case_name
                FROM {ALM_TEST_PLAN_CASE_STEP_TABLE} s
                LEFT JOIN {ALM_TEST_PLAN_CASE_SNAPSHOT_TABLE} c
                  ON c.plan_uuid = s.plan_uuid AND c.plan_case_key = s.plan_case_key
                WHERE {where}
                ORDER BY c.case_id COLLATE NOCASE ASC,
                         CAST(s.step_index AS INTEGER) ASC, s.step_index ASC
                LIMIT ?
                """,
                [*params, min(sample_limit, MAX_SAMPLE_ROWS)],
            ).fetchall()
            for row in rows:
                samples.append(
                    _format_actual_result_record(
                        dict(row),
                        case_id=str(row["case_id"] or "").strip(),
                        case_name=str(row["case_name"] or "").strip(),
                        plan_name=resolved_name,
                    )
                )

        filled_row = conn.execute(
            f"""
            SELECT
                SUM(CASE WHEN TRIM(COALESCE(s.actual_result, '')) != '' THEN 1 ELSE 0 END) AS filled,
                COUNT(*) AS total
            FROM {ALM_TEST_PLAN_CASE_STEP_TABLE} s
            LEFT JOIN {ALM_TEST_PLAN_CASE_SNAPSHOT_TABLE} c
              ON c.plan_uuid = s.plan_uuid AND c.plan_case_key = s.plan_case_key
            WHERE s.plan_uuid = ?
            """,
            (resolved_uuid,),
        ).fetchone()

    filled = int(filled_row["filled"] if filled_row else 0)
    all_steps = int(filled_row["total"] if filled_row else 0)

    return {
        "ok": True,
        "dataset": "actual_results",
        "plan_uuid": resolved_uuid,
        "plan_name": resolved_name,
        "case_identifier": case_token,
        "actual_mode": actual_mode,
        "keyword": keyword,
        "total": total,
        "plan_step_total": all_steps,
        "plan_actual_filled": filled,
        "plan_actual_stats": format_actual_result_step_stats(filled=filled, total=all_steps),
        "samples": samples,
        "truncated": sample_limit > 0 and total > len(samples),
    }


def analyze_actual_results(
    *,
    plan_uuid: str = "",
    plan_name: str = "",
    case_identifier: str = "",
    scope: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """分析计划/用例的实际结果填写与失败步骤描述。"""
    ok, message = _db_available()
    if not ok:
        return {"ok": False, "error": message}

    resolved_uuid, resolved_name, error = _resolve_plan_uuid(
        plan_uuid=plan_uuid,
        plan_name=plan_name,
        scope=scope,
    )
    if error:
        return {"ok": False, "error": error}

    case_token = str(case_identifier or "").strip() or _case_identifier_from_scope(scope)
    ensure_test_plan_case_step_db_ready()

    scope_clauses = ["s.plan_uuid = ?"]
    scope_params: list[Any] = [resolved_uuid]
    if case_token:
        like = f"%{case_token}%"
        scope_clauses.append(
            "(c.case_id LIKE ? OR c.case_name LIKE ? OR c.plan_case_key LIKE ?)"
        )
        scope_params.extend([like, like, like])
    scope_where = " AND ".join(scope_clauses)

    with _connect_readonly() as conn:
        _ensure_test_plan_case_step_table(conn)
        _ensure_test_plan_case_snapshots_table(conn)

        stats_row = conn.execute(
            f"""
            SELECT
                COUNT(*) AS total,
                SUM(CASE WHEN TRIM(COALESCE(s.actual_result, '')) != '' THEN 1 ELSE 0 END) AS filled,
                SUM(CASE WHEN TRIM(COALESCE(s.actual_result, '')) = '' THEN 1 ELSE 0 END) AS empty,
                SUM(CASE WHEN LOWER(COALESCE(s.step_result, '')) IN ('failed', 'fail')
                          OR s.step_result LIKE '%失败%' THEN 1 ELSE 0 END) AS failed_steps,
                SUM(CASE WHEN (LOWER(COALESCE(s.step_result, '')) IN ('failed', 'fail')
                               OR s.step_result LIKE '%失败%')
                          AND TRIM(COALESCE(s.actual_result, '')) != '' THEN 1 ELSE 0 END) AS failed_with_actual
            FROM {ALM_TEST_PLAN_CASE_STEP_TABLE} s
            LEFT JOIN {ALM_TEST_PLAN_CASE_SNAPSHOT_TABLE} c
              ON c.plan_uuid = s.plan_uuid AND c.plan_case_key = s.plan_case_key
            WHERE {scope_where}
            """,
            scope_params,
        ).fetchone()

        failed_rows = conn.execute(
            f"""
            SELECT s.step_index, s.step_desc, s.expected_result, s.actual_result, s.step_result,
                   c.case_id, c.case_name
            FROM {ALM_TEST_PLAN_CASE_STEP_TABLE} s
            LEFT JOIN {ALM_TEST_PLAN_CASE_SNAPSHOT_TABLE} c
              ON c.plan_uuid = s.plan_uuid AND c.plan_case_key = s.plan_case_key
            WHERE {scope_where}
              AND (LOWER(COALESCE(s.step_result, '')) IN ('failed', 'fail')
                   OR s.step_result LIKE '%失败%')
            ORDER BY c.case_id COLLATE NOCASE ASC, CAST(s.step_index AS INTEGER) ASC
            LIMIT 12
            """,
            scope_params,
        ).fetchall()

        notable_rows = conn.execute(
            f"""
            SELECT s.actual_result, COUNT(*) AS c
            FROM {ALM_TEST_PLAN_CASE_STEP_TABLE} s
            LEFT JOIN {ALM_TEST_PLAN_CASE_SNAPSHOT_TABLE} c
              ON c.plan_uuid = s.plan_uuid AND c.plan_case_key = s.plan_case_key
            WHERE {scope_where}
              AND TRIM(COALESCE(s.actual_result, '')) != ''
              AND TRIM(s.actual_result) NOT IN ('显示正确', '正确', 'OK', 'ok', '通过')
            GROUP BY s.actual_result
            ORDER BY c DESC, s.actual_result ASC
            LIMIT 10
            """,
            scope_params,
        ).fetchall()

        incomplete_cases = conn.execute(
            f"""
            SELECT c.case_id, c.case_name,
                   COUNT(*) AS total_steps,
                   SUM(CASE WHEN TRIM(COALESCE(s.actual_result, '')) = '' THEN 1 ELSE 0 END) AS empty_steps
            FROM {ALM_TEST_PLAN_CASE_STEP_TABLE} s
            JOIN {ALM_TEST_PLAN_CASE_SNAPSHOT_TABLE} c
              ON c.plan_uuid = s.plan_uuid AND c.plan_case_key = s.plan_case_key
            WHERE s.plan_uuid = ?
            GROUP BY c.case_id, c.case_name
            HAVING empty_steps > 0
            ORDER BY empty_steps DESC, c.case_id COLLATE NOCASE ASC
            LIMIT 8
            """,
            (resolved_uuid,),
        ).fetchall()

    total = int(stats_row["total"] if stats_row else 0)
    filled = int(stats_row["filled"] if stats_row else 0)
    empty = int(stats_row["empty"] if stats_row else 0)
    failed_steps = int(stats_row["failed_steps"] if stats_row else 0)
    failed_with_actual = int(stats_row["failed_with_actual"] if stats_row else 0)

    failed_samples = [
        _format_actual_result_record(
            dict(row),
            case_id=str(row["case_id"] or "").strip(),
            case_name=str(row["case_name"] or "").strip(),
            plan_name=resolved_name,
        )
        for row in failed_rows
    ]
    notable_actuals = [
        {"text": str(row["actual_result"] or "").strip(), "count": int(row["c"] or 0)}
        for row in notable_rows
        if str(row["actual_result"] or "").strip()
    ]
    incomplete = [
        {
            "case_id": str(row["case_id"] or "").strip(),
            "case_name": str(row["case_name"] or "").strip(),
            "total_steps": int(row["total_steps"] or 0),
            "empty_steps": int(row["empty_steps"] or 0),
        }
        for row in incomplete_cases
    ]

    insights: list[str] = []
    if total > 0:
        fill_pct = int(round(filled / total * 100))
        insights.append(f"共 {total} 个步骤，已填实际结果 {filled} 个（{fill_pct}%），未填 {empty} 个。")
    if failed_steps > 0:
        insights.append(
            f"失败步骤 {failed_steps} 个，其中 {failed_with_actual} 个填写了实际结果说明。"
        )
    if notable_actuals:
        top = notable_actuals[0]
        preview = top["text"][:48] + ("…" if len(top["text"]) > 48 else "")
        insights.append(f"非「显示正确」类实际结果以「{preview}」最多（{top['count']} 次）。")
    if incomplete:
        sample = incomplete[0]
        label = sample.get("case_id") or sample.get("case_name") or "—"
        insights.append(
            f"未填完实际结果的用例至少 {len(incomplete)} 个；"
            f"「{label}」尚有 {sample.get('empty_steps', 0)} 步未填。"
        )

    return {
        "ok": True,
        "dataset": "actual_results",
        "analysis": True,
        "plan_uuid": resolved_uuid,
        "plan_name": resolved_name,
        "case_identifier": case_token,
        "total": total,
        "filled": filled,
        "empty": empty,
        "failed_steps": failed_steps,
        "failed_with_actual": failed_with_actual,
        "actual_stats": format_actual_result_step_stats(filled=filled, total=total),
        "failed_samples": failed_samples,
        "notable_actuals": notable_actuals,
        "incomplete_cases": incomplete,
        "insights": insights,
    }


_ACTUAL_RESULT_TRIVIAL_PHRASES = frozenset(
    {"显示正确", "正确", "OK", "ok", "通过", "已通过", "正常", "无", "暂无", "N/A", "n/a"}
)


def aggregate_actual_result_terms(
    *,
    plan_uuid: str = "",
    plan_name: str = "",
    case_identifier: str = "",
    top_n: int = 15,
    scope: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """统计计划/用例步骤「实际结果」文本中的高频词语。"""
    from components.ai.alm_title_terms import aggregate_title_term_counts

    ok, message = _db_available()
    if not ok:
        return {"ok": False, "error": message}

    resolved_uuid, resolved_name, error = _resolve_plan_uuid(
        plan_uuid=plan_uuid,
        plan_name=plan_name,
        scope=scope,
    )
    if error:
        return {"ok": False, "error": error}

    case_token = str(case_identifier or "").strip() or _case_identifier_from_scope(scope)
    ensure_test_plan_case_step_db_ready()

    clauses = ["s.plan_uuid = ?", "TRIM(COALESCE(s.actual_result, '')) != ''"]
    params: list[Any] = [resolved_uuid]
    if case_token:
        like = f"%{case_token}%"
        clauses.append(
            "(c.case_id LIKE ? OR c.case_name LIKE ? OR c.plan_case_key LIKE ?)"
        )
        params.extend([like, like, like])
    clauses.append(
        "TRIM(s.actual_result) NOT IN ('显示正确', '正确', 'OK', 'ok', '通过', '已通过', '正常')"
    )
    where = " AND ".join(clauses)

    with _connect_readonly() as conn:
        _ensure_test_plan_case_step_table(conn)
        _ensure_test_plan_case_snapshots_table(conn)
        rows = conn.execute(
            f"""
            SELECT TRIM(s.actual_result) AS actual_result
            FROM {ALM_TEST_PLAN_CASE_STEP_TABLE} s
            LEFT JOIN {ALM_TEST_PLAN_CASE_SNAPSHOT_TABLE} c
              ON c.plan_uuid = s.plan_uuid AND c.plan_case_key = s.plan_case_key
            WHERE {where}
            """,
            params,
        ).fetchall()

    texts = [
        str(row["actual_result"] or "").strip()
        for row in rows
        if str(row["actual_result"] or "").strip() not in _ACTUAL_RESULT_TRIVIAL_PHRASES
    ]
    top_items, analyzed = aggregate_title_term_counts(texts, top_n=max(1, min(int(top_n), 20)))

    return {
        "ok": True,
        "dataset": "actual_results",
        "analysis": True,
        "term_analysis": True,
        "plan_uuid": resolved_uuid,
        "plan_name": resolved_name,
        "case_identifier": case_token,
        "total_steps_with_text": len(texts),
        "analyzed_steps": analyzed,
        "top_terms": top_items,
        "total": len(texts),
    }


def describe_test_plan_schema_for_ai() -> str:
    return (
        "测试计划：alm_test_plan_snapshots（plan_name、owner_name、status、"
        "passed/failed/blocked/skipped/todo 用例数、project_name）；"
        "计划用例：alm_test_plan_case_snapshots（case_id、case_name、result、"
        "executor_name、module_path、executed_time）；"
        "弹窗步骤：alm_test_plan_case_step_snapshots（step_desc、expected_result、"
        "actual_result、step_result）。实际结果可按用例/计划搜索、筛选未填/失败步骤并做文本分析。"
    )
