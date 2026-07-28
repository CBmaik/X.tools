from __future__ import annotations

from typing import Any

from components.alm.http.alm_response_parse import (
    alm_test_plan_case_dict_to_row,
    collect_alm_test_plan_case_records,
    extract_alm_response_total_count,
    extract_testcase_field_option_maps,
)
from components.alm.http.alm_test_plan_case_db import load_alm_test_plan_case_table_rows
from components.alm.http.alm_test_plan_case_step_db import load_test_plan_actual_result_stats_map
from components.alm.http.alm_ui_constants import ALM_TASK_ROW_LEN, AlmTaskRow

_ALM_ROW_CASE_STEP_STATS_INDEX = 18
def patch_test_plan_row_step_stats(row: AlmTaskRow, stats_text: str) -> AlmTaskRow:
    cells = list(row)
    while len(cells) < ALM_TASK_ROW_LEN:
        cells.append("")
    cells[_ALM_ROW_CASE_STEP_STATS_INDEX] = str(stats_text or "").strip()
    return tuple(cells)  # type: ignore[return-value]


def enrich_test_plan_detail_rows_with_step_stats(
    plan_uuid: str,
    rows: list[AlmTaskRow],
) -> list[AlmTaskRow]:
    token = str(plan_uuid or "").strip()
    if not token or not rows:
        return list(rows)
    stats_map = load_test_plan_actual_result_stats_map(token)
    if not stats_map:
        return list(rows)
    enriched: list[AlmTaskRow] = []
    for row in rows:
        case_uuid = str(row[11] if len(row) > 11 else "").strip()
        case_id = str(row[12] if len(row) > 12 else "").strip()
        label = stats_map.get(case_uuid) or stats_map.get(case_id) or ""
        enriched.append(patch_test_plan_row_step_stats(row, label) if label else row)
    return enriched

_test_plan_case_rows_by_uuid: dict[str, list[AlmTaskRow]] = {}


def _test_plan_case_row_identity(row: AlmTaskRow) -> str:
    token = str(row[11] if len(row) > 11 else "").strip()
    if token:
        return token
    return str(row[12] if len(row) > 12 else "").strip()


def merge_test_plan_case_rows(
    existing: list[AlmTaskRow],
    incoming: list[AlmTaskRow],
) -> list[AlmTaskRow]:
    merged = list(existing)
    seen = {_test_plan_case_row_identity(row) for row in merged if _test_plan_case_row_identity(row)}
    for row in incoming:
        identity = _test_plan_case_row_identity(row)
        if identity and identity in seen:
            continue
        merged.append(row)
        if identity:
            seen.add(identity)
    return merged


def append_test_plan_case_rows(plan_uuid: str, rows: list[AlmTaskRow]) -> list[AlmTaskRow]:
    token = str(plan_uuid or "").strip()
    if not token:
        return list(rows)
    merged = merge_test_plan_case_rows(get_test_plan_case_rows(token) or [], rows)
    merged = enrich_test_plan_detail_rows_with_step_stats(token, merged)
    _test_plan_case_rows_by_uuid[token] = merged
    return merged


def set_test_plan_case_rows(plan_uuid: str, rows: list[AlmTaskRow]) -> None:
    token = str(plan_uuid or "").strip()
    if not token:
        return
    _test_plan_case_rows_by_uuid[token] = enrich_test_plan_detail_rows_with_step_stats(token, list(rows))


def get_test_plan_case_rows(plan_uuid: str) -> list[AlmTaskRow] | None:
    token = str(plan_uuid or "").strip()
    if not token:
        return None
    cached = _test_plan_case_rows_by_uuid.get(token)
    if cached is None:
        return None
    return list(cached)


def extract_test_plan_case_rows_from_result(result: dict[str, Any]) -> list[AlmTaskRow]:
    field_maps = extract_testcase_field_option_maps(result)
    rows: list[AlmTaskRow] = []
    for plan_case in collect_alm_test_plan_case_records(result):
        row = alm_test_plan_case_dict_to_row(plan_case, field_maps=field_maps)
        if row is not None:
            rows.append(row)
    return rows


def extract_test_plan_case_total_count(result: dict[str, Any]) -> int | None:
    return extract_alm_response_total_count(result)


def load_test_plan_case_rows(
    plan_uuid: str,
    *,
    prefer_database: bool = False,
) -> list[AlmTaskRow]:
    """读取计划用例明细；优先数据库（prefer_database）或内存缓存。"""
    token = str(plan_uuid or "").strip()
    if not token:
        return []
    if prefer_database:
        db_rows = load_alm_test_plan_case_table_rows(token)
        if db_rows:
            enriched = enrich_test_plan_detail_rows_with_step_stats(token, db_rows)
            _test_plan_case_rows_by_uuid[token] = list(enriched)
            return enriched
    cached = get_test_plan_case_rows(token)
    if cached is not None:
        return enrich_test_plan_detail_rows_with_step_stats(token, list(cached))
    return []
