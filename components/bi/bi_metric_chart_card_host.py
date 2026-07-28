"""BI 趋势图卡片容器：右下角拖拽调整宽度（列跨度）与高度。"""

from __future__ import annotations

from typing import Callable

from PyQt6.QtCore import Qt, QPoint, QSize, pyqtSignal
from PyQt6.QtGui import QColor, QMouseEvent, QPainter, QPen
from PyQt6.QtWidgets import QFrame, QSizePolicy, QVBoxLayout, QWidget, QWIDGETSIZE_MAX

from components.bi.bi_metric_chart_layout import (
    MAX_CHART_HEIGHT,
    MIN_CHART_HEIGHT,
    MIN_CHART_WIDTH,
    BiChartLayoutSpec,
    col_span_for_width,
    span_width_for_columns,
)
from components.bi.bi_metric_line_chart import BiMetricLineChart
from components.alm.theme_bridge import global_theme_manager


class _ChartResizeGrip(QWidget):
    GRIP_SIZE = 18

    def __init__(self, host: "BiMetricChartCardHost") -> None:
        super().__init__(host)
        self._host = host
        self.setFixedSize(self.GRIP_SIZE, self.GRIP_SIZE)
        self.setCursor(Qt.CursorShape.SizeFDiagCursor)
        self.setToolTip("拖动调整卡片大小")
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, False)

    def paintEvent(self, _event) -> None:  # noqa: N802
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        tokens = global_theme_manager.tokens
        color = QColor(tokens.alm_filter_label if not global_theme_manager.is_dark else tokens.text_primary)
        if self.underMouse() or self._host.is_resizing():
            color = QColor(tokens.accent)
        pen = QPen(color, 1.6)
        painter.setPen(pen)
        offset = 4
        for index in range(3):
            shift = index * 4
            painter.drawLine(
                self.width() - offset - shift,
                self.height() - offset,
                self.width() - offset,
                self.height() - offset - shift,
            )
        painter.end()

    def mousePressEvent(self, event: QMouseEvent | None) -> None:  # noqa: N802
        if event is not None and event.button() == Qt.MouseButton.LeftButton:
            self._host.begin_resize(event.globalPosition().toPoint())
            event.accept()
            return
        super().mousePressEvent(event)

    def mouseMoveEvent(self, event: QMouseEvent | None) -> None:  # noqa: N802
        if event is not None and self._host.is_resizing():
            self._host.update_resize(event.globalPosition().toPoint())
            event.accept()
            return
        super().mouseMoveEvent(event)

    def mouseReleaseEvent(self, event: QMouseEvent | None) -> None:  # noqa: N802
        if event is not None and event.button() == Qt.MouseButton.LeftButton and self._host.is_resizing():
            self._host.finish_resize()
            event.accept()
            return
        super().mouseReleaseEvent(event)


class BiMetricChartCardHost(QFrame):
    """包装 BiMetricLineChart，提供右下角拖拽改尺寸。"""

    layout_changed = pyqtSignal(str, int, int, int)

    GRID_HORIZONTAL_SPACING = 14.0

    def __init__(
        self,
        chart: BiMetricLineChart,
        *,
        metric_key: str,
        column_unit_width: Callable[[], float],
        columns: int = 3,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self.setObjectName("BiMetricChartCardHost")
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, False)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)

        self._chart = chart
        self._metric_key = str(metric_key or chart.metric_key() or "").strip()
        self._column_unit_width = column_unit_width
        self._columns = max(1, min(3, int(columns)))
        self._layout_spec = BiChartLayoutSpec()
        self._resizing = False
        self._resize_origin_global = QPoint()
        self._resize_origin_size = QSize()

        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)
        layout.addWidget(chart, 1)

        self._grip = _ChartResizeGrip(self)
        self._grip.raise_()
        self.apply_layout_spec(self._layout_spec)

    @property
    def chart(self) -> BiMetricLineChart:
        return self._chart

    @property
    def metric_key(self) -> str:
        return self._metric_key

    def layout_spec(self) -> BiChartLayoutSpec:
        return self._layout_spec

    def is_resizing(self) -> bool:
        return self._resizing

    def apply_layout_spec(self, spec: BiChartLayoutSpec) -> None:
        normalized = spec.normalized(columns=self._columns)
        self._layout_spec = normalized
        height = normalized.min_height
        self._chart.setMinimumHeight(height)
        self.setMinimumHeight(height)
        self.setMaximumHeight(height)
        self.setFixedHeight(height)

        if normalized.fixed_width is not None:
            self.setSizePolicy(QSizePolicy.Policy.Fixed, QSizePolicy.Policy.Fixed)
            self.setFixedWidth(normalized.fixed_width)
        else:
            self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
            self.setMinimumWidth(0)
            self.setMaximumWidth(QWIDGETSIZE_MAX)
        self.updateGeometry()

    def begin_resize(self, global_pos: QPoint) -> None:
        self._resizing = True
        self._resize_origin_global = QPoint(global_pos)
        self._resize_origin_size = QSize(self.width(), self.height())
        self.setSizePolicy(QSizePolicy.Policy.Fixed, QSizePolicy.Policy.Fixed)
        self.setFixedSize(self._resize_origin_size)
        self.grabMouse()
        self._grip.update()

    def update_resize(self, global_pos: QPoint) -> None:
        if not self._resizing:
            return
        delta = global_pos - self._resize_origin_global
        unit = max(MIN_CHART_WIDTH, float(self._column_unit_width()))
        max_width = unit * self._columns + max(0, self._columns - 1) * self.GRID_HORIZONTAL_SPACING
        new_width = int(
            max(
                MIN_CHART_WIDTH,
                min(int(max_width), self._resize_origin_size.width() + delta.x()),
            )
        )
        new_height = int(
            max(
                MIN_CHART_HEIGHT,
                min(MAX_CHART_HEIGHT, self._resize_origin_size.height() + delta.y()),
            )
        )
        self.setFixedSize(new_width, new_height)
        self._chart.setMinimumHeight(new_height)

    def finish_resize(self) -> None:
        if not self._resizing:
            return
        self._resizing = False
        if self.mouseGrabber() is self:
            self.releaseMouse()
        width = self.width()
        height = self.height()
        unit = self._column_unit_width()
        col_span = col_span_for_width(
            width,
            column_unit_width=unit,
            columns=self._columns,
        )
        min_height = max(MIN_CHART_HEIGHT, min(MAX_CHART_HEIGHT, height))
        natural_width = span_width_for_columns(
            col_span,
            column_unit_width=unit,
            columns=self._columns,
            horizontal_spacing=self.GRID_HORIZONTAL_SPACING,
        )
        fixed_width: int | None = None
        if width < natural_width - 8:
            fixed_width = max(MIN_CHART_WIDTH, width)

        spec = BiChartLayoutSpec(
            col_span=col_span,
            min_height=min_height,
            fixed_width=fixed_width,
        )
        self.apply_layout_spec(spec)
        if self._metric_key:
            self.layout_changed.emit(
                self._metric_key,
                col_span,
                min_height,
                fixed_width or 0,
            )
        self._grip.update()

    def mouseMoveEvent(self, event: QMouseEvent | None) -> None:  # noqa: N802
        if event is not None and self._resizing:
            self.update_resize(event.globalPosition().toPoint())
            event.accept()
            return
        super().mouseMoveEvent(event)

    def mouseReleaseEvent(self, event: QMouseEvent | None) -> None:  # noqa: N802
        if event is not None and event.button() == Qt.MouseButton.LeftButton and self._resizing:
            self.finish_resize()
            event.accept()
            return
        super().mouseReleaseEvent(event)

    def resizeEvent(self, event) -> None:  # noqa: N802
        super().resizeEvent(event)
        margin = 2
        self._grip.move(
            max(0, self.width() - self._grip.width() - margin),
            max(0, self.height() - self._grip.height() - margin),
        )
