from PyQt6.QtWidgets import QComboBox, QTableWidgetItem, QLineEdit
from PyQt6.QtGui import QColor, QResizeEvent
from PyQt6.QtCore import Qt
from components.value_edit_widget import ValueEditWidget
from components.common.data_formatter import DataFormatter
from components.common.table_button_manager import TableButtonManager
from components.common.service_input_keys import format_service_input_keys_for_table
from components.common.edit_widget_styles import (
    EDIT_COMBOBOX_STYLE_TEMPLATE,
    EDIT_LINEEDIT_STYLE,
    EDIT_TEXTEDIT_STYLE,
    EDIT_CELL_WIDGET_HEIGHT_PX,
)
from components.common.service_point_candidates import (
    keys_for_service_input_params,
    keys_for_service_output_params,
)
from components.service_points_multi_selector import ServicePointsMultiSelector
from utils.path_manager import global_path_manager

# 测点 Tab：配置值 / 发布值列（与 points_table_core._set_column_widths 一致）
_POINT_VALUE_COL = 4
_POINT_PUBLISH_COL = 5


class EditModeManager:
    """编辑模式管理器，负责管理编辑模式的切换和相关 UI 更新"""
    
    def __init__(self, table, config=None):
        """初始化编辑模式管理器
        
        参数:
        table: 表格实例，用于访问表格的属性和方法
        config: 配置参数，支持不同表格的编辑模式配置
        """
        self.table = table
        self.config = config or {}
        self.data_formatter = DataFormatter()
        self.button_manager = TableButtonManager(table)
        # 用于防抖，避免频繁的模式切换
        self._last_toggle_time = 0
        self._toggle_interval = 0.2  # 切换间隔（秒）

    @staticmethod
    def _point_value_publish_cols():
        return _POINT_VALUE_COL, _POINT_PUBLISH_COL

    def _should_span_point_value_edit(self) -> bool:
        """仅测点 Tab 的 ValueEditWidget 合并配置值+发布值列宽。"""
        return not getattr(self.table, 'is_event_data', False) and not getattr(
            self.table, 'is_service_data', False
        )

    def _span_value_edit_cell(self, row: int, column_span: int = 2) -> None:
        if not self._should_span_point_value_edit() or column_span < 2:
            return
        val_col, _ = self._point_value_publish_cols()
        if hasattr(self.table, 'setSpan'):
            self.table.setSpan(row, val_col, 1, column_span)

    def _unspan_value_edit_cell(self, row: int) -> None:
        if not self._should_span_point_value_edit():
            return
        val_col, _ = self._point_value_publish_cols()
        if hasattr(self.table, 'setSpan'):
            self.table.setSpan(row, val_col, 1, 1)
            try:
                self.table.viewport().update()
            except Exception:
                pass

    def toggle_edit_mode(self, row, edit_mode, force=False):
        """切换编辑模式

        Args:
            row: 表格显示行号
            edit_mode: 是否进入编辑模式
            force: 为 True 时跳过防抖（用于搜索切换、批量取消等清理路径）
        """
        import time
        from utils.logger import global_logger

        # 防抖逻辑，避免频繁的模式切换（清理路径可强制跳过）
        if not force:
            current_time = time.time()
            if current_time - self._last_toggle_time < self._toggle_interval:
                global_logger.debug(f"编辑模式切换过于频繁，跳过本次操作，行: {row}")
                return
            self._last_toggle_time = current_time
        else:
            self._last_toggle_time = time.time()

        global_logger.debug(f"开始切换编辑模式，行: {row}, 编辑模式: {edit_mode}")

        if edit_mode:
            # 进入编辑模式
            global_logger.debug(f"进入编辑模式，行: {row}")
            if hasattr(self.table, 'editing_rows'):
                global_logger.debug(f"将行 {row} 添加到编辑行集合")
                self.table.editing_rows.add(row)

            # 优化配套：进入编辑模式时同步最新的 points_data 到 original_data
            # 必须使用原始数据下标（搜索模式下显示行 ≠ points_data 下标）
            data_index = row
            if hasattr(self.table, 'get_display_row_to_original_index'):
                data_index = self.table.get_display_row_to_original_index(row)
            if hasattr(self.table, 'points_data') and hasattr(self.table, 'original_data'):
                if (
                    isinstance(data_index, int)
                    and data_index >= 0
                    and data_index < len(self.table.points_data)
                    and data_index < len(self.table.original_data)
                ):
                    self.table.original_data[data_index] = dict(self.table.points_data[data_index])
                    global_logger.debug(
                        f"已同步points_data到original_data，显示行={row}，数据索引={data_index}"
                    )

            self._enter_edit_mode(row)
            global_logger.debug(f"进入编辑模式完成，行: {row}")
        else:
            # 退出编辑模式
            global_logger.debug(f"退出编辑模式，行: {row}")
            if hasattr(self.table, 'editing_rows') and row in self.table.editing_rows:
                global_logger.debug(f"从编辑行集合中移除行 {row}")
                self.table.editing_rows.remove(row)
            self._exit_edit_mode(row)
            global_logger.debug(f"退出编辑模式完成，行: {row}")
    
    def _enter_edit_mode(self, row):
        """进入编辑模式的具体处理"""
        is_event_data = getattr(self.table, 'is_event_data', False)
        if is_event_data:
            # 事件数据编辑模式处理
            self._enter_event_edit_mode(row)
        else:
            # 测点数据编辑模式处理
            self._enter_point_edit_mode(row)
        
        # 更新操作列按钮
        self.button_manager.update_buttons_to_edit_mode(row)
        
        # 确保表格获得焦点
        self.table.setFocus()
    
    def _enter_event_edit_mode(self, row):
        """事件数据进入编辑模式"""
        # 为事件标识符列创建输入框
        if hasattr(self.table, 'item'):
            event_code_item = self.table.item(row, 3)
            if event_code_item:
                current_event_code = event_code_item.text()
                # 清空底层的QTableWidgetItem，避免显示底层值
                empty_item = QTableWidgetItem('')
                empty_item.setFlags(empty_item.flags() & ~Qt.ItemFlag.ItemIsEditable)
                self.table.setItem(row, 3, empty_item)
                # 创建输入框
                event_code_edit = QLineEdit(self.table)
                event_code_edit.setText(current_event_code)
                event_code_edit.setStyleSheet(EDIT_LINEEDIT_STYLE)
                event_code_edit.setFixedHeight(EDIT_CELL_WIDGET_HEIGHT_PX)
                self.table.setCellWidget(row, 3, event_code_edit)

            # 为测点标识符列创建输入框
            point_key_item = self.table.item(row, 4)
            if point_key_item:
                current_point_key = point_key_item.text()
                # 清空底层的QTableWidgetItem，避免显示底层值
                empty_item = QTableWidgetItem('')
                empty_item.setFlags(empty_item.flags() & ~Qt.ItemFlag.ItemIsEditable)
                self.table.setItem(row, 4, empty_item)
                # 创建输入框
                point_key_edit = QLineEdit(self.table)
                point_key_edit.setText(current_point_key)
                point_key_edit.setStyleSheet(EDIT_LINEEDIT_STYLE)
                point_key_edit.setFixedHeight(EDIT_CELL_WIDGET_HEIGHT_PX)
                self.table.setCellWidget(row, 4, point_key_edit)

            # 为输出条件列创建输入框
            expression_item = self.table.item(row, 5)
            if expression_item:
                current_expression = expression_item.text()
                # 清空底层的QTableWidgetItem，避免显示底层值
                empty_item = QTableWidgetItem('')
                empty_item.setFlags(empty_item.flags() & ~Qt.ItemFlag.ItemIsEditable)
                self.table.setItem(row, 5, empty_item)
                # 创建输入框
                expression_edit = QLineEdit(self.table)
                expression_edit.setText(current_expression)
                expression_edit.setStyleSheet(EDIT_LINEEDIT_STYLE)
                expression_edit.setFixedHeight(EDIT_CELL_WIDGET_HEIGHT_PX)
                self.table.setCellWidget(row, 5, expression_edit)
        
        # 将事件类型列替换为下拉选择框
        if hasattr(self.table, 'item'):
            type_item = self.table.item(row, 2)
            if type_item:
                current_type_display = type_item.text()
                # 清空底层的QTableWidgetItem，避免显示底层值
                empty_item = QTableWidgetItem('')
                empty_item.setFlags(empty_item.flags() & ~Qt.ItemFlag.ItemIsEditable)
                self.table.setItem(row, 2, empty_item)
                # 创建下拉选择框
                event_type_combo = QComboBox(self.table)
                # 添加选项
                event_type_combo.addItems(list(self.data_formatter.event_type_mapping.keys()))
                # 设置当前选中项
                event_type_combo.setCurrentText(current_type_display)
                # 获取图标路径
                down_arrow_path = global_path_manager.get_icon_path("down_arrow.svg")
                # 确保路径使用正斜杠
                down_arrow_path = down_arrow_path.replace('\\', '/')
                # 设置样式（使用常量模板）
                event_type_combo.setStyleSheet(EDIT_COMBOBOX_STYLE_TEMPLATE.format(down_arrow_path))
                event_type_combo.setFixedHeight(EDIT_CELL_WIDGET_HEIGHT_PX)
                # 将下拉选择框添加到表格
                self.table.setCellWidget(row, 2, event_type_combo)
        
        # 清空输出测点列的原始QTableWidgetItem，避免底层数值显示
        empty_val_item = QTableWidgetItem('')
        empty_val_item.setFlags(empty_val_item.flags() & ~Qt.ItemFlag.ItemIsEditable)
        self.table.setItem(row, 6, empty_val_item)
        
        # 替换输出测点列为文本编辑框，支持换行展示
        # 获取事件数据中的值
        current_value = ''
        # 获取正确的数据索引（处理搜索筛选状态）
        data_index = row
        if hasattr(self.table, 'get_display_row_to_original_index'):
            data_index = self.table.get_display_row_to_original_index(row)
        
        if hasattr(self.table, 'points_data') and data_index >= 0 and data_index < len(self.table.points_data):
            point_data = self.table.points_data[data_index]
            if 'outParams' in point_data and point_data['outParams']:
                current_value = point_data['outParams'][0].get('val', '')
        # 创建文本编辑框
        from PyQt6.QtWidgets import QTextEdit
        value_edit = QTextEdit(self.table)
        value_edit.setText(current_value)
        value_edit.setStyleSheet(EDIT_TEXTEDIT_STYLE)
        # 存储组件引用，方便后续访问
        self.table.setCellWidget(row, 6, value_edit)
        
        # 隐藏当前行的发布值和发布时间列 - 清空内容
        empty_val_item = QTableWidgetItem('')
        empty_val_item.setFlags(empty_val_item.flags() & ~Qt.ItemFlag.ItemIsEditable)
        self.table.setItem(row, 7, empty_val_item)  # 发布值
        
        empty_time_item = QTableWidgetItem('')
        empty_time_item.setFlags(empty_time_item.flags() & ~Qt.ItemFlag.ItemIsEditable)
        self.table.setItem(row, 8, empty_time_item)  # 发布时间
    
    def _enter_point_edit_mode(self, row):
        """测点数据进入编辑模式"""
        data_index = row
        if hasattr(self.table, 'get_display_row_to_original_index'):
            data_index = self.table.get_display_row_to_original_index(row)

        point_data = {}
        if (
            hasattr(self.table, 'points_data')
            and isinstance(data_index, int)
            and 0 <= data_index < len(self.table.points_data)
        ):
            point_data = self.table.points_data[data_index]

        is_service_data = getattr(self.table, 'is_service_data', False)

        points_list = []
        if is_service_data:
            sup = getattr(self.table, 'device_points_supplier', None)
            if callable(sup):
                try:
                    points_list = sup() or []
                except Exception:
                    points_list = []
            self._enter_service_edit_mode(row, point_data, points_list)
            return

        # 为测点名称列创建输入框
        if hasattr(self.table, 'item'):
            name_item = self.table.item(row, 2)
            if name_item:
                current_name = name_item.text()
                # 清空底层的QTableWidgetItem，避免显示底层值
                empty_item = QTableWidgetItem('')
                empty_item.setFlags(empty_item.flags() & ~Qt.ItemFlag.ItemIsEditable)
                self.table.setItem(row, 2, empty_item)
                # 创建输入框
                name_edit = QLineEdit(self.table)
                name_edit.setText(current_name)
                name_edit.setStyleSheet(EDIT_LINEEDIT_STYLE)
                name_edit.setFixedHeight(EDIT_CELL_WIDGET_HEIGHT_PX)
                self.table.setCellWidget(row, 2, name_edit)

            # 标识符列 / 服务入参列
            key_item = self.table.item(row, 3)
            if key_item:
                current_key_display = key_item.text()
                empty_item = QTableWidgetItem('')
                empty_item.setFlags(empty_item.flags() & ~Qt.ItemFlag.ItemIsEditable)
                self.table.setItem(row, 3, empty_item)

                if is_service_data:
                    key_sel = ServicePointsMultiSelector(
                        self.table,
                        chevron_tooltip="选择入参测点（可多选）",
                    )
                    key_sel.set_options(keys_for_service_input_params(points_list))
                    key_sel.set_value(point_data.get('key', '') if isinstance(point_data, dict) else '')
                    self.table.setCellWidget(row, 3, key_sel)
                else:
                    key_edit = QLineEdit(self.table)
                    key_edit.setText(current_key_display)
                    key_edit.setStyleSheet(EDIT_LINEEDIT_STYLE)
                    key_edit.setFixedHeight(EDIT_CELL_WIDGET_HEIGHT_PX)
                    self.table.setCellWidget(row, 3, key_edit)

        # 清空值列的原始QTableWidgetItem，避免底层数值显示
        empty_val_item = QTableWidgetItem('')
        empty_val_item.setFlags(empty_val_item.flags() & ~Qt.ItemFlag.ItemIsEditable)
        self.table.setItem(row, 4, empty_val_item)

        # 替换值列为编辑组件
        current_value = ''
        if isinstance(point_data, dict):
            current_value = point_data.get('val', '')

        # 检查是否为服务数据
        if is_service_data:
            val_sel = ServicePointsMultiSelector(
                self.table,
                chevron_tooltip="选择出参测点（可多选）",
            )
            val_sel.set_options(keys_for_service_output_params(points_list))
            val_sel.set_value(current_value if isinstance(current_value, str) else str(current_value))
            self.table.setCellWidget(row, 4, val_sel)
        else:
            # 普通测点数据：使用自定义编辑组件
            value_edit_widget = ValueEditWidget(
                self.table,
                data_type=point_data.get("dataType") or point_data.get("modelPointDataType"),
                point_key=point_data.get("key") or point_data.get("identifier"),
            )
            # 设置值，从保存的字符串解析
            value_edit_widget.set_value(current_value)
            # 存储组件引用，方便后续访问
            self.table.setCellWidget(row, 4, value_edit_widget)
            self._span_value_edit_cell(row, 2)
            try:
                sz = self.table.size()
                self.table.resizeEvent(QResizeEvent(sz, sz))
            except Exception:
                pass

        # 隐藏当前行的发布值和发布时间列 - 清空内容
        empty_val_item = QTableWidgetItem('')
        empty_val_item.setFlags(empty_val_item.flags() & ~Qt.ItemFlag.ItemIsEditable)
        self.table.setItem(row, 5, empty_val_item)

        empty_time_item = QTableWidgetItem('')
        empty_time_item.setFlags(empty_time_item.flags() & ~Qt.ItemFlag.ItemIsEditable)
        self.table.setItem(row, 6, empty_time_item)

    def _enter_service_edit_mode(self, row, service_data, points_list):
        """服务数据进入行内编辑模式。"""
        if not hasattr(self.table, 'item'):
            return

        def replace_with_line_edit(col, value):
            empty_item = QTableWidgetItem('')
            empty_item.setFlags(empty_item.flags() & ~Qt.ItemFlag.ItemIsEditable)
            self.table.setItem(row, col, empty_item)
            edit = QLineEdit(self.table)
            edit.setText(str(value or ''))
            edit.setStyleSheet(EDIT_LINEEDIT_STYLE)
            edit.setFixedHeight(EDIT_CELL_WIDGET_HEIGHT_PX)
            self.table.setCellWidget(row, col, edit)

        replace_with_line_edit(2, service_data.get('ServiceName', ''))
        replace_with_line_edit(3, service_data.get('identifier', ''))

        empty_key_item = QTableWidgetItem('')
        empty_key_item.setFlags(empty_key_item.flags() & ~Qt.ItemFlag.ItemIsEditable)
        self.table.setItem(row, 4, empty_key_item)
        key_sel = ServicePointsMultiSelector(
            self.table,
            chevron_tooltip="选择入参测点（可多选）",
        )
        key_sel.set_options(keys_for_service_input_params(points_list))
        key_sel.set_value(service_data.get('key', '') if isinstance(service_data, dict) else '')
        self.table.setCellWidget(row, 4, key_sel)

        empty_val_item = QTableWidgetItem('')
        empty_val_item.setFlags(empty_val_item.flags() & ~Qt.ItemFlag.ItemIsEditable)
        self.table.setItem(row, 5, empty_val_item)
        val_sel = ServicePointsMultiSelector(
            self.table,
            chevron_tooltip="选择出参测点（可多选）",
        )
        val_sel.set_options(keys_for_service_output_params(points_list))
        current_value = service_data.get('val', '') if isinstance(service_data, dict) else ''
        val_sel.set_value(current_value if isinstance(current_value, str) else str(current_value))
        self.table.setCellWidget(row, 5, val_sel)

        for col in (6, 7):
            empty_item = QTableWidgetItem('')
            empty_item.setFlags(empty_item.flags() & ~Qt.ItemFlag.ItemIsEditable)
            self.table.setItem(row, col, empty_item)
    
    def _add_edit_mode_visual_feedback(self, row):
        """添加编辑模式的视觉反馈"""
        # 为编辑行添加背景色，提高辨识度
        for col in range(self.table.columnCount()):
            item = self.table.item(row, col)
            if item:
                # 保存原始背景色
                original_bg = item.background()
                item.setData(Qt.ItemDataRole.UserRole + 1, original_bg)
                # 设置编辑模式背景色
                item.setBackground(QColor(30, 30, 30, 128))
            else:
                # 如果单元格没有item，创建一个并设置背景色
                empty_item = QTableWidgetItem('')
                empty_item.setFlags(empty_item.flags() & ~Qt.ItemFlag.ItemIsEditable)
                empty_item.setData(Qt.ItemDataRole.UserRole + 1, QColor(0, 0, 0, 0))  # 透明背景
                empty_item.setBackground(QColor(30, 30, 30, 128))
                self.table.setItem(row, col, empty_item)
    
    def _remove_edit_mode_visual_feedback(self, row):
        """移除编辑模式的视觉反馈"""
        # 恢复原始背景色
        for col in range(self.table.columnCount()):
            item = self.table.item(row, col)
            if item:
                # 恢复原始背景色
                original_bg = item.data(Qt.ItemDataRole.UserRole + 1)
                if original_bg is not None:
                    item.setBackground(original_bg)
                else:
                    item.setBackground(QColor(0, 0, 0, 0))  # 透明背景
            else:
                # 如果单元格没有item，创建一个并设置透明背景
                empty_item = QTableWidgetItem('')
                empty_item.setFlags(empty_item.flags() & ~Qt.ItemFlag.ItemIsEditable)
                empty_item.setBackground(QColor(0, 0, 0, 0))  # 透明背景
                self.table.setItem(row, col, empty_item)
    
    def _exit_edit_mode(self, row):
        """退出编辑模式的具体处理"""
        is_event_data = getattr(self.table, 'is_event_data', False)
        if is_event_data:
            # 事件数据退出编辑模式
            self._exit_event_edit_mode(row)
        else:
            # 测点数据退出编辑模式
            self._exit_point_edit_mode(row)
        
        # 恢复发布值和发布时间的显示 - 获取最新数据并更新
        self._restore_publish_data(row)
        
        # 更新操作列按钮
        self.button_manager.update_buttons_to_view_mode(row)
    
    def _exit_event_edit_mode(self, row):
        """事件数据退出编辑模式"""
        # 直接移除单元格组件，不保存编辑框中的值
        if hasattr(self.table, 'cellWidget'):
            # 移除事件类型列的下拉选择框
            event_type_combo = self.table.cellWidget(row, 2)
            if event_type_combo:
                self.table.setCellWidget(row, 2, None)
            
            # 移除事件标识符列的输入框
            event_code_edit = self.table.cellWidget(row, 3)
            if event_code_edit:
                self.table.setCellWidget(row, 3, None)
            
            # 移除测点标识符列的输入框
            point_key_edit = self.table.cellWidget(row, 4)
            if point_key_edit:
                self.table.setCellWidget(row, 4, None)
            
            # 移除输出条件列的输入框
            expression_edit = self.table.cellWidget(row, 5)
            if expression_edit:
                self.table.setCellWidget(row, 5, None)
            
            # 移除输出测点列的文本编辑框
            value_edit = self.table.cellWidget(row, 6)
            if value_edit:
                self.table.setCellWidget(row, 6, None)
        
        # 获取正确的数据索引（处理搜索筛选状态）
        data_index = row
        if hasattr(self.table, 'get_display_row_to_original_index'):
            data_index = self.table.get_display_row_to_original_index(row)
        
        # 重新填充表格项的值
        if hasattr(self.table, 'points_data') and data_index >= 0 and data_index < len(self.table.points_data):
            point_data = self.table.points_data[data_index]
            # 事件类型列
            event_type = point_data.get('type', '')
            display_type = self.data_formatter.get_event_type_display(event_type)
            type_item = self.table.item(row, 2)
            if type_item:
                type_item.setText(display_type)
            
            # 事件标识符列
            code = point_data.get('code', '')
            code_item = self.table.item(row, 3)
            if code_item:
                code_item.setText(str(code))
            
            # 测点标识符列
            out_params = point_data.get('outParams', [{}])
            key = out_params[0].get('key', '') if out_params else ''
            key_item = self.table.item(row, 4)
            if key_item:
                key_item.setText(str(key))
            
            # 输出条件列
            expression = point_data.get('expression', '')
            expression_item = self.table.item(row, 5)
            if expression_item:
                expression_item.setText(str(expression))
            
            # 输出测点列
            val = out_params[0].get('val', '') if out_params else ''
            val_item = self.table.item(row, 6)
            if val_item:
                val_item.setText(str(val))
    
    def _exit_point_edit_mode(self, row):
        """测点数据退出编辑模式"""
        # 直接移除单元格组件，不保存编辑框中的值
        if hasattr(self.table, 'cellWidget'):
            # 移除测点名称列的输入框
            name_edit = self.table.cellWidget(row, 2)
            if name_edit:
                self.table.setCellWidget(row, 2, None)
            
            # 移除标识符列的输入框
            key_edit = self.table.cellWidget(row, 3)
            if key_edit:
                self.table.setCellWidget(row, 3, None)

            if getattr(self.table, 'is_service_data', False):
                service_input = self.table.cellWidget(row, 4)
                if service_input:
                    self.table.setCellWidget(row, 4, None)
                service_output = self.table.cellWidget(row, 5)
                if service_output:
                    self.table.setCellWidget(row, 5, None)
            
            # 移除值列的编辑组件（测点 Tab 编辑态曾合并 col4+col5）
            value_widget = self.table.cellWidget(row, 4)
            if value_widget:
                self.table.setCellWidget(row, 4, None)
            if not getattr(self.table, 'is_service_data', False):
                self._unspan_value_edit_cell(row)

        # 获取正确的数据索引（处理搜索筛选状态）
        data_index = row
        if hasattr(self.table, 'get_display_row_to_original_index'):
            data_index = self.table.get_display_row_to_original_index(row)
        
        # 重新填充表格项的值
        if hasattr(self.table, 'points_data') and data_index >= 0 and data_index < len(self.table.points_data):
            point_data = self.table.points_data[data_index]
            
            # 检查是否为服务数据
            is_service_data = getattr(self.table, 'is_service_data', False)
            
            if is_service_data:
                # 服务数据：第 2 列服务名称，第 3 列标识符
                service_name = point_data.get('ServiceName', '')
                service_name_item = self.table.item(row, 2)
                if service_name_item:
                    service_name_item.setText(str(service_name))

                identifier = point_data.get('identifier', '')
                identifier_item = self.table.item(row, 3)
                if identifier_item:
                    identifier_item.setText(str(identifier))
                
                # 标识符列（入参测点）
                key = point_data.get('key', '')
                key_item = self.table.item(row, 4)
                if key_item:
                    key_item.setText(format_service_input_keys_for_table(key))
                
                # 值列（出参测点）
                val = point_data.get('val', '')
                display_text = format_service_input_keys_for_table(val)
                val_item = self.table.item(row, 5)
                if val_item:
                    val_item.setText(display_text)
            else:
                # 普通测点数据
                # 测点名称列
                name = point_data.get('_name', '')
                name_item = self.table.item(row, 2)
                if name_item:
                    name_item.setText(str(name))
                
                # 标识符列
                key = point_data.get('key', '')
                key_item = self.table.item(row, 3)
                if key_item:
                    key_item.setText(str(key))
                
                # 值列
                val = point_data.get('val', '')
                unit = point_data.get('unit', '')
                # 使用_get_display_text方法解析前端显示文本
                display_text = self.table._get_display_text(val)
                if unit and unit != 'None':
                    display_text = f"{display_text}  {unit}"
                val_item = self.table.item(row, 4)
                if val_item:
                    val_item.setText(display_text)

        # ✅ v2.0新增：使RealtimeUpdater的缓存失效（编辑可能改变了数据格式）
        if hasattr(self.table, 'realtime_updater') and self.table.realtime_updater:
            self.table.realtime_updater.invalidate_format_cache()
            self.table.realtime_updater.invalidate_column_mapping_cache()

    def _restore_publish_data(self, row):
        """恢复发布值和发布时间的显示"""
        is_event_data = getattr(self.table, 'is_event_data', False)
        is_service_data = getattr(self.table, 'is_service_data', False)
        key = ''

        if is_service_data and hasattr(self.table, 'points_data'):
            idx = (
                self.table.utils._get_safe_data_index(row)
                if hasattr(self.table, 'utils') and self.table.utils
                else row
            )
            if isinstance(idx, int) and 0 <= idx < len(self.table.points_data):
                key = str(self.table.points_data[idx].get('key', '') or '')
        elif hasattr(self.table, 'item'):
            if is_event_data:
                # 事件数据：测点标识符列
                point_key_item = self.table.item(row, 4)
                if point_key_item:
                    key = point_key_item.text()
            else:
                # 测点数据：标识符列
                key_item = self.table.item(row, 3)
                if key_item:
                    key = key_item.text()
        
        if key and hasattr(self.table, 'get_latest_point_data'):
            latest_data = self.table.get_latest_point_data(key) or {}
            # 更新发布值列
            publish_col_index = 7 if is_event_data else (6 if is_service_data else 5)
            _pv = latest_data.get('publish_val')
            latest_val = '' if _pv is None else str(_pv).strip()
            
            # 确保发布值始终是超链接类型
            if hasattr(self.table, 'item'):
                latest_val_item = self.table.item(row, publish_col_index)
                # 检查是否是超链接项，或者是否需要创建新的超链接项
                if latest_val_item is None or latest_val_item.data(Qt.ItemDataRole.UserRole) != "hyperlink":
                    # 创建新的超链接项
                    if hasattr(self.table, '_create_hyperlink_item'):
                        latest_val_item = self.table._create_hyperlink_item(latest_val)
                        self.table.setItem(row, publish_col_index, latest_val_item)  # 发布值
                else:
                    # 更新现有超链接项的文本
                    latest_val_item.setText(latest_val)
            
            # 更新发布时间列：无发布值或 ts 无效时不显示（与 PointsTableCore._update_publish_columns 一致）
            time_col_index = 8 if is_event_data else (7 if is_service_data else 6)
            formatted_time = ''
            show_time = bool(latest_val)
            if show_time:
                if hasattr(self.table, '_normalize_publish_ts_for_compare'):
                    show_time = self.table._normalize_publish_ts_for_compare(latest_data.get('ts')) > 0
                else:
                    try:
                        show_time = float(latest_data.get('ts') or 0) > 0
                    except (TypeError, ValueError):
                        show_time = bool(latest_data.get('ts'))
            if show_time:
                latest_ts = latest_data.get('ts', 0)
                if hasattr(self.table, 'format_timestamp'):
                    formatted_time = self.table.format_timestamp(latest_ts)
                else:
                    formatted_time = self.data_formatter.format_timestamp(latest_ts)
            
            if hasattr(self.table, 'item'):
                time_item = self.table.item(row, time_col_index)
                if time_item is not None:
                    time_item.setText(formatted_time)
                else:
                    time_item = QTableWidgetItem(formatted_time)
                    time_item.setFlags(time_item.flags() & ~Qt.ItemFlag.ItemIsEditable)
                    self.table.setItem(row, time_col_index, time_item)  # 发布时间
            
            # 应用降低亮度逻辑
            if hasattr(self.table, 'apply_dimmed_logic'):
                self.table.apply_dimmed_logic(row, latest_val_item, time_item, latest_data)
    
