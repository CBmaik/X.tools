"""BI 工作项数量：按负责人/项目/创建年月汇总。"""

from __future__ import annotations

from components.bi.bi_metric_catalog import load_bi_work_item_metric_catalog
from components.bi.bi_metric_trend_data import BiMetricTrendPoint, BiMetricTrendSeries


def resolve_bi_work_item_trends(
    *,
    project_uuid: str = "",
    project_name: str = "",
    assign_uuids: list[str] | None = None,
    assign_names: list[str] | None = None,
    years: list[int] | None = None,
    months: list[int] | None = None,
) -> list[BiMetricTrendSeries]:
    """按当前成员、项目与创建年月筛选统计工作项数量。"""
    from components.alm.http.alm_task_db_load import load_bi_work_item_period_counts

    catalog = load_bi_work_item_metric_catalog()
    definition = catalog.metrics[0] if catalog.metrics else None
    if definition is None:
        return []

    project_uuid = str(project_uuid or "").strip()
    project_name = str(project_name or "").strip()
    period_counts = load_bi_work_item_period_counts(
        project_uuid=project_uuid,
        project_name=project_name,
        assign_uuids=assign_uuids,
        assign_names=assign_names,
        years=years,
        months=months,
    )
    if not period_counts:
        label = project_name or "全部项目"
        period_counts = [(label, 0)]

    return [
        BiMetricTrendSeries(
            definition=definition,
            points=[
                BiMetricTrendPoint(
                    sprint_uuid=f"{index}:{label}",
                    sprint_name=label,
                    value=float(count),
                )
                for index, (label, count) in enumerate(period_counts)
            ],
        )
    ]
