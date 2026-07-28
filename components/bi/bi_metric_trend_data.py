"""BI 指标按迭代维度的曲线图数据解析。"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from components.bi.bi_metric_catalog import load_bi_metric_catalog
from components.bi.bi_metric_types import BiMetricCatalog, BiMetricDefinition, BiMetricValue
from components.bi.bi_metrics_resolver import resolve_bi_metrics_from_bundle


@dataclass(frozen=True)
class BiMetricTrendPoint:
    sprint_uuid: str
    sprint_name: str
    value: float | None
    # 逃逸率柱图：严重等级贡献的百分比（与 value 同单位）；其它趋势不传
    severe_value: float | None = None
    # 逃逸率柱图标注：季度缺陷总数 / 筛选缺陷数
    total_count: int | None = None
    filtered_count: int | None = None


@dataclass(frozen=True)
class BiMetricTrendSeries:
    definition: BiMetricDefinition
    points: list[BiMetricTrendPoint]


def metric_numeric_value(definition: BiMetricDefinition, value: BiMetricValue) -> float | None:
    """将指标值转为可绘图的数值；无法绘制时返回 None。"""
    if value.pending:
        return None
    raw = value.raw
    if raw is None:
        return None
    fmt = definition.format
    if fmt == "percent":
        try:
            number = float(raw)
        except (TypeError, ValueError):
            return None
        if 0 <= number <= 1:
            return number * 100.0
        return number
    if fmt == "integer":
        try:
            return float(int(raw))
        except (TypeError, ValueError):
            return None
    if fmt == "days":
        try:
            return float(int(raw))
        except (TypeError, ValueError):
            return None
    try:
        return float(raw)
    except (TypeError, ValueError):
        return None


def resolve_bi_metric_trends(
    *,
    project_uuid: str = "",
    project_name: str = "",
    sprints: list[dict[str, str]],
    created_start: str = "",
    created_end: str = "",
    catalog: BiMetricCatalog | None = None,
    owner_uuids: list[str] | None = None,
    owner_names: list[str] | None = None,
    software_problem_category_values: list[str] | None = None,
    defect_stage_values: list[str] | None = None,
) -> list[BiMetricTrendSeries]:
    """按所选迭代分别计算指标，供曲线图横轴对比。"""
    catalog = catalog or load_bi_metric_catalog()
    sprint_items = _normalize_sprints(sprints)
    if not sprint_items:
        return [
            BiMetricTrendSeries(definition=definition, points=[])
            for definition in catalog.metrics
        ]

    from components.alm.http.alm_task_db_load import (
        _bi_sprint_scope_key,
        load_bi_scope_metric_bundles_by_sprints,
    )

    bundles_by_sprint = load_bi_scope_metric_bundles_by_sprints(
        project_uuid=str(project_uuid or "").strip(),
        project_name=str(project_name or "").strip(),
        sprints=sprint_items,
        create_time_start=str(created_start or "").strip(),
        create_time_end=str(created_end or "").strip(),
        owner_uuids=owner_uuids,
        owner_names=owner_names,
        software_problem_category_values=software_problem_category_values,
        defect_stage_values=defect_stage_values,
    )
    values_by_sprint: list[tuple[dict[str, str], dict[str, BiMetricValue]]] = []
    for sprint in sprint_items:
        filters = {
            "project_uuid": str(project_uuid or "").strip(),
            "project_name": str(project_name or "").strip(),
            "sprint_uuid": sprint.get("sprint_uuid", ""),
            "sprint_name": sprint.get("sprint_name", ""),
            "created_start": str(created_start or "").strip(),
            "created_end": str(created_end or "").strip(),
        }
        scope_key = _bi_sprint_scope_key(
            sprint_uuid=sprint.get("sprint_uuid", ""),
            sprint_name=sprint.get("sprint_name", ""),
        )
        bundle = bundles_by_sprint.get(scope_key, {})
        values_by_sprint.append((sprint, resolve_bi_metrics_from_bundle(filters, bundle, catalog)))

    series_list: list[BiMetricTrendSeries] = []
    for definition in catalog.metrics:
        points: list[BiMetricTrendPoint] = []
        for sprint, values in values_by_sprint:
            metric_value = values.get(definition.key)
            numeric: float | None = None
            if metric_value is not None:
                numeric = metric_numeric_value(definition, metric_value)
            points.append(
                BiMetricTrendPoint(
                    sprint_uuid=sprint.get("sprint_uuid", ""),
                    sprint_name=sprint.get("sprint_name", ""),
                    value=numeric,
                )
            )
        series_list.append(BiMetricTrendSeries(definition=definition, points=points))
    return series_list


def _normalize_sprints(sprints: list[dict[str, Any]]) -> list[dict[str, str]]:
    items: list[dict[str, str]] = []
    seen: set[str] = set()
    for sprint in sprints or []:
        if not isinstance(sprint, dict):
            continue
        uuid = str(sprint.get("sprint_uuid", "") or "").strip()
        name = str(sprint.get("sprint_name", "") or "").strip()
        if not name and not uuid:
            continue
        key = f"uuid:{uuid}" if uuid else f"name:{name}"
        if key in seen:
            continue
        seen.add(key)
        items.append({"sprint_uuid": uuid, "sprint_name": name or uuid})
    return items


def resolve_bi_escape_rate_quarter_trends(
    *,
    project_uuid: str = "",
    project_name: str = "",
    sprint_uuid: str = "",
    sprint_name: str = "",
    years: list[int] | None = None,
    quarters: list[int] | None = None,
    owner_uuids: list[str] | None = None,
    owner_names: list[str] | None = None,
        software_problem_category_values: list[str] | None = None,
        defect_stage_values: list[str] | None = None,
        defect_level_values: list[str] | None = None,
        catalog: BiMetricCatalog | None = None,
) -> list[BiMetricTrendSeries]:
    """按年×季度桶计算线上 BUG 逃逸率对比序列。"""
    from components.bi.bi_metric_catalog import load_bi_escape_rate_metric_catalog
    from components.alm.http.alm_task_db_load import load_bi_escape_metric_bundles_by_quarters

    catalog = catalog or load_bi_escape_rate_metric_catalog()
    bundles = load_bi_escape_metric_bundles_by_quarters(
        project_uuid=str(project_uuid or "").strip(),
        project_name=str(project_name or "").strip(),
        sprint_uuid=str(sprint_uuid or "").strip(),
        sprint_name=str(sprint_name or "").strip(),
        years=years,
        quarters=quarters,
        owner_uuids=owner_uuids,
        owner_names=owner_names,
        software_problem_category_values=software_problem_category_values,
        defect_stage_values=defect_stage_values,
        defect_level_values=defect_level_values,
    )

    series_list: list[BiMetricTrendSeries] = []
    for definition in catalog.metrics:
        points: list[BiMetricTrendPoint] = []
        for label, bundle in bundles.items():
            filters = {
                "project_uuid": str(project_uuid or "").strip(),
                "project_name": str(project_name or "").strip(),
                "sprint_uuid": str(sprint_uuid or "").strip(),
                "sprint_name": str(sprint_name or "").strip(),
            }
            values = resolve_bi_metrics_from_bundle(filters, bundle, catalog)
            metric_value = values.get(definition.key)
            numeric: float | None = None
            if metric_value is not None:
                numeric = metric_numeric_value(definition, metric_value)
            severe_value: float | None = None
            total = int(bundle.get("total") or 0)
            filtered = int(bundle.get("filtered_count") or 0)
            filtered_severe = int(bundle.get("filtered_severe_count") or 0)
            if numeric is not None and total > 0:
                severe_raw = max(0.0, min(float(filtered_severe), float(filtered)))
                severe_pct = severe_raw / float(total) * 100.0
                severe_value = max(0.0, min(severe_pct, float(numeric)))
            points.append(
                BiMetricTrendPoint(
                    sprint_uuid=label,
                    sprint_name=label,
                    value=numeric,
                    severe_value=severe_value,
                    total_count=total,
                    filtered_count=filtered,
                )
            )
        series_list.append(BiMetricTrendSeries(definition=definition, points=points))
    return series_list
