from PyQt6.QtCore import Qt
from PyQt6.QtWidgets import QApplication, QMenu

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
        # 连接单元格点击事件
        if hasattr(self.table, 'cellClicked'):
            self.table.cellClicked.connect(self.on_cell_clicked)
        
        # 连接单元格双击事件
        if hasattr(self.table, 'cellDoubleClicked'):
            self.table.cellDoubleClicked.connect(self.on_cell_double_clicked)
        
        # 连接单元格编辑完成事件
        if hasattr(self.table, 'cellChanged'):
            self.table.cellChanged.connect(self.on_cell_changed)

        # 测点列表：测点名称、标识符列右键复制
        if hasattr(self.table, 'setContextMenuPolicy'):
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
            if hasattr(t, attr_name):
                sig = getattr(t, attr_name)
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
        # 处理发布值列的点击事件（超链接跳转）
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
        if not hasattr(self.table, 'get_cell_text'):
            return False
        text = self.table.get_cell_text(row, column, default='')
        QApplication.clipboard().setText(text)
        if show_tip:
            tip = getattr(self.table, 'tooltip', None)
            if tip is not None and hasattr(tip, 'show_tooltip'):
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
        menu = QMenu(self.table)
        copy_action = menu.addAction('复制单元格')
        chosen = menu.exec(self.table.viewport().mapToGlobal(pos))
        if chosen is copy_action:
            self._copy_point_name_or_id_cell(row, column, show_tip=False)
    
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
        # 确定发布值列的索引：事件数据为第7列，测点数据为第5列
        publish_col_index = (
            7
            if getattr(self.table, 'is_event_data', False)
            else (6 if getattr(self.table, 'is_service_data', False) else 5)
        )
        
        # 检查是否点击了发布值列
        if column == publish_col_index:
            # 获取点击的单元格
            if hasattr(self.table, 'item'):
                item = self.table.item(row, column)
                if item:
                    # 检查是否为超链接项
                    is_hyperlink = False
                    if hasattr(item, 'data'):
                        try:
                            is_hyperlink = item.data(Qt.ItemDataRole.UserRole) == "hyperlink"
                        except Exception:
                            pass
                    
                    if is_hyperlink:
                        # 获取当前行的数据
                        if hasattr(self.table, 'points_data') and row < len(self.table.points_data):
                            point_data = self.table.points_data[row]
                            
                            # 获取测点key和名称
                            if getattr(self.table, 'is_event_data', False):
                                # 事件数据
                                key = point_data.get('outParams', [{}])[0].get('key', '') if point_data.get('outParams') else ''
                                point_name = point_data.get('code', '')
                            else:
                                # 测点数据
                                key = point_data.get('key', '')
                                point_name = point_data.get('_name', '')
                            
                            # 调用父组件的show_point_history方法显示历史数据
                            if hasattr(self.table.parent, 'show_point_history'):
                                self.table.parent.show_point_history(
                                    getattr(self.table, 'file_name', ''),
                                    self.table.points_data,
                                    key,
                                    point_name
                                )
    
    def handle_edit_mode_toggle(self, row, edit_mode):
        """处理编辑模式切换
        
        参数:
        row: 行索引
        edit_mode: 是否进入编辑模式
        """
        if edit_mode:
            # 进入编辑模式
            self._enter_edit_mode(row)
        else:
            # 退出编辑模式
            self._exit_edit_mode(row)
    
    def _enter_edit_mode(self, row):
        """进入编辑模式的处理
        
        参数:
        row: 行索引
        """
        # 可以根据需要实现进入编辑模式的处理
        pass
    
    def _exit_edit_mode(self, row):
        """退出编辑模式的处理
        
        参数:
        row: 行索引
        """
        # 可以根据需要实现退出编辑模式的处理
        pass
    
    def handle_save_changes(self, row):
        """处理保存更改
        
        参数:
        row: 行索引
        """
        # 可以根据需要实现保存更改的处理
        pass
    
    def handle_delete_row(self, row):
        """处理删除行
        
        参数:
        row: 行索引
        """
        # 可以根据需要实现删除行的处理
        pass
    
    def handle_cancel_edit(self, row):
        """处理取消编辑
        
        参数:
        row: 行索引
        """
        # 可以根据需要实现取消编辑的处理
        pass
