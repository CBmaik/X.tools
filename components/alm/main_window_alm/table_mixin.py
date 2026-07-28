from __future__ import annotations

from components.alm.main_window_alm.mixin_imports import *  # noqa: F403

from components.alm.ui.searchable_filter_combo import fuzzy_match_option

_ALM_API_SEARCH_TABS = frozenset(
    {ALM_TAB_WORK_ITEMS, ALM_TAB_DEFECTS, ALM_TAB_TEST_PLAN, ALM_TAB_TEST_CASE}
)


class AlmTableMixin:
    """ALM mixin: table"""

    _ALM_COLUMN_WIDTH_SAMPLE_ROW_LIMIT = 60
    _ALM_CONNECTION_PROBE_STALE_SEC = 90
    _ALM_FULL_SYNC_PAGE_GAP_MS = 120
    _ALM_FULL_SYNC_UI_DEBOUNCE_MS = 450

    _ALM_DEFAULT_WIDTH_BOUNDS: dict[str, tuple[int, int]] = {
        COLUMN_KEY_PRIMARY: (180, 360),
        COLUMN_KEY_NUMBER: (72, 110),
        COLUMN_KEY_PROJECT: (150, 300),
        COLUMN_KEY_RDM_PROJECT: (96, 160),
        COLUMN_KEY_SPRINT: (110, 220),
        COLUMN_KEY_PRIORITY: (72, 72),
        COLUMN_KEY_STATUS: (78, 78),
        COLUMN_KEY_DEFECT_SOFTWARE_TYPE: (96, 160),
        COLUMN_KEY_DEFECT_LEVEL: (72, 96),
        COLUMN_KEY_DEFECT_QUALITY: (72, 96),
        COLUMN_KEY_DEFECT_PENDING_REGRESSION_TIME: (128, 150),
        COLUMN_KEY_DEFECT_REGRESSION_FAIL_STAY_COUNT: (96, 140),
        COLUMN_KEY_CREATED: (128, 150),
        COLUMN_KEY_CREATOR: (104, 170),
        COLUMN_KEY_ASSIGNEE: (104, 170),
        COLUMN_KEY_MANHOUR: (110, 200),
        COLUMN_KEY_DEADLINE: (128, 150),
    }

    def _alm_table_for_tab(self, tab_index: int | None = None) -> AlmTaskTableView | None:
        index = self._alm_current_tab_index if tab_index is None else tab_index
        if index == ALM_TAB_DEFECTS:
            return self.alm_defect_table
        if index == ALM_TAB_TEST_PLAN:
            return self.alm_test_plan_table
        if index == ALM_TAB_TEST_CASE:
            return self.alm_test_case_table
        return self.alm_result_table
    def _alm_pagination(self, tab_index: int) -> dict[str, bool | str]:
        return self._alm_pagination_by_tab.setdefault(tab_index, empty_alm_pagination_state())
    def _alm_rows_for_tab(self, tab_index: int | None = None) -> list[AlmTaskRow]:
        index = self._alm_current_tab_index if tab_index is None else tab_index
        if index == ALM_TAB_DEFECTS:
            return self._alm_all_defect_rows
        if index == ALM_TAB_TEST_PLAN:
            return self._alm_all_test_plan_rows
        if index == ALM_TAB_TEST_CASE:
            return self._alm_all_test_case_rows
        return self._alm_all_task_rows
    def _set_alm_rows_for_tab(self, tab_index: int, rows: list[AlmTaskRow]) -> bool:
        """写入 Tab 行缓存；若内容未变则跳过并返回 False。"""
        existing = self._alm_rows_for_tab(tab_index)
        if existing is rows or (len(existing) == len(rows) and existing == rows):
            return False
        self._invalidate_alm_table_render_signature(tab_index)
        if tab_index != self._alm_current_tab_index:
            self._mark_alm_tab_table_dirty(tab_index)
        stored: list[AlmTaskRow]
        if isinstance(rows, list):
            stored = rows if rows is not existing else list(rows)
        else:
            stored = list(rows)
        if tab_index == ALM_TAB_DEFECTS:
            self._alm_all_defect_rows = stored
            return True
        if tab_index == ALM_TAB_TEST_PLAN:
            from components.alm.http.alm_test_plan_db import sort_test_plan_rows_by_create_time

            stored = sort_test_plan_rows_by_create_time(stored)
            self._alm_all_test_plan_rows = stored
            return True
        if tab_index == ALM_TAB_TEST_CASE:
            self._alm_all_test_case_rows = stored
            return True
        self._alm_all_task_rows = stored
        return True

    def _assign_alm_seen_row_keys(self, tab_index: int, rows: list[AlmTaskRow]) -> None:
        self._alm_seen_row_keys[tab_index] = {
            self._alm_task_row_identity(row)
            for row in rows
            if self._alm_task_row_identity(row)
        }
    def _bounded_table_column_width(
        self,
        table: AlmTaskTableView,
        view_column: int,
        minimum: int,
        maximum: int,
    ) -> int:
        if table is None:
            return minimum
        header_text = ""
        if 0 <= view_column < len(table.task_model.headers()):
            header_text = table.task_model.headers()[view_column]
        metrics = table.fontMetrics()
        width = metrics.horizontalAdvance(header_text) + 28
        row_count = table.rowCount()
        logical = table.task_model.logical_column(view_column)
        if row_count <= 0:
            return max(minimum, min(maximum, width))

        limit = self._ALM_COLUMN_WIDTH_SAMPLE_ROW_LIMIT
        if row_count <= limit:
            sample_rows = range(row_count)
        else:
            step = max(1, row_count // limit)
            sample_rows = range(0, row_count, step)

        for row in sample_rows:
            text = table.cell_text_for_width(row, view_column).strip()
            if logical in {6, 7}:
                text = member_display_name(text)
            if text:
                width = max(width, metrics.horizontalAdvance(text) + 34)
        return max(minimum, min(maximum, width))

    def _clamp_alm_widths_by_key(
        self,
        table: AlmTaskTableView,
        widths_by_key: dict[str, int],
    ) -> dict[str, int]:
        clamped: dict[str, int] = {}
        for key, width in widths_by_key.items():
            if not isinstance(width, int) or width <= 0:
                continue
            bounds = self._ALM_DEFAULT_WIDTH_BOUNDS.get(key, (100, 200))
            if bounds[0] == bounds[1]:
                clamped[key] = bounds[0]
            else:
                clamped[key] = max(bounds[0], min(bounds[1], width))
        return clamped

    def _flexible_alm_table_columns(self, table: AlmTaskTableView) -> list[tuple[int, float]]:
        flexible: list[tuple[int, float]] = []
        for view_col in range(table.columnCount()):
            key = table.task_model.column_key_at(view_col) or ""
            if key == COLUMN_KEY_PRIMARY:
                flexible.append((view_col, 0.48))
            elif key == COLUMN_KEY_PROJECT:
                flexible.append((view_col, 0.34))
            elif key == COLUMN_KEY_SPRINT:
                flexible.append((view_col, 0.18))
        return flexible

    def _fill_alm_table_viewport_spare_width(self, table: AlmTaskTableView) -> None:
        if table.columnCount() == 0:
            return
        header = table.horizontalHeader()
        widths = [header.sectionSize(view_col) for view_col in range(table.columnCount())]
        spare_width = max(0, table.viewport().width() - 2) - sum(widths)
        if spare_width <= 0:
            return
        flexible = self._flexible_alm_table_columns(table)
        if not flexible:
            widths[-1] += spare_width
        else:
            weight_sum = sum(weight for _, weight in flexible)
            for view_col, weight in flexible:
                widths[view_col] += int(spare_width * (weight / weight_sum))
        self._set_alm_table_column_widths(table, widths, persist=False)

    def _apply_alm_table_column_widths(self, table: AlmTaskTableView | None = None) -> None:
        if table is None:
            table = getattr(self, "_alm_column_width_target_table", None)
            self._alm_column_width_target_table = None
        table = table or self._alm_table_for_tab()
        if table is None or table.columnCount() == 0:
            return

        header = table.horizontalHeader()
        header.setSectionResizeMode(QHeaderView.ResizeMode.Interactive)

        layout = load_alm_table_column_layout(table.table_key)
        widths_by_key = self._clamp_alm_widths_by_key(
            table,
            layout.get("widths_by_key") or {},
        )
        if widths_by_key:
            table.apply_saved_column_widths(widths_by_key)
            saved_count = sum(
                1
                for view_col in range(table.columnCount())
                if (table.task_model.column_key_at(view_col) or "") in widths_by_key
                and widths_by_key.get(table.task_model.column_key_at(view_col) or "", 0) > 0
            )
            if saved_count == table.columnCount():
                self._fill_alm_table_viewport_spare_width(table)
                return

        widths: list[int] = []
        flexible: list[tuple[int, float]] = []
        for view_col in range(table.columnCount()):
            key = table.task_model.column_key_at(view_col) or ""
            bounds = self._ALM_DEFAULT_WIDTH_BOUNDS.get(key, (100, 200))
            if bounds[0] == bounds[1]:
                width = bounds[0]
            else:
                width = self._bounded_table_column_width(table, view_col, bounds[0], bounds[1])
                if key in {COLUMN_KEY_PRIMARY, COLUMN_KEY_PROJECT, COLUMN_KEY_SPRINT}:
                    weight = 0.48 if key == COLUMN_KEY_PRIMARY else 0.34 if key == COLUMN_KEY_PROJECT else 0.18
                    flexible.append((view_col, weight))
            widths.append(width)

        viewport_width = max(0, table.viewport().width() - 2)
        spare_width = viewport_width - sum(widths)
        if spare_width > 0 and flexible:
            weight_sum = sum(weight for _, weight in flexible)
            for view_col, weight in flexible:
                widths[view_col] += int(spare_width * (weight / weight_sum))

        self._set_alm_table_column_widths(table, widths, persist=True)
    def _install_alm_table_column_width_persistence(self, table: AlmTaskTableView | None) -> None:
        if table is None or table.property("alm_column_widths_hooked"):
            return
        table.setProperty("alm_column_widths_hooked", True)
        table.horizontalHeader().sectionResized.connect(self._on_alm_table_section_resized)
        if not self._alm_table_column_widths_header_hooked:
            self._alm_table_column_widths_header_hooked = True
        layout = load_alm_table_column_layout(table.table_key)
        widths_by_key = self._clamp_alm_widths_by_key(
            table,
            layout.get("widths_by_key") or {},
        )
        if widths_by_key:
            widths = []
            for view_col in range(table.columnCount()):
                key = table.task_model.column_key_at(view_col)
                width = widths_by_key.get(key or "", 0)
                widths.append(max(40, int(width)) if width else 100)
            if len(widths) == table.columnCount():
                self._set_alm_table_column_widths(table, widths)
    def _install_alm_table_pagination_trigger(self, table: AlmTaskTableView | None, tab_index: int) -> None:
        if table is None:
            return
        if tab_index == ALM_TAB_DEFECTS:
            if self._alm_defect_table_scroll_hooked:
                return
            table.verticalScrollBar().valueChanged.connect(
                lambda value, tab=tab_index: self._on_alm_table_scroll_value_changed(value, tab)
            )
            self._alm_defect_table_scroll_hooked = True
            return
        if tab_index == ALM_TAB_TEST_PLAN:
            if self._alm_test_plan_table_scroll_hooked:
                return
            table.verticalScrollBar().valueChanged.connect(
                lambda value, tab=tab_index: self._on_alm_table_scroll_value_changed(value, tab)
            )
            self._alm_test_plan_table_scroll_hooked = True
            return
        if tab_index == ALM_TAB_TEST_CASE:
            if self._alm_test_case_table_scroll_hooked:
                return
            table.verticalScrollBar().valueChanged.connect(
                lambda value, tab=tab_index: self._on_alm_table_scroll_value_changed(value, tab)
            )
            self._alm_test_case_table_scroll_hooked = True
            return
        if self._alm_table_scroll_hooked:
            return
        table.verticalScrollBar().valueChanged.connect(
            lambda value, tab=tab_index: self._on_alm_table_scroll_value_changed(value, tab)
        )
        self._alm_table_scroll_hooked = True
    def _on_alm_table_scroll_value_changed(self, value: int, tab_index: int | None = None) -> None:
        table = self._alm_table_for_tab(tab_index)
        if table is None:
            return
        scrollbar = table.verticalScrollBar()
        maximum = scrollbar.maximum()
        if maximum <= 0 or value < maximum:
            return
        self._init_alm_perf_helpers()
        self._alm_next_page_tab_pending = tab_index
        self._alm_next_page_debounce.schedule()
    def _run_debounced_alm_next_page_request(self) -> None:
        tab_index = self._alm_next_page_tab_pending
        self._alm_next_page_tab_pending = None
        if tab_index is None:
            return
        self._start_alm_next_page_request(tab_index)
    def _start_alm_next_page_request(self, tab_index: int | None = None) -> None:
        tab_index = self._alm_current_tab_index if tab_index is None else tab_index
        if tab_index != self._alm_current_tab_index:
            return
        pagination = self._alm_pagination(tab_index)
        if (
            not pagination["has_next_page"]
            or pagination["next_page_loading"]
            or not pagination["next_page_cursor"]
        ):
            return
        self._start_alm_request(
            force_refresh=True,
            page_after=str(pagination["next_page_cursor"]),
            append=True,
            tab_index=tab_index,
        )
    def _on_alm_table_section_resized(self, _logical_index: int, _old_size: int, _new_size: int) -> None:
        if self._alm_table_column_widths_restoring:
            return
        table = self._alm_table_for_tab()
        if table is None:
            return
        self._init_alm_perf_helpers()
        self._alm_persist_column_widths_debounce.schedule()
    def _set_alm_table_column_widths(
        self,
        table: AlmTaskTableView,
        widths: list[int],
        *,
        persist: bool = False,
    ) -> None:
        if table is None or table.columnCount() == 0:
            return
        header = table.horizontalHeader()
        expected_count = table.columnCount()
        if len(widths) != expected_count:
            return

        self._alm_table_column_widths_restoring = True
        try:
            for column, width in enumerate(widths):
                header.resizeSection(column, max(40, int(width)))
        finally:
            self._alm_table_column_widths_restoring = False

        if persist:
            self._persist_alm_table_column_widths(table)
    def _persist_alm_table_column_widths(self, table: AlmTaskTableView | None = None) -> None:
        table = table or self._alm_table_for_tab()
        if table is None:
            return
        table.persist_column_widths()

    def _is_alm_workspace_page_active(self) -> bool:
        if hasattr(self, "is_alm_active"):
            return bool(self.is_alm_active())
        stack = getattr(self, "right_stack", None)
        if stack is None:
            return True
        return stack.currentIndex() == APP_PAGE_ALM

    def _is_alm_tab_active(self, tab_index: int) -> bool:
        return (
            self._is_alm_workspace_page_active()
            and tab_index == self._alm_current_tab_index
        )

    def _alm_page_search_query_for_tab(self, tab_index: int) -> str:
        del tab_index
        return str(getattr(self, "_alm_page_search_keyword", "")).strip()

    def _alm_task_row_search_blob(self, row: AlmTaskRow) -> str:
        parts: list[str] = []
        for value in row:
            text = str(value or "").strip()
            if text:
                parts.append(text)
        return " ".join(parts)

    def _alm_uses_client_page_search(self, tab_index: int) -> bool:
        if not self._alm_page_search_query_for_tab(tab_index):
            return False
        if tab_index in _ALM_API_SEARCH_TABS and not self._alm_list_uses_database(tab_index):
            return False
        return True

    def _row_matches_page_search(self, row: AlmTaskRow, *, tab_index: int) -> bool:
        return fuzzy_match_option(
            self._alm_task_row_search_blob(row),
            self._alm_page_search_query_for_tab(tab_index),
        )

    def _alm_rows_after_page_search(
        self,
        rows: list[AlmTaskRow],
        *,
        tab_index: int,
    ) -> list[AlmTaskRow]:
        if not self._alm_uses_client_page_search(tab_index):
            return rows
        return [
            row
            for row in rows
            if self._row_matches_page_search(row, tab_index=tab_index)
        ]

    def _mark_alm_tab_table_dirty(self, tab_index: int) -> None:
        self._init_alm_perf_helpers()
        self._alm_tab_table_dirty[tab_index] = True

    def _clear_alm_tab_table_dirty(self, tab_index: int) -> None:
        self._init_alm_perf_helpers()
        self._alm_tab_table_dirty[tab_index] = False

    def _defer_or_apply_alm_table(self, tab_index: int) -> None:
        """仅活动 Tab 立即渲染 QTableView；其它 Tab 只更新内存并标记待渲染。"""
        if self._is_alm_tab_active(tab_index):
            self._apply_alm_table_filters(tab_index=tab_index)
            self._clear_alm_tab_table_dirty(tab_index)
        else:
            self._mark_alm_tab_table_dirty(tab_index)

    def _flush_deferred_alm_tab_table(self, tab_index: int) -> None:
        """切换 Tab 时渲染该 Tab 已缓存但未刷新的表格数据。"""
        self._init_alm_perf_helpers()
        if not self._alm_tab_table_dirty.get(tab_index):
            return
        self._apply_alm_table_filters(tab_index=tab_index)
        self._clear_alm_tab_table_dirty(tab_index)

    def _apply_alm_table_filters(self, *, tab_index: int | None = None) -> None:
        tab_index = self._alm_current_tab_index if tab_index is None else tab_index
        table = self._alm_table_for_tab(tab_index)
        if table is None:
            return

        rows = self._alm_rows_after_panel_filters(tab_index=tab_index)
        if self._alm_focused_member_record:
            rows = [row for row in rows if self._row_matches_focused_member(row, tab_index=tab_index)]
        rows = self._alm_rows_after_page_search(rows, tab_index=tab_index)

        self._init_alm_perf_helpers()
        render_signature = self._alm_filtered_rows_signature(rows, tab_index=tab_index)
        if self._alm_table_render_signature.get(tab_index) == render_signature:
            table.task_model.set_primary_column_count(len(rows))
            return
        self._alm_table_render_signature[tab_index] = render_signature

        scrollbar = table.verticalScrollBar()
        scroll_value = scrollbar.value()
        table.setUpdatesEnabled(False)
        try:
            table.replace_rows(rows)
        finally:
            table.setUpdatesEnabled(True)
        if scroll_value > 0:
            scrollbar.setValue(min(scroll_value, scrollbar.maximum()))
        self._schedule_apply_alm_table_column_widths(table)
        if tab_index == ALM_TAB_TEST_PLAN:
            self._sync_alm_test_plans_tab_badge(rows)
    def _append_alm_table_rows(
        self,
        rows: list[AlmTaskRow],
        *,
        tab_index: int | None = None,
    ) -> None:
        tab_index = self._alm_current_tab_index if tab_index is None else tab_index
        table = self._alm_table_for_tab(tab_index)
        if table is None or not rows:
            return

        if self._alm_focused_member_record:
            rows = [row for row in rows if self._row_matches_focused_member(row, tab_index=tab_index)]
        rows = self._alm_rows_after_page_search(rows, tab_index=tab_index)
        if not rows:
            return

        table.setUpdatesEnabled(False)
        try:
            table.append_rows(rows)
            self._invalidate_alm_table_render_signature(tab_index)
        finally:
            table.setUpdatesEnabled(True)
        # 分页追加不改变列宽分布，跳过 O(n) 列宽采样
