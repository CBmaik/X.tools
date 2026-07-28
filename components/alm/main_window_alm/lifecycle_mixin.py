from __future__ import annotations

from components.alm.main_window_alm.mixin_imports import *  # noqa: F403


def _disconnect_qt_signal(signal) -> None:
    try:
        signal.disconnect()
    except (TypeError, RuntimeError):
        pass


class AlmLifecycleMixin:
    """ALM 运行时资源回收：定时器、后台任务引用、内存缓存。"""

    _ALM_DEBOUNCE_TIMER_ATTRS = (
        "_alm_apply_column_widths_debounce",
        "_alm_persist_column_widths_debounce",
        "_alm_filter_refresh_debounce",
        "_alm_filter_persist_debounce",
        "_alm_full_sync_ui_debounce",
        "_alm_next_page_debounce",
        "_alm_member_cards_refresh_debounce",
        "_alm_test_plan_cascade_debounce",
        "_alm_test_plan_detail_next_page_debounce",
        "_alm_work_item_assignee_search_debounce",
    )

    _ALM_TASK_LIST_ATTRS = (
        "_alm_tasks",
        "_alm_stamps_tasks",
        "_alm_member_search_tasks",
        "_alm_auth_tasks",
        "_alm_token_refresh_tasks",
        "_alm_snapshot_tasks",
        "_alm_db_load_tasks",
        "_alm_current_user_tasks",
        "_alm_test_plan_detail_tasks",
        "_alm_test_plan_case_detail_tasks",
        "_alm_test_plan_module_tree_tasks",
        "_alm_test_plan_cascade_tasks",
        "_alm_work_item_detail_tasks",
        "_alm_work_item_assignee_tasks",
    )

    def _runtime_is_shutting_down(self) -> bool:
        return bool(getattr(self, "_runtime_resources_shutdown", False))

    def _cancel_alm_debounce_timers(self) -> None:
        for attr in self._ALM_DEBOUNCE_TIMER_ATTRS:
            timer = getattr(self, attr, None)
            if timer is not None:
                timer.cancel()

    def _disconnect_alm_task_signals(self, task) -> None:
        signals = getattr(task, "signals", None)
        if signals is None:
            return
        for name in ("finished", "error", "empty", "chunk", "thinking_chunk", "status"):
            _disconnect_qt_signal(getattr(signals, name, None))

    def _cancel_alm_pending_tasks(self) -> None:
        for task_list_name in self._ALM_TASK_LIST_ATTRS:
            tasks = getattr(self, task_list_name, None)
            if not isinstance(tasks, list):
                continue
            for task in list(tasks):
                cancel = getattr(task, "cancel", None)
                if callable(cancel):
                    try:
                        cancel()
                    except Exception:
                        pass
                self._disconnect_alm_task_signals(task)
            tasks.clear()

    def _shutdown_alm_task_scheduler(self) -> None:
        scheduler = getattr(self, "_alm_task_scheduler", None)
        if scheduler is None or not hasattr(scheduler, "shutdown"):
            return
        # Shared MainWindow scheduler is shut down by MainWindow.cleanup().
        try:
            owner = scheduler.parent() if hasattr(scheduler, "parent") else None
        except Exception:
            owner = None
        if owner is not None and owner is not self:
            try:
                scheduler.cancel_tasks()
            except Exception:
                pass
            return
        try:
            scheduler.cancel_tasks()
            scheduler.shutdown(wait_ms=1500)
        except Exception:
            pass

    def _drain_alm_thread_pool(self, *, wait_ms: int = 1500) -> None:
        pool = getattr(self, "_alm_task_pool", None)
        if pool is None:
            return
        try:
            pool.clear()
            pool.waitForDone(max(0, int(wait_ms)))
        except Exception:
            pass

    def _trim_alm_memory_caches(self) -> None:
        """释放可重建的 ALM 内存缓存（不影响已渲染表格）。"""
        self._init_alm_perf_helpers()
        self._invalidate_alm_member_count_caches()
        self._invalidate_alm_db_load_cache()
        self._invalidate_alm_table_render_signature()
        self._alm_tab_table_dirty.clear()
        try:
            from components.alm.http.alm_task_cache import prune_expired

            prune_expired()
        except ImportError:
            pass
        try:
            from components.ai.alm_data_tools import invalidate_db_overview_cache

            invalidate_db_overview_cache()
        except ImportError:
            pass

    def _periodic_trim_alm_memory(self) -> None:
        """轮询/批量刷新后轻量回收过期缓存。"""
        try:
            from components.alm.http.alm_task_cache import prune_expired

            prune_expired()
        except ImportError:
            pass

    def _shutdown_alm_runtime_resources(self) -> None:
        if getattr(self, "_runtime_resources_shutdown", False):
            return
        self._runtime_resources_shutdown = True

        scheduler = getattr(self, "_alm_background_scheduler", None)
        if scheduler is not None:
            _disconnect_qt_signal(getattr(scheduler, "tray_poll_finished", None))
            scheduler.stop()

        anchor = getattr(self, "_alm_poll_message_anchor", None)
        if anchor is not None:
            anchor.destroy_anchor()

        self._cancel_alm_debounce_timers()
        self._stop_alm_refresh_batch()
        if getattr(self, "_alm_full_sync_running", False):
            try:
                self._abort_alm_full_sync("application shutdown")
            except Exception:
                self._finish_alm_full_sync(success=False)

        self._cancel_alm_pending_tasks()
        self._shutdown_alm_task_scheduler()
        self._alm_list_request_tabs_in_flight.clear()
        self._alm_list_request_in_flight = False
        self._drain_alm_thread_pool()

        try:
            from components.alm.http.alm_task_cache import clear as clear_alm_task_cache

            clear_alm_task_cache()
        except ImportError:
            pass
        self._trim_alm_memory_caches()
