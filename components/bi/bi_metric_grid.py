"""BI 指标卡片网格。"""

from __future__ import annotations

from PyQt6.QtCore import pyqtSignal
from PyQt6.QtWidgets import QFrame, QGridLayout, QVBoxLayout, QSizePolicy, QWidget

from components.bi.bi_formula_panel import BiFormulaPanel
from components.bi.bi_metric_card import BiMetricCard
from components.bi.bi_metric_catalog import load_bi_metric_catalog
from components.bi.bi_metric_styles import bi_metric_grid_stylesheet
from components.bi.bi_metric_types import BiMetricCatalog, BiMetricValue
from components.alm.ui.ui_debounce import UiDebounceTimer


class BiMetricGrid(QFrame):
    """可配置列数的指标卡片区；随筛选条件刷新。"""

    metrics_refreshed = pyqtSignal()

    def __init__(
        self,
        parent: QWidget | None = None,
        *,
        catalog: BiMetricCatalog | None = None,
    ) -> None:
        super().__init__(parent)
        self.setObjectName("BiMetricGrid")
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        self._catalog = catalog or load_bi_metric_catalog()
        self._cards_by_key: dict[str, BiMetricCard] = {}
        self._current_filters: dict[str, str] = {}
        self._current_values: dict[str, BiMetricValue] = {}
        self._visible_keys: set[str] = {metric.key for metric in self._catalog.metrics}
        self._visible_order: list[str] = [metric.key for metric in self._catalog.metrics]
        self._refresh_generation = 0
        self._async_loader = None
        self._pending_filters: dict[str, str] = {}
        self._refresh_debounce = UiDebounceTimer(
            self,
            self._flush_refresh_metrics,
            delay_ms=250,
        )

        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.setSpacing(12)

        self._grid_host = QFrame(self)
        self._grid_host.setObjectName("BiMetricGridHost")
        self._layout = QGridLayout(self._grid_host)
        self._layout.setContentsMargins(0, 0, 0, 0)
        outer.addWidget(self._grid_host, 0)

        self._formula_panel = BiFormulaPanel(self)
        outer.addWidget(self._formula_panel, 0)
        self._rebuild_cards()
        self.apply_theme()

    def apply_theme(self) -> None:
        self.setStyleSheet(bi_metric_grid_stylesheet())
        for card in self._cards_by_key.values():
            card.apply_theme()
        self._formula_panel.apply_theme()

    def reload_catalog(self) -> None:
        """重新读取 bi_config metrics 并重建卡片。"""
        visible = set(self._visible_keys)
        self._catalog = load_bi_metric_catalog()
        self._rebuild_cards()
        if visible:
            self.apply_metric_visibility(visible)
        self._formula_panel.reload_catalog(self._catalog)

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
        self._relayout_cards()

    def set_values(self, values: dict[str, BiMetricValue]) -> None:
        for key, card in self._cards_by_key.items():
            definition = self._catalog.metric_by_key(key)
            placeholder = definition.placeholder if definition is not None else "—"
            card.set_value(
                values.get(
                    key,
                    BiMetricValue(display=placeholder, pending=True, tooltip="指标计算待接入"),
                )
            )

    def refresh_metrics(
        self,
        filters: dict[str, str],
        *,
        force: bool = False,
    ) -> dict[str, BiMetricValue]:
        self._pending_filters = dict(filters or {})
        self._current_filters = dict(self._pending_filters)
        if force:
            self._refresh_debounce.cancel()
            self._flush_refresh_metrics()
        else:
            self._refresh_debounce.schedule()
        return dict(self._current_values)

    def _flush_refresh_metrics(self) -> None:
        filters = dict(self._pending_filters)
        self._current_filters = filters
        self._refresh_generation += 1
        generation = self._refresh_generation
        if self._async_loader is None:
            from components.bi.bi_metrics_async import BiMetricsAsyncLoader

            self._async_loader = BiMetricsAsyncLoader(parent=self)
            self._async_loader.metrics_loaded.connect(self._on_metrics_async_loaded)
        self._async_loader.load_metrics(generation, filters, self._catalog)

    def _on_metrics_async_loaded(self, generation: int, values: object) -> None:
        if int(generation) != self._refresh_generation:
            return
        if not isinstance(values, dict):
            return
        self._current_values = dict(values)
        self.set_values(self._current_values)
        self.metrics_refreshed.emit()

    @property
    def visible_metric_keys(self) -> set[str]:
        return set(self._visible_keys)

    @property
    def current_metric_values(self) -> dict[str, BiMetricValue]:
        return dict(self._current_values)

    @property
    def current_filters(self) -> dict[str, str]:
        return dict(self._current_filters)

    def _on_metric_value_clicked(self, metric_key: str) -> None:
        from components.bi.bi_defect_list_dialog import open_bi_metric_defect_list_dialog

        definition = self._catalog.metric_by_key(metric_key)
        title = definition.label_text if definition is not None else metric_key
        open_bi_metric_defect_list_dialog(
            self.window(),
            metric_key=metric_key,
            metric_title=title,
            filters=self._current_filters,
        )

    def _rebuild_cards(self) -> None:
        while self._layout.count():
            item = self._layout.takeAt(0)
            widget = item.widget()
            if widget is not None:
                widget.deleteLater()
        self._cards_by_key.clear()

        columns = max(1, self._catalog.grid_columns)
        spacing = self._catalog.card_spacing
        self._layout.setHorizontalSpacing(spacing)
        self._layout.setVerticalSpacing(spacing)

        for definition in self._catalog.metrics:
            card = BiMetricCard(
                definition,
                self._grid_host,
                min_height=self._catalog.card_min_height,
            )
            self._cards_by_key[definition.key] = card
            card.value_clicked.connect(self._on_metric_value_clicked)

        self._relayout_cards()

    def _relayout_cards(self) -> None:
        while self._layout.count():
            item = self._layout.takeAt(0)
            widget = item.widget()
            if widget is not None:
                self._layout.removeWidget(widget)

        columns = max(1, self._catalog.grid_columns)
        metrics_by_key = {definition.key: definition for definition in self._catalog.metrics}
        visible_metrics = [
            metrics_by_key[key]
            for key in self._visible_order
            if key in self._visible_keys and key in metrics_by_key
        ]
        for index, definition in enumerate(visible_metrics):
            card = self._cards_by_key.get(definition.key)
            if card is None:
                continue
            card.show()
            row = index // columns
            col = index % columns
            self._layout.addWidget(card, row, col)

        for key, card in self._cards_by_key.items():
            if key not in self._visible_keys:
                card.hide()

        for col in range(columns):
            self._layout.setColumnStretch(col, 1)

        self._formula_panel.reload_catalog(self._catalog)
