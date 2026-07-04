"""BI 指标可见性悬浮菜单：拖拽排序 + 复选框 + 指标名称。"""

from __future__ import annotations

from collections.abc import Callable

from PyQt6.QtCore import QObject, QPoint, Qt, pyqtSignal, QTimer
from PyQt6.QtGui import QColor, QMouseEvent, QPainter, QPen
from PyQt6.QtWidgets import QFrame, QHBoxLayout, QLabel, QScrollArea, QVBoxLayout, QWidget

from components.bi.bi_metric_styles import bi_metric_visibility_popup_stylesheet
from components.bi.bi_metric_types import BiMetricDefinition
from components.common.cursor_helper import apply_pointer_cursor
from components.common.filter_checkbox import FilterCheckBox
from utils.theme_manager import global_theme_manager


class _DragHandleLabel(QLabel):
    """行左侧拖拽手柄。"""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setFixedSize(16, 20)
        self.setCursor(Qt.CursorShape.OpenHandCursor)
        self.setToolTip("拖动排序")
        self._pressed = False

    def set_pressed(self, pressed: bool) -> None:
        self._pressed = bool(pressed)
        self.setCursor(
            Qt.CursorShape.ClosedHandCursor
            if self._pressed
            else Qt.CursorShape.OpenHandCursor
        )
        self.update()

    def paintEvent(self, _event) -> None:  # noqa: N802
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        tokens = global_theme_manager.tokens
        color = QColor(tokens.alm_filter_label if not global_theme_manager.is_dark else tokens.text_primary)
        if self._pressed or self.underMouse():
            color = QColor(tokens.accent)
        pen = QPen(color, 1.6, Qt.PenStyle.SolidLine)
        painter.setPen(pen)
        center_x = self.width() // 2
        for offset in (-4, 0, 4):
            painter.drawLine(center_x - 4, 6 + offset, center_x + 4, 6 + offset)
        painter.end()


class _DropIndicatorLine(QFrame):
    """拖拽时的蓝色插入位置指示线。"""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("BiMetricDropIndicator")
        self.setFixedHeight(2)
        self.hide()


class _DragGhostLabel(QLabel):
    """跟随鼠标的拖拽预览标签。"""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("BiMetricDragGhost")
        self.hide()


class _BiMetricVisibilityRow(QFrame):
    toggled = pyqtSignal(bool)

    def __init__(
        self,
        metric: BiMetricDefinition,
        *,
        checked: bool,
        popup: "BiMetricVisibilityPopup",
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self.setObjectName("BiMetricVisibilityRow")
        self._metric_key = metric.key
        self._popup = popup

        row = QHBoxLayout(self)
        row.setContentsMargins(4, 6, 10, 6)
        row.setSpacing(8)

        self._drag_handle = _DragHandleLabel(self)
        self._drag_handle.installEventFilter(popup)
        row.addWidget(self._drag_handle, 0, Qt.AlignmentFlag.AlignVCenter)

        self._checkbox = FilterCheckBox("", self)
        self._checkbox.setChecked(checked)
        self._checkbox.stateChanged.connect(
            lambda _state: self.toggled.emit(self._checkbox.isChecked())
        )
        row.addWidget(self._checkbox, 0, Qt.AlignmentFlag.AlignVCenter)

        self._title_label = QLabel(metric.title, self)
        self._title_label.setObjectName("BiMetricVisibilityTitle")
        self._title_label.setWordWrap(True)
        row.addWidget(self._title_label, 1, Qt.AlignmentFlag.AlignVCenter)
        apply_pointer_cursor(self, recursive=True)
        self.apply_theme()

    def metric_key(self) -> str:
        return self._metric_key

    def is_checked(self) -> bool:
        return self._checkbox.isChecked()

    def set_checked(self, checked: bool) -> None:
        self._checkbox.blockSignals(True)
        self._checkbox.setChecked(checked)
        self._checkbox.blockSignals(False)

    def set_drag_highlight(self, active: bool) -> None:
        self.setProperty("drag_target", "true" if active else "false")
        self.style().unpolish(self)
        self.style().polish(self)

    def set_dragging(self, active: bool) -> None:
        self.setProperty("dragging", "true" if active else "false")
        self._drag_handle.set_pressed(active)
        self.style().unpolish(self)
        self.style().polish(self)
        self.update()

    def apply_theme(self) -> None:
        self._checkbox.apply_theme(contrast_popup=True)
        self._drag_handle.update()

    def mousePressEvent(self, event: QMouseEvent | None) -> None:  # noqa: N802
        if event is not None and event.button() == Qt.MouseButton.LeftButton:
            local = event.position().toPoint()
            if not self._checkbox.geometry().contains(local):
                if not self._drag_handle.geometry().contains(local):
                    self._checkbox.toggle()
            event.accept()
            return
        super().mousePressEvent(event)


class BiMetricVisibilityPopup(QFrame):
    ROW_HEIGHT = 34
    HEADER_HEIGHT = 28
    MAX_VISIBLE_ROWS = 8
    _active_instances: list["BiMetricVisibilityPopup"] = []

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent, Qt.WindowType.Popup | Qt.WindowType.FramelessWindowHint)
        self.setObjectName("BiMetricVisibilityPopup")
        self._anchor: QWidget | None = None
        self._rows: dict[str, _BiMetricVisibilityRow] = {}
        self._metrics_by_key: dict[str, BiMetricDefinition] = {}
        self._ordered_keys: list[str] = []
        self._on_toggle: Callable[[str, bool], bool] | None = None
        self._on_reorder: Callable[[list[str]], None] | None = None
        self._dragging_key: str | None = None
        self._drag_target_key: str | None = None
        self._drag_global_pos = QPoint()
        self._auto_scroll_timer = QTimer(self)
        self._auto_scroll_timer.setInterval(16)
        self._auto_scroll_timer.timeout.connect(self._auto_scroll_tick)
        BiMetricVisibilityPopup._active_instances.append(self)
        self.destroyed.connect(self._on_destroyed)

        outer = QVBoxLayout(self)
        outer.setContentsMargins(8, 8, 8, 8)
        outer.setSpacing(6)

        self._header_label = QLabel("指标显示", self)
        self._header_label.setObjectName("BiMetricVisibilityHeader")
        outer.addWidget(self._header_label, 0)

        self._scroll = QScrollArea(self)
        self._scroll.setObjectName("BiMetricVisibilityScroll")
        self._scroll.setWidgetResizable(True)
        self._scroll.setFrameShape(QFrame.Shape.NoFrame)
        self._scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self._scroll.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAsNeeded)
        outer.addWidget(self._scroll, 1)

        self._list_host = QWidget(self._scroll)
        self._list_host.setObjectName("BiMetricVisibilityList")
        self._list_layout = QVBoxLayout(self._list_host)
        self._list_layout.setContentsMargins(0, 0, 0, 0)
        self._list_layout.setSpacing(2)
        self._scroll.setWidget(self._list_host)

        self._drop_indicator = _DropIndicatorLine(self._list_host)
        self._drag_ghost = _DragGhostLabel(self)
        self.apply_theme()

    @classmethod
    def instances(cls) -> list["BiMetricVisibilityPopup"]:
        return [item for item in cls._active_instances if item is not None]

    def _on_destroyed(self, *_args) -> None:
        try:
            BiMetricVisibilityPopup._active_instances.remove(self)
        except ValueError:
            pass

    def apply_theme(self) -> None:
        self.setStyleSheet(bi_metric_visibility_popup_stylesheet())
        for row in self._rows.values():
            row.apply_theme()

    def open_with_metrics(
        self,
        anchor: QWidget,
        metrics: list[BiMetricDefinition],
        visible_keys: set[str],
        *,
        on_toggle: Callable[[str, bool], bool],
        on_reorder: Callable[[list[str]], None] | None = None,
    ) -> None:
        self._anchor = anchor
        self._on_toggle = on_toggle
        self._on_reorder = on_reorder
        self._metrics_by_key = {metric.key: metric for metric in metrics}
        self._ordered_keys = [metric.key for metric in metrics]
        self._rebuild_rows(metrics, visible_keys)
        self._resize_to_content(len(metrics))
        self._show_below_anchor()
        self.show()

    def set_metric_checked(self, metric_key: str, checked: bool) -> None:
        row = self._rows.get(metric_key)
        if row is None:
            return
        row.set_checked(checked)

    def mouseMoveEvent(self, event: QMouseEvent | None) -> None:  # noqa: N802
        if self._dragging_key and event is not None:
            self._update_drag(event.globalPosition().toPoint())
            event.accept()
            return
        super().mouseMoveEvent(event)

    def mouseReleaseEvent(self, event: QMouseEvent | None) -> None:  # noqa: N802
        if (
            self._dragging_key
            and event is not None
            and event.button() == Qt.MouseButton.LeftButton
        ):
            self._finish_drag()
            event.accept()
            return
        super().mouseReleaseEvent(event)

    def eventFilter(self, watched: QObject, event) -> bool:  # type: ignore[override]
        from PyQt6.QtCore import QEvent

        if isinstance(watched, _DragHandleLabel):
            event_type = event.type()
            if event_type == QEvent.Type.MouseButtonPress and isinstance(event, QMouseEvent):
                if event.button() == Qt.MouseButton.LeftButton:
                    row = watched.parent()
                    if isinstance(row, _BiMetricVisibilityRow):
                        self._begin_drag(row.metric_key())
                    return True
            if event_type == QEvent.Type.MouseMove and isinstance(event, QMouseEvent):
                if self._dragging_key:
                    self._update_drag(event.globalPosition().toPoint())
                    return True
            if event_type == QEvent.Type.MouseButtonRelease and isinstance(event, QMouseEvent):
                if event.button() == Qt.MouseButton.LeftButton and self._dragging_key:
                    self._finish_drag()
                    return True
        if self._dragging_key and event.type() in {
            QEvent.Type.MouseMove,
            QEvent.Type.MouseButtonRelease,
        }:
            if isinstance(event, QMouseEvent):
                if event.type() == QEvent.Type.MouseMove:
                    self._update_drag(event.globalPosition().toPoint())
                    return True
                if event.button() == Qt.MouseButton.LeftButton:
                    self._finish_drag()
                    return True
        return super().eventFilter(watched, event)

    def _begin_drag(self, metric_key: str) -> None:
        self._dragging_key = metric_key
        self._drag_target_key = None
        row = self._rows.get(metric_key)
        if row is not None:
            row.set_dragging(True)
            metric = self._metrics_by_key.get(metric_key)
            title = metric.title if metric is not None else metric_key
            self._drag_ghost.setText(title)
            self._drag_ghost.adjustSize()
            self._drag_ghost.show()
            self._drag_ghost.raise_()
        self._drop_indicator.hide()
        self.grabMouse()
        self.setCursor(Qt.CursorShape.ClosedHandCursor)
        self._auto_scroll_timer.start()

    def _row_at_global_y(self, global_y: int) -> _BiMetricVisibilityRow | None:
        matched: _BiMetricVisibilityRow | None = None
        for key in self._ordered_keys:
            row = self._rows.get(key)
            if row is None or not row.isVisible():
                continue
            top = row.mapToGlobal(QPoint(0, 0)).y()
            bottom = top + row.height()
            if top <= global_y <= bottom:
                matched = row
        return matched

    def _reordered_keys_for_drop(self, dragging_key: str, global_y: int) -> list[str] | None:
        if dragging_key not in self._ordered_keys:
            return None
        keys = list(self._ordered_keys)
        from_index = keys.index(dragging_key)

        target_row = self._row_at_global_y(global_y)
        if target_row is None:
            visible_rows = [
                self._rows[key]
                for key in self._ordered_keys
                if key in self._rows and self._rows[key].isVisible()
            ]
            if not visible_rows:
                return None
            first_top = visible_rows[0].mapToGlobal(QPoint(0, 0)).y()
            last = visible_rows[-1]
            last_bottom = last.mapToGlobal(QPoint(0, 0)).y() + last.height()
            if global_y < first_top:
                insert_index = 0
            elif global_y > last_bottom:
                insert_index = len(keys)
            else:
                return None
        else:
            target_key = target_row.metric_key()
            if target_key == dragging_key:
                return None
            target_index = keys.index(target_key)
            top = target_row.mapToGlobal(QPoint(0, 0)).y()
            insert_before = global_y < top + target_row.height() * 0.5
            insert_index = target_index if insert_before else target_index + 1

        keys.pop(from_index)
        if from_index < insert_index:
            insert_index -= 1
        insert_index = max(0, min(len(keys), insert_index))
        keys.insert(insert_index, dragging_key)
        if keys == self._ordered_keys:
            return None
        return keys

    def _update_drag(self, global_pos: QPoint) -> None:
        if not self._dragging_key:
            return
        self._drag_global_pos = QPoint(global_pos)
        ghost_pos = self.mapFromGlobal(global_pos + QPoint(14, 10))
        self._drag_ghost.move(ghost_pos)
        self._drag_ghost.raise_()

        target_row = self._row_at_global_y(global_pos.y())
        target_key = target_row.metric_key() if target_row is not None else None
        if target_key != self._drag_target_key:
            self._drag_target_key = target_key
            for key, row in self._rows.items():
                row.set_drag_highlight(key == target_key and key != self._dragging_key)
        self._update_drop_indicator(global_pos)

    def _update_drop_indicator(self, global_pos: QPoint) -> None:
        global_y = global_pos.y()
        target_row = self._row_at_global_y(global_y)
        line_global_y: int | None = None

        if target_row is not None and target_row.metric_key() != self._dragging_key:
            top_global = target_row.mapToGlobal(QPoint(0, 0))
            insert_before = global_y < top_global.y() + target_row.height() * 0.5
            line_global_y = top_global.y() if insert_before else top_global.y() + target_row.height()
        elif self._dragging_key:
            visible_rows = [
                self._rows[key]
                for key in self._ordered_keys
                if key in self._rows and self._rows[key].isVisible()
            ]
            if visible_rows:
                first_top = visible_rows[0].mapToGlobal(QPoint(0, 0)).y()
                last = visible_rows[-1]
                last_bottom = last.mapToGlobal(QPoint(0, 0)).y() + last.height()
                if global_y < first_top:
                    line_global_y = first_top
                elif global_y > last_bottom:
                    line_global_y = last_bottom

        if line_global_y is None:
            self._drop_indicator.hide()
            return

        line_local = self._list_host.mapFromGlobal(QPoint(0, line_global_y))
        width = max(40, self._list_host.width() - 8)
        self._drop_indicator.setGeometry(4, max(0, line_local.y() - 1), width, 2)
        self._drop_indicator.show()
        self._drop_indicator.raise_()

    def _auto_scroll_tick(self) -> None:
        if not self._dragging_key:
            return
        viewport = self._scroll.viewport()
        local = viewport.mapFromGlobal(self._drag_global_pos)
        bar = self._scroll.verticalScrollBar()
        margin = 18
        step = 10
        if local.y() < margin:
            bar.setValue(max(bar.minimum(), bar.value() - step))
            self._update_drag(self._drag_global_pos)
        elif local.y() > viewport.height() - margin:
            bar.setValue(min(bar.maximum(), bar.value() + step))
            self._update_drag(self._drag_global_pos)

    def _finish_drag(self) -> None:
        self._auto_scroll_timer.stop()
        if self.mouseGrabber() is self:
            self.releaseMouse()
        self.unsetCursor()
        self._drag_ghost.hide()
        self._drop_indicator.hide()

        dragging_key = self._dragging_key
        global_pos = QPoint(self._drag_global_pos)
        self._dragging_key = None
        self._drag_target_key = None

        dragging_row = self._rows.get(dragging_key) if dragging_key else None
        if dragging_row is not None:
            dragging_row.set_dragging(False)
        for row in self._rows.values():
            row.set_drag_highlight(False)

        if not dragging_key:
            return

        keys = self._reordered_keys_for_drop(dragging_key, global_pos.y())
        if keys is None:
            return

        self._ordered_keys = keys
        self._rebuild_rows_by_order()
        if self._on_reorder is not None:
            self._on_reorder(list(self._ordered_keys))

    def _rebuild_rows_by_order(self) -> None:
        checked_by_key = {key: row.is_checked() for key, row in self._rows.items()}
        while self._list_layout.count():
            item = self._list_layout.takeAt(0)
            widget = item.widget()
            if widget is not None:
                widget.deleteLater()
        self._rows.clear()

        for key in self._ordered_keys:
            metric = self._metrics_by_key.get(key)
            if metric is None:
                continue
            row = _BiMetricVisibilityRow(
                metric,
                checked=checked_by_key.get(key, True),
                popup=self,
                parent=self._list_host,
            )
            row.toggled.connect(
                lambda checked, metric_key=key, item=row: self._handle_toggle(
                    metric_key,
                    checked,
                    item,
                )
            )
            self._list_layout.addWidget(row)
            self._rows[key] = row

    def _rebuild_rows(self, metrics: list[BiMetricDefinition], visible_keys: set[str]) -> None:
        while self._list_layout.count():
            item = self._list_layout.takeAt(0)
            widget = item.widget()
            if widget is not None:
                widget.deleteLater()
        self._rows.clear()

        for metric in metrics:
            row = _BiMetricVisibilityRow(
                metric,
                checked=metric.key in visible_keys,
                popup=self,
                parent=self._list_host,
            )
            row.toggled.connect(
                lambda checked, metric_key=metric.key, item=row: self._handle_toggle(
                    metric_key,
                    checked,
                    item,
                )
            )
            self._list_layout.addWidget(row)
            self._rows[metric.key] = row
        self._ordered_keys = [metric.key for metric in metrics]

    def _handle_toggle(self, metric_key: str, checked: bool, row: _BiMetricVisibilityRow) -> None:
        if self._on_toggle is None:
            return
        accepted = self._on_toggle(metric_key, checked)
        if accepted:
            return
        row.set_checked(not checked)

    def _resize_to_content(self, row_count: int) -> None:
        visible_rows = max(1, min(row_count, self.MAX_VISIBLE_ROWS))
        row_heights = 0
        for row in self._rows.values():
            row_heights = max(row_heights, row.sizeHint().height())
        row_height = max(self.ROW_HEIGHT, row_heights)
        self._scroll.setFixedHeight(visible_rows * row_height + 4)

        max_width = 260
        for row in self._rows.values():
            max_width = max(max_width, row.sizeHint().width() + 20)
        anchor_width = self._anchor.width() if self._anchor is not None else 0
        self.setFixedWidth(max(260, min(max(max_width, anchor_width + 40), 380)))

    def _show_below_anchor(self) -> None:
        if self._anchor is None:
            return
        anchor_rect = self._anchor.rect()
        global_top_right = self._anchor.mapToGlobal(QPoint(anchor_rect.width(), anchor_rect.height() + 6))
        self.move(global_top_right.x() - self.width(), global_top_right.y())
