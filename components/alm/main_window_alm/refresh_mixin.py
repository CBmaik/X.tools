from __future__ import annotations

from components.alm.main_window_alm.mixin_imports import *  # noqa: F403


class AlmRefreshMixin:
    """ALM mixin: refresh"""
    _ALM_REFRESH_BATCH_PARALLEL = 2

    def _set_alm_list_fetch_busy(self, busy: bool) -> None:
        sidebar = getattr(self, "sidebar", None)
        if sidebar is not None:
            icon = getattr(sidebar, "alm_icon", None) or getattr(sidebar, "mqtt_icon", None)
            if icon is not None:
                icon.setEnabled(not busy)
        if self._alm_sync_btn is not None:
            self._alm_sync_btn.setEnabled(not busy)
    def _prepare_scheduled_poll_fetch(self) -> None:
        """托盘/后台轮询前解除可能卡死的批量刷新与侧栏锁。"""
        if self._alm_refresh_batch_running and not self._alm_list_request_in_flight:
            self._stop_alm_refresh_batch()
        self._alm_pending_filter_request = False
        self._set_alm_list_fetch_busy(False)

    def _refresh_alm_test_plan_detail_from_db_if_open(self) -> None:
        plan_uuid = str(getattr(self, "_alm_test_plan_detail_plan_uuid", "") or "").strip()
        stack = getattr(self, "_alm_test_plan_page_stack", None)
        detail_index = getattr(self, "_ALM_TEST_PLAN_PAGE_DETAIL", 1)
        if not plan_uuid or stack is None or stack.currentIndex() != detail_index:
            return
        from components.alm.http.alm_test_plan_case_rows import (
            load_test_plan_case_rows,
            set_test_plan_case_rows,
        )

        rows = load_test_plan_case_rows(plan_uuid, prefer_database=True)
        set_test_plan_case_rows(plan_uuid, rows)
        detail_table = getattr(self, "alm_test_plan_detail_table", None)
        if detail_table is not None:
            detail_table.set_rows(rows)
        plan_row = getattr(self, "_alm_test_plan_detail_plan_row", None)
        self._update_alm_test_plan_detail_stats(plan_row, plan_uuid=plan_uuid)

    def _refresh_alm_tab_after_background_persist(
        self,
        tab_index: int,
        *,
        apply_table: bool,
    ) -> None:
        if tab_index not in ALM_DATA_TABS:
            return
        if self._alm_list_uses_database(tab_index):
            if tab_index == ALM_TAB_WORK_ITEMS:
                self._refresh_work_item_table_from_database(apply_table=apply_table)
            elif tab_index == ALM_TAB_DEFECTS:
                self._refresh_defect_table_from_database(apply_table=apply_table)
            elif tab_index == ALM_TAB_TEST_PLAN:
                self._refresh_test_plan_table_from_database(apply_table=apply_table)
            elif tab_index == ALM_TAB_TEST_CASE:
                self._refresh_test_case_table_from_database(apply_table=apply_table)
            return
        self._hydrate_alm_tab_memory_from_database(tab_index)
        if tab_index == ALM_TAB_WORK_ITEMS:
            self._apply_work_item_list_display(apply_table=apply_table)
        elif tab_index == ALM_TAB_DEFECTS:
            self._apply_defect_list_display(apply_table=apply_table)
        elif tab_index == ALM_TAB_TEST_PLAN:
            self._apply_test_plan_list_display(apply_table=apply_table)
        elif tab_index == ALM_TAB_TEST_CASE:
            self._apply_test_case_list_display(apply_table=apply_table)

    def _apply_alm_ui_after_background_persist(self, summary: dict | None = None) -> None:
        """托盘/后台线程落库完成后，同步内存与当前活动页展示。"""
        if not getattr(self, "_alm_initial_data_loaded", False):
            return
        self._init_alm_perf_helpers()
        persisted = []
        if isinstance(summary, dict):
            raw = summary.get("persisted_tabs")
            if isinstance(raw, list):
                persisted = [int(value) for value in raw if isinstance(value, (int, float))]
        if isinstance(summary, dict) and summary.get("poll_ok") is False and not persisted:
            return

        self._invalidate_alm_db_load_cache()
        for tab_index in ALM_DATA_TABS:
            self._mark_alm_tab_fetch_stale(tab_index)
        self._hydrate_all_alm_tabs_memory_from_database()

        if not self.isVisible() or self.isMinimized():
            self._alm_tray_poll_ui_dirty = True
            self._schedule_alm_member_cards_refresh()
            return

        self._refresh_alm_ui_after_tray_poll()

    def _refresh_alm_ui_after_tray_poll(self) -> None:
        """窗口可见时：用最新库数据刷新 ALM 活动页签与测试计划详情。"""
        if not getattr(self, "_alm_initial_data_loaded", False):
            return
        self._init_alm_perf_helpers()
        self._alm_tray_poll_ui_dirty = False

        if hasattr(self, "is_alm_active"):
            on_alm_page = bool(self.is_alm_active())
        else:
            on_alm_page = (
                getattr(self, "right_stack", None) is not None
                and self.right_stack.currentIndex() == APP_PAGE_ALM
            )
        if not on_alm_page:
            self._alm_tray_poll_ui_dirty = True
            return

        tab_index = self._alm_current_tab_index
        self._refresh_alm_tab_after_background_persist(
            tab_index,
            apply_table=self._is_alm_tab_active(tab_index),
        )
        self._schedule_alm_member_cards_refresh()
        self._refresh_alm_test_plan_detail_from_db_if_open()
        self._maybe_flush_deferred_test_plan_cascade(source="tray-ui-refresh")
        if hasattr(self, "_xiaotai_autonomous_on_alm_refresh_done"):
            self._xiaotai_autonomous_on_alm_refresh_done()
        global_logger.info("[ALM] UI refreshed after background persist tab=%s", tab_index)

    @pyqtSlot(str)
    def _on_alm_scheduled_poll_due(self, source: str = "scheduler") -> None:
        if self._runtime_is_shutting_down():
            return
        if not getattr(self, "_alm_initial_data_loaded", False):
            global_logger.debug(
                "[ALM] scheduled poll skipped (%s): initial data not loaded",
                source,
            )
            return
        last = getattr(self, "_alm_last_poll_attempt_mono", None)
        if last is not None and (time.monotonic() - float(last)) < 30.0:
            global_logger.debug(
                "[ALM] scheduled poll skipped (%s): debounce %.1fs",
                source,
                time.monotonic() - float(last),
            )
            return
        global_logger.info("[ALM] scheduled poll start (%s)", source)
        scheduler = getattr(self, "_alm_background_scheduler", None)
        if scheduler is not None:
            scheduler.mark_poll_attempt_started()
        else:
            self._alm_last_poll_attempt_mono = time.monotonic()
        self._prepare_scheduled_poll_fetch()
        self._touch_alm_connection_ui()
        self._poll_alm_tasks()

    def _poll_alm_tasks(self) -> None:
        if not getattr(self, "_alm_initial_data_loaded", False):
            return
        self._periodic_trim_alm_memory()
        self._start_alm_refresh_batch(
            force_refresh=True,
            force_refresh_active_tab=False,
        )
    def _track_alm_list_request_started(self, tab_index: int) -> None:
        self._init_alm_perf_helpers()
        self._alm_list_request_tabs_in_flight.add(tab_index)
        self._alm_list_request_in_flight = bool(self._alm_list_request_tabs_in_flight)
        self._set_alm_list_fetch_busy(True)

    def _stop_alm_refresh_batch(self) -> None:
        self._alm_refresh_batch_running = False
        self._alm_refresh_batch_queue = []
    def _alm_sidebar_blocks_list_fetch(self) -> bool:
        """请求进行中会禁用侧栏按钮；分批刷新时仍需继续拉取后续 Tab。"""
        sidebar = getattr(self, "sidebar", None)
        icon = None
        if sidebar is not None:
            icon = getattr(sidebar, "alm_icon", None) or getattr(sidebar, "mqtt_icon", None)
        enabled = True if icon is None else bool(icon.isEnabled())
        return not enabled and not self._alm_refresh_batch_running
    def _finish_alm_tab_refresh_without_network(self) -> None:
        if self._alm_refresh_batch_running:
            self._complete_alm_list_request_cycle(append=False)
    def _complete_alm_list_request_cycle(self, *, append: bool = False, tab_index: int | None = None) -> None:
        """列表请求结束：分批刷新时继续下一 Tab，否则恢复侧栏按钮。"""
        self._init_alm_perf_helpers()
        if tab_index is not None:
            self._alm_list_request_tabs_in_flight.discard(tab_index)
        self._alm_list_request_in_flight = bool(self._alm_list_request_tabs_in_flight)
        self._touch_alm_connection_ui()
        if getattr(self, "_alm_full_sync_running", False):
            return
        if append:
            self._restore_alm_button()
            return
        if self._alm_refresh_batch_running and self._alm_refresh_batch_queue:
            self._dispatch_alm_refresh_batch_fill_slots()
            return
        if self._alm_refresh_batch_running and self._alm_list_request_tabs_in_flight:
            return
        self._stop_alm_refresh_batch()
        self._restore_alm_button()
    def _dispatch_alm_refresh_batch_fill_slots(self) -> None:
        if not self._alm_refresh_batch_running:
            self._dispatch_next_alm_refresh_batch_item()
            return
        self._init_alm_perf_helpers()
        max_parallel = self._ALM_REFRESH_BATCH_PARALLEL
        while (
            self._alm_refresh_batch_queue
            and len(self._alm_list_request_tabs_in_flight) < max_parallel
        ):
            if self._alm_sidebar_blocks_list_fetch():
                self._alm_pending_filter_request = True
                self._stop_alm_refresh_batch()
                return
            tab_index, force_refresh = self._alm_refresh_batch_queue[0]
            if tab_index in self._alm_list_request_tabs_in_flight:
                break
            self._alm_refresh_batch_queue.pop(0)
            self._refresh_alm_items_from_filter(tab_index, force_refresh=force_refresh)
            if self._alm_list_request_in_flight:
                continue
            break
        if (
            not self._alm_refresh_batch_queue
            and not self._alm_list_request_tabs_in_flight
        ):
            self._stop_alm_refresh_batch()
            self._schedule_alm_member_cards_refresh(immediate=True)
            self._restore_alm_button()
            self._xiaotai_autonomous_on_alm_refresh_done()
            self._periodic_trim_alm_memory()
            try:
                from components.ai.alm_ai_prewarm import schedule_alm_ai_prewarm

                schedule_alm_ai_prewarm()
            except ImportError:
                pass
    def _dispatch_next_alm_refresh_batch_item(self) -> None:
        if self._alm_list_request_in_flight and not self._alm_refresh_batch_running:
            return
        self._dispatch_alm_refresh_batch_fill_slots()
    def _start_alm_refresh_batch(
        self,
        *,
        force_refresh: bool = False,
        force_refresh_active_tab: bool = False,
    ) -> None:
        """工作项 → 缺陷 → 测试计划 → 测试用例；支持有限并发拉取。"""
        if self._alm_filter_panel is None:
            return

        self._stop_alm_refresh_batch()
        active_tab = self._alm_current_tab_index
        network_queue: list[tuple[int, bool]] = []
        for tab_index in ALM_DATA_TABS:
            if tab_index == ALM_TAB_DEFECTS and self._alm_defect_list_uses_database():
                self._refresh_defect_table_from_database(
                    apply_table=self._is_alm_tab_active(ALM_TAB_DEFECTS),
                )
                continue
            if tab_index == ALM_TAB_WORK_ITEMS and self._alm_work_item_list_uses_database():
                self._refresh_work_item_table_from_database(
                    apply_table=self._is_alm_tab_active(ALM_TAB_WORK_ITEMS),
                )
                continue
            if tab_index == ALM_TAB_TEST_CASE and self._alm_test_case_list_uses_database():
                self._refresh_test_case_table_from_database(
                    apply_table=self._is_alm_tab_active(ALM_TAB_TEST_CASE),
                )
                continue
            if tab_index == ALM_TAB_TEST_PLAN and self._alm_test_plan_list_uses_database():
                self._refresh_test_plan_table_from_database(
                    apply_table=self._is_alm_tab_active(ALM_TAB_TEST_PLAN),
                )
                continue
            tab_force = force_refresh
            if force_refresh_active_tab and tab_index == active_tab:
                tab_force = True
            elif force_refresh_active_tab:
                tab_force = False
            network_queue.append((tab_index, tab_force))

        if network_queue:
            self._alm_refresh_batch_queue = network_queue
            self._alm_refresh_batch_running = True
            if self._alm_sidebar_blocks_list_fetch():
                self._alm_pending_filter_request = True
                return
            self._dispatch_alm_refresh_batch_fill_slots()
            return

        self._sync_alm_left_member_cards()
        self._restore_alm_button()
        self._xiaotai_autonomous_on_alm_refresh_done()
    def _refresh_all_alm_items_from_filter(self, *, force_refresh: bool = False) -> None:
        self._start_alm_refresh_batch(force_refresh=force_refresh)

    def _maybe_load_alm_data_on_startup(self) -> None:
        """进入 ALM 工作区时再拉数（懒加载）。"""
        if hasattr(self, "is_alm_active"):
            if self.is_alm_active():
                self._ensure_alm_initial_data_loaded()
            return
        if getattr(self, "right_stack", None) is None:
            return
        if self.right_stack.currentIndex() == APP_PAGE_ALM:
            self._ensure_alm_initial_data_loaded()

    def _ensure_alm_initial_data_loaded(self) -> None:
        """首次进入 ALM 工作区时加载列表与连接探测（幂等）。"""
        if getattr(self, "_alm_initial_data_loaded", False):
            return
        self._alm_initial_data_loaded = True
        self._start_alm_stamps_request()
        self._refresh_all_alm_items_from_filter()
    def _reset_alm_pagination_state(
        self,
        *,
        clear_rows: bool = False,
        clear_display: bool = False,
        tab_index: int | None = None,
    ) -> None:
        tab_index = self._alm_current_tab_index if tab_index is None else tab_index
        pagination = self._alm_pagination(tab_index)
        pagination["active_query_key"] = ""
        pagination["next_page_cursor"] = ""
        pagination["has_next_page"] = False
        pagination["next_page_loading"] = False
        self._alm_seen_row_keys.setdefault(tab_index, set()).clear()
        if clear_rows:
            self._invalidate_alm_db_load_cache(tab_index)
            if tab_index == ALM_TAB_DEFECTS:
                self._alm_api_defect_rows = []
            elif tab_index == ALM_TAB_TEST_PLAN:
                self._alm_api_test_plan_rows = []
            elif tab_index == ALM_TAB_TEST_CASE:
                self._alm_api_test_case_rows = []
                self._alm_api_test_case_member_roster = None
            elif tab_index == ALM_TAB_WORK_ITEMS:
                self._alm_api_task_rows = []
        if clear_display:
            self._set_alm_rows_for_tab([], tab_index=tab_index)
    def _refresh_alm_tasks_from_filter(
        self,
        *,
        force_refresh: bool = False,
    ) -> None:
        self._refresh_alm_items_from_filter(ALM_TAB_WORK_ITEMS, force_refresh=force_refresh)
    def _refresh_alm_defects_from_filter(
        self,
        *,
        force_refresh: bool = False,
    ) -> None:
        self._refresh_alm_items_from_filter(ALM_TAB_DEFECTS, force_refresh=force_refresh)
    def _refresh_alm_test_plans_from_filter(
        self,
        *,
        force_refresh: bool = False,
    ) -> None:
        self._refresh_alm_items_from_filter(ALM_TAB_TEST_PLAN, force_refresh=force_refresh)
    def _refresh_alm_test_cases_from_filter(
        self,
        *,
        force_refresh: bool = False,
    ) -> None:
        self._refresh_alm_items_from_filter(ALM_TAB_TEST_CASE, force_refresh=force_refresh)
    def _refresh_alm_items_from_filter(
        self,
        tab_index: int,
        *,
        force_refresh: bool = False,
    ) -> None:
        if self._alm_filter_panel is None:
            return

        if self._alm_should_skip_list_network_fetch():
            if tab_index == ALM_TAB_DEFECTS and self._alm_defect_list_uses_database():
                self._refresh_defect_table_from_database(
                    apply_table=self._is_alm_tab_active(ALM_TAB_DEFECTS),
                )
            elif tab_index == ALM_TAB_TEST_CASE and self._alm_test_case_list_uses_database():
                self._refresh_test_case_table_from_database(
                    apply_table=self._is_alm_tab_active(ALM_TAB_TEST_CASE),
                )
            elif tab_index == ALM_TAB_WORK_ITEMS and self._alm_work_item_list_uses_database():
                self._refresh_work_item_table_from_database(
                    apply_table=self._is_alm_tab_active(ALM_TAB_WORK_ITEMS),
                )
            elif tab_index == ALM_TAB_TEST_PLAN and self._alm_test_plan_list_uses_database():
                self._refresh_test_plan_table_from_database(
                    apply_table=self._is_alm_tab_active(ALM_TAB_TEST_PLAN),
                )
            self._finish_alm_tab_refresh_without_network()
            return

        if tab_index == ALM_TAB_DEFECTS:
            if self._alm_defect_list_uses_database():
                self._refresh_defect_table_from_database(
                    apply_table=self._is_alm_tab_active(ALM_TAB_DEFECTS),
                )
                self._finish_alm_tab_refresh_without_network()
                return

            self._reset_alm_pagination_state(tab_index=ALM_TAB_DEFECTS)
            pagination = self._alm_pagination(ALM_TAB_DEFECTS)
            pagination["active_query_key"] = ""
            if self._alm_sidebar_blocks_list_fetch():
                self._alm_pending_filter_request = True
                return
            self._alm_pending_filter_request = False
            self._start_alm_request(force_refresh=force_refresh, tab_index=ALM_TAB_DEFECTS)
            return

        if tab_index == ALM_TAB_TEST_CASE:
            if self._alm_test_case_list_uses_database():
                self._refresh_test_case_table_from_database(
                    apply_table=self._is_alm_tab_active(ALM_TAB_TEST_CASE),
                )
                self._finish_alm_tab_refresh_without_network()
                return

            self._reset_alm_pagination_state(tab_index=ALM_TAB_TEST_CASE)
            pagination = self._alm_pagination(ALM_TAB_TEST_CASE)
            pagination["active_query_key"] = ""
            if self._alm_sidebar_blocks_list_fetch():
                self._alm_pending_filter_request = True
                return
            self._alm_pending_filter_request = False
            self._start_alm_request(force_refresh=force_refresh, tab_index=ALM_TAB_TEST_CASE)
            return

        if tab_index == ALM_TAB_WORK_ITEMS:
            if self._alm_work_item_list_uses_database():
                self._refresh_work_item_table_from_database(
                    apply_table=self._is_alm_tab_active(ALM_TAB_WORK_ITEMS),
                )
                self._finish_alm_tab_refresh_without_network()
                return

            self._reset_alm_pagination_state(tab_index=ALM_TAB_WORK_ITEMS)
            pagination = self._alm_pagination(ALM_TAB_WORK_ITEMS)
            pagination["active_query_key"] = ""
            if self._alm_sidebar_blocks_list_fetch():
                self._alm_pending_filter_request = True
                return
            self._alm_pending_filter_request = False
            self._start_alm_request(force_refresh=force_refresh, tab_index=ALM_TAB_WORK_ITEMS)
            return

        if tab_index == ALM_TAB_TEST_PLAN:
            if self._alm_test_plan_list_uses_database():
                self._refresh_test_plan_table_from_database(
                    apply_table=self._is_alm_tab_active(ALM_TAB_TEST_PLAN),
                )
                self._finish_alm_tab_refresh_without_network()
                return

            self._reset_alm_pagination_state(tab_index=ALM_TAB_TEST_PLAN)
            pagination = self._alm_pagination(ALM_TAB_TEST_PLAN)
            pagination["active_query_key"] = ""
            if self._alm_sidebar_blocks_list_fetch():
                self._alm_pending_filter_request = True
                return
            self._alm_pending_filter_request = False
            self._start_alm_request(force_refresh=force_refresh, tab_index=ALM_TAB_TEST_PLAN)
            return

        self._reset_alm_pagination_state(tab_index=tab_index)
        if self._alm_sidebar_blocks_list_fetch():
            self._alm_pending_filter_request = True
            return

        self._alm_pending_filter_request = False
        self._start_alm_request(force_refresh=force_refresh, tab_index=tab_index)
    def _restore_alm_button(self) -> None:
        self._set_alm_list_fetch_busy(False)
        if self._alm_pending_filter_request:
            self._alm_pending_filter_request = False
            QTimer.singleShot(0, self._refresh_all_alm_items_from_filter)

    def _async_refresh_alm_tab_after_background_persist(
        self,
        tab_index: int,
        *,
        apply_table: bool,
    ) -> None:
        """异步版本：后台持久化后刷新 Tab。"""
        if tab_index not in ALM_DATA_TABS:
            return
        if self._alm_list_uses_database(tab_index):
            if tab_index == ALM_TAB_WORK_ITEMS:
                self._refresh_work_item_table_from_database(apply_table=apply_table)
            elif tab_index == ALM_TAB_DEFECTS:
                self._refresh_defect_table_from_database(apply_table=apply_table)
            elif tab_index == ALM_TAB_TEST_PLAN:
                self._refresh_test_plan_table_from_database(apply_table=apply_table)
            elif tab_index == ALM_TAB_TEST_CASE:
                self._refresh_test_case_table_from_database(apply_table=apply_table)
            return

        self._async_hydrate_alm_tab_memory_from_database(
            tab_index,
            on_loaded=lambda success: self._on_async_tab_hydrate_complete(tab_index, success, apply_table),
        )

    def _on_async_tab_hydrate_complete(
        self,
        tab_index: int,
        success: bool,
        apply_table: bool,
    ) -> None:
        """异步 Tab 数据加载完成后的 UI 更新回调。"""
        if not success:
            return
        if tab_index == ALM_TAB_WORK_ITEMS:
            self._apply_work_item_list_display(apply_table=apply_table)
        elif tab_index == ALM_TAB_DEFECTS:
            self._apply_defect_list_display(apply_table=apply_table)
        elif tab_index == ALM_TAB_TEST_PLAN:
            self._apply_test_plan_list_display(apply_table=apply_table)
        elif tab_index == ALM_TAB_TEST_CASE:
            self._apply_test_case_list_display(apply_table=apply_table)

    def _async_apply_alm_ui_after_background_persist(self, summary: dict | None = None) -> None:
        """异步版本：后台落库完成后刷新 UI。"""
        if not getattr(self, "_alm_initial_data_loaded", False):
            return
        self._init_alm_perf_helpers()
        persisted = []
        if isinstance(summary, dict):
            raw = summary.get("persisted_tabs")
            if isinstance(raw, list):
                persisted = [int(value) for value in raw if isinstance(value, (int, float))]
        if isinstance(summary, dict) and summary.get("poll_ok") is False and not persisted:
            return

        self._invalidate_alm_db_load_cache()
        for tab_index in ALM_DATA_TABS:
            self._mark_alm_tab_fetch_stale(tab_index)

        self._async_hydrate_all_alm_tabs_memory_from_database(
            on_all_loaded=self._on_async_all_tabs_hydrate_complete,
        )

    def _on_async_all_tabs_hydrate_complete(self) -> None:
        """所有 Tab 异步加载完成后的后续处理。"""
        if not self.isVisible() or self.isMinimized():
            self._alm_tray_poll_ui_dirty = True
            self._async_schedule_alm_member_cards_refresh()
            return
        self._refresh_alm_ui_after_tray_poll()

    def _async_flush_alm_member_cards_refresh(self) -> None:
        """Debounce 到期后异步加载成员卡片计数并刷新左侧栏。"""
        self._invalidate_alm_member_count_caches()
        if getattr(self, "_alm_left_cards_layout", None) is None:
            return
        self._async_ensure_member_card_db_counts_loaded(
            on_loaded=lambda: self._sync_alm_left_member_cards(),
        )

    def _async_schedule_alm_member_cards_refresh(self, *, immediate: bool = False) -> None:
        """使用任务调度器异步刷新成员卡片。"""
        self._init_alm_perf_helpers()
        debounce = getattr(self, "_alm_member_cards_refresh_debounce", None)
        if immediate or debounce is None:
            if debounce is not None:
                debounce.cancel()
            self._async_flush_alm_member_cards_refresh()
            return
        debounce.schedule()
