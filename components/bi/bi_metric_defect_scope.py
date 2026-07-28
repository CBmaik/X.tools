"""BI 指标与缺陷快照筛选条件的映射（与指标聚合 SQL 一致）。"""

from __future__ import annotations

from typing import Any

from components.alm.http.alm_task_db_load import (
    BI_DEFECT_LEVEL_SEVERE,
    BI_DEFECT_QUALITY_LOW,
    BI_ESCAPE_EXCLUDED_SPRINT_NAMES,
    BI_TIMELY_FIX_THRESHOLD_HOURS,
)

BI_DRILLABLE_METRIC_KEYS = frozenset(
    {
        "bug_count",
        "defect_closed_loop_count",
        "defect_unclosed_count",
        "severe_defect_rate",
        "regression_fail_rate",
        "timely_fix_rate",
        "low_quality_defect_rate",
        "online_bug_escape_rate",
    }
)


def bi_metric_supports_drilldown(metric_key: str) -> bool:
    return str(metric_key or "").strip() in BI_DRILLABLE_METRIC_KEYS


def _base_scope_kwargs(filters: dict[str, Any]) -> dict[str, Any]:
    kwargs: dict[str, Any] = {
        "project_uuid": str(filters.get("project_uuid", "") or "").strip(),
        "project_name": str(filters.get("project_name", "") or "").strip(),
        "sprint_uuid": str(filters.get("sprint_uuid", "") or "").strip(),
        "sprint_name": str(filters.get("sprint_name", "") or "").strip(),
        "create_time_start": str(filters.get("created_start", "") or "").strip(),
        "create_time_end": str(filters.get("created_end", "") or "").strip(),
    }
    owner_uuids = [
        str(value).strip()
        for value in (filters.get("owner_uuids") or [])
        if str(value).strip()
    ]
    owner_names = [
        str(value).strip()
        for value in (filters.get("owner_names") or [])
        if str(value).strip()
    ]
    if owner_uuids:
        kwargs["owner_uuids"] = owner_uuids
    if owner_names:
        kwargs["owner_names"] = owner_names
    return kwargs


def bi_metric_defect_scope_query_kwargs(
    metric_key: str,
    filters: dict[str, Any],
) -> dict[str, Any] | None:
    """返回 load_bi_scope_defect_table_rows 的筛选参数；与指标计数逻辑对齐。"""
    key = str(metric_key or "").strip()
    if key not in BI_DRILLABLE_METRIC_KEYS:
        return None

    base = _base_scope_kwargs(filters)
    if key == "bug_count":
        return base
    if key == "defect_closed_loop_count":
        return {**base, "status_category_done": True}
    if key == "defect_unclosed_count":
        return {**base, "status_category_done": False}
    if key == "severe_defect_rate":
        return {**base, "defect_level_value": BI_DEFECT_LEVEL_SEVERE}
    if key == "regression_fail_rate":
        return {**base, "regression_fail_stay_gt_zero": True}
    if key == "timely_fix_rate":
        return {
            **base,
            "require_pending_regression_time": True,
            "fix_duration_lte_hours": BI_TIMELY_FIX_THRESHOLD_HOURS,
        }
    if key == "low_quality_defect_rate":
        return {**base, "defect_quality_value": BI_DEFECT_QUALITY_LOW}
    if key == "online_bug_escape_rate":
        # 与分子 filtered_count 一致：有选才加分类/阶段；保留创建人/迭代
        categories = [
            str(value).strip()
            for value in (filters.get("software_problem_category_values") or [])
            if str(value).strip()
        ]
        stages = [
            str(value).strip()
            for value in (filters.get("defect_stage_values") or [])
            if str(value).strip()
        ]
        levels = [
            str(value).strip()
            for value in (filters.get("defect_level_values") or [])
            if str(value).strip()
        ]
        kwargs = {
            **base,
            "exclude_status_names": ["关闭"],
            "exclude_sprint_names": list(BI_ESCAPE_EXCLUDED_SPRINT_NAMES),
        }
        if categories:
            kwargs["software_problem_category_values"] = categories
        if stages:
            kwargs["defect_stage_values"] = stages
        if levels:
            kwargs["defect_level_values"] = levels
        return kwargs
    return None
