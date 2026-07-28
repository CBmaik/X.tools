from __future__ import annotations

from components.alm.main_window_alm.mixin_imports import *  # noqa: F403


class AlmMembersMixin:
    """ALM mixin: members"""

    def _should_sync_member_cards_on_tab_update(self, tab_index: int) -> bool:
        """分批/全量刷新时：非活动 Tab 不重复刷成员卡片，批次结束统一同步。"""
        if getattr(self, "_alm_refresh_batch_running", False):
            return tab_index == ALM_TAB_WORK_ITEMS
        if getattr(self, "_alm_full_sync_running", False):
            return tab_index == ALM_TAB_WORK_ITEMS
        return tab_index == ALM_TAB_WORK_ITEMS or self._is_alm_tab_active(tab_index)

    def _member_card_title(self, record: dict[str, str]) -> str:
        return member_display_name(self._member_card_tooltip(record))
    def _member_card_tooltip(self, record: dict[str, str]) -> str:
        return member_search_display_text(
            format_member_search_row(
                str(record.get("name", "")),
                str(record.get("key", "")),
                str(record.get("uuid", "")),
            )
        )
    def _member_record_from_assign_name(self, assign_name: str) -> dict[str, str] | None:
        text = member_search_display_text(str(assign_name or "").strip())
        if not text:
            return None
        key_match = re.match(r"^(.+?)\((\d+)\)$", text)
        if key_match:
            record = {
                "name": key_match.group(1).strip(),
                "key": key_match.group(2).strip(),
                "uuid": "",
            }
        else:
            record = {"name": member_display_name(text), "key": "", "uuid": ""}
        return normalize_member_record(record)
    def _merge_member_card_record(
        self,
        merged: dict[str, dict[str, Any]],
        alias_index: dict[str, str],
        record: dict[str, str],
        *,
        task_count: int | None = None,
        defect_count: int | None = None,
        test_case_count: int | None = None,
        test_plan_exec_count: int | None = None,
    ) -> None:
        canonical_id = None
        for merge_key in member_card_merge_keys(record):
            if merge_key in alias_index:
                canonical_id = alias_index[merge_key]
                break

        if canonical_id is None:
            canonical_id = member_record_identity(record)
            merged[canonical_id] = {
                **record,
                "task_count": 0,
                "defect_count": 0,
                "test_case_count": 0,
                "test_plan_exec_count": 0,
            }

        entry = merged[canonical_id]
        for field in ("name", "key", "uuid", "kind"):
            if not str(entry.get(field, "")).strip() and str(record.get(field, "")).strip():
                entry[field] = record[field]

        if task_count is not None:
            entry["task_count"] = task_count
        if defect_count is not None:
            entry["defect_count"] = defect_count
        if test_case_count is not None:
            entry["test_case_count"] = test_case_count
        if test_plan_exec_count is not None:
            entry["test_plan_exec_count"] = test_plan_exec_count

        for merge_key in member_card_merge_keys(entry):
            alias_index[merge_key] = canonical_id

    def _member_records_from_filter_selection(self) -> list[dict[str, str]]:
        """成员筛选栏当前选中的成员（保持筛选顺序）；用户组展开为组内成员。"""
        panel = getattr(self, "_alm_filter_panel", None)
        if panel is None:
            return []

        records: list[dict[str, str]] = []
        seen: set[str] = set()
        for item in panel.selected_member_records():
            record = normalize_member_record(item)
            if record is None:
                continue
            if record.get(MEMBER_KIND_KEY) == MEMBER_KIND_USER_GROUP:
                group_uuid = str(record.get("uuid", "")).strip()
                member_uuids = panel.member_uuids_for_user_group(group_uuid)
                if not member_uuids:
                    continue
                from components.alm.http.alm_task_db_load import lookup_member_records_by_uuids

                for member in lookup_member_records_by_uuids(member_uuids):
                    identity = member_record_identity(member)
                    if identity in seen:
                        continue
                    seen.add(identity)
                    records.append(member)
                continue
            identity = member_record_identity(record)
            if identity in seen:
                continue
            seen.add(identity)
            records.append(record)
        return records

    def _canonical_member_card_id(
        self,
        record: dict[str, str],
        alias_index: dict[str, str],
    ) -> str:
        for merge_key in member_card_merge_keys(record):
            if merge_key in alias_index:
                return alias_index[merge_key]
        return member_record_identity(record)

    def _merged_member_records_for_cards(self) -> list[dict[str, Any]]:
        """左侧卡片名单与成员筛选一致；无任务/缺陷/用例数据也展示卡片。"""
        self._init_alm_perf_helpers()
        filter_members = self._member_records_from_filter_selection()
        if not filter_members:
            return []

        task_counts_db = self._task_count_by_member_from_db()
        defect_counts_db = self._defect_count_by_member_from_db()
        test_case_counts_db = self._test_case_count_by_member_from_db()
        test_plan_exec_counts_db = self._test_plan_executor_count_by_member_from_db()
        assign_index = self._work_item_assignee_index_from_db()
        merged: dict[str, dict[str, Any]] = {}
        alias_index: dict[str, str] = {}

        for record in filter_members:
            record = self._enrich_member_record_from_work_item_db(record, assign_index)
            self._merge_member_card_record(
                merged,
                alias_index,
                record,
                task_count=self._work_item_task_count_for_member_from_db(
                    record,
                    task_counts_db,
                ),
                defect_count=self._defect_count_for_member_from_db(
                    record,
                    defect_counts_db,
                ),
                test_case_count=self._test_case_task_count_for_member_from_db(
                    record,
                    test_case_counts_db,
                ),
                test_plan_exec_count=self._test_plan_executor_count_for_member_from_db(
                    record,
                    test_plan_exec_counts_db,
                ),
            )

        ordered: list[dict[str, Any]] = []
        placed: set[str] = set()
        for record in filter_members:
            canonical_id = self._canonical_member_card_id(record, alias_index)
            if canonical_id in placed:
                continue
            entry = merged.get(canonical_id)
            if entry is None:
                continue
            placed.add(canonical_id)
            ordered.append(entry)
        return ordered
    def _member_records_for_cards(self) -> list[dict[str, Any]]:
        return self._merged_member_records_for_cards()
    def _member_card_subtitle(self, record: dict[str, Any]) -> str:
        items = member_card_metric_items(record)
        if not items:
            return "暂无数据"
        return " · ".join(f"{count} {label}" for count, label in items)
    def _member_card_focus_tokens(self, record: dict[str, str]) -> set[str]:
        tokens = {member_record_identity(record)}
        tokens.update(member_card_merge_keys(record))
        return tokens
    def _member_card_is_focused(self, record: dict[str, str]) -> bool:
        if not self._alm_focused_member_identity:
            return False
        return self._alm_focused_member_identity in self._member_card_focus_tokens(record)
    def _row_matches_focused_member(self, row: AlmTaskRow, *, tab_index: int) -> bool:
        if not self._alm_focused_member_record:
            return True
        if tab_index == ALM_TAB_DEFECTS:
            member_name = str(row[1] if len(row) > 1 else "").strip()
        else:
            member_name = str(row[0] or "").strip()
        return self._assign_matches_members(
            member_name,
            self._member_match_tokens([self._alm_focused_member_record]),
        )
    def _clear_alm_member_focus(self) -> None:
        self._alm_focused_member_identity = None
        self._alm_focused_member_record = None
        self._update_alm_member_focus_controls()
        self._invalidate_alm_db_load_cache()
        self._sync_alm_left_member_cards()
        self._apply_alm_active_tab_list_display(apply_table=True)
        self._hide_alm_quadrant_view()
    def _apply_alm_active_tab_list_display(self, *, apply_table: bool = True) -> None:
        if self._alm_current_tab_index == ALM_TAB_WORK_ITEMS:
            self._apply_work_item_list_display(apply_table=apply_table)
        elif self._alm_current_tab_index == ALM_TAB_DEFECTS:
            self._apply_defect_list_display(apply_table=apply_table)
        elif self._alm_current_tab_index == ALM_TAB_TEST_PLAN:
            self._apply_test_plan_list_display(apply_table=apply_table)
        elif self._alm_current_tab_index == ALM_TAB_TEST_CASE:
            self._apply_test_case_list_display(apply_table=apply_table)
        elif self._alm_current_tab_index in ALM_DATA_TABS:
            self._apply_alm_table_filters(tab_index=self._alm_current_tab_index)
    def _on_alm_member_card_clicked(self, record: dict[str, str]) -> None:
        focus_tokens = self._member_card_focus_tokens(record)
        if self._alm_focused_member_identity in focus_tokens:
            self._alm_focused_member_identity = None
            self._alm_focused_member_record = None
            self._update_alm_member_focus_controls()
            self._invalidate_alm_db_load_cache()
            self._sync_alm_left_member_cards()
            self._apply_alm_active_tab_list_display(apply_table=True)
            self._hide_alm_quadrant_view()
        else:
            self._alm_focused_member_record = dict(record)
            self._alm_focused_member_identity = member_record_identity(record)
            self._update_alm_member_focus_controls()
            self._sync_alm_left_member_cards()
            member_name = self._member_card_title(record)
            rows_by_tab = self._quadrant_rows_for_member()
            self._show_alm_quadrant_view(member_name, rows_by_tab)
            self._async_refresh_quadrant_view(member_name)
    def _update_alm_member_focus_controls(self) -> None:
        if self._alm_show_all_members_btn is None:
            return
        has_members = bool(self._member_records_for_cards())
        self._alm_show_all_members_btn.setVisible(has_members)
        self._alm_show_all_members_btn.setEnabled(self._alm_focused_member_identity is not None)
        self._alm_show_all_members_btn.setProperty(
            "active",
            "false" if self._alm_focused_member_identity else "true",
        )
        self._alm_show_all_members_btn.style().unpolish(self._alm_show_all_members_btn)
        self._alm_show_all_members_btn.style().polish(self._alm_show_all_members_btn)

    def _quadrant_rows_for_member(self) -> dict[int, list]:
        """收集四象限视图所需的各 Tab 行数据（优先从数据库加载）。"""
        if self._alm_focused_member_record:
            try:
                db_rows = self._quadrant_rows_for_member_from_db()
                has_db_data = any(len(rows) > 0 for rows in db_rows.values())
                if has_db_data:
                    return db_rows
            except Exception as exc:
                global_logger.warning("[ALM] quadrant db load failed: %s", exc)

        result: dict[int, list] = {}
        tab_row_attrs = {
            ALM_TAB_WORK_ITEMS: "_alm_api_task_rows",
            ALM_TAB_DEFECTS: "_alm_api_defect_rows",
            ALM_TAB_TEST_PLAN: "_alm_api_test_plan_rows",
            ALM_TAB_TEST_CASE: "_alm_api_test_case_rows",
        }
        all_row_attrs = {
            ALM_TAB_WORK_ITEMS: "_alm_all_task_rows",
            ALM_TAB_DEFECTS: "_alm_all_defect_rows",
            ALM_TAB_TEST_PLAN: "_alm_all_test_plan_rows",
            ALM_TAB_TEST_CASE: "_alm_all_test_case_rows",
        }
        for tab_idx in ALM_DATA_TABS:
            api_rows = getattr(self, tab_row_attrs.get(tab_idx, ""), None)
            source = list(api_rows) if api_rows else list(getattr(self, all_row_attrs.get(tab_idx, ""), []) or [])
            filtered = [r for r in source if self._row_matches_focused_member(r, tab_index=tab_idx)]
            result[tab_idx] = filtered
        return result

    def _quadrant_filter_kwargs_map(self) -> dict[int, dict[str, Any]]:
        """Build per-tab DB filter kwargs scoped to the focused member."""
        focused_uuids, focused_names = self._focused_member_assign_scope_for_db()
        filter_kwargs_map: dict[int, dict[str, Any]] = {}
        for tab_idx in ALM_DATA_TABS:
            if tab_idx == ALM_TAB_WORK_ITEMS:
                kwargs = self._work_item_tab_db_filter_kwargs()
                kwargs["assign_uuids"] = focused_uuids
                kwargs["assign_names"] = focused_names
                filter_kwargs_map[tab_idx] = kwargs
            elif tab_idx == ALM_TAB_DEFECTS:
                kwargs = self._defect_tab_db_filter_kwargs()
                kwargs["owner_uuids"] = focused_uuids
                kwargs["owner_names"] = focused_names
                filter_kwargs_map[tab_idx] = kwargs
            elif tab_idx == ALM_TAB_TEST_PLAN:
                kwargs = self._test_plan_tab_db_filter_kwargs()
                kwargs["owner_uuids"] = focused_uuids
                kwargs["owner_names"] = focused_names
                kwargs["assign_uuids"] = focused_uuids
                kwargs["assign_names"] = focused_names
                filter_kwargs_map[tab_idx] = kwargs
            elif tab_idx == ALM_TAB_TEST_CASE:
                kwargs = self._test_case_tab_db_filter_kwargs()
                kwargs["assign_uuids"] = focused_uuids
                kwargs["assign_names"] = focused_names
                filter_kwargs_map[tab_idx] = kwargs
        return filter_kwargs_map

    def _quadrant_rows_for_member_from_db(self) -> dict[int, list]:
        """同步从本地库加载当前聚焦成员的四象限行数据。"""
        from components.alm.http.alm_task_db_load import (
            load_alm_defect_table_rows,
            load_alm_work_item_table_rows,
        )
        from components.alm.http.alm_test_case_db import load_alm_test_case_table_rows
        from components.alm.http.alm_test_plan_case_step_db import (
            enrich_test_plan_list_rows_with_step_stats,
        )
        from components.alm.http.alm_test_plan_db import load_alm_test_plan_table_rows

        filter_kwargs_map = self._quadrant_filter_kwargs_map()
        result: dict[int, list] = {}
        for tab_idx in ALM_DATA_TABS:
            kwargs = filter_kwargs_map.get(tab_idx, {})
            if tab_idx == ALM_TAB_WORK_ITEMS:
                result[tab_idx] = list(load_alm_work_item_table_rows(**kwargs))
            elif tab_idx == ALM_TAB_DEFECTS:
                result[tab_idx] = list(load_alm_defect_table_rows(**kwargs))
            elif tab_idx == ALM_TAB_TEST_PLAN:
                result[tab_idx] = list(
                    enrich_test_plan_list_rows_with_step_stats(
                        load_alm_test_plan_table_rows(**kwargs)
                    )
                )
            elif tab_idx == ALM_TAB_TEST_CASE:
                result[tab_idx] = list(load_alm_test_case_table_rows(**kwargs))
            else:
                result[tab_idx] = []
        return result

    def _async_refresh_quadrant_view(self, member_name: str) -> None:
        """异步刷新四象限视图数据。"""
        from components.alm.http.alm_db_async_loader import AlmDbAsyncLoader

        async_loader = AlmDbAsyncLoader(parent=self)
        async_loader.all_tabs_loaded.connect(
            lambda results: self._on_quadrant_async_loaded(member_name, results)
        )
        async_loader.load_all_tabs_data(list(ALM_DATA_TABS), self._quadrant_filter_kwargs_map())

    def _on_quadrant_async_loaded(self, member_name: str, results: dict[int, list]) -> None:
        """四象限数据异步加载完成回调。"""
        if not self._alm_focused_member_identity:
            return

        has_data = any(len(rows) > 0 for rows in results.values())
        if not has_data:
            return

        self._alm_quadrant_view.refresh_data(member_name, results)
        self._alm_quadrant_view.apply_theme()

    def _validate_alm_member_focus(self, members: list[dict[str, str]]) -> None:
        if not self._alm_focused_member_record:
            return
        focused_tokens = self._member_card_focus_tokens(self._alm_focused_member_record)
        for record in members:
            if focused_tokens & self._member_card_focus_tokens(record):
                return
        self._alm_focused_member_identity = None
        self._alm_focused_member_record = None
    def _build_alm_member_card(self, record: dict[str, Any]) -> AlmMemberCard | None:
        title = self._member_card_title(record)
        if not title:
            return None

        card = AlmMemberCard()
        card.clicked.connect(
            lambda _checked=False, value=record: self._on_alm_member_card_clicked(value)
        )
        card.set_member(title, record, focused=self._member_card_is_focused(record))
        return card

    def _apply_alm_member_card_appearance(
        self,
        card: AlmMemberCard,
        record: dict[str, Any],
    ) -> None:
        title = self._member_card_title(record)
        focused = self._member_card_is_focused(record)
        card.set_member(title, record, focused=focused)
        card.setToolTip("")
    def _update_alm_member_cards_in_place(self, members: list[dict[str, Any]]) -> None:
        if self._alm_left_cards_layout is None:
            return

        host = getattr(self, "_alm_left_cards_host", None)
        if host is not None:
            host.setUpdatesEnabled(False)
        try:
            for record in members:
                identity = member_record_identity(record)
                card = self._alm_member_card_by_identity.get(identity)
                if card is None:
                    continue
                self._apply_alm_member_card_appearance(card, record)
        finally:
            if host is not None:
                host.setUpdatesEnabled(True)
    def _rebuild_alm_left_member_cards(self, members: list[dict[str, Any]]) -> None:
        if self._alm_left_cards_layout is None:
            return

        host = getattr(self, "_alm_left_cards_host", None)
        if host is not None:
            host.setUpdatesEnabled(False)
        try:
            while self._alm_left_cards_layout.count():
                item = self._alm_left_cards_layout.takeAt(0)
                widget = item.widget()
                if widget is not None:
                    widget.deleteLater()
            self._alm_member_card_by_identity.clear()

            if not members:
                self._alm_focused_member_identity = None
                self._alm_focused_member_record = None
                self._update_alm_member_focus_controls()
                from components.alm.ui.alm_member_card import member_card_empty_stylesheet
                from utils.file_card_styles import FILE_CARD_HEIGHT_PX
                from utils.left_container.layout_constants import LEFT_MARGIN_H

                empty_host = QWidget()
                empty_host.setObjectName("AlmMemberCardEmptyHost")
                empty_outer = QVBoxLayout(empty_host)
                empty_outer.setContentsMargins(LEFT_MARGIN_H, 0, LEFT_MARGIN_H, 0)
                empty_outer.setSpacing(0)
                empty_card = QFrame(empty_host)
                empty_card.setObjectName("AlmMemberCardEmpty")
                empty_card.setAutoFillBackground(False)
                empty_card.setFixedHeight(FILE_CARD_HEIGHT_PX)
                empty_card.setStyleSheet(member_card_empty_stylesheet())
                empty_layout = QVBoxLayout(empty_card)
                empty_layout.setContentsMargins(10, 14, 10, 14)
                empty_label = QLabel("暂无列表成员")
                empty_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
                empty_layout.addWidget(empty_label)
                empty_outer.addWidget(empty_card)
                self._alm_left_cards_layout.addWidget(empty_host)
                self._alm_left_cards_layout.addStretch(1)
                return

            for record in members:
                card = self._build_alm_member_card(record)
                if card is None:
                    continue
                identity = member_record_identity(record)
                self._alm_member_card_by_identity[identity] = card
                self._alm_left_cards_layout.addWidget(card)

            self._alm_left_cards_layout.addStretch(1)
        finally:
            if host is not None:
                host.setUpdatesEnabled(True)
    def _sync_alm_left_member_cards(self) -> None:
        if self._alm_left_cards_layout is None:
            return

        self._init_alm_perf_helpers()
        members = self._member_records_for_cards()
        detail_signature = self._member_cards_detail_signature(members)
        if detail_signature == self._alm_member_cards_signature:
            self._validate_alm_member_focus(members)
            self._update_alm_member_focus_controls()
            if self._alm_members_count_label is not None:
                self._alm_members_count_label.setText(str(len(members)))
            return

        roster_signature = self._member_cards_roster_signature(members)
        can_update_in_place = (
            roster_signature == self._alm_member_cards_roster_signature
            and bool(self._alm_member_card_by_identity)
            and bool(members)
        )

        self._validate_alm_member_focus(members)
        self._update_alm_member_focus_controls()
        if self._alm_members_count_label is not None:
            self._alm_members_count_label.setText(str(len(members)))

        if can_update_in_place:
            self._update_alm_member_cards_in_place(members)
        else:
            self._rebuild_alm_left_member_cards(members)

        self._alm_member_cards_signature = detail_signature
        self._alm_member_cards_roster_signature = roster_signature
        self._persist_member_cards_disk_cache(members)
