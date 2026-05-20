from PyQt6.QtWidgets import QTableWidget, QHeaderView
from PyQt6.QtCore import Qt
from PyQt6.QtGui import QColor
from datetime import datetime

from utils.qt_font_utils import bold_header_font_for_widget

from components.common.edit_widget_styles import (
    EDIT_TABLE_DESCENDANT_COMBOBOX_QSS,
    EDIT_TABLE_DESCENDANT_LINEEDIT_QSS,
    EDIT_TABLE_VALUE_EDIT_RESET_QSS,
)

class TableCoreAbstract:
    """表格核心抽象基类，封装表格的核心逻辑"""
    
    def __init__(self, table_widget=None):
        self.table = table_widget
    
    def init_table(self, columns_count=7):
        """初始化表格设置"""
        if not self.table:
            return
        
        # 设置表格样式（QLineEdit / QComboBox 默认中性边框，仅在 :focus 高亮，与编辑态组件一致）
        self.table.setStyleSheet(
            """
            QTableWidget {
                background: transparent;
                border: none;
                color: white;
                gridline-color: transparent;
                outline: none;
                selection-background-color: transparent;
                selection-color: white;
            }
            QTableWidget::item {
                padding: 8px;
                border: none;
                border-bottom: 1px solid rgba(128, 128, 128, 0.15);
                outline: none;
                min-height: 40px;
                qproperty-alignment: AlignVCenter;
            }
            QTableWidget::item:selected {
                background: transparent;
                selection-background-color: transparent;
                color: white;
                outline: none;
            }
            QTableWidget::item:focus {
                background: transparent;
                outline: none;
            }
            QTableWidget:focus {
                outline: none;
                border: none;
            }
            QTableWidget:focus-visible {
                outline: none;
                border: none;
            }
            QHeaderView::section {
                background: transparent;
                color: white;
                padding: 8px;
                border: none;
                border-bottom: 1px solid rgba(128, 128, 128, 0.25);
                font-size: 15px;
                font-weight: bold;
                text-align: left;
                outline: none;
            }
            QHeaderView {
                border: none;
                outline: none;
            }
            QTableCornerButton::section {
                background: transparent;
                border: none;
                outline: none;
            }
            """
            + EDIT_TABLE_DESCENDANT_LINEEDIT_QSS
            + EDIT_TABLE_DESCENDANT_COMBOBOX_QSS
            + EDIT_TABLE_VALUE_EDIT_RESET_QSS
            + """
            .edit-mode {
                background: rgba(30, 30, 30, 0.5);
            }
            .hyperlink-item {
                color: #007acc;
                text-decoration: none;
            }
            .hyperlink-item:hover {
                color: #0098ff;
            }
        """
        )
        
        # 隐藏默认网格线，通过样式表控制分割线
        self.table.setShowGrid(False)
        
        # 设置编辑触发器，禁止通过点击进入编辑模式
        self.table.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        
        # 去除点击焦点
        self.table.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        
        # 设置列宽
        header = self.table.horizontalHeader()
        # 先为所有列设置Stretch模式
        header.setSectionResizeMode(QHeaderView.ResizeMode.Stretch)
        # 为序号列单独设置宽度
        header.setSectionResizeMode(0, QHeaderView.ResizeMode.ResizeToContents)  # 序号列
        
        # 设置表头对齐方式为左对齐
        for i in range(self.table.columnCount()):
            header.setDefaultAlignment(Qt.AlignmentFlag.AlignLeft)
        
        # 隐藏垂直表头
        self.table.verticalHeader().setVisible(False)
        
        # 优化表格性能
        # 统一行高，提高渲染性能
        if hasattr(self.table, 'setUniformRowHeights'):
            self.table.setUniformRowHeights(True)
        # 禁用Qt内置排序，提高大数据量性能（使用自定义排序逻辑）
        if hasattr(self.table, 'setSortingEnabled'):
            self.table.setSortingEnabled(False)
        # 启用表头点击（用于自定义排序）
        if hasattr(self.table.horizontalHeader(), 'setSectionsClickable'):
            self.table.horizontalHeader().setSectionsClickable(True)
        # 启用自动换行，支持两行时间显示
        if hasattr(self.table, 'setWordWrap'):
            self.table.setWordWrap(True)

        # 表头粗体：用独立 QFont(family)+合法 point/pixel，避免继承 pointSize=-1 后 setBold 触发 Qt 警告。
        self.table.horizontalHeader().setFont(bold_header_font_for_widget(self.table))

    def format_timestamp(self, timestamp):
        """将时间戳转换为年月日时分秒格式，一行显示"""
        if not timestamp:
            return ''
        
        try:
            if isinstance(timestamp, str):
                ts = float(timestamp.strip())
            else:
                ts = float(timestamp)
            # 处理毫秒时间戳
            if ts > 10**12:
                ts = ts / 1000.0
            
            dt = datetime.fromtimestamp(ts)
            return dt.strftime('%m-%d %H:%M:%S')
        except Exception:
            return ''
    
    def set_column_widths(self, value_col_index, publish_col_index):
        """设置值列和发布值列的宽度比例"""
        if not self.table:
            return
        
        header = self.table.horizontalHeader()
        
        # 确保两列都使用Stretch模式
        header.setSectionResizeMode(value_col_index, QHeaderView.ResizeMode.Stretch)  # "值"列使用拉伸模式
        header.setSectionResizeMode(publish_col_index, QHeaderView.ResizeMode.Stretch)  # "发布值"列使用拉伸模式
        
        # 保存引用以便在闭包中使用
        table_self = self.table
        value_col = value_col_index
        publish_col = publish_col_index
        
        # 重写表格的resizeEvent方法，在窗口大小变化时动态调整列宽
        def resizeEvent(event):
            # 调用父类的resizeEvent
            super(type(table_self), table_self).resizeEvent(event)
            # 获取当前表格宽度
            table_width = table_self.viewport().width()
            
            # 获取操作列索引
            action_col_index = table_self.columnCount() - 1
            # 获取操作列宽度
            header.sectionSize(action_col_index)
            
            # 计算其他列的总宽度（排除值列和发布值列）
            other_cols_total = 0
            for col in range(table_self.columnCount()):
                if col not in [value_col, publish_col, action_col_index]:
                    other_cols_total += header.sectionSize(col)
            
            # 计算值列和发布值列的可用宽度
            available_width = max(0, table_width - other_cols_total)
            if available_width <= 0:
                return

            # 值列编辑态含「类型下拉 + 参数框」，过窄时 QComboBox 会被单元格裁切导致文字显示不全
            _min_value_col = 220
            _min_publish_col = 52
            value_w = max(int(available_width * 0.7), _min_value_col)
            value_w = min(value_w, max(0, available_width - _min_publish_col))
            publish_w = max(_min_publish_col, available_width - value_w)

            header.resizeSection(value_col, value_w)
            header.resizeSection(publish_col, publish_w)
            
            # 重绘所有单元格的背景色，确保窗口大小变化时背景色正确显示
            for row in range(table_self.rowCount()):
                for col in range(table_self.columnCount()):
                    item = table_self.item(row, col)
                    if item:
                        # 检查是否有原始背景色数据
                        original_bg = item.data(Qt.ItemDataRole.UserRole + 1)
                        if original_bg is not None:
                            # 恢复原始背景色
                            item.setBackground(original_bg)
                        else:
                            # 设置透明背景
                            item.setBackground(QColor(0, 0, 0, 0))
        
        # 替换原有的resizeEvent方法
        self.table.resizeEvent = resizeEvent
    
    def fill_data(self, data):
        """填充表格数据"""
        if not self.table:
            return
        
        # 清空表格现有行
        self.table.setRowCount(0)
        
        # 填充数据行
        for row, item in enumerate(data):
            self.table.insertRow(row)
            self.fill_row_data(row, item)
    
    def fill_row_data(self, row, item):
        """填充单行数据"""
        pass
    
    def set_row_heights(self, height=40):
        """设置表格行高"""
        if not self.table:
            return
        
        for row in range(self.table.rowCount()):
            self.table.setRowHeight(row, height)
    
    def set_action_column_width(self, width=170):
        """设置操作列固定宽度"""
        if not self.table:
            return
        
        action_col_index = self.table.columnCount() - 1
        self.table.horizontalHeader().setSectionResizeMode(action_col_index, self.table.horizontalHeader().ResizeMode.Fixed)
        self.table.horizontalHeader().resizeSection(action_col_index, width)
    
    def cleanup(self):
        """清理资源"""
        if not self.table:
            return
        
        try:
            # 清空表格
            self.table.clear()
        except Exception:
            pass