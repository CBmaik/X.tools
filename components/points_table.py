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

        # 渲染状态控制
        self._is_rendering = False
        self._render_lock = None

        # 滚动事件节流
        self.last_scroll_time = 0

        # 添加表头复选框
        self._add_header_checkbox()

        # 恢复上次保存的列排序（在首次 fill_data 之前，避免多一次全表渲染）
        if hasattr(self, "sort_manager") and self.sort_manager:
            self.sort_manager.restore_persisted_sort_on_init()

        # 必须在首次 fill_data（同步路径会立刻 emit render_completed）之前连接，否则加载遮罩永远不会收到 hide
        if loading_overlay is not None:
            self.render_completed.connect(loading_overlay.hide)

        # 填充数据（虚拟加载）- 使用初始加载模式确保全量渲染
        self.fill_data(is_initial_load=True)

    def fill_data(self, is_initial_load=False):
        """填充表格数据"""
        if not self.utils._is_object_alive():
            return

        if is_initial_load:
            self._last_scroll_fill_gate = None
            self._scroll_fill_skip_count = 0
            self._scroll_fill_run_count = 0
        elif not getattr(self, '_fill_data_from_scroll', False):
            self._last_scroll_fill_gate = None

        if hasattr(self, '_render_lock') and self._render_lock:
            self._render_lock['cancelled'] = True
        import time
        self._render_lock = {'id': id(self), 'cancelled': False, 'timestamp': time.time()}

        self.renderer.fill_data(is_initial_load)

    def on_cell_clicked(self, row, column):
        """单元格点击事件处理"""
        self.events.on_cell_clicked(row, column)

    def _debounced_fill_data(self):
        """防抖后的数据填充 - 委托给PointsTableEvents"""
        self.events._debounced_fill_data()

    def cleanup(self):
        """清理所有资源"""
        self.utils.cleanup()

    def _add_header_checkbox(self):
        """添加表头复选框"""
        self.events._add_header_checkbox()

    def _toggle_all_checkboxes(self, checked):
        """切换所有复选框状态"""
        self.events._toggle_all_checkboxes(checked)

    def async_load_data(self, file_path, page_size=50, page=1):
        """异步加载Excel文件数据"""
        return self.utils.async_load_data(file_path, page_size, page)

    def load_more_data(self):
        """加载更多数据（重新渲染当前可见区域）"""
        self.utils.load_more_data()

    def logical_to_physical(self, logical_row):
        """逻辑行号 → 物理行号（用于访问UI）- 公共API"""
        return logical_row

    def physical_to_logical(self, physical_row):
        """物理行号 → 逻辑行号（用于访问数据）- 公共API"""
        return physical_row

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
        bottom = min(self.total_rows - 1, bottom) if bottom != -1 else self.total_rows - 1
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

    def _safe_enable_updates(self):
        """安全地启用UI更新（带异常保护 + 对象存活检查）"""
        self.utils._safe_enable_updates()

    def _render_next_frame(self, render_lock=None):
        """渲染下一帧 - 委托给PointsTableRenderer"""
        if not self.utils._is_object_alive():
            self._is_rendering = False
            return
        if not render_lock or render_lock.get('cancelled', False):
            self._safe_enable_updates()
            return
        if not hasattr(self, 'points_data') or len(self.points_data) == 0:
            self._safe_enable_updates()
            return
        self.renderer._render_next_frame(getattr(self.renderer, '_render_generation', None))

    def _on_render_complete(self):
        """渲染完成后的批量设置"""
        if not self.utils._is_object_alive():
            self._is_rendering = False
            return
        try:
            self.renderer._on_render_complete()
        finally:
            if hasattr(self, '_render_lock'):
                self._render_lock = None
            self._safe_enable_updates()


