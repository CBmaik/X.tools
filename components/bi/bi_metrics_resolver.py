"""BI 指标值解析（前端闭环；除已接入项外均为占位）。"""

from __future__ import annotations

import os
from typing import Any

from components.bi.bi_metric_catalog import load_bi_metric_catalog
from components.bi.bi_metric_types import (
    BiMetricCatalog,
    BiMetricDefinition,
    BiMetricFormat,
    BiMetricStatus,
    BiMetricValue,
    evaluate_percent_threshold_status,
)


def _scope_ready(_filters: dict[str, str]) -> bool:
    """项目/迭代可为空，表示「全部」；与 BI 下拉清除行为一致。"""
    return True


def _format_integer(raw: Any) -> str:
    try:
        return str(int(raw))
    except (TypeError, ValueError):
        return "—"


def _format_percent(raw: Any) -> str:
    if raw is None:
        return "—"
    if isinstance(raw, str):
        text = raw.strip()
        if not text:
            return "—"
        return text if text.endswith("%") else f"{text}%"
    try:
        number = float(raw)
    except (TypeError, ValueError):
        return "—"
    if 0 <= number <= 1:
        number *= 100
    if float(number).is_integer():
        return f"{int(number)}%"
    return f"{round(number, 1)}%"


def _format_days(raw: Any) -> str:
    try:
        return str(int(raw))
    except (TypeError, ValueError):
        return "—"


def format_metric_display(definition: BiMetricDefinition, raw: Any) -> str:
    fmt: BiMetricFormat = definition.format
    if fmt == "integer":
        return _format_integer(raw)
    if fmt == "percent":
        return _format_percent(raw)
    if fmt == "days":
        return _format_days(raw)
    text = str(raw if raw is not None else "").strip()
    return text or definition.placeholder


def _bundle_scope_kwargs(filters: dict[str, str]) -> dict[str, str | list[str]]:
    return {
        "project_uuid": filters.get("project_uuid", ""),
        "project_name": filters.get("project_name", ""),
        "sprint_uuid": filters.get("sprint_uuid", ""),
        "sprint_name": filters.get("sprint_name", ""),
        "create_time_start": filters.get("created_start", ""),
        "create_time_end": filters.get("created_end", ""),
        "owner_uuids": filters.get("owner_uuids", []),
        "owner_names": filters.get("owner_names", []),
        "software_problem_category_values": filters.get("software_problem_category_values", []),
        "defect_stage_values": filters.get("defect_stage_values", []),
        "defect_level_values": filters.get("defect_level_values", []),
    }


_cached_metrics_key: tuple[Any, ...] | None = None
_cached_metrics_values: dict[str, BiMetricValue] | None = None


def invalidate_bi_metrics_cache() -> None:
    global _cached_metrics_key, _cached_metrics_values
    _cached_metrics_key = None
    _cached_metrics_values = None


def _metrics_cache_key(filters: dict[str, str]) -> tuple[Any, ...]:
    from components.alm.http.alm_task_db_sql import get_alm_task_db_path

    db_path = get_alm_task_db_path()
    db_mtime = os.path.getmtime(db_path) if os.path.exists(db_path) else 0.0
    return (
        db_mtime,
        tuple(sorted((str(key), str(value or "")) for key, value in filters.items())),
    )


def resolve_bi_metrics_from_bundle(
    filters: dict[str, str],
    bundle: dict[str, int | float],
    catalog: BiMetricCatalog | None = None,
) -> dict[str, BiMetricValue]:
    """按已聚合的 bundle 解析各指标展示值（不再访问数据库）。"""
    catalog = catalog or load_bi_metric_catalog()
    if not _scope_ready(filters):
        return {
            item.key: BiMetricValue(
                display=item.placeholder,
                pending=False,
                tooltip="请先选择项目",
            )
            for item in catalog.metrics
        }
    values: dict[str, BiMetricValue] = {}
    for definition in catalog.metrics:
        values[definition.key] = _resolve_single_metric(definition, filters, bundle)
    return values


def resolve_bi_metrics(
    filters: dict[str, str],
    catalog: BiMetricCatalog | None = None,
) -> dict[str, BiMetricValue]:
    """按当前 BI 筛选条件解析各指标展示值。"""
    global _cached_metrics_key, _cached_metrics_values
    catalog = catalog or load_bi_metric_catalog()
    cache_key = _metrics_cache_key(filters)
    if _cached_metrics_key == cache_key and _cached_metrics_values is not None:
        return dict(_cached_metrics_values)

    if not _scope_ready(filters):
        values = {
            item.key: BiMetricValue(
                display=item.placeholder,
                pending=False,
                tooltip="请先选择项目",
            )
            for item in catalog.metrics
        }
        _cached_metrics_key = cache_key
        _cached_metrics_values = values
        return dict(values)

    from components.alm.http.alm_task_db_load import load_bi_scope_metric_bundle

    bundle = load_bi_scope_metric_bundle(**_bundle_scope_kwargs(filters))
    values = resolve_bi_metrics_from_bundle(filters, bundle, catalog)
    _cached_metrics_key = cache_key
    _cached_metrics_values = values
    return dict(values)


def _resolve_single_metric(
    definition: BiMetricDefinition,
    filters: dict[str, str],
    bundle: dict[str, int | float],
) -> BiMetricValue:
    if definition.key == "severe_defect_rate":
        return _resolve_severe_defect_rate(definition, bundle)
    if definition.key == "regression_fail_rate":
        return _resolve_regression_fail_rate(definition, bundle)
    if definition.key == "timely_fix_rate":
        return _resolve_timely_fix_rate(definition, bundle)
    if definition.key == "low_quality_defect_rate":
        return _resolve_low_quality_defect_rate(definition, bundle)
    if definition.key == "online_bug_escape_rate":
        return _resolve_online_bug_escape_rate(definition, bundle)
    if definition.key == "defect_closed_loop_count":
        return _resolve_defect_count(definition, bundle, status_category_done=True)
    if definition.key == "defect_unclosed_count":
        return _resolve_defect_count(definition, bundle, status_category_done=False)
    if definition.source == "defect_count":
        return _resolve_defect_count(definition, bundle)
    return BiMetricValue(
        display=definition.placeholder,
        pending=True,
        tooltip="指标计算待接入",
    )


def _resolve_severe_defect_rate(
    definition: BiMetricDefinition,
    bundle: dict[str, int | float],
) -> BiMetricValue:
    total = int(bundle.get("total") or 0)
    severe = int(bundle.get("severe_count") or 0)
    rate: float | None
    if total <= 0:
        rate = None
    else:
        rate = severe / total
    if total <= 0 or rate is None:
        return BiMetricValue(
            display=definition.placeholder,
            raw=None,
            pending=False,
            status="neutral",
            tooltip="当前筛选条件下无缺陷数据",
        )

    rate_percent = float(rate) * 100
    status = evaluate_percent_threshold_status(definition, rate_percent)
    tooltip = f"严重缺陷 {severe} 个 / 缺陷总数 {total} 个"
    return BiMetricValue(
        display=format_metric_display(definition, rate),
        raw=rate,
        pending=False,
        status=status,
        tooltip=tooltip,
    )


def _resolve_regression_fail_rate(
    definition: BiMetricDefinition,
    bundle: dict[str, int | float],
) -> BiMetricValue:
    total = int(bundle.get("total") or 0)
    failed = int(bundle.get("regression_fail_count") or 0)
    rate: float | None
    if total <= 0:
        rate = None
    else:
        rate = failed / total
    if total <= 0 or rate is None:
        return BiMetricValue(
            display=definition.placeholder,
            raw=None,
            pending=False,
            status="neutral",
            tooltip="当前筛选条件下无缺陷数据",
        )

    rate_percent = float(rate) * 100
    status = evaluate_percent_threshold_status(definition, rate_percent)
    tooltip = f"回归不通过停留次数>0：{failed} 个 / 缺陷总数 {total} 个"
    return BiMetricValue(
        display=format_metric_display(definition, rate),
        raw=rate,
        pending=False,
        status=status,
        tooltip=tooltip,
    )


def _resolve_timely_fix_rate(
    definition: BiMetricDefinition,
    bundle: dict[str, int | float],
) -> BiMetricValue:
    from components.alm.http.alm_task_db_load import BI_TIMELY_FIX_THRESHOLD_HOURS

    total = int(bundle.get("total") or 0)
    timely = int(bundle.get("timely_count") or 0)
    slow = int(bundle.get("slow_count") or 0)
    threshold = float(bundle.get("threshold_hours") or BI_TIMELY_FIX_THRESHOLD_HOURS)
    rate: float | None
    if total <= 0:
        rate = None
    else:
        rate = timely / total
    if total <= 0 or rate is None:
        return BiMetricValue(
            display=definition.placeholder,
            raw=None,
            pending=False,
            status="neutral",
            tooltip="当前筛选条件下无缺陷数据",
        )

    rate_percent = float(rate) * 100
    status = evaluate_percent_threshold_status(definition, rate_percent)
    tooltip = (
        f"{int(threshold)}小时内切为待回归：{timely} 个；"
        f"超过{int(threshold)}小时：{slow} 个；缺陷总数 {total} 个"
    )
    return BiMetricValue(
        display=format_metric_display(definition, rate),
        raw=rate,
        pending=False,
        status=status,
        tooltip=tooltip,
    )


def _resolve_low_quality_defect_rate(
    definition: BiMetricDefinition,
    bundle: dict[str, int | float],
) -> BiMetricValue:
    total = int(bundle.get("total") or 0)
    low_quality = int(bundle.get("low_quality_count") or 0)
    rate: float | None
    if total <= 0:
        rate = None
    else:
        rate = low_quality / total
    if total <= 0 or rate is None:
        return BiMetricValue(
            display=definition.placeholder,
            raw=None,
            pending=False,
            status="neutral",
            tooltip="当前筛选条件下无缺陷数据",
        )

    rate_percent = float(rate) * 100
    status = evaluate_percent_threshold_status(definition, rate_percent)
    tooltip = f"缺陷质量为「低」：{low_quality} 个 / 缺陷总数 {total} 个"
    return BiMetricValue(
        display=format_metric_display(definition, rate),
        raw=rate,
        pending=False,
        status=status,
        tooltip=tooltip,
    )


def _resolve_online_bug_escape_rate(
    definition: BiMetricDefinition,
    bundle: dict[str, int | float],
) -> BiMetricValue:
    total = int(bundle.get("total") or 0)
    filtered = int(bundle.get("filtered_count") or bundle.get("online_count") or 0)
    filtered_severe = int(bundle.get("filtered_severe_count") or 0)
    rate: float | None
    if total <= 0:
        rate = None
    else:
        rate = filtered / total
    if total <= 0 or rate is None:
        return BiMetricValue(
            display=definition.placeholder,
            raw=None,
            pending=False,
            status="neutral",
            tooltip="当前筛选条件下无缺陷数据",
        )

    rate_percent = float(rate) * 100
    severe_clamped = max(0, min(filtered_severe, filtered))
    other_count = max(0, filtered - severe_clamped)
    severe_pct = severe_clamped / float(total) * 100.0
    other_pct = other_count / float(total) * 100.0
    # 严重 ＜0.5%；其他 ＜5%
    if severe_pct >= 0.5 or other_pct >= 5.0:
        status: BiMetricStatus = "bad"
    else:
        status = "good"
    tooltip = (
        f"筛选缺陷 {filtered} 个 / 季度缺陷总数 {total} 个"
        f"（其中严重 {severe_clamped} 个，{severe_pct:.2f}%；"
        f"其他 {other_count} 个，{other_pct:.2f}%；"
        f"指标：严重等级缺陷逃逸率＜0.5%，其他等级缺陷逃逸率＜5%）"
    )
    return BiMetricValue(
        display=format_metric_display(definition, rate),
        raw=rate,
        pending=False,
        status=status,
        tooltip=tooltip,
    )


def _resolve_defect_count(
    definition: BiMetricDefinition,
    bundle: dict[str, int | float],
    *,
    status_category_done: bool | None = None,
) -> BiMetricValue:
    if status_category_done is True:
        count = int(bundle.get("closed_count") or 0)
    elif status_category_done is False:
        count = int(bundle.get("unclosed_count") or 0)
    else:
        count = int(bundle.get("total") or 0)
    tooltip = ""
    status: BiMetricStatus = "neutral"
    if definition.key == "defect_closed_loop_count":
        tooltip = "状态分类为「已完成」的缺陷数量"
        status = "good"
    elif definition.key == "defect_unclosed_count":
        tooltip = "状态分类非「已完成」的缺陷数量"
        status = "warning"
    return BiMetricValue(
        display=format_metric_display(definition, count),
        raw=count,
        pending=False,
        status=status,
        tooltip=tooltip,
    )
