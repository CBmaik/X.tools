from __future__ import annotations

import hashlib
import json
import sqlite3
from datetime import datetime
from typing import Any

from .alm_filter_store import member_record_identity, normalize_member_record
from .alm_response_parse import (
    build_alm_test_plan_row_tail,
    build_alm_test_plan_row_tail_from_snapshot,
    extract_test_plan_snapshot_fields,
    pack_alm_task_row,
)
from .alm_test_plan_case_step_db import enrich_test_plan_list_rows_with_step_stats
from .alm_task_db_schema import _connect, _ensure_columns
from .alm_task_db_sql import (
    _append_keyword_filters,
    _create_time_ms_sql_expr,
    _date_bound_ms,
    _latest_snapshot_row_clause,
    _member_record_from_assign_fields,
    _normalize_create_time_to_ms,
)
from .alm_ui_constants import AlmTaskRow

ALM_TEST_PLAN_SNAPSHOT_TABLE = "alm_test_plan_snapshots"

TEST_PLAN_STRUCTURED_COLUMN_DEFS: dict[str, str] = {
    "plan_key": "TEXT",
    "plan_name": "TEXT",
    "name_pinyin": "TEXT",
    "owner_uuid": "TEXT",
    "owner_name": "TEXT",
    "assign_uuids": "TEXT",
    "assign_names": "TEXT",
    "status_uuid": "TEXT",
    "status_name": "TEXT",
    "status_category": "TEXT",
    "plan_stage": "TEXT",
    "create_time_raw": "TEXT",
    "plan_date_raw": "TEXT",
    "project_uuid": "TEXT",
    "project_name": "TEXT",
    "project_key": "TEXT",
    "sprint_uuid": "TEXT",
    "sprint_name": "TEXT",
    "issue_type_uuid": "TEXT",
    "issue_type_name": "TEXT",
    "todo_case_count": "TEXT",
    "passed_case_count": "TEXT",
    "failed_case_count": "TEXT",
    "blocked_case_count": "TEXT",
    "skipped_case_count": "TEXT",
    "is_sample": "TEXT",
    "plan_reports_summary": "TEXT",
    "check_points_summary": "TEXT",
    "cases_list_synced_content_hash": "TEXT",
}

_TEST_PLAN_COVERAGE_KEYS: tuple[str, ...] = (
    "plan_uuid",
    "plan_name",
    "owner_name",
    "assign_names",
    "status_name",
    "plan_stage",
    "project_name",
    "passed_case_count",
)


def _canonical_json(value: Any) -> str:
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"))


def _content_hash(value: Any) -> str:
    return hashlib.sha256(_canonical_json(value).encode("utf-8")).hexdigest()


def _plan_list_content_hash(plan: dict[str, Any]) -> str:
    """仅对列表展示相关的结构化字段做 hash，避免 members 等 API 噪声导致误判变更。"""
    return _content_hash(extract_test_plan_snapshot_fields(plan))


def _migrate_test_plan_list_content_hashes(conn: sqlite3.Connection) -> None:
    """将 content_hash 从整包 raw_json 迁移为结构化列表字段 hash（一次性）。"""
    rows = conn.execute(
        f"""
        SELECT plan_uuid, content_hash, cases_list_synced_content_hash, raw_json
        FROM {ALM_TEST_PLAN_SNAPSHOT_TABLE}
        """
    ).fetchall()
    migrated = 0
    for plan_uuid, old_hash, old_synced, raw_json in rows:
        token = str(plan_uuid or "").strip()
        if not token or not raw_json:
            continue
        try:
            plan = json.loads(raw_json)
        except json.JSONDecodeError:
            continue
        if not isinstance(plan, dict):
            continue
        new_hash = _plan_list_content_hash(plan)
        old_hash = str(old_hash or "").strip()
        if new_hash == old_hash:
            continue
        old_synced = str(old_synced or "").strip()
        if old_synced == old_hash:
            new_synced = new_hash
        elif old_synced == new_hash:
            new_synced = new_hash
        else:
            new_synced = old_synced
        conn.execute(
            f"""
            UPDATE {ALM_TEST_PLAN_SNAPSHOT_TABLE}
            SET content_hash = ?, cases_list_synced_content_hash = ?
            WHERE plan_uuid = ?
            """,
            (new_hash, new_synced, token),
        )
        migrated += 1
    if migrated:
        from components.alm.support.alm_logger import global_logger

        global_logger.info(
            "[ALM Test Plan DB] migrated list content_hash rows=%s",
            migrated,
        )


def _ensure_test_plan_snapshots_table(conn: sqlite3.Connection) -> None:
    conn.execute(
        f"""
        CREATE TABLE IF NOT EXISTS {ALM_TEST_PLAN_SNAPSHOT_TABLE} (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            plan_uuid TEXT NOT NULL UNIQUE,
            content_hash TEXT NOT NULL,
            raw_json TEXT NOT NULL,
            fetched_at TEXT NOT NULL
        )
        """
    )
    _ensure_columns(conn, ALM_TEST_PLAN_SNAPSHOT_TABLE, TEST_PLAN_STRUCTURED_COLUMN_DEFS)
    _migrate_test_plan_list_content_hashes(conn)
    conn.execute(
        f"CREATE INDEX IF NOT EXISTS idx_alm_test_plan_uuid "
        f"ON {ALM_TEST_PLAN_SNAPSHOT_TABLE}(plan_uuid)"
    )
    conn.execute(
        f"CREATE INDEX IF NOT EXISTS idx_alm_test_plan_owner_uuid "
        f"ON {ALM_TEST_PLAN_SNAPSHOT_TABLE}(owner_uuid)"
    )
    conn.execute(
        f"CREATE INDEX IF NOT EXISTS idx_alm_test_plan_create_time "
        f"ON {ALM_TEST_PLAN_SNAPSHOT_TABLE}(create_time_raw)"
    )
    conn.execute(
        f"CREATE INDEX IF NOT EXISTS idx_alm_test_plan_plan_date "
        f"ON {ALM_TEST_PLAN_SNAPSHOT_TABLE}(plan_date_raw)"
    )


def ensure_test_plan_db_ready() -> None:
    with _connect() as conn:
        _ensure_test_plan_snapshots_table(conn)
        conn.commit()


def _upsert_test_plan_row(conn: sqlite3.Connection, plan: dict[str, Any], *, fetched_at: str) -> str:
    plan_uuid = str(plan.get("uuid", "")).strip()
    if not plan_uuid:
        return "skipped"

    digest = _plan_list_content_hash(plan)
    existing = conn.execute(
        f"""
        SELECT content_hash, cases_list_synced_content_hash
        FROM {ALM_TEST_PLAN_SNAPSHOT_TABLE}
        WHERE plan_uuid = ?
        LIMIT 1
        """,
        (plan_uuid,),
    ).fetchone()
    if existing is not None and str(existing[0] or "") == digest:
        return "skipped"
    existed = existing is not None
    preserved_cases_synced = str(existing[1] or "").strip() if existing is not None else ""

    fields = extract_test_plan_snapshot_fields(plan)
    columns = ["plan_uuid", "content_hash", "raw_json", "fetched_at"]
    values = [plan_uuid, digest, _canonical_json(plan), fetched_at]
    for column in TEST_PLAN_STRUCTURED_COLUMN_DEFS:
        columns.append(column)
        if column == "cases_list_synced_content_hash":
            values.append(preserved_cases_synced)
        else:
            values.append(fields.get(column, ""))

    if existed:
        set_clause = ", ".join(f"{column} = ?" for column in columns[1:])
        conn.execute(
            f"UPDATE {ALM_TEST_PLAN_SNAPSHOT_TABLE} SET {set_clause} WHERE plan_uuid = ?",
            values[1:] + [plan_uuid],
        )
        return "updated"

    placeholders = ", ".join("?" * len(columns))
    conn.execute(
        f"INSERT INTO {ALM_TEST_PLAN_SNAPSHOT_TABLE} ({', '.join(columns)}) "
        f"VALUES ({placeholders})",
        values,
    )
    return "inserted"


def _summarize_test_plan_coverage(conn: sqlite3.Connection) -> dict[str, Any]:
    total = int(
        conn.execute(f"SELECT COUNT(*) FROM {ALM_TEST_PLAN_SNAPSHOT_TABLE}").fetchone()[0] or 0
    )
    missing: dict[str, int] = {}
    missing_rate: dict[str, float] = {}
    for key in _TEST_PLAN_COVERAGE_KEYS:
        count = int(
            conn.execute(
                f"""
                SELECT COUNT(*) FROM {ALM_TEST_PLAN_SNAPSHOT_TABLE}
                WHERE {key} IS NULL OR TRIM({key}) = ''
                """
            ).fetchone()[0]
            or 0
        )
        if count:
            missing[key] = count
            missing_rate[key] = count / total if total else 0.0
    return {"total": total, "missing": missing, "missing_rate": missing_rate}


def _plan_case_list_sync_state(
    conn: sqlite3.Connection,
    plan_uuid: str,
) -> tuple[str, str] | None:
    token = str(plan_uuid or "").strip()
    if not token:
        return None
    row = conn.execute(
        f"""
        SELECT content_hash, cases_list_synced_content_hash
        FROM {ALM_TEST_PLAN_SNAPSHOT_TABLE}
        WHERE plan_uuid = ?
        LIMIT 1
        """,
        (token,),
    ).fetchone()
    if row is None:
        return None
    return str(row[0] or "").strip(), str(row[1] or "").strip()


def plan_needs_case_list_sync(plan_uuid: str) -> bool:
    """测试计划列表行未变更或已同步过用例详情分页时，无需再拉 plan-testcase-list。"""
    token = str(plan_uuid or "").strip()
    if not token:
        return False
    ensure_test_plan_db_ready()
    with _connect() as conn:
        _ensure_test_plan_snapshots_table(conn)
        state = _plan_case_list_sync_state(conn, token)
    if state is None:
        return True
    content_hash, synced_hash = state
    if not content_hash:
        return False
    return not synced_hash or synced_hash != content_hash


def filter_plans_needing_case_list_sync(plan_uuids: list[str]) -> list[str]:
    """仅保留列表数据已变更且尚未完成用例详情分页同步的计划。"""
    tokens = [str(value).strip() for value in plan_uuids if str(value).strip()]
    if not tokens:
        return []
    ensure_test_plan_db_ready()
    with _connect() as conn:
        _ensure_test_plan_snapshots_table(conn)
        rows = conn.execute(
            f"""
            SELECT plan_uuid, content_hash, cases_list_synced_content_hash
            FROM {ALM_TEST_PLAN_SNAPSHOT_TABLE}
            WHERE plan_uuid IN ({", ".join("?" * len(tokens))})
            """,
            tokens,
        ).fetchall()
    by_uuid = {
        str(row[0]): (str(row[1] or "").strip(), str(row[2] or "").strip())
        for row in rows
    }
    result: list[str] = []
    for token in tokens:
        state = by_uuid.get(token)
        if state is None:
            result.append(token)
            continue
        content_hash, synced_hash = state
        if content_hash and (not synced_hash or synced_hash != content_hash):
            result.append(token)
    return result


def mark_test_plan_case_list_synced(plan_uuid: str) -> None:
    """用例详情分页全部落库成功后，与当前计划列表 content_hash 对齐。"""
    token = str(plan_uuid or "").strip()
    if not token:
        return
    ensure_test_plan_db_ready()
    with _connect() as conn:
        _ensure_test_plan_snapshots_table(conn)
        state = _plan_case_list_sync_state(conn, token)
        if state is None:
            return
        content_hash, _ = state
        if not content_hash:
            return
        conn.execute(
            f"""
            UPDATE {ALM_TEST_PLAN_SNAPSHOT_TABLE}
            SET cases_list_synced_content_hash = ?
            WHERE plan_uuid = ?
            """,
            (content_hash, token),
        )
        conn.commit()


def save_alm_test_plan_snapshots(plans: list[dict[str, Any]]) -> dict[str, Any]:
    ensure_test_plan_db_ready()
    fetched_at = datetime.now().isoformat(timespec="seconds")
    inserted = updated = skipped = 0
    changed_plan_uuids: list[str] = []

    with _connect() as conn:
        _ensure_test_plan_snapshots_table(conn)
        for plan in plans:
            if not isinstance(plan, dict):
                skipped += 1
                continue
            plan_uuid = str(plan.get("uuid", "")).strip()
            outcome = _upsert_test_plan_row(conn, plan, fetched_at=fetched_at)
            if outcome == "inserted":
                inserted += 1
                if plan_uuid:
                    changed_plan_uuids.append(plan_uuid)
            elif outcome == "updated":
                updated += 1
                if plan_uuid:
                    changed_plan_uuids.append(plan_uuid)
            else:
                skipped += 1
        conn.commit()
        coverage = _summarize_test_plan_coverage(conn)
        case_list_sync_plan_uuids = filter_plans_needing_case_list_sync(changed_plan_uuids)

    from components.alm.support.alm_logger import global_logger
    from .alm_task_db_schema import get_alm_task_db_path

    if changed_plan_uuids or case_list_sync_plan_uuids:
        global_logger.info(
            "[ALM Test Plan DB] list persist changed=%s case_list_sync=%s skipped=%s",
            len(changed_plan_uuids),
            len(case_list_sync_plan_uuids),
            skipped,
        )

    return {
        "inserted": inserted,
        "updated": updated,
        "skipped": skipped,
        "changed_plan_uuids": changed_plan_uuids,
        "case_list_sync_plan_uuids": case_list_sync_plan_uuids,
        "db_path": get_alm_task_db_path(),
        "field_coverage": coverage,
    }


def _test_plan_snapshot_filter_clause(
    *,
    owner_uuids: list[str] | None = None,
    owner_names: list[str] | None = None,
    assign_uuids: list[str] | None = None,
    assign_names: list[str] | None = None,
    status_categories: list[str] | None = None,
    create_time_start: str = "",
    create_time_end: str = "",
    keyword: str = "",
    table_alias: str = "",
) -> tuple[str, list[Any]]:
    table = ALM_TEST_PLAN_SNAPSHOT_TABLE
    prefix = f"{table_alias}." if table_alias else ""
    id_column = f"{table_alias}.id" if table_alias else f"{table}.id"
    latest_clause = _latest_snapshot_row_clause(table, uuid_column="plan_uuid")
    if table_alias:
        latest_clause = latest_clause.replace(f"{table}.id", id_column)

    clauses = [
        latest_clause,
        f"TRIM(COALESCE({prefix}plan_name, '')) != ''",
    ]
    params: list[Any] = []

    # 测试计划列表按本地库 plan_date_raw（最后更新时间）筛选，而非 create_time_raw。
    plan_date_ms = _create_time_ms_sql_expr(f"{prefix}plan_date_raw")
    start_ms = _date_bound_ms(create_time_start, end=False)
    end_ms = _date_bound_ms(create_time_end, end=True)
    if start_ms is not None:
        clauses.append(f"({plan_date_ms} >= ?)")
        params.append(start_ms)
    if end_ms is not None:
        clauses.append(f"({plan_date_ms} <= ?)")
        params.append(end_ms)

    status_tokens = [str(value).strip() for value in (status_categories or []) if str(value).strip()]
    if status_tokens:
        placeholders = ", ".join("?" * len(status_tokens))
        clauses.append(f"{prefix}status_category IN ({placeholders})")
        params.extend(status_tokens)

    member_uuids = [
        str(value).strip()
        for value in (owner_uuids or []) + (assign_uuids or [])
        if str(value).strip() and not str(value).strip().startswith("$")
    ]
    seen_uuids: set[str] = set()
    unique_uuids: list[str] = []
    for token in member_uuids:
        if token in seen_uuids:
            continue
        seen_uuids.add(token)
        unique_uuids.append(token)
    if unique_uuids:
        owner_placeholders = ", ".join("?" * len(unique_uuids))
        assign_like_parts = [
            f"(',' || COALESCE({prefix}assign_uuids, '') || ',') LIKE ?"
        ] * len(unique_uuids)
        clauses.append(
            f"({prefix}owner_uuid IN ({owner_placeholders}) OR "
            f"{' OR '.join(assign_like_parts)})"
        )
        params.extend(unique_uuids)
        params.extend([f"%,{token},%" for token in unique_uuids])
    else:
        member_names = [
            str(value).strip()
            for value in (owner_names or []) + (assign_names or [])
            if str(value).strip()
        ]
        seen_names: set[str] = set()
        unique_names: list[str] = []
        for token in member_names:
            if token in seen_names:
                continue
            seen_names.add(token)
            unique_names.append(token)
        if unique_names:
            placeholders = ", ".join("?" * len(unique_names))
            clauses.append(
                f"({prefix}owner_name IN ({placeholders}) OR "
                f"{prefix}assign_names IN ({placeholders}))"
            )
            params.extend(unique_names)
            params.extend(unique_names)

    _append_keyword_filters(
        clauses,
        params,
        keyword=keyword,
        columns=(
            f"{prefix}plan_name",
            f"{prefix}project_name",
            f"{prefix}sprint_name",
            f"{prefix}owner_name",
            f"{prefix}assign_names",
        ),
    )

    return " AND ".join(clauses), params


def _test_plan_row_create_time_sort_key(row: AlmTaskRow) -> tuple[int, str]:
    create_raw = str(row[3] if len(row) > 3 else "").strip()
    ms = _normalize_create_time_to_ms(create_raw)
    if ms is None:
        return (0, str(row[2] if len(row) > 2 else "").casefold())
    return (-ms, str(row[2] if len(row) > 2 else "").casefold())


def sort_test_plan_rows_by_create_time(rows: list[AlmTaskRow]) -> list[AlmTaskRow]:
    """测试计划列表：按创建时间倒序（新→旧），同名次序按 plan_name。"""
    if len(rows) < 2:
        return list(rows)
    return sorted(rows, key=_test_plan_row_create_time_sort_key)


def _test_plan_row_from_db_record(record: dict[str, str], raw_plan: dict[str, Any] | None) -> AlmTaskRow:
    assign_names = str(record.get("assign_names", "")).strip()
    owner_name = str(record.get("owner_name", "")).strip()
    plan_name = str(record.get("plan_name", "")).strip()
    create_time = str(record.get("create_time_raw", "")).strip()
    status_label = str(record.get("status_name", "")).strip()
    status_category = str(record.get("status_category", "")).strip()
    project_name = str(record.get("project_name", "")).strip()
    sprint_name = str(record.get("sprint_name", "")).strip()
    plan_stage = str(record.get("plan_stage", "")).strip()
    plan_uuid = str(record.get("plan_uuid", "")).strip()
    row_tail = build_alm_test_plan_row_tail_from_snapshot(
        plan_date_raw=str(record.get("plan_date_raw", "")).strip(),
        issue_type_name=str(record.get("issue_type_name", "")).strip(),
        plan_reports_summary=str(record.get("plan_reports_summary", "")).strip(),
        check_points_summary=str(record.get("check_points_summary", "")).strip(),
        passed_case_count=str(record.get("passed_case_count", "")).strip(),
        failed_case_count=str(record.get("failed_case_count", "")).strip(),
        blocked_case_count=str(record.get("blocked_case_count", "")).strip(),
        skipped_case_count=str(record.get("skipped_case_count", "")).strip(),
        todo_case_count=str(record.get("todo_case_count", "")).strip(),
        raw_plan=raw_plan,
    )
    return pack_alm_task_row(
        assign_names,
        owner_name,
        plan_name,
        create_time,
        status_label,
        status_category,
        project_name,
        sprint_name,
        plan_stage,
        "",
        "",
        plan_uuid,
        tail=row_tail,
    )


def load_alm_test_plan_table_rows(
    *,
    owner_uuids: list[str] | None = None,
    owner_names: list[str] | None = None,
    assign_uuids: list[str] | None = None,
    assign_names: list[str] | None = None,
    status_categories: list[str] | None = None,
    create_time_start: str = "",
    create_time_end: str = "",
    keyword: str = "",
) -> list[AlmTaskRow]:
    where_clause, params = _test_plan_snapshot_filter_clause(
        owner_uuids=owner_uuids,
        owner_names=owner_names,
        assign_uuids=assign_uuids,
        assign_names=assign_names,
        status_categories=status_categories,
        create_time_start=create_time_start,
        create_time_end=create_time_end,
        keyword=keyword,
    )
    columns = ["plan_uuid", *TEST_PLAN_STRUCTURED_COLUMN_DEFS.keys(), "raw_json"]
    select_sql = ", ".join(columns)
    create_time_order = _create_time_ms_sql_expr("create_time_raw")

    rows: list[AlmTaskRow] = []
    with _connect() as conn:
        _ensure_test_plan_snapshots_table(conn)
        db_rows = conn.execute(
            f"""
            SELECT {select_sql}
            FROM {ALM_TEST_PLAN_SNAPSHOT_TABLE}
            WHERE {where_clause}
            ORDER BY {create_time_order} DESC, plan_name COLLATE NOCASE ASC
            """,
            params,
        ).fetchall()

    for db_row in db_rows:
        record = {columns[index]: db_row[index] for index in range(len(columns))}
        raw_json = record.pop("raw_json", "")
        raw_plan: dict[str, Any] | None = None
        try:
            parsed = json.loads(raw_json)
            if isinstance(parsed, dict):
                raw_plan = parsed
        except (TypeError, json.JSONDecodeError):
            raw_plan = None
        row = _test_plan_row_from_db_record(record, raw_plan)
        if row[2] or row[11]:
            rows.append(row)
    return enrich_test_plan_list_rows_with_step_stats(rows)


def load_test_plan_member_cards(
    *,
    owner_uuids: list[str] | None = None,
    owner_names: list[str] | None = None,
    assign_uuids: list[str] | None = None,
    assign_names: list[str] | None = None,
    status_categories: list[str] | None = None,
    create_time_start: str = "",
    create_time_end: str = "",
) -> list[dict[str, Any]]:
    members: list[dict[str, Any]] = []
    seen: set[str] = set()
    where_clause, params = _test_plan_snapshot_filter_clause(
        owner_uuids=owner_uuids,
        owner_names=owner_names,
        assign_uuids=assign_uuids,
        assign_names=assign_names,
        status_categories=status_categories,
        create_time_start=create_time_start,
        create_time_end=create_time_end,
    )

    with _connect() as conn:
        _ensure_test_plan_snapshots_table(conn)
        db_rows = conn.execute(
            f"""
            SELECT owner_uuid, owner_name, COUNT(*) AS plan_count
            FROM {ALM_TEST_PLAN_SNAPSHOT_TABLE}
            WHERE {where_clause}
            GROUP BY owner_uuid, owner_name
            ORDER BY plan_count DESC, owner_name COLLATE NOCASE ASC
            """,
            params,
        ).fetchall()

    for owner_uuid, owner_name, plan_count in db_rows:
        record = _member_record_from_assign_fields(
            str(owner_uuid or "").strip(),
            str(owner_name or "").strip(),
        )
        if record is None:
            continue
        record = normalize_member_record(record)
        identity = member_record_identity(record)
        if identity in seen:
            continue
        seen.add(identity)
        members.append({**record, "test_plan_count": int(plan_count or 0)})
    return members
