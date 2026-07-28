from components.table.points_table_core import PointsTableCore
from components.table.points_table_renderer import PointsTableRenderer
from components.table.points_table_events import PointsTableEvents
from components.table.points_table_utils import PointsTableUtils


class PointsTable(PointsTableCore):
    """测点列表表格组件，继承自 PointsTableCore"""

    def __init__(
        self,
        parent=None,
        file_name=None,
        points_data=None,
        tab_title=None,
        initial_edit_row=-1,
        tooltip=None,
        data_type=None,
        loading_overlay=None,
        device_points_supplier=None,
    ):
        # 调用父类构造函数
        super().__init__(
            parent,
            file_name,
            points_data,
            tab_title,
            initial_edit_row,
            tooltip,
            data_type,
            device_points_supplier=device_points_supplier,
        )

        # 初始化模块
        self.renderer = PointsTableRenderer(self)
        self.events = PointsTableEvents(self)
        self.utils = PointsTableUtils(self)

        # 滚动回填：必须在 events 创建后连接
        self._wire_scroll_events()

        # 渲染状态控制
        self._is_rendering = False
        self._render_lock = None

        # 滚动事件节流
        self.last_scroll_time = 0

        # 添加表头复选框
        self._add_header_checkbox()

        # 恢复上次保存的列排序（在首次 fill_data 之前，避免多一次全表渲染）
        if self.sort_manager:
            self.sort_manager.restore_persisted_sort_on_init()

        # 必须在首次 fill_data（同步路径会立刻 emit render_completed）之前连接，否则加载遮罩永远不会收到 hide
        if loading_overlay is not None:
            self.render_completed.connect(loading_overlay.hide)

        # 填充数据（虚拟加载）- 使用初始加载模式确保全量渲染
        self.fill_data(is_initial_load=True)

    def _wire_scroll_events(self):
        """连接 verticalScrollBar → events.on_scroll（脏行回填 + 视口预取）。"""
        if not getattr(self, 'events', None):
            return
        from components.table.points_table_view import PointsTableView
        if PointsTableView.connect_scroll_handler(self, self.events.on_scroll):
            from utils.logger import debug_log
            debug_log(
                f"[PointsTable] ✅ 滚动事件已连接 "
                f"(file={getattr(self, 'file_name', 'unknown')})"
            )

    def fill_data(self, is_initial_load=False):
        """填充表格数据"""
        if getattr(self, '_cleaned', False) or not self.utils._is_object_alive():
            return

        if is_initial_load:
            self._last_scroll_fill_gate = None
            self._scroll_fill_skip_count = 0
            self._scroll_fill_run_count = 0
        elif not getattr(self, '_fill_data_from_scroll', False):
            self._last_scroll_fill_gate = None

        if self._render_lock:
            self._render_lock['cancelled'] = True
        import time
        self._render_lock = {'id': id(self), 'cancelled': False, 'timestamp': time.time()}

        self.renderer.fill_data(is_initial_load)

    def cleanup(self):
        """清理所有资源"""
        super().cleanup()
        self.utils.cleanup()
        container = getattr(self, '_action_column_container', None)
        if container is not None:
            try:
                container.cleanup()
            except Exception:
                pass

    def _add_header_checkbox(self):
        """添加表头复选框"""
        self.events._add_header_checkbox()

    def _toggle_all_checkboxes(self, checked):
        """切换所有复选框状态"""
        self.events._toggle_all_checkboxes(checked)

    def logical_to_physical(self, logical_row):
        """逻辑行号 → 物理行号（用于访问UI）- 公共API"""
        return logical_row

    def is_valid_physical(self, physical_row):
        """检查物理行号是否有效 - 公共API"""
        return 0 <= physical_row < self.rowCount()

    def get_widget_safe(self, logical_row, col):
        """安全获取单元格widget - 公共API（委托给events层）"""
        return self.events.get_widget_safe(logical_row, col)

    def get_visible_logical_range(self):
        """获取当前可视区域的逻辑行范围 - 公共API"""
        top = self.rowAt(self.viewport().rect().top())
        bottom = self.rowAt(self.viewport().rect().bottom())
        top = max(0, top) if top != -1 else 0
        max_row = self.get_display_row_count() - 1
        bottom = min(max_row, bottom) if bottom != -1 else max_row
        return (top, bottom)

    def get_selected_rows(self):
        """获取所有选中行的原始索引列表 - 公共API（委托给events层）"""
        return self.events.get_selected_rows()

    def clear_all_checkboxes(self):
        """清除所有复选框的勾选状态 - 公共API（委托给events层）"""
        self.events.clear_all_checkboxes()

    def format_timestamp(self, timestamp):
        """格式化时间戳"""
        return self.utils.format_timestamp(timestamp)

    def _create_hyperlink_item(self, text):
        """创建超链接表格项"""
        return self.utils._create_hyperlink_item(text)

    def get_action_column_container(self):
        """返回包含主表+操作列表格的容器 Widget（懒加载）。

        调用方应使用返回的容器替代直接使用 PointsTable 作为布局 Widget。
        """
        if not hasattr(self, '_action_column_container') or self._action_column_container is None:
            from components.table.fixed_action_column_container import FixedActionColumnContainer
            self._action_column_container = FixedActionColumnContainer(self)
        return self._action_column_container


