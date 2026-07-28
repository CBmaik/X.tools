from __future__ import annotations

from typing import Any

from components.alm.http.alm_ui_constants import (
    ALM_TAB_DEFECTS,
    ALM_TAB_TEST_CASE,
    ALM_TAB_TEST_PLAN,
    ALM_TAB_WORK_ITEMS,
    AlmTaskRow,
)

_DATASET_TAB = {
    "work_items": ALM_TAB_WORK_ITEMS,
    "defects": ALM_TAB_DEFECTS,
    "test_plans": ALM_TAB_TEST_PLAN,
    "test_cases": ALM_TAB_TEST_CASE,
}

_API_ROW_ATTR = {
    ALM_TAB_WORK_ITEMS: "_alm_api_task_rows",
    ALM_TAB_DEFECTS: "_alm_api_defect_rows",
    ALM_TAB_TEST_PLAN: "_alm_api_test_plan_rows",
    ALM_TAB_TEST_CASE: "_alm_api_test_case_rows",
}


def _live_sample_from_row(row: AlmTaskRow, *, dataset: str) -> dict[str, Any]:
    is_defect = dataset == "defects"
    assignee = str(row[1] if is_defect and len(row) > 1 else row[0] if len(row) > 0 else "")
    return {
        "name": str(row[2] if len(row) > 2 else ""),
        "assignee": assignee,
        "owner": str(row[1] if len(row) > 1 else ""),
        "status": str(row[4] if len(row) > 4 else ""),
        "status_category": str(row[5] if len(row) > 5 else ""),
        "project": str(row[6] if len(row) > 6 else ""),
        "task_uuid": str(row[11] if len(row) > 11 else ""),
        "create_time": str(row[3] if len(row) > 3 else ""),
        "_source": "live_ui_cache",
    }


def _person_name_matches(member_name: str, filter_names: list[str]) -> bool:
    """与 SQL _append_person_name_filters 一致：支持「罗丹煜」匹配「罗丹煜(工号)」。"""
    text = str(member_name or "").strip()
    if not filter_names:
        return True
    if not text:
        return False
    for raw in filter_names:
        name = str(raw or "").strip()
        if not name:
            continue
        if "(" in name:
            if text == name:
                return True
        elif name in text or text.startswith(f"{name}(") or text == name:
            return True
    return False


def _row_member_name(row: AlmTaskRow, *, dataset: str) -> str:
    is_defect = dataset == "defects"
    return str(row[1] if is_defect and len(row) > 1 else row[0] if len(row) > 0 else "")


def _row_matches_scope(
    row: AlmTaskRow,
    scope: dict[str, Any],
    *,
    dataset: str,
    assignee_names: list[str] | None = None,
) -> bool:
    focused = str(scope.get("focused_member_name", "")).strip()
    if focused:
        member_name = _row_member_name(row, dataset=dataset)
        if focused not in member_name and member_name not in focused:
            return False
    if assignee_names:
        assign_names = [str(name).strip() for name in assignee_names if str(name).strip()]
    else:
        assign_names = [str(name).strip() for name in (scope.get("assign_names") or []) if str(name).strip()]
    if assign_names:
        member_name = _row_member_name(row, dataset=dataset)
        if not _person_name_matches(member_name, assign_names):
            return False
    return True


def try_query_live_snapshots(
    dataset: str,
    *,
    scope: dict[str, Any] | None,
    limit: int,
    status_categories: list[str] | None = None,
    assignee_names: list[str] | None = None,
) -> dict[str, Any] | None:
    """若主窗口已有与当前 scope 一致的 API 行缓存，直接采样返回。"""
    if not scope or not scope.get("prefer_live_rows"):
        return None
    host = scope.get("_live_host")
    if host is None:
        return None

    tab_index = _DATASET_TAB.get(dataset)
    if tab_index is None:
        return None
    if int(scope.get("tab_index", -1)) != tab_index:
        return None

    attr = _API_ROW_ATTR.get(tab_index)
    if not attr:
        return None
    rows = getattr(host, attr, None)
    if not isinstance(rows, list) or not rows:
        return None

    filtered = [
        row
        for row in rows
        if _row_matches_scope(row, scope, dataset=dataset, assignee_names=assignee_names)
    ]
    if status_categories:
        allowed = set(status_categories)
        filtered = [
            row
            for row in filtered
            if not allowed or str(row[5] if len(row) > 5 else "") in allowed
        ]

    row_limit = max(1, int(limit))
    samples = [_live_sample_from_row(row, dataset=dataset) for row in filtered[:row_limit]]
    assign_key = "owner_names" if dataset == "defects" else "assign_names"
    return {
        "ok": True,
        "dataset": dataset,
        "total": len(filtered),
        "status_categories": status_categories or scope.get("status_categories") or [],
        assign_key: assignee_names or scope.get("assign_names") or [],
        "project_names": [],
        "sprint_names": [],
        "keyword": "",
        "samples": samples,
        "truncated": len(filtered) > len(samples),
        "scope_applied": True,
        "live_cache": True,
    }
