from PyQt6.QtCore import Qt
from PyQt6.QtWidgets import QApplication

from components.common_menu import CommonMenu

class TableEventHandler:
    """表格事件处理器，负责处理表格的各种事件"""
    
    def __init__(self, table):
        """初始化表格事件处理器
        
        参数:
        table: 表格实例
        """
        self.table = table
    
    def setup_events(self):
        """设置表格事件"""
        self.table.cellClicked.connect(self.on_cell_clicked)
        self.table.cellDoubleClicked.connect(self.on_cell_double_clicked)
        self.table.cellChanged.connect(self.on_cell_changed)
        self.table.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.table.customContextMenuRequested.connect(self._on_point_name_id_context_menu)

    def cleanup(self):
        """断开本处理器在 setup_events 中连接的信号（供表格销毁时调用）"""
        t = self.table
        if not t:
            return
        pairs = [
            ('cellClicked', self.on_cell_clicked),
            ('cellDoubleClicked', self.on_cell_double_clicked),
            ('cellChanged', self.on_cell_changed),
            ('customContextMenuRequested', self._on_point_name_id_context_menu),
        ]
        for attr_name, slot in pairs:
            sig = getattr(t, attr_name, None)
            if sig is not None:
                try:
                    sig.disconnect(slot)
                except TypeError:
                    pass
    
    def on_cell_clicked(self, row, column):
        """单元格点击事件处理
        
        参数:
        row: 行索引
        column: 列索引
        """
        # setup_events 早于 PointsTableEvents 创建，点击时再委托
        events = getattr(self.table, "events", None)
        handler = getattr(events, "on_cell_clicked", None) if events is not None else None
        if callable(handler):
            handler(row, column)
            return
        self._handle_publish_value_click(row, column)
    
    def on_cell_double_clicked(self, row, column):
        """单元格双击事件处理
        
        参数:
        row: 行索引
        column: 列索引
        """
        # 普通测点列表：双击「测点名称」「标识符」单元格复制内容
        if self._copy_point_name_or_id_cell(row, column, show_tip=True):
            return
        # 禁止双击进入编辑模式（表格已设为 NoEditTriggers）
        pass

    def _is_default_points_table(self):
        """是否为普通测点列表（非事件/非服务）。"""
        return (
            not getattr(self.table, 'is_event_data', False)
            and not getattr(self.table, 'is_service_data', False)
        )

    def _is_point_name_or_id_column(self, column):
        """测点名称列=2，标识符列=3（含复选框与序号列偏移）。"""
        return self._is_default_points_table() and column in (2, 3)

    def _is_data_row_for_context(self, row):
        """排除底部「添加」占位行。"""
        if row < 0:
            return False
        rc = self.table.rowCount()
        if rc <= 0:
            return False
        return row < rc - 1

    def _copy_point_name_or_id_cell(self, row, column, show_tip=False):
        """将测点名称或标识符单元格文本写入剪贴板。成功返回 True。"""
        if not self._is_point_name_or_id_column(column):
            return False
        if not self._is_data_row_for_context(row):
            return False
        text = self.table.get_cell_text(row, column, default='')
        QApplication.clipboard().setText(text)
        if show_tip:
            tip = getattr(self.table, 'tooltip', None)
            if tip is not None:
                try:
                    tip.show_tooltip('复制成功', status='success')
                except Exception:
                    pass
        return True

    def _on_point_name_id_context_menu(self, pos):
        """右键菜单：复制当前单元格（限测点名称、标识符列）。"""
        idx = self.table.indexAt(pos)
        if not idx.isValid():
            return
        row, column = idx.row(), idx.column()
        if not self._is_point_name_or_id_column(column) or not self._is_data_row_for_context(row):
            return
        menu = CommonMenu(self.table)
        menu.add_option(
            "复制单元格",
            lambda: self._copy_point_name_or_id_cell(row, column, show_tip=False),
        )
        menu.show_at(self.table.viewport().mapToGlobal(pos))


    def on_cell_changed(self, row, column):
        """单元格编辑完成事件处理
        
        参数:
        row: 行索引
        column: 列索引
        """
        # 可以根据需要实现编辑完成事件处理
        pass
    
    def _handle_publish_value_click(self, row, column):
        """处理发布值列的点击事件（超链接跳转）
        
        参数:
        row: 行索引
        column: 列索引
        """
        # 确定发布值列的索引：事件=7，服务=10，测点=5
        publish_col_index = (
            7
            if getattr(self.table, 'is_event_data', False)
            else (10 if getattr(self.table, 'is_service_data', False) else 5)
        )
        
        # 检查是否点击了发布值列
        if column == publish_col_index:
            item = self.table.item(row, column)
            if item:
                is_hyperlink = False
                try:
                    is_hyperlink = item.data(Qt.ItemDataRole.UserRole) == "hyperlink"
                except Exception:
                    pass

                if is_hyperlink and row < len(self.table.points_data):
                    point_data = self.table.points_data[row]

                    if self.table.is_event_data:
                        key = point_data.get('outParams', [{}])[0].get('key', '') if point_data.get('outParams') else ''
                        point_name = point_data.get('code', '')
                        history_dtype = "event"
                    elif getattr(self.table, 'is_service_data', False):
                        key = point_data.get('key', '')
                        point_name = point_data.get('_name', '') or point_data.get('code', '')
                        history_dtype = "service"
                    else:
                        key = point_data.get('key', '')
                        point_name = point_data.get('_name', '')
                        history_dtype = "point"

                    show_history = getattr(self.table.parent, 'show_point_history', None)
                    if show_history is not None:
                        show_history(
                            getattr(self.table, 'file_name', ''),
                            self.table.points_data,
                            key,
                            point_name,
                            data_type=history_dtype,
                        )
