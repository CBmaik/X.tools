"""BI 指标与缺陷快照筛选条件的映射（与指标聚合 SQL 一致）。"""

from __future__ import annotations

from typing import Any

from components.http.alm_task_db_load import (
    BI_DEFECT_LEVEL_SEVERE,
    BI_DEFECT_QUALITY_LOW,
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
    }
)


def bi_metric_supports_drilldown(metric_key: str) -> bool:
    return str(metric_key or "").strip() in BI_DRILLABLE_METRIC_KEYS


def _base_scope_kwargs(filters: dict[str, str]) -> dict[str, str]:
    return {
        "project_uuid": str(filters.get("project_uuid", "") or "").strip(),
        "project_name": str(filters.get("project_name", "") or "").strip(),
        "sprint_uuid": str(filters.get("sprint_uuid", "") or "").strip(),
        "sprint_name": str(filters.get("sprint_name", "") or "").strip(),
        "create_time_start": str(filters.get("created_start", "") or "").strip(),
        "create_time_end": str(filters.get("created_end", "") or "").strip(),
    }


def bi_metric_defect_scope_query_kwargs(
    metric_key: str,
    filters: dict[str, str],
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
    return None
