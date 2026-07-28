"""线上 BUG 逃逸率：创建时间年/季度多选筛选。"""

from __future__ import annotations

from components.bi.bi_cascaded_period_filter import BiCascadedPeriodFilter


class BiEscapeCreatedPeriodFilter(BiCascadedPeriodFilter):
    """年、季度均可多选；未选年份时禁用季度。多年份时季度仍可选。"""

    def __init__(self, parent=None) -> None:
        super().__init__(
            parent,
            secondary="quarter",
            label_width=24,
            object_name="BiEscapeCreatedPeriodFilter",
            secondary_max_width=120,
            year_max_width=120,
            default_latest_year=True,
        )
