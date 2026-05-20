from PyQt6.QtCore import QTimer

class PointsTableRenderer:
    """测点列表渲染器，负责渲染逻辑和虚拟滚动"""

    def __init__(self, table):
        self.table = table
        self._render_frame_size = 20
        self._current_render_row = 0
        self._target_render_row = 0
        self._render_generation = 0
        self._last_render_top = 0
        self._last_render_bottom = 0
        # 初始加载：视口同步后分段填充剩余行；None 表示非该模式
        self._initial_remainder_spans = None
        self._fast_initial_fill = False

    def fill_data(self, is_initial_load=False):
        """填充表格数据（简化的单模式渲染）"""
        from utils.logger import global_logger
        from utils.table_perf import TablePerfSession, is_table_perf_enabled
        from PyQt6.QtCore import QElapsedTimer

        if not self._is_object_alive():
            return

        perf = None
        if is_table_perf_enabled():
            perf = TablePerfSession(
                "fill_data",
                file_name=getattr(self.table, "file_name", ""),
                total_rows=getattr(self.table, "total_rows", 0),
            )

        try:
            self._render_generation = getattr(self, '_render_generation', 0) + 1
            render_gen = self._render_generation

            self._initial_remainder_spans = None
            self._fast_initial_fill = False

            self.table._is_rendering = True

            if hasattr(self.table, 'ui_manager'):
                self.table.ui_manager.cleanup_pool()

            top_row = self.table.rowAt(self.table.viewport().rect().top())
            bottom_row = self.table.rowAt(self.table.viewport().rect().bottom())

            buffer_size = 15
            top_row = max(0, top_row - buffer_size) if top_row != -1 else 0
            bottom_row = min(
                self.table.total_rows - 1,
                (bottom_row + buffer_size) if bottom_row != -1 else self.table.total_rows - 1
            )

            self._last_render_top = top_row
            self._last_render_bottom = bottom_row

            expected_row_count = self.table.total_rows + (0 if getattr(self.table, '_is_search_mode', False) else 1)
            need_set_rows = self.table.rowCount() != expected_row_count

            t_set = QElapsedTimer()
            if perf:
                t_set.start()
            if need_set_rows:
                try:
                    self.table.setRowCount(expected_row_count)
                except Exception as e:
                    global_logger.warning(f"设置行数失败: {e}")
                    self.table.setRowCount(max(0, expected_row_count))
            if perf:
                from utils.table_perf import log_elapsed
                log_elapsed(
                    t_set,
                    "setRowCount",
                    file_name=getattr(self.table, "file_name", ""),
                )
                perf.mark("after_setRowCount")

            visible_count = bottom_row - top_row + 1
            self._render_frame_size = min(visible_count, 50)

            self._current_render_row = top_row
            self._target_render_row = bottom_row

            try:
                if not self.table.updatesEnabled():
                    self.table.setUpdatesEnabled(True)
                self.table.setUpdatesEnabled(False)
            except Exception as e:
                global_logger.warning(f"禁用UI更新失败: {e}")

            from_scroll = getattr(self.table, '_fill_data_from_scroll', False)
            if (
                from_scroll
                and not need_set_rows
                and top_row <= bottom_row
                and not is_initial_load
            ):
                self._render_row_range_sync(top_row, bottom_row, render_gen)
                if perf:
                    perf.end("scroll_sync_path")
                return

            # 空表或无效区间：直接收尾
            if self.table.total_rows <= 0 or top_row > bottom_row:
                self._on_render_complete()
                if perf:
                    perf.end("empty_or_invalid_range")
                return

            use_initial_fast_path = (
                is_initial_load
                and need_set_rows
                and top_row <= bottom_row
            )

            if use_initial_fast_path:
                t_sync = QElapsedTimer()
                if perf:
                    t_sync.start()
                if not self._sync_fill_rows(top_row, bottom_row, render_gen):
                    if perf:
                        perf.end("cancelled_during_sync_viewport")
                    return
                if perf:
                    from utils.table_perf import log_elapsed
                    log_elapsed(
                        t_sync,
                        "sync_viewport_fill",
                        file_name=getattr(self.table, "file_name", ""),
                    )
                    perf.mark("after_sync_viewport")

                self._initial_remainder_spans = []
                if top_row > 0:
                    self._initial_remainder_spans.append((0, top_row - 1))
                if bottom_row < self.table.total_rows - 1:
                    self._initial_remainder_spans.append((bottom_row + 1, self.table.total_rows - 1))

                if not self._initial_remainder_spans:
                    self._initial_remainder_spans = None
                    self._on_render_complete()
                    if perf:
                        perf.end("initial_viewport_only")
                    return

                self._fast_initial_fill = True
                self._render_frame_size = min(120, max(50, self.table.total_rows))
                self._start_next_remainder_segment(render_gen)
                if perf:
                    perf.mark("scheduled_remainder")
                    perf.end("initial_remainder_async")
                return

            QTimer.singleShot(0, lambda g=render_gen: self._render_next_frame(g))
            if perf:
                perf.mark("scheduled_first_frame_legacy")
                perf.end("legacy_async_first_frame")

        except Exception as e:
            global_logger.error(f"fill_data 初始化失败: {e}", exc_info=True)
            self._safe_enable_updates()

    def _start_next_remainder_segment(self, render_gen):
        """消费 _initial_remainder_spans 的下一段并启动分帧渲染。"""
        spans = getattr(self, "_initial_remainder_spans", None)
        if not spans:
            self._initial_remainder_spans = None
            self._fast_initial_fill = False
            self._on_render_complete()
            return
        lo, hi = spans.pop(0)
        self._current_render_row = lo
        self._target_render_row = hi
        g = render_gen if render_gen is not None else getattr(self, '_render_generation', 0)
        QTimer.singleShot(0, lambda gen=g: self._render_next_frame(gen))

    def _point_for_display_row(self, display_row):
        """表格显示行 → points_data 中的记录（搜索/排序全量布局下与下标一致）。"""
        if display_row < 0:
            return None
        if hasattr(self.table, 'utils') and self.table.utils:
            data_idx = self.table.utils._get_safe_data_index(display_row)
            if data_idx < 0 or data_idx >= len(self.table.points_data):
                return None
            return self.table.points_data[data_idx]
        if display_row < len(self.table.points_data):
            return self.table.points_data[display_row]
        return None

    def _sync_fill_rows(self, top_row, bottom_row, render_gen):
        """同步填充 [top_row, bottom_row]（不含 _on_render_complete）。成功返回 True。"""
        from utils.logger import global_logger

        if not self._is_object_alive():
            self.table._is_rendering = False
            self._safe_enable_updates()
            return False

        if render_gen != getattr(self, '_render_generation', 0):
            self.table._is_rendering = False
            self._safe_enable_updates()
            return False

        try:
            for row in range(top_row, bottom_row + 1):
                if render_gen != getattr(self, '_render_generation', 0):
                    self.table._is_rendering = False
                    self._safe_enable_updates()
                    return False
                point = self._point_for_display_row(row)
                if point is None:
                    try:
                        self._create_empty_row(row)
                    except Exception:
                        pass
                    continue

                try:
                    self.table.ui_manager._fill_row_data(row, point)
                except Exception as e:
                    global_logger.error(f"填充数据行失败 (row={row}): {e}", exc_info=True)
                    try:
                        self._create_empty_row(row)
                    except Exception:
                        pass
            return render_gen == getattr(self, '_render_generation', 0)
        except Exception as e:
            global_logger.error(f"_sync_fill_rows 失败: {e}", exc_info=True)
            self.table._is_rendering = False
            self._safe_enable_updates()
            return False

    def _render_row_range_sync(self, top_row, bottom_row, render_gen):
        """同一事件循环内刷完视口+buffer（滚动路径，避免分帧定时器闪烁）"""
        from utils.logger import global_logger

        if not self._is_object_alive():
            self.table._is_rendering = False
            self._safe_enable_updates()
            return

        if render_gen != getattr(self, '_render_generation', 0):
            self.table._is_rendering = False
            self._safe_enable_updates()
            return

        try:
            if not self._sync_fill_rows(top_row, bottom_row, render_gen):
                return

            if render_gen != getattr(self, '_render_generation', 0):
                self.table._is_rendering = False
                self._safe_enable_updates()
                return

            self._on_render_complete()
        except Exception as e:
            global_logger.error(f"_render_row_range_sync 失败: {e}", exc_info=True)
            self.table._is_rendering = False
            self._safe_enable_updates()

    def _render_next_frame(self, render_gen=None):
        """渲染下一帧（优化的虚拟滚动渲染 + 边界检查）"""
        from utils.logger import global_logger

        if not self._is_object_alive():
            self.table._is_rendering = False
            return

        if render_gen is not None and render_gen != getattr(self, '_render_generation', 0):
            return

        end_row = min(self._current_render_row + self._render_frame_size, self._target_render_row + 1)

        for row in range(self._current_render_row, end_row):
            point = self._point_for_display_row(row)
            if point is None:
                try:
                    self._create_empty_row(row)
                except Exception:
                    pass
                continue

            try:
                self.table.ui_manager._fill_row_data(row, point)
            except Exception as e:
                global_logger.error(f"填充数据行失败 (row={row}): {e}", exc_info=True)
                try:
                    self._create_empty_row(row)
                except Exception:
                    pass

        self._current_render_row = end_row

        if self._current_render_row <= self._target_render_row:
            g = render_gen if render_gen is not None else getattr(self, '_render_generation', 0)
            delay_ms = 2 if getattr(self, '_fast_initial_fill', False) else 5
            QTimer.singleShot(delay_ms, lambda gen=g: self._render_next_frame(gen))
        else:
            if getattr(self, '_initial_remainder_spans', None) is not None:
                self._start_next_remainder_segment(render_gen)
            else:
                self._on_render_complete()

    def _create_empty_row(self, physical_row):
        """创建空行（用于错误降级或超出数据范围）- 委托给PointsTableUtils"""
        self.table.utils._create_empty_row(physical_row)

    def _on_render_complete(self):
        """渲染完成后的批量设置"""
        if not self._is_object_alive():
            self.table._is_rendering = False
            return

        self._initial_remainder_spans = None
        self._fast_initial_fill = False

        try:
            if not self.table.is_event_data:
                rh = getattr(self.table, 'ROW_HEIGHT', 50)
                try:
                    self.table.verticalHeader().setDefaultSectionSize(rh)
                except Exception:
                    pass

            lo = getattr(self, '_last_render_top', None)
            hi = getattr(self, '_last_render_bottom', None)
            if lo is not None and hi is not None and lo <= hi:
                self.table.ui_manager._set_row_heights(explicit_range=(lo, hi))
            else:
                self.table.ui_manager._set_row_heights()

            if 0 <= self.table.initial_edit_row < len(self.table.points_data):
                self.table.toggle_edit_mode(self.table.initial_edit_row, True)

            if hasattr(self.table, 'editing_rows'):
                for row in list(self.table.editing_rows):
                    if 0 <= row < len(self.table.points_data):
                        self.table.toggle_edit_mode(row, True)

            self.table.ui_manager._set_action_column_width()

            if not getattr(self.table, '_is_search_mode', False):
                self.table.ui_manager._update_add_button_row()

        except Exception as e:
            from utils.logger import global_logger
            global_logger.error(f"_on_render_complete 渲染后处理出错: {e}", exc_info=True)
        finally:
            self._safe_enable_updates()
            self.table._is_rendering = False

            if hasattr(self.table, '_render_lock'):
                self.table._render_lock = None

            if hasattr(self.table, 'realtime_updater') and self.table.realtime_updater:
                self.table.realtime_updater.invalidate_format_cache()
                self.table.realtime_updater.invalidate_column_mapping_cache()

            try:
                self.table.render_completed.emit()
            except Exception:
                pass

    def _safe_enable_updates(self):
        """安全地启用UI更新（带异常保护 + 对象存活检查）- 委托给PointsTableUtils"""
        self.table.utils._safe_enable_updates()

    def _is_object_alive(self):
        """检查 PyQt6 C++ 底层对象是否仍然存活 - 委托给PointsTableUtils"""
        return self.table.utils._is_object_alive()
