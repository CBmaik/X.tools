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
) -> list[BiMetricTrendSeries]:
    """按所选迭代分别计算指标，供曲线图横轴对比。"""
    catalog = catalog or load_bi_metric_catalog()
    sprint_items = _normalize_sprints(sprints)
    if not sprint_items:
        return [
            BiMetricTrendSeries(definition=definition, points=[])
            for definition in catalog.metrics
        ]

    from components.http.alm_task_db_load import (
        _bi_sprint_scope_key,
        load_bi_scope_metric_bundles_by_sprints,
    )

    bundles_by_sprint = load_bi_scope_metric_bundles_by_sprints(
        project_uuid=str(project_uuid or "").strip(),
        project_name=str(project_name or "").strip(),
        sprints=sprint_items,
        create_time_start=str(created_start or "").strip(),
        create_time_end=str(created_end or "").strip(),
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
