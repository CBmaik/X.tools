from __future__ import annotations

from components.alm.main_window_alm.mixin_imports import *  # noqa: F403


class AlmFilterMixin:
    """ALM mixin: filter"""
    def _alm_status_tab_key(self, tab_index: int) -> str:
        if tab_index == ALM_TAB_DEFECTS:
            return STATUS_TAB_DEFECTS
        if tab_index == ALM_TAB_TEST_PLAN:
            return STATUS_TAB_TEST_PLANS
        if tab_index == ALM_TAB_TEST_CASE:
            return STATUS_TAB_TEST_CASES
        return STATUS_TAB_WORK_ITEMS
    def _alm_statuses_for_tab(self, tab_index: int) -> list[str]:
        return list(
            self._alm_statuses_by_tab.get(
                tab_index,
                default_status_categories_for_tab(self._alm_status_tab_key(tab_index)),
            )
        )

    def _alm_created_date_linked_tab_indices(self, tab_index: int) -> tuple[int, ...]:
        del tab_index
        return ALM_DATA_TABS

    def _alm_shared_created_dates(self) -> tuple[str, str]:
        """各 Tab 共用的创建/最后更新时间区间（以工作项 Tab 为准）。"""
        stored = self._alm_created_dates_by_tab.get(ALM_TAB_WORK_ITEMS)
        if isinstance(stored, dict):
            return (
                str(stored.get("start", "")).strip(),
                str(stored.get("end", "")).strip(),
            )
        for tab_index in ALM_DATA_TABS:
            entry = self._alm_created_dates_by_tab.get(tab_index)
            if isinstance(entry, dict) and (
                str(entry.get("start", "")).strip() or str(entry.get("end", "")).strip()
            ):
                return (
                    str(entry.get("start", "")).strip(),
                    str(entry.get("end", "")).strip(),
                )
        return DEFAULT_CREATED_START, DEFAULT_CREATED_END

    def _sync_alm_created_dates_across_tabs(self) -> None:
        start, end = self._alm_shared_created_dates()
        payload = {"start": start, "end": end}
        for tab_index in ALM_DATA_TABS:
            self._alm_created_dates_by_tab[tab_index] = dict(payload)

    def _alm_created_dates_for_tab(self, tab_index: int) -> tuple[str, str]:
        del tab_index
        return self._alm_shared_created_dates()

    def _capture_alm_created_dates_from_panel(self, tab_index: int) -> None:
        if self._alm_filter_panel is None:
            return
        created_start, created_end = self._alm_filter_panel.selected_created_date_range()
        payload = {"start": created_start, "end": created_end}
        for linked_tab in self._alm_created_date_linked_tab_indices(tab_index):
            self._alm_created_dates_by_tab[linked_tab] = dict(payload)

    def _apply_alm_filter_panel_created_dates_for_tab(self, tab_index: int) -> None:
        if self._alm_filter_panel is None:
            return
        created_start, created_end = self._alm_created_dates_for_tab(tab_index)
        self._alm_filter_panel.set_created_date_range(created_start, created_end)

    def _apply_alm_filter_panel_date_label_for_tab(self, tab_index: int) -> None:
        if self._alm_filter_panel is None:
            return
        label = "最后更新时间" if tab_index == ALM_TAB_TEST_PLAN else "创建日期"
        self._alm_filter_panel.set_date_field_label(label)

    def _capture_alm_page_search(self) -> None:
        toolbar = getattr(self, "_alm_toolbar_search", None)
        if toolbar is not None:
            self._alm_page_search_keyword = toolbar.search_text()
        elif self._alm_filter_panel is not None:
            self._alm_page_search_keyword = self._alm_filter_panel.page_search_text()

    def _sync_alm_page_search_widgets(self) -> None:
        text = str(getattr(self, "_alm_page_search_keyword", "")).strip()
        if self._alm_filter_panel is not None:
            self._alm_filter_panel.set_page_search_text(text)
        toolbar = getattr(self, "_alm_toolbar_search", None)
        if toolbar is not None:
            toolbar.set_search_text(text)

    def _trigger_alm_page_search_refresh(self, tab_index: int | None = None) -> None:
        tab_index = self._alm_current_tab_index if tab_index is None else tab_index
        if tab_index not in ALM_DATA_TABS:
            return
        self._persist_alm_filter_state()
        self._init_alm_perf_helpers()
        self._alm_pending_filter_change_kind = "page_search"
        for stale_tab in ALM_DATA_TABS:
            self._mark_alm_tab_fetch_stale(stale_tab)
            self._invalidate_alm_db_load_cache(stale_tab)
        self._alm_filter_refresh_debounce.schedule()

    def _submit_alm_page_search(self, text: str) -> None:
        if self._alm_current_tab_index not in ALM_DATA_TABS:
            return
        normalized = str(text or "").strip()
        previous = str(getattr(self, "_alm_page_search_keyword", "")).strip()
        self._alm_page_search_keyword = normalized
        self._sync_alm_page_search_widgets()
        if previous == normalized:
            return
        self._trigger_alm_page_search_refresh()

    def _capture_alm_statuses_from_panel(self, tab_index: int) -> None:
        if self._alm_filter_panel is None:
            return
        self._alm_statuses_by_tab[tab_index] = self._alm_filter_panel.selected_status_categories()
    def _apply_alm_filter_panel_status_for_tab(self, tab_index: int) -> None:
        if self._alm_filter_panel is None:
            return
        self._alm_filter_panel.set_status_categories(self._alm_statuses_for_tab(tab_index))
    def _switch_alm_tab(self, index: int) -> None:
        if self._alm_content_stack is None:
            return
        index = max(0, min(index, self._alm_content_stack.count() - 1))
        previous_tab = self._alm_current_tab_index
        if previous_tab == index:
            # 可勾选按钮在重复点击时会自行 toggle，需恢复选中态样式。
            for tab_index, btn in enumerate(self._alm_tab_buttons):
                btn.setChecked(tab_index == index)
            return

        if previous_tab in ALM_DATA_TABS:
            self._capture_alm_statuses_from_panel(previous_tab)
            self._capture_alm_created_dates_from_panel(previous_tab)
            self._capture_alm_page_search()

        self._alm_current_tab_index = index
        self._alm_content_stack.setCurrentIndex(index)
        for tab_index, btn in enumerate(self._alm_tab_buttons):
            btn.setChecked(tab_index == index)

        on_data_tab = index in ALM_DATA_TABS
        if self._alm_sync_btn is not None:
            self._alm_sync_btn.setVisible(on_data_tab)
        toolbar_search = getattr(self, "_alm_toolbar_search", None)
        if toolbar_search is not None:
            toolbar_search.setVisible(on_data_tab)
            if not on_data_tab:
                toolbar_search.collapse()
        if self._alm_filter_btn is not None:
            self._alm_filter_btn.setVisible(on_data_tab)

        if not on_data_tab and self._alm_filter_panel is not None and self._alm_filter_panel.isVisible():
            self._alm_filter_panel.hide()
            if self._alm_filter_btn is not None:
                self._alm_filter_btn.setChecked(False)
            self._persist_alm_filter_state()
        if index in ALM_DATA_TABS:
            self._apply_alm_filter_panel_status_for_tab(index)
            self._apply_alm_filter_panel_created_dates_for_tab(index)
            self._apply_alm_filter_panel_date_label_for_tab(index)

        if index in ALM_DATA_TABS:
            self._flush_deferred_alm_tab_table(index)
            self._apply_alm_active_tab_list_display(apply_table=True)
            self._refresh_alm_tab_on_switch_if_needed(index)

        # 主题可视优先：切 Tab 时补刷当前表若仍 stale
        if hasattr(self, "_catch_up_stale_alm_table_theme"):
            self._catch_up_stale_alm_table_theme()

        if previous_tab in ALM_DATA_TABS or index in ALM_DATA_TABS:
            if self._should_sync_member_cards_on_tab_switch(previous_tab, index):
                self._sync_alm_left_member_cards()
    def _should_sync_member_cards_on_tab_switch(self, previous_tab: int, index: int) -> bool:
        if index == ALM_TAB_WORK_ITEMS or previous_tab == ALM_TAB_WORK_ITEMS:
            return True
        if index == ALM_TAB_TEST_PLAN or previous_tab == ALM_TAB_TEST_PLAN:
            return True
        if self._alm_focused_member_record:
            return True
        return False
    def _has_alm_credentials(self) -> bool:
        credentials = load_alm_credentials()
        return bool(credentials.get("username") and credentials.get("password"))
    def _show_login_dialog(self) -> None:
        self._prompt_alm_login_and_refresh(reason="manual-login")
    def _toggle_alm_filter_panel(self) -> None:
        if self._alm_filter_panel is None or self._alm_filter_btn is None:
            return
        visible = not self._alm_filter_panel.isVisible()
        self._alm_filter_panel.setVisible(visible)
        self._alm_filter_btn.setChecked(visible)
        toolbar_search = getattr(self, "_alm_toolbar_search", None)
        if toolbar_search is not None:
            toolbar_search.raise_()
        if visible:
            self._alm_filter_panel.focus_search_input()
        self._persist_alm_filter_state()
    def _restore_alm_filter_state(self, *, load_data: bool = True) -> None:
        if self._alm_filter_panel is None:
            return

        state = load_alm_filter_state()
        from components.alm.http.alm_filter_store import resolve_page_search_keyword

        self._alm_page_search_keyword = resolve_page_search_keyword(state)
        self._sync_alm_page_search_widgets()
        self._alm_filter_panel.set_member_records(state.get("members", []))
        from components.alm.http.alm_filter_store import (
            DEFAULT_SKIP_REQUEST_WITHOUT_MEMBERS,
            FILTER_SKIP_REQUEST_WITHOUT_MEMBERS_KEY,
        )

        self._alm_filter_panel.set_skip_request_without_members(
            bool(
                state.get(
                    FILTER_SKIP_REQUEST_WITHOUT_MEMBERS_KEY,
                    DEFAULT_SKIP_REQUEST_WITHOUT_MEMBERS,
                )
            )
        )
        statuses_by_tab = state.get(FILTER_STATUSES_BY_TAB_KEY, {})
        if isinstance(statuses_by_tab, dict):
            self._alm_statuses_by_tab[ALM_TAB_WORK_ITEMS] = list(
                statuses_by_tab.get(
                    STATUS_TAB_WORK_ITEMS,
                    default_status_categories_for_tab(STATUS_TAB_WORK_ITEMS),
                )
            )
            self._alm_statuses_by_tab[ALM_TAB_DEFECTS] = list(
                statuses_by_tab.get(
                    STATUS_TAB_DEFECTS,
                    default_status_categories_for_tab(STATUS_TAB_DEFECTS),
                )
            )
            self._alm_statuses_by_tab[ALM_TAB_TEST_PLAN] = list(
                statuses_by_tab.get(
                    STATUS_TAB_TEST_PLANS,
                    default_status_categories_for_tab(STATUS_TAB_TEST_PLANS),
                )
            )
            self._alm_statuses_by_tab[ALM_TAB_TEST_CASE] = list(
                statuses_by_tab.get(
                    STATUS_TAB_TEST_CASES,
                    default_status_categories_for_tab(STATUS_TAB_TEST_CASES),
                )
            )
        self._apply_alm_filter_panel_status_for_tab(ALM_TAB_WORK_ITEMS)
        created_dates_by_tab = state.get(FILTER_CREATED_DATES_BY_TAB_KEY, {})
        if isinstance(created_dates_by_tab, dict):
            for tab_index in ALM_DATA_TABS:
                tab_key = self._alm_status_tab_key(tab_index)
                entry = created_dates_by_tab.get(tab_key)
                if isinstance(entry, dict):
                    self._alm_created_dates_by_tab[tab_index] = {
                        "start": str(entry.get("start", "")).strip(),
                        "end": str(entry.get("end", "")).strip(),
                    }
        self._sync_alm_created_dates_across_tabs()
        active_tab = self._alm_current_tab_index
        if active_tab in ALM_DATA_TABS:
            self._apply_alm_filter_panel_created_dates_for_tab(active_tab)
            self._apply_alm_filter_panel_date_label_for_tab(active_tab)
        else:
            self._apply_alm_filter_panel_created_dates_for_tab(ALM_TAB_WORK_ITEMS)
            self._apply_alm_filter_panel_date_label_for_tab(ALM_TAB_WORK_ITEMS)
        visible = bool(state.get("panel_visible", False))
        self._alm_filter_panel.setVisible(visible)
        if self._alm_filter_btn is not None:
            self._alm_filter_btn.setChecked(visible)
        self._apply_alm_table_filters()
        if not load_data:
            self._hydrate_member_cards_from_disk_cache_if_valid()
            self._sync_alm_left_member_cards()
            return
        self._sync_alm_left_member_cards()
        self._apply_work_item_list_display(
            apply_table=self._is_alm_tab_active(ALM_TAB_WORK_ITEMS),
        )
        self._apply_defect_list_display(
            apply_table=self._is_alm_tab_active(ALM_TAB_DEFECTS),
        )
        self._apply_test_plan_list_display(
            apply_table=self._is_alm_tab_active(ALM_TAB_TEST_PLAN),
        )
        self._apply_test_case_list_display(
            apply_table=self._is_alm_tab_active(ALM_TAB_TEST_CASE),
        )
    def _persist_alm_filter_state(self, *, immediate: bool = False) -> None:
        if immediate:
            self._init_alm_perf_helpers()
            self._alm_filter_persist_debounce.cancel()
            self._flush_alm_filter_state()
            return
        self._init_alm_perf_helpers()
        self._alm_filter_persist_debounce.schedule()
    def _flush_alm_filter_state(self) -> None:
        if self._alm_filter_panel is None:
            return

        if self._alm_current_tab_index in ALM_DATA_TABS:
            self._capture_alm_statuses_from_panel(self._alm_current_tab_index)
            self._capture_alm_created_dates_from_panel(self._alm_current_tab_index)
            self._capture_alm_page_search()

        page_search = str(getattr(self, "_alm_page_search_keyword", "")).strip()
        created_dates_by_tab = {
            self._alm_status_tab_key(tab_index): {
                "start": self._alm_created_dates_for_tab(tab_index)[0],
                "end": self._alm_created_dates_for_tab(tab_index)[1],
            }
            for tab_index in ALM_DATA_TABS
        }
        shared_start, shared_end = self._alm_created_dates_for_tab(ALM_TAB_WORK_ITEMS)
        save_alm_filter_state(
            members=self._alm_filter_panel.selected_member_records(),
            panel_visible=self._alm_filter_panel.isVisible(),
            skip_request_without_members=self._alm_filter_panel.skip_request_without_members(),
            statuses_by_tab={
                STATUS_TAB_WORK_ITEMS: self._alm_statuses_for_tab(ALM_TAB_WORK_ITEMS),
                STATUS_TAB_DEFECTS: self._alm_statuses_for_tab(ALM_TAB_DEFECTS),
                STATUS_TAB_TEST_PLANS: self._alm_statuses_for_tab(ALM_TAB_TEST_PLAN),
                STATUS_TAB_TEST_CASES: self._alm_statuses_for_tab(ALM_TAB_TEST_CASE),
            },
            created_start=shared_start,
            created_end=shared_end,
            created_dates_by_tab=created_dates_by_tab,
            page_search=page_search,
        )
    def _alm_should_skip_list_network_fetch(self) -> bool:
        panel = self._alm_filter_panel
        if panel is None:
            return False
        if not panel.skip_request_without_members():
            return False
        return not panel.selected_member_records()

    def _on_alm_toolbar_search_committed(self, text: str) -> None:
        self._submit_alm_page_search(text)

    def _on_alm_skip_request_without_members_changed(self, _enabled: bool) -> None:
        self._persist_alm_filter_state(immediate=True)
        if self._alm_should_skip_list_network_fetch():
            self._init_alm_perf_helpers()
            for tab_index in ALM_DATA_TABS:
                self._mark_alm_tab_fetch_stale(tab_index)
            self._invalidate_alm_db_load_cache()
            self._alm_filter_refresh_debounce.schedule()

    def _on_alm_filters_changed(self, change_kind: str = "scope") -> None:
        if self._alm_filter_panel is None:
            return

        if self._alm_current_tab_index in ALM_DATA_TABS:
            self._capture_alm_statuses_from_panel(self._alm_current_tab_index)
            if change_kind in {"date", "reset"}:
                self._capture_alm_created_dates_from_panel(self._alm_current_tab_index)

        self._persist_alm_filter_state()
        self._init_alm_perf_helpers()
        self._alm_pending_filter_change_kind = change_kind or "scope"

        if change_kind in {"scope", "date", "reset"}:
            self._schedule_alm_member_cards_refresh(immediate=True)
            for tab_index in ALM_DATA_TABS:
                self._mark_alm_tab_fetch_stale(tab_index)
            self._invalidate_alm_db_load_cache()
        elif change_kind == "status":
            self._mark_alm_tab_fetch_stale(self._alm_current_tab_index)
            self._invalidate_alm_db_load_cache(self._alm_current_tab_index)
        else:
            for tab_index in ALM_DATA_TABS:
                self._mark_alm_tab_fetch_stale(tab_index)
            self._invalidate_alm_db_load_cache()

        self._alm_filter_refresh_debounce.schedule()
    def _member_match_tokens(self, members: list[dict[str, str]]) -> list[str]:
        tokens: list[str] = []
        for record in members:
            name = str(record.get("name", "")).strip()
            key = str(record.get("key", "")).strip()
            uuid = str(record.get("uuid", "")).strip()
            if name:
                tokens.append(name)
            if name and key:
                tokens.append(f"{name}({key})")
            if key:
                tokens.append(key)
            if uuid:
                tokens.append(uuid)
        return tokens
    def _assign_matches_members(self, assign_name: str, members: list[str]) -> bool:
        if not members:
            return True
        display_name = member_display_name(assign_name)
        normalized_assign = str(assign_name or "").strip()
        for member in members:
            token = str(member or "").strip()
            if not token:
                continue
            if token == display_name or token == normalized_assign:
                return True
            if token in normalized_assign or normalized_assign.startswith(token):
                return True
        return False
    def _set_alm_task_rows(self, rows: list[AlmTaskRow], *, tab_index: int | None = None) -> None:
        tab_index = self._alm_current_tab_index if tab_index is None else tab_index
        self._set_alm_rows_for_tab(tab_index, rows)
        self._alm_seen_row_keys[tab_index] = {
            self._alm_task_row_identity(row)
            for row in self._alm_rows_for_tab(tab_index)
            if self._alm_task_row_identity(row)
        }
        self._defer_or_apply_alm_table(tab_index)
        if self._should_sync_member_cards_on_tab_update(tab_index):
            self._sync_alm_left_member_cards()
    def _alm_task_row_identity(self, row: AlmTaskRow | tuple[str, ...]) -> str:
        if len(row) >= 12:
            uuid = str(row[11] or "").strip()
            if uuid:
                return f"uuid:{uuid}"
        if len(row) >= 4:
            return "|".join(str(value or "").strip() for value in (row[2], row[3], row[6] if len(row) > 6 else ""))
        return ""
    def _selected_member_uuids(self) -> list[str]:
        if self._alm_filter_panel is None:
            return []

        uuids: list[str] = []
        seen: set[str] = set()
        for record in self._alm_filter_panel.selected_member_records():
            uuid = str(record.get("uuid", "")).strip()
            if not uuid or uuid in seen:
                continue
            seen.add(uuid)
            if record.get(MEMBER_KIND_KEY) == MEMBER_KIND_USER_GROUP:
                uuids.append(f"$*userGroup:{uuid}")
            else:
                uuids.append(uuid)
        return uuids
    def _build_alm_task_request_payload(
        self,
        *,
        page_after: str = "",
        tab_index: int | None = None,
    ) -> dict:
        tab_index = self._alm_current_tab_index if tab_index is None else tab_index
        statuses = self._alm_statuses_for_tab(tab_index)
        created_start, created_end = self._alm_created_dates_for_tab(tab_index)
        search_keyword = self._alm_page_search_query_for_tab(tab_index)
        if tab_index == ALM_TAB_DEFECTS:
            builder = build_alm_defect_request_body
            return builder(
                self._selected_member_uuids(),
                status_categories=statuses,
                create_time_start=created_start,
                create_time_end=created_end,
                page_after=page_after,
                search_keyword=search_keyword,
            )
        if tab_index == ALM_TAB_TEST_PLAN:
            return build_alm_test_plan_request_body(
                self._selected_member_uuids(),
                status_categories=statuses,
                create_time_start="",
                create_time_end="",
                page_after=page_after,
                search_keyword=search_keyword,
            )
        if tab_index == ALM_TAB_TEST_CASE:
            return build_alm_test_case_request_body(
                self._selected_member_uuids(),
                status_categories=statuses,
                create_time_start=created_start,
                create_time_end=created_end,
                page_after=page_after,
                library_uuids=self._alm_test_case_library_uuids_for_request(),
                search_keyword=search_keyword,
            )
        return build_alm_task_request_body(
            self._selected_member_uuids(),
            status_categories=statuses,
            create_time_start=created_start,
            create_time_end=created_end,
            page_after=page_after,
            search_keyword=search_keyword,
        )
    def _alm_query_key_for_payload(self, payload: dict) -> str:
        try:
            return json.dumps(payload, ensure_ascii=False, sort_keys=True)
        except TypeError:
            return repr(payload)
