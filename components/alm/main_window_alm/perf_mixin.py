from __future__ import annotations

from components.alm.main_window_alm.mixin_imports import *  # noqa: F403


class AlmPerfMixin:
    """ALM mixin: perf"""
    def _init_alm_perf_helpers(self) -> None:
        if getattr(self, "_alm_perf_helpers_ready", False):
            return
        from components.alm.ui.ui_debounce import UiDebounceTimer

        self._alm_perf_helpers_ready = True
        self._alm_member_cards_signature: tuple | None = None
        self._alm_member_cards_roster_signature: tuple | None = None
        self._alm_member_card_by_identity: dict[str, Any] = {}
        self._alm_table_render_signature: dict[int, tuple] = {}
        self._alm_column_width_target_table: AlmTaskTableView | None = None
        self._alm_apply_column_widths_debounce = UiDebounceTimer(
            self,
            self._apply_alm_table_column_widths,
            delay_ms=120,
        )
        self._alm_persist_column_widths_debounce = UiDebounceTimer(
            self,
            lambda: self._persist_alm_table_column_widths(),
            delay_ms=400,
        )
        self._alm_filter_refresh_debounce = UiDebounceTimer(
            self,
            self._run_debounced_alm_filter_refresh,
            delay_ms=300,
        )
        self._alm_filter_persist_debounce = UiDebounceTimer(
            self,
            self._flush_alm_filter_state,
            delay_ms=400,
        )
        self._alm_full_sync_ui_debounce = UiDebounceTimer(
            self,
            self._flush_alm_full_sync_ui,
            delay_ms=self._ALM_FULL_SYNC_UI_DEBOUNCE_MS,
        )
        self._alm_full_sync_pending_tab: int | None = None
        self._alm_full_sync_ui_rows_shown: dict[int, int] = {}
        self._alm_full_sync_cache_dirty = False
        self._alm_db_load_generation_by_tab: dict[int, int] = {}
        self._alm_next_page_tab_pending: int | None = None
        self._alm_next_page_debounce = UiDebounceTimer(
            self,
            self._run_debounced_alm_next_page_request,
            delay_ms=120,
        )
        self._alm_member_task_counts_cache: dict[str, int] | None = None
        self._alm_member_task_counts_sig: tuple | None = None
        self._alm_member_defect_counts_cache: dict[str, int] | None = None
        self._alm_member_defect_counts_sig: tuple | None = None
        self._alm_member_defect_cards_cache: list[dict[str, Any]] | None = None
        self._alm_member_defect_cards_sig: tuple | None = None
        self._alm_member_test_case_counts_cache: dict[str, int] | None = None
        self._alm_member_test_case_counts_sig: tuple | None = None
        self._alm_member_test_plan_exec_counts_cache: dict[str, int] | None = None
        self._alm_member_test_plan_exec_counts_sig: tuple | None = None
        self._alm_work_item_member_records_cache: list[dict[str, Any]] | None = None
        self._alm_disk_member_cards_snapshot: list[dict[str, Any]] | None = None
        self._alm_member_cards_disk_hydrate_attempted = False
        self._alm_member_card_bundle_sig: tuple | None = None
        self._alm_member_cards_refresh_debounce = UiDebounceTimer(
            self,
            self._async_flush_alm_member_cards_refresh,
            delay_ms=250,
        )
        self._alm_tab_table_dirty: dict[int, bool] = {}
        self._alm_db_load_filter_signature_by_tab: dict[int, tuple] = {}
        self._alm_tab_fetch_stale: dict[int, bool] = {}
        self._alm_tray_poll_ui_dirty = False
        self._alm_pending_filter_change_kind: str = "scope"
        self._alm_list_request_tabs_in_flight: set[int] = set()

        from components.alm.http.alm_task_scheduler import AlmTaskScheduler

        # Prefer MainWindow-owned shared scheduler (ALM + BI same pool).
        shared = None
        mw = getattr(self, "_main_window", None)
        if mw is not None:
            shared = getattr(mw, "_alm_task_scheduler", None)
        if isinstance(shared, AlmTaskScheduler):
            self._alm_task_scheduler = shared
        elif not isinstance(getattr(self, "_alm_task_scheduler", None), AlmTaskScheduler):
            self._alm_task_scheduler = AlmTaskScheduler(parent=self)
    def _schedule_apply_alm_table_column_widths(
        self,
        table: AlmTaskTableView | None = None,
    ) -> None:
        self._init_alm_perf_helpers()
        if table is not None:
            self._alm_column_width_target_table = table
        self._alm_apply_column_widths_debounce.schedule()
    def _invalidate_alm_table_render_signature(self, tab_index: int | None = None) -> None:
        if not hasattr(self, "_alm_table_render_signature"):
            return
        if tab_index is None:
            self._alm_table_render_signature.clear()
        else:
            self._alm_table_render_signature.pop(tab_index, None)
    def _member_cards_roster_signature(self, members: list[dict[str, Any]]) -> tuple:
        filter_roster: tuple[str, ...] = ()
        panel = getattr(self, "_alm_filter_panel", None)
        if panel is not None:
            filter_roster = tuple(
                member_record_identity(record)
                for record in panel.selected_member_records()
                if member_record_identity(record)
            )
        return (
            self._alm_focused_member_identity or "",
            filter_roster,
            tuple(member_record_identity(record) for record in members),
        )
    def _member_cards_detail_signature(self, members: list[dict[str, Any]]) -> tuple:
        return (
            self._member_cards_roster_signature(members),
            tuple(
                (
                    member_record_identity(record),
                    int(record.get("task_count", 0) or 0),
                    int(record.get("defect_count", 0) or 0),
                    int(record.get("test_case_count", 0) or 0),
                    int(record.get("test_plan_exec_count", 0) or 0),
                    self._member_card_title(record),
                    self._member_card_subtitle(record),
                )
                for record in members
            ),
        )
    def _alm_filtered_rows_signature(
        self,
        rows: list[AlmTaskRow],
        *,
        tab_index: int,
    ) -> tuple:
        page_query = self._alm_page_search_query_for_tab(tab_index).casefold()
        if not rows:
            return (tab_index, self._alm_focused_member_identity or "", page_query, 0, "", "")
        return (
            tab_index,
            self._alm_focused_member_identity or "",
            page_query,
            len(rows),
            self._alm_task_row_identity(rows[0]),
            self._alm_task_row_identity(rows[-1]),
        )

    def _alm_db_filter_signature(self, filter_kwargs: dict[str, Any]) -> tuple:
        """SQLite 筛选参数签名，用于 Tab 切换时跳过重复读库。"""
        items: list[tuple[str, str]] = []
        for key in sorted(filter_kwargs.keys()):
            value = filter_kwargs[key]
            try:
                encoded = json.dumps(value, sort_keys=True, ensure_ascii=False)
            except TypeError:
                encoded = repr(value)
            items.append((key, encoded))
        return tuple(items)

    def _invalidate_alm_db_load_cache(self, tab_index: int | None = None) -> None:
        if not hasattr(self, "_alm_db_load_filter_signature_by_tab"):
            return
        if tab_index is None:
            self._alm_db_load_filter_signature_by_tab.clear()
        else:
            self._alm_db_load_filter_signature_by_tab.pop(tab_index, None)

    def _remember_alm_db_load_filter(self, tab_index: int, filter_kwargs: dict[str, Any]) -> None:
        self._init_alm_perf_helpers()
        self._alm_db_load_filter_signature_by_tab[tab_index] = self._alm_db_filter_signature(
            filter_kwargs
        )

    def _alm_tab_api_rows(self, tab_index: int) -> list[AlmTaskRow]:
        if tab_index == ALM_TAB_DEFECTS:
            return self._alm_api_defect_rows
        if tab_index == ALM_TAB_TEST_PLAN:
            return self._alm_api_test_plan_rows
        if tab_index == ALM_TAB_TEST_CASE:
            return self._alm_api_test_case_rows
        return self._alm_api_task_rows

    def _mark_alm_tab_fetch_stale(self, tab_index: int) -> None:
        self._init_alm_perf_helpers()
        self._alm_tab_fetch_stale[tab_index] = True

    def _clear_alm_tab_fetch_stale(self, tab_index: int) -> None:
        self._init_alm_perf_helpers()
        self._alm_tab_fetch_stale[tab_index] = False

    def _run_debounced_alm_filter_refresh(self) -> None:
        if getattr(self, "_alm_full_sync_running", False):
            self._alm_filter_refresh_dirty_during_sync = True
            return
        kind = getattr(self, "_alm_pending_filter_change_kind", "scope")
        if kind == "page_search" and self._alm_current_tab_index in ALM_DATA_TABS:
            self._refresh_alm_items_from_filter(
                self._alm_current_tab_index,
                force_refresh=True,
            )
            return
        if kind == "status" and self._alm_current_tab_index in ALM_DATA_TABS:
            self._refresh_alm_items_from_filter(
                self._alm_current_tab_index,
                force_refresh=True,
            )
            return
        self._refresh_all_alm_items_from_filter(force_refresh=True)

    def _alm_tab_has_cached_api_rows(self, tab_index: int) -> bool:
        return bool(self._alm_tab_api_rows(tab_index))

    def _should_refresh_alm_tab_on_switch(self, tab_index: int) -> bool:
        """Tab 切换时是否需发起网络拉取（有缓存则跳过，保持逻辑闭环）。"""
        if tab_index not in ALM_DATA_TABS:
            return False
        sidebar = getattr(self, "sidebar", None)
        icon = None
        if sidebar is not None:
            icon = getattr(sidebar, "alm_icon", None) or getattr(sidebar, "mqtt_icon", None)
        if icon is not None and not icon.isEnabled():
            return False
        if self._alm_list_uses_database(tab_index):
            return False
        if self._alm_tab_fetch_stale.get(tab_index):
            return True
        if self._alm_tab_has_cached_api_rows(tab_index):
            return False
        pagination = self._alm_pagination(tab_index)
        if pagination.get("active_query_key"):
            return False
        return True

    def _refresh_alm_tab_on_switch_if_needed(self, tab_index: int) -> None:
        if not self._should_refresh_alm_tab_on_switch(tab_index):
            return
        if tab_index == ALM_TAB_DEFECTS:
            self._refresh_alm_defects_from_filter()
        elif tab_index == ALM_TAB_WORK_ITEMS:
            self._refresh_alm_tasks_from_filter()
        elif tab_index == ALM_TAB_TEST_PLAN:
            self._refresh_alm_test_plans_from_filter()
        elif tab_index == ALM_TAB_TEST_CASE:
            self._refresh_alm_test_cases_from_filter()

    def _alm_active_tab_display_is_current(self) -> bool:
        """当前活动 Tab 的表格已与内存数据一致，切回 ALM 时可跳过重绘。"""
        tab_index = self._alm_current_tab_index
        if tab_index not in ALM_DATA_TABS:
            return True
        self._init_alm_perf_helpers()
        if self._alm_tab_table_dirty.get(tab_index):
            return False
        if self._alm_tab_fetch_stale.get(tab_index):
            return False
        table = self._alm_table_for_tab(tab_index)
        if table is None:
            return True
        rows = self._alm_rows_after_panel_filters(tab_index=tab_index)
        if self._alm_focused_member_record:
            rows = [
                row
                for row in rows
                if self._row_matches_focused_member(row, tab_index=tab_index)
            ]
        rows = self._alm_rows_after_page_search(rows, tab_index=tab_index)
        render_signature = self._alm_filtered_rows_signature(rows, tab_index=tab_index)
        return self._alm_table_render_signature.get(tab_index) == render_signature

    def _apply_alm_workspace_on_switch(self) -> None:
        if hasattr(self, "is_alm_active") and not self.is_alm_active():
            return
        stack = getattr(self, "right_stack", None)
        if stack is not None and stack.currentIndex() != APP_PAGE_ALM:
            return
        self._ensure_alm_initial_data_loaded()
        self._sync_alm_auth_status_label()
        self._init_alm_perf_helpers()
        if not self._alm_active_tab_display_is_current():
            self._apply_alm_active_tab_list_display(apply_table=True)
        self._refresh_alm_tab_on_switch_if_needed(self._alm_current_tab_index)
