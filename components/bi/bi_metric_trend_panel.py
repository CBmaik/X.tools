"""BI Headers 页指标趋势图面板。"""

from __future__ import annotations

from typing import Any, Literal

from PyQt6.QtCore import Qt
from PyQt6.QtWidgets import QFrame, QGridLayout, QLabel, QSizePolicy, QVBoxLayout, QWidget

from components.bi.bi_metric_catalog import load_bi_metric_catalog, load_bi_work_item_metric_catalog
from components.bi.bi_metric_chart_card_host import BiMetricChartCardHost
from components.bi.bi_metric_chart_layout import BiChartLayoutSpec, compute_grid_placements
from components.bi.bi_metric_line_chart import BiMetricLineChart, _compress_sprint_labels
from components.bi.bi_metric_trend_data import BiMetricTrendSeries
from components.bi.bi_scope_filter import BiScopeFilterBar, BiScopeFilterController
from components.bi.bi_metric_styles import bi_metric_trend_prefix_stylesheet
from components.alm.http.bi_filter_store import (
    _normalize_preview_chart_style,
    load_bi_filter_state,
    resolve_preview_chart_layout,
    resolve_preview_chart_style,
    save_bi_preview_metric_chart_layout,
    save_bi_preview_metric_chart_style,
)
from components.alm.theme_bridge import global_theme_manager


class BiMetricTrendPanel(QFrame):
    """按所选迭代绘制指标趋势图（缺陷指标 / 工作项数量）。"""

    def __init__(
        self,
        parent: QWidget | None = None,
        *,
        filter_controller: BiScopeFilterController,
        trend_source: Literal["defect", "work_item"] = "defect",
        source_bar: BiScopeFilterBar | None = None,
    ) -> None:
        super().__init__(parent)
        self.setObjectName("BiMetricTrendPanel")
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)
        self._filter_controller = filter_controller
        self._source_bar = source_bar
        self._trend_source = trend_source
        self._catalog = (
            load_bi_work_item_metric_catalog()
            if trend_source == "work_item"
            else load_bi_metric_catalog()
        )
        self._charts_by_key: dict[str, BiMetricLineChart] = {}
        self._hosts_by_key: dict[str, BiMetricChartCardHost] = {}
        saved = load_bi_filter_state()
        self._chart_styles: dict[str, str] = dict(saved.get("preview_chart_styles", {}) or {})
        self._chart_layouts: dict[str, dict[str, int]] = dict(
            saved.get("preview_chart_layouts", {}) or {}
        )
        self._legacy_chart_style = str(saved.get("preview_chart_style", "line") or "line")
        self._visible_keys: set[str] = {metric.key for metric in self._catalog.metrics}
        self._visible_order: list[str] = [metric.key for metric in self._catalog.metrics]
        self._last_refresh_signature: tuple[Any, ...] | None = None
        self._pending_refresh_signature: tuple[Any, ...] | None = None
        self._refresh_generation = 0
        self._load_in_flight = False
        self._generation_signatures: dict[int, tuple[Any, ...]] = {}
        self._async_loader = None
        self._pending_sprint_names: list[str] = []

        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(8)

        self._hint_label = QLabel(self)
        self._hint_label.setObjectName("BiMetricTrendHint")
        self._hint_label.setWordWrap(True)
        self._hint_label.hide()
        layout.addWidget(self._hint_label, 0)

        self._prefix_label = QLabel(self)
        self._prefix_label.setObjectName("BiMetricTrendPrefix")
        self._prefix_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self._prefix_label.setMinimumHeight(40)
        self._prefix_label.hide()
        layout.addWidget(self._prefix_label, 0)

        self._grid_host = QWidget(self)
        self._grid = QGridLayout(self._grid_host)
        self._grid.setContentsMargins(0, 0, 0, 0)
        self._grid.setHorizontalSpacing(14)
        self._grid.setVerticalSpacing(14)
        layout.addWidget(self._grid_host, 1)

        self._rebuild_charts()
        self.apply_theme()

    def apply_theme(self) -> None:
        tokens = global_theme_manager.tokens
        self._hint_label.setStyleSheet(
            f"color: {tokens.text_primary}; font-size: 13px; background: transparent; border: none;"
        )
        self._prefix_label.setStyleSheet(bi_metric_trend_prefix_stylesheet())
        for chart in self._charts_by_key.values():
            chart.apply_theme()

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
        self._relayout_charts()

    @property
    def visible_metric_keys(self) -> set[str]:
        return set(self._visible_keys)

    def _grid_columns(self) -> int:
        return max(1, min(self._catalog.grid_columns, 3))

    def _column_unit_width(self) -> float:
        columns = self._grid_columns()
        spacing = float(self._grid.horizontalSpacing())
        width = float(max(1, self._grid_host.width()))
        return (width - spacing * max(0, columns - 1)) / columns

    def _layout_spec_for_metric(self, metric_key: str) -> BiChartLayoutSpec:
        raw = resolve_preview_chart_layout(metric_key, self._chart_layouts)
        fixed_width = raw.get("fixed_width")
        return BiChartLayoutSpec(
            col_span=int(raw.get("col_span", 1) or 1),
            min_height=int(raw.get("min_height", BiMetricLineChart.MIN_CHART_HEIGHT)),
            fixed_width=int(fixed_width) if fixed_width else None,
        ).normalized(columns=self._grid_columns())

    def clear_refresh_signature(self) -> None:
        self._last_refresh_signature = None
        self._pending_refresh_signature = None
        self._load_in_flight = False

    def refresh(self, *, force: bool = False) -> None:
        _ = force
        if self._source_bar is not None:
            self._filter_controller.set_active_bar(self._source_bar)
        if self._trend_source == "work_item":
            self._refresh_work_item_trends()
            return

        project = self._read_project_scope()
        sprints = self._filter_controller.selected_preview_sprints()
        live = self._filter_controller.selected_filters(source_bar=self._source_bar)

        if not self._has_project(project):
            self._show_hint("请先选择项目，再选择要对比的迭代。")
            self._clear_charts("请先选择项目")
            self._last_refresh_signature = None
            self._pending_refresh_signature = None
            self._load_in_flight = False
            return

        if not sprints:
            self._show_hint("请选择一个或多个迭代，横轴将展示所选迭代名称。")
            self._clear_charts("请选择迭代")
            self._last_refresh_signature = None
            self._pending_refresh_signature = None
            self._load_in_flight = False
            return

        created_start = str(live.get("created_start", "") or "").strip()
        created_end = str(live.get("created_end", "") or "").strip()
        owner_uuids = [str(v).strip() for v in (live.get("owner_uuids") or []) if str(v).strip()]
        owner_names = [str(v).strip() for v in (live.get("owner_names") or []) if str(v).strip()]
        refresh_signature = (
            project.get("project_uuid", ""),
            project.get("project_name", ""),
            tuple(
                (item.get("sprint_uuid", ""), item.get("sprint_name", ""))
                for item in sprints
            ),
            created_start,
            created_end,
            tuple(sorted(owner_uuids)),
            tuple(sorted(owner_names)),
        )
        if refresh_signature == self._last_refresh_signature:
            return
        if (
            self._load_in_flight
            and refresh_signature == self._pending_refresh_signature
        ):
            return

        self._hint_label.hide()
        self._pending_sprint_names = [str(item.get("sprint_name", "") or "") for item in sprints]
        self._pending_refresh_signature = refresh_signature
        self._refresh_generation += 1
        generation = self._refresh_generation
        self._generation_signatures[generation] = refresh_signature
        self._load_in_flight = True
        self._ensure_async_loader()
        self._async_loader.load_trends(
            generation,
            "defect",
            {
                "project_uuid": project.get("project_uuid", ""),
                "project_name": project.get("project_name", ""),
                "sprints": [dict(item) for item in sprints],
                "created_start": created_start,
                "created_end": created_end,
                "owner_uuids": list(owner_uuids),
                "owner_names": list(owner_names),
                "catalog": self._catalog,
            },
        )

    def _refresh_work_item_trends(self) -> None:
        project = self._read_project_scope()
        assign_uuids, assign_names = self._filter_controller.resolved_work_item_assignee_filters()
        years = self._filter_controller.selected_work_item_years()
        months = self._filter_controller.selected_work_item_months()

        refresh_signature = (
            "work_item",
            project.get("project_uuid", ""),
            project.get("project_name", ""),
            tuple(assign_uuids),
            tuple(assign_names),
            tuple(years),
            tuple(months),
        )
        if refresh_signature == self._last_refresh_signature:
            return
        if self._load_in_flight and refresh_signature == self._pending_refresh_signature:
            return

        self._hint_label.hide()
        self._pending_refresh_signature = refresh_signature
        self._refresh_generation += 1
        generation = self._refresh_generation
        self._generation_signatures[generation] = refresh_signature
        self._load_in_flight = True
        self._ensure_async_loader()
        self._async_loader.load_trends(
            generation,
            "work_item",
            {
                "project_uuid": project.get("project_uuid", ""),
                "project_name": project.get("project_name", ""),
                "assign_uuids": list(assign_uuids),
                "assign_names": list(assign_names),
                "years": list(years),
                "months": list(months),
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
        self._generation_signatures.pop(int(generation), None)
        if int(generation) != self._refresh_generation:
            if self._refresh_generation not in self._generation_signatures:
                self._load_in_flight = False
            return
        self._load_in_flight = False
        self._show_hint(f"加载失败：{message}")
        self._clear_charts("加载失败")

    def _on_trends_async_loaded(self, generation: int, series_list: object) -> None:
        loaded_signature = self._generation_signatures.pop(int(generation), None)
        is_current = int(generation) == self._refresh_generation
        signature_still_wanted = (
            loaded_signature is not None
            and loaded_signature == self._pending_refresh_signature
        )
        if not is_current and not signature_still_wanted:
            if self._refresh_generation not in self._generation_signatures:
                self._load_in_flight = False
            return
        if is_current or self._refresh_generation not in self._generation_signatures:
            self._load_in_flight = False
        if not isinstance(series_list, list):
            return
        if self._trend_source == "work_item":
            self._prefix_label.hide()
            for chart in self._charts_by_key.values():
                chart.set_show_x_prefix(True)
            self._apply_series(series_list)
            if is_current or signature_still_wanted:
                self._last_refresh_signature = loaded_signature or self._pending_refresh_signature
            return
        sprint_names = list(self._pending_sprint_names)
        prefix, _ = _compress_sprint_labels(sprint_names)
        self._update_shared_prefix(prefix)
        self._apply_series(series_list)
        if is_current or signature_still_wanted:
            self._last_refresh_signature = loaded_signature or self._pending_refresh_signature

    def _update_shared_prefix(self, prefix: str) -> None:
        normalized = str(prefix or "").strip()
        if normalized:
            self._prefix_label.setText(normalized)
            self._prefix_label.show()
            show_on_card = False
        else:
            self._prefix_label.hide()
            show_on_card = True
        for chart in self._charts_by_key.values():
            chart.set_show_x_prefix(show_on_card)

    def _rebuild_charts(self) -> None:
        while self._grid.count():
            item = self._grid.takeAt(0)
            widget = item.widget()
            if widget is not None:
                widget.deleteLater()
        self._charts_by_key.clear()
        self._hosts_by_key.clear()

        columns = self._grid_columns()
        for col in range(columns):
            self._grid.setColumnStretch(col, 1)
        for definition in self._catalog.metrics:
            chart = BiMetricLineChart(self._grid_host, metric_key=definition.key)
            chart.set_series(
                title=definition.title,
                hint=definition.hint,
                threshold_hint=definition.threshold_hint,
                value_format=definition.format,
                points=[],
                empty_message="暂无数据",
            )
            self._charts_by_key[definition.key] = chart
            chart.set_chart_style(
                self._chart_style_for_metric(definition.key),
                emit=False,
            )
            chart.chart_style_changed.connect(
                lambda style, metric_key=definition.key: self._on_chart_style_changed(metric_key, style)
            )
            host = BiMetricChartCardHost(
                chart,
                metric_key=definition.key,
                column_unit_width=self._column_unit_width,
                columns=columns,
                parent=self._grid_host,
            )
            host.apply_layout_spec(self._layout_spec_for_metric(definition.key))
            host.layout_changed.connect(self._on_chart_layout_changed)
            self._hosts_by_key[definition.key] = host
        self._relayout_charts()

    def _relayout_charts(self) -> None:
        while self._grid.count():
            item = self._grid.takeAt(0)
            widget = item.widget()
            if widget is not None:
                self._grid.removeWidget(widget)

        columns = self._grid_columns()
        metrics_by_key = {definition.key: definition for definition in self._catalog.metrics}
        visible_metrics = [
            metrics_by_key[key]
            for key in self._visible_order
            if key in self._visible_keys and key in metrics_by_key
        ]
        placement_items = [
            (definition.key, self._layout_spec_for_metric(definition.key).col_span)
            for definition in visible_metrics
        ]
        placements = compute_grid_placements(placement_items, columns=columns)

        for definition in visible_metrics:
            host = self._hosts_by_key.get(definition.key)
            if host is None:
                continue
            host.apply_layout_spec(self._layout_spec_for_metric(definition.key))
            host.show()
            row, col, col_span = placements.get(definition.key, (0, 0, 1))
            self._grid.addWidget(
                host,
                row,
                col,
                1,
                col_span,
                Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignTop,
            )
            host.chart.repaint()

        for key, host in self._hosts_by_key.items():
            if key not in self._visible_keys:
                host.hide()

        for col in range(columns):
            self._grid.setColumnStretch(col, 1)
        row_count = max(
            1,
            max((placement[0] for placement in placements.values()), default=0) + 1,
        )
        for row in range(row_count):
            self._grid.setRowStretch(row, 0)

    def _chart_style_for_metric(self, metric_key: str) -> str:
        return resolve_preview_chart_style(
            metric_key,
            self._chart_styles,
            legacy_style=self._legacy_chart_style,
        )

    def _apply_series(self, series_list: list[BiMetricTrendSeries]) -> None:
        for series in series_list:
            chart = self._charts_by_key.get(series.definition.key)
            if chart is None:
                continue
            points = [(point.sprint_name, point.value) for point in series.points]
            has_values = any(value is not None for _, value in points)
            chart.set_series(
                title=series.definition.title,
                hint=series.definition.hint,
                threshold_hint=series.definition.threshold_hint,
                value_format=series.definition.format,
                points=points,
                empty_message="暂无数据" if has_values else series.definition.placeholder,
                force_redraw=True,
            )

    def _clear_charts(self, message: str) -> None:
        self._prefix_label.hide()
        for chart in self._charts_by_key.values():
            chart.set_show_x_prefix(True)
        for definition in self._catalog.metrics:
            chart = self._charts_by_key.get(definition.key)
            if chart is None:
                continue
            chart.set_series(
                title=definition.title,
                hint=definition.hint,
                threshold_hint=definition.threshold_hint,
                value_format=definition.format,
                points=[],
                empty_message=message,
                force_redraw=True,
            )

    def _show_hint(self, message: str) -> None:
        self._hint_label.setText(message)
        self._hint_label.show()

    def _on_chart_style_changed(self, metric_key: str, style: str) -> None:
        normalized = _normalize_preview_chart_style(style)
        token = str(metric_key or "").strip()
        if not token:
            return
        if self._chart_styles.get(token) == normalized:
            return
        self._chart_styles[token] = normalized
        save_bi_preview_metric_chart_style(metric_key=token, chart_style=normalized)

    def _on_chart_layout_changed(
        self,
        metric_key: str,
        col_span: int,
        min_height: int,
        fixed_width: int = 0,
    ) -> None:
        token = str(metric_key or "").strip()
        if not token:
            return
        width_value = int(fixed_width) if int(fixed_width) > 0 else None
        spec = BiChartLayoutSpec(
            col_span=col_span,
            min_height=min_height,
            fixed_width=width_value,
        ).normalized(columns=self._grid_columns())
        next_layout: dict[str, int] = {
            "col_span": spec.col_span,
            "min_height": spec.min_height,
        }
        if spec.fixed_width is not None:
            next_layout["fixed_width"] = spec.fixed_width
        if self._chart_layouts.get(token) == next_layout:
            return
        self._chart_layouts[token] = next_layout
        save_bi_preview_metric_chart_layout(
            metric_key=token,
            col_span=spec.col_span,
            min_height=spec.min_height,
            fixed_width=spec.fixed_width,
        )
        self._relayout_charts()

    def _read_project_scope(self) -> dict[str, str]:
        if self._trend_source == "work_item":
            return self._filter_controller.selected_work_item_project()
        return self._filter_controller.selected_preview_project()

    @staticmethod
    def _has_project(project: dict[str, str]) -> bool:
        return bool(str(project.get("project_uuid", "") or "").strip()) or bool(
            str(project.get("project_name", "") or "").strip()
        )
