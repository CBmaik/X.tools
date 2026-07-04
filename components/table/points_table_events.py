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
        self._viewport_sync_timer = None
        self._scroll_idle_timer = None
        self._last_backfill_time = 0.0

    def _viewport_buffer(self) -> int:
        from utils.runtime_tuning import viewport_backfill_buffer

        return viewport_backfill_buffer()

    def _schedule_viewport_sync(self) -> None:
        """滚动合帧：布局稳定后再同步视口发布列与操作按钮。"""
        if getattr(self.table, '_cleaned', False):
            return
        if self._viewport_sync_timer is None:
            from PyQt6.QtCore import QTimer
            self._viewport_sync_timer = QTimer(self.table)
            self._viewport_sync_timer.setSingleShot(True)
            self._viewport_sync_timer.timeout.connect(self._flush_viewport_sync)
        self._viewport_sync_timer.start(16)

    def _schedule_scroll_idle_backfill(self) -> None:
        """滚动停止后强制视口同步 + 脏行回填，避免节流导致末次滚动未处理。"""
        if getattr(self.table, '_cleaned', False):
            return
        if self._scroll_idle_timer is None:
            from PyQt6.QtCore import QTimer
            from utils.runtime_tuning import scroll_idle_backfill_ms

            self._scroll_idle_timer = QTimer(self.table)
            self._scroll_idle_timer.setSingleShot(True)
            self._scroll_idle_timer.timeout.connect(self._on_scroll_idle)
            self._scroll_idle_ms = scroll_idle_backfill_ms()
        self._scroll_idle_timer.start(self._scroll_idle_ms)

    def _on_scroll_idle(self) -> None:
        if getattr(self.table, '_cleaned', False):
            return
        try:
            self._backfill_dirty_rows(force=True)
            self.table.sync_viewport_content(
                buffer=self._viewport_buffer(),
                force_actions=False,
                force=True,
            )
        except Exception as e:
            global_logger.warning(f"滚动 idle 回填失败: {e}")

    def _flush_viewport_sync(self) -> None:
        if getattr(self.table, '_cleaned', False):
            return
        if getattr(self.table, '_is_rendering', False):
            self._schedule_viewport_sync()
            return
        try:
            self.table.sync_viewport_content(
                buffer=self._viewport_buffer(),
                force_actions=False,
            )
        except Exception as e:
            global_logger.warning(f"视口同步失败: {e}")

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
                    show_history = getattr(self.table.parent, 'show_point_history', None)
                    if show_history:
                        complete_data = self.table.utils._get_complete_data_source()
                        show_history(self.table.file_name, complete_data, key, point_name)

    def on_scroll(self, value):
        """滚动事件：视口同步始终合帧调度；脏行回填单独节流 + idle 兜底。"""
        if getattr(self.table, '_cleaned', False):
            return
        if self.table._is_rendering:
            self._schedule_viewport_sync()
            self._schedule_scroll_idle_backfill()
            return

        # 视口发布列同步不受 scroll_throttle 影响（避免末次滚动被吞）
        self._schedule_viewport_sync()
        self._schedule_scroll_idle_backfill()

        current_time = self._ts_cache.get_now() * 1000
        from utils.runtime_tuning import table_scroll_throttle_ms

        throttle_ms = float(table_scroll_throttle_ms())
        if current_time - self.table.last_scroll_time < throttle_ms:
            return

        self.table.last_scroll_time = current_time

        try:
            self._backfill_dirty_rows()
        except Exception as e:
            global_logger.warning(f"on_scroll 处理失败: {e}")

    def _backfill_dirty_rows(self, *, force: bool = False):
        """回填脏行（简化版）"""
        if not self.table.realtime_updater:
            return

        if not force:
            from utils.runtime_tuning import scroll_backfill_debounce_ms

            now = self._ts_cache.get_now() * 1000
            debounce_ms = scroll_backfill_debounce_ms()
            if debounce_ms > 0 and (now - self._last_backfill_time) < debounce_ms:
                return
            self._last_backfill_time = now

        try:
            if self.table.visible_region_mgr:
                self.table.visible_region_mgr.update_and_backfill(
                    buffer=self._viewport_buffer(),
                    skip_debounce=force,
                )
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
        self.table.horizontalHeader().resizeSection(0, 48)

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
            try:
                left = header.sectionPosition(0)
                width = header.sectionSize(0)
                height = header.height()
                checkbox_widget.setGeometry(left, 0, width, height)
            except (RuntimeError, Exception):
                pass

        # 初始设置位置（信号连接由 PointsTableCore 统一处理）
        update_checkbox_position()
        
        # 保存复选框widget引用，供 PointsTableCore._update_header_checkbox_position 使用
        self.table._header_checkbox_widget = checkbox_widget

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
        model = getattr(self.table, 'points_model', None)
        self.table.setUpdatesEnabled(False)
        try:
            if model is not None:
                from PyQt6.QtCore import Qt
                for display_row in range(display_row_count):
                    self.table.checkbox_states[display_row] = checked
                if display_row_count > 0:
                    model.dataChanged.emit(
                        model.index(0, 0),
                        model.index(display_row_count - 1, 0),
                        [Qt.ItemDataRole.CheckStateRole],
                    )
            else:
                for display_row in range(display_row_count):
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
        self.table.checkbox_count_changed.emit(self.table._checked_count)

    def get_selected_rows(self):
        """获取所有选中行的原始索引列表

        Returns:
            list: 选中的行索引列表（已转换为原始数据索引）
        """
        selected_rows = []
        use_model = getattr(self.table, 'points_model', None) is not None
        for row in range(self.table.rowCount() - 1):
            is_checked = False
            if use_model:
                is_checked = bool(self.table.checkbox_states.get(row, False))
            else:
                widget = self.get_widget_safe(row, 0)
                if widget:
                    checkbox = None
                    if hasattr(widget, 'children'):
                        for child in widget.children():
                            if hasattr(child, 'isChecked'):
                                checkbox = child
                                break
                    elif hasattr(widget, 'isChecked'):
                        checkbox = widget
                    if checkbox:
                        is_checked = checkbox.isChecked()
            if is_checked:
                original_idx = self.table.get_display_row_to_original_index(row)
                selected_rows.append(original_idx)
        return selected_rows

    def clear_all_checkboxes(self):
        """清除所有复选框的勾选状态"""
        display_row_count = max(0, self.table.rowCount() - 1)
        for row in list(self.table.checkbox_states.keys()):
            self.table.checkbox_states[row] = False
        for row in range(display_row_count):
            self.table.checkbox_states[row] = False

        model = getattr(self.table, 'points_model', None)
        if model is not None:
            if display_row_count > 0:
                model.dataChanged.emit(
                    model.index(0, 0),
                    model.index(display_row_count - 1, 0),
                    [Qt.ItemDataRole.CheckStateRole],
                )
        else:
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

        if self.table.header_checkbox:
            self.table.header_checkbox.setChecked(False)

        self.table._checked_count = 0
        self.table.checkbox_state_changed.emit(False)

        # 发射带计数的信号（清除后计数为0）
        self.table.checkbox_count_changed.emit(0)

    def recalculate_checked_count(self):
        """根据checkbox_states重新计算_checked_count

        在搜索模式切换、数据刷新等场景下调用，确保计数器准确。
        """
        count = sum(1 for checked in self.table.checkbox_states.values() if checked)
        self.table._checked_count = count
        self.table.checkbox_state_changed.emit(count > 0)
        self.table.checkbox_count_changed.emit(count)
        return count

    def get_widget_safe(self, logical_row, col):
        """安全获取单元格widget（自动进行物理/逻辑转换）"""
        physical_row = self.table.logical_to_physical(logical_row)
        if not self.table.is_valid_physical(physical_row):
            return None
        return self.table.cellWidget(physical_row, col)
