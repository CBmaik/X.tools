from __future__ import annotations

import re
from dataclasses import dataclass

from PyQt6.QtCore import QRect
from PyQt6.QtGui import QFontMetrics, QPainter

from components.alm.ui.alm_test_plan_percent_bar_cell import (
    PercentBarCellData,
    hit_test_percent_bar_tooltip,
    paint_percent_bar_cell,
)
from components.alm.http.alm_test_plan_case_step_db import TEST_PLAN_STEP_STATS_SYNCING_LABEL
from components.alm.http.alm_ui_constants import AlmTaskRow

_STATS_RE = re.compile(r"^(\d+)\s*/\s*(\d+)\s+(\d+)\s*%?\s*$")


@dataclass(frozen=True)
class ActualStepStats:
    filled: int
    total: int
    percent: int
    raw: str
    syncing: bool = False


def parse_actual_result_step_stats(raw: str) -> ActualStepStats | None:
    text = str(raw or "").strip()
    if not text:
        return None
    if text == TEST_PLAN_STEP_STATS_SYNCING_LABEL:
        return ActualStepStats(filled=0, total=0, percent=0, raw=text, syncing=True)
    match = _STATS_RE.match(text)
    if not match:
        return None
    filled = max(0, int(match.group(1)))
    total = max(0, int(match.group(2)))
    percent = max(0, min(100, int(match.group(3))))
    if total <= 0:
        return None
    return ActualStepStats(filled=filled, total=total, percent=percent, raw=text)


def actual_step_stats_row_field(row: AlmTaskRow | None, *, test_plan_detail: bool) -> str:
    if row is None:
        return ""
    index = 18 if test_plan_detail else 13
    return str(row[index] if len(row) > index else "").strip()


def actual_step_stats_from_row(
    row: AlmTaskRow | None,
    *,
    test_plan_detail: bool,
) -> ActualStepStats | None:
    return parse_actual_result_step_stats(
        actual_step_stats_row_field(row, test_plan_detail=test_plan_detail)
    )


def format_actual_step_stats_percent_label(stats: ActualStepStats) -> str:
    if stats.syncing:
        return stats.raw
    return f"{stats.percent}%"


def format_actual_step_stats_tooltip(stats: ActualStepStats) -> str:
    if stats.syncing:
        return "正在同步实际结果数据…"
    return (
        f"已填实际结果：{stats.filled}\n"
        f"总步骤：{stats.total}\n"
        f"完成度：{stats.percent}%"
    )


def _to_percent_bar_data(stats: ActualStepStats) -> PercentBarCellData:
    if stats.syncing:
        return PercentBarCellData(
            percent=0,
            percent_label="",
            fill_ratio=0.0,
            muted_text=stats.raw,
        )
    percent = max(0, min(100, stats.percent))
    return PercentBarCellData(
        percent=percent,
        percent_label=format_actual_step_stats_percent_label(stats),
        fill_ratio=percent / 100.0,
    )


def hit_test_actual_step_stats_tooltip(
    *,
    local_x: int,
    local_y: int,
    cell_width: int,
    cell_height: int,
    metrics: QFontMetrics,
    stats: ActualStepStats | None,
) -> bool:
    if stats is None:
        return False
    return hit_test_percent_bar_tooltip(
        local_x=local_x,
        local_y=local_y,
        cell_width=cell_width,
        cell_height=cell_height,
        metrics=metrics,
        data=_to_percent_bar_data(stats),
        full_cell_on_muted=stats.syncing,
    )


def paint_actual_step_stats_cell(
    painter: QPainter,
    cell_rect: QRect,
    row: AlmTaskRow | None,
    *,
    test_plan_detail: bool,
) -> None:
    stats = actual_step_stats_from_row(row, test_plan_detail=test_plan_detail)
    if stats is None:
        return
    paint_percent_bar_cell(painter, cell_rect, _to_percent_bar_data(stats))
