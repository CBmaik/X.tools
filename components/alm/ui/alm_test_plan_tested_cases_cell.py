from __future__ import annotations

from dataclasses import dataclass

from PyQt6.QtCore import QRect
from PyQt6.QtGui import QFontMetrics, QPainter

from components.alm.ui.alm_test_plan_case_progress import (
    decode_test_plan_case_counts,
    test_plan_case_total_count,
)
from components.alm.ui.alm_test_plan_percent_bar_cell import (
    PercentBarCellData,
    hit_test_percent_bar_tooltip,
    paint_percent_bar_cell,
)
from components.alm.http.alm_ui_constants import AlmTaskRow


@dataclass(frozen=True)
class TestPlanTestedCasesSummary:
    tested: int
    total: int
    percent: int


def tested_cases_summary_from_row(row: AlmTaskRow | None) -> TestPlanTestedCasesSummary | None:
    if row is None:
        return None
    raw = str(row[14] if len(row) > 14 else "").strip()
    counts = decode_test_plan_case_counts(raw)
    total = test_plan_case_total_count(counts)
    if total <= 0:
        return None
    todo = max(0, int(counts.get("todo", 0) or 0))
    tested = max(0, total - todo)
    percent = int(round(tested / total * 100)) if total else 0
    return TestPlanTestedCasesSummary(tested=tested, total=total, percent=percent)


def format_tested_cases_percent_label(summary: TestPlanTestedCasesSummary) -> str:
    return f"{summary.percent}%"


def format_tested_cases_tooltip(summary: TestPlanTestedCasesSummary) -> str:
    return (
        f"已测用例：{summary.tested}\n"
        f"总用例：{summary.total}\n"
        f"完成度：{summary.percent}%"
    )


def _to_percent_bar_data(summary: TestPlanTestedCasesSummary) -> PercentBarCellData:
    percent = max(0, min(100, summary.percent))
    return PercentBarCellData(
        percent=percent,
        percent_label=format_tested_cases_percent_label(summary),
        fill_ratio=percent / 100.0,
    )


def hit_test_tested_cases_tooltip(
    *,
    local_x: int,
    local_y: int,
    cell_width: int,
    cell_height: int,
    metrics: QFontMetrics,
    row: AlmTaskRow | None,
) -> bool:
    summary = tested_cases_summary_from_row(row)
    if summary is None:
        return False
    return hit_test_percent_bar_tooltip(
        local_x=local_x,
        local_y=local_y,
        cell_width=cell_width,
        cell_height=cell_height,
        metrics=metrics,
        data=_to_percent_bar_data(summary),
    )


def paint_tested_cases_cell(
    painter: QPainter,
    cell_rect: QRect,
    row: AlmTaskRow | None,
) -> None:
    summary = tested_cases_summary_from_row(row)
    if summary is None:
        return
    paint_percent_bar_cell(painter, cell_rect, _to_percent_bar_data(summary))
