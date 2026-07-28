"""BI metrics / trend loads off the UI thread."""

from __future__ import annotations

from typing import Any, Dict, Literal

from PyQt6.QtCore import QObject, QRunnable, pyqtSignal

from components.bi.bi_metric_types import BiMetricCatalog


class BiMetricsLoadSignals(QObject):
    metrics_loaded = pyqtSignal(int, object)  # generation, values dict
    trends_loaded = pyqtSignal(int, object)  # generation, series list
    error = pyqtSignal(int, str)  # generation, message


class BiMetricsLoadTask(QRunnable):
    def __init__(
        self,
        generation: int,
        filters: Dict[str, str],
        catalog: BiMetricCatalog,
        signals: BiMetricsLoadSignals,
    ) -> None:
        super().__init__()
        self.generation = generation
        self.filters = dict(filters or {})
        self.catalog = catalog
        self.signals = signals

    def run(self) -> None:
        try:
            from components.bi.bi_metrics_resolver import resolve_bi_metrics

            values = resolve_bi_metrics(self.filters, self.catalog)
            self.signals.metrics_loaded.emit(self.generation, values)
        except Exception as exc:
            self.signals.error.emit(self.generation, str(exc))


class BiTrendsLoadTask(QRunnable):
    def __init__(
        self,
        generation: int,
        trend_source: Literal["defect", "work_item", "escape_quarter"],
        kwargs: Dict[str, Any],
        signals: BiMetricsLoadSignals,
    ) -> None:
        super().__init__()
        self.generation = generation
        self.trend_source = trend_source
        # 深拷贝列表字段，避免主线程后续改筛选污染在飞任务
        copied: Dict[str, Any] = {}
        for key, value in dict(kwargs or {}).items():
            if isinstance(value, list):
                copied[key] = [dict(item) if isinstance(item, dict) else item for item in value]
            else:
                copied[key] = value
        self.kwargs = copied
        self.signals = signals

    def run(self) -> None:
        try:
            if self.trend_source == "work_item":
                from components.bi.bi_work_item_trend_data import resolve_bi_work_item_trends

                series = resolve_bi_work_item_trends(**self.kwargs)
            elif self.trend_source == "escape_quarter":
                from components.bi.bi_metric_trend_data import resolve_bi_escape_rate_quarter_trends

                kwargs = dict(self.kwargs)
                catalog = kwargs.pop("catalog", None)
                series = resolve_bi_escape_rate_quarter_trends(**kwargs, catalog=catalog)
            else:
                from components.bi.bi_metric_trend_data import resolve_bi_metric_trends

                series = resolve_bi_metric_trends(**self.kwargs)
            self.signals.trends_loaded.emit(self.generation, series)
        except Exception as exc:
            self.signals.error.emit(self.generation, str(exc))


class BiMetricsAsyncLoader(QObject):
    metrics_loaded = pyqtSignal(int, object)
    trends_loaded = pyqtSignal(int, object)
    error = pyqtSignal(int, str)

    def __init__(self, parent: QObject | None = None) -> None:
        super().__init__(parent)
        from PyQt6.QtCore import Qt

        self._signals = BiMetricsLoadSignals(self)
        self._signals.metrics_loaded.connect(
            self.metrics_loaded,
            Qt.ConnectionType.QueuedConnection,
        )
        self._signals.trends_loaded.connect(
            self.trends_loaded,
            Qt.ConnectionType.QueuedConnection,
        )
        self._signals.error.connect(
            self.error,
            Qt.ConnectionType.QueuedConnection,
        )

    def shutdown(self) -> None:
        for name in ("metrics_loaded", "trends_loaded", "error"):
            signal = getattr(self, name, None)
            if signal is not None:
                try:
                    signal.disconnect()
                except (TypeError, RuntimeError):
                    pass
            inner = getattr(self._signals, name, None)
            if inner is not None:
                try:
                    inner.disconnect()
                except (TypeError, RuntimeError):
                    pass

    def load_metrics(
        self,
        generation: int,
        filters: Dict[str, str],
        catalog: BiMetricCatalog,
    ) -> None:
        from components.alm.http.alm_task_scheduler import TaskPriority, TaskType, resolve_alm_task_scheduler

        task = BiMetricsLoadTask(generation, filters, catalog, self._signals)
        resolve_alm_task_scheduler(self).schedule(
            task,
            priority=TaskPriority.HIGH,
            task_type=TaskType.DB_LOAD,
            merge_key="bi_metrics_refresh",
        )

    def load_trends(
        self,
        generation: int,
        trend_source: Literal["defect", "work_item", "escape_quarter"],
        kwargs: Dict[str, Any],
    ) -> None:
        from components.alm.http.alm_task_scheduler import TaskPriority, TaskType, resolve_alm_task_scheduler

        task = BiTrendsLoadTask(generation, trend_source, kwargs, self._signals)
        resolve_alm_task_scheduler(self).schedule(
            task,
            priority=TaskPriority.HIGH,
            task_type=TaskType.DB_LOAD,
            merge_key=f"bi_trends_{trend_source}",
        )
