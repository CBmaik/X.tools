"""BI 单指标趋势图（折线 / 柱状 / 饼图 / 环形，QPainter 自绘）。"""

from __future__ import annotations

import math
import re
from dataclasses import dataclass
from typing import Literal

from PyQt6.QtCore import Qt, QRectF, QPointF, pyqtSignal
from PyQt6.QtGui import QColor, QFont, QFontMetrics, QMouseEvent, QPainter, QPainterPath, QPen, QShowEvent
from PyQt6.QtWidgets import (
    QButtonGroup,
    QFrame,
    QHBoxLayout,
    QLabel,
    QSizePolicy,
    QVBoxLayout,
    QWidget,
)

from components.bi.bi_metric_styles import bi_metric_trend_chart_stylesheet
from components.bi.bi_metric_types import BiMetricFormat
from components.alm.ui.cursor_helper import POINTER_CURSOR
from components.alm.ui.line_icon_button import IconButton
from components.alm.http.bi_filter_store import _normalize_preview_chart_style
from components.alm.theme_bridge import global_theme_manager
from components.alm.theme_bridge import ThemeTokens

BiChartStyle = Literal["line", "bar", "pie", "donut"]

# 饼图/环形图分片色：Teal 导出色相环（首色 = primary）
_SLICE_COLORS_LIGHT = (
    "#0D9488",
    "#14B8A6",
    "#0F766E",
    "#EA580C",
    "#059669",
    "#DC2626",
    "#2DD4BF",
    "#D97706",
)
_SLICE_COLORS_DARK = (
    "#14B8A6",
    "#2DD4BF",
    "#0D9488",
    "#F97316",
    "#10B981",
    "#F87171",
    "#5EEAD4",
    "#FBBF24",
)

# 逃逸率柱图：缺陷等级「严重」段颜色
_BAR_SEVERE_COLOR = "#DC2626"
# 逃逸率分段指标：严重 ＜0.5%；其他 ＜5%（图上画 0.5% / 5% 参考线）
_ESCAPE_SEVERE_THRESHOLD_PCT = 0.5
_ESCAPE_OTHER_THRESHOLD_PCT = 5.0


def _chart_qss_color(color: QColor) -> str:
    if not color.isValid():
        return "transparent"
    if color.alpha() >= 255:
        return color.name(QColor.NameFormat.HexRgb)
    return color.name(QColor.NameFormat.HexArgb)


@dataclass(frozen=True)
class _ThresholdLine:
    mode: str
    value: float
    label: str


@dataclass(frozen=True)
class _RadialSliceGeom:
    index: int
    short_label: str
    weight: float
    start_deg: float
    span_deg: float

    @property
    def mid_deg(self) -> float:
        return self.start_deg + self.span_deg * 0.5


@dataclass(frozen=True)
class _RadialChartLayout:
    chart_rect: QRectF
    legend_rect: QRectF
    orientation: Literal["right", "bottom"]
    center_x: float
    center_y: float
    radius: float
    inner_radius: float
    legend_row: bool
    legend_name_width: float
    legend_stats_width: float


@dataclass(frozen=True)
class _RadialLegendEntry:
    index: int
    name: str
    stats_text: str
    name_lines: tuple[str, ...]
    row_height: float


class _ChartPalette:
    def __init__(self, tokens: ThemeTokens, *, is_dark: bool) -> None:
        self.is_dark = is_dark
        self.bg = QColor(tokens.alm_filter_field_bg)
        if is_dark:
            self.plot_bg = QColor(28, 32, 38)
            self.grid = QColor(255, 255, 255, 34)
            self.value_tag_bg = QColor(46, 52, 60, 250)
            self.badge_unit_bg = QColor(54, 60, 68, 220)
            self.badge_unit_border = QColor(255, 255, 255, 72)
            self.badge_unit_text = QColor(232, 236, 240)
            self.badge_goal_bg = QColor(255, 169, 64, 36)
            self.badge_goal_border = QColor(255, 169, 64, 180)
            self.badge_goal_text = QColor(255, 193, 120)
            self.empty_icon = QColor(232, 236, 240, 120)
            self.empty_sub = QColor(232, 236, 240, 170)
            self.point_ring = QColor(255, 255, 255, 228)
            self.point_center = QColor(tokens.accent)
            self.switch_bg = QColor(54, 60, 68, 220)
            self.switch_border = QColor(255, 255, 255, 56)
        else:
            self.plot_bg = QColor(tokens.alm_filter_field_bg)
            self.grid = QColor(220, 226, 234, 90)
            self.value_tag_bg = QColor(255, 255, 255, 252)
            self.badge_unit_bg = QColor(245, 247, 250)
            self.badge_unit_border = QColor(214, 220, 228)
            self.badge_unit_text = QColor(82, 92, 108)
            self.badge_goal_bg = QColor(255, 247, 236)
            self.badge_goal_border = QColor(255, 187, 120)
            self.badge_goal_text = QColor(212, 107, 8)
            self.empty_icon = QColor(191, 199, 210)
            self.empty_sub = QColor(120, 132, 148)
            self.point_ring = QColor(255, 255, 255)
            self.point_center = QColor(tokens.accent)
            self.switch_bg = QColor(245, 247, 250)
            self.switch_border = QColor(214, 220, 228)

        self.border = QColor(tokens.alm_member_card_border)
        self.axis = QColor(tokens.text_primary)
        self.tick = QColor(tokens.text_primary)
        if is_dark:
            self.tick.setAlpha(210)
        else:
            self.tick.setAlpha(170)
        self.x_label = QColor(tokens.text_primary)
        self.x_prefix = QColor(tokens.text_primary)
        if is_dark:
            self.x_prefix.setAlpha(196)
        else:
            self.x_prefix.setAlpha(168)
        self.value_tag_text = QColor(tokens.text_primary)
        self.value_tag_border = QColor(tokens.alm_member_card_border)
        self.line = QColor(tokens.accent)
        self.bar_top = QColor(tokens.accent)
        self.bar_bottom = QColor(tokens.accent)
        self.bar_bottom.setAlpha(170 if is_dark else 210)
        self.title = QColor(tokens.text_primary)
        self.threshold = QColor(255, 169, 64) if is_dark else QColor(250, 140, 22)
        self.empty = QColor(tokens.alm_filter_label if not is_dark else tokens.text_primary)
        if is_dark:
            self.empty.setAlpha(170)

    def slice_color(self, index: int) -> QColor:
        """饼图/环形图分片色：按索引取不同色相，保证各扇区易于区分。"""
        colors = _SLICE_COLORS_DARK if self.is_dark else _SLICE_COLORS_LIGHT
        token = colors[index % len(colors)]
        color = QColor(token)
        if index == 0 and self.line.isValid():
            color = QColor(self.line)
        return color


class _BiMetricChartCanvas(QWidget):
    def __init__(self, owner: "BiMetricLineChart") -> None:
        super().__init__(owner)
        self._owner = owner
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)
        self.setMouseTracking(True)

    def paintEvent(self, event) -> None:  # noqa: N802
        self._owner._paint_canvas(self, event)

    def mouseMoveEvent(self, event: QMouseEvent) -> None:  # noqa: N802
        self._owner._on_canvas_mouse_move(event)
        super().mouseMoveEvent(event)

    def mousePressEvent(self, event: QMouseEvent) -> None:  # noqa: N802
        self._owner._on_canvas_mouse_press(event)
        super().mousePressEvent(event)

    def leaveEvent(self, event) -> None:  # noqa: N802
        self.unsetCursor()
        super().leaveEvent(event)


class BiMetricLineChart(QFrame):
    """单张指标趋势图：标题 + 样式切换 + 折线/柱状/饼图/环形绘图区。"""

    chart_style_changed = pyqtSignal(str)
    bar_clicked = pyqtSignal(int, str)  # index, full_label

    MARGIN_LEFT = 46
    MARGIN_RIGHT = 12
    MARGIN_TOP = 6
    VALUE_LABEL_TOP_MARGIN = 22
    MARGIN_BOTTOM = 34
    HEADER_HEIGHT = 38
    MIN_CHART_HEIGHT = 236
    BAR_HIT_MIN_HEIGHT = 28.0
    RADIAL_LEGEND_DOT = 8.0
    RADIAL_LEGEND_GAP = 6.0
    RADIAL_LEGEND_PAD = 10.0
    RADIAL_LEGEND_ROW = 20.0
    RADIAL_LEGEND_LINE = 16.0
    RADIAL_LEGEND_STATS_GAP = 8.0
    RADIAL_LEGEND_MIN_WIDTH_RATIO = 0.38
    RADIAL_LEGEND_MAX_WIDTH_RATIO = 0.54
    RADIAL_MIN_RADIUS = 36.0

    def __init__(self, parent=None, *, metric_key: str = "") -> None:
        super().__init__(parent)
        self.setObjectName("BiMetricLineChart")
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        self.setMinimumHeight(self.MIN_CHART_HEIGHT)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)
        self._metric_key = str(metric_key or "").strip()
        self._title = ""
        self._hint = ""
        self._threshold_hint = ""
        self._value_format: BiMetricFormat = "integer"
        self._points: list[tuple[str, float | None]] = []
        self._x_labels: list[str] = []
        self._x_prefix = ""
        self._empty_message = ""
        self._show_x_prefix = True
        self._chart_style: BiChartStyle = "line"
        self._suppress_style_signal = False
        self._bar_drilldown_enabled = False
        self._bar_hit_rects: list[tuple[int, str, QRectF]] = []
        # 与 points 等长；None 表示本图不启用严重分段
        self._bar_severe_values: list[float | None] | None = None
        # 逃逸率标注：柱顶筛选数、横轴季度总数
        self._bar_filtered_counts: list[int | None] | None = None
        self._bar_total_counts: list[int | None] | None = None

        outer = QVBoxLayout(self)
        outer.setContentsMargins(12, 10, 12, 12)
        outer.setSpacing(4)

        self._header = QWidget(self)
        self._header.setObjectName("BiMetricChartHeader")
        self._header.setFixedHeight(self.HEADER_HEIGHT)
        self._header.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, False)
        header_row = QHBoxLayout(self._header)
        header_row.setContentsMargins(0, 0, 0, 0)
        header_row.setSpacing(6)

        self._title_label = QLabel(self._header)
        self._title_label.setObjectName("BiMetricChartTitle")
        header_row.addWidget(self._title_label, 1, Qt.AlignmentFlag.AlignVCenter)

        self._style_switch = QFrame(self._header)
        self._style_switch.setObjectName("BiChartStyleSwitch")
        switch_row = QHBoxLayout(self._style_switch)
        switch_row.setContentsMargins(1, 1, 1, 1)
        switch_row.setSpacing(1)

        style_specs = (
            ("_line_btn", IconButton.ICON_CHART_LINE, "BiChartStyleLineButton", "折线图", True),
            ("_bar_btn", IconButton.ICON_CHART_BAR, "BiChartStyleBarButton", "柱状图", False),
            ("_pie_btn", IconButton.ICON_CHART_PIE, "BiChartStylePieButton", "饼图", False),
            ("_donut_btn", IconButton.ICON_CHART_DONUT, "BiChartStyleDonutButton", "环形图", False),
        )
        self._style_group = QButtonGroup(self)
        self._style_group.setExclusive(True)
        for attr, icon, object_name, tooltip, checked in style_specs:
            btn = IconButton(icon, self._style_switch)
            btn.setObjectName(object_name)
            btn.setCheckable(True)
            btn.setChecked(checked)
            btn.setFixedSize(26, 24)
            btn.set_icon_size(12)
            btn.setToolTip(tooltip)
            setattr(self, attr, btn)
            self._style_group.addButton(btn)
            switch_row.addWidget(btn)

        self._badge_label = QLabel(self._header)
        self._badge_label.setObjectName("BiMetricChartBadge")
        self._badge_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self._badge_label.setSizePolicy(
            QSizePolicy.Policy.Fixed,
            QSizePolicy.Policy.Fixed,
        )
        self._badge_label.hide()

        self._severity_legend = QWidget(self._header)
        self._severity_legend.setObjectName("BiMetricBarSeverityLegend")
        severity_row = QHBoxLayout(self._severity_legend)
        severity_row.setContentsMargins(0, 0, 0, 0)
        severity_row.setSpacing(10)
        self._severity_severe_swatch = QLabel(self._severity_legend)
        self._severity_severe_swatch.setFixedSize(8, 8)
        self._severity_severe_label = QLabel("严重 ＜0.5%", self._severity_legend)
        self._severity_severe_label.setObjectName("BiMetricBarSeverityLegendLabel")
        self._severity_other_swatch = QLabel(self._severity_legend)
        self._severity_other_swatch.setFixedSize(8, 8)
        self._severity_other_label = QLabel("其他 ＜5%", self._severity_legend)
        self._severity_other_label.setObjectName("BiMetricBarSeverityLegendLabel")
        for swatch, text in (
            (self._severity_severe_swatch, self._severity_severe_label),
            (self._severity_other_swatch, self._severity_other_label),
        ):
            item = QWidget(self._severity_legend)
            item_row = QHBoxLayout(item)
            item_row.setContentsMargins(0, 0, 0, 0)
            item_row.setSpacing(4)
            item_row.addWidget(swatch, 0, Qt.AlignmentFlag.AlignVCenter)
            item_row.addWidget(text, 0, Qt.AlignmentFlag.AlignVCenter)
            severity_row.addWidget(item, 0)
        self._severity_legend.hide()

        header_row.addWidget(self._badge_label, 0, Qt.AlignmentFlag.AlignVCenter)
        header_row.addWidget(self._severity_legend, 0, Qt.AlignmentFlag.AlignVCenter)
        header_row.addWidget(self._style_switch, 0, Qt.AlignmentFlag.AlignVCenter)

        self._canvas = _BiMetricChartCanvas(self)
        outer.addWidget(self._header, 0)
        outer.addWidget(self._canvas, 1)

        self._line_btn.clicked.connect(lambda: self._on_style_button_clicked("line"))
        self._bar_btn.clicked.connect(lambda: self._on_style_button_clicked("bar"))
        self._pie_btn.clicked.connect(lambda: self._on_style_button_clicked("pie"))
        self._donut_btn.clicked.connect(lambda: self._on_style_button_clicked("donut"))
        self.apply_theme()

    def showEvent(self, event: QShowEvent | None) -> None:  # noqa: N802
        super().showEvent(event)
        self._refresh_header_widgets()

    def chart_style(self) -> BiChartStyle:
        return self._chart_style

    def metric_key(self) -> str:
        return self._metric_key

    def set_chart_style(self, style: str, *, emit: bool = True) -> None:
        normalized = _normalize_preview_chart_style(style)  # type: ignore[assignment]
        if (
            normalized == self._chart_style
            and self._line_btn.isChecked() == (normalized == "line")
            and self._bar_btn.isChecked() == (normalized == "bar")
            and self._pie_btn.isChecked() == (normalized == "pie")
            and self._donut_btn.isChecked() == (normalized == "donut")
        ):
            return
        self._chart_style = normalized  # type: ignore[assignment]
        self._suppress_style_signal = True
        self._line_btn.setChecked(normalized == "line")
        self._bar_btn.setChecked(normalized == "bar")
        self._pie_btn.setChecked(normalized == "pie")
        self._donut_btn.setChecked(normalized == "donut")
        self._suppress_style_signal = False
        self._canvas.update()
        self.apply_theme()
        if emit:
            self.chart_style_changed.emit(self._chart_style)

    def lock_chart_style(self, style: str) -> None:
        """锁定图表样式并隐藏切换控件。"""
        self.set_chart_style(style, emit=False)
        self._style_switch.hide()

    def set_bar_drilldown_enabled(self, enabled: bool) -> None:
        """启用后，柱状图点击可下钻（发出 bar_clicked）。"""
        self._bar_drilldown_enabled = bool(enabled)
        if not self._bar_drilldown_enabled:
            self._canvas.unsetCursor()

    def set_series(
        self,
        *,
        title: str,
        hint: str = "",
        threshold_hint: str = "",
        value_format: BiMetricFormat,
        points: list[tuple[str, float | None]],
        empty_message: str = "",
        force_redraw: bool = False,
        bar_severe_values: list[float | None] | None = None,
        bar_filtered_counts: list[int | None] | None = None,
        bar_total_counts: list[int | None] | None = None,
    ) -> None:
        new_title = str(title or "").strip()
        new_hint = str(hint or "").strip()
        new_threshold_hint = str(threshold_hint or "").strip()
        new_points: list[tuple[str, float | None]] = []
        for label, value in list(points or []):
            if value is None:
                new_points.append((str(label or ""), None))
                continue
            try:
                new_points.append((str(label or ""), float(value)))
            except (TypeError, ValueError):
                new_points.append((str(label or ""), None))
        new_empty_message = str(empty_message or "").strip()
        new_severe: list[float | None] | None = None
        if bar_severe_values is not None:
            new_severe = []
            for index in range(len(new_points)):
                raw = bar_severe_values[index] if index < len(bar_severe_values) else None
                if raw is None:
                    new_severe.append(None)
                    continue
                try:
                    new_severe.append(float(raw))
                except (TypeError, ValueError):
                    new_severe.append(None)
        new_filtered: list[int | None] | None = None
        if bar_filtered_counts is not None:
            new_filtered = []
            for index in range(len(new_points)):
                raw = bar_filtered_counts[index] if index < len(bar_filtered_counts) else None
                if raw is None:
                    new_filtered.append(None)
                    continue
                try:
                    new_filtered.append(max(0, int(raw)))
                except (TypeError, ValueError):
                    new_filtered.append(None)
        new_totals: list[int | None] | None = None
        if bar_total_counts is not None:
            new_totals = []
            for index in range(len(new_points)):
                raw = bar_total_counts[index] if index < len(bar_total_counts) else None
                if raw is None:
                    new_totals.append(None)
                    continue
                try:
                    new_totals.append(max(0, int(raw)))
                except (TypeError, ValueError):
                    new_totals.append(None)
        unchanged = (
            self._title == new_title
            and self._hint == new_hint
            and self._threshold_hint == new_threshold_hint
            and self._value_format == value_format
            and self._points == new_points
            and self._empty_message == new_empty_message
            and self._bar_severe_values == new_severe
            and self._bar_filtered_counts == new_filtered
            and self._bar_total_counts == new_totals
        )
        if unchanged and not force_redraw:
            return
        self._title = new_title
        self._hint = new_hint
        self._threshold_hint = new_threshold_hint
        self._value_format = value_format
        self._points = new_points
        self._bar_severe_values = new_severe
        self._bar_filtered_counts = new_filtered
        self._bar_total_counts = new_totals
        self._x_prefix, self._x_labels = _compress_sprint_labels([label for label, _ in self._points])
        if self._bar_total_counts is not None:
            annotated: list[str] = []
            for index, short in enumerate(self._x_labels):
                total = (
                    self._bar_total_counts[index]
                    if index < len(self._bar_total_counts)
                    else None
                )
                if total is None:
                    annotated.append(short)
                else:
                    annotated.append(f"{short}：总 {total}")
            self._x_labels = annotated
        self._empty_message = new_empty_message
        self._refresh_header_widgets()
        # update 异步调度；repaint 同步落画，避免筛选变更后仍显示旧柱
        self._canvas.update()
        self._canvas.repaint()

    def set_show_x_prefix(self, visible: bool) -> None:
        if self._show_x_prefix == bool(visible):
            return
        self._show_x_prefix = bool(visible)
        if self.isVisible():
            self._canvas.update()

    def apply_theme(self) -> None:
        tokens = global_theme_manager.tokens
        self.setStyleSheet(bi_metric_trend_chart_stylesheet())
        self._title_label.setStyleSheet(
            f"color: {tokens.text_primary}; font-size: 14px; font-weight: 600; background: transparent; border: none;"
        )
        self._style_switch.setStyleSheet(
            "QFrame#BiChartStyleSwitch { background: transparent; border: none; }"
        )
        self._update_badge_style()
        self._update_severity_legend_style()
        self._line_btn.refresh_theme()
        self._bar_btn.refresh_theme()
        self._pie_btn.refresh_theme()
        self._donut_btn.refresh_theme()
        self._canvas.update()

    def _on_style_button_clicked(self, style: str) -> None:
        if self._suppress_style_signal:
            return
        normalized = _normalize_preview_chart_style(style)  # type: ignore[assignment]
        if normalized == self._chart_style:
            return
        self._chart_style = normalized  # type: ignore[assignment]
        self._canvas.update()
        self.apply_theme()
        self._refresh_header_widgets()
        self.chart_style_changed.emit(self._chart_style)

    def _refresh_header_widgets(self) -> None:
        threshold = str(self._threshold_hint or "").strip()
        severity_mode = self._bar_severe_values is not None and self._chart_style == "bar"
        if severity_mode:
            # 分段指标写入图例，不再用单一 <5% 徽章
            self._title_label.setText(self._title)
            self._badge_label.hide()
            self._severity_legend.show()
        elif threshold:
            self._title_label.setText(self._title)
            self._badge_label.setText(threshold)
            font = QFont(self._badge_label.font())
            font.setPointSize(9)
            font.setWeight(QFont.Weight.DemiBold)
            metrics = QFontMetrics(font)
            self._badge_label.setMinimumWidth(metrics.horizontalAdvance(threshold) + 18)
            self._badge_label.show()
            self._severity_legend.hide()
        elif self._hint:
            self._title_label.setText(f"{self._title}{self._hint}")
            self._badge_label.hide()
            self._severity_legend.hide()
        else:
            self._title_label.setText(self._title)
            self._badge_label.hide()
            self._severity_legend.hide()
        self._update_badge_style()
        self._update_severity_legend_style()

    def _update_badge_style(self) -> None:
        threshold = str(self._threshold_hint or "").strip()
        if not threshold:
            return
        tokens = global_theme_manager.tokens
        palette = _ChartPalette(tokens, is_dark=global_theme_manager.is_dark)
        is_goal = True
        if is_goal:
            bg = _chart_qss_color(palette.badge_goal_bg)
            border = _chart_qss_color(palette.badge_goal_border)
            color = _chart_qss_color(palette.badge_goal_text)
        else:
            bg = _chart_qss_color(palette.badge_unit_bg)
            border = _chart_qss_color(palette.badge_unit_border)
            color = _chart_qss_color(palette.badge_unit_text)
        self._badge_label.setStyleSheet(
            f"""
            QLabel#BiMetricChartBadge {{
                color: {color};
                background-color: {bg};
                border: 1px solid {border};
                border-radius: 9px;
                padding: 2px 8px;
                font-size: 9px;
                font-weight: 600;
            }}
            """
        )

    def _update_severity_legend_style(self) -> None:
        tokens = global_theme_manager.tokens
        palette = _ChartPalette(tokens, is_dark=global_theme_manager.is_dark)
        severe = QColor(_BAR_SEVERE_COLOR)
        other = QColor(palette.bar_top)
        label_color = _chart_qss_color(QColor(tokens.text_primary))
        self._severity_severe_swatch.setStyleSheet(
            f"background-color: {_chart_qss_color(severe)}; border-radius: 2px; border: none;"
        )
        self._severity_other_swatch.setStyleSheet(
            f"background-color: {_chart_qss_color(other)}; border-radius: 2px; border: none;"
        )
        for label in (self._severity_severe_label, self._severity_other_label):
            label.setStyleSheet(
                f"color: {label_color}; font-size: 11px; background: transparent; border: none;"
            )

    def _plot_content_rect(self, canvas_rect: QRectF) -> QRectF:
        bottom_margin = self._resolve_bottom_margin()
        if self._chart_style in {"pie", "donut"}:
            margin_left, margin_right, margin_top = 10, 10, 8
        else:
            margin_left, margin_right, margin_top = (
                self.MARGIN_LEFT,
                self.MARGIN_RIGHT,
                self._resolve_top_margin(),
            )
        return QRectF(
            canvas_rect.left() + margin_left,
            canvas_rect.top() + margin_top,
            canvas_rect.width() - margin_left - margin_right,
            canvas_rect.height() - margin_top - bottom_margin,
        )

    def _paint_canvas(self, canvas: QWidget, _event) -> None:
        painter = QPainter(canvas)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        painter.setRenderHint(QPainter.RenderHint.TextAntialiasing, True)
        tokens = global_theme_manager.tokens
        palette = _ChartPalette(tokens, is_dark=global_theme_manager.is_dark)
        rect = QRectF(canvas.rect())
        self._bar_hit_rects = []

        bottom_margin = self._resolve_bottom_margin()
        plot = self._plot_content_rect(rect)
        if plot.width() <= 8 or plot.height() <= 8:
            painter.end()
            return

        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(palette.plot_bg)
        painter.drawRoundedRect(plot, 6, 6)

        values = [value for _, value in self._points if value is not None]
        if not values:
            self._paint_empty_message(painter, plot, palette)
            painter.end()
            return

        if self._chart_style in {"pie", "donut"}:
            self._paint_radial_chart(
                painter,
                plot,
                self._points,
                palette,
                donut=self._chart_style == "donut",
            )
            painter.end()
            return

        threshold = _parse_threshold_line(self._threshold_hint)
        escape_thresholds = self._escape_severity_threshold_lines()
        y_min, y_max = self._value_bounds(
            values,
            threshold=threshold,
            extra_threshold_values=[line.value for line in escape_thresholds],
        )
        self._paint_grid(painter, plot, y_min, y_max, palette)
        if escape_thresholds:
            for line in escape_thresholds:
                self._paint_threshold_line(painter, plot, y_min, y_max, line, palette)
        elif threshold is not None:
            self._paint_threshold_line(painter, plot, y_min, y_max, threshold, palette)
        if self._chart_style == "bar":
            self._paint_bars(painter, plot, self._points, y_min, y_max, palette)
        else:
            self._paint_line_series(painter, plot, self._points, y_min, y_max, palette)
        self._paint_x_labels(painter, plot, self._points, palette)
        if self._x_prefix and self._show_x_prefix:
            self._paint_x_prefix(painter, plot, bottom_margin, palette)
        painter.end()

    def _resolve_bottom_margin(self) -> int:
        if self._chart_style in {"pie", "donut"}:
            return 8
        label_font = QFont(self.font())
        label_font.setPointSize(10)
        label_font.setWeight(QFont.Weight.DemiBold)
        metrics = QFontMetrics(label_font)
        max_lines = 1
        for label in self._x_labels or [label for label, _ in self._points]:
            max_chars = 16 if "：总" in label else 10
            max_lines = max(max_lines, len(_split_x_label(label, max_chars_per_line=max_chars)))
        extra = 14 if self._x_prefix and self._show_x_prefix else 0
        return self.MARGIN_BOTTOM + max(0, max_lines - 1) * (metrics.height() + 2) + extra

    def _resolve_top_margin(self) -> int:
        if self._chart_style in {"pie", "donut"}:
            return 8
        return self.VALUE_LABEL_TOP_MARGIN

    def _paint_empty_message(self, painter: QPainter, plot: QRectF, palette: _ChartPalette) -> None:
        message = self._empty_message or "暂无数据"
        display = "指标待接入" if message in {"—", "暂无数据"} else message
        font = QFont(self.font())
        font.setPointSize(12)
        font.setWeight(QFont.Weight.Medium)
        painter.setFont(font)
        painter.setPen(palette.empty)
        painter.drawText(plot, int(Qt.AlignmentFlag.AlignCenter), display)

    def _value_bounds(
        self,
        values: list[float],
        *,
        threshold: _ThresholdLine | None,
        extra_threshold_values: list[float] | None = None,
    ) -> tuple[float, float]:
        if not values:
            return 0.0, 1.0
        minimum = min(values)
        maximum = max(values)
        extra_values = [float(v) for v in (extra_threshold_values or []) if v is not None]
        if threshold is not None:
            maximum = max(maximum, threshold.value)
        if extra_values:
            maximum = max(maximum, max(extra_values))

        if self._value_format == "percent":
            minimum = 0.0
            ymax = maximum * 1.18
            if threshold is not None:
                ymax = max(ymax, threshold.value * 1.12)
            for value in extra_values:
                ymax = max(ymax, value * 1.12)
            if ymax <= 22:
                ymax = 20.0
            elif ymax <= 42:
                ymax = 40.0
            elif ymax <= 62:
                ymax = 60.0
            elif ymax <= 88:
                ymax = 100.0
            else:
                ymax = 100.0
            return minimum, ymax

        if self._value_format in {"integer", "days"}:
            ymax = max(1, int(math.ceil(maximum)))
            if threshold is not None:
                ymax = max(ymax, int(math.ceil(threshold.value)))
            for value in extra_values:
                ymax = max(ymax, int(math.ceil(value)))
            if ymax <= 4:
                return 0.0, float(ymax)
            step = max(1, math.ceil(ymax / 3))
            y_max = float(step * 3)
            if maximum >= y_max * 0.88:
                y_max += float(step)
            return 0.0, y_max

        if minimum == maximum:
            if minimum == 0:
                return 0.0, 1.0
            padding = abs(minimum) * 0.18 or 1.0
            return max(0.0, minimum - padding), maximum + padding

        padding = (maximum - minimum) * 0.16
        return minimum - padding, maximum + padding

    def _resolve_y_ticks(self, y_min: float, y_max: float) -> list[float]:
        if y_max <= y_min:
            return [y_min, y_max]

        if self._value_format == "percent":
            candidates = [y_min, y_min + (y_max - y_min) * 0.5, y_max]
        elif self._value_format in {"integer", "days"}:
            ymax = max(1, int(math.ceil(y_max)))
            if ymax <= 4:
                candidates = [float(value) for value in range(0, ymax + 1)]
            else:
                step = max(1, ymax // 3)
                candidates = [0.0]
                cursor = step
                while cursor < ymax:
                    candidates.append(float(cursor))
                    cursor += step
                candidates.append(float(ymax))
        else:
            candidates = [y_min, y_min + (y_max - y_min) * 0.5, y_max]

        unique: list[float] = []
        seen_labels: set[str] = set()
        for value in candidates:
            label = self._format_axis_value(value)
            if label in seen_labels:
                continue
            seen_labels.add(label)
            unique.append(value)
        if len(unique) < 2:
            return [y_min, y_max]
        return unique

    def _paint_grid(
        self,
        painter: QPainter,
        plot: QRectF,
        y_min: float,
        y_max: float,
        palette: _ChartPalette,
    ) -> None:
        tick_font = QFont(self.font())
        tick_font.setPointSize(11)
        tick_font.setWeight(QFont.Weight.Medium)
        painter.setFont(tick_font)
        metrics = QFontMetrics(tick_font)

        painter.setPen(QPen(palette.axis, 1.0))
        painter.drawLine(plot.bottomLeft(), plot.bottomRight())
        painter.drawLine(plot.bottomLeft(), plot.topLeft())

        tick_values = self._resolve_y_ticks(y_min, y_max)
        for value in tick_values:
            if y_max <= y_min:
                continue
            ratio = (value - y_min) / (y_max - y_min)
            y = plot.bottom() - plot.height() * ratio
            if ratio > 0:
                painter.setPen(QPen(palette.grid, 1))
                painter.drawLine(QPointF(plot.left(), y), QPointF(plot.right(), y))
            label = self._format_axis_value(value)
            label_rect = QRectF(
                plot.left() - self.MARGIN_LEFT + 4,
                y - metrics.height() / 2,
                self.MARGIN_LEFT - 8,
                metrics.height() + 2,
            )
            painter.setPen(palette.tick)
            painter.drawText(
                label_rect,
                int(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter),
                label,
            )

    def _escape_severity_threshold_lines(self) -> list[_ThresholdLine]:
        """逃逸率分段指标参考线：严重 0.5%（红）、其他上限 5%（与柱段同色）。"""
        if self._bar_severe_values is None or self._chart_style != "bar":
            return []
        return [
            _ThresholdLine(
                mode="lt",
                value=_ESCAPE_SEVERE_THRESHOLD_PCT,
                label="severe",
            ),
            _ThresholdLine(
                mode="lt",
                value=_ESCAPE_OTHER_THRESHOLD_PCT,
                label="other",
            ),
        ]

    def _paint_threshold_line(
        self,
        painter: QPainter,
        plot: QRectF,
        y_min: float,
        y_max: float,
        threshold: _ThresholdLine,
        palette: _ChartPalette,
    ) -> None:
        if y_max <= y_min:
            return
        y = plot.bottom() - ((threshold.value - y_min) / (y_max - y_min)) * plot.height()
        if y < plot.top() or y > plot.bottom():
            return

        # 与图例/柱段同色：严重=红，其他=accent；普通阈值仍用橙色
        if threshold.label == "severe":
            color = QColor(_BAR_SEVERE_COLOR)
            color.setAlpha(210)
        elif threshold.label == "other":
            color = QColor(palette.bar_top)
            color.setAlpha(210)
        else:
            color = QColor(palette.threshold)
        pen = QPen(color, 1.2, Qt.PenStyle.DashLine)
        pen.setDashPattern([5, 4])
        painter.setPen(pen)
        painter.drawLine(QPointF(plot.left(), y), QPointF(plot.right(), y))

    def _build_point_positions(
        self,
        plot: QRectF,
        points: list[tuple[str, float | None]],
    ) -> list[tuple[float, float | None, str]]:
        count = max(1, len(points))
        slot = plot.width() / count
        point_positions: list[tuple[float, float | None, str]] = []
        for index, (_label, value) in enumerate(points):
            x = plot.left() + slot * (index + 0.5)
            short_label = self._x_labels[index] if index < len(self._x_labels) else _label
            point_positions.append((x, value, short_label))
        return point_positions

    def _paint_line_series(
        self,
        painter: QPainter,
        plot: QRectF,
        points: list[tuple[str, float | None]],
        y_min: float,
        y_max: float,
        palette: _ChartPalette,
    ) -> None:
        point_positions = self._build_point_positions(plot, points)
        path = QPainterPath()
        started = False
        for x, value, _label in point_positions:
            if value is None:
                started = False
                continue
            y = plot.bottom() - ((value - y_min) / (y_max - y_min)) * plot.height()
            if not started:
                path.moveTo(x, y)
                started = True
            else:
                path.lineTo(x, y)

        if not path.isEmpty():
            painter.setPen(QPen(palette.line, 2.2, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap, Qt.PenJoinStyle.RoundJoin))
            painter.setBrush(Qt.BrushStyle.NoBrush)
            painter.drawPath(path)

        for x, value, _label in point_positions:
            if value is None:
                continue
            y = plot.bottom() - ((value - y_min) / (y_max - y_min)) * plot.height()
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(palette.line)
            painter.drawEllipse(QPointF(x, y), 3.6, 3.6)
            self._paint_value_label(
                painter,
                x,
                y - 10,
                self._format_point_value(value),
                palette,
                plot=plot,
            )

    def _paint_bars(
        self,
        painter: QPainter,
        plot: QRectF,
        points: list[tuple[str, float | None]],
        y_min: float,
        y_max: float,
        palette: _ChartPalette,
    ) -> None:
        point_positions = self._build_point_positions(plot, points)
        count = max(1, len(point_positions))
        slot = plot.width() / count
        bar_width = min(slot * 0.42, 30.0)
        span = max(y_max - y_min, 1e-9)
        severe_color = QColor(_BAR_SEVERE_COLOR)

        for index, (x, value, _label) in enumerate(point_positions):
            full_label = points[index][0] if index < len(points) else _label
            if value is None:
                continue
            top_y = plot.bottom() - ((value - y_min) / span) * plot.height()
            bar_rect = QRectF(x - bar_width / 2, top_y, bar_width, plot.bottom() - top_y)
            painter.setPen(Qt.PenStyle.NoPen)

            severe_value: float | None = None
            if self._bar_severe_values is not None and index < len(self._bar_severe_values):
                raw_severe = self._bar_severe_values[index]
                if raw_severe is not None:
                    try:
                        severe_value = max(0.0, min(float(raw_severe), float(value)))
                    except (TypeError, ValueError):
                        severe_value = None

            if severe_value is None or severe_value <= 0:
                painter.setBrush(palette.bar_top)
                painter.drawRoundedRect(bar_rect, 4, 4)
            else:
                # 圆角裁剪内自下而上：红=严重，accent=其余
                clip_path = QPainterPath()
                clip_path.addRoundedRect(bar_rect, 4.0, 4.0)
                painter.save()
                painter.setClipPath(clip_path)
                painter.fillRect(bar_rect, palette.bar_top)
                severe_h = (severe_value / span) * plot.height()
                severe_h = min(severe_h, bar_rect.height())
                severe_rect = QRectF(
                    bar_rect.left(),
                    bar_rect.bottom() - severe_h,
                    bar_rect.width(),
                    severe_h,
                )
                painter.fillRect(severe_rect, severe_color)
                painter.restore()

            self._paint_value_label(
                painter,
                x,
                top_y - 10,
                self._format_bar_point_label(index, value),
                palette,
                plot=plot,
            )
            hit_top = min(top_y, plot.bottom() - self.BAR_HIT_MIN_HEIGHT)
            hit_rect = QRectF(
                x - max(bar_width, slot * 0.55) / 2,
                hit_top,
                max(bar_width, slot * 0.55),
                plot.bottom() - hit_top,
            )
            self._bar_hit_rects.append((index, full_label, hit_rect))

    def _hit_test_bar(self, pos: QPointF) -> tuple[int, str] | None:
        if not self._bar_drilldown_enabled or self._chart_style != "bar":
            return None
        for index, label, rect in self._bar_hit_rects:
            if rect.contains(pos):
                return index, label
        return None

    def _on_canvas_mouse_move(self, event: QMouseEvent) -> None:
        hit = self._hit_test_bar(event.position())
        if hit is None:
            self._canvas.unsetCursor()
        else:
            self._canvas.setCursor(POINTER_CURSOR)

    def _on_canvas_mouse_press(self, event: QMouseEvent) -> None:
        if event.button() != Qt.MouseButton.LeftButton:
            return
        hit = self._hit_test_bar(event.position())
        if hit is None:
            return
        index, label = hit
        self.bar_clicked.emit(index, label)

    def _radial_slices(
        self,
        points: list[tuple[str, float | None]],
    ) -> list[tuple[str, float, str]]:
        slices: list[tuple[str, float, str]] = []
        for index, (label, value) in enumerate(points):
            if value is None:
                continue
            weight = float(value)
            if weight <= 0:
                continue
            short_label = self._x_labels[index] if index < len(self._x_labels) else label
            slices.append((label, weight, short_label))
        return slices

    def _radial_legend_font(self) -> QFont:
        font = QFont(self.font())
        font.setPointSize(10)
        font.setWeight(QFont.Weight.Medium)
        return font

    def _radial_legend_stats_text(self, geom: _RadialSliceGeom, total: float) -> str:
        share = geom.weight / total * 100.0 if total > 0 else 0.0
        return f"{self._format_point_value(geom.weight)} ({share:.0f}%)"

    def _radial_legend_name_lines(
        self,
        name: str,
        metrics: QFontMetrics,
        *,
        max_width: float,
    ) -> tuple[str, ...]:
        token = str(name or "").strip() or "—"
        if metrics.horizontalAdvance(token) <= max_width:
            return (token,)
        char_width = max(6.0, float(metrics.horizontalAdvance("中")))
        max_chars = max(6, int(max_width / char_width))
        lines = _split_x_label(token, max_chars_per_line=max_chars)
        return tuple(lines[:2])

    def _build_radial_legend_entries(
        self,
        slice_geoms: list[_RadialSliceGeom],
        total: float,
        *,
        name_width: float,
    ) -> tuple[list[_RadialLegendEntry], QFontMetrics]:
        font = self._radial_legend_font()
        metrics = QFontMetrics(font)
        line_h = self.RADIAL_LEGEND_LINE
        entries: list[_RadialLegendEntry] = []
        for geom in slice_geoms:
            name_lines = self._radial_legend_name_lines(
                geom.short_label,
                metrics,
                max_width=max(48.0, name_width),
            )
            row_height = max(self.RADIAL_LEGEND_ROW, len(name_lines) * line_h + 4.0)
            entries.append(
                _RadialLegendEntry(
                    index=geom.index,
                    name=geom.short_label,
                    stats_text=self._radial_legend_stats_text(geom, total),
                    name_lines=name_lines,
                    row_height=row_height,
                )
            )
        return entries, metrics

    def _radial_layout(
        self,
        plot: QRectF,
        *,
        slice_geoms: list[_RadialSliceGeom],
        total: float,
        donut: bool,
    ) -> _RadialChartLayout:
        font = self._radial_legend_font()
        metrics = QFontMetrics(font)
        dot = self.RADIAL_LEGEND_DOT
        gap = self.RADIAL_LEGEND_GAP
        pad = self.RADIAL_LEGEND_PAD
        stats_gap = self.RADIAL_LEGEND_STATS_GAP

        stats_width = max(
            (
                metrics.horizontalAdvance(self._radial_legend_stats_text(geom, total))
                for geom in slice_geoms
            ),
            default=0.0,
        )
        raw_name_width = max(
            (metrics.horizontalAdvance(geom.short_label) for geom in slice_geoms),
            default=0.0,
        )

        min_legend_w = plot.width() * self.RADIAL_LEGEND_MIN_WIDTH_RATIO
        max_legend_w = plot.width() * self.RADIAL_LEGEND_MAX_WIDTH_RATIO
        natural_legend_w = dot + gap + raw_name_width + stats_gap + stats_width + pad * 2
        legend_w_right = min(max_legend_w, max(min_legend_w, natural_legend_w))

        name_width_right = max(
            48.0,
            legend_w_right - dot - gap - stats_gap - stats_width - pad * 2,
        )
        entries_right, _ = self._build_radial_legend_entries(
            slice_geoms,
            total,
            name_width=name_width_right,
        )
        legend_h_right = sum(entry.row_height for entry in entries_right) + pad * 2

        name_width_bottom = max(48.0, plot.width() - dot - gap - stats_gap - stats_width - pad * 2)
        entries_bottom, _ = self._build_radial_legend_entries(
            slice_geoms,
            total,
            name_width=name_width_bottom,
        )
        legend_h_bottom_stack = sum(entry.row_height for entry in entries_bottom) + pad * 2

        item_widths = [
            dot + gap + metrics.horizontalAdvance(entry.name_lines[-1]) + stats_gap + stats_width + 14.0
            for entry in entries_bottom
        ]
        total_row_w = sum(item_widths)
        bottom_single_row = len(entries_bottom) > 0 and total_row_w + pad * 2 <= plot.width()
        legend_h_bottom = self.RADIAL_LEGEND_ROW + pad * 2 if bottom_single_row else legend_h_bottom_stack

        min_chart = self.RADIAL_MIN_RADIUS * 2.0 + 8.0
        chart_w_right = plot.width() - legend_w_right
        chart_h_right = plot.height()
        radius_right = min(chart_w_right, chart_h_right) * 0.46

        chart_h_bottom = plot.height() - legend_h_bottom
        radius_bottom = min(plot.width(), chart_h_bottom) * 0.46

        needs_wide_legend = raw_name_width > plot.width() * 0.28 or len(slice_geoms) >= 4
        use_right = (
            chart_w_right >= min_chart
            and radius_right >= self.RADIAL_MIN_RADIUS
            and (
                (needs_wide_legend and legend_w_right <= plot.width() * 0.56)
                or radius_right > radius_bottom + 2.0
                or (radius_right >= radius_bottom and plot.width() > plot.height() * 1.08)
            )
        )

        if use_right:
            chart_rect = QRectF(plot.left(), plot.top(), chart_w_right, plot.height())
            legend_rect = QRectF(
                plot.right() - legend_w_right,
                plot.top(),
                legend_w_right,
                plot.height(),
            )
            orientation: Literal["right", "bottom"] = "right"
            legend_row = False
            legend_name_width = name_width_right
        else:
            chart_rect = QRectF(plot.left(), plot.top(), plot.width(), max(0.0, chart_h_bottom))
            legend_rect = QRectF(
                plot.left(),
                chart_rect.bottom(),
                plot.width(),
                legend_h_bottom,
            )
            orientation = "bottom"
            legend_row = bottom_single_row
            legend_name_width = name_width_bottom

        usable = min(chart_rect.width(), chart_rect.height()) - 8.0
        radius = max(self.RADIAL_MIN_RADIUS, usable * 0.46)
        center_x = chart_rect.center().x()
        center_y = chart_rect.center().y()
        inner_radius = radius * 0.56 if donut else 0.0

        return _RadialChartLayout(
            chart_rect=chart_rect,
            legend_rect=legend_rect,
            orientation=orientation,
            center_x=center_x,
            center_y=center_y,
            radius=radius,
            inner_radius=inner_radius,
            legend_row=legend_row,
            legend_name_width=legend_name_width,
            legend_stats_width=stats_width,
        )

    def _paint_radial_chart(
        self,
        painter: QPainter,
        plot: QRectF,
        points: list[tuple[str, float | None]],
        palette: _ChartPalette,
        *,
        donut: bool,
    ) -> None:
        slices = self._radial_slices(points)
        if not slices:
            self._paint_empty_message(painter, plot, palette)
            return

        total = sum(weight for _label, weight, _short in slices)
        if total <= 0:
            self._paint_empty_message(painter, plot, palette)
            return

        slice_geoms: list[_RadialSliceGeom] = []
        start_deg = 90.0
        for index, (_label, weight, short_label) in enumerate(slices):
            span_deg = 360.0 * weight / total
            if span_deg <= 0:
                continue
            slice_geoms.append(
                _RadialSliceGeom(
                    index=index,
                    short_label=short_label,
                    weight=weight,
                    start_deg=start_deg,
                    span_deg=span_deg,
                )
            )
            start_deg += span_deg

        layout = self._radial_layout(
            plot,
            slice_geoms=slice_geoms,
            total=total,
            donut=donut,
        )
        center_x = layout.center_x
        center_y = layout.center_y
        radius = layout.radius
        inner_radius = layout.inner_radius
        if not donut:
            inner_radius = 0.0

        for geom in slice_geoms:
            span_deg = geom.span_deg
            start_angle = int(round(geom.start_deg * 16))
            span = int(round(span_deg * 16))
            color = palette.slice_color(geom.index)
            outer_rect = QRectF(
                center_x - radius,
                center_y - radius,
                radius * 2,
                radius * 2,
            )
            painter.setPen(QPen(palette.bg, 2.0))
            painter.setBrush(color)
            if donut and inner_radius > 0:
                inner_rect = QRectF(
                    center_x - inner_radius,
                    center_y - inner_radius,
                    inner_radius * 2,
                    inner_radius * 2,
                )
                path = QPainterPath()
                path.arcMoveTo(outer_rect, geom.start_deg)
                path.arcTo(outer_rect, geom.start_deg, span_deg)
                path.arcTo(inner_rect, geom.start_deg + span_deg, -span_deg)
                path.closeSubpath()
                painter.drawPath(path)
            else:
                painter.drawPie(outer_rect, start_angle, span)

        if donut and inner_radius > 0:
            center_value, center_caption = self._radial_center_text(slices, total)
            value_font = QFont(self.font())
            value_font.setPointSize(13)
            value_font.setWeight(QFont.Weight.Bold)
            painter.setFont(value_font)
            painter.setPen(palette.title)
            value_rect = QRectF(
                center_x - inner_radius,
                center_y - inner_radius * 0.55,
                inner_radius * 2,
                inner_radius * 0.9,
            )
            painter.drawText(value_rect, int(Qt.AlignmentFlag.AlignCenter), center_value)
            if center_caption:
                caption_font = QFont(self.font())
                caption_font.setPointSize(9)
                painter.setFont(caption_font)
                painter.setPen(palette.tick)
                caption_rect = QRectF(
                    center_x - inner_radius,
                    center_y + inner_radius * 0.05,
                    inner_radius * 2,
                    inner_radius * 0.45,
                )
                painter.drawText(
                    caption_rect,
                    int(Qt.AlignmentFlag.AlignHCenter | Qt.AlignmentFlag.AlignTop),
                    center_caption,
                )

        self._paint_radial_legend(
            painter,
            layout,
            slice_geoms,
            total,
            palette,
        )

    def _radial_center_text(
        self,
        slices: list[tuple[str, float, str]],
        total: float,
    ) -> tuple[str, str]:
        if self._value_format == "percent":
            average = total / max(1, len(slices))
            return f"{average:.1f}%", "均值"
        if self._value_format in {"integer", "days"}:
            return str(int(round(total))), "合计"
        return self._format_point_value(total), ""

    def _paint_radial_legend(
        self,
        painter: QPainter,
        layout: _RadialChartLayout,
        slice_geoms: list[_RadialSliceGeom],
        total: float,
        palette: _ChartPalette,
    ) -> None:
        if not slice_geoms or total <= 0:
            return

        entries, metrics = self._build_radial_legend_entries(
            slice_geoms,
            total,
            name_width=layout.legend_name_width,
        )
        font = self._radial_legend_font()
        painter.setFont(font)

        dot = self.RADIAL_LEGEND_DOT
        gap = self.RADIAL_LEGEND_GAP
        pad = self.RADIAL_LEGEND_PAD
        stats_gap = self.RADIAL_LEGEND_STATS_GAP
        line_h = self.RADIAL_LEGEND_LINE
        legend = layout.legend_rect
        stats_w = max(layout.legend_stats_width, 36.0)

        if layout.orientation == "right":
            content_h = sum(entry.row_height for entry in entries)
            cursor_y = legend.top() + max(pad, (legend.height() - content_h) * 0.5)
            stats_x = legend.right() - pad - stats_w
            for entry in entries:
                row_top = cursor_y
                dot_y = row_top + entry.row_height * 0.5
                dot_x = legend.left() + pad
                self._paint_radial_legend_dot(
                    painter,
                    dot_x,
                    dot_y,
                    dot,
                    palette.slice_color(entry.index),
                )
                name_left = dot_x + dot + gap
                name_width = max(24.0, stats_x - stats_gap - name_left)
                for line_index, line in enumerate(entry.name_lines):
                    name_rect = QRectF(
                        name_left,
                        row_top + 2.0 + line_index * line_h,
                        name_width,
                        line_h,
                    )
                    painter.setPen(palette.x_label)
                    painter.drawText(
                        name_rect,
                        int(Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft),
                        line,
                    )
                stats_rect = QRectF(
                    stats_x,
                    row_top,
                    stats_w,
                    entry.row_height,
                )
                painter.setPen(palette.title)
                painter.drawText(
                    stats_rect,
                    int(Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignRight),
                    entry.stats_text,
                )
                cursor_y += entry.row_height
            return

        if layout.legend_row:
            item_widths = [
                dot
                + gap
                + max(
                    metrics.horizontalAdvance(line)
                    for line in entry.name_lines
                )
                + stats_gap
                + metrics.horizontalAdvance(entry.stats_text)
                + 14.0
                for entry in entries
            ]
            total_w = sum(item_widths)
            cursor_x = legend.left() + max(pad, (legend.width() - total_w) * 0.5)
            y = legend.top() + legend.height() * 0.5
            for index, entry in enumerate(entries):
                item_w = item_widths[index]
                dot_x = cursor_x
                self._paint_radial_legend_dot(
                    painter,
                    dot_x,
                    y,
                    dot,
                    palette.slice_color(entry.index),
                )
                name_text = entry.name_lines[0]
                name_rect = QRectF(
                    dot_x + dot + gap,
                    y - self.RADIAL_LEGEND_ROW * 0.5,
                    item_w - dot - gap - stats_gap - metrics.horizontalAdvance(entry.stats_text) - 14.0,
                    self.RADIAL_LEGEND_ROW,
                )
                painter.setPen(palette.x_label)
                elided = metrics.elidedText(
                    name_text,
                    Qt.TextElideMode.ElideRight,
                    int(max(20.0, name_rect.width())),
                )
                painter.drawText(
                    name_rect,
                    int(Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft),
                    elided,
                )
                stats_rect = QRectF(
                    cursor_x + item_w - metrics.horizontalAdvance(entry.stats_text) - 8.0,
                    y - self.RADIAL_LEGEND_ROW * 0.5,
                    metrics.horizontalAdvance(entry.stats_text) + 4.0,
                    self.RADIAL_LEGEND_ROW,
                )
                painter.setPen(palette.title)
                painter.drawText(
                    stats_rect,
                    int(Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignRight),
                    entry.stats_text,
                )
                cursor_x += item_w
            return

        content_h = sum(entry.row_height for entry in entries)
        cursor_y = legend.top() + max(pad, (legend.height() - content_h) * 0.5)
        stats_x = legend.right() - pad - stats_w
        for entry in entries:
            row_top = cursor_y
            dot_y = row_top + entry.row_height * 0.5
            dot_x = legend.left() + pad
            self._paint_radial_legend_dot(
                painter,
                dot_x,
                dot_y,
                dot,
                palette.slice_color(entry.index),
            )
            name_left = dot_x + dot + gap
            name_width = max(24.0, stats_x - stats_gap - name_left)
            for line_index, line in enumerate(entry.name_lines):
                name_rect = QRectF(
                    name_left,
                    row_top + 2.0 + line_index * line_h,
                    name_width,
                    line_h,
                )
                painter.setPen(palette.x_label)
                painter.drawText(
                    name_rect,
                    int(Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft),
                    line,
                )
            stats_rect = QRectF(stats_x, row_top, stats_w, entry.row_height)
            painter.setPen(palette.title)
            painter.drawText(
                stats_rect,
                int(Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignRight),
                entry.stats_text,
            )
            cursor_y += entry.row_height

    @staticmethod
    def _paint_radial_legend_dot(
        painter: QPainter,
        left_x: float,
        center_y: float,
        diameter: float,
        color: QColor,
    ) -> None:
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(color)
        painter.drawEllipse(QRectF(left_x, center_y - diameter * 0.5, diameter, diameter))

    def _paint_x_labels(
        self,
        painter: QPainter,
        plot: QRectF,
        points: list[tuple[str, float | None]],
        palette: _ChartPalette,
    ) -> None:
        point_positions = self._build_point_positions(plot, points)
        label_font = QFont(self.font())
        label_font.setPointSize(11)
        label_font.setWeight(QFont.Weight.DemiBold)
        painter.setFont(label_font)
        painter.setPen(palette.x_label)
        metrics = QFontMetrics(label_font)
        line_height = metrics.height() + 4
        start_y = plot.bottom() + 12

        for x, _value, label in point_positions:
            # 「Q2：总 476」略长，放宽单行字数避免硬拆
            max_chars = 16 if "：总" in label else 10
            lines = _split_x_label(label, max_chars_per_line=max_chars)
            for line_index, line in enumerate(lines):
                text_width = metrics.horizontalAdvance(line)
                label_rect = QRectF(
                    x - text_width / 2 - 2,
                    start_y + line_index * line_height,
                    text_width + 4,
                    line_height,
                )
                painter.drawText(
                    label_rect,
                    int(Qt.AlignmentFlag.AlignHCenter | Qt.AlignmentFlag.AlignTop),
                    line,
                )

    def _paint_x_prefix(
        self,
        painter: QPainter,
        plot: QRectF,
        bottom_margin: int,
        palette: _ChartPalette,
    ) -> None:
        font = QFont(self.font())
        font.setPointSize(10)
        font.setWeight(QFont.Weight.Medium)
        painter.setFont(font)
        painter.setPen(palette.x_prefix)
        prefix_rect = QRectF(plot.left(), plot.bottom() + bottom_margin - 20, plot.width(), 18)
        painter.drawText(
            prefix_rect,
            int(Qt.AlignmentFlag.AlignHCenter | Qt.AlignmentFlag.AlignVCenter),
            self._x_prefix,
        )

    def _paint_value_label(
        self,
        painter: QPainter,
        center_x: float,
        center_y: float,
        text: str,
        palette: _ChartPalette,
        *,
        plot: QRectF | None = None,
    ) -> None:
        font = QFont(self.font())
        font.setPointSize(10)
        font.setWeight(QFont.Weight.DemiBold)
        painter.setFont(font)
        metrics = QFontMetrics(font)
        label_height = float(metrics.height() + 2)
        if plot is not None:
            min_center_y = plot.top() + label_height * 0.5 + 2.0
            center_y = max(center_y, min_center_y)
        painter.setPen(palette.value_tag_text)
        label_rect = QRectF(center_x - 36, center_y - label_height * 0.5, 72, label_height)
        painter.drawText(label_rect, int(Qt.AlignmentFlag.AlignCenter), text)

    def _format_axis_value(self, value: float) -> str:
        if self._value_format == "percent":
            if math.isclose(value, round(value)):
                return f"{int(round(value))}%"
            return f"{value:.1f}%"
        if self._value_format in {"integer", "days"}:
            return str(int(round(value)))
        if math.isclose(value, round(value)):
            return str(int(round(value)))
        return f"{value:.1f}"

    def _format_bar_point_label(self, index: int, value: float) -> str:
        base = self._format_point_value(value)
        if self._bar_filtered_counts is None or index >= len(self._bar_filtered_counts):
            return base
        count = self._bar_filtered_counts[index]
        if count is None:
            return base
        try:
            return f"{base}（{int(count)}）"
        except (TypeError, ValueError):
            return base

    def _format_point_value(self, value: float) -> str:
        if self._value_format == "percent":
            return f"{value:.1f}%"
        if self._value_format in {"integer", "days"}:
            return str(int(round(value)))
        return self._format_axis_value(value)


def _parse_threshold_line(threshold_hint: str) -> _ThresholdLine | None:
    text = str(threshold_hint or "").strip()
    if not text:
        return None
    match = re.search(r"([<>])\s*([\d.]+)\s*%", text)
    if not match:
        return None
    mode = "lt" if match.group(1) == "<" else "gt"
    value = float(match.group(2))
    return _ThresholdLine(mode=mode, value=value, label=text)


def _compress_sprint_labels(labels: list[str]) -> tuple[str, list[str]]:
    normalized = [str(label or "").strip() for label in labels if str(label or "").strip()]
    if len(normalized) <= 1:
        # 单点也尽量展示 Qn，避免只剩数字
        if len(normalized) == 1:
            match = re.fullmatch(r"(\d{4})-Q([1-4])", normalized[0])
            if match:
                return match.group(1), [f"Q{match.group(2)}"]
        return "", normalized

    # 逃逸率年×季度桶：2026-Q1 → 前缀年 + 横轴 Q1（勿压成 1/2/3/4）
    quarter_matches = [re.fullmatch(r"(\d{4})-Q([1-4])", label) for label in normalized]
    if all(quarter_matches):
        years = {match.group(1) for match in quarter_matches if match is not None}
        shorts = [f"Q{match.group(2)}" for match in quarter_matches if match is not None]
        if len(years) == 1:
            return next(iter(years)), shorts
        return "", [
            f"{match.group(1)}-Q{match.group(2)}"
            for match in quarter_matches
            if match is not None
        ]

    prefix = normalized[0]
    for label in normalized[1:]:
        index = 0
        limit = min(len(prefix), len(label))
        while index < limit and prefix[index] == label[index]:
            index += 1
        prefix = prefix[:index]

    prefix = prefix.rstrip(" -_·/（(")
    if len(prefix) < 2:
        return "", [_short_fallback(label) for label in normalized]

    shorts: list[str] = []
    for label in normalized:
        if label.startswith(prefix):
            short = label[len(prefix) :].lstrip(" -_·/（(")
        else:
            short = _short_fallback(label)
        shorts.append(short or label)
    return prefix, shorts


def _short_fallback(label: str) -> str:
    lines = _split_x_label(label, max_chars_per_line=10)
    return lines[0] if len(lines) == 1 else label if len(label) <= 12 else f"{label[:11]}…"


def _split_x_label(text: str, *, max_chars_per_line: int) -> list[str]:
    normalized = str(text or "").strip()
    if not normalized:
        return [""]
    if len(normalized) <= max_chars_per_line:
        return [normalized]
    if len(normalized) <= max_chars_per_line * 2:
        mid = math.ceil(len(normalized) / 2)
        return [normalized[:mid], normalized[mid:]]
    return [normalized[:max_chars_per_line], f"{normalized[max_chars_per_line : max_chars_per_line * 2 - 1]}…"]
