from __future__ import annotations

import hashlib
import json
import sqlite3
from datetime import datetime
from typing import Any

from .alm_task_db_schema import _connect, _ensure_columns

ALM_TEST_PLAN_CASE_STEP_TABLE = "alm_test_plan_case_step_snapshots"

TEST_PLAN_CASE_STEP_COLUMN_DEFS: dict[str, str] = {
    "case_uuid": "TEXT",
    "step_index": "TEXT",
    "step_desc": "TEXT",
    "expected_result": "TEXT",
    "actual_result": "TEXT",
    "step_result": "TEXT",
    "library_step_key": "TEXT",
    "plan_step_key": "TEXT",
}


def _canonical_json(value: Any) -> str:
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"))


def _content_hash(value: Any) -> str:
    return hashlib.sha256(_canonical_json(value).encode("utf-8")).hexdigest()


def _step_row_key(step: dict[str, Any]) -> str:
    for token in (
        str(step.get("library_step_key", "")).strip(),
        str(step.get("plan_step_key", "")).strip(),
    ):
        if token:
            return token
    index = step.get("index")
    if index is not None:
        return f"idx:{index}"
    return ""


def _ensure_test_plan_case_step_table(conn: sqlite3.Connection) -> None:
    conn.execute(
        f"""
        CREATE TABLE IF NOT EXISTS {ALM_TEST_PLAN_CASE_STEP_TABLE} (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            plan_uuid TEXT NOT NULL,
            plan_case_key TEXT NOT NULL,
            step_key TEXT NOT NULL,
            content_hash TEXT NOT NULL,
            raw_json TEXT NOT NULL,
            fetched_at TEXT NOT NULL,
            UNIQUE(plan_uuid, plan_case_key, step_key)
        )
        """
    )
    _ensure_columns(conn, ALM_TEST_PLAN_CASE_STEP_TABLE, TEST_PLAN_CASE_STEP_COLUMN_DEFS)
    conn.execute(
        f"CREATE INDEX IF NOT EXISTS idx_alm_test_plan_case_step_plan "
        f"ON {ALM_TEST_PLAN_CASE_STEP_TABLE}(plan_uuid, plan_case_key)"
    )


def ensure_test_plan_case_step_db_ready() -> None:
    with _connect() as conn:
        _ensure_test_plan_case_step_table(conn)
        conn.commit()


def _delete_plan_case_steps(
    conn: sqlite3.Connection,
    plan_uuid: str,
    plan_case_key: str,
) -> None:
    conn.execute(
        f"""
        DELETE FROM {ALM_TEST_PLAN_CASE_STEP_TABLE}
        WHERE plan_uuid = ? AND plan_case_key = ?
        """,
        (plan_uuid, plan_case_key),
    )


def _upsert_step_row(
    conn: sqlite3.Connection,
    *,
    plan_uuid: str,
    plan_case_key: str,
    step: dict[str, Any],
    fetched_at: str,
) -> str:
    step_key = _step_row_key(step)
    if not step_key:
        return "skipped"

    digest = _content_hash(step)
    existing = conn.execute(
        f"""
        SELECT content_hash FROM {ALM_TEST_PLAN_CASE_STEP_TABLE}
        WHERE plan_uuid = ? AND plan_case_key = ? AND step_key = ?
        LIMIT 1
        """,
        (plan_uuid, plan_case_key, step_key),
    ).fetchone()
    if existing is not None and str(existing[0] or "") == digest:
        return "skipped"
    existed = existing is not None

    columns = [
        "plan_uuid",
        "plan_case_key",
        "step_key",
        "content_hash",
        "raw_json",
        "fetched_at",
    ]
    values: list[Any] = [
        plan_uuid,
        plan_case_key,
        step_key,
        digest,
        _canonical_json(step),
        fetched_at,
    ]
    for column in TEST_PLAN_CASE_STEP_COLUMN_DEFS:
        columns.append(column)
        if column == "case_uuid":
            values.append(str(step.get("case_uuid", "")).strip())
        elif column == "step_index":
            values.append(str(step.get("index", "")).strip())
        elif column == "step_desc":
            values.append(str(step.get("desc", "")).strip())
        elif column == "expected_result":
            values.append(str(step.get("expected", "")).strip())
        elif column == "actual_result":
            values.append(str(step.get("actual", "")).strip())
        elif column == "step_result":
            values.append(str(step.get("step_result", "")).strip())
        elif column == "library_step_key":
            values.append(str(step.get("library_step_key", "")).strip())
        elif column == "plan_step_key":
            values.append(str(step.get("plan_step_key", "")).strip())
        else:
            values.append("")

    if existed:
        set_clause = ", ".join(f"{column} = ?" for column in columns[3:])
        conn.execute(
            f"""
            UPDATE {ALM_TEST_PLAN_CASE_STEP_TABLE}
            SET {set_clause}
            WHERE plan_uuid = ? AND plan_case_key = ? AND step_key = ?
            """,
            values[3:] + [plan_uuid, plan_case_key, step_key],
        )
        return "updated"

    placeholders = ", ".join("?" * len(columns))
    conn.execute(
        f"INSERT INTO {ALM_TEST_PLAN_CASE_STEP_TABLE} ({', '.join(columns)}) "
        f"VALUES ({placeholders})",
        values,
    )
    return "inserted"


def save_alm_test_plan_case_steps(
    plan_uuid: str,
    plan_case_key: str,
    steps: list[dict[str, Any]],
    *,
    case_uuid: str = "",
    replace: bool = True,
) -> dict[str, Any]:
    """保存弹窗「按步骤执行」表格行，通过 plan_uuid + plan_case_key 关联计划用例。"""
    plan_token = str(plan_uuid or "").strip()
    case_key = str(plan_case_key or "").strip()
    if not plan_token or not case_key:
        return {"inserted": 0, "updated": 0, "skipped": 0, "deleted": 0}

    ensure_test_plan_case_step_db_ready()
    fetched_at = datetime.now().isoformat(timespec="seconds")
    inserted = updated = skipped = 0

    with _connect() as conn:
        _ensure_test_plan_case_step_table(conn)
        if replace:
            _delete_plan_case_steps(conn, plan_token, case_key)
        for step in steps:
            if not isinstance(step, dict):
                skipped += 1
                continue
            payload = dict(step)
            if case_uuid and not str(payload.get("case_uuid", "")).strip():
                payload["case_uuid"] = case_uuid
            outcome = _upsert_step_row(
                conn,
                plan_uuid=plan_token,
                plan_case_key=case_key,
                step=payload,
                fetched_at=fetched_at,
            )
            if outcome == "inserted":
                inserted += 1
            elif outcome == "updated":
                updated += 1
            else:
                skipped += 1
        conn.commit()

    from .alm_task_db_schema import get_alm_task_db_path

    return {
        "inserted": inserted,
        "updated": updated,
        "skipped": skipped,
        "deleted": 1 if replace else 0,
        "db_path": get_alm_task_db_path(),
    }


TEST_PLAN_STEP_STATS_SYNCING_LABEL = "同步中"


def format_actual_result_step_stats(*, filled: int, total: int) -> str:
    if total <= 0:
        return ""
    safe_filled = max(0, int(filled))
    percent = int(round(safe_filled / total * 100))
    return f"{safe_filled}/{total}   {percent}%"


def actual_result_stats_from_steps(steps: list[dict[str, Any]]) -> str:
    total = 0
    filled = 0
    for step in steps:
        if not isinstance(step, dict):
            continue
        total += 1
        if str(step.get("actual", "")).strip():
            filled += 1
    return format_actual_result_step_stats(filled=filled, total=total)


def load_plan_level_actual_result_stats_map(
    plan_uuids: list[str] | None = None,
) -> dict[str, str]:
    """按计划汇总全部用例步骤：已填实际结果数/总步骤数，如 21/47。"""
    tokens = [str(value).strip() for value in (plan_uuids or []) if str(value).strip()]
    ensure_test_plan_case_step_db_ready()
    lookup: dict[str, str] = {}

    with _connect() as conn:
        _ensure_test_plan_case_step_table(conn)
        if tokens:
            placeholders = ", ".join("?" * len(tokens))
            rows = conn.execute(
                f"""
                SELECT plan_uuid,
                       SUM(
                           CASE
                               WHEN TRIM(COALESCE(actual_result, '')) != '' THEN 1
                               ELSE 0
                           END
                       ) AS filled,
                       COUNT(*) AS total
                FROM {ALM_TEST_PLAN_CASE_STEP_TABLE}
                WHERE plan_uuid IN ({placeholders})
                GROUP BY plan_uuid
                """,
                tokens,
            ).fetchall()
        else:
            rows = conn.execute(
                f"""
                SELECT plan_uuid,
                       SUM(
                           CASE
                               WHEN TRIM(COALESCE(actual_result, '')) != '' THEN 1
                               ELSE 0
                           END
                       ) AS filled,
                       COUNT(*) AS total
                FROM {ALM_TEST_PLAN_CASE_STEP_TABLE}
                GROUP BY plan_uuid
                """,
            ).fetchall()

    for plan_uuid, filled, total in rows:
        token = str(plan_uuid or "").strip()
        if not token:
            continue
        label = format_actual_result_step_stats(
            filled=int(filled or 0),
            total=int(total or 0),
        )
        if label:
            lookup[token] = label
    return lookup


def load_test_plan_actual_result_stats_map(plan_uuid: str) -> dict[str, str]:
    """按 case_uuid / plan_case_key 返回「已填实际结果/总步骤」文案，如 3/4。"""
    token = str(plan_uuid or "").strip()
    if not token:
        return {}

    ensure_test_plan_case_step_db_ready()
    lookup: dict[str, str] = {}
    with _connect() as conn:
        _ensure_test_plan_case_step_table(conn)
        rows = conn.execute(
            f"""
            SELECT plan_case_key, case_uuid,
                   COUNT(*) AS total,
                   SUM(
                       CASE
                           WHEN TRIM(COALESCE(actual_result, '')) != '' THEN 1
                           ELSE 0
                       END
                   ) AS filled
            FROM {ALM_TEST_PLAN_CASE_STEP_TABLE}
            WHERE plan_uuid = ?
            GROUP BY plan_case_key, case_uuid
            """,
            (token,),
        ).fetchall()

    for plan_case_key, case_uuid, total, filled in rows:
        label = format_actual_result_step_stats(
            filled=int(filled or 0),
            total=int(total or 0),
        )
        if not label:
            continue
        case_key = str(plan_case_key or "").strip()
        case_token = str(case_uuid or "").strip()
        if case_key:
            lookup[case_key] = label
        if case_token:
            lookup[case_token] = label
    return lookup


def patch_test_plan_list_row_step_stats(row: tuple, stats_text: str) -> tuple:
    from .alm_ui_constants import ALM_TASK_ROW_LEN

    cells = list(row)
    while len(cells) < ALM_TASK_ROW_LEN:
        cells.append("")
    cells[13] = str(stats_text or "").strip()
    return tuple(cells)


def enrich_test_plan_list_rows_with_step_stats(
    rows: list,
    *,
    syncing_plan_uuids: set[str] | None = None,
) -> list:
    if not rows:
        return []
    plan_uuids = [
        str(row[11] if len(row) > 11 else "").strip()
        for row in rows
        if str(row[11] if len(row) > 11 else "").strip()
    ]
    stats_map = load_plan_level_actual_result_stats_map(plan_uuids)
    if syncing_plan_uuids is None:
        from .alm_test_plan_cascade_sync import snapshot_pending_test_plan_cascade_uuids

        syncing_plan_uuids = snapshot_pending_test_plan_cascade_uuids()
    enriched = []
    for row in rows:
        plan_uuid = str(row[11] if len(row) > 11 else "").strip()
        label = stats_map.get(plan_uuid, "")
        if not label and plan_uuid and plan_uuid in syncing_plan_uuids:
            label = TEST_PLAN_STEP_STATS_SYNCING_LABEL
        enriched.append(patch_test_plan_list_row_step_stats(row, label) if label else row)
    return enriched


def actual_result_stats_for_plan_case(plan_uuid: str, plan_case_key: str) -> str:
    plan_token = str(plan_uuid or "").strip()
    case_key = str(plan_case_key or "").strip()
    if not plan_token or not case_key:
        return ""

    ensure_test_plan_case_step_db_ready()
    with _connect() as conn:
        _ensure_test_plan_case_step_table(conn)
        row = conn.execute(
            f"""
            SELECT COUNT(*) AS total,
                   SUM(
                       CASE
                           WHEN TRIM(COALESCE(actual_result, '')) != '' THEN 1
                           ELSE 0
                       END
                   ) AS filled
            FROM {ALM_TEST_PLAN_CASE_STEP_TABLE}
            WHERE plan_uuid = ? AND plan_case_key = ?
            """,
            (plan_token, case_key),
        ).fetchone()
    if not row:
        return ""
    return format_actual_result_step_stats(
        filled=int(row[1] or 0),
        total=int(row[0] or 0),
    )
