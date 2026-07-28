from components.table.sort_state_manager import SortStateManager
from PyQt6.QtCore import QTimer


class PointsTableSortManager:
    """排序数据管理器

    负责：
    - 执行排序算法（委托给 SortStateManager）
    - 协调数据重排
    - 更新索引映射
    - 同步复选框状态
    - 通知实时更新系统

    性能优化：
    - 空数据/单行数据快速返回
    - 防重入机制避免并发排序
    - 使用字典推导式优化复选框重映射
    """

    def __init__(self, table):
        self.table = table
        self.sort_state_mgr = None
        self._rebuild_timer = None  # 用于跟踪延迟重建的定时器（防止竞态条件）

    def _sync_action_column_container(self):
        """Sync action column container after data changes."""
        container = getattr(self.table, '_action_column_container', None)
        if container is not None:
            try:
                container.resync_geometry()
            except RuntimeError:
                pass

    def sort_by_column(self, column):
        """按指定列排序（主入口方法）

        Args:
            column: 列索引（2=测点名称, 3=标识符, 事件数据还可4=测点标识符）

        流程：
        1. 边界检查（空数据、单行、正在排序中）
        2. 获取排序键提取函数
        3. 计算新的排序方向
        4. 执行排序（委托给 SortStateManager）
        5. 应用排序结果（原子操作）
        """
        # 快速返回1：数据量不足（无需排序）
        if not self.table.points_data or len(self.table.points_data) <= 1:
            from utils.logger import global_logger
            global_logger.debug("sort_by_column: 数据量≤1，跳过排序")
            return

        # 快速返回2：防止重入（正在排序中）
        if getattr(self.table, '_is_sorting', False):
            from utils.logger import global_logger
            global_logger.debug("sort_by_column: 正在排序中，忽略请求")
            return

        # 获取排序键提取函数
        key_extractor = self._get_key_extractor(column)
        if not key_extractor:
            from utils.logger import global_logger
            global_logger.debug(f"sort_by_column: 列{column}不支持排序")
            return

        # 标记正在排序（防止重入）
        self.table._is_sorting = True

        try:
            # 计算新的排序方向
            new_order = self._calculate_new_order(column)

            # 设置排序状态和键提取器（统一入口）
            self.sort_state_mgr.set_sort(column, new_order, key_extractor)

            # 使用 SortStateManager 的统一排序方法（消除重复代码）
            sorted_data, index_mapping = self.sort_state_mgr.apply_sort_to_data(
                self.table.points_data
            )

            # 应用排序结果（原子操作）
            self._apply_sort_result(
                sorted_data, index_mapping, column, new_order, persist=True, skip_fill_data=False
            )

        finally:
            # 清除排序标志（无论成功或失败）
            self.table._is_sorting = False

    def _get_key_extractor(self, column):
        """获取排序键提取函数

        根据数据类型和列索引返回对应的字段名。
        支持三种数据类型的排序：
        - 普通测点数据：测点名称(列2)、标识符(列3)
        - 服务数据：服务名称(列2)、标识符(列3)、入参测点(列4)
        - 事件数据：事件类型(列2)、事件标识符(列3)、测点标识符(列4)
        """
        if self.table.is_event_data:
            # 事件数据可排序列
            if column == 2:  # 事件类型
                return lambda x: str(x.get('type', ''))
            elif column == 3:  # 事件标识符
                return lambda x: str(x.get('code', ''))
            elif column == 4:  # 测点标识符（outParams[0].key）
                return lambda x: str(x.get('outParams', [{}])[0].get('key', ''))
            return None
        elif self.table.is_service_data:
            # 服务数据可排序列：服务名称(2)、标识符(3)
            if column == 2:
                return lambda x: str(x.get('ServiceName', ''))
            elif column == 3:
                return lambda x: str(x.get('identifier', ''))
            elif column == 4:  # 入参测点
                return lambda x: str(x.get('key', ''))
            return None
        else:
            # 普通测点数据可排序列
            if column == 2:  # 测点名称
                return lambda x: str(x.get('_name', ''))
            elif column == 3:  # 标识符
                return lambda x: str(x.get('key', ''))
            return None

    def _calculate_new_order(self, column):
        """计算新的排序方向

        状态转换规则（仅两种状态：ASC ↔ DESC）：
        - 如果点击的是当前已排序列 → 切换方向（ASC↔DESC）
        - 如果点击的是新列 → 默认升序（ASC）

        Args:
            column: 点击的列索引

        Returns:
            int: 新的排序方向（SORT_ASC 或 SORT_DESC）
        """
        current_column, current_order, _ = self.sort_state_mgr.get_sort_state()

        if current_column == column and current_order is not None:
            # 点击同一列 → 切换方向
            return self.sort_state_mgr.toggle_sort_order()
        else:
            # 点击新列 → 默认升序
            return SortStateManager.SORT_ASC

    def restore_persisted_sort_on_init(self):
        """首次渲染前恢复上次保存的排序（失败则静默忽略）。"""
        try:
            if not getattr(self.table, "file_name", None):
                return
            if not self.table.points_data or len(self.table.points_data) <= 1:
                return
            if self.sort_state_mgr is None:
                return

            from utils.points_table_sort_store import load_persisted_sort

            persisted = load_persisted_sort(self.table)
            if not persisted:
                return

            column, order = persisted
            key_extractor = self._get_key_extractor(column)
            if not key_extractor:
                return

            if getattr(self.table, "_is_sorting", False):
                return

            self.table._is_sorting = True
            try:
                self.sort_state_mgr.set_sort(column, order, key_extractor)
                sorted_data, index_mapping = self.sort_state_mgr.apply_sort_to_data(
                    self.table.points_data
                )
                self._apply_sort_result(
                    sorted_data,
                    index_mapping,
                    column,
                    order,
                    persist=False,
                    skip_fill_data=True,
                )
            finally:
                self.table._is_sorting = False
        except Exception as e:
            from utils.logger import global_logger

            global_logger.debug(f"restore_persisted_sort_on_init: 跳过恢复: {e}")

    def _apply_sort_result(
        self, sorted_data, index_mapping, column, order, *, persist=True, skip_fill_data=False
    ):
        """应用排序结果（原子操作）

        确保所有状态更新在一次操作中完成，避免中间状态不一致。
        包含完整的回滚机制。

        Args:
            persist: 是否写入本地排序持久化配置。
            skip_fill_data: 为 True 时不触发 fill_data（用于启动阶段由首帧统一渲染）。
        """
        # 备份当前状态（用于异常回滚）
        backup = {
            'points_data': self.table.points_data[:],
            'checkbox_states': dict(self.table.checkbox_states),
            'original_data': getattr(self.table, 'original_data', None),
        }

        try:
            # 1. 更新 points_data
            self.table.points_data = sorted_data

            # 2. 同步更新 original_data（确保数据源一致性）
            if backup['original_data'] is not None:
                if backup['original_data'] is not self.table.original_data:
                    # 深拷贝：创建新的列表避免引用问题
                    self.table.original_data = [dict(p) for p in sorted_data]
                else:
                    # 浅引用情况：直接赋值
                    self.table.original_data = sorted_data[:]

            # 3. 更新排序指示器UI
            if hasattr(self.table, 'sort_ui') and self.table.sort_ui:
                self.table.sort_ui.update_sort_indicator(column, order)

            # 4. 重建复选框状态映射（使用字典推导式优化性能）
            self._remap_checkbox_states(index_mapping)

            # 5. 索引映射：points_data 已按显示顺序物理重排，行号与下标一致，
            # 不可再保留「新行→排序前旧下标」映射，否则 display_to_data 会读错行
            # （发布值/发布时间等依赖 _get_safe_data_index 的路径会错位）。
            if hasattr(self.table, 'index_mapper'):
                self.table.index_mapper.clear_sort_mapping()

            # 6. 重新渲染表格（启动恢复排序时可跳过，由首帧 fill_data 统一绘制）
            if not skip_fill_data:
                self.table.fill_data(is_initial_load=True)
                self._sync_action_column_container()

            # 7. 通知实时更新系统重建索引
            self.table._schedule_index_rebuild()

            # 8. 暂停实时更新，延迟重建索引（避免排序期间的脏数据写入）
            if not skip_fill_data and hasattr(self.table, 'realtime_updater') and self.table.realtime_updater:
                self.table.realtime_updater.set_active(False)

                # 取消之前的定时器（如果有），防止竞态条件
                if self._rebuild_timer is not None:
                    try:
                        self._rebuild_timer.stop()
                    except Exception:
                        pass  # 忽略停止失败

                # 创建新的延迟重建定时器
                self._rebuild_timer = QTimer.singleShot(100, self._after_sort_rebuild_index)

            if persist:
                try:
                    from utils.points_table_sort_store import save_persisted_sort

                    save_persisted_sort(self.table, column, order)
                except Exception as persist_err:
                    from utils.logger import global_logger

                    global_logger.warning(f"排序状态持久化保存失败: {persist_err}")

        except Exception as e:
            from utils.logger import global_logger
            global_logger.error(f"应用排序结果失败: {e}")
            # 回滚所有状态到备份值
            self.table.points_data = backup['points_data']
            self.table.checkbox_states = backup['checkbox_states']
            if backup['original_data'] is not None:
                self.table.original_data = backup['original_data']
            raise

    def _remap_checkbox_states(self, index_mapping):
        """重新映射复选框状态（性能优化版）

        排序后，物理行号变化了，但复选框状态应该跟随数据移动。
        使用字典推导式替代循环，提升大数据量下的性能。

        Args:
            index_mapping: 排序映射 {新位置: 原始位置}
        """
        # 使用字典推导式（更Pythonic、更高效）
        self.table.checkbox_states = {
            new_row: self.table.checkbox_states[old_row]
            for new_row, old_row in index_mapping.items()
            if old_row in self.table.checkbox_states
        }

        # 重新计算选中数量
        if hasattr(self.table.events, 'recalculate_checked_count'):
            self.table.events.recalculate_checked_count()

    def _after_sort_rebuild_index(self):
        """排序完成后的延迟索引重建（带竞态保护）

        在排序操作完成后100ms执行，确保：
        1. UI已完成渲染
        2. 避免排序期间的脏数据写入错误的行
        3. RealtimeUpdater 的索引与排序后的数据一致
        4. 快速连续排序时只执行最新一次重建（防止竞态条件）
        """
        # 清除定时器引用（表示已执行）
        self._rebuild_timer = None

        if hasattr(self.table, 'realtime_updater') and self.table.realtime_updater:
            self.table.realtime_updater.rebuild_index()
            self.table.realtime_updater.set_active(True)
