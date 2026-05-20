from utils.logger import global_logger
from components.table.search_engine import SearchEngine


class SearchLifecycleManager:
    """搜索生命周期管理器 - 协调搜索操作的完整生命周期

    职责：
    - 执行完整的搜索流程（触发 → 计算 → 更新状态 → 通知渲染）
    - 数据变更同步（删除/新增/修改后的索引更新）
    - 确保 RealtimeUpdater 与搜索模式协同
    - 逻辑闭环保证（所有操作都有对应的清理/恢复）

    设计原则：
    - 单一入口：所有搜索相关操作都通过此类协调
    - 自动联动：数据变更自动更新搜索状态和 UI
    - 异常安全：即使发生异常也能保持一致性
    - 可观测：详细的日志记录，便于调试
    """

    def __init__(self, table, state_manager, index_mapper):
        """初始化生命周期管理器

        Args:
            table: PointsTable 实例
            state_manager: SearchStateManager 实例
            index_mapper: IndexMapper 实例
        """
        self.table = table
        self.state_manager = state_manager
        self.index_mapper = index_mapper

    def execute_search(self, keyword):
        """执行完整的搜索流程

        流程：
        1. 调用搜索引擎计算匹配结果
        2. 更新状态管理器
        3. 触发过滤渲染
        4. 通知 RealtimeUpdater 重建索引

        Args:
            keyword: 搜索关键词
        """
        global_logger.debug(f"[SearchLifecycle] 开始执行搜索: {repr(keyword)}")

        try:
            if not keyword or not keyword.strip():
                self.clear_search()
                return

            data_length = len(self.table.points_data)

            match_fields = ['_name', 'key']
            if getattr(self.table, 'is_service_data', False):
                match_fields = ['ServiceName', 'identifier']

            filtered_indices = SearchEngine.search(
                self.table.points_data,
                keyword,
                match_fields=match_fields,
                case_sensitive=False
            )

            self.state_manager.activate_search(
                keyword=keyword.lower().strip(),
                filtered_indices=filtered_indices,
                total_count=data_length
            )

            global_logger.debug(
                f"[SearchLifecycle] 搜索完成，调用 fill_data_with_filter"
            )

            self._trigger_filtered_render(filtered_indices)

            global_logger.debug("[SearchLifecycle] 搜索流程执行完毕")

        except Exception as e:
            global_logger.error(f"[SearchLifecycle] 执行搜索时发生异常: {e}", exc_info=True)
            self.clear_search()

    def clear_search(self):
        """清除搜索，恢复完整显示

        流程：
        1. 取消搜索状态（通过 SearchStateManager 唯一数据源）
        2. 同步兼容属性（临时方案，待外部模块迁移完成后移除）
        3. 重新渲染全部数据
        4. 通知 RealtimeUpdater 重建索引

        设计原则：
        - SearchStateManager 是唯一的状态数据源
        - 兼容属性同步是临时措施，保证外部模块正常工作
        - TODO: 当所有外部模块迁移到标准接口后，移除步骤2的代码
        """
        global_logger.debug("[SearchLifecycle] 开始清除搜索")

        try:
            # ✅ 步骤1: 唯一的状态更新点：通过 SearchStateManager
            self.state_manager.deactivate_search()

            # ✅ 步骤2: 同步兼容属性（临时方案 - 必须保留！）
            # 原因：以下外部模块仍在直接访问这些兼容属性，必须保持同步：
            #   - RealtimeUpdater (realtime_updater.py:L396,L403,L406)
            #   - VisibleRegionManager (visible_region_manager.py:L131,L133,L135,L136)
            #   - PointsTableCore.is_in_search_mode() (points_table_core.py:L458)
            #
            # 如果不同步这些属性，会导致：
            #   ❌ 状态不一致（SearchStateManager说非搜索模式，但兼容属性说是）
            #   ❌ 索引越界崩溃（使用过时的 _filtered_indices）
            #   ❌ 数据显示错误（错误的搜索模式判断）
            #
            # 迁移计划：
            #   TODO-1: 修复 PointsTableCore.is_in_search_mode() 使用 SearchStateManager
            #   TODO-2: 创建 get_filtered_index_for_display_row() 统一接口
            #   TODO-3: 迁移 RealtimeUpdater 使用新接口
            #   TODO-4: 迁移 VisibleRegionManager 使用新接口
            #   TODO-5: 完成后删除此处的兼容属性同步代码
            if hasattr(self.table, '_is_search_mode'):
                self.table._is_search_mode = False

            if hasattr(self.table, '_filtered_indices'):
                self.table._filtered_indices = []

            global_logger.debug("[SearchLifecycle] 调用 fill_data 恢复完整显示")
            self.table.fill_data(is_initial_load=True)

            self._notify_realtime_updater_rebuild()

            global_logger.debug("[SearchLifecycle] 搜索已清除，显示已恢复")

        except Exception as e:
            global_logger.error(f"[SearchLifecycle] 清除搜索时发生异常: {e}", exc_info=True)

    def on_data_deleted(self, deleted_original_idx):
        """数据删除后的索引同步

        当在搜索状态下删除某一行后，需要更新过滤索引列表以保持一致性。

        Args:
            deleted_original_idx: 被删除行的原始索引
        """
        global_logger.debug(
            f"[SearchLifecycle] 处理数据删除: deleted_original_idx={deleted_original_idx}"
        )

        if not self.state_manager.is_active():
            global_logger.debug("[SearchLifecycle] 非搜索模式，跳过索引同步")
            return

        try:
            current_indices = self.state_manager.get_filtered_indices()

            if deleted_original_idx not in current_indices:
                global_logger.debug(
                    f"[SearchLifecycle] 被删除索引不在过滤结果中，无需更新"
                )
                return

            updated_indices = []
            for idx in current_indices:
                if idx < deleted_original_idx:
                    updated_indices.append(idx)
                elif idx > deleted_original_idx:
                    updated_indices.append(idx - 1)

            self.state_manager.update_filtered_indices(updated_indices)

            global_logger.debug(
                f"[SearchLifecycle] 过滤索引已更新: 删除前={len(current_indices)}, "
                f"删除后={len(updated_indices)}"
            )

        except Exception as e:
            global_logger.error(
                f"[SearchLifecycle] 删除后索引同步失败: {e}", exc_info=True
            )

    def on_data_added(self, new_original_idx):
        """数据新增后的过滤结果更新

        当新增数据后，检查是否匹配当前搜索词，如果匹配则添加到过滤结果。

        Args:
            new_original_idx: 新增数据的原始索引
        """
        global_logger.debug(
            f"[SearchLifecycle] 处理数据新增: new_original_idx={new_original_idx}"
        )

        if not self.state_manager.is_active():
            global_logger.debug("[SearchLifecycle] 非搜索模式，跳过检查")
            return

        keyword = self.state_manager.get_keyword()
        if not keyword:
            return

        try:
            if new_original_idx >= len(self.table.points_data):
                global_logger.warning(
                    f"[SearchLifecycle] 索引越界: original_idx={new_original_idx}, "
                    f"points_data长度={len(self.table.points_data)}"
                )
                return

            point = self.table.points_data[new_original_idx]

            matches = SearchEngine._matches(
                point,
                keyword,
                ['_name', 'key'],
                case_sensitive=False
            )

            if matches:
                current_indices = self.state_manager.get_filtered_indices()

                inserted = False
                for i, existing_idx in enumerate(current_indices):
                    if new_original_idx < existing_idx:
                        current_indices.insert(i, new_original_idx)
                        inserted = True
                        break

                if not inserted:
                    current_indices.append(new_original_idx)

                self.state_manager.update_filtered_indices(current_indices)

                global_logger.debug(
                    f"[SearchLifecycle] 新增数据匹配成功，已添加到过滤结果"
                )
            else:
                global_logger.debug(
                    f"[SearchLifecycle] 新增数据不匹配当前搜索词"
                )

        except Exception as e:
            global_logger.error(
                f"[SearchLifecycle] 新增数据检查异常: {e}", exc_info=True
            )

    def on_data_modified(self, modified_original_idx):
        """数据修改后的过滤结果验证

        当修改某条数据后，验证是否仍然匹配当前搜索条件。
        如果不再匹配，从过滤结果中移除；如果之前不匹配但现在匹配，添加进去。

        Args:
            modified_original_idx: 被修改数据的原始索引
        """
        global_logger.debug(
            f"[SearchLifecycle] 处理数据修改: modified_original_idx={modified_original_idx}"
        )

        if not self.state_manager.is_active():
            return

        keyword = self.state_manager.get_keyword()
        if not keyword:
            return

        try:
            if modified_original_idx >= len(self.table.points_data):
                return

            point = self.table.points_data[modified_original_idx]
            current_indices = self.state_manager.get_filtered_indices()
            currently_in_results = modified_original_idx in current_indices

            matches = SearchEngine._matches(
                point,
                keyword,
                ['_name', 'key'],
                case_sensitive=False
            )

            if matches and not currently_in_results:
                inserted = False
                for i, existing_idx in enumerate(current_indices):
                    if modified_original_idx < existing_idx:
                        current_indices.insert(i, modified_original_idx)
                        inserted = True
                        break

                if not inserted:
                    current_indices.append(modified_original_idx)

                self.state_manager.update_filtered_indices(current_indices)
                global_logger.debug("[SearchLifecycle] 修改后数据开始匹配，已添加")

            elif not matches and currently_in_results:
                current_indices.remove(modified_original_idx)
                self.state_manager.update_filtered_indices(current_indices)
                global_logger.debug("[SearchLifecycle] 修改后数据不再匹配，已移除")

        except Exception as e:
            global_logger.error(
                f"[SearchLifecycle] 修改后验证异常: {e}", exc_info=True
            )

    def ensure_consistency(self):
        """一致性检查和修复

        验证当前搜索状态是否与实际数据一致，如果不一致则修复。
        用于异常恢复或定期校验。

        Returns:
            bool: 是否通过一致性检查
        """
        global_logger.debug("[SearchLifecycle] 开始一致性检查")

        try:
            if not self.state_manager.is_active():
                return True

            filtered_indices = self.state_manager.get_filtered_indices()
            data_length = len(self.table.points_data)
            total_count = self.state_manager.get_total_count()

            issues = []

            if total_count != data_length:
                issues.append(f"总量不一致: state={total_count}, actual={data_length}")

            for idx in filtered_indices:
                if idx < 0 or idx >= data_length:
                    issues.append(f"无效索引: {idx} (范围: 0-{data_length-1})")

            if len(filtered_indices) != len(set(filtered_indices)):
                issues.append("存在重复索引")

            if issues:
                global_logger.warning(
                    f"[SearchLifecycle] 一致性检查发现问题: {'; '.join(issues)}"
                )

                valid_indices = [i for i in filtered_indices if 0 <= i < data_length]
                seen = set()
                unique_indices = [x for x in valid_indices if x not in seen and not seen.add(x)]

                self.state_manager.update_filtered_indices(unique_indices)
                self.state_manager._total_count = data_length

                global_logger.debug(
                    f"[SearchLifecycle] 已修复: {len(filtered_indices)} → {len(unique_indices)}"
                )

                return False

            global_logger.debug("[SearchLifecycle] 一致性检查通过")
            return True

        except Exception as e:
            global_logger.error(
                f"[SearchLifecycle] 一致性检查异常: {e}", exc_info=True
            )
            return False

    def _trigger_filtered_render(self, filtered_indices):
        """触发过滤渲染（委托给 PointsTableCore）

        Args:
            filtered_indices: 过滤后的原始索引列表
        """
        try:
            if hasattr(self.table, 'fill_data_with_filter'):
                self.table.fill_data_with_filter(filtered_indices)
            else:
                global_logger.warning(
                    "[SearchLifecycle] table 没有 fill_data_with_filter 方法"
                )
        except Exception as e:
            global_logger.error(
                f"[SearchLifecycle] 触发过滤渲染失败: {e}", exc_info=True
            )
            raise

    def _notify_realtime_updater_rebuild(self):
        """通知 RealtimeUpdater 重建键值索引"""
        try:
            if hasattr(self.table, 'realtime_updater') and self.table.realtime_updater:
                if hasattr(self.table.realtime_updater, 'rebuild_index'):
                    from PyQt6.QtCore import QTimer
                    QTimer.singleShot(10, self._delayed_rebuild_index)
        except Exception as e:
            global_logger.debug(
                f"[SearchLifecycle] 通知 RealtimeUpdater 失败: {e}"
            )

    def _delayed_rebuild_index(self):
        """延迟重建索引（确保在 points_data 恢复后执行）"""
        try:
            if (hasattr(self.table, 'realtime_updater') and 
                self.table.realtime_updater and
                hasattr(self.table.realtime_updater, 'rebuild_index')):
                self.table.realtime_updater.rebuild_index()
                global_logger.debug("[SearchLifecycle] 延迟重建索引完成")
        except Exception as e:
            global_logger.warning(f"[SearchLifecycle] 延迟重建索引失败: {e}")

    def cleanup(self):
        """清理资源"""
        try:
            self.clear_search()
        except Exception:
            pass
