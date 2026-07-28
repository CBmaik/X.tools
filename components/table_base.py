from PyQt6.QtCore import QEvent, Qt
from components.custom_scrollbar import CustomScrollBar
from components.table.points_table_view import PointsTableView
from components.table.points_table_model import PointsTableModel
from components.table_core_abstract import TableCoreAbstract


class TableBase(PointsTableView):
    """表格基础类 — QTableView + PointsTableModel（真虚拟滚动）。"""

    def __init__(self, parent=None, points_data=None, columns_count=7):
        self.parent = parent
        self.original_data = points_data if points_data else []

        super().__init__(parent)

        self.points_model = PointsTableModel(self, columns_count, parent=self)
        self.attach_model(self.points_model)

        self.table_core = TableCoreAbstract(self)
        self.init_table()
        self._install_custom_scrollbars()

    def _install_custom_scrollbars(self):
        self._custom_vertical_scrollbar = CustomScrollBar(Qt.Orientation.Vertical, self)
        self._custom_horizontal_scrollbar = CustomScrollBar(Qt.Orientation.Horizontal, self)
        self.setVerticalScrollBar(self._custom_vertical_scrollbar)
        self.setHorizontalScrollBar(self._custom_horizontal_scrollbar)
        self._viewport_scrollbar_hover_filter = True
        self.viewport().installEventFilter(self)
        try:
            self.verticalScrollBar().valueChanged.connect(self._dismiss_table_cell_tooltip)
            self.horizontalScrollBar().valueChanged.connect(self._dismiss_table_cell_tooltip)
        except (RuntimeError, TypeError):
            pass

    def eventFilter(self, obj, event):
        if getattr(self, "_viewport_scrollbar_hover_filter", False) and obj is self.viewport():
            et = event.type()
            if et == QEvent.Type.Enter:
                self._custom_vertical_scrollbar.set_container_has_cursor(True)
                self._custom_horizontal_scrollbar.set_container_has_cursor(True)
            elif et == QEvent.Type.Leave:
                self._custom_vertical_scrollbar.set_container_has_cursor(False)
                self._custom_horizontal_scrollbar.set_container_has_cursor(False)
        return False

    def cleanup_custom_scrollbars(self):
        if getattr(self, "_viewport_scrollbar_hover_filter", False):
            vp = self.viewport()
            if vp is not None:
                try:
                    vp.removeEventFilter(self)
                except Exception:
                    pass
            self._viewport_scrollbar_hover_filter = False
        for attr in ("_custom_vertical_scrollbar", "_custom_horizontal_scrollbar"):
            sb = getattr(self, attr, None)
            if sb is not None:
                try:
                    sb.cleanup()
                except Exception:
                    pass
            setattr(self, attr, None)

    def set_search_text(self, search_text):
        pass

    def format_timestamp(self, timestamp):
        return self.table_core.format_timestamp(timestamp)

    def get_cell_text(self, row, col, default=''):
        widget = self.cellWidget(row, col)
        if widget:
            if hasattr(widget, 'toPlainText'):
                return widget.toPlainText().strip()
            if hasattr(widget, 'currentText'):
                return widget.currentText().strip()
            if hasattr(widget, 'text'):
                return widget.text().strip()

        item = self.item(row, col)
        if item:
            return item.text().strip()
        return default

    def init_table(self):
        self.table_core.init_table(self.columnCount())

    def set_column_widths(self, value_col_index, publish_col_index):
        self.table_core.set_column_widths(value_col_index, publish_col_index)

    def fill_data(self, data):
        self.table_core.fill_data(data)

    def fill_row_data(self, row, item):
        self.table_core.fill_row_data(row, item)

    def set_row_heights(self, height=40):
        self.table_core.set_row_heights(height)

    def set_action_column_width(self, width=None):
        self.table_core.set_action_column_width(width)

    def cleanup(self):
        self.cleanup_custom_scrollbars()
        self.cleanup_compat_caches()
        self.table_core.cleanup()
