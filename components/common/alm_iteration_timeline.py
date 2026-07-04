"""ALM 迭代时间节点图：4 周迭代，第四周与下一迭代预热重合（图二逻辑）。"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date, timedelta

from PyQt6.QtCore import QPointF, QRectF, Qt, QTimer
from PyQt6.QtGui import (
    QBrush,
    QColor,
    QFont,
    QFontMetrics,
    QLinearGradient,
    QMouseEvent,
    QPainter,
    QPainterPath,
    QPen,
    QPaintEvent,
    QWheelEvent,
)
from PyQt6.QtWidgets import QFrame, QHBoxLayout, QLabel, QSizePolicy, QVBoxLayout, QWidget

from components.custom_scroll_area import CustomScrollArea

from utils.color_utils import qcolor_from_css
from utils.theme_manager import global_theme_manager

ITERATION_WEEKS = 4
WORK_DAYS_PER_WEEK = 5
WEEKDAY_LABELS = ("周一", "周二", "周三", "周四", "周五")
WEEK_LABELS = ("第一周", "第二周", "第三周", "第四周")

OVERLAP_PREP_START_WEEKS = 3.0 + 1.0 / WORK_DAYS_PER_WEEK
ITERATION_BOUNDARY_WEEKS = float(ITERATION_WEEKS)
TOTAL_CHART_WEEKS = ITERATION_WEEKS + ITERATION_WEEKS

CHART_WEEK_WIDTH_PX = 185
MARGIN_L = 28
MARGIN_R = 28
MARGIN_T = 6
MARGIN_B = 4
LANE_TITLE_H = 18
PHASE_STRIP_H = 26
RELEASE_BADGE_H = 26
LABEL_TIER_H = 16
LABEL_TIERS_ABOVE = 4
AXIS_ROW_H = 26
LABEL_TIERS_BELOW = 3
OVERLAP_X_STRETCH = 1.48
MILESTONE_ROW_H = 22
BRACKET_H = 34
CROSS_VERSION_ROW_H = 32
LANE_BODY_H = (
    PHASE_STRIP_H
    + RELEASE_BADGE_H
    + LABEL_TIERS_ABOVE * LABEL_TIER_H
    + AXIS_ROW_H
    + LABEL_TIERS_BELOW * LABEL_TIER_H
    + MILESTONE_ROW_H
)
RELEASE_WEEKDAY_KEYS = frozenset({"submit", "pre_release", "prod_release", "next_submit", "next_pre_release", "next_prod_release"})
# 主节点 → 同期子任务（在当前节点聚焦卡与时间轴分组中展示）
NODE_CHILDREN: dict[str, tuple[str, ...]] = {
    "w1_dev": ("w1_ued",),
    "w2_dev": ("w2_unit", "w2_case"),
    "submit": ("code_review", "w2_case"),
    "w3_test_fix": ("w3_ued",),
    "pre_release": ("fix_pre", "accept_pre"),
}
# 跨版本重合期：与当前主节点并行的下一迭代子节点（按锚点日筛选）
OVERLAP_PARALLEL_BY_ANCHOR: dict[str, tuple[str, ...]] = {
    "prod_release": ("prep_tech",),
    "pre_release": ("prep_review",),
}
LANE_H = LANE_TITLE_H + LANE_BODY_H
LANE_BLOCK_H = LANE_H + BRACKET_H + 6
NEXT_LANE_TITLE_H = 14
NEXT_PHASE_STRIP_H = 12
NEXT_AXIS_ROW_H = 14
NEXT_LABEL_TIER_H = 13
NEXT_LABEL_TIERS_BELOW = 1
NEXT_BRACKET_H = 14
NEXT_LANE_BODY_H = NEXT_PHASE_STRIP_H + NEXT_AXIS_ROW_H + NEXT_LABEL_TIERS_BELOW * NEXT_LABEL_TIER_H
NEXT_LANE_H = NEXT_LANE_TITLE_H + NEXT_LANE_BODY_H
NEXT_LANE_BLOCK_H = NEXT_LANE_H + NEXT_BRACKET_H + 2
NEXT_DISPLAY_NODE_KEYS = frozenset({"prep_review", "prep_tech", "next_start"})
MIN_LABEL_GAP = 10
MAX_LABEL_H_SHIFT_STEPS = 5
POPUP_LAYOUT_MARGIN = 28


@dataclass(frozen=True)
class TimelineNode:
    key: str
    label: str
    position_weeks: float
    kind: str
    note: str = ""


@dataclass(frozen=True)
class TimelinePhaseBand:
    key: str
    header: str
    start_week: float
    end_week: float


@dataclass(frozen=True)
class IterationLane:
    index: int
    version: str
    role: str
    start: date
    nodes: tuple[TimelineNode, ...]
    phases: tuple[TimelinePhaseBand, ...]
    span_start_weeks: float
    span_end_weeks: float


@dataclass(frozen=True)
class TimelineViewport:
    anchor_date: date
    iteration_start: date
    current_week: int
    current_weekday: int
    current_weekday_label: str
    current_phase_label: str
    current_milestone_label: str
    current_position_weeks: float
    current_anchor_key: str
    current_child_nodes: tuple[TimelineNode, ...]
    current_parallel_nodes: tuple[TimelineNode, ...]
    next_iteration_status: str
    in_overlap_zone: bool
    lanes: tuple[IterationLane, ...]


@dataclass
class _LabelPlacement:
    text: str
    anchor_x: float
    rect: QRectF
    color_key: str
    node_key: str
    sub_text: str = ""
    above_axis: bool = True


def _subtract_workdays(from_day: date, workdays: int) -> date:
    current = from_day
    remaining = workdays
    while remaining > 0:
        current -= timedelta(days=1)
        if current.weekday() < 5:
            remaining -= 1
    return current


def _align_monday(day: date) -> date:
    current = day
    while current.weekday() != 0:
        current -= timedelta(days=1)
    return current


def _add_workdays(from_day: date, workdays: int) -> date:
    current = from_day
    remaining = workdays
    while remaining > 0:
        current += timedelta(days=1)
        if current.weekday() < 5:
            remaining -= 1
    return current


def _workday_offset(start: date, target: date) -> int:
    if target < start:
        return 0
    offset = 0
    current = start
    while current < target:
        current += timedelta(days=1)
        if current.weekday() < 5:
            offset += 1
    return offset


def _offset_to_week_day(workday_offset: int) -> tuple[int, int]:
    week = workday_offset // WORK_DAYS_PER_WEEK + 1
    day = workday_offset % WORK_DAYS_PER_WEEK
    return min(ITERATION_WEEKS, max(1, week)), day


def _week_day_to_position(week: int, day: int) -> float:
    return (week - 1) + day / WORK_DAYS_PER_WEEK


def _weekday_index(position_weeks: float) -> int:
    base = position_weeks
    if base >= ITERATION_BOUNDARY_WEEKS:
        base -= ITERATION_BOUNDARY_WEEKS
    whole = int(base)
    frac = base - whole
    return min(WORK_DAYS_PER_WEEK - 1, max(0, int(round(frac * WORK_DAYS_PER_WEEK))))


def _default_phases() -> tuple[TimelinePhaseBand, ...]:
    return (
        TimelinePhaseBand("w1", "开发启动", 0.0, 1.0),
        TimelinePhaseBand("w2", "开发评审", 1.0, 2.0),
        TimelinePhaseBand("w3", "测试验证", 2.0, 3.0),
        TimelinePhaseBand("w4", "发布上线", 3.0, 4.0),
    )


def _current_iteration_nodes() -> tuple[TimelineNode, ...]:
    """当前迭代 W1~W4 节点（对齐专业路线图：第三周周一提测切入测试）。"""
    return (
        TimelineNode("start", "迭代开始", 0.0, "milestone"),
        TimelineNode("w1_dev", "开发", _week_day_to_position(1, 1), "task"),
        TimelineNode("w1_ued", "UED评审", _week_day_to_position(1, 3), "task"),
        TimelineNode("w2_dev", "开发", _week_day_to_position(2, 0), "task"),
        TimelineNode("w2_unit", "单元测试30%", _week_day_to_position(2, 2), "task"),
        TimelineNode("w2_case", "测试用例评审", _week_day_to_position(2, 4), "task"),
        TimelineNode("submit", "提测", _week_day_to_position(3, 0), "release", "提测"),
        TimelineNode("code_review", "代码审核", _week_day_to_position(3, 0) + 0.02, "task"),
        TimelineNode("w3_test_fix", "测试&代码修复", _week_day_to_position(3, 2), "task"),
        TimelineNode("w3_ued", "UED走查", _week_day_to_position(3, 4), "task"),
        TimelineNode("fix_pre", "代码修复", _week_day_to_position(4, 0) + 0.08, "task"),
        TimelineNode("pre_release", "发布预发", _week_day_to_position(4, 0), "release", "发布预发"),
        TimelineNode("accept_pre", "产品验收预发", _week_day_to_position(4, 1), "task", "周二至周四"),
        TimelineNode("prod_release", "发布生产", _week_day_to_position(4, 3), "release", "发布生产"),
        TimelineNode("accept_prod", "产品验收生产", _week_day_to_position(4, 4), "task"),
        TimelineNode("end", "迭代结束", ITERATION_BOUNDARY_WEEKS - 0.02, "milestone"),
    )


def _next_iteration_prep_nodes() -> tuple[TimelineNode, ...]:
    return (
        TimelineNode("prep_review", "需求评审", _week_day_to_position(4, 2), "prep"),
        TimelineNode("prep_tech", "技术方案评审", _week_day_to_position(4, 3), "prep"),
    )


def _next_iteration_nodes() -> tuple[TimelineNode, ...]:
    base = ITERATION_BOUNDARY_WEEKS
    return (
        TimelineNode("next_start", "迭代开始", base, "milestone"),
        TimelineNode("next_w1_dev", "开发", base + _week_day_to_position(1, 1), "task"),
        TimelineNode("next_w1_ued", "UED评审", base + _week_day_to_position(1, 3), "task"),
        TimelineNode("next_w2_dev", "开发", base + _week_day_to_position(2, 0), "task"),
        TimelineNode("next_w2_unit", "单元测试30%", base + _week_day_to_position(2, 2), "task"),
        TimelineNode("next_w2_case", "测试用例评审", base + _week_day_to_position(2, 4), "task"),
        TimelineNode("next_submit", "提测", base + _week_day_to_position(3, 0), "release", "提测"),
        TimelineNode("next_code_review", "代码审核", base + _week_day_to_position(3, 0) + 0.02, "task"),
        TimelineNode("next_w3_test_fix", "测试&代码修复", base + _week_day_to_position(3, 2), "task"),
        TimelineNode("next_w3_ued", "UED走查", base + _week_day_to_position(3, 4), "task"),
        TimelineNode("next_fix_pre", "代码修复", base + _week_day_to_position(4, 0) + 0.08, "task"),
        TimelineNode("next_pre_release", "发布预发", base + _week_day_to_position(4, 0), "release", "发布预发"),
        TimelineNode("next_accept_pre", "产品验收预发", base + _week_day_to_position(4, 1), "task", "周二至周四"),
        TimelineNode("next_prod_release", "发布生产", base + _week_day_to_position(4, 3), "release", "发布生产"),
        TimelineNode("next_accept_prod", "产品验收生产", base + _week_day_to_position(4, 4), "task"),
        TimelineNode("next_end", "迭代结束", base + ITERATION_BOUNDARY_WEEKS - 0.02, "milestone"),
    )


def _child_parent_map() -> dict[str, str]:
    mapping: dict[str, str] = {}
    for parent, children in NODE_CHILDREN.items():
        for child in children:
            mapping[child] = parent
    return mapping


def _node_display_label(node: TimelineNode) -> str:
    if node.kind == "release" and node.note:
        return node.note
    return node.label


def _resolve_anchor_node(
    nodes: tuple[TimelineNode, ...],
    position_weeks: float,
) -> TimelineNode:
    closest = min(nodes, key=lambda node: abs(node.position_weeks - position_weeks))
    parent_map = _child_parent_map()
    if closest.key not in parent_map:
        return closest
    parent = next(node for node in nodes if node.key == parent_map[closest.key])
    if abs(parent.position_weeks - position_weeks) <= abs(closest.position_weeks - position_weeks) + 0.18:
        return parent
    return closest


def _collect_child_nodes(
    anchor: TimelineNode,
    nodes: tuple[TimelineNode, ...],
    position_weeks: float,
) -> tuple[TimelineNode, ...]:
    child_keys = NODE_CHILDREN.get(anchor.key, ())
    if not child_keys:
        return ()
    by_key = {node.key: node for node in nodes}
    items: list[TimelineNode] = []
    for key in child_keys:
        node = by_key.get(key)
        if node is None:
            continue
        if abs(node.position_weeks - position_weeks) > 0.14:
            continue
        items.append(node)
    return tuple(items)


def _collect_parallel_nodes(
    anchor_key: str,
    next_nodes: tuple[TimelineNode, ...],
    *,
    in_overlap: bool,
) -> tuple[TimelineNode, ...]:
    if not in_overlap:
        return ()
    parallel_keys = OVERLAP_PARALLEL_BY_ANCHOR.get(anchor_key, ())
    if not parallel_keys:
        return ()
    by_key = {node.key: node for node in next_nodes}
    return tuple(by_key[key] for key in parallel_keys if key in by_key)


def build_timeline_viewport(anchor: date | None = None) -> TimelineViewport:
    today = anchor or date.today()
    work_offset = (3 - 1) * WORK_DAYS_PER_WEEK + 4
    iter_start = _align_monday(_subtract_workdays(today, work_offset))
    actual_offset = _workday_offset(iter_start, today)
    current_week, current_day = _offset_to_week_day(actual_offset)
    current_position = _week_day_to_position(current_week, current_day)

    phases = _default_phases()
    current_nodes = _current_iteration_nodes()

    phase_label = "测试验证"
    milestone_label = "UED走查"
    anchor_node = _resolve_anchor_node(current_nodes, current_position)
    if abs(anchor_node.position_weeks - current_position) < 0.22:
        milestone_label = _node_display_label(anchor_node)
    for band in phases:
        if band.start_week <= current_position < band.end_week:
            phase_label = band.header
            break

    child_nodes = _collect_child_nodes(anchor_node, current_nodes, current_position)

    in_overlap = OVERLAP_PREP_START_WEEKS <= current_position <= ITERATION_BOUNDARY_WEEKS
    if in_overlap:
        next_status = "跨版本迭代周期：发布收尾与下一迭代预热并行"
    elif current_position < OVERLAP_PREP_START_WEEKS:
        next_status = "待进入重合期（第四周周二启动下一迭代预热）"
    else:
        next_status = "下一迭代已正式启动"

    base_index = max(1, actual_offset // (ITERATION_WEEKS * WORK_DAYS_PER_WEEK) + 1)
    lanes = (
        IterationLane(
            index=base_index,
            version="V1.0",
            role="current",
            start=iter_start,
            nodes=current_nodes,
            phases=phases,
            span_start_weeks=0.0,
            span_end_weeks=ITERATION_BOUNDARY_WEEKS,
        ),
        IterationLane(
            index=base_index + 1,
            version="V1.1",
            role="next",
            start=_add_workdays(iter_start, ITERATION_WEEKS * WORK_DAYS_PER_WEEK),
            nodes=_next_iteration_prep_nodes() + _next_iteration_nodes(),
            phases=phases,
            span_start_weeks=OVERLAP_PREP_START_WEEKS,
            span_end_weeks=TOTAL_CHART_WEEKS,
        ),
    )

    parallel_nodes = _collect_parallel_nodes(
        anchor_node.key,
        lanes[1].nodes,
        in_overlap=in_overlap,
    )
    weekday_label = WEEKDAY_LABELS[min(current_day, len(WEEKDAY_LABELS) - 1)]
    return TimelineViewport(
        anchor_date=today,
        iteration_start=iter_start,
        current_week=current_week,
        current_weekday=current_day,
        current_weekday_label=weekday_label,
        current_phase_label=phase_label,
        current_milestone_label=milestone_label,
        current_position_weeks=current_position,
        current_anchor_key=anchor_node.key,
        current_child_nodes=child_nodes,
        current_parallel_nodes=parallel_nodes,
        next_iteration_status=next_status,
        in_overlap_zone=in_overlap,
        lanes=lanes,
    )


def _node_kind_color(kind: str) -> str:
    tokens = global_theme_manager.tokens
    is_dark = global_theme_manager.is_dark
    if kind == "prep":
        return "#5856d6" if not is_dark else "#5e5ce6"
    if kind == "milestone":
        return "#ff9500" if not is_dark else "#ff9f0a"
    return tokens.accent


def current_node_header_display(anchor: date | None = None) -> tuple[str, str, str]:
    """主窗口头部展示：摘要文案、节点色、完整提示。"""
    view = build_timeline_header_node_view(anchor)
    return view.summary_text, view.accent_color, view.tooltip


@dataclass(frozen=True)
class TimelineHeaderNodeView:
    summary_text: str
    accent_color: str
    tooltip: str


def build_timeline_header_node_view(anchor: date | None = None) -> TimelineHeaderNodeView:
    viewport = build_timeline_viewport(anchor)
    anchor_node = next(
        node for node in viewport.lanes[0].nodes if node.key == viewport.current_anchor_key
    )
    parts = [viewport.current_phase_label]
    milestone = viewport.current_milestone_label
    if milestone and milestone not in parts:
        parts.append(milestone)
    for node in (*viewport.current_child_nodes, *viewport.current_parallel_nodes):
        label = _node_display_label(node)
        if label not in parts:
            parts.append(label)
    summary_text = " · ".join(parts)
    tooltip = (
        f"第{viewport.current_week}周 {viewport.current_weekday_label}"
        f" · {viewport.current_phase_label} · {viewport.current_milestone_label}"
    )
    child_labels = [
        _node_display_label(node)
        for node in (*viewport.current_child_nodes, *viewport.current_parallel_nodes)
    ]
    if child_labels:
        tooltip += "\n子节点：" + "、".join(child_labels)
    tooltip += "\n点击查看迭代时间节点图"
    return TimelineHeaderNodeView(
        summary_text=summary_text,
        accent_color=_node_kind_color(anchor_node.kind),
        tooltip=tooltip,
    )


class AlmTimelineHeaderStatusStrip(QFrame):
    """主页面头部：泰无界节点 · 主节点 + 子节点（单行简洁），点击打开时间节点图。"""

    def __init__(self, popup_anchor: QWidget, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("AppPageHeaderTimelineStrip")
        self._popup_anchor = popup_anchor
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.setAttribute(Qt.WidgetAttribute.WA_Hover, False)
        layout = QHBoxLayout(self)
        layout.setContentsMargins(4, 2, 8, 2)
        layout.setSpacing(4)
        self._prefix = QLabel("泰无界节点：", self)
        self._prefix.setObjectName("AppPageHeaderTimelinePrefix")
        self._prefix.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self._summary = QLabel(self)
        self._summary.setObjectName("AppPageHeaderTimelineSummary")
        self._summary.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        layout.addWidget(self._prefix)
        layout.addWidget(self._summary, 0, Qt.AlignmentFlag.AlignVCenter)
        layout.addStretch(1)
        global_theme_manager.theme_changed.connect(lambda _t: self.refresh())

    def refresh(self, anchor: date | None = None) -> None:
        from components.http.alm_surface_styles import alm_timeline_header_status_strip_style

        view = build_timeline_header_node_view(anchor)
        self.setStyleSheet(alm_timeline_header_status_strip_style(view.accent_color))
        self.setToolTip(view.tooltip)
        self._summary.setText(view.summary_text)

    def mousePressEvent(self, event: QMouseEvent) -> None:  # noqa: N802
        if event.button() == Qt.MouseButton.LeftButton:
            from components.common.alm_timeline_popup import AlmTimelinePopup

            AlmTimelinePopup.toggle(self._popup_anchor)
            event.accept()
            return
        super().mousePressEvent(event)


def _chart_content_width() -> int:
    return MARGIN_L + int(_canvas_week_span() * CHART_WEEK_WIDTH_PX) + MARGIN_R


def _overlap_segment_weeks() -> float:
    return ITERATION_BOUNDARY_WEEKS - OVERLAP_PREP_START_WEEKS


def _canvas_week_span() -> float:
    extra = _overlap_segment_weeks() * (OVERLAP_X_STRETCH - 1.0) * 2
    return TOTAL_CHART_WEEKS + extra


def _position_to_canvas_weeks(position_weeks: float) -> float:
    """重合段横向拉伸，缓解第四周节点拥挤。"""
    if position_weeks <= OVERLAP_PREP_START_WEEKS:
        return position_weeks
    seg = _overlap_segment_weeks()
    stretch = seg * OVERLAP_X_STRETCH
    if position_weeks <= ITERATION_BOUNDARY_WEEKS:
        ratio = (position_weeks - OVERLAP_PREP_START_WEEKS) / seg
        return OVERLAP_PREP_START_WEEKS + ratio * stretch
    tail = position_weeks - ITERATION_BOUNDARY_WEEKS
    if tail <= seg:
        ratio = tail / seg
        return ITERATION_BOUNDARY_WEEKS + _overlap_segment_weeks() * (OVERLAP_X_STRETCH - 1.0) + ratio * stretch
    return (
        ITERATION_BOUNDARY_WEEKS
        + _overlap_segment_weeks() * (OVERLAP_X_STRETCH - 1.0)
        + stretch
        + (tail - seg)
    )


def _task_label_parts(node: TimelineNode) -> tuple[str, str]:
    """主标签与副标签分离；时间范围类备注不进入 pill（由周刻度承载）。"""
    if node.kind != "task" or not node.note:
        return node.label, ""
    if "周" in node.note:
        return node.label, ""
    return node.label, node.note


def _horizontal_shift_offsets(width: float) -> list[float]:
    step = max(MIN_LABEL_GAP, width * 0.18)
    offsets = [0.0]
    for index in range(1, MAX_LABEL_H_SHIFT_STEPS + 1):
        offsets.extend((index * step, -index * step))
    return offsets


def _rect_fits_bounds(rect: QRectF, left: float, right: float) -> bool:
    return rect.left() >= left and rect.right() <= right


def _pack_lane_labels(
    entries: list[tuple[TimelineNode, float]],
    metrics: QFontMetrics,
    *,
    zone_top: float,
    zone_height: float,
    tiers: int,
    prefer_above: bool,
    chart_left: float,
    chart_right: float,
) -> list[_LabelPlacement]:
    tier_h = zone_height / max(1, tiers)
    placements: list[_LabelPlacement] = []
    occupied: list[QRectF] = []

    ordered = sorted(entries, key=lambda item: item[1])
    tier_order = list(range(tiers))
    if not prefer_above:
        tier_order = list(reversed(tier_order))

    for node, anchor_x in ordered:
        if node.kind == "milestone":
            continue
        main_text, sub_text = _task_label_parts(node)
        text = main_text
        if node.note and node.kind == "release":
            text = node.note
        width = metrics.horizontalAdvance(text) + 18
        if sub_text:
            width = max(width, metrics.horizontalAdvance(sub_text) + 14)
        height = metrics.height() + (10 if sub_text else 8)
        color_key = "prep" if node.kind == "prep" else "task"
        placed = False
        for tier in tier_order:
            tier_top = zone_top + tier * tier_h + max(0.0, (tier_h - height) / 2)
            for shift in _horizontal_shift_offsets(width):
                rect = QRectF(anchor_x - width / 2 + shift, tier_top, width, height)
                if not _rect_fits_bounds(rect, chart_left, chart_right):
                    continue
                if any(
                    rect.intersects(other.adjusted(-MIN_LABEL_GAP, -2, MIN_LABEL_GAP, 2))
                    for other in occupied
                ):
                    continue
                occupied.append(rect)
                placements.append(
                    _LabelPlacement(
                        text,
                        anchor_x,
                        rect,
                        color_key,
                        node.key,
                        sub_text=sub_text,
                        above_axis=prefer_above,
                    )
                )
                placed = True
                break
            if placed:
                break
        if not placed:
            tier = tier_order[-1]
            tier_top = zone_top + tier * tier_h
            rect = QRectF(anchor_x - width / 2, tier_top, width, height)
            placements.append(
                _LabelPlacement(
                    text,
                    anchor_x,
                    rect,
                    color_key,
                    node.key,
                    sub_text=sub_text,
                    above_axis=prefer_above,
                )
            )

    return placements


class AlmIterationTimelineCanvas(QWidget):
    @classmethod
    def chart_height(cls) -> int:
        return int(MARGIN_T + LANE_BLOCK_H + CROSS_VERSION_ROW_H + NEXT_LANE_BLOCK_H + MARGIN_B)

    @classmethod
    def marker_bottom(cls) -> float:
        return float(MARGIN_T) + LANE_BLOCK_H + CROSS_VERSION_ROW_H + NEXT_LANE_BLOCK_H

    @classmethod
    def _lane_top(cls, chart_top: float, lane_idx: int) -> float:
        if lane_idx <= 0:
            return chart_top
        return chart_top + LANE_BLOCK_H + CROSS_VERSION_ROW_H

    @classmethod
    def _lane_title_h(cls, role: str) -> float:
        return LANE_TITLE_H if role == "current" else NEXT_LANE_TITLE_H

    @classmethod
    def _lane_body_h(cls, role: str) -> float:
        return LANE_BODY_H if role == "current" else NEXT_LANE_BODY_H

    @classmethod
    def _lane_h(cls, role: str) -> float:
        return cls._lane_title_h(role) + cls._lane_body_h(role)

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("AlmIterationTimelineCanvas")
        self._viewport = build_timeline_viewport()
        self.setFixedHeight(self.chart_height())
        self.setFixedWidth(self.content_width())
        self.setSizePolicy(QSizePolicy.Policy.Fixed, QSizePolicy.Policy.Fixed)
        global_theme_manager.theme_changed.connect(self._on_theme_changed)

    @classmethod
    def content_width(cls) -> int:
        return _chart_content_width()

    def current_anchor_x(self) -> float:
        return self._position_x(self._viewport.current_position_weeks)

    def _week_width(self) -> float:
        inner = self.width() - MARGIN_L - MARGIN_R
        return inner / _canvas_week_span()

    def _position_x(self, position_weeks: float) -> float:
        return float(MARGIN_L) + _position_to_canvas_weeks(position_weeks) * self._week_width()

    def _lane_geometry(self, lane_top: float, role: str) -> dict[str, float]:
        title_h = self._lane_title_h(role)
        body_top = lane_top + title_h
        if role == "current":
            phase_top = body_top
            release_badge_top = phase_top + PHASE_STRIP_H
            labels_above_top = release_badge_top + RELEASE_BADGE_H
            axis_y = labels_above_top + LABEL_TIERS_ABOVE * LABEL_TIER_H + AXIS_ROW_H / 2
            labels_below_top = labels_above_top + LABEL_TIERS_ABOVE * LABEL_TIER_H + AXIS_ROW_H
            milestone_top = labels_below_top + LABEL_TIERS_BELOW * LABEL_TIER_H
            body_bottom = milestone_top + MILESTONE_ROW_H
            return {
                "body_top": body_top,
                "phase_top": phase_top,
                "release_badge_top": release_badge_top,
                "labels_above_top": labels_above_top,
                "axis_y": axis_y,
                "labels_below_top": labels_below_top,
                "milestone_top": milestone_top,
                "body_bottom": body_bottom,
            }

        phase_top = body_top
        axis_y = phase_top + NEXT_PHASE_STRIP_H + NEXT_AXIS_ROW_H / 2
        labels_below_top = phase_top + NEXT_PHASE_STRIP_H + NEXT_AXIS_ROW_H
        body_bottom = labels_below_top + NEXT_LABEL_TIERS_BELOW * NEXT_LABEL_TIER_H
        return {
            "body_top": body_top,
            "phase_top": phase_top,
            "release_badge_top": phase_top,
            "labels_above_top": phase_top,
            "axis_y": axis_y,
            "labels_below_top": labels_below_top,
            "milestone_top": labels_below_top,
            "body_bottom": body_bottom,
        }

    def _on_theme_changed(self, _theme: str) -> None:
        self.update()

    def refresh(self, anchor: date | None = None) -> None:
        self._viewport = build_timeline_viewport(anchor)
        self.setFixedWidth(self.content_width())
        self.setFixedHeight(self.chart_height())
        self.update()

    def resizeEvent(self, event) -> None:  # noqa: N802
        super().resizeEvent(event)
        self.update()

    def paintEvent(self, event: QPaintEvent) -> None:  # noqa: N802
        del event
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        painter.fillRect(self.rect(), self._color("chart_bg"))

        colors = self._palette()
        chart_left = float(MARGIN_L)
        chart_top = float(MARGIN_T)
        week_w = self._week_width()
        boundary_x = self._position_x(ITERATION_BOUNDARY_WEEKS)
        overlap_x0 = self._position_x(OVERLAP_PREP_START_WEEKS)
        now_x = self._position_x(self._viewport.current_position_weeks)
        marker_bottom = chart_top + self.marker_bottom() - MARGIN_T
        lane_span_bottom = chart_top + self._lane_top(chart_top, 1) + self._lane_h("next")
        chart_right = float(self.width() - MARGIN_R)
        lane_geoms: list[dict[str, float]] = []

        bracket_tops: list[float] = []
        lane_placements: list[tuple[IterationLane, float, dict[str, float], list[tuple[TimelineNode, float]], list[_LabelPlacement], list[_LabelPlacement]]] = []
        for lane_idx, lane in enumerate(self._viewport.lanes):
            lane_top = self._lane_top(chart_top, lane_idx)
            geom = self._lane_geometry(lane_top, lane.role)
            lane_geoms.append(geom)
            bracket_tops.append(geom["body_bottom"] + (4 if lane.role == "current" else 2))
            visible_nodes = self._lane_visible_nodes(lane, week_w)
            if lane.role == "next":
                label_font = QFont("Microsoft YaHei UI", 8)
                metrics = QFontMetrics(label_font)
                above_labels: list[_LabelPlacement] = []
                below_labels = _pack_lane_labels(
                    [(n, x) for n, x in visible_nodes if n.kind == "prep"],
                    metrics,
                    zone_top=geom["labels_below_top"],
                    zone_height=NEXT_LABEL_TIERS_BELOW * NEXT_LABEL_TIER_H,
                    tiers=NEXT_LABEL_TIERS_BELOW,
                    prefer_above=False,
                    chart_left=chart_left,
                    chart_right=chart_right,
                )
            else:
                label_font = QFont("Microsoft YaHei UI", 9)
                metrics = QFontMetrics(label_font)
                above_labels = _pack_lane_labels(
                    [(n, x) for n, x in visible_nodes if n.kind == "task"],
                    metrics,
                    zone_top=geom["labels_above_top"],
                    zone_height=LABEL_TIERS_ABOVE * LABEL_TIER_H,
                    tiers=LABEL_TIERS_ABOVE,
                    prefer_above=True,
                    chart_left=chart_left,
                    chart_right=chart_right,
                )
                below_labels = _pack_lane_labels(
                    [(n, x) for n, x in visible_nodes if n.kind == "prep"],
                    metrics,
                    zone_top=geom["labels_below_top"],
                    zone_height=LABEL_TIERS_BELOW * LABEL_TIER_H,
                    tiers=LABEL_TIERS_BELOW,
                    prefer_above=False,
                    chart_left=chart_left,
                    chart_right=chart_right,
                )
            lane_placements.append((lane, lane_top, geom, visible_nodes, above_labels, below_labels))
            self._draw_lane_structure(
                painter,
                colors,
                lane,
                lane_idx,
                chart_left,
                lane_top,
                week_w,
                geom,
                visible_nodes,
            )

        self._draw_boundary_line(painter, colors, boundary_x, chart_top, lane_span_bottom, faint=True)

        cross_y = chart_top + LANE_BLOCK_H + CROSS_VERSION_ROW_H / 2
        self._draw_cross_version_zone(
            painter,
            colors,
            overlap_x0,
            boundary_x,
            cross_y,
            lane_geoms[0]["axis_y"],
            lane_geoms[1]["axis_y"],
        )

        for lane_idx, lane in enumerate(self._viewport.lanes):
            self._draw_lane_week_brackets(
                painter,
                colors,
                lane,
                chart_left,
                bracket_tops[lane_idx],
                week_w,
                boundary_x,
            )

        skip_rects = self._collect_overlay_skip_rects(lane_placements)
        skip_rects.extend(
            self._collect_bracket_skip_rects(chart_top, bracket_tops, boundary_x)
        )
        self._draw_now_line(painter, colors, now_x, chart_top, marker_bottom, skip_rects)

        for lane, lane_top, geom, visible_nodes, above_labels, below_labels in lane_placements:
            self._draw_lane_labels(
                painter,
                colors,
                lane,
                geom,
                visible_nodes,
                above_labels,
                below_labels,
            )

        self._draw_now_badge(painter, colors, now_x, chart_top)
        painter.end()

    def _palette(self) -> dict[str, QColor]:
        tokens = global_theme_manager.tokens
        is_dark = global_theme_manager.is_dark
        accent = qcolor_from_css(tokens.accent)
        return {
            "axis": qcolor_from_css(tokens.text_primary),
            "text": qcolor_from_css(tokens.text_primary),
            "muted": qcolor_from_css(tokens.text_muted),
            "phase": accent,
            "phase_deep": accent.darker(108),
            "milestone": QColor("#ff9500") if not is_dark else QColor("#ff9f0a"),
            "milestone_fill": QColor("#fff7e6") if not is_dark else QColor(255, 149, 0, 40),
            "release": accent,
            "prep": QColor("#5856d6") if not is_dark else QColor("#5e5ce6"),
            "now": QColor("#ff3b30") if not is_dark else QColor("#ff453a"),
            "grid": qcolor_from_css(tokens.alm_table_border),
            "lane_border": qcolor_from_css(tokens.alm_table_border),
            "label_bg": qcolor_from_css(tokens.alm_table_bg),
            "label_border": qcolor_from_css(tokens.alm_filter_field_border),
            "task_border": qcolor_from_css(tokens.alm_table_border),
            "chart_bg": qcolor_from_css(tokens.right_container_bg),
            "emphasis": accent,
            "axis_rail": qcolor_from_css(tokens.row_divider),
            "node_halo": qcolor_from_css(tokens.alm_table_bg),
            "shadow": QColor(0, 0, 0, 28 if is_dark else 18),
            "cross_version": QColor("#ff3b30") if not is_dark else QColor("#ff453a"),
        }

    def _color(self, token_key: str) -> QColor:
        palette = self._palette()
        if token_key in palette:
            return palette[token_key]
        return qcolor_from_css(getattr(global_theme_manager.tokens, token_key))

    def _draw_cross_version_zone(
        self,
        painter: QPainter,
        colors: dict[str, QColor],
        x0: float,
        x1: float,
        mid_y: float,
        top_axis_y: float,
        bottom_axis_y: float,
    ) -> None:
        cross = colors["cross_version"]
        prep_x = self._position_x(_week_day_to_position(4, 2))
        start_x = self._position_x(ITERATION_BOUNDARY_WEEKS)

        painter.setPen(QPen(cross, 1.4, Qt.PenStyle.DashLine))
        painter.drawLine(QPointF(prep_x, top_axis_y + 8), QPointF(prep_x, bottom_axis_y - 8))
        painter.drawLine(QPointF(start_x, top_axis_y + 8), QPointF(start_x, bottom_axis_y - 8))

        bracket_h = 12
        y_top = mid_y - bracket_h / 2
        y_bot = mid_y + bracket_h / 2
        self._draw_curly_bracket(painter, cross, x0, x1, y_top, y_bot)
        pad_w = min(168.0, max(108.0, (x1 - x0) * 0.42))
        label_rect = QRectF((x0 + x1 - pad_w) / 2, mid_y - 10, pad_w, 20)
        bg = QColor(colors["label_bg"])
        bg.setAlpha(250)
        painter.setPen(QPen(cross, 0.9))
        painter.setBrush(QBrush(bg))
        painter.drawRoundedRect(label_rect, 5, 5)
        font = QFont("Microsoft YaHei UI", 9)
        font.setBold(True)
        painter.setFont(font)
        painter.setPen(cross)
        painter.drawText(label_rect, Qt.AlignmentFlag.AlignCenter, "跨版本迭代周期")

    def _draw_curly_bracket(
        self,
        painter: QPainter,
        color: QColor,
        x0: float,
        x1: float,
        y_top: float,
        y_bot: float,
    ) -> None:
        span = max(12.0, x1 - x0)
        arm = min(8.0, span * 0.06)
        mid = (y_top + y_bot) / 2
        path = QPainterPath()
        path.moveTo(x0, y_top)
        path.cubicTo(x0 - arm, y_top, x0 - arm, mid, x0, mid)
        path.cubicTo(x0 - arm, mid, x0 - arm, y_bot, x0, y_bot)
        path.moveTo(x1, y_top)
        path.cubicTo(x1 + arm, y_top, x1 + arm, mid, x1, mid)
        path.cubicTo(x1 + arm, mid, x1 + arm, y_bot, x1, y_bot)
        painter.setPen(QPen(color, 1.3))
        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.drawPath(path)

    def _collect_overlay_skip_rects(
        self,
        lane_placements: list[
            tuple[
                IterationLane,
                float,
                dict[str, float],
                list[tuple[TimelineNode, float]],
                list[_LabelPlacement],
                list[_LabelPlacement],
            ]
        ],
    ) -> list[QRectF]:
        rects: list[QRectF] = []
        for _lane, _lane_top, geom, visible_nodes, above_labels, below_labels in lane_placements:
            for placement in above_labels + below_labels:
                rects.append(placement.rect.adjusted(-3, -2, 3, 2))
            metrics = QFontMetrics(QFont("Microsoft YaHei UI", 9))
            axis_y = geom["axis_y"]
            for node, x in visible_nodes:
                if node.kind != "milestone":
                    continue
                if node.key in {"start", "next_start"}:
                    if node.key == "next_start":
                        box_w = 58.0
                        box = QRectF(x + 4, geom["axis_y"] - 19, box_w, 14)
                    else:
                        box_w = max(78, metrics.horizontalAdvance(node.label) + 22)
                        box = QRectF(
                            x + 4,
                            geom["release_badge_top"] + 2,
                            box_w,
                            22,
                        )
                else:
                    shift = -42.0 if node.key == "end" else (42.0 if node.key == "next_end" else 0.0)
                    box_w = max(78, metrics.horizontalAdvance(node.label) + 22)
                    box = QRectF(x + shift - box_w / 2, geom["milestone_top"] + 2, box_w, 22)
                rects.append(box.adjusted(-2, -2, 2, 2))
        return rects

    def _week_bracket_label_rect(self, x: float, top: float, width: float) -> QRectF:
        y_line = top + 2
        y_bot = y_line + 8
        return QRectF(x + width * 0.2, y_bot + 8, width * 0.6, 15)

    def _collect_bracket_skip_rects(
        self,
        chart_top: float,
        bracket_tops: list[float],
        boundary_x: float,
    ) -> list[QRectF]:
        rects: list[QRectF] = []
        for lane_idx, lane in enumerate(self._viewport.lanes):
            top = bracket_tops[lane_idx]
            if lane.role == "current":
                for week in range(ITERATION_WEEKS):
                    x0 = self._position_x(float(week))
                    x1 = self._position_x(float(week + 1))
                    rects.append(self._week_bracket_label_rect(x0, top, x1 - x0))
                continue
            rects.append(
                self._week_bracket_label_rect(
                    self._position_x(OVERLAP_PREP_START_WEEKS),
                    top,
                    self._position_x(ITERATION_BOUNDARY_WEEKS) - self._position_x(OVERLAP_PREP_START_WEEKS),
                )
            )
        cross_top = chart_top + LANE_BLOCK_H + 2
        overlap_x0 = self._position_x(OVERLAP_PREP_START_WEEKS)
        rects.append(QRectF(overlap_x0, cross_top, boundary_x - overlap_x0, float(CROSS_VERSION_ROW_H) - 4))
        return rects

    def _draw_boundary_line(
        self,
        painter: QPainter,
        colors: dict[str, QColor],
        x: float,
        y0: float,
        y1: float,
        *,
        faint: bool = False,
    ) -> None:
        color = QColor(colors["milestone"])
        if faint:
            color.setAlpha(90 if global_theme_manager.is_dark else 70)
        painter.setPen(QPen(color, 1.2, Qt.PenStyle.DashLine))
        painter.drawLine(QPointF(x, y0), QPointF(x, y1))

    def _draw_axis_rail(
        self,
        painter: QPainter,
        colors: dict[str, QColor],
        x0: float,
        x1: float,
        axis_y: float,
    ) -> None:
        rail = QRectF(x0, axis_y - 5, x1 - x0, 10)
        rail_color = QColor(colors["axis_rail"])
        rail_color.setAlpha(120 if global_theme_manager.is_dark else 160)
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(QBrush(rail_color))
        painter.drawRoundedRect(rail, 5, 5)

    def _lane_visible_nodes(self, lane: IterationLane, week_w: float) -> list[tuple[TimelineNode, float]]:
        items: list[tuple[TimelineNode, float]] = []
        for node in lane.nodes:
            if lane.role == "next":
                if node.key not in NEXT_DISPLAY_NODE_KEYS:
                    continue
            items.append((node, self._position_x(node.position_weeks)))
        return items

    def _draw_lane_structure(
        self,
        painter: QPainter,
        colors: dict[str, QColor],
        lane: IterationLane,
        lane_idx: int,
        chart_left: float,
        lane_top: float,
        week_w: float,
        geom: dict[str, float],
        visible_nodes: list[tuple[TimelineNode, float]],
    ) -> None:
        span_left = self._position_x(lane.span_start_weeks)
        span_right = self._position_x(lane.span_end_weeks)
        lane_rect = QRectF(span_left, geom["body_top"], span_right - span_left, geom["body_bottom"] - geom["body_top"])
        border = QColor(colors["lane_border"])
        if lane.role == "next":
            border.setAlpha(150 if global_theme_manager.is_dark else 130)
            painter.setPen(QPen(border, 0.8, Qt.PenStyle.DashLine))
        else:
            painter.setPen(QPen(border, 0.9))
        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.drawRoundedRect(lane_rect, 6, 6)
        painter.setPen(Qt.PenStyle.NoPen)

        title_h = self._lane_title_h(lane.role)
        title_font = QFont("Microsoft YaHei UI", 10 if lane.role == "current" else 8)
        title_font.setBold(True)
        painter.setFont(title_font)
        role_label = "当前迭代" if lane.role == "current" else "下一迭代"
        suffix = "" if lane.role == "current" else " · 预览"
        title_text = f"{role_label} {lane.index} · {lane.version}{suffix}"
        dot_x = span_left + 6
        dot_y = lane_top + title_h / 2
        dot_color = colors["phase"] if lane.role == "current" else colors["muted"]
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(QBrush(dot_color))
        painter.drawEllipse(QPointF(dot_x, dot_y), 3.0 if lane.role == "next" else 3.5, 3.0 if lane.role == "next" else 3.5)
        title_color = colors["text"] if lane.role == "current" else colors["muted"]
        painter.setPen(title_color)
        painter.drawText(
            QRectF(span_left + 14, lane_top, span_right - span_left - 14, title_h),
            Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter,
            title_text,
        )

        axis_y = geom["axis_y"]
        boundary_x = self._position_x(ITERATION_BOUNDARY_WEEKS)
        if lane.role == "current":
            self._draw_axis_rail(painter, colors, chart_left, boundary_x, axis_y)
            for week in range(ITERATION_WEEKS + 1):
                x = self._position_x(float(week))
                painter.setPen(QPen(colors["grid"], 1.0, Qt.PenStyle.DotLine))
                painter.drawLine(QPointF(x, geom["phase_top"]), QPointF(x, geom["body_bottom"]))
            for band in lane.phases:
                x0 = self._position_x(band.start_week)
                x1 = self._position_x(band.end_week)
                self._draw_phase_header(painter, colors, band.header, x0, geom["phase_top"], x1 - x0)
            painter.setPen(QPen(colors["axis"], 2.0))
            painter.drawLine(QPointF(chart_left, axis_y), QPointF(boundary_x, axis_y))
        else:
            prep_x0 = self._position_x(OVERLAP_PREP_START_WEEKS)
            prep_x1 = boundary_x
            self._draw_phase_header(
                painter,
                colors,
                "预热",
                prep_x0,
                geom["phase_top"],
                prep_x1 - prep_x0,
                compact=True,
            )
            rail_color = QColor(colors["axis_rail"])
            rail_color.setAlpha(70 if global_theme_manager.is_dark else 55)
            preview_rail = QRectF(boundary_x, axis_y - 3, span_right - boundary_x, 6)
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(QBrush(rail_color))
            painter.drawRoundedRect(preview_rail, 3, 3)
            painter.setPen(QPen(colors["muted"], 1.0, Qt.PenStyle.DashLine))
            painter.drawLine(QPointF(span_left, axis_y), QPointF(span_right, axis_y))
            preview_font = QFont("Microsoft YaHei UI", 7)
            painter.setFont(preview_font)
            painter.setPen(colors["muted"])
            hint_x = boundary_x + (span_right - boundary_x) * 0.55
            painter.drawText(QPointF(hint_x, axis_y - 10), "后续周期预览 …")

        label_font = QFont("Microsoft YaHei UI", 9 if lane.role == "current" else 8)
        metrics = QFontMetrics(label_font)
        for node, x in visible_nodes:
            if lane.role == "next":
                if node.kind == "milestone":
                    self._draw_compact_start_chip(painter, colors, node, x, axis_y, metrics)
                else:
                    self._draw_node(painter, colors, node, x, axis_y, compact=True)
                continue
            if node.kind == "release":
                self._draw_release_badge(
                    painter,
                    colors,
                    node,
                    x,
                    geom["release_badge_top"],
                    axis_y,
                    metrics,
                )

        for node, x in visible_nodes:
            if lane.role == "next":
                continue
            self._draw_node(painter, colors, node, x, axis_y)
            if node.key in RELEASE_WEEKDAY_KEYS:
                self._draw_weekday_tick(
                    painter,
                    colors,
                    x,
                    axis_y,
                    WEEKDAY_LABELS[_weekday_index(node.position_weeks)],
                )
            elif node.kind == "task" and node.note and "周" in node.note:
                day_label = WEEKDAY_LABELS[_weekday_index(node.position_weeks)]
                range_note = node.note
                if range_note.startswith(day_label):
                    range_note = range_note[len(day_label) :].lstrip("·至")
                    if range_note:
                        range_note = f"至{range_note}"
                self._draw_weekday_tick(
                    painter,
                    colors,
                    x,
                    axis_y,
                    day_label,
                    range_note=range_note or None,
                )

    def _highlight_child_keys(self, lane: IterationLane) -> frozenset[str]:
        if lane.role == "current":
            return frozenset(node.key for node in self._viewport.current_child_nodes)
        return frozenset(node.key for node in self._viewport.current_parallel_nodes)

    def _draw_child_group_outline(
        self,
        painter: QPainter,
        colors: dict[str, QColor],
        placements: list[_LabelPlacement],
    ) -> None:
        if len(placements) < 2:
            return
        united = placements[0].rect
        for placement in placements[1:]:
            united = united.united(placement.rect)
        box = united.adjusted(-5, -4, 5, 4)
        outline = QColor(colors["milestone"])
        outline.setAlpha(150)
        fill = QColor(colors["milestone_fill"])
        fill.setAlpha(60 if global_theme_manager.is_dark else 45)
        painter.setPen(QPen(outline, 1.0, Qt.PenStyle.DashLine))
        painter.setBrush(QBrush(fill))
        painter.drawRoundedRect(box, 6, 6)

    def _draw_lane_labels(
        self,
        painter: QPainter,
        colors: dict[str, QColor],
        lane: IterationLane,
        geom: dict[str, float],
        visible_nodes: list[tuple[TimelineNode, float]],
        above_labels: list[_LabelPlacement],
        below_labels: list[_LabelPlacement],
    ) -> None:
        axis_y = geom["axis_y"]
        label_font = QFont("Microsoft YaHei UI", 9 if lane.role == "current" else 8)
        painter.setFont(label_font)
        highlight_keys = self._highlight_child_keys(lane)
        child_placements: list[_LabelPlacement] = []
        for placement in above_labels + below_labels:
            if placement.node_key in highlight_keys:
                child_placements.append(placement)
        if child_placements:
            self._draw_child_group_outline(painter, colors, child_placements)
        for placement in above_labels + below_labels:
            dist = 0.0
            for node, _nx in visible_nodes:
                if node.key == placement.node_key:
                    dist = abs(node.position_weeks - self._viewport.current_position_weeks)
                    break
            is_child = placement.node_key in highlight_keys
            muted = (lane.role == "next" and not is_child) or (lane.role == "current" and dist >= 0.55 and not is_child)
            self._draw_label_pill(
                painter,
                colors,
                placement,
                axis_y,
                muted=muted,
                compact=lane.role == "next",
                child_highlight=is_child,
            )

        if lane.role == "next":
            return

        metrics = QFontMetrics(label_font)
        for node, x in visible_nodes:
            if node.kind != "milestone":
                continue
            if node.key in {"start", "next_start"}:
                self._draw_milestone(
                    painter,
                    colors,
                    node,
                    x,
                    axis_y,
                    geom["release_badge_top"],
                    metrics,
                    above_axis=True,
                )
                continue
            shift = 0.0
            if node.key == "end":
                shift = -42.0
            elif node.key == "next_end":
                shift = 42.0
            self._draw_milestone(
                painter,
                colors,
                node,
                x + shift,
                axis_y,
                geom["milestone_top"],
                metrics,
                draw_connector_at=x,
                above_axis=False,
            )

    def _draw_node_connector(
        self,
        painter: QPainter,
        colors: dict[str, QColor],
        anchor_x: float,
        label_edge_y: float,
        axis_y: float,
        border: QColor,
        *,
        label_center_x: float | None = None,
        muted: bool = False,
        above_axis: bool = True,
    ) -> None:
        gap = 5.5
        label_x = label_center_x if label_center_x is not None else anchor_x
        if above_axis:
            start = QPointF(label_x, label_edge_y)
            end = QPointF(anchor_x, axis_y - gap)
        else:
            start = QPointF(label_x, label_edge_y)
            end = QPointF(anchor_x, axis_y + gap)
        line_color = QColor(border if not muted else colors["muted"])
        line_color.setAlpha(210 if not muted else 150)
        painter.setPen(QPen(line_color, 1.0, Qt.PenStyle.DashLine))
        if abs(label_x - anchor_x) > 1.5:
            elbow_y = (start.y() + end.y()) / 2
            path = QPainterPath(start)
            path.lineTo(label_x, elbow_y)
            path.lineTo(end)
            painter.drawPath(path)
        else:
            painter.drawLine(start, end)

    def _draw_release_badge(
        self,
        painter: QPainter,
        colors: dict[str, QColor],
        node: TimelineNode,
        x: float,
        row_top: float,
        axis_y: float,
        metrics: QFontMetrics,
    ) -> None:
        badge = node.note or node.label
        box_w = max(68, metrics.horizontalAdvance(badge) + 24)
        box_h = RELEASE_BADGE_H - 8
        box = QRectF(x - box_w / 2, row_top + 3, box_w, box_h)
        shadow = box.translated(0, 1.5)
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(QBrush(colors["shadow"]))
        painter.drawRoundedRect(shadow, 5, 5)
        grad = QLinearGradient(box.left(), box.top(), box.left(), box.bottom())
        grad.setColorAt(0.0, colors["phase"])
        grad.setColorAt(1.0, colors["phase_deep"])
        painter.setBrush(QBrush(grad))
        painter.drawRoundedRect(box, 5, 5)
        font = QFont("Microsoft YaHei UI", 9)
        font.setBold(True)
        painter.setFont(font)
        painter.setPen(QColor("#ffffff"))
        painter.drawText(box, Qt.AlignmentFlag.AlignCenter, badge)
        self._draw_node_connector(
            painter,
            colors,
            x,
            box.bottom() + 1,
            axis_y,
            colors["release"],
            above_axis=True,
        )

    def _draw_weekday_tick(
        self,
        painter: QPainter,
        colors: dict[str, QColor],
        x: float,
        axis_y: float,
        label: str,
        *,
        range_note: str | None = None,
    ) -> None:
        tick = 4
        painter.setPen(QPen(colors["muted"], 1.0))
        painter.drawLine(QPointF(x, axis_y + 5), QPointF(x, axis_y + 5 + tick))
        font = QFont("Microsoft YaHei UI", 7)
        painter.setFont(font)
        painter.setPen(colors["muted"])
        text_w = QFontMetrics(font).horizontalAdvance(label)
        painter.drawText(QPointF(x - text_w / 2, axis_y + 18), label)
        if range_note:
            note_w = QFontMetrics(font).horizontalAdvance(range_note)
            painter.drawText(QPointF(x - note_w / 2, axis_y + 28), range_note)

    def _draw_compact_start_chip(
        self,
        painter: QPainter,
        colors: dict[str, QColor],
        node: TimelineNode,
        x: float,
        axis_y: float,
        metrics: QFontMetrics,
    ) -> None:
        text = node.label
        box_w = max(58, metrics.horizontalAdvance(text) + 14)
        box_h = 14
        box = QRectF(x + 4, axis_y - box_h - 5, box_w, box_h)
        fill = QColor(colors["milestone_fill"])
        painter.setPen(QPen(colors["milestone"], 1.0))
        painter.setBrush(QBrush(fill))
        painter.drawRoundedRect(box, 4, 4)
        font = QFont("Microsoft YaHei UI", 7)
        font.setBold(True)
        painter.setFont(font)
        painter.setPen(colors["milestone"])
        painter.drawText(box, Qt.AlignmentFlag.AlignCenter, text)
        painter.setPen(QPen(colors["milestone"], 1.0, Qt.PenStyle.DashLine))
        painter.drawLine(QPointF(x, axis_y - 4), QPointF(x, box.bottom()))

    def _draw_phase_header(
        self,
        painter: QPainter,
        colors: dict[str, QColor],
        text: str,
        x: float,
        y: float,
        width: float,
        *,
        compact: bool = False,
    ) -> None:
        strip_h = NEXT_PHASE_STRIP_H if compact else PHASE_STRIP_H
        inset = 2 if compact else 6
        rect = QRectF(x + inset, y + inset, max(40 if compact else 52, width - inset * 2), strip_h - inset * 2)
        grad = QLinearGradient(rect.left(), rect.top(), rect.right(), rect.top())
        top_color = colors["phase"] if not compact else QColor(colors["phase"])
        if compact:
            top_color.setAlpha(170)
        grad.setColorAt(0.0, top_color)
        deep = colors["phase_deep"] if not compact else QColor(colors["phase_deep"])
        if compact:
            deep.setAlpha(150)
        grad.setColorAt(1.0, deep)
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(QBrush(grad))
        painter.drawRoundedRect(rect, 3 if compact else 4, 3 if compact else 4)
        font = QFont("Microsoft YaHei UI", 8 if compact else 9)
        font.setBold(True)
        painter.setFont(font)
        painter.setPen(QColor("#ffffff"))
        painter.drawText(rect, Qt.AlignmentFlag.AlignCenter, text)

    def _draw_label_pill(
        self,
        painter: QPainter,
        colors: dict[str, QColor],
        placement: _LabelPlacement,
        axis_y: float,
        *,
        muted: bool = False,
        compact: bool = False,
        child_highlight: bool = False,
    ) -> None:
        rect = placement.rect
        if compact:
            rect = QRectF(rect.left(), rect.top(), rect.width(), max(14.0, rect.height() - 2))
        fill = QColor(colors["label_bg"])
        fill.setAlpha(255)
        if placement.color_key == "prep":
            border = colors["prep"]
        else:
            border = colors["task_border"]
        if child_highlight:
            border = colors["milestone"]
        elif muted:
            border = colors["muted"]
        if child_highlight:
            fill = QColor(colors["milestone_fill"])
            fill.setAlpha(120 if global_theme_manager.is_dark else 90)
        if not muted and not child_highlight:
            shadow = rect.translated(0, 1)
            painter.setPen(Qt.PenStyle.NoPen)
            shadow_fill = QColor(colors["shadow"])
            painter.setBrush(QBrush(shadow_fill))
            painter.drawRoundedRect(shadow, 5, 5)
        painter.setPen(QPen(border, 1.0 if not muted else 0.8))
        painter.setBrush(QBrush(fill))
        painter.drawRoundedRect(rect, 4 if compact else 5, 4 if compact else 5)
        font = QFont("Microsoft YaHei UI", 8 if compact else 9)
        if not muted or child_highlight:
            font.setBold(True)
        painter.setFont(font)
        if child_highlight:
            painter.setPen(colors["milestone"])
        else:
            painter.setPen(colors["text"] if not muted else colors["muted"])
        if placement.sub_text:
            main_rect = QRectF(rect.left(), rect.top(), rect.width(), rect.height() * 0.55)
            painter.drawText(main_rect, Qt.AlignmentFlag.AlignHCenter | Qt.AlignmentFlag.AlignBottom, placement.text)
        else:
            painter.drawText(rect, Qt.AlignmentFlag.AlignCenter, placement.text)
        if placement.sub_text:
            sub_font = QFont("Microsoft YaHei UI", 7)
            painter.setFont(sub_font)
            painter.setPen(colors["muted"] if not muted else colors["muted"])
            sub_rect = QRectF(rect.left(), rect.top() + rect.height() * 0.52, rect.width(), rect.height() * 0.42)
            painter.drawText(sub_rect, Qt.AlignmentFlag.AlignHCenter | Qt.AlignmentFlag.AlignTop, placement.sub_text)
        above_axis = placement.above_axis
        label_edge = rect.bottom() if above_axis else rect.top()
        self._draw_node_connector(
            painter,
            colors,
            placement.anchor_x,
            label_edge,
            axis_y,
            border,
            label_center_x=rect.center().x(),
            muted=muted,
            above_axis=above_axis,
        )

    def _draw_node(
        self,
        painter: QPainter,
        colors: dict[str, QColor],
        node: TimelineNode,
        x: float,
        axis_y: float,
        *,
        compact: bool = False,
    ) -> None:
        if node.kind == "milestone":
            painter.setBrush(QBrush(colors["milestone"]))
            painter.setPen(QPen(colors["milestone"].darker(110), 1.0))
            radius = 3.2 if compact else 4.5
            painter.drawEllipse(QPointF(x, axis_y), radius, radius)
            return

        is_prep = node.kind == "prep"
        is_release = node.kind == "release"
        if compact:
            color = colors["prep"] if is_prep else colors["muted"]
            color = QColor(color)
            color.setAlpha(190)
            radius = 3.0
            painter.setPen(QPen(color.darker(115), 1.0))
            painter.setBrush(QBrush(color))
            painter.drawEllipse(QPointF(x, axis_y), radius, radius)
            return

        dist = abs(node.position_weeks - self._viewport.current_position_weeks)
        is_current = dist < 0.11
        is_near = dist < 0.55
        color = colors["prep"] if is_prep else colors["phase"]
        if is_release:
            color = colors["release"]
        if not is_near and not is_release:
            color = QColor(color)
            color.setAlpha(130 if global_theme_manager.is_dark else 175)
        radius = 5.0 if is_release else (5.5 if is_current else 4.2)
        halo = QColor(colors["node_halo"])
        painter.setPen(QPen(halo, 2.2))
        painter.setBrush(QBrush(halo))
        painter.drawEllipse(QPointF(x, axis_y), radius + 2.2, radius + 2.2)
        painter.setBrush(QBrush(color))
        pen_color = color if is_near or is_release else QColor(colors["muted"])
        painter.setPen(QPen(pen_color.darker(115), 1.2))
        painter.drawEllipse(QPointF(x, axis_y), radius, radius)
        if is_current:
            ring = QColor(colors["now"])
            ring.setAlpha(100)
            painter.setBrush(Qt.BrushStyle.NoBrush)
            painter.setPen(QPen(ring, 2.0))
            painter.drawEllipse(QPointF(x, axis_y), radius + 5, radius + 5)

    def _draw_milestone(
        self,
        painter: QPainter,
        colors: dict[str, QColor],
        node: TimelineNode,
        x: float,
        axis_y: float,
        row_top: float,
        metrics: QFontMetrics,
        *,
        draw_connector_at: float | None = None,
        above_axis: bool = False,
    ) -> None:
        box_w = max(78, metrics.horizontalAdvance(node.label) + 22)
        box_h = 22
        if above_axis:
            if node.key == "next_start":
                box = QRectF(x + 6, row_top + 2, box_w, box_h)
            else:
                box = QRectF(x + 4, row_top + 2, box_w, box_h)
            connector_x = x
            painter.setPen(QPen(colors["milestone"], 1.2, Qt.PenStyle.DashLine))
            painter.drawLine(QPointF(connector_x, box.bottom() + 1), QPointF(connector_x, axis_y - 6))
        else:
            box = QRectF(x - box_w / 2, row_top + 2, box_w, box_h)
            connector_x = draw_connector_at if draw_connector_at is not None else x
            painter.setPen(QPen(colors["milestone"], 1.2, Qt.PenStyle.DashLine))
            painter.drawLine(QPointF(connector_x, axis_y + 6), QPointF(x, box.top() - 1))
        painter.setPen(QPen(colors["milestone"], 1.5))
        painter.setBrush(QBrush(colors["milestone_fill"]))
        painter.drawRoundedRect(box, 5, 5)
        font = QFont("Microsoft YaHei UI", 9)
        font.setBold(True)
        painter.setFont(font)
        painter.setPen(colors["milestone"])
        painter.drawText(box, Qt.AlignmentFlag.AlignCenter, node.label)

    def _draw_now_line(
        self,
        painter: QPainter,
        colors: dict[str, QColor],
        x: float,
        y0: float,
        y1: float,
        skip_rects: list[QRectF] | None = None,
    ) -> None:
        line_top = y0 + 26
        line_color = QColor(colors["now"])
        line_color.setAlpha(80 if global_theme_manager.is_dark else 95)
        pen = QPen(line_color, 1.6, Qt.PenStyle.DashLine)
        painter.setPen(pen)

        gaps: list[tuple[float, float]] = []
        for rect in skip_rects or []:
            if rect.left() - 6 <= x <= rect.right() + 6:
                gaps.append((rect.top() - 3, rect.bottom() + 3))
        if not gaps:
            painter.drawLine(QPointF(x, line_top), QPointF(x, y1))
            return

        gaps.sort(key=lambda item: item[0])
        merged: list[tuple[float, float]] = []
        for top, bottom in gaps:
            if not merged or top > merged[-1][1]:
                merged.append((top, bottom))
            else:
                merged[-1] = (merged[-1][0], max(merged[-1][1], bottom))

        cursor = line_top
        for top, bottom in merged:
            if top > cursor + 2:
                painter.drawLine(QPointF(x, cursor), QPointF(x, min(top, y1)))
            cursor = max(cursor, bottom)
        if cursor < y1 - 2:
            painter.drawLine(QPointF(x, cursor), QPointF(x, y1))

    def _draw_now_badge(
        self,
        painter: QPainter,
        colors: dict[str, QColor],
        x: float,
        y0: float,
    ) -> None:
        badge_w = 40
        badge_h = 18
        badge = QRectF(x - badge_w / 2, y0 + 4, badge_w, badge_h)
        painter.setPen(Qt.PenStyle.NoPen)
        badge_fill = QColor(colors["now"])
        painter.setBrush(QBrush(badge_fill))
        painter.drawRoundedRect(badge, 9, 9)
        font = QFont("Microsoft YaHei UI", 9)
        font.setBold(True)
        painter.setFont(font)
        painter.setPen(QColor("#ffffff"))
        painter.drawText(badge, Qt.AlignmentFlag.AlignCenter, "当前")

    def _draw_lane_week_brackets(
        self,
        painter: QPainter,
        colors: dict[str, QColor],
        lane: IterationLane,
        chart_left: float,
        top: float,
        week_w: float,
        boundary_x: float,
    ) -> None:
        if lane.role == "current":
            for week in range(ITERATION_WEEKS):
                x0 = self._position_x(float(week))
                x1 = self._position_x(float(week + 1))
                self._draw_week_bracket(painter, colors, x0, top, x1 - x0, WEEK_LABELS[week])
            return

        self._draw_week_bracket(
            painter,
            colors,
            self._position_x(OVERLAP_PREP_START_WEEKS),
            top,
            self._position_x(ITERATION_BOUNDARY_WEEKS) - self._position_x(OVERLAP_PREP_START_WEEKS),
            "重合预热",
            compact=True,
        )

    def _draw_week_bracket(
        self,
        painter: QPainter,
        colors: dict[str, QColor],
        x: float,
        y: float,
        width: float,
        label: str,
        *,
        compact: bool = False,
    ) -> None:
        tick_h = 4 if compact else 5
        line_color = QColor(colors["task_border"])
        if compact:
            line_color.setAlpha(150)
        y_line = y + 1 if compact else y + 2
        painter.setPen(QPen(line_color, 1.0 if compact else 1.1))
        painter.drawLine(QPointF(x, y_line), QPointF(x + width, y_line))
        painter.drawLine(QPointF(x, y_line), QPointF(x, y_line + tick_h))
        painter.drawLine(QPointF(x + width, y_line), QPointF(x + width, y_line + tick_h))
        if compact:
            label_bg = QRectF(x + width * 0.24, y_line + tick_h + 2, width * 0.52, 11)
            font = QFont("Microsoft YaHei UI", 7)
        else:
            arm = min(6.0, width * 0.045)
            y_bot = y_line + tick_h + 1
            path = QPainterPath()
            path.moveTo(x, y_bot)
            path.cubicTo(x - arm, y_bot, x - arm, y_bot + 6, x, y_bot + 6)
            path.moveTo(x + width, y_bot)
            path.cubicTo(x + width + arm, y_bot, x + width + arm, y_bot + 6, x + width, y_bot + 6)
            painter.drawPath(path)
            label_bg = QRectF(x + width * 0.22, y_bot + 7, width * 0.56, 14)
            font = QFont("Microsoft YaHei UI", 8)
        bg_fill = QColor(colors["label_bg"])
        bg_fill.setAlpha(255)
        painter.setPen(QPen(colors["task_border"], 0.8))
        painter.setBrush(QBrush(bg_fill))
        painter.drawRoundedRect(label_bg, 3, 3)
        font.setBold(True)
        painter.setFont(font)
        painter.setPen(colors["muted"] if compact else colors["text"])
        painter.drawText(label_bg, Qt.AlignmentFlag.AlignCenter, label)


class _CurrentNodeFocusCard(QFrame):
    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("AlmTimelineFocusCard")
        layout = QVBoxLayout(self)
        layout.setContentsMargins(12, 10, 12, 10)
        layout.setSpacing(3)
        self._title = QLabel(self)
        self._title.setObjectName("AlmTimelineFocusTitle")
        self._node_row = QWidget(self)
        self._node_row.setObjectName("AlmTimelineFocusNodeRow")
        node_row_layout = QHBoxLayout(self._node_row)
        node_row_layout.setContentsMargins(0, 0, 0, 0)
        node_row_layout.setSpacing(8)
        self._subtitle = QLabel(self._node_row)
        self._subtitle.setObjectName("AlmTimelineFocusSubtitle")
        self._children_layout = QHBoxLayout()
        self._children_layout.setContentsMargins(0, 0, 0, 0)
        self._children_layout.setSpacing(6)
        node_row_layout.addWidget(self._subtitle, 0, Qt.AlignmentFlag.AlignVCenter)
        node_row_layout.addLayout(self._children_layout)
        node_row_layout.addStretch(1)
        self._hint = QLabel(self)
        self._hint.setObjectName("AlmTimelineFocusHint")
        self._hint.setWordWrap(True)
        layout.addWidget(self._title)
        layout.addWidget(self._node_row)
        layout.addWidget(self._hint)

    def apply_theme(self) -> None:
        return

    @staticmethod
    def _clear_layout(row_layout: QHBoxLayout) -> None:
        while row_layout.count():
            item = row_layout.takeAt(0)
            widget = item.widget()
            if widget is not None:
                widget.deleteLater()

    def _make_child_chip(self, node: TimelineNode, *, prep: bool = False) -> QLabel:
        chip = QLabel(_node_display_label(node), self._node_row)
        chip.setObjectName(
            "AlmTimelineFocusChildChipPrep" if prep else "AlmTimelineFocusChildChip"
        )
        if node.note:
            chip.setToolTip(node.note)
        return chip

    def update_from_viewport(self, viewport: TimelineViewport) -> None:
        self._title.setText(
            f"当前节点：第{viewport.current_week}周 {viewport.current_weekday_label}"
        )
        self._subtitle.setText(
            f"{viewport.current_phase_label} · {viewport.current_milestone_label}"
        )
        self._clear_layout(self._children_layout)
        for node in viewport.current_child_nodes:
            self._children_layout.addWidget(self._make_child_chip(node))
        for node in viewport.current_parallel_nodes:
            self._children_layout.addWidget(self._make_child_chip(node, prep=True))
        self._hint.setText(
            f"迭代 {viewport.lanes[0].index}（{viewport.lanes[0].version}）进行中 · "
            f"迭代 {viewport.lanes[1].index}（{viewport.lanes[1].version}）{viewport.next_iteration_status} · "
            f"锚点 {viewport.anchor_date.isoformat()}"
        )


class _TimelineEdgeFade(QWidget):
    """滚动视口左右渐隐，提示可拖动查看更多节点。"""

    def __init__(self, side: str, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._side = side
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)
        self.setFixedWidth(36)
        global_theme_manager.theme_changed.connect(lambda _t: self.update())

    def paintEvent(self, event: QPaintEvent) -> None:  # noqa: N802
        del event
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        base = qcolor_from_css(global_theme_manager.tokens.right_container_bg)
        fade = QColor(base)
        fade.setAlpha(0)
        solid = QColor(base)
        solid.setAlpha(235 if global_theme_manager.is_dark else 245)
        grad = QLinearGradient(0, 0, self.width(), 0)
        if self._side == "left":
            grad.setColorAt(0.0, solid)
            grad.setColorAt(1.0, fade)
        else:
            grad.setColorAt(0.0, fade)
            grad.setColorAt(1.0, solid)
        painter.fillRect(self.rect(), grad)
        painter.end()


class _TimelinePanScrollArea(CustomScrollArea):
    """以当前节点为默认视窗中心，支持横向拖动/滚轮浏览全周期。"""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("AlmTimelinePanScroll")
        self.setWidgetResizable(False)
        self.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAsNeeded)
        self.setFrameShape(QFrame.Shape.NoFrame)
        self.setCursor(Qt.CursorShape.OpenHandCursor)
        self._panning = False
        self._pan_origin_x = 0.0
        self._pan_origin_scroll = 0
        self._anchor_x: float | None = None
        self._fade_left = _TimelineEdgeFade("left", self.viewport())
        self._fade_right = _TimelineEdgeFade("right", self.viewport())

    def set_canvas(self, canvas: AlmIterationTimelineCanvas) -> None:
        self.setWidget(canvas)
        self._reposition_fades()

    def scroll_to_anchor(self, anchor_x: float) -> None:
        self._anchor_x = anchor_x
        QTimer.singleShot(0, self._apply_anchor_scroll)

    def _apply_anchor_scroll(self) -> None:
        if self._anchor_x is None:
            return
        bar = self.horizontalScrollBar()
        if bar.maximum() <= 0:
            return
        viewport_w = self.viewport().width()
        target = int(self._anchor_x - viewport_w / 2)
        bar.setValue(max(bar.minimum(), min(target, bar.maximum())))

    def resizeEvent(self, event) -> None:  # noqa: N802
        super().resizeEvent(event)
        self._reposition_fades()
        if self._anchor_x is not None:
            QTimer.singleShot(0, self._apply_anchor_scroll)

    def _reposition_fades(self) -> None:
        vp = self.viewport()
        h = vp.height()
        self._fade_left.setGeometry(0, 0, self._fade_left.width(), h)
        self._fade_right.setGeometry(
            max(0, vp.width() - self._fade_right.width()),
            0,
            self._fade_right.width(),
            h,
        )
        self._fade_left.raise_()
        self._fade_right.raise_()

    def mousePressEvent(self, event) -> None:  # noqa: N802
        if event.button() == Qt.MouseButton.LeftButton:
            self._panning = True
            self._pan_origin_x = event.position().x()
            self._pan_origin_scroll = self.horizontalScrollBar().value()
            self.setCursor(Qt.CursorShape.ClosedHandCursor)
            event.accept()
            return
        super().mousePressEvent(event)

    def mouseMoveEvent(self, event) -> None:  # noqa: N802
        if self._panning and event.buttons() & Qt.MouseButton.LeftButton:
            delta = int(self._pan_origin_x - event.position().x())
            bar = self.horizontalScrollBar()
            bar.setValue(max(bar.minimum(), min(bar.maximum(), self._pan_origin_scroll + delta)))
            event.accept()
            return
        super().mouseMoveEvent(event)

    def mouseReleaseEvent(self, event) -> None:  # noqa: N802
        if event.button() == Qt.MouseButton.LeftButton:
            self._panning = False
            self.setCursor(Qt.CursorShape.OpenHandCursor)
            event.accept()
            return
        super().mouseReleaseEvent(event)

    def wheelEvent(self, event: QWheelEvent) -> None:  # noqa: N802
        delta = event.angleDelta().y() or event.angleDelta().x()
        if delta:
            bar = self.horizontalScrollBar()
            bar.setValue(bar.value() - int(delta / 6))
            event.accept()
            return
        super().wheelEvent(event)


class AlmIterationTimelineView(QWidget):
    """当前节点聚焦 + 横向拖动浏览全周期时间节点图。"""

    @classmethod
    def preferred_height(cls) -> int:
        return (
            86
            + 12
            + AlmIterationTimelineCanvas.chart_height()
            + 18
        )

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("AlmIterationTimelineView")
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(6)

        self._focus_card = _CurrentNodeFocusCard(self)
        layout.addWidget(self._focus_card)

        self._chart_panel = QFrame(self)
        self._chart_panel.setObjectName("AlmTimelineChartPanel")
        panel_layout = QVBoxLayout(self._chart_panel)
        panel_layout.setContentsMargins(6, 6, 6, 6)
        panel_layout.setSpacing(0)

        chart_h = AlmIterationTimelineCanvas.chart_height()
        self._scroll = _TimelinePanScrollArea(self._chart_panel)
        self._canvas = AlmIterationTimelineCanvas(self._scroll)
        self._scroll.set_canvas(self._canvas)
        self._scroll.setFixedHeight(chart_h)
        self._scroll.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        panel_layout.addWidget(self._scroll)
        layout.addWidget(self._chart_panel)

        pan_row = QHBoxLayout()
        pan_row.setContentsMargins(0, 0, 0, 0)
        pan_row.addStretch(1)
        self._pan_hint = QLabel("← 按住时间轴左右拖动查看其他节点 →", self)
        self._pan_hint.setObjectName("AlmTimelinePanHint")
        pan_row.addWidget(self._pan_hint)
        pan_row.addStretch(1)
        layout.addLayout(pan_row)

        global_theme_manager.theme_changed.connect(self._on_theme_changed)

    def _on_theme_changed(self, _theme: str) -> None:
        self._scroll.apply_theme()
        self.refresh()

    def refresh(self) -> None:
        self._canvas.refresh()
        self._focus_card.update_from_viewport(self._canvas._viewport)
        self._scroll.setFixedHeight(AlmIterationTimelineCanvas.chart_height())
        self._scroll.scroll_to_anchor(self._canvas.current_anchor_x())

    def showEvent(self, event) -> None:  # noqa: N802
        super().showEvent(event)
        self.refresh()
