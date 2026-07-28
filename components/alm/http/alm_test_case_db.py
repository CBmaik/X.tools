from __future__ import annotations

import hashlib
import json
import os
import sqlite3
from datetime import datetime
from typing import Any

from .alm_filter_store import member_record_identity, normalize_member_record
from .alm_response_parse import (
    extract_test_case_snapshot_fields,
    pack_alm_task_row,
    task_priority_visual,
)
from .alm_task_db_schema import _connect, _ensure_columns
from .alm_task_db_sql import _append_keyword_filters
from .alm_task_db_sql import (
    _create_time_ms_sql_expr,
    _date_bound_ms,
    _latest_snapshot_row_clause,
    _member_record_from_assign_fields,
)
from .alm_ui_constants import AlmTaskRow

ALM_TEST_CASE_SNAPSHOT_TABLE = "alm_test_case_snapshots"

TEST_CASE_STRUCTURED_COLUMN_DEFS: dict[str, str] = {
    "case_key": "TEXT",
    "case_id": "TEXT",
    "case_name": "TEXT",
    "assign_uuid": "TEXT",
    "assign_name": "TEXT",
    "priority_uuid": "TEXT",
    "priority_value": "TEXT",
    "priority_bg_color": "TEXT",
    "priority_color": "TEXT",
    "type_uuid": "TEXT",
    "type_value": "TEXT",
    "create_time_raw": "TEXT",
    "update_time_raw": "TEXT",
    "library_uuid": "TEXT",
    "library_name": "TEXT",
}

_TEST_CASE_COVERAGE_KEYS: tuple[str, ...] = (
    "case_uuid",
    "case_id",
    "case_name",
    "assign_name",
    "priority_value",
    "type_value",
    "create_time_raw",
    "update_time_raw",
)


def _canonical_json(value: Any) -> str:
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"))


def _content_hash(value: Any) -> str:
    return hashlib.sha256(_canonical_json(value).encode("utf-8")).hexdigest()


def _ensure_test_case_snapshots_table(conn: sqlite3.Connection) -> None:
    conn.execute(
        f"""
        CREATE TABLE IF NOT EXISTS {ALM_TEST_CASE_SNAPSHOT_TABLE} (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            case_uuid TEXT NOT NULL UNIQUE,
            case_key TEXT,
            content_hash TEXT NOT NULL,
            raw_json TEXT NOT NULL,
            fetched_at TEXT NOT NULL
        )
        """
    )
    _ensure_columns(conn, ALM_TEST_CASE_SNAPSHOT_TABLE, TEST_CASE_STRUCTURED_COLUMN_DEFS)
    conn.execute(
        f"CREATE INDEX IF NOT EXISTS idx_alm_test_case_uuid "
        f"ON {ALM_TEST_CASE_SNAPSHOT_TABLE}(case_uuid)"
    )
    conn.execute(
        f"CREATE INDEX IF NOT EXISTS idx_alm_test_case_assign_uuid "
        f"ON {ALM_TEST_CASE_SNAPSHOT_TABLE}(assign_uuid)"
    )
    conn.execute(
        f"CREATE INDEX IF NOT EXISTS idx_alm_test_case_id "
        f"ON {ALM_TEST_CASE_SNAPSHOT_TABLE}(case_id)"
    )


def ensure_test_case_db_ready() -> None:
    with _connect() as conn:
        _ensure_test_case_snapshots_table(conn)
        conn.commit()


def _upsert_test_case_row(conn: sqlite3.Connection, case: dict[str, Any], *, fetched_at: str) -> str:
    case_uuid = str(case.get("uuid", "")).strip()
    if not case_uuid:
        return "skipped"

    digest = _content_hash(case)
    existing = conn.execute(
        f"SELECT content_hash FROM {ALM_TEST_CASE_SNAPSHOT_TABLE} WHERE case_uuid = ? LIMIT 1",
        (case_uuid,),
    ).fetchone()
    if existing is not None and str(existing[0] or "") == digest:
        return "skipped"
    existed = existing is not None

    fields = extract_test_case_snapshot_fields(case)
    columns = ["case_uuid", "case_key", "content_hash", "raw_json", "fetched_at"]
    values = [
        case_uuid,
        str(case.get("key", "")).strip(),
        digest,
        _canonical_json(case),
        fetched_at,
    ]
    for column in TEST_CASE_STRUCTURED_COLUMN_DEFS:
        columns.append(column)
        values.append(fields.get(column, ""))

    if existed:
        set_clause = ", ".join(f"{column} = ?" for column in columns[1:])
        conn.execute(
            f"UPDATE {ALM_TEST_CASE_SNAPSHOT_TABLE} SET {set_clause} WHERE case_uuid = ?",
            values[1:] + [case_uuid],
        )
        return "updated"

    placeholders = ", ".join("?" * len(columns))
    conn.execute(
        f"INSERT INTO {ALM_TEST_CASE_SNAPSHOT_TABLE} ({', '.join(columns)}) "
        f"VALUES ({placeholders})",
        values,
    )
    return "inserted"


def _summarize_test_case_coverage(conn: sqlite3.Connection) -> dict[str, Any]:
    total = int(
        conn.execute(f"SELECT COUNT(*) FROM {ALM_TEST_CASE_SNAPSHOT_TABLE}").fetchone()[0] or 0
    )
    missing: dict[str, int] = {}
    missing_rate: dict[str, float] = {}
    for key in _TEST_CASE_COVERAGE_KEYS:
        count = int(
            conn.execute(
                f"""
                SELECT COUNT(*) FROM {ALM_TEST_CASE_SNAPSHOT_TABLE}
                WHERE {key} IS NULL OR TRIM({key}) = ''
                """
            ).fetchone()[0]
            or 0
        )
        if count:
            missing[key] = count
            missing_rate[key] = count / total if total else 0.0
    return {"total": total, "missing": missing, "missing_rate": missing_rate}


def save_alm_test_case_snapshots(cases: list[dict[str, Any]]) -> dict[str, Any]:
    ensure_test_case_db_ready()
    fetched_at = datetime.now().isoformat(timespec="seconds")
    inserted = updated = skipped = 0

    with _connect() as conn:
        _ensure_test_case_snapshots_table(conn)
        for case in cases:
            if not isinstance(case, dict):
                skipped += 1
                continue
            outcome = _upsert_test_case_row(conn, case, fetched_at=fetched_at)
            if outcome == "inserted":
                inserted += 1
            elif outcome == "updated":
                updated += 1
            else:
                skipped += 1
        conn.commit()
        coverage = _summarize_test_case_coverage(conn)

    from .alm_task_db_schema import get_alm_task_db_path

    return {
        "inserted": inserted,
        "updated": updated,
        "skipped": skipped,
        "db_path": get_alm_task_db_path(),
        "field_coverage": coverage,
    }


def _test_case_snapshot_filter_clause(
    *,
    assign_uuids: list[str] | None = None,
    assign_names: list[str] | None = None,
    create_time_start: str = "",
    create_time_end: str = "",
    keyword: str = "",
) -> tuple[str, list[Any]]:
    clauses = [
        _latest_snapshot_row_clause(ALM_TEST_CASE_SNAPSHOT_TABLE, uuid_column="case_uuid"),
        "TRIM(COALESCE(case_name, '')) != ''",
    ]
    params: list[Any] = []

    create_time_ms = _create_time_ms_sql_expr("create_time_raw")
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
            str(value).strip() for value in (assign_names or []) if str(value).strip()
        ]
        if concrete_assign_names:
            placeholders = ", ".join("?" * len(concrete_assign_names))
            clauses.append(f"assign_name IN ({placeholders})")
            params.extend(concrete_assign_names)

    _append_keyword_filters(
        clauses,
        params,
        keyword=keyword,
        columns=("case_name", "case_id", "library_name", "assign_name"),
    )

    return " AND ".join(clauses), params


def _test_case_row_from_db_record(record: dict[str, str], raw_case: dict[str, Any] | None) -> AlmTaskRow:
    assign_name = str(record.get("assign_name", "")).strip()
    case_name = str(record.get("case_name", "")).strip()
    create_time = str(record.get("create_time_raw", "")).strip()
    type_value = str(record.get("type_value", "")).strip()
    library_name = str(record.get("library_name", "")).strip()
    priority_value = str(record.get("priority_value", "")).strip()
    priority_bg = str(record.get("priority_bg_color", "")).strip()
    priority_fg = str(record.get("priority_color", "")).strip()
    case_uuid = str(record.get("case_uuid", "")).strip()
    case_id = str(record.get("case_id", "")).strip()
    update_time = str(record.get("update_time_raw", "")).strip()

    if raw_case:
        parsed_value, parsed_bg, parsed_fg, _ = task_priority_visual(raw_case)
        if parsed_value:
            priority_value = parsed_value
        if not priority_bg:
            priority_bg = parsed_bg
        if not priority_fg:
            priority_fg = parsed_fg

    return pack_alm_task_row(
        assign_name,
        "",
        case_name,
        create_time,
        type_value,
        "",
        library_name,
        "",
        priority_value,
        priority_bg,
        priority_fg,
        case_uuid,
        tail=(case_id, "", "", "", update_time),
    )


def load_alm_test_case_table_rows(
    *,
    assign_uuids: list[str] | None = None,
    assign_names: list[str] | None = None,
    create_time_start: str = "",
    create_time_end: str = "",
    keyword: str = "",
) -> list[AlmTaskRow]:
    where_clause, params = _test_case_snapshot_filter_clause(
        assign_uuids=assign_uuids,
        assign_names=assign_names,
        create_time_start=create_time_start,
        create_time_end=create_time_end,
        keyword=keyword,
    )
    columns = ["case_uuid", *TEST_CASE_STRUCTURED_COLUMN_DEFS.keys(), "raw_json"]
    select_sql = ", ".join(columns)

    rows: list[AlmTaskRow] = []
    with _connect() as conn:
        _ensure_test_case_snapshots_table(conn)
        db_rows = conn.execute(
            f"""
            SELECT {select_sql}
            FROM {ALM_TEST_CASE_SNAPSHOT_TABLE}
            WHERE {where_clause}
            ORDER BY create_time_raw DESC, case_name COLLATE NOCASE ASC
            """,
            params,
        ).fetchall()

    for db_row in db_rows:
        record = {columns[index]: db_row[index] for index in range(len(columns))}
        raw_json = record.pop("raw_json", "")
        raw_case: dict[str, Any] | None = None
        try:
            parsed = json.loads(raw_json)
            if isinstance(parsed, dict):
                raw_case = parsed
        except (TypeError, json.JSONDecodeError):
            raw_case = None
        row = _test_case_row_from_db_record(record, raw_case)
        if row[2] or row[11]:
            rows.append(row)
    return rows


def load_test_case_assignee_member_cards(
    *,
    assign_uuids: list[str] | None = None,
    assign_names: list[str] | None = None,
    create_time_start: str = "",
    create_time_end: str = "",
) -> list[dict[str, Any]]:
    members: list[dict[str, Any]] = []
    seen: set[str] = set()
    where_clause, params = _test_case_snapshot_filter_clause(
        assign_uuids=assign_uuids,
        assign_names=assign_names,
        create_time_start=create_time_start,
        create_time_end=create_time_end,
    )

    with _connect() as conn:
        _ensure_test_case_snapshots_table(conn)
        db_rows = conn.execute(
            f"""
            SELECT assign_uuid, assign_name, COUNT(*) AS case_count
            FROM {ALM_TEST_CASE_SNAPSHOT_TABLE}
            WHERE {where_clause}
            GROUP BY assign_uuid, assign_name
            ORDER BY case_count DESC, assign_name COLLATE NOCASE ASC
            """,
            params,
        ).fetchall()

    for assign_uuid, assign_name, case_count in db_rows:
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
        members.append({**record, "task_count": int(case_count or 0)})
    return members
