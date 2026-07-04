"""测点表搜索过滤与索引重建（防抖调度）。"""

from __future__ import annotations


class PointsTableSearchFilterMixin:
    """搜索模式、过滤渲染与键值索引重建（由 PointsTableCore 混入）。"""

    def _set_filtered_indices(self, indices):
        """设置过滤索引列表（统一入口 - 同步到 SearchStateManager）"""
        from utils.logger import global_logger

        sm = self.search_state_manager
        if sm is None:
            return
        try:
            if indices:
                keyword = sm.get_keyword()
                sm.activate_search(
                    keyword=keyword,
                    filtered_indices=list(indices),
                    total_count=len(self.points_data),
                )
            else:
                kw = (sm.get_keyword() or "").strip()
                if sm.is_active() and kw:
                    total = sm.get_total_count()
                    if total <= 0 and self.points_data is not None:
                        total = len(self.points_data)
                    sm.activate_search(
                        keyword=sm.get_keyword(),
                        filtered_indices=[],
                        total_count=total,
                    )
                else:
                    sm.deactivate_search()
        except Exception as e:
            global_logger.warning(f"同步到 SearchStateManager 失败: {e}")

    def _is_in_search_mode(self):
        """判断是否处于搜索模式（统一入口）"""
        if self.search_state_manager:
            return self.search_state_manager.is_search_mode()
        return False

    def get_display_row_count(self):
        """当前表格应展示的数据行数（搜索/排序时为可见条数）。"""
        if self._is_in_search_mode():
            if self.search_state_manager:
                return self.search_state_manager.get_filtered_count()
            return 0
        if self.index_mapper:
            sort_map = getattr(self.index_mapper, "_sort_mapping", None)
            if sort_map:
                return len(sort_map)
        return getattr(self, "total_rows", 0)

    def fill_data_with_filter(self, filtered_indices):
        """使用过滤后的数据显示表格"""
        from utils.logger import global_logger

        if not self.utils._is_object_alive():
            global_logger.warning(
                "fill_data_with_filter: PointsTable 对象已销毁，跳过过滤渲染"
            )
            return

        if not filtered_indices:
            self._set_filtered_indices([])
            self._show_empty_table()
            return

        try:
            self._set_filtered_indices(filtered_indices)

            if getattr(self, "points_model", None) is not None:
                self.points_model.clear_transient_state()
                try:
                    self.fill_data(is_initial_load=True)
                finally:
                    if self.realtime_updater:
                        self._schedule_index_rebuild()
                return

        except RuntimeError as e:
            global_logger.critical(
                f"fill_data_with_filter: C++对象已被删除，无法完成过滤渲染: {e}",
                exc_info=True,
            )

    def clear_search_filter(self):
        """清除搜索过滤，恢复显示全部数据（带幂等性保护）"""
        from utils.logger import global_logger

        if not self._is_in_search_mode():
            global_logger.debug("clear_search_filter: 已在非搜索模式，跳过重复调用")
            return

        if getattr(self, "_is_rendering", False):
            global_logger.debug(
                "clear_search_filter: 正在渲染中，将标记待渲染后重新触发 "
                "(current _is_rendering=True)"
            )
            self._pending_full_render = True
            return

        global_logger.debug("clear_search_filter: 执行清除操作")
        self.search.clear_search()
        self._pending_full_render = False

    def _schedule_index_rebuild(self):
        """带防抖的索引重建调度"""
        if getattr(self, "_cleaned", False):
            return

        from utils.qt_main_thread import run_on_main_thread

        def _arm() -> None:
            if getattr(self, "_cleaned", False):
                return
            if self._rebuild_index_timer is not None:
                try:
                    self._rebuild_index_timer.stop()
                    self._rebuild_index_timer.deleteLater()
                except Exception:
                    pass
                self._rebuild_index_timer = None

            from PyQt6.QtCore import QTimer
            from utils.runtime_tuning import table_rebuild_index_debounce_ms

            self._rebuild_index_timer = QTimer(self)
            self._rebuild_index_timer.setSingleShot(True)
            self._rebuild_index_timer.timeout.connect(self._delayed_rebuild_index)
            self._rebuild_index_timer.start(table_rebuild_index_debounce_ms())

        run_on_main_thread(_arm)

    def _delayed_rebuild_index(self):
        """延迟重建键值索引（搜索模式切换后）"""
        from utils.logger import debug_log, global_logger

        if getattr(self, "_cleaned", False):
            return
        if self.utils and not self.utils._is_object_alive():
            return

        if self.realtime_updater:
            try:
                if not self.points_data:
                    global_logger.warning(
                        "[PointsTableCore] 延迟重建索引失败: points_data 为空"
                    )
                    return

                if len(self.points_data) == 0:
                    global_logger.debug(
                        "[PointsTableCore] 跳过索引重建: points_data 为空列表"
                    )
                    return

                self.realtime_updater.rebuild_index()

                self._rebuild_publish_key_row_index()

                self.realtime_updater.dirty_row_cache.cleanup()
                debug_log(
                    "[PointsTableCore] 已清除脏行缓存（搜索模式切换后）"
                )

                global_logger.debug("[PointsTableCore] 延迟重建键值索引完成（搜索模式切换后）")
            except Exception as e:
                global_logger.warning(f"延迟重建键值索引失败: {e}")

    def _show_empty_table(self):
        """显示空表格（搜索无结果时调用）"""
        from utils.logger import global_logger

        if not self.utils._is_object_alive():
            global_logger.warning("_show_empty_table: PointsTable 对象已销毁，跳过")
            return

        if getattr(self, "points_model", None) is not None:
            self.editing_rows.clear()
            self.initial_edit_row = -1
            self.points_model.clear_transient_state()
            self.fill_data(is_initial_load=True)
            return

    def get_display_row_to_original_index(self, display_row):
        """获取显示行对应的原始数据索引"""
        return self.utils._get_safe_data_index(display_row)

    def is_in_search_mode(self):
        """判断是否处于搜索模式（统一公开接口）"""
        if self.search_state_manager:
            return self.search_state_manager.is_search_mode()
        return False
