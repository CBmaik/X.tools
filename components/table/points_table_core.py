from PyQt6.QtCore import pyqtSignal
import os
from components.table_base import TableBase
from components.table.points_table_data_manager import PointsTableDataManager
from components.table.points_table_data_fetcher import PointsTableDataFetcher
from components.table.points_table_ui import PointsTableUI
from components.table.points_table_publish import PointsTablePublishMixin
from components.table.points_table_search_filter import PointsTableSearchFilterMixin
from components.table.points_table_lifecycle import PointsTableLifecycleMixin
from components.edit_mode_manager import EditModeManager
from components.realtime_updater import RealtimeUpdater
from components.common.data_validator import DataValidator
from components.common.data_formatter import DataFormatter
from components.common.table_event_handler import TableEventHandler

class PointsTableCore(
    PointsTablePublishMixin,
    PointsTableSearchFilterMixin,
    PointsTableLifecycleMixin,
    TableBase,
):
    """测点列表核心功能类"""

    # 紧凑固定列宽：复选框仅够指示器；序号够「序号」标题与四位数字（含单元格 padding）
    CHECKBOX_COL_WIDTH_PX = 36
    INDEX_COL_WIDTH_PX = 60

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
        from utils.tab_device_paths import normalize_device_file_name
        
        # 初始化实例变量
        self.parent = parent
        self.file_name = normalize_device_file_name(file_name) if file_name else file_name
        self.points_data = points_data if points_data else []
        self.original_data = self.points_data  # 延迟拷贝策略：初始化时使用浅引用，节省50%初始化时间
        self.editing_rows = set()
        self.tab_title = tab_title
        self.initial_edit_row = initial_edit_row
        self.messagebody_dir = global_path_manager.get_messagebody_path()
        
        # 列宽配置管理器（用于持久化保存）
        self._column_width_config = None
        try:
            from utils.column_width_config import global_column_width_config
            self._column_width_config = global_column_width_config
        except Exception:
            pass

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
        from utils.runtime_tuning import table_scroll_throttle_ms

        self.scroll_throttle = table_scroll_throttle_ms()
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
        # 事件：…/发布值/发布时间/是否发布/操作；服务 13 列；测点 10 列
        columns_count = 11 if self.is_event_data else (13 if self.is_service_data else 10)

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
        
        # 连接列宽变化信号（统一处理）
        self._connect_column_resize_signal()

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

        from components.table.publish_snapshot_store import PublishSnapshotStore
        from components.table.publish_display_bridge import PublishDisplayBridge
        from components.table.publish_key_row_index import PublishKeyRowIndex

        self.publish_snapshot_store = PublishSnapshotStore()
        self.publish_key_row_index = PublishKeyRowIndex()
        self.publish_key_row_index.attach(self)
        self.publish_display_bridge = PublishDisplayBridge(self)
        self.render_completed.connect(self._rebuild_publish_key_row_index)

        # 初始化新模块
        self.data_manager = PointsTableDataManager(self)
        self.data_fetcher = PointsTableDataFetcher(self)
        self.ui_manager = PointsTableUI(self)

        # 初始化搜索模块
        from components.table.search_state_manager import SearchStateManager
        from components.table.index_mapper import IndexMapper
        from components.table.search_lifecycle_manager import SearchLifecycleManager

        self.search_state_manager = SearchStateManager()
        self.index_mapper = IndexMapper(self.search_state_manager)
        self.search_lifecycle_mgr = SearchLifecycleManager(
            self, self.search_state_manager, self.index_mapper
        )

        # 保留旧的 search 对象以兼容（过渡期，内部委托给新模块）
        from components.table.points_table_search import PointsTableSearch
        self.search = PointsTableSearch(self)

        # 设置事件
        self.event_handler.setup_events()

        # 滚动回填由 PointsTable 在 self.events 创建后连接（见 connect_scroll_handler）

        # 初始化排序模块
        from components.table.sort_state_manager import SortStateManager
        from components.table.points_table_sort_manager import PointsTableSortManager
        from components.table.points_table_sort_events import PointsTableSortEvents
        from components.table.points_table_sort_ui import PointsTableSortUI

        self.sort_state_manager = SortStateManager()
        self.sort_manager = PointsTableSortManager(self)
        self.sort_manager.sort_state_mgr = self.sort_state_manager
        self.sort_events = PointsTableSortEvents(self)
        self.sort_ui = PointsTableSortUI(self)
        self.sort_events.setup_header_click_handler()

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
            # 事件数据表头：发布时间右侧为「是否发布」（前端开关，默认关）
            self.setHorizontalHeaderLabels([
                '', '序号', '事件类型', '事件标识符', '测点标识符', '输出条件',
                '输出测点', '发布值', '发布时间', '是否发布', '操作',
            ])
        elif self.is_service_data:
            # 服务数据表头（入/出参测点右侧各有值/时间占位列；发布值/时间仍隐藏闭环）
            self.setHorizontalHeaderLabels([
                '', '序号', '服务名称', '标识符', '入参测点', '入参值', '入参时间',
                '出参测点', '出参值', '出参时间', '发布值', '发布时间', '操作',
            ])
        else:
            # 测点数据表头
            self.setHorizontalHeaderLabels(['', '序号', '测点名称', '标识符', '配置值', '发布值', '发布时间', '上报策略', '读写类型', '操作'])

        sort_ui = getattr(self, "sort_ui", None)
        if sort_ui:
            sort_ui.sync_header_icons_with_sort_state()

        if self.is_event_data:
            # 事件 Tab：隐藏「测点标识符」列展示；列数与列索引不变，仍写入以闭环实时/DB 同步
            self.setColumnHidden(4, True)
        if self.is_service_data:
            # 服务 Tab：仅隐藏「发布值」「发布时间」展示；列数与列索引不变，仍写入以闭环实时/DB 同步
            self.setColumnHidden(10, True)
            self.setColumnHidden(11, True)

    def _set_column_widths(self):
        """设置列宽：固定列使用Fixed模式，内容列使用Interactive模式"""
        header = self.horizontalHeader()
        
        # 尝试加载保存的列宽配置
        saved_widths = None
        if self._column_width_config:
            try:
                file_name = getattr(self, 'file_name', '')
                if file_name:
                    data_type = 'event' if self.is_event_data else \
                                'service' if self.is_service_data else 'point'
                    saved_widths = self._column_width_config.load_column_widths(file_name, data_type)
                    if not self.is_event_data and not self.is_service_data and saved_widths:
                        if len(saved_widths) == 8:
                            saved_widths = None
                    # 服务表列数变更后，旧宽度缓存会错位，丢弃重算
                    if self.is_service_data and saved_widths and len(saved_widths) != 13:
                        saved_widths = None
                    # 事件表增加「是否发布」后为 11 列
                    if self.is_event_data and saved_widths and len(saved_widths) != 11:
                        saved_widths = None
            except Exception:
                pass
        
        # 复选框 / 序号：紧凑固定宽（不读 saved，避免历史宽列或全局 min 撑开）
        header.setSectionResizeMode(0, header.ResizeMode.Fixed)
        header.resizeSection(0, self.CHECKBOX_COL_WIDTH_PX)
        header.setSectionResizeMode(1, header.ResizeMode.Fixed)
        header.resizeSection(1, self.INDEX_COL_WIDTH_PX)

        if self.is_event_data:
            # 事件类型列固定宽度
            header.setSectionResizeMode(2, header.ResizeMode.Fixed)
            if saved_widths and len(saved_widths) > 2:
                header.resizeSection(2, saved_widths[2])
            else:
                header.resizeSection(2, 80)
            
            # 内容列使用Interactive模式，允许拖动调整
            for col in [3, 4, 5, 6]:
                header.setSectionResizeMode(col, header.ResizeMode.Interactive)
                if saved_widths and len(saved_widths) > col:
                    header.resizeSection(col, saved_widths[col])
            
            # 发布值列
            header.setSectionResizeMode(7, header.ResizeMode.Interactive)
            if saved_widths and len(saved_widths) > 7:
                header.resizeSection(7, saved_widths[7])
            
            # 发布时间列：允许拖动调整
            header.setSectionResizeMode(8, header.ResizeMode.Interactive)
            if saved_widths and len(saved_widths) > 8:
                header.resizeSection(8, max(int(saved_widths[8] or 0), 140))
            else:
                header.resizeSection(8, 140)

            # 是否发布：固定窄列放开关
            header.setSectionResizeMode(9, header.ResizeMode.Fixed)
            if saved_widths and len(saved_widths) > 9 and int(saved_widths[9] or 0) > 0:
                header.resizeSection(9, max(72, int(saved_widths[9])))
            else:
                header.resizeSection(9, 88)

            # 操作列固定宽度
            header.setSectionResizeMode(10, header.ResizeMode.Fixed)
            from components.table.fixed_action_column_container import (
                ACTION_COLUMN_WIDTH_PX,
            )
            action_w = ACTION_COLUMN_WIDTH_PX
            if saved_widths and len(saved_widths) > 10 and int(saved_widths[10] or 0) > 0:
                action_w = int(saved_widths[10])
            header.resizeSection(10, action_w)

            # 设置值列和发布值列的宽度约束
            self.set_column_widths(6, 7)
            
        elif self.is_service_data:
            # 服务名称列固定宽度
            header.setSectionResizeMode(2, header.ResizeMode.Fixed)
            if saved_widths and len(saved_widths) > 2:
                header.resizeSection(2, saved_widths[2])
            else:
                header.resizeSection(2, 160)

            # 标识符 / 入参测点 / 入参值 / 入参时间 / 出参测点 / 出参值 / 出参时间
            default_service_widths = {
                3: 140,
                4: 160,
                5: 120,
                6: 140,
                7: 160,
                8: 120,
                9: 140,
            }
            for col in [3, 4, 5, 6, 7, 8, 9]:
                header.setSectionResizeMode(col, header.ResizeMode.Interactive)
                if saved_widths and len(saved_widths) > col and int(saved_widths[col] or 0) > 0:
                    header.resizeSection(col, saved_widths[col])
                else:
                    header.resizeSection(col, default_service_widths[col])

            # 发布值和发布时间列隐藏（已在_set_headers中处理）

            # 操作列固定宽度
            header.setSectionResizeMode(12, header.ResizeMode.Fixed)
            from components.table.fixed_action_column_container import (
                ACTION_COLUMN_WIDTH_PX,
            )
            action_w = ACTION_COLUMN_WIDTH_PX
            if saved_widths and len(saved_widths) > 12 and int(saved_widths[12] or 0) > 0:
                action_w = int(saved_widths[12])
            header.resizeSection(12, action_w)

            # 入参值 / 隐藏发布值 宽度约束（发布列仍参与闭环写入）
            self.set_column_widths(5, 10)
            
        else:
            # 测点数据：内容列使用Interactive模式
            for col in [2, 3, 4]:
                header.setSectionResizeMode(col, header.ResizeMode.Interactive)
                if saved_widths and len(saved_widths) > col:
                    header.resizeSection(col, saved_widths[col])

            # 发布值列
            header.setSectionResizeMode(5, header.ResizeMode.Interactive)
            if saved_widths and len(saved_widths) > 5:
                header.resizeSection(5, saved_widths[5])

            # 发布时间列：允许拖动调整
            header.setSectionResizeMode(6, header.ResizeMode.Interactive)
            if saved_widths and len(saved_widths) > 6:
                header.resizeSection(6, max(int(saved_widths[6] or 0), 140))
            else:
                header.resizeSection(6, 140)

            # 上报策略列
            header.setSectionResizeMode(7, header.ResizeMode.Interactive)
            if saved_widths and len(saved_widths) > 7:
                header.resizeSection(7, max(int(saved_widths[7] or 0), 120))
            else:
                header.resizeSection(7, 130)

            # 操作列固定宽度
            header.setSectionResizeMode(8, header.ResizeMode.Fixed)
            from components.table.fixed_action_column_container import (
                ACTION_COLUMN_WIDTH_PX,
            )
            action_w = ACTION_COLUMN_WIDTH_PX
            if saved_widths and len(saved_widths) > 8 and int(saved_widths[8] or 0) > 0:
                action_w = int(saved_widths[8])
            header.resizeSection(8, action_w)

            # 设置值列和发布值列的宽度约束
            self.set_column_widths(4, 5)

        # 内容列约束可能改过 minimumSectionSize，末尾再钉死紧凑列
        header.resizeSection(0, self.CHECKBOX_COL_WIDTH_PX)
        header.resizeSection(1, self.INDEX_COL_WIDTH_PX)

        # 双表：重算最后可见列宽度（余量铺满 / 否则保底 + 横向滚动）
        self._notify_dual_table_stretch()
        header.resizeSection(0, self.CHECKBOX_COL_WIDTH_PX)
        header.resizeSection(1, self.INDEX_COL_WIDTH_PX)
        self._update_header_checkbox_position()

    def _notify_dual_table_stretch(self) -> None:
        try:
            container = object.__getattribute__(self, "_action_column_container")
        except AttributeError:
            return
        except RuntimeError:
            return
        if container is None:
            return
        ensure = getattr(container, "ensure_stretch", None)
        if callable(ensure):
            try:
                ensure()
            except RuntimeError:
                pass
        elif hasattr(container, "resync_geometry"):
            try:
                container.resync_geometry()
            except RuntimeError:
                pass

    def _connect_column_resize_signal(self):
        """统一连接列宽变化信号，避免重复连接"""
        try:
            from PyQt6.QtCore import Qt
            header = self.horizontalHeader()
            header.sectionResized.connect(
                self._on_column_resized,
                Qt.ConnectionType.UniqueConnection
            )
        except (TypeError, RuntimeError):
            pass

    def _connect_header_checkbox_scroll_signals(self) -> None:
        """横滚 / 表头几何变化时同步表头复选框（幂等）。"""
        try:
            from PyQt6.QtCore import Qt

            self.horizontalScrollBar().valueChanged.connect(
                self._update_header_checkbox_position,
                Qt.ConnectionType.UniqueConnection,
            )
        except (TypeError, RuntimeError):
            pass
        try:
            from PyQt6.QtCore import Qt

            self.horizontalHeader().geometriesChanged.connect(
                self._update_header_checkbox_position,
                Qt.ConnectionType.UniqueConnection,
            )
        except (TypeError, RuntimeError):
            pass

    def _on_column_resized(self, _logicalIndex, _oldSize, _newSize):
        """列宽变化统一处理：更新复选框位置 + 保存配置 + 优化视图更新"""
        try:
            self._update_header_checkbox_position()
            self._save_column_widths_async()
            self._refresh_viewport_on_resize()
        except Exception:
            pass

    def _update_header_checkbox_position(self):
        """按视口坐标同步表头复选框（含横向滚动偏移）。"""
        try:
            header = self.horizontalHeader()
            checkbox_widget = getattr(self, "_header_checkbox_widget", None)
            if checkbox_widget is None:
                return
            vp = header.viewport()
            if vp is not None and checkbox_widget.parent() is not vp:
                checkbox_widget.setParent(vp)
            left = int(header.sectionViewportPosition(0))
            width = int(header.sectionSize(0) or 0)
            height = int(vp.height() if vp is not None else header.height())
            if width <= 0 or height <= 0:
                checkbox_widget.hide()
                return
            checkbox_widget.setGeometry(left, 0, width, height)
            vp_w = int(vp.width()) if vp is not None else int(header.width())
            if left + width <= 0 or left >= vp_w:
                checkbox_widget.hide()
            else:
                checkbox_widget.show()
                checkbox_widget.raise_()
        except (RuntimeError, Exception):
            pass

    def _save_column_widths_async(self):
        """异步保存列宽配置（防抖）"""
        if not self._column_width_config:
            return
        
        try:
            file_name = getattr(self, 'file_name', '')
            if not file_name:
                return
            
            data_type = 'event' if self.is_event_data else \
                        'service' if self.is_service_data else 'point'
            
            header = self.horizontalHeader()
            widths = []
            for col in range(self.columnCount()):
                widths.append(header.sectionSize(col))

            from PyQt6.QtCore import QTimer
            self._pending_width_save = (file_name, data_type, list(widths))
            if not hasattr(self, "_save_width_timer") or self._save_width_timer is None:
                self._save_width_timer = QTimer(self)
                self._save_width_timer.setSingleShot(True)
                self._save_width_timer.timeout.connect(self._flush_column_width_save)
            else:
                self._save_width_timer.stop()

            self._save_width_timer.start(500)
        except Exception:
            pass

    def _flush_column_width_save(self) -> None:
        pending = getattr(self, "_pending_width_save", None)
        if not pending or not self._column_width_config:
            return
        file_name, data_type, widths = pending
        try:
            self._column_width_config.save_column_widths(file_name, data_type, widths)
        except Exception:
            pass

    def _refresh_viewport_on_resize(self):
        """列宽变化时刷新视口内容（debounce 合并拖拽期间的重复 emit）。"""
        from PyQt6.QtCore import QTimer

        timer = getattr(self, "_resize_refresh_timer", None)
        if timer is None:
            timer = QTimer(self)
            timer.setSingleShot(True)
            timer.timeout.connect(self._emit_viewport_data_changed)
            self._resize_refresh_timer = timer
        timer.start(16)

    def _emit_viewport_data_changed(self):
        try:
            top, bottom = self.viewport_row_range(buffer=0)
            if top <= bottom:
                model = self.model()
                if model is not None:
                    left = self.index(top, 0)
                    right = self.index(bottom, self.columnCount() - 1)
                    if left.isValid() and right.isValid():
                        model.dataChanged.emit(left, right, [])
        except (RuntimeError, Exception):
            pass

    def get_latest_point_data(self, key):
        """从数据库获取指定key的最新测点数据（带缓存）"""
        return self.data_fetcher.get_latest_point_data(key)

    def toggle_edit_mode(self, row, edit_mode, force=False):
        """切换编辑模式，调用 EditModeManager"""
        self.edit_mode_manager.toggle_edit_mode(row, edit_mode, force=force)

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
