"""QTableView with QTableWidget-compatible API for PointsTable migration."""
from __future__ import annotations

from typing import Dict, Optional, Tuple

from PyQt6.QtCore import QPoint, Qt, pyqtSignal
from PyQt6.QtGui import QBrush, QMouseEvent
from PyQt6.QtWidgets import (
    QApplication,
    QAbstractItemView,
    QTableView,
    QTableWidgetItem,
    QWidget,
)


class PointsTableView(QTableView):
    """Model/view table with legacy ``QTableWidget`` surface for gradual migration."""

    cellClicked = pyqtSignal(int, int)
    cellDoubleClicked = pyqtSignal(int, int)
    cellChanged = pyqtSignal(int, int)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.points_model = None
        self._item_cache: Dict[Tuple[int, int], QTableWidgetItem] = {}
        self._header_item_cache: Dict[int, QTableWidgetItem] = {}
        self._cell_widgets: Dict[Tuple[int, int], QWidget] = {}
        self._action_sync_rows: set[int] = set()
        self._scroll_handler_connected = False
        from components.table.viewport_prefetch_coordinator import ViewportPrefetchCoordinator
        self._viewport_prefetch = ViewportPrefetchCoordinator(self)

        self.setShowGrid(False)
        self.setSelectionBehavior(QTableView.SelectionBehavior.SelectRows)
        self.setSelectionMode(QTableView.SelectionMode.SingleSelection)
        self.setEditTriggers(QTableView.EditTrigger.NoEditTriggers)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.setMouseTracking(True)

        self.clicked.connect(self._emit_cell_clicked)
        self.doubleClicked.connect(self._emit_cell_double_clicked)
        
        # 列宽变化信号由 PointsTableCore 统一处理，避免重复连接

    @staticmethod
    def _is_widget_alive(widget) -> bool:
        if widget is None:
            return False
        try:
            from sip import isdeleted
            return not isdeleted(widget)
        except ImportError:
            try:
                widget.objectName()
                return True
            except RuntimeError:
                return False

    def attach_model(self, model) -> None:
        if self.points_model is not model:
            if hasattr(self, "_viewport_prefetch") and self._viewport_prefetch is not None:
                self._viewport_prefetch.invalidate()
        if self.points_model is not None:
            try:
                self.points_model.modelAboutToBeReset.disconnect(self._on_model_about_to_reset)
            except (TypeError, RuntimeError):
                pass
        self.points_model = model
        self.setModel(model)
        model.modelAboutToBeReset.connect(self._on_model_about_to_reset)

    def _on_model_about_to_reset(self) -> None:
        """Model reset 会销毁 indexWidget，须同步丢弃 compat 缓存引用。"""
        self._cell_widgets.clear()
        self._action_sync_rows.clear()
        if hasattr(self, '_viewport_prefetch') and self._viewport_prefetch is not None:
            self._viewport_prefetch.invalidate()

    # ------------------------------------------------------------------ legacy API
    def rowCount(self) -> int:
        if not self._is_widget_alive(self):
            return 0
        m = self.model()
        return m.rowCount() if m else 0

    def setRowCount(self, count: int) -> None:
        if self.points_model is not None:
            self.points_model.set_display_row_count(count)

    def columnCount(self) -> int:
        m = self.model()
        return m.columnCount() if m else 0

    def setHorizontalHeaderLabels(self, labels) -> None:
        """QTableWidget 兼容：表头文字写入 Model.headerData。"""
        if self.points_model is not None:
            self.points_model.set_horizontal_header_labels(labels)
            return
        for i, label in enumerate(labels):
            self.model().setHeaderData(i, Qt.Orientation.Horizontal, label, Qt.ItemDataRole.DisplayRole)

    def setHorizontalHeaderItem(self, column: int, item: Optional[QTableWidgetItem]) -> None:
        text = '' if item is None else item.text()
        if self.points_model is not None:
            labels = list(self.points_model._horizontal_header_labels)
            while len(labels) <= column:
                labels.append('')
            labels[column] = text
            self.points_model.set_horizontal_header_labels(labels)
            if item is not None:
                self._header_item_cache[column] = item
            return
        self.model().setHeaderData(column, Qt.Orientation.Horizontal, text, Qt.ItemDataRole.DisplayRole)

    def horizontalHeaderItem(self, column: int) -> Optional[QTableWidgetItem]:
        if column not in self._header_item_cache:
            self._header_item_cache[column] = QTableWidgetItem()
        header_item = self._header_item_cache[column]
        m = self.model()
        if m is not None:
            text = m.headerData(column, Qt.Orientation.Horizontal, Qt.ItemDataRole.DisplayRole)
            header_item.setText('' if text is None else str(text))
            fg = m.headerData(column, Qt.Orientation.Horizontal, Qt.ItemDataRole.ForegroundRole)
            if fg is not None:
                header_item.setForeground(fg)
        return header_item

    def connect_scroll_handler(self, handler) -> bool:
        """连接滚动条 valueChanged（幂等，避免重复连接）。"""
        if self._scroll_handler_connected:
            return True
        try:
            self.verticalScrollBar().valueChanged.connect(handler)
            self._scroll_handler_connected = True
            return True
        except Exception:
            return False

    def insertRow(self, row: int) -> None:
        if self.points_model is not None:
            self.points_model.insert_display_row(row)

    def removeRow(self, row: int) -> None:
        if self.points_model is not None:
            self.points_model.remove_display_row(row)

    def rowAt(self, y: int) -> int:
        idx = self.indexAt(QPoint(0, y))
        return idx.row() if idx.isValid() else -1

    def item(self, row: int, col: int) -> Optional[QTableWidgetItem]:
        m = self.model()
        if m is None:
            return None
        idx = m.index(row, col)
        if not idx.isValid():
            return None
        key = (row, col)
        if key not in self._item_cache:
            self._item_cache[key] = QTableWidgetItem()
        it = self._item_cache[key]
        text = m.data(idx, Qt.ItemDataRole.DisplayRole)
        it.setText('' if text is None else str(text))
        ur = m.data(idx, Qt.ItemDataRole.UserRole)
        if ur is not None:
            it.setData(Qt.ItemDataRole.UserRole, ur)
        fg = m.data(idx, Qt.ItemDataRole.ForegroundRole)
        if fg is not None:
            it.setForeground(fg)
        else:
            it.setForeground(QBrush())
        flags = m.flags(idx)
        it.setFlags(flags)
        return it

    def scrollToItem(
        self,
        item: Optional[QTableWidgetItem],
        hint: QAbstractItemView.ScrollHint = QAbstractItemView.ScrollHint.EnsureVisible,
    ) -> None:
        """QTableWidget 兼容：滚动到指定 item 所在单元格。"""
        if item is None:
            return
        for (row, col), cached in self._item_cache.items():
            if cached is item:
                idx = self.model().index(row, col)
                if idx.isValid():
                    self.scrollTo(idx, hint)
                return

    def scrollToRow(
        self,
        row: int,
        col: int = 0,
        hint: QAbstractItemView.ScrollHint = QAbstractItemView.ScrollHint.EnsureVisible,
    ) -> None:
        """滚动到指定行（model/view 路径，不依赖 item 缓存）。"""
        m = self.model()
        if m is None:
            return
        idx = m.index(row, col)
        if idx.isValid():
            self.scrollTo(idx, hint)

    def setItem(self, row: int, col: int, item: Optional[QTableWidgetItem]) -> None:
        if item is None:
            if self.points_model is not None:
                self.points_model.clear_cell(row, col)
            self._item_cache.pop((row, col), None)
            return
        self._item_cache[(row, col)] = item
        if self.points_model is not None:
            self.points_model.set_cell(
                row,
                col,
                text=item.text(),
                user_role=item.data(Qt.ItemDataRole.UserRole),
                foreground=item.foreground(),
            )

    def cellWidget(self, row: int, col: int) -> Optional[QWidget]:
        if not self._is_widget_alive(self):
            return None
        key = (row, col)
        w = self._cell_widgets.get(key)
        if w is not None:
            if self._is_widget_alive(w):
                return w
            self._cell_widgets.pop(key, None)
        try:
            m = self.model()
        except RuntimeError:
            return None
        if m is None:
            return None
        idx = m.index(row, col)
        if not idx.isValid():
            return None
        try:
            live = self.indexWidget(idx)
        except RuntimeError:
            return None
        if live is not None:
            self._cell_widgets[key] = live
        return live

    def setCellWidget(self, row: int, col: int, widget: Optional[QWidget]) -> None:
        m = self.model()
        if m is None:
            return
        idx = m.index(row, col)
        if not idx.isValid():
            self._cell_widgets.pop((row, col), None)
            return
        key = (row, col)
        if widget is None:
            self._cell_widgets.pop(key, None)
            try:
                self.setIndexWidget(idx, None)
            except RuntimeError:
                pass
            return
        self._cell_widgets[key] = widget
        try:
            self.setIndexWidget(idx, widget)
        except RuntimeError:
            self._cell_widgets.pop(key, None)

    def setSpan(self, row: int, col: int, row_span: int, col_span: int) -> None:
        super().setSpan(row, col, row_span, col_span)

    def clear(self) -> None:
        self._item_cache.clear()
        for key in list(self._cell_widgets.keys()):
            row, col = key
            self.setCellWidget(row, col, None)
        self._cell_widgets.clear()
        self._action_sync_rows.clear()
        if self.points_model is not None:
            self.points_model._cell_overrides.clear()
            self.points_model._publish_overrides.clear()
            self.points_model.refresh_all()

    # ------------------------------------------------------------------ viewport helpers
    def viewport_row_range(self, buffer: int = 15) -> Tuple[int, int]:
        if hasattr(self, 'get_display_row_count'):
            total = self.get_display_row_count()
        else:
            total = getattr(self, 'total_rows', 0)
        if total <= 0:
            return 0, -1
        top = self.rowAt(self.viewport().rect().top())
        bottom = self.rowAt(self.viewport().rect().bottom())
        top = max(0, top - buffer) if top != -1 else 0
        bottom = min(
            total - 1,
            (bottom + buffer) if bottom != -1 else total - 1,
        )
        return top, bottom

    def _action_column_index(self) -> int:
        if getattr(self, 'is_event_data', False):
            return 9
        if getattr(self, 'is_service_data', False):
            return 8
        return 7

    def clear_stale_action_widgets(self, top_row: int, bottom_row: int) -> None:
        """清除视口内操作列 widget，避免搜索/模型重置后残留引用阻止重建。"""
        if top_row > bottom_row:
            return
        action_col = self._action_column_index()
        for row in range(top_row, bottom_row + 1):
            try:
                self.setCellWidget(row, action_col, None)
            except RuntimeError:
                break

    def sync_visible_action_widgets(
        self,
        *,
        top_row: int | None = None,
        bottom_row: int | None = None,
        force: bool = False,
    ) -> None:
        """Attach action-column widgets only for visible data rows."""
        if not self._is_widget_alive(self):
            return
        if getattr(self, '_cleaned', False):
            return
        ui = getattr(self, 'ui_manager', None)
        if ui is None or not hasattr(ui, 'ensure_action_buttons'):
            return
        try:
            if top_row is None or bottom_row is None:
                top_row, bottom_row = self.viewport_row_range(buffer=15)
        except RuntimeError:
            return
        if bottom_row < top_row:
            return
        if hasattr(self, 'get_display_row_count'):
            total = self.get_display_row_count()
        else:
            total = getattr(self, 'total_rows', 0)
        for row in range(top_row, bottom_row + 1):
            if row >= total:
                continue
            if row in getattr(self, 'editing_rows', set()):
                continue
            try:
                ui.ensure_action_buttons(row, force=force)
            except RuntimeError:
                continue

    def sync_viewport_content(
        self,
        *,
        buffer: int = 15,
        top_row: int | None = None,
        bottom_row: int | None = None,
        force_actions: bool = False,
        force: bool | None = None,
    ) -> None:
        """滚动/搜索恢复后：同步视口内发布列与操作按钮。"""
        if force is not None:
            force_actions = force
        if not self._is_widget_alive(self):
            return
        if getattr(self, '_cleaned', False):
            return
        try:
            if top_row is None or bottom_row is None:
                top_row, bottom_row = self.viewport_row_range(buffer=buffer)
        except RuntimeError:
            return
        if bottom_row < top_row:
            return

        if force_actions:
            self.clear_stale_action_widgets(top_row, bottom_row)

        self._sync_viewport_publish_cached(top_row, bottom_row)
        self.sync_visible_action_widgets(
            top_row=top_row,
            bottom_row=bottom_row,
            force=force_actions,
        )

    def _sync_viewport_publish_cached(self, top_row: int, bottom_row: int) -> None:
        """从 snapshot store 刷新视口发布列。"""
        model = self.points_model
        if model is None or top_row > bottom_row:
            return
        store = getattr(self, "publish_snapshot_store", None)
        if store is None:
            return
        row_map = {}
        for row in range(top_row, bottom_row + 1):
            point = self.get_point_for_display_row(row)
            if not point:
                continue
            key = self.extract_publish_key_from_point(point)
            if key and store.get(key):
                row_map[row] = key
        if row_map:
            model.apply_publish_batch(row_map)

    def refresh_viewport_publish_data(self) -> None:
        """异步批量预取当前视口发布值（主线程不阻塞 DB）。"""
        self.sync_viewport_content(buffer=15, force_actions=False)

    def _emit_cell_clicked(self, index) -> None:
        if index.isValid():
            self.cellClicked.emit(index.row(), index.column())

    def _emit_cell_double_clicked(self, index) -> None:
        if index.isValid():
            self.cellDoubleClicked.emit(index.row(), index.column())

    def mousePressEvent(self, event: QMouseEvent) -> None:
        idx = self.indexAt(event.pos())
        if idx.isValid() and idx.column() == 0:
            if self.points_model is not None:
                flags = self.points_model.flags(idx)
                if flags & Qt.ItemFlag.ItemIsUserCheckable:
                    state = self.points_model.data(idx, Qt.ItemDataRole.CheckStateRole)
                    new_state = (
                        Qt.CheckState.Unchecked
                        if state == Qt.CheckState.Checked
                        else Qt.CheckState.Checked
                    )
                    self.points_model.setData(idx, new_state, Qt.ItemDataRole.CheckStateRole)
                    self.cellClicked.emit(idx.row(), idx.column())
                    event.accept()
                    return
        super().mousePressEvent(event)

    def cleanup_compat_caches(self) -> None:
        self._item_cache.clear()
        self._header_item_cache.clear()
        self._cell_widgets.clear()
        self._action_sync_rows.clear()
