from PyQt6.QtCore import QEvent, Qt
from PyQt6.QtWidgets import QTableWidget
from components.custom_scrollbar import CustomScrollBar
from components.table_core_abstract import TableCoreAbstract

class TableBase(QTableWidget):
    """表格基础类，负责表格的基础初始化、配置和样式设置"""
    
    def __init__(self, parent=None, points_data=None, columns_count=7):
        # 初始化实例变量
        self.parent = parent
        self.original_data = points_data if points_data else []
        
        # 调用父类构造函数，设置正确的列数
        super().__init__(len(points_data) if points_data else 0, columns_count, parent)
        
        # 初始化表格核心抽象类
        self.table_core = TableCoreAbstract(self)
        
        # 初始化表格
        self.init_table()
        self._install_custom_scrollbars()

    def _install_custom_scrollbars(self):
        self._custom_vertical_scrollbar = CustomScrollBar(Qt.Orientation.Vertical, self)
        self._custom_horizontal_scrollbar = CustomScrollBar(Qt.Orientation.Horizontal, self)
        self.setVerticalScrollBar(self._custom_vertical_scrollbar)
        self.setHorizontalScrollBar(self._custom_horizontal_scrollbar)
        self._viewport_scrollbar_hover_filter = True
        self.viewport().installEventFilter(self)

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
            if sb is not None and hasattr(sb, "cleanup"):
                try:
                    sb.cleanup()
                except Exception:
                    pass
            setattr(self, attr, None)

    def set_search_text(self, search_text):
        """设置搜索文本并过滤数据"""
        pass
    
    def format_timestamp(self, timestamp):
        """将时间戳转换为年月日时分秒格式，一行显示"""
        return self.table_core.format_timestamp(timestamp)

    def get_cell_text(self, row, col, default=''):
        """从单元格获取文本值（自动适配widget或item）

        通用方法，支持多种控件类型：
        - QTextEdit (toPlainText)
        - QLineEdit/QComboBox (text/currentText)
        - QTableWidgetItem (text)

        Args:
            row: 行号
            col: 列号
            default: 默认返回值

        Returns:
            str: 单元格文本内容，如果无法获取则返回default
        """
        widget = self.cellWidget(row, col)
        if widget:
            # 优先检查多行文本控件
            if hasattr(widget, 'toPlainText'):
                return widget.toPlainText().strip()
            elif hasattr(widget, 'currentText'):
                # QComboBox等下拉控件
                return widget.currentText().strip()
            elif hasattr(widget, 'text'):
                # QLineEdit等单行文本控件
                return widget.text().strip()

        item = self.item(row, col)
        if item:
            return item.text().strip()

        return default
    
    def init_table(self):
        """初始化表格设置"""
        self.table_core.init_table(self.columnCount())
    
    def set_column_widths(self, value_col_index, publish_col_index):
        """设置值列和发布值列的宽度比例"""
        self.table_core.set_column_widths(value_col_index, publish_col_index)
    
    def fill_data(self, data):
        """填充表格数据"""
        self.table_core.fill_data(data)
    
    def fill_row_data(self, row, item):
        """填充单行数据"""
        self.table_core.fill_row_data(row, item)
    
    def set_row_heights(self, height=40):
        """设置表格行高"""
        self.table_core.set_row_heights(height)
    
    def set_action_column_width(self, width=170):
        """设置操作列固定宽度"""
        self.table_core.set_action_column_width(width)
    
    def cleanup(self):
        """清理资源"""
        self.cleanup_custom_scrollbars()
        self.table_core.cleanup()
