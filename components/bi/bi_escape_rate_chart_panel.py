"""BI 线上 BUG 逃逸率柱状图面板。"""

from __future__ import annotations

from typing import Any

from PyQt6.QtCore import QPoint, QRect, QSize, Qt, pyqtSignal
from PyQt6.QtGui import QFontMetrics
from PyQt6.QtWidgets import (
    QFrame,
    QHBoxLayout,
    QLabel,
    QLayout,
    QLayoutItem,
    QSizePolicy,
    QVBoxLayout,
    QWidget,
)

from components.bi.bi_formula_panel import BiFormulaPanel
from components.bi.bi_metric_catalog import (
    ONLINE_BUG_ESCAPE_RATE_METRIC_KEY,
    load_bi_escape_rate_metric_catalog,
)
from components.bi.bi_metric_line_chart import BiMetricLineChart
from components.bi.bi_metric_trend_data import BiMetricTrendSeries
from components.bi.bi_metric_styles import (
    bi_escape_filter_summary_stylesheet,
    bi_metric_trend_prefix_stylesheet,
)
from components.bi.bi_scope_filter import BiScopeFilterBar, BiScopeFilterController
from components.alm.theme_bridge import global_theme_manager

_PROJECT_CHIP_MAX_CHARS = 32


class _FlowLayout(QLayout):
    """横向流式布局：芯片自动换行。"""

    def __init__(self, parent: QWidget | None = None, *, spacing: int = 8) -> None:
        super().__init__(parent)
        self._items: list[QLayoutItem] = []
        self.setContentsMargins(0, 0, 0, 0)
        self.setSpacing(spacing)

    def addItem(self, item: QLayoutItem) -> None:  # noqa: N802
        self._items.append(item)

    def count(self) -> int:
        return len(self._items)

    def itemAt(self, index: int) -> QLayoutItem | None:  # noqa: N802
        if 0 <= index < len(self._items):
            return self._items[index]
        return None

    def takeAt(self, index: int) -> QLayoutItem | None:  # noqa: N802
        if 0 <= index < len(self._items):
            return self._items.pop(index)
        return None

    def expandingDirections(self) -> Qt.Orientation:  # noqa: N802
        return Qt.Orientation(0)

    def hasHeightForWidth(self) -> bool:  # noqa: N802
        return True

    def heightForWidth(self, width: int) -> int:  # noqa: N802
        return self._do_layout(QRect(0, 0, width, 0), test_only=True)

    def setGeometry(self, rect: QRect) -> None:  # noqa: N802
        super().setGeometry(rect)
        self._do_layout(rect, test_only=False)

    def sizeHint(self) -> QSize:  # noqa: N802
        return self.minimumSize()

    def minimumSize(self) -> QSize:  # noqa: N802
        size = QSize()
        for item in self._items:
            size = size.expandedTo(item.minimumSize())
        margins = self.contentsMargins()
        size += QSize(margins.left() + margins.right(), margins.top() + margins.bottom())
        return size

    def _do_layout(self, rect: QRect, *, test_only: bool) -> int:
        x = rect.x()
        y = rect.y()
        line_height = 0
        spacing = self.spacing()
        for item in self._items:
            hint = item.sizeHint()
            next_x = x + hint.width() + spacing
            if next_x - spacing > rect.right() and line_height > 0:
                x = rect.x()
                y = y + line_height + spacing
                next_x = x + hint.width() + spacing
                line_height = 0
            if not test_only:
                item.setGeometry(QRect(QPoint(x, y), hint))
            x = next_x
            line_height = max(line_height, hint.height())
        return y + line_height - rect.y()


class BiEscapeFilterSummaryBar(QFrame):
    """图表上方筛选条件芯片区。"""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("BiEscapeFilterSummaryBar")
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Minimum)
        self._flow = _FlowLayout(spacing=8)
        self.setLayout(self._flow)

    def apply_theme(self) -> None:
        self.setStyleSheet(bi_escape_filter_summary_stylesheet())

    def set_items(self, items: list[tuple[str, str]]) -> None:
        while self._flow.count():
            item = self._flow.takeAt(0)
            if item is None:
                break
            widget = item.widget()
            if widget is not None:
                widget.deleteLater()
        for key, value in items:
            self._flow.addWidget(self._build_chip(key, value))
        self.setVisible(bool(items))
        self.updateGeometry()

    def clear_items(self) -> None:
        self.set_items([])

    @staticmethod
    def _build_chip(key: str, value: str) -> QFrame:
        chip = QFrame()
        chip.setObjectName("BiEscapeFilterChip")
        row = QHBoxLayout(chip)
        row.setContentsMargins(10, 4, 10, 4)
        row.setSpacing(6)
        key_label = QLabel(key)
        key_label.setObjectName("BiEscapeFilterChipKey")
        display = value
        if key == "项目" and value:
            metrics = QFontMetrics(chip.font())
            display = metrics.elidedText(
                value,
                Qt.TextElideMode.ElideMiddle,
                metrics.horizontalAdvance("字") * _PROJECT_CHIP_MAX_CHARS,
            )
        value_label = QLabel(display)
        value_label.setObjectName("BiEscapeFilterChipValue")
        value_label.setToolTip(value)
        row.addWidget(key_label, 0)
        row.addWidget(value_label, 0)
        chip.setToolTip(f"{key}：{value}")
        return chip


class BiEscapeRateChartPanel(QFrame):
    """按年×季度对比展示线上 BUG 逃逸率（固定柱状图）。"""

    chart_refreshed = pyqtSignal()

    def __init__(
        self,
        parent: QWidget | None = None,
        *,
        filter_controller: BiScopeFilterController,
        source_bar: BiScopeFilterBar | None = None,
    ) -> None:
        super().__init__(parent)
        self.setObjectName("BiEscapeRateChartPanel")
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)
        self._filter_controller = filter_controller
        self._source_bar = source_bar
        self._catalog = load_bi_escape_rate_metric_catalog()
        self._definition = self._catalog.metrics[0]
        self._visible_keys: set[str] = {self._definition.key}
        self._visible_order: list[str] = [self._definition.key]
        self._last_refresh_signature: tuple[Any, ...] | None = None
        self._pending_refresh_signature: tuple[Any, ...] | None = None
        self._refresh_generation = 0
        self._load_in_flight = False
        self._generation_signatures: dict[int, tuple[Any, ...]] = {}
        self._async_loader = None
        self._latest_series: list[BiMetricTrendSeries] = []

        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(4)

        self._hint_label = QLabel(self)
        self._hint_label.setObjectName("BiEscapeRateChartHint")
        self._hint_label.setWordWrap(True)
        self._hint_label.hide()
        layout.addWidget(self._hint_label, 0)

        self._filter_summary_bar = BiEscapeFilterSummaryBar(self)
        self._filter_summary_bar.hide()
        layout.addWidget(self._filter_summary_bar, 0)

        # 年份已在筛选芯片中展示，不再单独占一行前缀，避免与图表之间大块留白
        self._prefix_label = QLabel(self)
        self._prefix_label.setObjectName("BiEscapeRateChartPrefix")
        self._prefix_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self._prefix_label.setMinimumHeight(0)
        self._prefix_label.setFixedHeight(0)
        self._prefix_label.hide()
        layout.addWidget(self._prefix_label, 0)

        self._chart = BiMetricLineChart(self, metric_key=self._definition.key)
        self._chart.lock_chart_style("bar")
        self._chart.set_bar_drilldown_enabled(True)
        self._chart.bar_clicked.connect(self._on_bar_clicked)
        self._chart.setMinimumHeight(280)
        layout.addWidget(self._chart, 1)

        self._formula_panel = BiFormulaPanel(self)
        self._formula_panel.reload_catalog(self._catalog)
        layout.addWidget(self._formula_panel, 0)

        self._reset_chart("暂无数据")
        self.apply_theme()

    @property
    def visible_metric_keys(self) -> set[str]:
        return set(self._visible_keys)

    @property
    def latest_series(self) -> list[BiMetricTrendSeries]:
        return list(self._latest_series)

    def clear_refresh_signature(self) -> None:
        self._last_refresh_signature = None
        self._pending_refresh_signature = None
        self._load_in_flight = False

    def apply_metric_visibility(
        self,
        visible_keys: set[str],
        *,
        ordered_keys: list[str] | None = None,
    ) -> None:
        catalog_keys = {metric.key for metric in self._catalog.metrics}
        normalized = {str(key or "").strip() for key in visible_keys if str(key or "").strip()}
        normalized = {key for key in normalized if key in catalog_keys}
        if catalog_keys and not normalized:
            normalized = set(catalog_keys)
        self._visible_keys = normalized
        if ordered_keys:
            self._visible_order = [
                key for key in ordered_keys if key in normalized and key in catalog_keys
            ]
        else:
            self._visible_order = [
                definition.key
                for definition in self._catalog.metrics
                if definition.key in normalized
            ]
        metric_key = self._definition.key
        self._chart.setVisible(metric_key in self._visible_keys)
        self._formula_panel.setVisible(bool(self._visible_keys))

    def apply_theme(self) -> None:
        tokens = global_theme_manager.tokens
        self._hint_label.setStyleSheet(
            f"color: {tokens.text_primary}; font-size: 13px; background: transparent; border: none;"
        )
        self._filter_summary_bar.apply_theme()
        self._prefix_label.setStyleSheet(bi_metric_trend_prefix_stylesheet())
        self._chart.apply_theme()
        self._formula_panel.apply_theme()

    def refresh(self, *, force: bool = False) -> None:
        _ = force
        if self._source_bar is not None:
            self._filter_controller.set_active_bar(self._source_bar)
        filters = self._filter_controller.selected_filters(source_bar=self._source_bar)
        project_uuid = str(filters.get("project_uuid", "") or "").strip()
        project_name = str(filters.get("project_name", "") or "").strip()
        sprint_uuid = str(filters.get("sprint_uuid", "") or "").strip()
        sprint_name = str(filters.get("sprint_name", "") or "").strip()
        years = [
            int(value)
            for value in (filters.get("escape_years") or [])
            if str(value).strip().isdigit()
        ]
        quarters = [
            int(value)
            for value in (filters.get("escape_quarters") or [])
            if str(value).strip().isdigit() and 1 <= int(value) <= 4
        ]
        # 空季度 = 全部季度；勿回退控制器缓存（否则 UI「全部季度」仍按旧季绘图）
        owner_uuids = [str(v).strip() for v in (filters.get("owner_uuids") or []) if str(v).strip()]
        owner_names = [str(v).strip() for v in (filters.get("owner_names") or []) if str(v).strip()]
        software_problem_categories = [
            str(v).strip()
            for v in (filters.get("software_problem_category_values") or [])
            if str(v).strip()
        ]
        defect_stage_values = [
            str(v).strip()
            for v in (filters.get("defect_stage_values") or [])
            if str(v).strip()
        ]
        defect_level_values = [
            str(v).strip()
            for v in (filters.get("defect_level_values") or [])
            if str(v).strip()
        ]
        self._update_filter_summary(
            project_name=project_name,
            years=years,
            quarters=quarters,
            software_problem_categories=software_problem_categories,
            defect_stage_values=defect_stage_values,
            defect_level_values=defect_level_values,
        )

        # 空项目 = 「全部项目」，按全量口径计算（与 DB scope 一致）
        if not years:
            # 无年份时必须清掉旧图，避免筛选已变仍显示过期柱
            self._show_hint("请先选择年份，再绘制按季度对比的柱状图。")
            self._reset_chart("请先选择年份")
            self._last_refresh_signature = None
            self._pending_refresh_signature = None
            self._load_in_flight = False
            self._latest_series = []
            self.chart_refreshed.emit()
            return

        refresh_signature = (
            project_uuid,
            project_name,
            sprint_uuid,
            sprint_name,
            tuple(sorted(years)),
            tuple(sorted(quarters)),
            tuple(sorted(owner_uuids)),
            tuple(sorted(owner_names)),
            tuple(sorted(software_problem_categories)),
            tuple(sorted(defect_stage_values)),
            tuple(sorted(defect_level_values)),
            tuple(sorted(self._visible_keys)),
        )
        if refresh_signature == self._last_refresh_signature and self._latest_series:
            # 同筛选已落图：即使 force 也不重拉，避免 showEvent/shell 二次 force 清成「加载中…」后饿死回调
            return
        if (
            self._load_in_flight
            and refresh_signature == self._pending_refresh_signature
        ):
            return

        self._hint_label.hide()
        # 已有柱图时保留旧图直到新数据落地，避免 generation 风暴后永久停在「加载中…」
        if not self._latest_series:
            self._reset_chart("加载中…")
        self._pending_refresh_signature = refresh_signature
        self._refresh_generation += 1
        generation = self._refresh_generation
        self._generation_signatures[generation] = refresh_signature
        self._load_in_flight = True
        self._ensure_async_loader()
        self._async_loader.load_trends(
            generation,
            "escape_quarter",
            {
                "project_uuid": project_uuid,
                "project_name": project_name,
                "sprint_uuid": sprint_uuid,
                "sprint_name": sprint_name,
                "years": list(years),
                "quarters": list(quarters),
                "owner_uuids": list(owner_uuids),
                "owner_names": list(owner_names),
                "software_problem_category_values": list(software_problem_categories),
                "defect_stage_values": list(defect_stage_values),
                "defect_level_values": list(defect_level_values),
                "catalog": self._catalog,
            },
        )

    def _ensure_async_loader(self) -> None:
        if self._async_loader is not None:
            return
        from components.bi.bi_metrics_async import BiMetricsAsyncLoader

        self._async_loader = BiMetricsAsyncLoader(parent=self)
        self._async_loader.trends_loaded.connect(
            self._on_trends_async_loaded,
            Qt.ConnectionType.QueuedConnection,
        )
        self._async_loader.error.connect(
            self._on_trends_async_error,
            Qt.ConnectionType.QueuedConnection,
        )

    def _on_trends_async_error(self, generation: int, message: str) -> None:
        if int(generation) != self._refresh_generation:
            if self._refresh_generation not in self._generation_signatures:
                self._load_in_flight = False
            return
        self._load_in_flight = False
        self._show_hint(f"加载失败：{message}")
        self._reset_chart("加载失败")

    def _on_trends_async_loaded(self, generation: int, series_list: object) -> None:
        loaded_signature = self._generation_signatures.pop(int(generation), None)
        is_current = int(generation) == self._refresh_generation
        signature_still_wanted = (
            loaded_signature is not None
            and loaded_signature == self._pending_refresh_signature
        )
        if not is_current and not signature_still_wanted:
            # 旧 generation 被丢弃：若已无更新请求在飞，必须清 in-flight，避免永久 skip
            if self._refresh_generation not in self._generation_signatures:
                self._load_in_flight = False
            return

        # 仅当前 gen 结束 in-flight；过期但签名仍要的结果可落图，不打断更新中的 gen
        if is_current or self._refresh_generation not in self._generation_signatures:
            self._load_in_flight = False
        if not isinstance(series_list, list):
            return

        visible_key = ONLINE_BUG_ESCAPE_RATE_METRIC_KEY
        if visible_key not in self._visible_keys:
            self._latest_series = []
            self.chart_refreshed.emit()
            return

        visible_series = [
            series
            for series in series_list
            if isinstance(series, BiMetricTrendSeries)
            and series.definition.key == visible_key
        ]
        if not visible_series:
            visible_series = [
                series
                for series in series_list
                if getattr(getattr(series, "definition", None), "key", None) == visible_key
            ]
        self._latest_series = visible_series

        # 横轴由 set_series 内压缩为 Q1…Q4；年份已在筛选摘要，不展示前缀行
        self._prefix_label.hide()
        self._prefix_label.clear()
        self._prefix_label.setFixedHeight(0)
        self._chart.set_show_x_prefix(False)

        if not visible_series:
            self._reset_chart(self._definition.placeholder)
            if is_current:
                self._last_refresh_signature = self._pending_refresh_signature
            self.chart_refreshed.emit()
            return

        series = visible_series[0]
        points = [(point.sprint_name, point.value) for point in series.points]
        severe_values = [point.severe_value for point in series.points]
        filtered_counts = [point.filtered_count for point in series.points]
        total_counts = [point.total_count for point in series.points]
        has_values = any(value is not None for _, value in points)
        self._chart.set_series(
            title=series.definition.title,
            hint=series.definition.hint,
            threshold_hint=series.definition.threshold_hint,
            value_format=series.definition.format,
            points=points,
            empty_message="暂无数据" if has_values else series.definition.placeholder,
            force_redraw=True,
            bar_severe_values=severe_values,
            bar_filtered_counts=filtered_counts,
            bar_total_counts=total_counts,
        )
        if is_current or signature_still_wanted:
            self._last_refresh_signature = loaded_signature or self._pending_refresh_signature
        self.chart_refreshed.emit()

    def _update_filter_summary(
        self,
        *,
        project_name: str,
        years: list[int],
        quarters: list[int],
        software_problem_categories: list[str],
        defect_stage_values: list[str],
        defect_level_values: list[str],
    ) -> None:
        """筛选条件已在顶栏控件中展示，不再重复芯片行，避免松散冗余。"""
        _ = (
            project_name,
            years,
            quarters,
            software_problem_categories,
            defect_stage_values,
            defect_level_values,
        )
        self._filter_summary_bar.clear_items()

    def _reset_chart(self, message: str) -> None:
        self._prefix_label.hide()
        self._prefix_label.clear()
        self._prefix_label.setFixedHeight(0)
        self._chart.set_show_x_prefix(False)
        self._chart.set_series(
            title=self._definition.title,
            hint=self._definition.hint,
            threshold_hint=self._definition.threshold_hint,
            value_format=self._definition.format,
            points=[],
            empty_message=message,
            force_redraw=True,
            bar_severe_values=[],
            bar_filtered_counts=[],
            bar_total_counts=[],
        )

    def _show_hint(self, message: str) -> None:
        self._hint_label.setText(message)
        self._hint_label.show()

    def _on_bar_clicked(self, _index: int, period_label: str) -> None:
        label = str(period_label or "").strip()
        if not label:
            return
        from components.alm.http.alm_task_db_load import build_escape_quarter_buckets

        if self._source_bar is not None:
            self._filter_controller.set_active_bar(self._source_bar)
        filters = dict(self._filter_controller.selected_filters(source_bar=self._source_bar))
        years = [
            int(value)
            for value in (filters.get("escape_years") or [])
            if str(value).strip().isdigit()
        ]
        quarters = [
            int(value)
            for value in (filters.get("escape_quarters") or [])
            if str(value).strip().isdigit() and 1 <= int(value) <= 4
        ]
        start_date = ""
        end_date = ""
        for bucket_label, bucket_start, bucket_end in build_escape_quarter_buckets(years, quarters):
            if bucket_label == label:
                start_date = bucket_start
                end_date = bucket_end
                break
        if not start_date or not end_date:
            return

        drill_filters = {
            **filters,
            "created_start": start_date,
            "created_end": end_date,
        }
        from components.bi.bi_defect_list_dialog import open_bi_metric_defect_list_dialog

        open_bi_metric_defect_list_dialog(
            self.window(),
            metric_key=ONLINE_BUG_ESCAPE_RATE_METRIC_KEY,
            metric_title=f"{self._definition.title} · {label}",
            filters=drill_filters,
        )
