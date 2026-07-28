"""工作项可视化：创建时间年月级联多选筛选。"""

from __future__ import annotations

from components.bi.bi_cascaded_period_filter import BiCascadedPeriodFilter


class BiWorkItemCreatedPeriodFilter(BiCascadedPeriodFilter):
    """年、月均可多选；选多个年份时禁用月份。"""

    def __init__(self, parent=None) -> None:
        super().__init__(
            parent,
            secondary="month",
            label_width=24,
            object_name="BiWorkItemCreatedPeriodFilter",
            default_latest_year=False,
        )
