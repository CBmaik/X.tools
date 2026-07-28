from __future__ import annotations

import hashlib
import json
import sqlite3
from datetime import datetime
from typing import Any

from .alm_response_parse import (
    alm_test_plan_case_dict_to_row,
    extract_test_plan_case_snapshot_fields,
    extract_testcase_field_option_maps,
)
from .alm_filter_store import member_record_identity, normalize_member_record
from .alm_task_db_schema import _connect, _ensure_columns
from .alm_task_db_sql import (
    _append_person_name_filters,
    _create_time_ms_sql_expr,
    _date_bound_ms,
    _member_record_from_assign_fields,
    normalize_alm_time_raw,
)
from .alm_test_plan_db import (
    ALM_TEST_PLAN_SNAPSHOT_TABLE,
    _ensure_test_plan_snapshots_table,
    _test_plan_snapshot_filter_clause,
)
from .alm_ui_constants import AlmTaskRow

ALM_TEST_PLAN_CASE_SNAPSHOT_TABLE = "alm_test_plan_case_snapshots"

TEST_PLAN_CASE_STRUCTURED_COLUMN_DEFS: dict[str, str] = {
    "plan_case_key": "TEXT",
    "in_case_uuid": "TEXT",
    "result": "TEXT",
    "note": "TEXT",
    "executed_time_raw": "TEXT",
    "executor_uuid": "TEXT",
    "executor_name": "TEXT",
    "case_uuid": "TEXT",
    "case_key": "TEXT",
    "case_id": "TEXT",
    "case_name": "TEXT",
    "name_pinyin": "TEXT",
    "condition": "TEXT",
    "desc": "TEXT",
    "path": "TEXT",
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
    "steps_synced_executed_time_raw": "TEXT",
    "library_uuid": "TEXT",
    "library_name": "TEXT",
    "field_config_uuid": "TEXT",
    "field_config_name": "TEXT",
    "module_uuid": "TEXT",
    "module_path": "TEXT",
    "related_wiki_pages_json": "TEXT",
}

_TEST_PLAN_CASE_COVERAGE_KEYS: tuple[str, ...] = (
    "plan_uuid",
    "plan_case_key",
    "case_uuid",
    "case_id",
    "case_name",
    "result",
    "executor_name",
    "assign_name",
    "priority_value",
    "type_value",
)


def _canonical_json(value: Any) -> str:
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"))


def _content_hash(value: Any) -> str:
    return hashlib.sha256(_canonical_json(value).encode("utf-8")).hexdigest()


def _ensure_test_plan_case_snapshots_table(conn: sqlite3.Connection) -> None:
    conn.execute(
        f"""
        CREATE TABLE IF NOT EXISTS {ALM_TEST_PLAN_CASE_SNAPSHOT_TABLE} (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            plan_uuid TEXT NOT NULL,
            plan_case_key TEXT NOT NULL,
            content_hash TEXT NOT NULL,
            raw_json TEXT NOT NULL,
            fetched_at TEXT NOT NULL,
            UNIQUE(plan_uuid, plan_case_key)
        )
        """
    )
    _ensure_columns(conn, ALM_TEST_PLAN_CASE_SNAPSHOT_TABLE, TEST_PLAN_CASE_STRUCTURED_COLUMN_DEFS)
    conn.execute(
        f"CREATE INDEX IF NOT EXISTS idx_alm_test_plan_case_plan_uuid "
        f"ON {ALM_TEST_PLAN_CASE_SNAPSHOT_TABLE}(plan_uuid)"
    )
    conn.execute(
        f"CREATE INDEX IF NOT EXISTS idx_alm_test_plan_case_case_uuid "
        f"ON {ALM_TEST_PLAN_CASE_SNAPSHOT_TABLE}(case_uuid)"
    )
    conn.execute(
        f"CREATE INDEX IF NOT EXISTS idx_alm_test_plan_case_result "
        f"ON {ALM_TEST_PLAN_CASE_SNAPSHOT_TABLE}(plan_uuid, result)"
    )
    conn.execute(
        f"CREATE INDEX IF NOT EXISTS idx_alm_test_plan_case_executor "
        f"ON {ALM_TEST_PLAN_CASE_SNAPSHOT_TABLE}(executor_uuid, executor_name)"
    )
    conn.execute(
        f"CREATE INDEX IF NOT EXISTS idx_alm_test_plan_case_executed_time "
        f"ON {ALM_TEST_PLAN_CASE_SNAPSHOT_TABLE}(executed_time_raw)"
    )


def ensure_test_plan_case_db_ready() -> None:
    with _connect() as conn:
        _ensure_test_plan_case_snapshots_table(conn)
        conn.commit()


def _delete_plan_cases(conn: sqlite3.Connection, plan_uuid: str) -> None:
    conn.execute(
        f"DELETE FROM {ALM_TEST_PLAN_CASE_SNAPSHOT_TABLE} WHERE plan_uuid = ?",
        (plan_uuid,),
    )


def _executed_time_token(value: Any) -> str:
    """最后执行时间归一化，便于比较是否需同步弹窗步骤。"""
    text = normalize_alm_time_raw(value)
    if text:
        return text
    raw = str(value or "").strip()
    if not raw or raw.lower() == "none":
        return ""
    return raw


def _case_needs_step_detail_sync(
    *,
    executed_time_raw: str,
    steps_synced_executed_time_raw: str,
) -> bool:
    """存在最后执行时间，且该时间尚未拉取过弹窗步骤详情。"""
    executed = _executed_time_token(executed_time_raw)
    if not executed:
        return False
    synced = _executed_time_token(steps_synced_executed_time_raw)
    return executed != synced


def mark_test_plan_case_steps_synced(
    plan_uuid: str,
    plan_case_key: str,
    *,
    executed_time_raw: str = "",
) -> None:
    """弹窗步骤落库成功后，记录已同步对应的最后执行时间。"""
    plan_token = str(plan_uuid or "").strip()
    case_key = str(plan_case_key or "").strip()
    if not plan_token or not case_key:
        return

    ensure_test_plan_case_db_ready()
    with _connect() as conn:
        _ensure_test_plan_case_snapshots_table(conn)
        executed = _executed_time_token(executed_time_raw)
        if not executed:
            row = conn.execute(
                f"""
                SELECT executed_time_raw
                FROM {ALM_TEST_PLAN_CASE_SNAPSHOT_TABLE}
                WHERE plan_uuid = ? AND plan_case_key = ?
                LIMIT 1
                """,
                (plan_token, case_key),
            ).fetchone()
            if row is None:
                return
            executed = _executed_time_token(row[0])
        if not executed:
            return
        conn.execute(
            f"""
            UPDATE {ALM_TEST_PLAN_CASE_SNAPSHOT_TABLE}
            SET steps_synced_executed_time_raw = ?
            WHERE plan_uuid = ? AND plan_case_key = ?
            """,
            (executed, plan_token, case_key),
        )
        conn.commit()


def filter_cases_needing_step_sync(
    plan_uuid: str,
    cases: list[dict[str, str]],
) -> list[dict[str, str]]:
    """从候选用例中筛出仍需拉取弹窗步骤的条目（防御性二次过滤）。"""
    plan_token = str(plan_uuid or "").strip()
    if not plan_token or not cases:
        return []

    keys = [
        str(item.get("plan_case_key", "")).strip()
        for item in cases
        if isinstance(item, dict) and str(item.get("plan_case_key", "")).strip()
    ]
    if not keys:
        return []

    placeholders = ", ".join("?" * len(keys))
    with _connect() as conn:
        _ensure_test_plan_case_snapshots_table(conn)
        rows = conn.execute(
            f"""
            SELECT plan_case_key, executed_time_raw, steps_synced_executed_time_raw
            FROM {ALM_TEST_PLAN_CASE_SNAPSHOT_TABLE}
            WHERE plan_uuid = ? AND plan_case_key IN ({placeholders})
            """,
            [plan_token, *keys],
        ).fetchall()

    sync_state = {
        str(row[0]): (str(row[1] or ""), str(row[2] or ""))
        for row in rows
    }
    filtered: list[dict[str, str]] = []
    for item in cases:
        if not isinstance(item, dict):
            continue
        case_key = str(item.get("plan_case_key", "")).strip()
        state = sync_state.get(case_key)
        if state is None:
            continue
        executed_raw, synced_raw = state
        if _case_needs_step_detail_sync(
            executed_time_raw=executed_raw,
            steps_synced_executed_time_raw=synced_raw,
        ):
            filtered.append(item)
    return filtered


def _upsert_test_plan_case_row(
    conn: sqlite3.Connection,
    plan_uuid: str,
    plan_case: dict[str, Any],
    *,
    fetched_at: str,
    field_maps: dict[str, dict[str, str]] | None = None,
) -> tuple[str, bool]:
    token = str(plan_uuid or "").strip()
    fields = extract_test_plan_case_snapshot_fields(plan_case, field_maps=field_maps)
    plan_case_key = fields.get("plan_case_key", "")
    if not token or not plan_case_key:
        return "skipped", False

    digest = _content_hash(plan_case)
    existing = conn.execute(
        f"""
        SELECT content_hash, executed_time_raw, steps_synced_executed_time_raw
        FROM {ALM_TEST_PLAN_CASE_SNAPSHOT_TABLE}
        WHERE plan_uuid = ? AND plan_case_key = ?
        LIMIT 1
        """,
        (token, plan_case_key),
    ).fetchone()
    if existing is not None and str(existing[0] or "") == digest:
        return "skipped", False
    existed = existing is not None
    preserved_steps_synced = str(existing[2] or "").strip() if existing is not None else ""

    new_executed = _executed_time_token(fields.get("executed_time_raw"))
    needs_step_sync = _case_needs_step_detail_sync(
        executed_time_raw=new_executed,
        steps_synced_executed_time_raw=preserved_steps_synced,
    )

    columns = ["plan_uuid", "plan_case_key", "content_hash", "raw_json", "fetched_at"]
    values: list[Any] = [token, plan_case_key, digest, _canonical_json(plan_case), fetched_at]
    for column in TEST_PLAN_CASE_STRUCTURED_COLUMN_DEFS:
        columns.append(column)
        if column == "steps_synced_executed_time_raw":
            values.append(preserved_steps_synced)
        else:
            values.append(fields.get(column, ""))

    if existed:
        set_clause = ", ".join(f"{column} = ?" for column in columns[2:])
        conn.execute(
            f"""
            UPDATE {ALM_TEST_PLAN_CASE_SNAPSHOT_TABLE}
            SET {set_clause}
            WHERE plan_uuid = ? AND plan_case_key = ?
            """,
            values[2:] + [token, plan_case_key],
        )
        return "updated", needs_step_sync

    placeholders = ", ".join("?" * len(columns))
    conn.execute(
        f"INSERT INTO {ALM_TEST_PLAN_CASE_SNAPSHOT_TABLE} ({', '.join(columns)}) "
        f"VALUES ({placeholders})",
        values,
    )
    return "inserted", needs_step_sync


def _summarize_test_plan_case_coverage(conn: sqlite3.Connection, plan_uuid: str) -> dict[str, Any]:
    token = str(plan_uuid or "").strip()
    if not token:
        return {"total": 0, "missing": {}, "missing_rate": {}}

    total = int(
        conn.execute(
            f"SELECT COUNT(*) FROM {ALM_TEST_PLAN_CASE_SNAPSHOT_TABLE} WHERE plan_uuid = ?",
            (token,),
        ).fetchone()[0]
        or 0
    )
    missing: dict[str, int] = {}
    missing_rate: dict[str, float] = {}
    for key in _TEST_PLAN_CASE_COVERAGE_KEYS:
        count = int(
            conn.execute(
                f"""
                SELECT COUNT(*) FROM {ALM_TEST_PLAN_CASE_SNAPSHOT_TABLE}
                WHERE plan_uuid = ?
                  AND ({key} IS NULL OR TRIM({key}) = '')
                """,
                (token,),
            ).fetchone()[0]
            or 0
        )
        if count:
            missing[key] = count
            missing_rate[key] = count / total if total else 0.0
    return {"total": total, "missing": missing, "missing_rate": missing_rate}


def _repair_invalid_executed_time_from_raw_json(
    conn: sqlite3.Connection,
    plan_uuid: str,
) -> int:
    """详情合并曾把 executed_time_raw 写成 'None'；从列表 raw_json 恢复有效执行时间。"""
    token = str(plan_uuid or "").strip()
    if not token:
        return 0
    rows = conn.execute(
        f"""
        SELECT plan_case_key, raw_json
        FROM {ALM_TEST_PLAN_CASE_SNAPSHOT_TABLE}
        WHERE plan_uuid = ?
          AND TRIM(COALESCE(executed_time_raw, '')) IN ('', 'None', 'none')
        """,
        (token,),
    ).fetchall()
    fixed = 0
    for plan_case_key, raw_json in rows:
        try:
            parsed = json.loads(raw_json)
        except (TypeError, json.JSONDecodeError):
            continue
        if not isinstance(parsed, dict):
            continue
        fields = extract_test_plan_case_snapshot_fields(parsed)
        restored = str(fields.get("executed_time_raw", "")).strip()
        if not restored:
            continue
        conn.execute(
            f"""
            UPDATE {ALM_TEST_PLAN_CASE_SNAPSHOT_TABLE}
            SET executed_time_raw = ?
            WHERE plan_uuid = ? AND plan_case_key = ?
            """,
            (restored, token, plan_case_key),
        )
        fixed += 1
    return fixed


def save_alm_test_plan_case_snapshots(
    plan_uuid: str,
    plan_cases: list[dict[str, Any]],
    *,
    replace: bool = False,
    field_maps: dict[str, dict[str, str]] | None = None,
) -> dict[str, Any]:
    """将计划用例详情写入 SQLite，通过 plan_uuid 关联测试计划主表。"""
    token = str(plan_uuid or "").strip()
    if not token:
        return {"inserted": 0, "updated": 0, "skipped": 0, "deleted": 0, "changed_cases": []}

    ensure_test_plan_case_db_ready()
    fetched_at = datetime.now().isoformat(timespec="seconds")
    inserted = updated = skipped = 0
    changed_cases: list[dict[str, str]] = []

    with _connect() as conn:
        _ensure_test_plan_case_snapshots_table(conn)
        if replace:
            _delete_plan_cases(conn, token)
        for plan_case in plan_cases:
            if not isinstance(plan_case, dict):
                skipped += 1
                continue
            fields = extract_test_plan_case_snapshot_fields(plan_case, field_maps=field_maps)
            outcome, needs_step_sync = _upsert_test_plan_case_row(
                conn,
                token,
                plan_case,
                fetched_at=fetched_at,
                field_maps=field_maps,
            )
            if outcome in ("inserted", "updated"):
                if outcome == "inserted":
                    inserted += 1
                else:
                    updated += 1
                plan_case_key = str(fields.get("plan_case_key", "")).strip()
                case_uuid = str(fields.get("case_uuid", "")).strip()
                if plan_case_key and needs_step_sync:
                    changed_cases.append(
                        {
                            "plan_uuid": token,
                            "plan_case_key": plan_case_key,
                            "case_uuid": case_uuid,
                        }
                    )
            else:
                skipped += 1
        repaired = _repair_invalid_executed_time_from_raw_json(conn, token)
        conn.commit()
        coverage = _summarize_test_plan_case_coverage(conn, token)

    from .alm_task_db_schema import get_alm_task_db_path

    return {
        "inserted": inserted,
        "updated": updated,
        "skipped": skipped,
        "deleted": 1 if replace else 0,
        "changed_cases": changed_cases,
        "db_path": get_alm_task_db_path(),
        "field_coverage": coverage,
    }


def apply_alm_test_plan_case_detail_snapshot(
    plan_uuid: str,
    detail: dict[str, Any],
) -> dict[str, Any]:
    """将弹窗 plancase-detail 解析结果合并进计划用例快照表。"""
    plan_token = str(plan_uuid or "").strip()
    plan_case_key = str(detail.get("plan_case_key", "")).strip()
    if not plan_token or not plan_case_key:
        return {"updated": 0, "skipped": 1}

    ensure_test_plan_case_db_ready()
    fetched_at = datetime.now().isoformat(timespec="seconds")
    executed_time_raw = normalize_alm_time_raw(detail.get("executed_time"))
    columns = [
        "note",
        "result",
        "executor_name",
        "condition",
        "desc",
        "case_name",
        "case_uuid",
        "case_key",
        "case_id",
        "assign_name",
        "priority_value",
        "type_value",
        "create_time_raw",
        "update_time_raw",
        "module_path",
    ]
    if executed_time_raw:
        columns.insert(2, "executed_time_raw")
    values = {
        "note": str(detail.get("note", "")).strip(),
        "result": str(detail.get("result", "")).strip(),
        "executed_time_raw": executed_time_raw,
        "executor_name": str(detail.get("executor_name", "")).strip(),
        "condition": str(detail.get("condition", "")).strip(),
        "desc": str(detail.get("desc", "")).strip(),
        "case_name": str(detail.get("case_name", "")).strip(),
        "case_uuid": str(detail.get("case_uuid", "")).strip(),
        "case_key": str(detail.get("case_key", "")).strip(),
        "case_id": str(detail.get("case_id", "")).strip(),
        "assign_name": str(detail.get("assign_name", "")).strip(),
        "priority_value": str(detail.get("priority_value", "")).strip(),
        "type_value": str(detail.get("type_value", "")).strip(),
        "create_time_raw": str(detail.get("create_time", "")).strip(),
        "update_time_raw": str(detail.get("update_time", "")).strip(),
        "module_path": str(detail.get("module_path", "")).strip(),
    }

    with _connect() as conn:
        _ensure_test_plan_case_snapshots_table(conn)
        row = conn.execute(
            f"""
            SELECT raw_json FROM {ALM_TEST_PLAN_CASE_SNAPSHOT_TABLE}
            WHERE plan_uuid = ? AND plan_case_key = ?
            LIMIT 1
            """,
            (plan_token, plan_case_key),
        ).fetchone()
        if row is None:
            return {"updated": 0, "skipped": 1}

        set_clause = ", ".join(f"{column} = ?" for column in columns)
        conn.execute(
            f"""
            UPDATE {ALM_TEST_PLAN_CASE_SNAPSHOT_TABLE}
            SET {set_clause}, fetched_at = ?
            WHERE plan_uuid = ? AND plan_case_key = ?
            """,
            [values[column] for column in columns] + [fetched_at, plan_token, plan_case_key],
        )
        conn.commit()

    return {"updated": 1, "skipped": 0, "plan_case_key": plan_case_key}


def _field_maps_from_snapshot_record(record: dict[str, str]) -> dict[str, dict[str, str]]:
    maps: dict[str, dict[str, str]] = {}
    priority_uuid = str(record.get("priority_uuid", "")).strip()
    priority_value = str(record.get("priority_value", "")).strip()
    if priority_uuid and priority_value:
        maps["priority"] = {priority_uuid: priority_value}
    type_uuid = str(record.get("type_uuid", "")).strip()
    type_value = str(record.get("type_value", "")).strip()
    if type_uuid and type_value:
        maps["type"] = {type_uuid: type_value}
    return maps


def _test_plan_case_executor_filter_clause(
    *,
    status_categories: list[str] | None = None,
    executed_time_start: str = "",
    executed_time_end: str = "",
    executor_uuids: list[str] | None = None,
    executor_names: list[str] | None = None,
) -> tuple[str, list[Any]]:
    """计划用例执行统计：JOIN 计划快照，按执行人/最后执行时间筛选。"""
    plan_alias = "p"
    case_alias = "c"
    plan_where, plan_params = _test_plan_snapshot_filter_clause(
        status_categories=status_categories,
        create_time_start="",
        create_time_end="",
        table_alias=plan_alias,
    )
    clauses = [
        f"{case_alias}.plan_uuid = {plan_alias}.plan_uuid",
        plan_where,
        f"TRIM(COALESCE({case_alias}.executor_name, '')) != ''",
        f"TRIM(COALESCE({case_alias}.executed_time_raw, '')) NOT IN ('', 'None', 'none')",
    ]
    params = list(plan_params)

    executed_ms = _create_time_ms_sql_expr(f"{case_alias}.executed_time_raw")
    start_ms = _date_bound_ms(executed_time_start, end=False)
    end_ms = _date_bound_ms(executed_time_end, end=True)
    if start_ms is not None:
        clauses.append(f"({executed_ms} >= ?)")
        params.append(start_ms)
    if end_ms is not None:
        clauses.append(f"({executed_ms} <= ?)")
        params.append(end_ms)

    uuid_tokens = [
        str(value).strip()
        for value in (executor_uuids or [])
        if str(value).strip() and not str(value).strip().startswith("$")
    ]
    name_tokens = [str(value).strip() for value in (executor_names or []) if str(value).strip()]
    if uuid_tokens or name_tokens:
        executor_parts: list[str] = []
        if uuid_tokens:
            placeholders = ", ".join("?" * len(uuid_tokens))
            executor_parts.append(f"{case_alias}.executor_uuid IN ({placeholders})")
            params.extend(uuid_tokens)
        if name_tokens:
            _append_person_name_filters(
                executor_parts,
                params,
                f"{case_alias}.executor_name",
                name_tokens,
            )
        clauses.append(f"({' OR '.join(executor_parts)})")

    return " AND ".join(clauses), params


def _rollup_executor_member_cards(
    db_rows: list[tuple[Any, ...]],
) -> list[dict[str, Any]]:
    """按 uuid 优先合并执行人计数，避免同一人因姓名写法不同拆成多行。"""
    totals: dict[str, int] = {}
    records_by_bucket: dict[str, dict[str, str]] = {}

    for executor_uuid, executor_name, exec_count in db_rows:
        record = _member_record_from_assign_fields(
            str(executor_uuid or "").strip(),
            str(executor_name or "").strip(),
        )
        if record is None:
            continue
        record = normalize_member_record(record)
        uuid_token = str(record.get("uuid", "")).strip()
        bucket = f"uuid:{uuid_token}" if uuid_token else member_record_identity(record)
        totals[bucket] = totals.get(bucket, 0) + int(exec_count or 0)
        existing = records_by_bucket.get(bucket)
        if existing is None or (uuid_token and not str(existing.get("uuid", "")).strip()):
            records_by_bucket[bucket] = record

    members: list[dict[str, Any]] = []
    for bucket, total in totals.items():
        record = records_by_bucket.get(bucket)
        if record is None:
            continue
        members.append({**record, "test_plan_exec_count": total})
    members.sort(
        key=lambda item: (
            -int(item.get("test_plan_exec_count", 0) or 0),
            str(item.get("name", "")).strip(),
        )
    )
    return members


def load_test_plan_executor_member_cards(
    *,
    status_categories: list[str] | None = None,
    executed_time_start: str = "",
    executed_time_end: str = "",
    executor_uuids: list[str] | None = None,
    executor_names: list[str] | None = None,
) -> list[dict[str, Any]]:
    """按测试计划详情中的执行人与最后执行时间聚合成员卡片数量。"""
    where_clause, params = _test_plan_case_executor_filter_clause(
        status_categories=status_categories,
        executed_time_start=executed_time_start,
        executed_time_end=executed_time_end,
        executor_uuids=executor_uuids,
        executor_names=executor_names,
    )
    case_alias = "c"
    plan_alias = "p"

    with _connect() as conn:
        _ensure_test_plan_case_snapshots_table(conn)
        _ensure_test_plan_snapshots_table(conn)
        db_rows = conn.execute(
            f"""
            SELECT {case_alias}.executor_uuid, {case_alias}.executor_name, COUNT(*) AS exec_count
            FROM {ALM_TEST_PLAN_CASE_SNAPSHOT_TABLE} AS {case_alias}
            INNER JOIN {ALM_TEST_PLAN_SNAPSHOT_TABLE} AS {plan_alias}
                ON {case_alias}.plan_uuid = {plan_alias}.plan_uuid
            WHERE {where_clause}
            GROUP BY {case_alias}.executor_uuid, {case_alias}.executor_name
            ORDER BY exec_count DESC, {case_alias}.executor_name COLLATE NOCASE ASC
            """,
            params,
        ).fetchall()

    return _rollup_executor_member_cards(db_rows)


def load_alm_test_plan_case_table_rows(
    plan_uuid: str,
    *,
    field_maps: dict[str, dict[str, str]] | None = None,
) -> list[AlmTaskRow]:
    """从数据库读取指定测试计划下的用例明细行。"""
    token = str(plan_uuid or "").strip()
    if not token:
        return []

    columns = ["raw_json", *TEST_PLAN_CASE_STRUCTURED_COLUMN_DEFS.keys()]
    select_sql = ", ".join(columns)
    rows: list[AlmTaskRow] = []
    with _connect() as conn:
        _ensure_test_plan_case_snapshots_table(conn)
        db_rows = conn.execute(
            f"""
            SELECT {select_sql}
            FROM {ALM_TEST_PLAN_CASE_SNAPSHOT_TABLE}
            WHERE plan_uuid = ?
            ORDER BY case_id COLLATE NOCASE ASC, case_name COLLATE NOCASE ASC
            """,
            (token,),
        ).fetchall()

    base_maps = dict(field_maps or {})
    for db_row in db_rows:
        record = {columns[index]: db_row[index] for index in range(len(columns))}
        raw_json = record.pop("raw_json", "")
        maps = dict(base_maps)
        for alias, option_map in _field_maps_from_snapshot_record(record).items():
            maps.setdefault(alias, {}).update(option_map)
        try:
            parsed = json.loads(raw_json)
        except (TypeError, json.JSONDecodeError):
            continue
        if not isinstance(parsed, dict):
            continue
        row = alm_test_plan_case_dict_to_row(parsed, field_maps=maps)
        if row is not None:
            rows.append(row)
    return rows


def load_alm_test_plan_case_snapshot_by_case_uuid(
    plan_uuid: str,
    case_uuid: str,
) -> dict[str, str]:
    """按 plan_uuid + case_uuid 读取快照中的 condition / desc 等文本字段。"""
    plan_token = str(plan_uuid or "").strip()
    case_token = str(case_uuid or "").strip()
    if not plan_token or not case_token:
        return {}

    with _connect() as conn:
        _ensure_test_plan_case_snapshots_table(conn)
        row = conn.execute(
            f"""
            SELECT condition, "desc"
            FROM {ALM_TEST_PLAN_CASE_SNAPSHOT_TABLE}
            WHERE plan_uuid = ? AND (case_uuid = ? OR in_case_uuid = ?)
            LIMIT 1
            """,
            (plan_token, case_token, case_token),
        ).fetchone()
    if not row:
        return {}
    return {
        "condition": str(row[0] or "").strip(),
        "desc": str(row[1] or "").strip(),
    }


def save_alm_test_plan_detail_page(
    plan_uuid: str,
    result: dict[str, Any],
    plan_cases: list[dict[str, Any]],
    *,
    replace_cases: bool = False,
) -> dict[str, Any]:
    """保存测试计划详情页响应：用例明细 + 响应内 testcasePlans 摘要。"""
    from .alm_test_plan_db import save_alm_test_plan_snapshots
    from .alm_response_parse import collect_alm_test_plan_tasks

    field_maps = extract_testcase_field_option_maps(result)
    case_stats = save_alm_test_plan_case_snapshots(
        plan_uuid,
        plan_cases,
        replace=replace_cases,
        field_maps=field_maps,
    )
    plans = collect_alm_test_plan_tasks(result)
    plan_stats: dict[str, Any] = {}
    if plans:
        plan_stats = save_alm_test_plan_snapshots(plans)
    return {
        "cases": case_stats,
        "plans": plan_stats,
        "changed_cases": case_stats.get("changed_cases") if isinstance(case_stats, dict) else [],
    }
