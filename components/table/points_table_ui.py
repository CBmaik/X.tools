from PyQt6.QtWidgets import QHBoxLayout, QVBoxLayout, QWidget, QTableWidgetItem, QPushButton
from PyQt6.QtCore import Qt
from components.common.table_button_manager import TableButtonManager
from components.table.checkbox_indicator import (
    CHECKBOX_INDICATOR_SIZE,
    CHECKBOX_STYLE,
)

ADD_BUTTON_STYLE = """QPushButton {
                background: transparent;
                color: #0D9488;
                border: none;
                border-radius: 4px;
                padding: 4px 12px;
                font-size: 12px;
                min-height: 24px;
            }
            QPushButton:hover {
                background: rgba(13, 148, 136, 0.1);
            }
            QPushButton:pressed {
                background: rgba(13, 148, 136, 0.2);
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
        visible_rows = min(estimated_rows, 100)
        pool_target = min(self.MAX_POOL_SIZE, max(24, visible_rows + 8))
        pool_first = min(24, pool_target)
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
            self._pool_topup_timer.start(16)

    def _top_up_checkbox_pool_incremental(self):
        """下一事件循环起分步补齐复选框池，降低构造函数内峰值卡顿。"""
        if not self.table:
            return
        try:
            if not self.table.utils._is_object_alive():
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

            delay = 16
            try:
                from utils.system_metrics import global_system_metrics

                level = global_system_metrics.throttle_level()
                if level >= 2:
                    delay = 48
                elif level >= 1:
                    delay = 32
            except Exception:
                pass

            self._pool_topup_timer = QTimer(self.table)
            self._pool_topup_timer.setSingleShot(True)
            self._pool_topup_timer.timeout.connect(self._top_up_checkbox_pool_incremental)
            self._pool_topup_timer.start(delay)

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

            self.table.setCellWidget(row, 0, None)

        # 清理按钮容器
        action_col_index = 9 if self.table.is_event_data else (8 if self.table.is_service_data else 7)
        self.table.setCellWidget(row, action_col_index, None)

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
        add_row = self.table.get_display_row_count()
        
        # 确保表格行数足够容纳添加按钮行
        if self.table.rowCount() <= add_row:
            self.table.setRowCount(add_row + 1)
        
        # 清空添加按钮行（通过 compat API 解除 indexWidget，避免对已销毁对象 deleteLater）
        for col in range(self.table.columnCount()):
            self.table.setCellWidget(add_row, col, None)
            self.table.setItem(add_row, col, None)
        
        # 确定操作列的索引，根据数据类型不同而不同（偏移+1）
        action_col_index = 9 if self.table.is_event_data else (8 if self.table.is_service_data else 7)
        
        # 创建并添加新增按钮
        self._create_add_button(add_row, action_col_index)
        if not self.table.is_event_data:
            self.table.setRowHeight(add_row, getattr(self.table, 'ROW_HEIGHT', 50))
        # 确保操作列宽度足够容纳按钮
        self._set_action_column_width()

    def ensure_action_buttons(self, row, force: bool = False):
        """为指定行挂载操作列 widget（仅可视区按需创建）。"""
        if getattr(self.table, '_cleaned', False):
            return
        try:
            if not self.table.utils._is_object_alive():
                return
        except Exception:
            return
        action_col_index = 9 if self.table.is_event_data else (8 if self.table.is_service_data else 7)
        if not force:
            try:
                existing = self.table.cellWidget(row, action_col_index)
                if existing is not None and self._is_widget_alive(existing):
                    idx = self.table.model().index(row, action_col_index) if self.table.model() else None
                    if idx is not None and idx.isValid():
                        live = self.table.indexWidget(idx)
                        if live is existing:
                            return
            except RuntimeError:
                return
        else:
            try:
                self.table.setCellWidget(row, action_col_index, None)
            except RuntimeError:
                return
        self._create_action_buttons(row)

    def _fill_row_data(self, row, point):
        """填充单行：Model/View 下由 model 渲染数据列，此处仅挂载操作列。"""
        if row >= getattr(self.table, 'total_rows', 0):
            return
        if row not in getattr(self.table, 'editing_rows', set()):
            self.ensure_action_buttons(row)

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
                not self.table.is_in_search_mode()
                and self.table.rowCount() > self.table.total_rows
            ):
                self.table.setRowHeight(self.table.total_rows, fixed_height)
    
    def _set_action_column_width(self):
        """设置操作列固定宽度"""
        action_col_index = 9 if self.table.is_event_data else (8 if self.table.is_service_data else 7)
        self.table.horizontalHeader().setSectionResizeMode(action_col_index, self.table.horizontalHeader().ResizeMode.Fixed)
        self.table.horizontalHeader().resizeSection(action_col_index, 170)
    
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
