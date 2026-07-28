from __future__ import annotations

from components.alm.main_window_alm.mixin_imports import *  # noqa: F403


class AlmResultMixin:
    """ALM mixin: result"""
    def _extract_alm_task_rows(self, result: dict) -> list[AlmTaskRow]:
        rows: list[AlmTaskRow] = []
        for task in collect_alm_response_tasks(result):
            row = alm_task_dict_to_row(task)
            if row is not None:
                rows.append(row)
        return rows
    def _extract_alm_tasks(self, result: dict) -> list[dict]:
        return collect_alm_response_tasks(result)
    def _extract_alm_api_total_count(self, result: dict) -> int | None:
        """从 ALM 列表接口响应的 pageInfo.totalCount 解析总数（工作项/缺陷结构相同）。"""
        return extract_alm_response_total_count(result)
    def _extract_page_info_total_count(self, page_info) -> int | None:
        if not isinstance(page_info, dict):
            return None
        total_count = page_info.get("totalCount")
        if isinstance(total_count, bool):
            return None
        if isinstance(total_count, int):
            return total_count
        if isinstance(total_count, float) and total_count.is_integer():
            return int(total_count)
        if isinstance(total_count, str):
            normalized = total_count.strip()
            if normalized.isdigit():
                return int(normalized)
        return None
    def _extract_alm_page_info(self, result: dict) -> dict:
        return extract_alm_response_page_info(result)
    def _page_info_has_next(self, page_info: dict) -> bool | None:
        value = page_info.get("hasNextPage")
        if isinstance(value, bool):
            return value
        if isinstance(value, str):
            normalized = value.strip().lower()
            if normalized in {"true", "1", "yes"}:
                return True
            if normalized in {"false", "0", "no"}:
                return False
        return None
    def _update_alm_pagination_from_result(
        self,
        result: dict,
        *,
        tab_index: int,
        page_after: str = "",
    ) -> None:
        page_info = self._extract_alm_page_info(result)
        end_cursor = str(page_info.get("endCursor", "")).strip() if page_info else ""
        has_next = self._page_info_has_next(page_info) if page_info else None
        pagination = self._alm_pagination(tab_index)
        pagination["next_page_cursor"] = end_cursor
        pagination["has_next_page"] = bool(
            end_cursor
            and end_cursor != str(page_after or "").strip()
            and (has_next is not False)
        )
    def _apply_alm_task_result(
        self,
        result: dict,
        *,
        from_cache: bool = False,
        append: bool = False,
        page_after: str = "",
        query_key: str = "",
        tab_index: int | None = None,
    ) -> None:
        tab_index = self._alm_current_tab_index if tab_index is None else tab_index
        pagination = self._alm_pagination(tab_index)
        if query_key and query_key != pagination["active_query_key"]:
            global_logger.info("[ALM] ignore stale task result query_key mismatch tab=%s", tab_index)
            if append:
                pagination["next_page_loading"] = False
            return

        if tab_index == ALM_TAB_DEFECTS:
            api_rows = self._extract_alm_task_rows(result)
            total_count = self._extract_alm_api_total_count(result)
            self._update_alm_pagination_from_result(result, tab_index=tab_index, page_after=page_after)
            if append:
                pagination["next_page_loading"] = False
            if total_count is not None:
                self._update_alm_defects_tab_count(total_count)
            self._store_alm_api_defect_rows(api_rows, append=append)
            if not self._alm_defect_list_uses_database() and not getattr(
                self, "_alm_full_sync_running", False
            ):
                self._apply_defect_list_display(
                    apply_table=self._is_alm_tab_active(ALM_TAB_DEFECTS),
                )

            def _finish_defect_apply() -> None:
                if getattr(self, "_alm_full_sync_running", False):
                    if tab_index == getattr(self, "_alm_full_sync_tab_index", None):
                        self._on_alm_full_sync_page_saved(tab_index)
                    return
                if self._alm_defect_list_uses_database():
                    if self._is_alm_tab_active(ALM_TAB_DEFECTS):
                        self._refresh_defect_table_from_database(apply_table=True)
                if total_count is None:
                    displayed_rows = (
                        self._alm_all_defect_rows
                        if self._alm_defect_list_uses_database()
                        else self._alm_api_defect_rows
                    )
                    self._update_alm_defects_tab_count(len(displayed_rows))
                global_logger.info(
                    "[ALM] tab=%s api_rows=%s displayed=%s total_count=%s from_cache=%s append=%s "
                    "source=%s has_next=%s next_cursor=%s",
                    ALM_TAB_LABELS[tab_index],
                    len(api_rows),
                    len(self._alm_all_defect_rows),
                    total_count,
                    from_cache,
                    append,
                    "db" if self._alm_defect_list_uses_database() else "api",
                    pagination["has_next_page"],
                    "present" if pagination["next_page_cursor"] else "",
                )

            if not from_cache:
                self._persist_alm_defect_snapshots(result, on_complete=_finish_defect_apply)
            else:
                _finish_defect_apply()
            return

        if tab_index == ALM_TAB_TEST_PLAN:
            api_rows = self._extract_alm_test_plan_rows(result)
            total_count = self._extract_alm_api_total_count(result)
            self._update_alm_pagination_from_result(result, tab_index=tab_index, page_after=page_after)
            if append:
                pagination["next_page_loading"] = False
            added_count = self._store_alm_api_test_plan_rows(api_rows, append=append)
            if not self._alm_test_plan_list_uses_database() and not getattr(
                self, "_alm_full_sync_running", False
            ):
                self._apply_test_plan_list_display(
                    apply_table=self._is_alm_tab_active(ALM_TAB_TEST_PLAN),
                )

            def _finish_test_plan_apply() -> None:
                if getattr(self, "_alm_full_sync_running", False):
                    if tab_index == getattr(self, "_alm_full_sync_tab_index", None):
                        self._on_alm_full_sync_page_saved(tab_index)
                    return
                if self._alm_test_plan_list_uses_database():
                    if self._is_alm_tab_active(ALM_TAB_TEST_PLAN):
                        self._refresh_test_plan_table_from_database(apply_table=True)
                else:
                    self._sync_alm_test_plans_tab_badge()
                self._maybe_flush_deferred_test_plan_cascade(source="list-result")
                global_logger.info(
                    "[ALM] tab=%s api_rows=%s displayed=%s added_count=%s total_count=%s "
                    "from_cache=%s append=%s source=%s has_next=%s next_cursor=%s",
                    ALM_TAB_LABELS[tab_index],
                    len(api_rows),
                    len(self._alm_all_test_plan_rows),
                    added_count,
                    total_count,
                    from_cache,
                    append,
                    "db" if self._alm_test_plan_list_uses_database() else "api",
                    pagination["has_next_page"],
                    "present" if pagination["next_page_cursor"] else "",
                )

            if not from_cache:
                self._persist_alm_test_plan_snapshots(result, on_complete=_finish_test_plan_apply)
            else:
                _finish_test_plan_apply()
            return

        if tab_index == ALM_TAB_TEST_CASE:
            api_rows = self._extract_alm_test_case_rows(result)
            total_count = self._extract_alm_api_total_count(result)
            self._update_alm_test_case_libraries_from_result(result)
            self._update_alm_pagination_from_result(result, tab_index=tab_index, page_after=page_after)
            if append:
                pagination["next_page_loading"] = False
            if total_count is not None:
                self._update_alm_test_cases_tab_count(total_count)
            added_count = self._store_alm_api_test_case_rows(api_rows, append=append)
            if not self._alm_test_case_list_uses_database() and not getattr(
                self, "_alm_full_sync_running", False
            ):
                self._apply_test_case_list_display(
                    apply_table=self._is_alm_tab_active(ALM_TAB_TEST_CASE),
                )
            if total_count is None:
                self._update_alm_test_cases_tab_count(len(self._alm_all_test_case_rows))

            def _finish_test_case_apply() -> None:
                if getattr(self, "_alm_full_sync_running", False):
                    if tab_index == getattr(self, "_alm_full_sync_tab_index", None):
                        self._on_alm_full_sync_page_saved(tab_index)
                    return
                if self._alm_test_case_list_uses_database():
                    if self._is_alm_tab_active(ALM_TAB_TEST_CASE):
                        self._refresh_test_case_table_from_database(apply_table=True)
                if total_count is None:
                    displayed_rows = (
                        self._alm_all_test_case_rows
                        if self._alm_test_case_list_uses_database()
                        else self._alm_api_test_case_rows
                    )
                    self._update_alm_test_cases_tab_count(len(displayed_rows))
                global_logger.info(
                    "[ALM] tab=%s api_rows=%s displayed=%s added_count=%s total_count=%s "
                    "from_cache=%s append=%s source=%s has_next=%s next_cursor=%s",
                    ALM_TAB_LABELS[tab_index],
                    len(api_rows),
                    len(self._alm_all_test_case_rows),
                    added_count,
                    total_count,
                    from_cache,
                    append,
                    "db" if self._alm_test_case_list_uses_database() else "api",
                    pagination["has_next_page"],
                    "present" if pagination["next_page_cursor"] else "",
                )

            if not from_cache:
                self._persist_alm_test_case_snapshots(result, on_complete=_finish_test_case_apply)
            else:
                _finish_test_case_apply()
            return

        if tab_index != ALM_TAB_WORK_ITEMS:
            global_logger.warning("[ALM] ignore task result for unsupported tab=%s", tab_index)
            if append:
                pagination["next_page_loading"] = False
            return

        task_rows = self._extract_alm_task_rows(result)
        self._index_work_item_task_keys_from_result(result)
        total_count = self._extract_alm_api_total_count(result)
        self._update_alm_pagination_from_result(result, tab_index=tab_index, page_after=page_after)
        if append:
            pagination["next_page_loading"] = False
        if total_count is not None:
            self._update_alm_work_items_tab_count(total_count)
        added_count = self._store_alm_api_task_rows(task_rows, append=append)
        if not self._alm_work_item_list_uses_database() and not getattr(
            self, "_alm_full_sync_running", False
        ):
            self._apply_work_item_list_display(
                apply_table=self._is_alm_tab_active(ALM_TAB_WORK_ITEMS),
            )

        def _finish_work_item_apply() -> None:
            if getattr(self, "_alm_full_sync_running", False):
                if tab_index == getattr(self, "_alm_full_sync_tab_index", None):
                    self._on_alm_full_sync_page_saved(tab_index)
                return
            if self._alm_work_item_list_uses_database():
                if self._is_alm_tab_active(ALM_TAB_WORK_ITEMS):
                    self._refresh_work_item_table_from_database(apply_table=True)
            if total_count is None:
                displayed_rows = (
                    self._alm_all_task_rows
                    if self._alm_work_item_list_uses_database()
                    else self._alm_api_task_rows
                )
                self._update_alm_work_items_tab_count(len(displayed_rows))
            global_logger.info(
                "[ALM] tab=%s api_rows=%s displayed=%s added_count=%s total_count=%s from_cache=%s "
                "append=%s source=%s has_next=%s next_cursor=%s",
                ALM_TAB_LABELS[tab_index] if 0 <= tab_index < len(ALM_TAB_LABELS) else tab_index,
                len(task_rows),
                len(self._alm_all_task_rows),
                added_count,
                total_count,
                from_cache,
                append,
                "db" if self._alm_work_item_list_uses_database() else "api",
                pagination["has_next_page"],
                "present" if pagination["next_page_cursor"] else "",
            )

        if not from_cache:
            self._persist_alm_work_item_snapshots(result, on_complete=_finish_work_item_apply)
        else:
            _finish_work_item_apply()
        return
