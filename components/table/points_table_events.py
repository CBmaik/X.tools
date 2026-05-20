from PyQt6.QtCore import Qt
from utils.timestamp_cache import global_timestamp_cache
from utils.log.config import config
from utils.logger import global_logger, debug_log


class PointsTableEvents:
    """测点列表事件处理器，负责事件处理和用户交互"""

    def __init__(self, table):
        self.table = table

        # 时间戳缓存器
        self._ts_cache = global_timestamp_cache

    def on_cell_clicked(self, row, column):
        """单元格点击事件处理，实现发布值超链接跳转逻辑"""
        # 确定发布值列的索引：事件数据为第8列，测点数据为第5列（偏移+1）
        publish_col_index = 8 if self.table.is_event_data else (6 if self.table.is_service_data else 5)

        # 检查是否点击了发布值列
        if column == publish_col_index:
            # 获取点击的单元格
            item = self.table.item(row, column)
            if item:
                # 检查是否为超链接项
                if item.data(Qt.ItemDataRole.UserRole) == "hyperlink":
                    # 使用统一的安全索引获取方法（防止搜索模式下越界）
                    data_index = self.table.utils._get_safe_data_index(row)
                    if data_index < 0 or data_index >= len(self.table.points_data):
                        from utils.logger import global_logger
                        global_logger.warning(
                            f"on_cell_clicked: 无效的数据索引 - "
                            f"物理行={row}, 数据索引={data_index}, points_data长度={len(self.table.points_data)}"
                        )
                        return

                    # 获取当前行的数据（使用安全的数据索引）
                    point_data = self.table.points_data[data_index]

                    # 获取测点key和名称
                    if self.table.is_event_data:
                        # 事件数据
                        key = point_data.get('outParams', [{}])[0].get('key', '') if point_data.get('outParams') else ''
                        point_name = point_data.get('code', '')
                    else:
                        # 测点数据
                        key = point_data.get('key', '')
                        point_name = point_data.get('_name', '')

                    # 调用父组件的show_point_history方法显示历史数据
                    if hasattr(self.table.parent, 'show_point_history'):
                        # 始终传递完整的原始数据源（避免过滤数据不完整）
                        complete_data = self.table.utils._get_complete_data_source()
                        self.table.parent.show_point_history(self.table.file_name, complete_data, key, point_name)

    def on_scroll(self, value):
        """滚动事件处理（简化版：单层控制 + 脏行回填）"""
        current_time = self._ts_cache.get_now(force_refresh=True) * 1000

        throttle_ms = float(getattr(self.table, 'scroll_throttle', 50))
        if current_time - self.table.last_scroll_time < throttle_ms:
            return

        if self.table._is_rendering:
            return

        self.table.last_scroll_time = current_time

        try:
            self._backfill_dirty_rows()
            gate = self.table.get_viewport_render_gate()
            prev = getattr(self.table, '_last_scroll_fill_gate', None)
            need_fill = prev != gate
            if need_fill:
                self.table._last_scroll_fill_gate = gate
                self.table._fill_data_from_scroll = True
                try:
                    self.table.fill_data(is_initial_load=False)
                finally:
                    self.table._fill_data_from_scroll = False
                self.table._scroll_fill_run_count = getattr(
                    self.table, '_scroll_fill_run_count', 0) + 1
                if getattr(config, 'POINTS_TABLE_SCROLL_METRICS_ENABLED', False):
                    debug_log(
                        f"[PointsTable] 滚动执行 fill_data gate={gate} "
                        f"runs={self.table._scroll_fill_run_count} skips={getattr(self.table, '_scroll_fill_skip_count', 0)}"
                    )
            else:
                self.table._scroll_fill_skip_count = getattr(
                    self.table, '_scroll_fill_skip_count', 0) + 1
                if getattr(config, 'POINTS_TABLE_SCROLL_METRICS_ENABLED', False):
                    debug_log(
                        f"[PointsTable] 滚动跳过 fill_data gate={gate} "
                        f"skips={self.table._scroll_fill_skip_count} runs={getattr(self.table, '_scroll_fill_run_count', 0)}"
                    )
        except Exception as e:
            global_logger.warning(f"on_scroll 处理失败: {e}")

    def _backfill_dirty_rows(self):
        """回填脏行（简化版）"""
        if not hasattr(self.table, 'realtime_updater') or not self.table.realtime_updater:
            return

        try:
            if hasattr(self.table, 'visible_region_mgr') and self.table.visible_region_mgr:
                self.table.visible_region_mgr.update_and_backfill()
        except Exception:
            pass

    def _add_header_checkbox(self):
        """添加表头复选框"""
        from PyQt6.QtWidgets import QCheckBox, QWidget, QHBoxLayout, QTableWidgetItem
        from components.table.points_table_ui import CHECKBOX_STYLE

        # 创建复选框
        header_checkbox = QCheckBox()
        header_checkbox.setStyleSheet(CHECKBOX_STYLE)
        header_checkbox.setCursor(Qt.CursorShape.PointingHandCursor)

        # 绑定点击事件
        header_checkbox.stateChanged.connect(lambda state: self._toggle_all_checkboxes(state == 2))

        # 创建容器并添加复选框
        checkbox_widget = QWidget()
        layout = QHBoxLayout(checkbox_widget)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setAlignment(Qt.AlignmentFlag.AlignCenter)
        layout.addWidget(header_checkbox)

        # 设置复选框列宽度
        self.table.horizontalHeader().setSectionResizeMode(0, self.table.horizontalHeader().ResizeMode.Fixed)
        self.table.horizontalHeader().resizeSection(0, 50)

        # 保存表头复选框引用
        self.table.header_checkbox = header_checkbox

        # 添加占位符到表头
        placeholder_item = QTableWidgetItem()
        self.table.setHorizontalHeaderItem(0, placeholder_item)

        # 添加复选框到表头
        header = self.table.horizontalHeader()
        header.setMinimumHeight(40)
        checkbox_widget.setParent(header)

        # 设置复选框位置
        def update_checkbox_position():
            left = header.sectionPosition(0)
            width = header.sectionSize(0)
            height = header.height()
            checkbox_widget.setGeometry(left, 0, width, height)

        # 初始设置位置并连接大小变化事件
        update_checkbox_position()
        header.sectionResized.connect(update_checkbox_position)

    def _toggle_all_checkboxes(self, checked):
        """切换所有复选框状态（性能优化：批量更新UI）

        分两阶段更新，减少UI重绘次数：
        - 阶段1：批量更新数据层（checkbox_states字典）
        - 阶段2：批量更新UI层（禁用重绘后统一更新）
        """
        # 使用表格的实际显示行数（排除添加按钮行）
        display_row_count = self.table.rowCount() - 1  # -1 排除添加按钮行

        # 阶段1：先批量更新数据层（快速，无UI操作）
        checked_count = 0
        for display_row in range(display_row_count):
            # 转换为原始数据索引（处理搜索模式）
            original_idx = self.table.get_display_row_to_original_index(display_row)
            if original_idx >= 0:
                # 更新状态字典
                self.table.checkbox_states[original_idx] = checked
                checked_count += 1

        # 阶段2：再批量更新UI层（减少重绘次数）
        self.table.setUpdatesEnabled(False)
        try:
            for display_row in range(display_row_count):
                # 更新UI组件
                widget = self.get_widget_safe(display_row, 0)
                if widget:
                    if hasattr(widget, 'children'):
                        for child in widget.children():
                            if hasattr(child, 'setChecked'):
                                child.setChecked(checked)
                                break
                    elif hasattr(widget, 'setChecked'):
                        widget.setChecked(checked)
        finally:
            self.table.setUpdatesEnabled(True)

        # 使用实际计数的选中数量
        self.table._checked_count = checked_count if checked else 0
        self.table.checkbox_state_changed.emit(checked)

        # 发射带计数的信号
        if hasattr(self.table, 'checkbox_count_changed'):
            self.table.checkbox_count_changed.emit(self.table._checked_count)

    def get_selected_rows(self):
        """获取所有选中行的原始索引列表

        Returns:
            list: 选中的行索引列表（已转换为原始数据索引）
        """
        selected_rows = []
        for row in range(self.table.rowCount() - 1):  # -1 排除添加按钮行
            widget = self.get_widget_safe(row, 0)
            if widget:
                checkbox = None
                # 检查是否是容器，如果是，查找其中的复选框
                if hasattr(widget, 'children'):
                    for child in widget.children():
                        if hasattr(child, 'isChecked'):
                            checkbox = child
                            break
                # 如果直接是复选框
                elif hasattr(widget, 'isChecked'):
                    checkbox = widget

                if checkbox and checkbox.isChecked():
                    # 如果在搜索模式下，转换为原始索引
                    original_idx = self.table.get_display_row_to_original_index(row)
                    selected_rows.append(original_idx)

        return selected_rows

    def clear_all_checkboxes(self):
        """清除所有复选框的勾选状态"""
        for row in list(self.table.checkbox_states.keys()):
            self.table.checkbox_states[row] = False

        for row in range(len(self.table.points_data)):
            widget = self.get_widget_safe(row, 0)
            if widget:
                if hasattr(widget, 'children'):
                    for child in widget.children():
                        if hasattr(child, 'setChecked'):
                            child.setChecked(False)
                            break
                elif hasattr(widget, 'setChecked'):
                    widget.setChecked(False)

        if hasattr(self.table, 'header_checkbox') and self.table.header_checkbox:
            self.table.header_checkbox.setChecked(False)

        self.table._checked_count = 0
        self.table.checkbox_state_changed.emit(False)

        # 发射带计数的信号（清除后计数为0）
        if hasattr(self.table, 'checkbox_count_changed'):
            self.table.checkbox_count_changed.emit(0)

    def recalculate_checked_count(self):
        """根据checkbox_states重新计算_checked_count

        在搜索模式切换、数据刷新等场景下调用，确保计数器准确。
        """
        count = sum(1 for checked in self.table.checkbox_states.values() if checked)
        self.table._checked_count = count
        self.table.checkbox_state_changed.emit(count > 0)
        if hasattr(self.table, 'checkbox_count_changed'):
            self.table.checkbox_count_changed.emit(count)
        return count

    def get_widget_safe(self, logical_row, col):
        """安全获取单元格widget（自动进行物理/逻辑转换）"""
        physical_row = self.table.logical_to_physical(logical_row)
        if not self.table.is_valid_physical(physical_row):
            return None
        return self.table.cellWidget(physical_row, col)
