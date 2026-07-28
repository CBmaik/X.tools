from __future__ import annotations

import json
import re
from dataclasses import dataclass
from typing import Any

from PyQt6.QtCore import QRect, QRectF, Qt
from PyQt6.QtGui import QColor, QPainter, QPainterPath

from components.alm.http.alm_ui_constants import AlmTaskRow
from utils.design_tokens import color

_PROGRESS_JSON_PREFIX = "{"
_LEGACY_COUNT_RE = re.compile(r"(通过|失败|阻塞|跳过|待办)(\d+)")
_LEGACY_LABEL_TO_KEY = {
    "通过": "passed",
    "失败": "failed",
    "阻塞": "blocked",
    "跳过": "skipped",
    "待办": "todo",
}

BAR_HEIGHT = 8
BAR_HORIZONTAL_INSET = 10
BAR_VERTICAL_INSET = 6
MIN_SEGMENT_PX = 2


@dataclass(frozen=True)
class TestPlanCaseProgressSegment:
    key: str
    label: str
    count: int
    color: str
    percent: int
    start_ratio: float
    end_ratio: float


@dataclass(frozen=True)
class _CaseStatusSpec:
    key: str
    label: str
    color_token: str

    @property
    def color(self) -> str:
        return color(self.color_token)  # type: ignore[arg-type]


def _case_status_specs() -> tuple[_CaseStatusSpec, ...]:
    return (
        _CaseStatusSpec("passed", "通过", "status-success"),
        _CaseStatusSpec("failed", "失败", "status-danger"),
        _CaseStatusSpec("blocked", "阻塞", "status-warning"),
        _CaseStatusSpec("skipped", "跳过", "status-muted"),
        _CaseStatusSpec("todo", "待办", "status-info"),
    )


# 兼容旧引用：模块级常量改为惰性属性访问时的兜底键表（颜色经 .color 实时解析）
_CASE_STATUS_SPECS: tuple[_CaseStatusSpec, ...] = _case_status_specs()


def _normalize_count(value: str | int) -> int:
    return max(0, int(str(value or "0").strip() or 0))


def encode_test_plan_case_counts(
    *,
    passed: str | int = "",
    failed: str | int = "",
    blocked: str | int = "",
    skipped: str | int = "",
    todo: str | int = "",
) -> str:
    payload = {
        "passed": _normalize_count(passed),
        "failed": _normalize_count(failed),
        "blocked": _normalize_count(blocked),
        "skipped": _normalize_count(skipped),
        "todo": _normalize_count(todo),
    }
    return json.dumps(payload, ensure_ascii=False, separators=(",", ":"))


def decode_test_plan_case_counts(raw: str) -> dict[str, int]:
    text = str(raw or "").strip()
    counts = {spec.key: 0 for spec in _CASE_STATUS_SPECS}
    if text.startswith(_PROGRESS_JSON_PREFIX):
        try:
            parsed = json.loads(text)
            if isinstance(parsed, dict):
                for spec in _CASE_STATUS_SPECS:
                    counts[spec.key] = max(0, int(parsed.get(spec.key, 0) or 0))
                return counts
        except (TypeError, ValueError, json.JSONDecodeError):
            pass
    for label, count_text in _LEGACY_COUNT_RE.findall(text):
        key = _LEGACY_LABEL_TO_KEY.get(label)
        if key:
            counts[key] = int(count_text)
    return counts


def format_test_plan_tested_cases(counts: dict[str, int]) -> str:
    """已测用例列：已测数/总数。总数=各状态用例数之和，已测数=总数-待办数。"""
    total = test_plan_case_total_count(counts)
    if total <= 0:
        return ""
    todo = max(0, int(counts.get("todo", 0) or 0))
    tested = total - todo
    return f"{tested}/{total}"


def test_plan_case_total_count(counts: dict[str, int]) -> int:
    """测试计划关联用例总数（各状态计数之和）。"""
    return sum(max(0, int(counts.get(spec.key, 0) or 0)) for spec in _CASE_STATUS_SPECS)


def test_plan_case_total_from_row(row: AlmTaskRow | None) -> int:
    if row is None:
        return 0
    raw = str(row[14] if len(row) > 14 else "").strip()
    return test_plan_case_total_count(decode_test_plan_case_counts(raw))


def sum_test_plan_case_totals(rows: list[AlmTaskRow] | tuple[AlmTaskRow, ...] | None) -> int:
    """汇总多个测试计划行的用例总数（用于 Tab 角标）。"""
    if not rows:
        return 0
    return sum(test_plan_case_total_from_row(row) for row in rows)


def build_test_plan_case_progress_segments(counts: dict[str, int]) -> list[TestPlanCaseProgressSegment]:
    total = sum(max(0, int(counts.get(spec.key, 0) or 0)) for spec in _CASE_STATUS_SPECS)
    if total <= 0:
        return []

    segments: list[TestPlanCaseProgressSegment] = []
    cursor = 0.0
    for spec in _CASE_STATUS_SPECS:
        count = max(0, int(counts.get(spec.key, 0) or 0))
        if count <= 0:
            continue
        ratio = count / total
        percent = int(round(ratio * 100))
        segments.append(
            TestPlanCaseProgressSegment(
                key=spec.key,
                label=spec.label,
                count=count,
                color=spec.color,
                percent=percent,
                start_ratio=cursor,
                end_ratio=cursor + ratio,
            )
        )
        cursor += ratio
    if segments:
        segments[-1] = TestPlanCaseProgressSegment(
            key=segments[-1].key,
            label=segments[-1].label,
            count=segments[-1].count,
            color=segments[-1].color,
            percent=100 - sum(item.percent for item in segments[:-1]),
            start_ratio=segments[-1].start_ratio,
            end_ratio=1.0,
        )
    return segments


def test_plan_case_progress_segments_from_row(row: AlmTaskRow | None) -> list[TestPlanCaseProgressSegment]:
    if row is None:
        return []
    raw = str(row[14] if len(row) > 14 else "").strip()
    return build_test_plan_case_progress_segments(decode_test_plan_case_counts(raw))


def progress_bar_rect(cell_rect: QRect) -> QRectF:
    width = max(0.0, float(cell_rect.width() - BAR_HORIZONTAL_INSET * 2))
    height = float(BAR_HEIGHT)
    left = float(cell_rect.left() + BAR_HORIZONTAL_INSET)
    top = float(cell_rect.top() + max(0, (cell_rect.height() - BAR_HEIGHT) // 2))
    return QRectF(left, top, width, height)


def hit_test_progress_segment(
    row: AlmTaskRow | None,
    *,
    local_x: int,
    cell_width: int,
) -> TestPlanCaseProgressSegment | None:
    segments = test_plan_case_progress_segments_from_row(row)
    inner_width = max(0, int(cell_width) - BAR_HORIZONTAL_INSET * 2)
    if not segments or inner_width <= 0:
        return None
    offset = max(0, int(local_x) - BAR_HORIZONTAL_INSET)
    widths = _segment_pixel_widths(segments, float(inner_width))
    cursor = 0.0
    for segment, width in zip(segments, widths, strict=True):
        next_cursor = cursor + width
        if offset < next_cursor or segment is segments[-1]:
            return segment
        cursor = next_cursor
    return segments[-1]


def format_progress_segment_tooltip(
    segment: TestPlanCaseProgressSegment,
    *,
    counts: dict[str, int] | None = None,
) -> str:
    if not counts:
        return f"{segment.label}: {segment.count} ({segment.percent}%)"

    total = sum(max(0, int(counts.get(spec.key, 0) or 0)) for spec in _CASE_STATUS_SPECS)
    tested = sum(max(0, int(counts.get(key, 0) or 0)) for key in ("passed", "failed", "blocked", "skipped"))

    if segment.key == "passed":
        basis = total
        if basis <= 0:
            return f"{segment.label}: {segment.count} (0%)"
        share = segment.count / basis * 100
        return f"{segment.label}: {segment.count} (通过率 {share:.1f}%)"

    if segment.key == "todo":
        basis = total
        if basis <= 0:
            return f"{segment.label}: {segment.count} (0%)"
        share = segment.count / basis * 100
        return f"{segment.label}: {segment.count} (占计划 {share:.1f}%)"

    basis = tested
    if basis <= 0:
        return f"{segment.label}: {segment.count} (0%)"
    share = segment.count / basis * 100
    return f"{segment.label}: {segment.count} (占已测 {share:.1f}%)"


def _segment_pixel_widths(segments: list[TestPlanCaseProgressSegment], total_width: float) -> list[float]:
    if not segments or total_width <= 0:
        return []
    widths: list[float] = []
    consumed = 0.0
    for index, segment in enumerate(segments):
        if index == len(segments) - 1:
            widths.append(max(0.0, total_width - consumed))
            continue
        width = total_width * (segment.end_ratio - segment.start_ratio)
        if segment.count > 0 and width < MIN_SEGMENT_PX:
            width = float(MIN_SEGMENT_PX)
        widths.append(width)
        consumed += width
    return widths


def paint_test_plan_case_progress_bar(
    painter: QPainter,
    cell_rect: QRect,
    row: AlmTaskRow | None,
) -> None:
    segments = test_plan_case_progress_segments_from_row(row)
    bar = progress_bar_rect(cell_rect)
    if bar.width() <= 0:
        return

    painter.save()
    painter.setPen(Qt.PenStyle.NoPen)
    radius = BAR_HEIGHT / 2
    from components.alm.support.color_utils import qcolor_from_css
    from components.alm.theme_bridge import global_theme_manager

    track_color = qcolor_from_css(global_theme_manager.tokens.table_border)
    painter.setBrush(track_color)
    painter.drawRoundedRect(bar, radius, radius)

    if not segments:
        painter.restore()
        return

    clip_path = QPainterPath()
    clip_path.addRoundedRect(bar, radius, radius)
    painter.setClipPath(clip_path)

    widths = _segment_pixel_widths(segments, bar.width())
    left = bar.left()
    for segment, width in zip(segments, widths, strict=True):
        if width <= 0:
            continue
        painter.setBrush(QColor(segment.color))
        painter.drawRect(QRectF(left, bar.top(), width, bar.height()))
        left += width
    painter.restore()
