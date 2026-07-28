from utils.qt_main_thread import run_on_main_thread


class PointsTableRenderer:
    """测点列表渲染协调器 — Model/View 模式下仅同步行数、预取发布值与可视区控件。"""

    def __init__(self, table):
        self.table = table
        self._last_render_top = 0
        self._last_render_bottom = 0
        self._deferred_gen = 0

    def _schedule_on_main(self, fn) -> None:
        run_on_main_thread(fn)

    def _enter_edit_mode_deferred(self, rows: list[int], batch_size: int = 8) -> None:
        """分片进入编辑模式，避免一次创建大量控件。"""
        if not rows or not self._is_object_alive():
            return
        try:
            from utils.resource_manager import global_resource_manager

            if global_resource_manager.should_throttle_ui():
                batch_size = 3
        except Exception:
            pass
        pending = list(rows)
        gen = self._deferred_gen

        def _step() -> None:
            if (
                not self._is_object_alive()
                or gen != self._deferred_gen
                or not pending
            ):
                return
            chunk = pending[:batch_size]
            del pending[:batch_size]
            for row in chunk:
                try:
                    self.table.toggle_edit_mode(row, True)
                except (RuntimeError, Exception):
                    pass
            if pending:
                self._schedule_on_main(_step)

        self._schedule_on_main(_step)

    def fill_data(self, is_initial_load=False):
        """刷新表格：模型按需渲染单元格，不再逐行 setItem/setCellWidget。"""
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
            self.table._is_rendering = True
            self.table._needs_initial_hydrate = bool(is_initial_load)

            if getattr(self.table, 'points_model', None) is None:
                self.table.ui_manager.cleanup_pool()

            is_search = self.table.is_in_search_mode() if hasattr(self.table, 'is_in_search_mode') else False
            display_rows = self.table.get_display_row_count()
            expected_row_count = display_rows + (0 if is_search else 1)

            t_set = QElapsedTimer()
            if perf:
                t_set.start()
            row_count_changed = self.table.rowCount() != expected_row_count
            if row_count_changed:
                try:
                    self.table.setRowCount(expected_row_count)
                except Exception as e:
                    global_logger.warning(f"设置行数失败: {e}")
                    self.table.setRowCount(max(0, expected_row_count))
            elif self.table.points_model is not None:
                if is_initial_load:
                    self.table.points_model.refresh_all()
                else:
                    self.table.points_model.notify_data_changed()

            if perf:
                from utils.table_perf import log_elapsed
                log_elapsed(
                    t_set,
                    "setRowCount",
                    file_name=getattr(self.table, "file_name", ""),
                )
                perf.mark("after_setRowCount")

            top_row, bottom_row = self.table.viewport_row_range(buffer=15)
            self._last_render_top = top_row
            self._last_render_bottom = bottom_row

            try:
                if not self.table.updatesEnabled():
                    self.table.setUpdatesEnabled(True)
                self.table.setUpdatesEnabled(False)
            except Exception as e:
                global_logger.warning(f"禁用UI更新失败: {e}")

            if display_rows <= 0:
                self._on_render_complete()
                if perf:
                    perf.end("empty_table")
                return

            if not self._is_object_alive():
                return

            if top_row <= bottom_row:
                try:
                    self.table.sync_viewport_content(
                        top_row=top_row,
                        bottom_row=bottom_row,
                        force=is_initial_load,
                    )
                except RuntimeError:
                    return

            if perf:
                perf.end("model_view_fill")
            self._on_render_complete()

        except RuntimeError:
            self._safe_enable_updates()
            self.table._is_rendering = False
            try:
                self.table.render_completed.emit()
            except Exception:
                pass
        except Exception as e:
            global_logger.error(f"fill_data 失败: {e}", exc_info=True)
            self._safe_enable_updates()
            self.table._is_rendering = False
            try:
                self.table.render_completed.emit()
            except Exception:
                pass

    def _on_render_complete(self):
        """渲染完成后的批量设置"""
        if not self._is_object_alive():
            self.table._is_rendering = False
            return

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
                self._enter_edit_mode_deferred([self.table.initial_edit_row])

            rows = [
                row for row in list(self.table.editing_rows)
                if 0 <= row < len(self.table.points_data)
            ]
            if rows:
                self._enter_edit_mode_deferred(rows)

            self.table.ui_manager._set_action_column_width()

            if not (self.table.is_in_search_mode() if hasattr(self.table, 'is_in_search_mode') else False):
                self.table.ui_manager._update_add_button_row()

        except Exception as e:
            from utils.logger import global_logger
            global_logger.error(f"_on_render_complete 渲染后处理出错: {e}", exc_info=True)
        finally:
            self._safe_enable_updates()
            self.table._is_rendering = False

            self.table._render_lock = None

            if getattr(self.table, "_needs_initial_hydrate", False):
                self.table._needs_initial_hydrate = False
                try:
                    from components.table.publish_hydrator import global_publish_hydrator

                    global_publish_hydrator.hydrate_active(self.table)
                except Exception as e:
                    from utils.logger import global_logger
                    global_logger.debug(f"首开发布列 hydration 失败: {e}")

            if self.table.realtime_updater:
                self.table.realtime_updater.invalidate_format_cache()
                self.table.realtime_updater.invalidate_column_mapping_cache()

            try:
                self.table.render_completed.emit()
            except Exception:
                pass

    def _safe_enable_updates(self):
        self.table.utils._safe_enable_updates()

    def _is_object_alive(self):
        return self.table.utils._is_object_alive()
