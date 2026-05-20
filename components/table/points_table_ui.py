from PyQt6.QtWidgets import QHBoxLayout, QVBoxLayout, QWidget, QTableWidgetItem, QPushButton
from PyQt6.QtCore import Qt
from components.common.table_button_manager import TableButtonManager

# 模块级样式常量（统一管理，避免重复定义）
CHECKBOX_STYLE = """QCheckBox {
                margin-left: 10px;
                color: rgba(255, 255, 255, 0.3);
            }
            QCheckBox::indicator {
                width: 14px;
                height: 14px;
                border: 1px solid rgba(255, 255, 255, 0.3);
                border-radius: 3px;
                background: transparent;
            }
            QCheckBox::indicator:hover {
                border: 1px solid rgba(0, 152, 255, 0.3);
            }
            QCheckBox::indicator:checked {
                border: 1px solid rgba(0, 122, 204, 0.8);
                background: rgba(0, 122, 204, 0.8);
                image: url('data:image/svg+xml;utf8,<svg xmlns="http://www.w3.org/2000/svg" width="14" height="14" viewBox="0 0 14 14"><circle cx="7" cy="7" r="4" fill="rgba(255, 255, 255, 0.8)"/></svg>');
            }
            QCheckBox:disabled {
                color: rgba(102, 102, 102, 0.3);
            }
            QCheckBox::indicator:disabled {
                border: 1px solid rgba(102, 102, 102, 0.3);
                background: transparent;
            }
            QCheckBox::indicator:disabled:checked {
                background: rgba(102, 102, 102, 0.8);
                image: url('data:image/svg+xml;utf8,<svg xmlns="http://www.w3.org/2000/svg" width="14" height="14" viewBox="0 0 14 14"><circle cx="7" cy="7" r="4" fill="rgba(255, 255, 255, 0.8)"/></svg>');
            }"""

ADD_BUTTON_STYLE = """QPushButton {
                background: transparent;
                color: rgba(255, 255, 255, 0.8);
                border: none;
                border-radius: 4px;
                padding: 4px 12px;
                font-size: 12px;
                min-height: 24px;
            }
            QPushButton:hover {
                background: rgba(255, 255, 255, 0.1);
            }
            QPushButton:pressed {
                background: rgba(255, 255, 255, 0.2);
            }"""


class PointsTableUI:
    """测点表格UI功能类"""

    # 类级别引用模块常量（向后兼容）
    CHECKBOX_STYLE = CHECKBOX_STYLE
    ADD_BUTTON_STYLE = ADD_BUTTON_STYLE

    def __init__(self, table):
        self.table = table
        self.checkbox_pool = []
        self.button_pool = []
        self.checkbox_style = self.CHECKBOX_STYLE
        self.add_button_style = self.ADD_BUTTON_STYLE
        self.row_heights = {}
        self.MAX_POOL_SIZE = 200  # 组件池大小上限，防止内存无限增长（从500降到200）

        estimated_rows = getattr(table, 'total_rows', 500)
        visible_rows = min(estimated_rows, 100)  # 假设可视区域最多100行
        pool_target = min(self.MAX_POOL_SIZE, max(50, int(visible_rows * 1.5)))
        pool_first = max(16, min(48, visible_rows + 16))
        self._checkbox_pool_target = pool_target

        from PyQt6.QtCore import QElapsedTimer
        from utils.table_perf import log_elapsed, is_table_perf_enabled

        t_pool = QElapsedTimer()
        if is_table_perf_enabled():
            t_pool.start()
        self._precreate_component_pools(pool_size=pool_first)
        if is_table_perf_enabled():
            log_elapsed(
                t_pool,
                f"precreate_checkbox_pool first={pool_first}",
                file_name=getattr(table, "file_name", ""),
            )

        self._pool_topup_timer = None
        if pool_first < pool_target:
            from PyQt6.QtCore import QTimer

            self._pool_topup_timer = QTimer(table)
            self._pool_topup_timer.setSingleShot(True)
            self._pool_topup_timer.timeout.connect(self._top_up_checkbox_pool_incremental)
            self._pool_topup_timer.start(0)

    def _top_up_checkbox_pool_incremental(self):
        """下一事件循环起分步补齐复选框池，降低构造函数内峰值卡顿。"""
        if not hasattr(self, "table") or not self.table:
            return
        try:
            if hasattr(self.table, "utils") and self.table.utils and not self.table.utils._is_object_alive():
                return
        except Exception:
            return

        target = getattr(self, "_checkbox_pool_target", self.MAX_POOL_SIZE)
        batch = 32
        cur = len(self.checkbox_pool)
        if cur >= target:
            self._pool_topup_timer = None
            return

        self._precreate_component_pools(pool_size=min(batch, target - cur))
        if len(self.checkbox_pool) < target:
            from PyQt6.QtCore import QTimer

            self._pool_topup_timer = QTimer(self.table)
            self._pool_topup_timer.setSingleShot(True)
            self._pool_topup_timer.timeout.connect(self._top_up_checkbox_pool_incremental)
            self._pool_topup_timer.start(0)

    def _is_widget_alive(self, widget):
        """检查 PyQt6 widget 的 C++ 底层对象是否仍然存活

        Args:
            widget: 要检查的 QWidget 实例

        Returns:
            bool: True 如果对象存活，False 如果已被删除
        """
        if not widget:
            return False

        try:
            # 尝试访问一个轻量级属性来检测 C++ 对象是否存在
            # 使用 sip 模块进行精确检查（如果可用）
            try:
                from sip import isdeleted
                return not isdeleted(widget)
            except ImportError:
                # sip 不可用，使用备用方案：尝试调用安全方法
                widget.testAttribute(Qt.WidgetAttribute.WA_OpaquePaintEvent)
                return True
        except (RuntimeError, AttributeError):
            # RuntimeError: C++ 对象已被删除
            # AttributeError: Python 包装器已损坏
            return False

    def cleanup_pool(self):
        """清理组件池中已销毁的对象（防止池污染）

        应该在以下场景调用：
        - setRowCount 之前（Qt 可能会删除 widget）
        - clear_search / fill_data 之前
        - 检测到异常后

        Returns:
            int: 清理掉的无效对象数量
        """
        t = getattr(self, "_pool_topup_timer", None)
        if t is not None:
            try:
                t.stop()
            except Exception:
                pass
            self._pool_topup_timer = None

        cleaned_count = 0
        valid_pool = []

        for checkbox, container in self.checkbox_pool:
            # 检查 checkbox 是否存活
            if self._is_widget_alive(checkbox):
                valid_pool.append((checkbox, container))
            else:
                cleaned_count += 1

        self.checkbox_pool = valid_pool

        if cleaned_count > 0:
            from utils.logger import global_logger
            global_logger.debug(f"组件池清理完成：移除 {cleaned_count} 个无效对象，剩余 {len(self.checkbox_pool)} 个")

        return cleaned_count

    def _recycle_checkbox(self, checkbox, container):
        """回收复选框到组件池（性能优化：减少GC压力）

        安全措施：
        1. 先断开信号连接，防止状态残留
        2. 从容器中移除 checkbox（避免容器删除时级联销毁）
        3. 只回收 checkbox，不回收 container（container 会被调用方删除）

        Args:
            checkbox: QCheckBox 实例
            container: 包含 checkbox 的容器 widget
        """
        if len(self.checkbox_pool) < self.MAX_POOL_SIZE:
            # 断开信号连接，防止状态残留
            try:
                checkbox.stateChanged.disconnect()
            except (TypeError, RuntimeError):
                # TypeError: 无连接时断开
                # RuntimeError: C++ 对象已被删除（安全忽略）
                pass

            # ✅ 关键修复：从父容器中移除 checkbox，避免级联删除
            try:
                checkbox.setParent(None)
            except (RuntimeError, Exception):
                # 如果移除失败，说明对象可能已销毁，放弃回收
                return

            # 重置状态
            try:
                checkbox.setChecked(False)
            except (RuntimeError, Exception):
                return

            # 只将 checkbox 放入池中（不放 container，因为 container 即将被 deleteLater）
            self.checkbox_pool.append((checkbox, None))

    def _cleanup_row_ui(self, row):
        """清理行UI组件（回收复用，减少GC压力）

        清理顺序（重要！）：
        1. 先回收 checkbox（从容器中移除，避免级联删除）
        2. 再删除容器 widget
        3. 最后清理按钮容器

        Args:
            row: 要清理的行号
        """
        from PyQt6.QtWidgets import QCheckBox

        # 回收复选框
        checkbox_container = self.table.cellWidget(row, 0)
        if checkbox_container:
            # 查找复选框并回收（在容器删除之前）
            try:
                for child in checkbox_container.children():
                    if isinstance(child, QCheckBox):
                        self._recycle_checkbox(child, checkbox_container)
                        break
            except (RuntimeError, Exception):
                # 容器或其子对象可能已被销毁，安全忽略
                pass

            # 删除容器（此时 checkbox 已从中移除，不会被级联删除）
            try:
                checkbox_container.deleteLater()
            except (RuntimeError, Exception):
                pass

        # 清理按钮容器
        action_col_index = 9 if self.table.is_event_data else (8 if self.table.is_service_data else 7)
        button_container = self.table.cellWidget(row, action_col_index)
        if button_container:
            try:
                button_container.deleteLater()
            except (RuntimeError, Exception):
                pass

    def _precreate_component_pools(self, pool_size=200):
        """预创建复选框组件池（性能优化）"""
        from PyQt6.QtWidgets import QCheckBox

        for _ in range(pool_size):
            checkbox = QCheckBox()
            checkbox.setStyleSheet(self.checkbox_style)
            checkbox.setCursor(Qt.CursorShape.PointingHandCursor)

            # 使用工厂方法创建统一布局的容器
            container = self._create_checkbox_container(checkbox)

            self.checkbox_pool.append((checkbox, container))

    def _create_checkbox_container(self, checkbox):
        """创建复选框容器（统一布局）

        Args:
            checkbox: QCheckBox实例

        Returns:
            QWidget: 包含复选框的容器widget
        """
        container = QWidget()
        layout = QHBoxLayout(container)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setAlignment(Qt.AlignmentFlag.AlignCenter)
        layout.addWidget(checkbox)
        return container
    
    def _update_add_button_row(self):
        """更新添加按钮行
        
        该方法负责在表格的最后一行显示新增按钮，确保新增按钮始终位于表格的末尾。
        """
        # 计算新增按钮行的索引，使用total_rows确保始终在表格末尾
        add_row = self.table.total_rows
        
        # 确保表格行数足够容纳添加按钮行
        if self.table.rowCount() <= add_row:
            self.table.setRowCount(add_row + 1)
        
        # 清空添加按钮行的所有单元格（性能优化：仅清理有widget/item的列）
        for col in range(self.table.columnCount()):
            widget = self.table.cellWidget(add_row, col)
            if widget:
                widget.deleteLater()
            item = self.table.item(add_row, col)
            if item:
                self.table.setItem(add_row, col, None)
        
        # 确定操作列的索引，根据数据类型不同而不同（偏移+1）
        action_col_index = 9 if self.table.is_event_data else (8 if self.table.is_service_data else 7)
        
        # 创建并添加新增按钮
        self._create_add_button(add_row, action_col_index)
        if not self.table.is_event_data:
            self.table.setRowHeight(add_row, getattr(self.table, 'ROW_HEIGHT', 50))
        # 确保操作列宽度足够容纳按钮
        self._set_action_column_width()

    def _row_dirty_cache_key(self, point):
        """与 RealtimeUpdater / 脏行缓存一致的 key（用于跳过增量时的脏行判断）。"""
        if self.table.is_event_data:
            _, _, _, k, _, _ = self._get_data_fields(point)
            return str(k or '')
        return str(point.get('key', '') or point.get('identifier', '') or '')

    def _dirty_cache_has_key(self, key):
        ru = getattr(self.table, 'realtime_updater', None)
        cache = getattr(ru, 'dirty_row_cache', None) if ru else None
        if not cache or not key:
            return False
        return cache.get_cached_data(key) is not None

    def _scroll_point_row_still_same_identity(self, row, point):
        key_item = self.table.item(row, 4 if self.table.is_service_data else 3)
        if not key_item:
            return False
        if self.table.is_service_data:
            from components.common.service_input_keys import format_service_input_keys_for_table

            _, _, k, _, _ = self._get_data_fields(point)
            return key_item.text() == format_service_input_keys_for_table(k)
        _, k, _, _ = self._get_data_fields(point)
        return key_item.text() == str(k)

    def _scroll_event_row_still_same_identity(self, row, point):
        _, display_type, code, key, expression, val = self._get_data_fields(point)
        t2 = self.table.item(row, 2)
        t3 = self.table.item(row, 3)
        t4 = self.table.item(row, 4)
        t5 = self.table.item(row, 5)
        t6 = self.table.item(row, 6)
        if not all((t2, t3, t4, t5, t6)):
            return False
        display_text = self.table._get_display_text(val)
        return (
            t2.text() == str(display_type)
            and t3.text() == str(code)
            and t4.text() == str(key)
            and t5.text() == str(expression)
            and t6.text() == display_text
        )

    def _update_point_row_cells_inplace(self, row, point):
        fields = self._get_data_fields(point)
        if self.table.is_service_data:
            service_name, identifier, key, val, unit = fields
        else:
            name, key, val, unit = fields
        it2 = self.table.item(row, 2)
        it3 = self.table.item(row, 3)
        if it2:
            if self.table.is_service_data:
                it2.setText(str(service_name))
            else:
                it2.setText(str(name))
        if it3:
            if self.table.is_service_data:
                it3.setText(str(identifier))
            else:
                it3.setText(str(key))
        if self.table.is_service_data:
            from components.common.service_input_keys import format_service_input_keys_for_table

            it4 = self.table.item(row, 4)
            if it4:
                it4.setText(format_service_input_keys_for_table(key))
            if val is None or val == 'None':
                display_text = ''
            else:
                display_text = format_service_input_keys_for_table(val)
        elif val is None or val == 'None':
            display_text = ''
        else:
            display_text = self.table._get_display_text(val)
            if unit and unit != 'None':
                display_text = f"{display_text}  {unit}"
        value_item = self.table.item(row, 5 if self.table.is_service_data else 4)
        if value_item:
            value_item.setText(display_text)

    def _update_event_row_cells_inplace(self, row, point):
        _, display_type, code, key, expression, val = self._get_data_fields(point)
        mapping = [
            (2, str(display_type)),
            (3, str(code)),
            (4, str(key)),
            (5, str(expression)),
            (6, self.table._get_display_text(val)),
        ]
        for col, text in mapping:
            it = self.table.item(row, col)
            if it:
                it.setText(text)

    def _try_incremental_scroll_row(self, row, point):
        """滚动路径：行未编辑、非脏、身份未变且控件已存在则原地更新文本，避免整行重建闪烁。"""
        if not getattr(self.table, '_fill_data_from_scroll', False):
            return False
        if row in getattr(self.table, 'editing_rows', set()):
            return False

        dkey = self._row_dirty_cache_key(point)
        if self._dirty_cache_has_key(dkey):
            return False

        action_col = 9 if self.table.is_event_data else (8 if self.table.is_service_data else 7)
        if not self.table.cellWidget(row, 0) or not self.table.cellWidget(row, action_col):
            return False

        if self.table.is_event_data:
            if not self._scroll_event_row_still_same_identity(row, point):
                return False
            self._update_event_row_cells_inplace(row, point)
        else:
            if not self._scroll_point_row_still_same_identity(row, point):
                return False
            self._update_point_row_cells_inplace(row, point)

        idx_item = self.table.item(row, 1)
        if idx_item:
            idx_item.setText(str(row + 1))
        else:
            return False

        if dkey:
            self.table._fill_publish_data(row, dkey)
        return True

    def _fill_row_data(self, row, point):
        """填充单行数据（使用组件池优化）

        安全措施：
        1. 从池中取出 checkbox 时检查对象存活状态
        2. 捕获所有可能的异常（TypeError, RuntimeError）
        3. 如果池中对象无效，降级创建新对象

        Args:
            row: 行号
            point: 数据点字典
        """
        from PyQt6.QtWidgets import QCheckBox, QWidget
        from PyQt6.QtCore import Qt

        if self._try_incremental_scroll_row(row, point):
            return

        # 从组件池获取或创建新的复选框
        checkbox = None
        checkbox_container = None

        if self.checkbox_pool:
            pooled_checkbox, pooled_container = self.checkbox_pool.pop()

            # ✅ 关键修复：检查 C++ 对象是否仍然存活
            if self._is_widget_alive(pooled_checkbox):
                checkbox = pooled_checkbox
                # container 可能为 None（修复后的新格式），需要重新创建
                checkbox_container = self._create_checkbox_container(checkbox)
            else:
                # 池中对象已销毁，放弃使用，创建新对象
                from utils.logger import global_logger
                global_logger.debug(f"组件池中发现已销毁的 QCheckbox，将创建新对象 (row={row})")

        # 如果没有从池中获取到有效对象，创建新对象
        if not checkbox:
            checkbox = QCheckBox()
            checkbox.setStyleSheet(self.checkbox_style)
            checkbox.setCursor(Qt.CursorShape.PointingHandCursor)
            checkbox_container = QWidget()
            checkbox_layout = QHBoxLayout(checkbox_container)
            checkbox_layout.setContentsMargins(0, 0, 0, 0)
            checkbox_layout.setAlignment(Qt.AlignmentFlag.AlignCenter)
            checkbox_layout.addWidget(checkbox)

        try:
            # 断开旧信号连接（安全处理）
            checkbox.stateChanged.disconnect()
        except (TypeError, RuntimeError):
            pass

        # ✅ 修复#3: 使用blockSignals避免初始化时触发多余的信号，导致计数器不准确
        initial_checked = self.table.checkbox_states.get(row, False)
        checkbox.blockSignals(True)  # 临时阻塞信号
        checkbox.setChecked(initial_checked)
        checkbox.blockSignals(False)  # 恢复信号

        def on_checkbox_clicked(state):
            is_checked = state == 2
            old_checked = self.table.checkbox_states.get(row, False)
            self.table.checkbox_states[row] = is_checked
            if is_checked and not old_checked:
                self.table._checked_count += 1
            elif not is_checked and old_checked:
                self.table._checked_count = max(0, self.table._checked_count - 1)
            self.table.checkbox_state_changed.emit(self.table._checked_count > 0)

            # ✅ 修复#5/6: 发射带计数的信号，用于实时显示选中数量
            if hasattr(self.table, 'checkbox_count_changed'):
                self.table.checkbox_count_changed.emit(self.table._checked_count)

        checkbox.stateChanged.connect(on_checkbox_clicked)

        self.table.setCellWidget(row, 0, checkbox_container)
        
        # 序号列（偏移+1）
        index_item = QTableWidgetItem(str(row + 1))
        index_item.setFlags(index_item.flags() & ~Qt.ItemFlag.ItemIsEditable)
        self.table.setItem(row, 1, index_item)
        
        # 根据数据类型填充不同的数据
        if self.table.is_event_data:
            # 事件数据填充逻辑
            self._fill_event_data(row, point)
        else:
            # 测点数据填充逻辑
            self._fill_point_data(row, point)
        
        # 创建并添加操作列按钮
        self._create_action_buttons(row)
    
    def _create_action_buttons(self, row):
        """创建操作列按钮"""
        # 创建按钮容器
        button_container = QWidget()
        main_layout = QVBoxLayout(button_container)
        main_layout.setContentsMargins(0, 0, 0, 0)
        main_layout.setSpacing(0)
        main_layout.setAlignment(Qt.AlignmentFlag.AlignVCenter)

        button_layout = QHBoxLayout()
        button_layout.setContentsMargins(0, 0, 0, 0)
        button_layout.setSpacing(8)
        main_layout.addLayout(button_layout)

        # 初始为非编辑模式
        self.create_buttons(row, button_container, button_layout)

        # 根据数据类型设置不同的操作列索引（偏移+1）
        action_col_index = 9 if self.table.is_event_data else (8 if self.table.is_service_data else 7)
        # 将按钮容器添加到操作列
        self.table.setCellWidget(row, action_col_index, button_container)
    
    def _set_row_heights(self, explicit_range=None):
        """设置表格行高（优化：只处理可视区域，减少布局计算量）

        Args:
            explicit_range: 可选 (top_row, bottom_row) 闭区间，已与 fill_data 视口+buffer 对齐；
                为 None 时按当前视口矩形计算（不含额外 buffer）。
        """
        rc = self.table.rowCount()
        if rc <= 0:
            return

        if explicit_range is not None:
            top_row, bottom_row = explicit_range
            top_row = max(0, top_row)
            bottom_row = min(rc - 1, bottom_row)
        else:
            visible_rect = self.table.viewport().rect()
            top_row = self.table.rowAt(visible_rect.top())
            bottom_row = self.table.rowAt(visible_rect.bottom())
            top_row = max(0, top_row if top_row != -1 else 0)
            bottom_row = min(rc - 1, bottom_row if bottom_row != -1 else rc - 1)

        if top_row > bottom_row:
            return

        if self.table.is_event_data:
            # 事件数据：动态行高
            for row in range(top_row, bottom_row + 1):
                if row in self.row_heights:
                    # 使用缓存的行高
                    self.table.setRowHeight(row, self.row_heights[row])
                else:
                    # 计算并缓存行高
                    self.table.resizeRowToContents(row)
                    current_height = self.table.rowHeight(row)
                    # 设置最小行高为40px，确保内容显示正常
                    if current_height < 40:
                        current_height = 40
                    self.table.setRowHeight(row, current_height)
                    self.row_heights[row] = current_height
        else:
            # 测点数据：只对可视区域设置固定行高（优化：减少不必要的布局计算）
            fixed_height = getattr(self.table, 'ROW_HEIGHT', 50)
            for row in range(top_row, bottom_row + 1):
                self.table.setRowHeight(row, fixed_height)
            if (
                not getattr(self.table, '_is_search_mode', False)
                and self.table.rowCount() > self.table.total_rows
            ):
                self.table.setRowHeight(self.table.total_rows, fixed_height)
    
    def _set_action_column_width(self):
        """设置操作列固定宽度"""
        action_col_index = 9 if self.table.is_event_data else (8 if self.table.is_service_data else 7)
        self.table.horizontalHeader().setSectionResizeMode(action_col_index, self.table.horizontalHeader().ResizeMode.Fixed)
        self.table.horizontalHeader().resizeSection(action_col_index, 170)
    
    def _get_data_fields(self, point):
        """获取数据字段，根据数据类型返回相应的字段值"""
        if self.table.is_event_data:
            event_name = point.get('_name', '')
            event_type = point.get('type', '')
            display_type = self.table.data_formatter.get_event_type_display(event_type)
            code = point.get('code', '')
            out_params = point.get('outParams', [{}])
            key = out_params[0].get('key', '') if out_params else ''
            expression = point.get('expression', '')
            val = out_params[0].get('val', '') if out_params else ''
            return event_name, display_type, code, key, expression, val
        elif self.table.is_service_data:
            service_name = point.get('ServiceName', '')
            identifier = point.get('identifier', '')
            key = point.get('key', '')
            val = point.get('val', '')
            unit = ''  # 服务数据没有unit字段，返回空字符串
            return service_name, identifier, key, val, unit
        else:
            name = point.get('_name', '')
            key = point.get('key', '') or point.get('identifier', '')
            val = point.get('val', '')
            unit = point.get('unit', '')
            return name, key, val, unit
    
    def _fill_event_data(self, row, point):
        """填充事件数据"""
        # 获取事件数据字段
        event_name, display_type, code, key, expression, val = self._get_data_fields(point)
        
        # 事件类型列（偏移+1）
        type_item = QTableWidgetItem(display_type)
        type_item.setFlags(type_item.flags() & ~Qt.ItemFlag.ItemIsEditable)
        self.table.setItem(row, 2, type_item)
        
        # 事件标识符列（偏移+1）
        code_item = QTableWidgetItem(str(code))
        code_item.setFlags(code_item.flags() & ~Qt.ItemFlag.ItemIsEditable)
        self.table.setItem(row, 3, code_item)
        
        # 测点标识符列（偏移+1）
        key_item = QTableWidgetItem(str(key))
        key_item.setFlags(key_item.flags() & ~Qt.ItemFlag.ItemIsEditable)
        self.table.setItem(row, 4, key_item)
        
        # 输出条件列（偏移+1）
        expression_item = QTableWidgetItem(str(expression))
        expression_item.setFlags(expression_item.flags() & ~Qt.ItemFlag.ItemIsEditable)
        self.table.setItem(row, 5, expression_item)
        
        # 值列（偏移+1）
        display_text = self.table._get_display_text(val)
        val_item = QTableWidgetItem(display_text)
        val_item.setFlags(val_item.flags() & ~Qt.ItemFlag.ItemIsEditable)
        self.table.setItem(row, 6, val_item)
        
        # 发布值和发布时间列
        self.table._fill_publish_data(row, key)
    
    def _fill_point_data(self, row, point):
        """填充测点数据"""
        # 获取测点数据字段
        fields = self._get_data_fields(point)
        if self.table.is_service_data:
            service_name, identifier, key, val, unit = fields
        else:
            name, key, val, unit = fields

        # 第 2 列：测点名称 / 服务名称
        col2_text = str(service_name) if self.table.is_service_data else str(name)
        name_item = QTableWidgetItem(col2_text)
        name_item.setFlags(name_item.flags() & ~Qt.ItemFlag.ItemIsEditable)
        self.table.setItem(row, 2, name_item)

        # 第 3 列：测点标识符 / 服务 Tab 的标识符
        if self.table.is_service_data:
            from components.common.service_input_keys import format_service_input_keys_for_table

            id_item = QTableWidgetItem(str(identifier))
            id_item.setFlags(id_item.flags() & ~Qt.ItemFlag.ItemIsEditable)
            self.table.setItem(row, 3, id_item)
            key_display = format_service_input_keys_for_table(key)
        else:
            key_display = str(key)
        key_item = QTableWidgetItem(key_display)
        key_item.setFlags(key_item.flags() & ~Qt.ItemFlag.ItemIsEditable)
        if self.table.is_service_data:
            self.table.setItem(row, 4, key_item)
        else:
            self.table.setItem(row, 3, key_item)

        # 值列（偏移+1）
        if self.table.is_service_data:
            from components.common.service_input_keys import format_service_input_keys_for_table

            if val is None or val == 'None':
                display_text = ''
            else:
                display_text = format_service_input_keys_for_table(val)
        elif val is None or val == 'None':
            display_text = ''
        else:
            display_text = self.table._get_display_text(val)
            # 提取unit值，支持points.north.unit路径
            if unit and unit != 'None':
                display_text = f"{display_text}  {unit}"
        val_item = QTableWidgetItem(display_text)
        val_item.setFlags(val_item.flags() & ~Qt.ItemFlag.ItemIsEditable)
        self.table.setItem(row, 5 if self.table.is_service_data else 4, val_item)
        
        # 发布值和发布时间列
        self.table._fill_publish_data(row, key)
    
    def _add_new_point_row(self):
        """添加新的数据点行"""
        add_row = len(self.table.points_data)
        self.table.insertRow(add_row)

        # 复选框列（使用统一样式常量和工厂方法）
        from PyQt6.QtWidgets import QCheckBox
        from PyQt6.QtCore import Qt
        checkbox = QCheckBox()
        checkbox.setStyleSheet(CHECKBOX_STYLE)
        # 设置光标为小手图标
        checkbox.setCursor(Qt.CursorShape.PointingHandCursor)
        # 使用工厂方法创建统一布局的容器 ✨
        checkbox_container = self._create_checkbox_container(checkbox)
        self.table.setCellWidget(add_row, 0, checkbox_container)
        
        # 设置序号列为空（偏移+1）
        index_item = QTableWidgetItem('')
        index_item.setFlags(index_item.flags() & ~Qt.ItemFlag.ItemIsEditable)
        self.table.setItem(add_row, 1, index_item)
        
        # 设置空值列
        if self.table.is_event_data:
            # 事件数据：设置事件类型、事件标识符、测点标识符、输出条件、值、发布值列为空（偏移+1）
            for col in range(2, 9):
                empty_item = QTableWidgetItem('')
                empty_item.setFlags(empty_item.flags() & ~Qt.ItemFlag.ItemIsEditable)
                self.table.setItem(add_row, col, empty_item)
        else:
            # 测点数据：设置测点名称、标识符、值、发布值列为空（偏移+1）
            end_col = 8 if self.table.is_service_data else 7
            for col in range(2, end_col):
                empty_item = QTableWidgetItem('')
                empty_item.setFlags(empty_item.flags() & ~Qt.ItemFlag.ItemIsEditable)
                self.table.setItem(add_row, col, empty_item)
        
        # 创建+按钮（偏移+1）
        action_col_index = 9 if self.table.is_event_data else (8 if self.table.is_service_data else 7)
        self._create_add_button(add_row, action_col_index)
    
    def _create_add_button(self, row, col):
        """创建新增按钮"""
        # 创建按钮容器
        button_container = QWidget()
        main_layout = QVBoxLayout(button_container)
        main_layout.setContentsMargins(0, 0, 0, 0)
        main_layout.setSpacing(0)
        main_layout.setAlignment(Qt.AlignmentFlag.AlignVCenter)
        
        button_layout = QHBoxLayout()
        button_layout.setContentsMargins(0, 0, 0, 0)
        button_layout.setSpacing(8)
        main_layout.addLayout(button_layout)
        
        # 创建+按钮（使用统一样式常量）
        add_btn = QPushButton('+')
        add_btn.setStyleSheet(ADD_BUTTON_STYLE)
        add_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        button_layout.addWidget(add_btn)
        
        # +按钮点击事件 - 直接连接到方法，避免闭包问题
        add_btn.clicked.connect(self.table.add_new_point)
        
        # 将按钮容器添加到操作列
        self.table.setCellWidget(row, col, button_container)
        
        # 设置操作列固定宽度
        self.table.horizontalHeader().setSectionResizeMode(col, self.table.horizontalHeader().ResizeMode.Fixed)
        self.table.horizontalHeader().resizeSection(col, 170)
    
    def create_buttons(self, row, button_container, button_layout):
        """创建操作按钮"""
        button_manager = TableButtonManager(self.table)
        button_manager.create_buttons(row, button_container, button_layout, mode='view')
