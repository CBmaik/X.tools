"""BI 趋势图卡片网格布局：列跨度与高度规格。"""

from __future__ import annotations

from dataclasses import dataclass

from components.bi.bi_metric_line_chart import BiMetricLineChart

DEFAULT_GRID_COLUMNS = 3
MIN_COL_SPAN = 1
MAX_COL_SPAN = 3
MIN_CHART_WIDTH = 280
MIN_CHART_HEIGHT = 180
MAX_CHART_HEIGHT = 560
DEFAULT_CHART_HEIGHT = BiMetricLineChart.MIN_CHART_HEIGHT


@dataclass(frozen=True)
class BiChartLayoutSpec:
    col_span: int = 1
    min_height: int = DEFAULT_CHART_HEIGHT
    fixed_width: int | None = None

    def normalized(self, *, columns: int = DEFAULT_GRID_COLUMNS) -> BiChartLayoutSpec:
        max_span = max(MIN_COL_SPAN, min(MAX_COL_SPAN, columns))
        span = max(MIN_COL_SPAN, min(max_span, int(self.col_span)))
        height = max(MIN_CHART_HEIGHT, min(MAX_CHART_HEIGHT, int(self.min_height)))
        fixed_width: int | None = None
        if self.fixed_width is not None:
            fixed_width = max(MIN_CHART_WIDTH, min(int(self.fixed_width), 10_000))
        return BiChartLayoutSpec(col_span=span, min_height=height, fixed_width=fixed_width)


def normalize_col_span(value: object, *, columns: int = DEFAULT_GRID_COLUMNS) -> int:
    max_span = max(MIN_COL_SPAN, min(MAX_COL_SPAN, columns))
    try:
        span = int(value)  # type: ignore[arg-type]
    except (TypeError, ValueError):
        span = MIN_COL_SPAN
    return max(MIN_COL_SPAN, min(max_span, span))


def normalize_min_height(value: object) -> int:
    try:
        height = int(value)  # type: ignore[arg-type]
    except (TypeError, ValueError):
        height = DEFAULT_CHART_HEIGHT
    return max(MIN_CHART_HEIGHT, min(MAX_CHART_HEIGHT, height))


def normalize_fixed_width(value: object) -> int | None:
    if value is None:
        return None
    try:
        width = int(value)  # type: ignore[arg-type]
    except (TypeError, ValueError):
        return None
    if width <= 0:
        return None
    return max(MIN_CHART_WIDTH, width)


def col_span_for_width(
    width: float,
    *,
    column_unit_width: float,
    columns: int = DEFAULT_GRID_COLUMNS,
) -> int:
    unit = max(MIN_CHART_WIDTH, float(column_unit_width))
    ratio = max(1.0, float(width)) / unit
    if ratio < 1.35:
        span = 1
    elif ratio < 2.35:
        span = 2
    else:
        span = 3
    return normalize_col_span(span, columns=columns)


def span_width_for_columns(
    col_span: int,
    *,
    column_unit_width: float,
    columns: int = DEFAULT_GRID_COLUMNS,
    horizontal_spacing: float = 14.0,
) -> int:
    span = normalize_col_span(col_span, columns=columns)
    unit = max(MIN_CHART_WIDTH, float(column_unit_width))
    spacing = max(0.0, float(horizontal_spacing))
    return int(unit * span + spacing * max(0, span - 1))


def compute_grid_placements(
    items: list[tuple[str, int]],
    *,
    columns: int = DEFAULT_GRID_COLUMNS,
) -> dict[str, tuple[int, int, int]]:
    """按可见顺序流式放置卡片，返回 metric_key -> (row, col, col_span)。"""
    bounded_columns = max(1, min(MAX_COL_SPAN, columns))
    placements: dict[str, tuple[int, int, int]] = {}
    row = 0
    col = 0
    for key, raw_span in items:
        span = normalize_col_span(raw_span, columns=bounded_columns)
        if col > 0 and col + span > bounded_columns:
            col = 0
            row += 1
        placements[key] = (row, col, span)
        col += span
        if col >= bounded_columns:
            col = 0
            row += 1
    return placements
