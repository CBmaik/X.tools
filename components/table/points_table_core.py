from PyQt6.QtCore import pyqtSignal
from PyQt6.QtWidgets import QTableWidgetItem
import os
from components.table_base import TableBase
from components.table.points_table_data_manager import PointsTableDataManager
from components.table.points_table_data_fetcher import PointsTableDataFetcher
from components.table.points_table_ui import PointsTableUI
from components.edit_mode_manager import EditModeManager
from components.realtime_updater import RealtimeUpdater
from components.common.data_validator import DataValidator
from components.common.data_formatter import DataFormatter
from components.common.table_event_handler import TableEventHandler

class PointsTableCore(TableBase):
    """测点列表核心功能类"""

    # 复选框状态变化信号，参数表示是否有选中的复选框
    checkbox_state_changed = pyqtSignal(bool)
    # ✅ 修复#5: 新增带计数的信号，用于实时显示选中数量
    checkbox_count_changed = pyqtSignal(int)
    # 渲染完成信号，用于通知外部组件数据加载完成
    render_completed = pyqtSignal()

    def __init__(
        self,
        parent=None,
        file_name=None,
        points_data=None,
        tab_title=None,
        initial_edit_row=-1,
        tooltip=None,
        data_type=None,
        device_points_supplier=None,
    ):
        from utils.path_manager import global_path_manager
        
        # 初始化实例变量
        self.parent = parent
        self.file_name = file_name
        self.points_data = points_data if points_data else []
        self.original_data = self.points_data  # 延迟拷贝策略：初始化时使用浅引用，节省50%初始化时间
        self.editing_rows = set()
        self.tab_title = tab_title
        self.initial_edit_row = initial_edit_row
        self.messagebody_dir = global_path_manager.get_messagebody_path()

        # 构建完整的文件路径（与 DBManager._notify_after_store 格式一致）
        # 这是实时更新功能的关键：确保路径匹配能正确识别当前表格
        if self.messagebody_dir and self.tab_title and self.file_name:
            self.file_path = os.path.join(
                self.messagebody_dir,
                self.tab_title,
                self.file_name
            )
        else:
            self.file_path = None

        self.tooltip = tooltip
        # 服务 Tab：入参下拉选项来源（返回测点 dict 列表，与测点 Tab points_data 同源）
        self.device_points_supplier = device_points_supplier

        # 数据缓存相关属性（用于数据库查询结果缓存，非UI缓存）
        self.data_cache = {}  # 数据缓存，格式: {key: (val, ts, timestamp)}
        self.cache_expiry = 5  # 缓存过期时间（秒）

        # 虚拟滚动相关属性
        self.total_rows = len(self.points_data)
        self.ROW_HEIGHT = 50  # 固定行高

        from utils.table_perf import TablePerfSession, is_table_perf_enabled
        self._core_init_perf = TablePerfSession(
            "PointsTableCore.__init__",
            file_name=file_name or "",
            total_rows=self.total_rows,
        ) if is_table_perf_enabled() else None

        # 滚动事件节流
        self.last_scroll_time = 0
        self.scroll_throttle = 50
        # 与 PointsTableRenderer.fill_data 视口+buffer 一致，用于滚动时跳过无效 fill_data
        self._last_scroll_fill_gate = None
        self._scroll_fill_skip_count = 0
        self._scroll_fill_run_count = 0

        # 异步加载相关属性
        self.loading = False  # 是否正在加载数据
        self.loading_page = 1  # 当前正在加载的页码

        # 防重入标志
        self._is_adding_point = False

        # ✅ 优化#6新增：索引重建防抖定时器（避免快速搜索切换时重复重建）
        self._rebuild_index_timer = None

        # 清理状态管理（防止重复清理）
        self._cleaned = False  # 幂等性标志

        # 渲染状态控制（防止并发渲染导致崩溃）
        self._is_rendering = False  # 是否正在渲染
        self._render_lock = None    # 渲染锁（用于取消旧渲染周期）

        # 数据类型判断：优先使用传入的data_type，否则根据数据结构判断
        self.is_event_data = data_type == 'event'
        self.is_service_data = data_type == 'service'

        # 如果没有指定数据类型，使用集中检测逻辑
        if not data_type:
            self._detect_data_type()

        # 存储复选框的勾选状态
        self.checkbox_states = {}
        self._checked_count = 0

        # 根据数据类型设置不同的列数（增加一列用于复选框）
        columns_count = 10 if self.is_event_data else (9 if self.is_service_data else 8)

        # 调用父类构造函数
        super().__init__(parent, points_data, columns_count)
        if self._core_init_perf:
            self._core_init_perf.mark("after_TableBase.__init__")

        # 初始化组件和管理器
        self._init_components()
        if self._core_init_perf:
            self._core_init_perf.mark("after_init_components")

        # 设置表头和列宽
        self._set_headers()
        self._set_column_widths()
        if self._core_init_perf:
            self._core_init_perf.mark("after_headers_column_widths")

        from components.table.visible_region_manager import VisibleRegionManager
        self.visible_region_mgr = VisibleRegionManager(self)

        # 首屏渲染完成后再启动事件驱动实时更新，避免 build_index 与主线程竞争拖慢打开
        self._realtime_event_mode_started = False
        self.render_completed.connect(self._start_realtime_after_first_render)
        from PyQt6.QtCore import QTimer
        QTimer.singleShot(3000, self._ensure_realtime_event_mode_started)

        # 注册销毁信号监听（兜底保障：即使 cleanup 未被调用也能清理资源）
        self.destroyed.connect(self._on_table_destroyed)
        if self._core_init_perf:
            self._core_init_perf.end("ctor_finished_before_subclass")

    def _init_components(self):
        """初始化通用组件和管理器"""
        # 初始化通用组件
        self.data_validator = DataValidator()
        self.data_formatter = DataFormatter()
        self.event_handler = TableEventHandler(self)

        # 初始化管理器
        self.edit_mode_manager = EditModeManager(self)

        # ✅ 修复#1：防止 RealtimeUpdater 重复创建（根因修复）
        # 问题现象：同一个表格在短时间内被创建两个 RealtimeUpdater 实例，
        # 导致出现两次"实时更新已停止"日志（间隔仅1ms）
        if hasattr(self, 'realtime_updater') and self.realtime_updater is not None:
            old_updater = self.realtime_updater
            if not getattr(old_updater, '_cleaned', False):
                from utils.logger import debug_log
                file_name = getattr(self, 'file_name', 'unknown')
                debug_log(
                    f"⚠️ [PointsTableCore] 检测到旧 RealtimeUpdater 未清理，"
                    f"将在创建新实例前自动清理 (file={file_name})"
                )
                try:
                    old_updater.stop_real_time_update()
                    old_updater.cleanup()
                except Exception as cleanup_err:
                    from utils.logger import global_logger
                    global_logger.debug(
                        f"[PointsTableCore] 清理旧 RealtimeUpdater 失败（非致命）: {cleanup_err}"
                    )
            self.realtime_updater = None

        self.realtime_updater = RealtimeUpdater(self)

        # 初始化新模块
        self.data_manager = PointsTableDataManager(self)
        self.data_fetcher = PointsTableDataFetcher(self)
        self.ui_manager = PointsTableUI(self)

        # 初始化搜索模块
        from components.table.search_state_manager import SearchStateManager
        from components.table.index_mapper import IndexMapper
        from components.table.search_engine import SearchEngine
        from components.table.search_lifecycle_manager import SearchLifecycleManager

        self.search_state_manager = SearchStateManager()
        self.index_mapper = IndexMapper(self.search_state_manager)
        self.search_engine = SearchEngine()
        self.search_lifecycle_mgr = SearchLifecycleManager(
            self, self.search_state_manager, self.index_mapper
        )

        # 保留旧的 search 对象以兼容（过渡期，内部委托给新模块）
        from components.table.points_table_search import PointsTableSearch
        self.search = PointsTableSearch(self)

        # 搜索过滤相关属性（统一通过状态管理器访问）
        self._filtered_indices = []  # 当前过滤的原始索引列表（兼容属性，实际从 search_state_manager 获取）
        self._is_search_mode = False  # 是否处于搜索模式（兼容属性，实际从 search_state_manager 获取）

        # 设置事件
        self.event_handler.setup_events()

        # 🆕 修复#致命: 连接滚动事件处理器（解决滚动回填完全未生效的问题）
        # 根因：PointsTableEvents.on_scroll() 方法定义了但从未被连接到 Qt 滚动信号，
        # 导致整个滚动回填调用链从源头断裂（脏行永远不会被回填）
        self._setup_scroll_handler()

        # 初始化排序模块
        from components.table.sort_state_manager import SortStateManager
        from components.table.points_table_sort_manager import PointsTableSortManager
        from components.table.points_table_sort_events import PointsTableSortEvents
        from components.table.points_table_sort_ui import PointsTableSortUI

        self.sort_state_manager = SortStateManager()
        self.sort_manager = PointsTableSortManager(self)
        self.sort_manager.sort_state_mgr = self.sort_state_manager
        self.sort_events = PointsTableSortEvents(self)
        self.sort_events.setup_header_click_handler()
        self.sort_ui = PointsTableSortUI(self)

    def _setup_scroll_handler(self):
        """延迟连接滚动事件（确保 self.events 已创建）

        核心优化：使用 QTimer.singleShot(0) 延迟到下一个事件循环，
        彻底消除初始化时序问题，保证100%成功连接。

        设计说明：
        - self.events 由子类 PointsTable.__init__() 创建
        - 但此方法在父类 PointsTableCore.__init__() 中被调用
        - 时间差导致必须延迟连接

        解决方案：
        - QTimer.singleShot(0) 确保在所有初始化完成后再连接
        - 不依赖标志位机制（简化逻辑）
        """
        from PyQt6.QtCore import QTimer

        def _deferred_connect():
            """在下一个事件循环中连接滚动事件"""
            if hasattr(self, 'events') and self.events:
                try:
                    self.verticalScrollBar().valueChanged.connect(self.events.on_scroll)

                    from utils.logger import debug_log
                    debug_log(
                        f"[PointsTable] ✅ 滚动事件已成功连接 "
                        f"（使用延迟连接机制，file={getattr(self, 'file_name', 'unknown')}）"
                    )

                except Exception as e:
                    from utils.logger import global_logger
                    global_logger.warning(
                        f"[PointsTable] ⚠️ 滚动事件连接失败: {e}"
                        f"\n  影响：滚动时脏行将不会自动回填"
                    )
            else:
                from utils.logger import global_logger
                global_logger.warning(
                    "[PointsTable] ⚠️ 延迟连接失败：self.events 不存在"
                )

        QTimer.singleShot(0, _deferred_connect)

    def _get_filtered_indices(self):
        """获取过滤索引列表（统一入口 - 从 SearchStateManager 获取）

        Returns:
            list: 过滤后的原始索引列表
        """
        if hasattr(self, 'search_state_manager') and self.search_state_manager:
            return self.search_state_manager.get_filtered_indices()
        return getattr(self, '_filtered_indices', [])

    def _set_filtered_indices(self, indices):
        """设置过滤索引列表（统一入口 - 同步到 SearchStateManager）

        Args:
            indices: 过滤后的原始索引列表
        """
        from utils.logger import global_logger

        # 更新本地属性（向后兼容）
        self._filtered_indices = list(indices) if indices else []

        sm = self.search_state_manager if hasattr(self, 'search_state_manager') else None
        if sm is not None:
            try:
                if indices:
                    self._is_search_mode = True
                    keyword = sm.get_keyword()
                    sm.activate_search(
                        keyword=keyword,
                        filtered_indices=list(indices),
                        total_count=len(self.points_data) if hasattr(self, 'points_data') else 0,
                    )
                else:
                    # 空列表：区分「已清除搜索」与「搜索无匹配」
                    kw = (sm.get_keyword() or '').strip()
                    if sm.is_active() and kw:
                        self._is_search_mode = True
                        total = sm.get_total_count()
                        if total <= 0 and hasattr(self, 'points_data') and self.points_data is not None:
                            total = len(self.points_data)
                        sm.activate_search(
                            keyword=sm.get_keyword(),
                            filtered_indices=[],
                            total_count=total,
                        )
                    else:
                        self._is_search_mode = False
                        sm.deactivate_search()
            except Exception as e:
                global_logger.warning(f"同步到 SearchStateManager 失败: {e}")
        else:
            self._is_search_mode = bool(indices)

    def _is_in_search_mode(self):
        """判断是否处于搜索模式（统一入口）

        Returns:
            bool: 是否在搜索模式下
        """
        if hasattr(self, 'search_state_manager') and self.search_state_manager:
            return self.search_state_manager.is_search_mode()
        return getattr(self, '_is_search_mode', False)

    def _detect_data_type(self):
        """集中检测数据类型（根据数据结构自动判断）"""
        if self.is_event_data or self.is_service_data:
            return  # 已经明确指定，无需重复检测

        if not self.points_data:
            return

        first_item = self.points_data[0]

        # 事件数据特征
        if 'type' in first_item and 'code' in first_item:
            self.is_event_data = True
        # 服务数据特征
        elif 'identifier' in first_item or \
             ('key' in first_item and 'val' in first_item and len(first_item) <= 3):
            self.is_service_data = True

    def _set_headers(self):
        """设置表头，根据数据类型显示不同的表头"""
        if self.is_event_data:
            # 事件数据表头，增加发布值列
            self.setHorizontalHeaderLabels(['', '序号', '事件类型', '事件标识符', '测点标识符', '输出条件', '输出测点', '发布值', '发布时间', '操作'])
        elif self.is_service_data:
            # 服务数据表头（服务名称在左，标识符在右）
            self.setHorizontalHeaderLabels(['', '序号', '服务名称', '标识符', '入参测点', '出参测点', '发布值', '发布时间', '操作'])
        else:
            # 测点数据表头
            self.setHorizontalHeaderLabels(['', '序号', '测点名称', '标识符', '配置值', '发布值', '发布时间', '操作'])

        sort_ui = getattr(self, "sort_ui", None)
        if sort_ui:
            sort_ui.sync_header_icons_with_sort_state()

        if self.is_service_data:
            # 服务 Tab：仅隐藏「发布值」「发布时间」展示；列数与列索引不变，仍写入以闭环实时/DB 同步
            self.setColumnHidden(6, True)
            self.setColumnHidden(7, True)

    def _set_column_widths(self):
        """设置值列和发布值列的宽度比例"""
        # 设置复选框列宽度
        self.horizontalHeader().setSectionResizeMode(0, self.horizontalHeader().ResizeMode.Fixed)
        self.horizontalHeader().resizeSection(0, 50)

        # 设置序号列宽度，使其能够容纳两位数和三位数的序号
        self.horizontalHeader().setSectionResizeMode(1, self.horizontalHeader().ResizeMode.Fixed)
        self.horizontalHeader().resizeSection(1, 60)

        if self.is_event_data:
            # 事件数据：值列(6)、发布值列(7)（偏移+1）
            self.set_column_widths(6, 7)
            # 为事件类型列(2)设置固定宽度（偏移+1）
            self.horizontalHeader().setSectionResizeMode(2, self.horizontalHeader().ResizeMode.Fixed)
            self.horizontalHeader().resizeSection(2, 80)
        elif self.is_service_data:
            self.set_column_widths(5, 6)
            self.horizontalHeader().setSectionResizeMode(2, self.horizontalHeader().ResizeMode.Fixed)
            self.horizontalHeader().resizeSection(2, 160)
        else:
            # 测点数据：值列(4)、发布值列(5)（偏移+1）
            self.set_column_widths(4, 5)

    def get_viewport_render_gate(self):
        """与 PointsTableRenderer.fill_data 相同的视口+缓冲键，供滚动门禁。"""
        top_row = self.rowAt(self.viewport().rect().top())
        bottom_row = self.rowAt(self.viewport().rect().bottom())
        buffer_size = 15
        is_search = bool(getattr(self, '_is_search_mode', False))
        if self.total_rows <= 0:
            expected_row_count = 0 + (0 if is_search else 1)
            return (expected_row_count, is_search, 0, -1)
        top_row = max(0, top_row - buffer_size) if top_row != -1 else 0
        bottom_row = min(
            self.total_rows - 1,
            (bottom_row + buffer_size) if bottom_row != -1 else self.total_rows - 1
        )
        expected_row_count = self.total_rows + (0 if is_search else 1)
        return (expected_row_count, is_search, top_row, bottom_row)

    def get_scroll_fill_metrics(self):
        """滚动触发的 fill_data 门禁统计（POINTS_TABLE_SCROLL_METRICS_ENABLED 验收用）。"""
        return {
            'skip_count': getattr(self, '_scroll_fill_skip_count', 0),
            'run_count': getattr(self, '_scroll_fill_run_count', 0),
        }

    def get_latest_point_data(self, key):
        """从数据库获取指定key的最新测点数据（带缓存）"""
        return self.data_fetcher.get_latest_point_data(key)

    def set_data(self, data, total_rows=None, filtered_indices=None):
        """设置数据，支持分页数据"""
        self.points_data = data
        if total_rows is not None:
            self.total_rows = total_rows
        else:
            self.total_rows = len(data)

        # 标记数据已更新（移除缓存层，无需维护缓存状态）
        if hasattr(self, 'fill_data'):
            self.fill_data()

    def _on_row_data_changed(self, row, changed_data):
        """行数据变更时直接更新points_data（移除缓存层，简化逻辑）"""
        if 0 <= row < len(self.points_data):
            self.points_data[row].update(changed_data)

    def fill_data_with_filter(self, filtered_indices):
        """使用过滤后的数据显示表格"""
        from utils.logger import global_logger

        # 🔒 安全检查1：对象存活检查（防止C++对象已被删除）
        if not self.utils._is_object_alive():
            global_logger.warning(
                "fill_data_with_filter: PointsTable 对象已销毁，跳过过滤渲染"
            )
            return

        if not filtered_indices:
            # 如果没有过滤结果，显示空列表（通过统一入口设置空状态）
            self._set_filtered_indices([])
            self._show_empty_table()
            return

        try:
            # 统一设置过滤状态（自动同步到 SearchStateManager）
            self._set_filtered_indices(filtered_indices)

            # 根据过滤索引提取数据
            filtered_data = [self.points_data[i] for i in filtered_indices if i < len(self.points_data)]

            # 临时保存原始数据和总行数
            original_points_data = self.points_data
            original_total_rows = self.total_rows

            # 临时替换为过滤后的数据
            self.points_data = filtered_data
            self.total_rows = len(filtered_data)

            # 使用单次连接确保只在渲染完成后恢复数据（解决异步渲染的竞态条件）
            def on_render_complete():
                try:
                    # 恢复原始数据（保持内部状态一致）
                    self.points_data = original_points_data
                    self.total_rows = original_total_rows
                finally:
                    # 确保断开连接
                    try:
                        self.render_completed.disconnect(on_render_complete)
                    except Exception:
                        pass

                # 通知 RealtimeUpdater 重建键值索引
            # 原因：points_data 已恢复为完整数据，旧的 _key_row_map 已过期
            if hasattr(self, 'realtime_updater') and self.realtime_updater:
                # ✅ 优化#6: 使用防抖版本（取消旧的重建任务，避免重复执行）
                self._schedule_index_rebuild()

            # 🔒 安全检查2：再次确认对象存活（防止在上述过程中被删除）
            if not self.utils._is_object_alive():
                global_logger.warning(
                    "fill_data_with_filter: PointsTable 对象在准备渲染前被销毁，恢复原始数据"
                )
                self.points_data = original_points_data
                self.total_rows = original_total_rows
                return

            # 🔒 安全检查3：信号连接异常保护
            try:
                from PyQt6.QtCore import Qt
                self.render_completed.connect(on_render_complete, Qt.ConnectionType.DirectConnection)
            except (RuntimeError, Exception) as e:
                global_logger.error(
                    f"fill_data_with_filter: 连接 render_completed 信号失败: {e}"
                )
                # 恢复数据但不抛出异常，避免崩溃
                self.points_data = original_points_data
                self.total_rows = original_total_rows
                return

            try:
                # 渲染过滤后的数据
                self.fill_data(is_initial_load=True)
            except Exception:
                # 异常时确保断开连接并恢复数据
                try:
                    self.render_completed.disconnect(on_render_complete)
                except Exception:
                    pass
                self.points_data = original_points_data
                self.total_rows = original_total_rows
                raise

        except RuntimeError as e:
            # 🔒 兜底：捕获所有 RuntimeError（C++对象删除）
            global_logger.critical(
                f"fill_data_with_filter: C++对象已被删除，无法完成过滤渲染: {e}",
                exc_info=True
            )
            # 尝试恢复数据状态（可能失败，但尽力而为）
            try:
                if 'original_points_data' in locals():
                    self.points_data = original_points_data
                    self.total_rows = original_total_rows
            except Exception:
                pass

    def clear_search_filter(self):
        """清除搜索过滤，恢复显示全部数据（带幂等性保护）

        统一入口：所有清除操作都通过此方法。
        内部委托给 SearchLifecycleManager 执行完整流程（状态更新+渲染+索引重建）。

        防御性编程：
        1. 幂等性检查：如果不在搜索模式，直接返回（避免重复调用）
        2. 渲染状态检查：如果正在渲染中，标记待渲染后重新触发
        3. 确保即使被多次调用也安全，不会导致渲染混乱或数据显示不全
        """
        from utils.logger import global_logger

        # 幂等性检查1：通过统一入口判断是否在搜索模式
        if not self._is_in_search_mode():
            global_logger.debug("clear_search_filter: 已在非搜索模式，跳过重复调用")
            return

        # 幂等性检查2：如果正在渲染中，不立即重新触发
        if getattr(self, '_is_rendering', False):
            global_logger.debug(
                f"clear_search_filter: 正在渲染中，将标记待渲染后重新触发 "
                f"(current _is_rendering=True)"
            )
            self._pending_full_render = True
            return

        # 执行统一的清除流程（通过唯一入口自动完成所有操作）
        global_logger.debug(
            f"clear_search_filter: 执行清除操作"
        )

        # ✅ 只需调用一次 search.clear_search()
        # SearchLifecycleManager 会自动完成：
        # 1. deactivate_search() - 状态重置
        # 2. fill_data(is_initial_load=True) - 渲染全部数据
        # 3. _notify_realtime_updater_rebuild() - 重建索引
        self.search.clear_search()

        self._pending_full_render = False

    def _schedule_index_rebuild(self):
        """✅ 优化#6新增：带防抖的索引重建调度

        防抖机制：
        - 取消之前调度的重建任务（如果有）
        - 创建新的50ms延迟任务
        - 确保快速搜索切换时只执行最后一次重建

        优势：
        - 避免短时间内多次无效重建
        - 减少CPU资源浪费
        - 提升搜索响应速度
        """
        # 取消之前的重建任务
        if self._rebuild_index_timer is not None:
            try:
                self._rebuild_index_timer.stop()
                self._rebuild_index_timer.deleteLater()
            except Exception:
                pass
            finally:
                self._rebuild_index_timer = None

        # 创建新的防抖定时器
        from PyQt6.QtCore import QTimer
        self._rebuild_index_timer = QTimer()
        self._rebuild_index_timer.setSingleShot(True)
        self._rebuild_index_timer.timeout.connect(self._delayed_rebuild_index)
        self._rebuild_index_timer.start(50)  # 50ms延迟

    def _delayed_rebuild_index(self):
        """延迟重建键值索引（✅ 修复#4增强版：带数据完整性验证）

        用于搜索模式切换后的索引重建，避免竞态条件。
        通过 QTimer.singleShot(50) 调用，确保在当前事件循环迭代完成后执行，
        此时 points_data 已经完全恢复为原始数据。

        增强功能：
        - 验证 points_data 已恢复（防止基于不完整数据建索引）
        - 清除脏行缓存（防止残留过期脏行导致回填错误）
        """
        from utils.logger import global_logger, debug_log

        if hasattr(self, 'realtime_updater') and self.realtime_updater:
            try:
                # ✅ 新增：验证 points_data 已恢复
                if not hasattr(self, 'points_data') or not self.points_data:
                    global_logger.warning(
                        "[PointsTableCore] 延迟重建索引失败: points_data 为空"
                    )
                    return

                # ✅ 新增：验证数据量合理（至少应有1条数据）
                if len(self.points_data) == 0:
                    global_logger.debug(
                        "[PointsTableCore] 跳过索引重建: points_data 为空列表"
                    )
                    return

                self.realtime_updater.rebuild_index()

                # ✅ 新增：清除脏行缓存（防止残留过期脏行）
                if hasattr(self.realtime_updater, 'dirty_row_cache'):
                    self.realtime_updater.dirty_row_cache.cleanup()
                    debug_log(
                        "[PointsTableCore] 已清除脏行缓存（搜索模式切换后）"
                    )

                global_logger.debug("[PointsTableCore] 延迟重建键值索引完成（搜索模式切换后）")
            except Exception as e:
                global_logger.warning(f"延迟重建键值索引失败: {e}")

    def _show_empty_table(self):
        """显示空表格（搜索无结果时调用）

        注意：不得调用 fill_data_with_filter([])，否则与 fill_data_with_filter 的空分支
        互相递归直至栈溢出。此处与「有过滤结果」分支一致：临时清空展示行集、同步
        fill_data，再在 render_completed 中恢复 points_data / total_rows。
        """
        from PyQt6.QtCore import Qt
        from utils.logger import global_logger

        if not self.utils._is_object_alive():
            global_logger.warning("_show_empty_table: PointsTable 对象已销毁，跳过")
            return

        original_points_data = self.points_data
        original_total_rows = self.total_rows
        _empty_render_finished = False

        def on_render_complete():
            nonlocal _empty_render_finished
            try:
                self.points_data = original_points_data
                self.total_rows = original_total_rows
            finally:
                _empty_render_finished = True
                try:
                    self.render_completed.disconnect(on_render_complete)
                except Exception:
                    pass

            if hasattr(self, 'realtime_updater') and self.realtime_updater:
                self._schedule_index_rebuild()

        try:
            if hasattr(self, 'editing_rows'):
                self.editing_rows.clear()
            self.initial_edit_row = -1

            self.points_data = []
            self.total_rows = 0
            self.render_completed.connect(on_render_complete, Qt.ConnectionType.DirectConnection)
            self.fill_data(is_initial_load=True)
        except Exception:
            try:
                self.render_completed.disconnect(on_render_complete)
            except Exception:
                pass
            self.points_data = original_points_data
            self.total_rows = original_total_rows
            raise
        finally:
            if not _empty_render_finished:
                try:
                    self.render_completed.disconnect(on_render_complete)
                except Exception:
                    pass
                self.points_data = original_points_data
                self.total_rows = original_total_rows

    def get_display_row_to_original_index(self, display_row):
        """获取显示行对应的原始数据索引（统一委托给Utils的安全索引方法）

        Args:
            display_row: 表格显示行索引

        Returns:
            int: 原始数据索引，如果不在搜索模式下则返回 display_row 本身
                 如果无效则返回 -1
        """
        return self.utils._get_safe_data_index(display_row)

    def is_in_search_mode(self):
        """判断是否处于搜索模式（统一公开接口）

        统一入口：通过 SearchStateManager 获取真实状态，确保与 _is_in_search_mode() 一致。

        Returns:
            bool: 是否在搜索模式下

        注意：
        - 此方法替代直接访问 self._is_search_mode 兼容属性
        - 保证返回值始终反映 SearchStateManager 的真实状态
        - 即使兼容属性未同步时也能返回正确结果
        """
        if hasattr(self, 'search_state_manager') and self.search_state_manager:
            return self.search_state_manager.is_search_mode()
        return getattr(self, '_is_search_mode', False)

    def _update_publish_columns(self, row, key=None, latest_data=None):
        """统一的发布值/发布时间列更新方法

        当 latest_data 显式传入时以其为准（与 points_data / 回填结果一致）。
        当 latest_data 为 None 且有 key 时，从 data_fetcher/DB 缓存拉取；若结果全空且
        当前行字典 key 一致，再用内存行兜底（避免错行历史数据）。
        """
        if latest_data is None:
            if not key:
                return
            latest_data = self.get_latest_point_data(key)
            pv = str(latest_data.get('publish_val', '') if latest_data else '').strip()
            ts = (latest_data or {}).get('ts', 0) or 0
            if not pv and not ts:
                idx = self.utils._get_safe_data_index(row)
                if 0 <= idx < len(self.points_data):
                    row_point = self.points_data[idx]
                    row_key = row_point.get('key') or row_point.get('identifier')
                    if self.is_event_data:
                        op = row_point.get('outParams') or [{}]
                        row_key = (op[0].get('key', '') if op else '') or row_key
                    if row_key == key and 'publish_val' in row_point:
                        latest_data = {
                            'publish_val': row_point.get('publish_val', ''),
                            'ts': row_point.get('ts', 0),
                        }

        if not latest_data:
            return

        from components.hyperlink_table_item import HyperlinkTableItem
        from PyQt6.QtCore import Qt

        # 统一的列索引计算
        publish_col = 7 if self.is_event_data else (6 if self.is_service_data else 5)
        time_col = 8 if self.is_event_data else (7 if self.is_service_data else 6)

        # 统一的值项创建（与 _snapshot_nonempty_publish 一致：无有效发布文本则发布时间留空）
        pv_raw = latest_data.get('publish_val')
        val_text = '' if pv_raw is None else str(pv_raw).strip()
        val_item = HyperlinkTableItem(val_text)
        val_item.setFlags(val_item.flags() & ~Qt.ItemFlag.ItemIsEditable)
        self.setItem(row, publish_col, val_item)

        # 仅在有发布值且时间戳有效时显示发布时间，避免 ts=0 被格式化为 1970-01-01（本地如 01-01 08:00:00）
        show_time = self._snapshot_nonempty_publish(latest_data) and (
            self._normalize_publish_ts_for_compare(latest_data.get('ts')) > 0
        )
        formatted_time = super().format_timestamp(latest_data.get('ts', 0)) if show_time else ''
        ts_item = QTableWidgetItem(formatted_time)
        ts_item.setFlags(ts_item.flags() & ~Qt.ItemFlag.ItemIsEditable)
        self.setItem(row, time_col, ts_item)

        # 应用实时更新逻辑
        self.realtime_updater.apply_dimmed_logic(row, val_item, ts_item, latest_data)

    def _publish_row_matches_lookup_key(self, row_point, lookup_key):
        """当前行 points_data 字典是否与发布列查询使用的 key 对应（防错行）。"""
        if not lookup_key or not isinstance(row_point, dict):
            return False
        lk = str(lookup_key)
        if self.is_event_data:
            op = row_point.get('outParams') or [{}]
            row_k = (op[0].get('key', '') if op else '') or row_point.get('key', '')
            return str(row_k) == lk
        if self.is_service_data:
            rk = row_point.get('key', '') or row_point.get('identifier', '')
            return str(rk) == lk
        # 与 _get_data_fields 一致：部分模型用 identifier，避免 mem 快照落空后误依赖空 ts 比较
        rk = row_point.get('key', '') or row_point.get('identifier', '')
        return str(rk) == lk

    @staticmethod
    def _snapshot_nonempty_publish(snapshot):
        if not snapshot:
            return False
        pv = snapshot.get('publish_val')
        return bool(str(pv).strip() if pv is not None else '')

    def _normalize_publish_ts_for_compare(self, ts):
        """与 format_timestamp 一致：毫秒时间戳先换算为秒再比较。"""
        try:
            v = float(ts or 0)
        except (TypeError, ValueError):
            return 0.0
        if v > 10**12:
            v = v / 1000.0
        return v

    def _pick_newer_publish_snapshot(self, mem, db):
        """在 points_data 行内快照与 DB/缓存结果之间取时间更新的一份（逻辑闭环，避免陈旧缓存）。"""
        if mem is None and db is None:
            return None
        if mem is None:
            return db
        if db is None:
            return mem

        tm = self._normalize_publish_ts_for_compare(mem.get('ts'))
        td = self._normalize_publish_ts_for_compare(db.get('ts'))
        # 不能仅凭 ts 更大就选用「无发布文本」的一侧：行内 ts 可能随 val/其它字段更新，
        # 而 publish_val 仍为空，会盖住 DB/缓存里有效的发布值（多次排序全表重绘时易复现）。
        if tm > td:
            if self._snapshot_nonempty_publish(mem) or not self._snapshot_nonempty_publish(db):
                return mem
            return db
        if td > tm:
            if self._snapshot_nonempty_publish(db) or not self._snapshot_nonempty_publish(mem):
                return db
            return mem
        # 时间相同或均为 0：优先有发布文本的一方，否则默认 DB（与历史「仅 DB」行为接近）
        if self._snapshot_nonempty_publish(mem) and not self._snapshot_nonempty_publish(db):
            return mem
        if self._snapshot_nonempty_publish(db) and not self._snapshot_nonempty_publish(mem):
            return db
        return db

    def _fill_publish_data(self, row, key):
        """填充发布值数据（兼容旧接口）

        合并当前行 points_data 与 get_latest_point_data，按发布时间戳取较新的一份。
        解决：① 打开设备文件后三级缓存滞后、整表多数行显示旧发布；② 滚动回填后
        同一轮 fill 又用陈旧缓存覆盖刚 sync 的 points_data。
        """
        mem = None
        if key:
            idx = self.utils._get_safe_data_index(row)
            if 0 <= idx < len(self.points_data):
                rp = self.points_data[idx]
                if self._publish_row_matches_lookup_key(rp, key):
                    mem = {
                        'publish_val': rp.get('publish_val', ''),
                        'ts': rp.get('ts', 0) or 0,
                    }

        db = None
        if key:
            try:
                db = self.get_latest_point_data(key)
            except Exception:
                db = None

        merged = self._pick_newer_publish_snapshot(mem, db)
        if merged is not None:
            self._update_publish_columns(row, key=key, latest_data=merged)
        else:
            self._update_publish_columns(row, key=key)

    def _update_publish_value(self, row, key, latest_data):
        """更新单行发布值（兼容旧接口）"""
        self._update_publish_columns(row, key=key, latest_data=latest_data)

    def toggle_edit_mode(self, row, edit_mode):
        """切换编辑模式，调用 EditModeManager"""
        self.edit_mode_manager.toggle_edit_mode(row, edit_mode)

    def apply_dimmed_logic(self, row, latest_val_item, time_item, latest_data):
        """应用降低亮度逻辑，调用 RealtimeUpdater"""
        self.realtime_updater.apply_dimmed_logic(row, latest_val_item, time_item, latest_data)

    def save_changes(self, row):
        """保存修改"""
        self.data_manager.save_changes(row)

    def delete_row(self, row, skip_confirm=False):
        """删除行"""
        self.data_manager.delete_row(row, skip_confirm)

    def cancel_edit(self, row):
        """取消编辑"""
        self.data_manager.cancel_edit(row)

    def create_buttons(self, row, button_container, button_layout):
        """创建操作按钮"""
        self.ui_manager.create_buttons(row, button_container, button_layout)

    def add_new_point(self):
        """添加新的数据点"""
        # 直接调用数据管理器的添加方法
        self.data_manager.add_new_point()

    def _get_display_text(self, mapped_value):
        """从映射值解析出前端显示文本"""
        return self.data_formatter.get_display_text(mapped_value)

    def cleanup(self):
        """清理所有资源（必须在销毁前调用）

        停止实时更新管理器，断开所有信号连接，释放内存引用。
        这是 PointsTableCore 生命周期管理的关键方法，确保在对象销毁前
        正确停止 RealtimeUpdater，避免"wrapped C/C++ object has been deleted"错误。

        幂等性保证：可安全多次调用，不会重复清理。
        """
        # 幂等性检查：如果已清理，直接返回
        if self._cleaned:
            from utils.logger import global_logger
            global_logger.debug("🔄 [PointsTableCore] 已清理，跳过重复调用")
            return

        try:
            from utils.logger import global_logger, debug_log

            file_name = getattr(self, 'file_name', '未知')
            tab_title = getattr(self, 'tab_title', '未知')

            debug_log(
                f"🧹 [PointsTableCore] 开始清理资源: "
                f"tab={tab_title}, file={file_name}"
            )

            self.cleanup_custom_scrollbars()

            try:
                self.render_completed.disconnect(self._start_realtime_after_first_render)
            except TypeError:
                pass

            # 停止实时更新管理器（关键：防止后续尝试操作已销毁的对象）
            if hasattr(self, 'realtime_updater') and self.realtime_updater:
                try:
                    self.realtime_updater.stop_real_time_update()
                    if hasattr(self.realtime_updater, 'cleanup'):
                        self.realtime_updater.cleanup()
                    global_logger.debug(f"[PointsTableCore] RealtimeUpdater 已停止并清理")
                except Exception as e:
                    global_logger.debug(f"[PointsTableCore] 停止 RealtimeUpdater 失败: {e}")
                finally:
                    self.realtime_updater = None  # 断开引用，防止后续访问

            # 清理其他组件（包括新的搜索模块）
            cleanup_attrs = [
                'edit_mode_manager', 'event_handler',
                'data_manager', 'data_fetcher',
                'ui_manager', 'search',
                # ✅ 新增：清理分割后的搜索模块
                'search_state_manager', 'index_mapper',
                'search_engine', 'search_lifecycle_mgr'
            ]
            for attr_name in cleanup_attrs:
                if hasattr(self, attr_name):
                    attr = getattr(self, attr_name)
                    if attr and hasattr(attr, 'cleanup'):
                        try:
                            attr.cleanup()
                        except Exception:
                            pass
                    setattr(self, attr_name, None)

            # 清理数据引用
            if hasattr(self, 'points_data') and self.points_data:
                self.points_data.clear()
                self.points_data = None
            if hasattr(self, 'original_data') and self.original_data:
                self.original_data.clear()
                self.original_data = None
            if hasattr(self, 'editing_rows') and self.editing_rows:
                self.editing_rows.clear()

            # 标记为已清理（必须在所有操作完成后设置）
            self._cleaned = True

            debug_log(
                f"✅ [PointsTableCore] 资源清理完成: "
                f"tab={tab_title}, file={file_name}"
            )

        except Exception as e:
            from utils.logger import global_logger
            global_logger.error(f"❌ [PointsTableCore] 清理资源时发生异常: {e}")
            # 即使失败也标记为已清理，避免重复尝试
            self._cleaned = True

    def _start_realtime_after_first_render(self):
        """首屏表格渲染完成后启动事件驱动实时更新（build_index + 信号）。"""
        if getattr(self, '_realtime_event_mode_started', False):
            return
        ru = getattr(self, 'realtime_updater', None)
        if not ru:
            return
        try:
            if hasattr(self, 'utils') and self.utils and not self.utils._is_object_alive():
                return
        except Exception:
            return
        try:
            ru.start_event_driven_update()
            self._realtime_event_mode_started = True
        except Exception as e:
            from utils.logger import global_logger
            global_logger.warning(f"启动事件驱动更新失败: {e}")

    def _ensure_realtime_event_mode_started(self):
        """若首屏渲染异常未触发 render_completed，兜底启动实时更新。"""
        if getattr(self, '_realtime_event_mode_started', False):
            return
        try:
            _ = self.objectName()
        except RuntimeError:
            return
        self._start_realtime_after_first_render()

    def _on_table_destroyed(self):
        """Qt 对象销毁时的回调（兜底保障）

        当 PointsTableCore 的 C++ 对象被销毁时自动触发。
        正常情况下应该先调用 cleanup()，如果未调用则说明存在异常路径。
        此方法提供最后的紧急清理机会。
        """
        try:
            from utils.logger import global_logger

            file_name = getattr(self, 'file_name', '未知')
            tab_title = getattr(self, 'tab_title', '未知')

            global_logger.warning(
                f"⚠️ [PointsTableCore] 表格已被销毁但 cleanup 未被调用！"
                f"tab={tab_title}, file={file_name} "
                f"(这是不正常的，应该先调用 cleanup)"
            )

            # 紧急清理：停止 RealtimeUpdater 并断开引用
            if hasattr(self, 'realtime_updater') and self.realtime_updater:
                try:
                    self.realtime_updater.stop_real_time_update()
                    self.realtime_updater.cleanup()
                except Exception:
                    pass  # 静默失败，避免二次异常
                finally:
                    self.realtime_updater = None

        except Exception:
            pass  # 静默失败，避免在销毁过程中抛出异常

    def showEvent(self, event):
        """✅ v6.0新增（✅ 优化#8增强版）：页面显示事件（带延迟激活）

        当页面变为可见时自动触发：
        1. ✅ 延迟100ms激活（给hideEvent取消的机会，避免极速切换时的竞态）
        2. ✅ 回填所有脏行数据（使用最新的活跃状态）

        优化#8新增：
        - 使用可取消的延迟激活机制
        - 极速切换页面时避免无效的资源消耗
        - 通过 _pending_show_event 标志实现取消逻辑

        Args:
            event: QShowEvent 对象
        """
        super().showEvent(event)

        try:
            if hasattr(self, 'realtime_updater') and self.realtime_updater:
                # ✅ 优化#8：设置待执行标志（可被hideEvent取消）
                self._pending_show_event = True

                def do_show_activation():
                    """延迟执行的激活操作"""
                    # ✅ 修复#1: 在嵌套函数开头导入debug_log(解决作用域问题)
                    # ✅ 修复C新增: 同时导入global_logger(确保日志可见)
                    from utils.logger import debug_log

                    try:
                        from sip import isdeleted
                        if isdeleted(self):
                            return
                    except ImportError:
                        try:
                            from PyQt6.QtCore import Qt
                            self.testAttribute(Qt.WidgetAttribute.WA_OpaquePaintEvent)
                        except (RuntimeError, AttributeError):
                            return
                    except RuntimeError:
                        return

                    if not hasattr(self, 'realtime_updater') or not self.realtime_updater:
                        return

                    if not getattr(self.realtime_updater, 'is_running', False):
                        debug_log(
                            f"[PointsTableCore] showEvent: 实时更新尚未启动，跳过激活/回填 - "
                            f"file={getattr(self, 'file_name', 'unknown')}"
                        )
                        return

                    # 检查是否已被取消
                    if not getattr(self, '_pending_show_event', False):
                        debug_log(
                            f"[PointsTableCore] showEvent已取消 - "
                            f"file={getattr(self, 'file_name', 'unknown')}"
                        )
                        return

                    # 执行激活和回填
                    self.realtime_updater.set_active(True)

                    # ✅ 轻量化改造：直接调用强制回填（内联实现，无需backfill_mgr）
                    count = self.realtime_updater.force_backfill_now()
                    debug_log(
                        f"✅ [PointsTableCore] 页面已激活, 强制回填{count}个脏行 - "
                        f"file={getattr(self, 'file_name', 'unknown')}"
                    )

                    self._pending_show_event = False

                # ✅ 优化#8：延迟100ms执行（给hideEvent取消机会）
                from PyQt6.QtCore import QTimer
                QTimer.singleShot(100, do_show_activation)

        except Exception as e:
            from utils.logger import global_logger
            global_logger.warning(f"[PointsTableCore] showEvent 处理失败: {e}")

    def hideEvent(self, event):
        """✅ v6.0新增（✅ 优化#8增强版）：页面隐藏事件（可取消showEvent）

        当页面变为不可见时自动触发：
        1. 停用 RealtimeUpdater 的UI更新（仅标记脏行，节省资源）
        2. ✅ 优化#8：取消待执行的 showEvent 激活操作

        Args:
            event: QHideEvent 对象
        """
        super().hideEvent(event)

        try:
            # ✅ 优化#8：取消待执行的 showEvent 延迟激活
            self._pending_show_event = False

            if hasattr(self, 'realtime_updater') and self.realtime_updater:
                # 停用UI更新（后续通知仅标记脏行，不执行UI渲染）
                self.realtime_updater.set_active(False)

                from utils.logger import debug_log
                debug_log(
                    f"⏸️ [PointsTableCore] 页面已隐藏，已停用UI更新并取消待执行的激活 - "
                    f"file={getattr(self, 'file_name', 'unknown')}"
                )
        except Exception as e:
            from utils.logger import global_logger
            global_logger.warning(f"[PointsTableCore] hideEvent 处理失败: {e}")

    def closeEvent(self, event):
        """窗口关闭事件（自动触发 cleanup）

        当用户关闭包含此表格的窗口时自动调用。
        确保在 Qt 销毁 C++ 对象前完成所有清理工作。
        """
        try:
            self.cleanup()
        except Exception as e:
            from utils.logger import global_logger
            global_logger.debug(f"[PointsTableCore] closeEvent cleanup 异常: {e}")

        super().closeEvent(event)
