from __future__ import annotations

from typing import Any, Callable

from components.alm.main_window_alm.mixin_imports import *  # noqa: F403


class AlmDataMixin:
    """ALM mixin: data"""
    def _alm_rows_after_panel_filters(self, *, tab_index: int | None = None) -> list[AlmTaskRow]:
        # Status/member filters are applied by the ALM request payload. Reapplying
        # them locally breaks user-group filters because group chips do not match
        # concrete assignee names in returned task rows.
        if tab_index is None:
            tab_index = self._alm_current_tab_index
        return self._alm_rows_for_tab(tab_index)
    def _work_item_rows_for_member_cards(self) -> list[AlmTaskRow]:
        """工作项 Tab 卡片名单：按接口缓存中的负责人决定展示人员。"""
        if self._alm_api_task_rows:
            return list(self._alm_api_task_rows)
        return self._alm_rows_after_panel_filters(tab_index=ALM_TAB_WORK_ITEMS)
    def _test_case_rows_for_member_cards(self) -> list[AlmTaskRow]:
        if self._alm_api_test_case_rows:
            return list(self._alm_api_test_case_rows)
        return self._alm_rows_after_panel_filters(tab_index=ALM_TAB_TEST_CASE)
    def _alm_test_case_library_uuids_for_request(self) -> list[str]:
        cached = getattr(self, "_alm_test_case_library_uuids", None)
        if cached:
            return [str(value).strip() for value in cached if str(value).strip()]
        return list(ALM_DEFAULT_TEST_CASE_LIBRARY_UUIDS)
    def _update_alm_test_case_libraries_from_result(self, result: dict) -> None:
        library_uuids = extract_alm_test_case_library_uuids(result)
        if library_uuids:
            self._alm_test_case_library_uuids = list(library_uuids)
    def _alm_list_uses_database(self, tab_index: int | None = None) -> bool:
        """工作项/缺陷列表：选中左侧成员卡片时读库，全部成员时走接口。"""
        return self._alm_focused_member_record is not None
    def _alm_defect_list_uses_database(self) -> bool:
        return self._alm_list_uses_database(ALM_TAB_DEFECTS)
    def _alm_work_item_list_uses_database(self) -> bool:
        return self._alm_list_uses_database(ALM_TAB_WORK_ITEMS)
    def _alm_test_case_list_uses_database(self) -> bool:
        return self._alm_list_uses_database(ALM_TAB_TEST_CASE)
    def _alm_test_plan_list_uses_database(self) -> bool:
        return self._alm_list_uses_database(ALM_TAB_TEST_PLAN)
    def _defect_panel_owner_scope_for_db(self) -> tuple[list[str], list[str]]:
        """筛选面板成员（仅具体 uuid，不含左侧卡片聚焦）。"""
        concrete_uuids = [
            value
            for value in self._selected_member_uuids()
            if value and not str(value).startswith("$")
        ]
        if concrete_uuids:
            return concrete_uuids, []
        return [], []
    def _focused_member_owner_scope_for_db(self) -> tuple[list[str], list[str]]:
        if not self._alm_focused_member_record:
            return [], []
        uuid = str(self._alm_focused_member_record.get("uuid", "")).strip()
        if uuid:
            return [uuid], []
        display = self._member_card_tooltip(self._alm_focused_member_record)
        if display:
            return [], [display]
        return [], []
    def _defect_owner_scope_for_db(self) -> tuple[list[str], list[str]]:
        focused_uuids, focused_names = self._focused_member_owner_scope_for_db()
        if focused_uuids or focused_names:
            return focused_uuids, focused_names

        panel_uuids, panel_names = self._defect_panel_owner_scope_for_db()
        if panel_uuids or panel_names:
            return panel_uuids, panel_names

        selected = self._selected_member_uuids()
        if not selected:
            return [], []

        owner_names: list[str] = []
        seen: set[str] = set()
        source_rows = self._alm_api_defect_rows or self._alm_all_defect_rows
        for row in source_rows:
            owner_name = str(row[1] if len(row) > 1 else "").strip()
            if owner_name and owner_name not in seen:
                seen.add(owner_name)
                owner_names.append(owner_name)
        return [], owner_names
    def _defect_tab_db_filter_kwargs(self, *, for_member_cards: bool = False) -> dict[str, Any]:
        """缺陷库查询：卡片统计与单成员表格读库；for_member_cards 时不套用卡片聚焦。"""
        created_start, created_end = self._alm_created_dates_for_tab(ALM_TAB_DEFECTS)
        if self._alm_filter_panel is not None and self._alm_current_tab_index == ALM_TAB_DEFECTS:
            self._alm_statuses_by_tab[ALM_TAB_DEFECTS] = (
                self._alm_filter_panel.selected_status_categories()
            )

        if for_member_cards:
            # 卡片数量按「每人」从库聚合，不受筛选面板成员/用户组范围限制（名单仍由接口工作项决定）
            owner_uuids, owner_names = [], []
        else:
            owner_uuids, owner_names = self._defect_owner_scope_for_db()
        kwargs: dict[str, Any] = {
            "status_categories": self._alm_statuses_for_tab(ALM_TAB_DEFECTS),
            "create_time_start": created_start,
            "create_time_end": created_end,
        }
        if owner_uuids:
            kwargs["owner_uuids"] = owner_uuids
        if owner_names:
            kwargs["owner_names"] = owner_names
        keyword = self._alm_page_search_query_for_tab(ALM_TAB_DEFECTS)
        if keyword:
            kwargs["keyword"] = keyword
        return kwargs
    def _work_item_panel_assign_scope_for_db(self) -> tuple[list[str], list[str]]:
        concrete_uuids = [
            value
            for value in self._selected_member_uuids()
            if value and not str(value).startswith("$")
        ]
        if concrete_uuids:
            return concrete_uuids, []
        return [], []
    def _focused_member_assign_scope_for_db(self) -> tuple[list[str], list[str]]:
        return self._focused_member_owner_scope_for_db()
    def _work_item_assign_scope_for_db(self) -> tuple[list[str], list[str]]:
        focused_uuids, focused_names = self._focused_member_assign_scope_for_db()
        if focused_uuids or focused_names:
            return focused_uuids, focused_names

        panel_uuids, panel_names = self._work_item_panel_assign_scope_for_db()
        if panel_uuids or panel_names:
            return panel_uuids, panel_names

        selected = self._selected_member_uuids()
        if not selected:
            return [], []

        assign_names: list[str] = []
        seen: set[str] = set()
        source_rows = self._alm_api_task_rows or self._alm_all_task_rows
        for row in source_rows:
            assign_name = str(row[0] if len(row) > 0 else "").strip()
            if assign_name and assign_name not in seen:
                seen.add(assign_name)
                assign_names.append(assign_name)
        return [], assign_names
    def _work_item_tab_db_filter_kwargs(self, *, for_member_cards: bool = False) -> dict[str, Any]:
        created_start, created_end = self._alm_created_dates_for_tab(ALM_TAB_WORK_ITEMS)
        if self._alm_filter_panel is not None and self._alm_current_tab_index == ALM_TAB_WORK_ITEMS:
            self._alm_statuses_by_tab[ALM_TAB_WORK_ITEMS] = (
                self._alm_filter_panel.selected_status_categories()
            )

        if for_member_cards:
            # 卡片数量按「每人」从库聚合，不受筛选面板成员/用户组范围限制（名单仍由接口工作项决定）
            assign_uuids, assign_names = [], []
        else:
            assign_uuids, assign_names = self._work_item_assign_scope_for_db()
        kwargs: dict[str, Any] = {
            "status_categories": self._alm_statuses_for_tab(ALM_TAB_WORK_ITEMS),
            "create_time_start": created_start,
            "create_time_end": created_end,
        }
        if assign_uuids:
            kwargs["assign_uuids"] = assign_uuids
        if assign_names:
            kwargs["assign_names"] = assign_names
        keyword = self._alm_page_search_query_for_tab(ALM_TAB_WORK_ITEMS)
        if keyword:
            kwargs["keyword"] = keyword
        return kwargs
    def _work_item_member_counts_signature(self) -> tuple:
        kwargs = self._work_item_tab_db_filter_kwargs(for_member_cards=True)
        return tuple(sorted((str(key), repr(value)) for key, value in kwargs.items()))
    def _defect_member_cards_signature(self) -> tuple:
        kwargs = self._defect_tab_db_filter_kwargs(for_member_cards=True)
        return tuple(sorted((str(key), repr(value)) for key, value in kwargs.items()))
    def _test_case_member_counts_signature(self) -> tuple:
        kwargs = self._test_case_tab_db_filter_kwargs(for_member_cards=True)
        return tuple(sorted((str(key), repr(value)) for key, value in kwargs.items()))

    def _test_plan_executor_member_counts_signature(self) -> tuple:
        kwargs = self._test_plan_executor_member_cards_kwargs()
        return tuple(sorted((str(key), repr(value)) for key, value in kwargs.items()))

    def _test_plan_executor_member_cards_kwargs(self) -> dict[str, Any]:
        executed_start, executed_end = self._alm_created_dates_for_tab(ALM_TAB_TEST_PLAN)
        if self._alm_filter_panel is not None and self._alm_current_tab_index == ALM_TAB_TEST_PLAN:
            self._alm_statuses_by_tab[ALM_TAB_TEST_PLAN] = (
                self._alm_filter_panel.selected_status_categories()
            )
        executor_uuids: list[str] = []
        executor_name_set: set[str] = set()
        if hasattr(self, "_member_records_from_filter_selection"):
            for record in self._member_records_from_filter_selection():
                uuid = str(record.get("uuid", "")).strip()
                if uuid and not uuid.startswith("$"):
                    executor_uuids.append(uuid)
                name = str(record.get("name", "")).strip()
                if not name:
                    continue
                executor_name_set.add(name)
                display = member_display_name(name)
                if display:
                    executor_name_set.add(display)
        executor_names = list(executor_name_set)
        return {
            "status_categories": self._alm_statuses_for_tab(ALM_TAB_TEST_PLAN),
            "executed_time_start": executed_start,
            "executed_time_end": executed_end,
            "executor_uuids": executor_uuids,
            "executor_names": executor_names,
        }

    def _member_cards_count_cache_signature(self) -> tuple:
        """成员卡片数量聚合签名（用于内存/磁盘缓存）。"""
        return (
            self._work_item_member_counts_signature(),
            self._defect_member_cards_signature(),
            self._test_case_member_counts_signature(),
            self._test_plan_executor_member_counts_signature(),
        )

    def _build_member_count_lookup(
        self,
        records: list[dict[str, Any]],
        *,
        count_key: str,
    ) -> dict[str, int]:
        counts: dict[str, int] = {}
        for record in records:
            total = int(record.get(count_key, 0) or 0)
            if total <= 0 and count_key not in record:
                continue
            identity = member_record_identity(record)
            counts[identity] = max(counts.get(identity, 0), total)
            for merge_key in member_card_merge_keys(record):
                counts[merge_key] = max(counts.get(merge_key, 0), total)
        return counts

    def _apply_member_cards_disk_cache(self, members: list[dict[str, Any]]) -> None:
        self._init_alm_perf_helpers()
        self._alm_disk_member_cards_snapshot = list(members)
        self._alm_member_task_counts_sig = self._work_item_member_counts_signature()
        self._alm_member_task_counts_cache = self._build_member_count_lookup(
            members,
            count_key="task_count",
        )
        self._alm_member_defect_counts_sig = self._defect_member_cards_signature()
        self._alm_member_defect_counts_cache = self._build_member_count_lookup(
            members,
            count_key="defect_count",
        )
        self._alm_member_test_case_counts_sig = self._test_case_member_counts_signature()
        self._alm_member_test_case_counts_cache = self._build_member_count_lookup(
            members,
            count_key="test_case_count",
        )
        self._alm_member_test_plan_exec_counts_sig = self._test_plan_executor_member_counts_signature()
        self._alm_member_test_plan_exec_counts_cache = self._build_member_count_lookup(
            members,
            count_key="test_plan_exec_count",
        )
        self._alm_work_item_member_records_cache = [
            {
                "name": str(record.get("name", "")).strip(),
                "key": str(record.get("key", "")).strip(),
                "uuid": str(record.get("uuid", "")).strip(),
                "kind": str(record.get("kind", "")).strip(),
                "task_count": int(record.get("task_count", 0) or 0),
            }
            for record in members
            if str(record.get("name", "")).strip()
        ]

    def _hydrate_member_cards_from_disk_cache_if_valid(self) -> bool:
        if getattr(self, "_alm_member_cards_disk_hydrate_attempted", False):
            return getattr(self, "_alm_disk_member_cards_snapshot", None) is not None
        self._init_alm_perf_helpers()
        self._alm_member_cards_disk_hydrate_attempted = True
        from components.alm.http.alm_member_cards_cache_store import load_alm_member_cards_disk_cache

        members = load_alm_member_cards_disk_cache(self._member_cards_count_cache_signature())
        if members is None:
            return False
        self._apply_member_cards_disk_cache(members)
        return True

    def _persist_member_cards_disk_cache(self, members: list[dict[str, Any]]) -> None:
        if not members:
            return
        from components.alm.http.alm_member_cards_cache_store import save_alm_member_cards_disk_cache

        save_alm_member_cards_disk_cache(
            members,
            filter_signature=self._member_cards_count_cache_signature(),
        )

    def _invalidate_alm_member_count_caches(self) -> None:
        self._init_alm_perf_helpers()
        self._alm_member_task_counts_cache = None
        self._alm_member_task_counts_sig = None
        self._alm_member_defect_counts_cache = None
        self._alm_member_defect_counts_sig = None
        self._alm_member_defect_cards_cache = None
        self._alm_member_defect_cards_sig = None
        self._alm_member_test_case_counts_cache = None
        self._alm_member_test_case_counts_sig = None
        self._alm_member_test_plan_exec_counts_cache = None
        self._alm_member_test_plan_exec_counts_sig = None
        self._alm_work_item_member_records_cache = None
        self._alm_disk_member_cards_snapshot = None
        self._alm_member_cards_disk_hydrate_attempted = False
        self._alm_member_card_bundle_sig = None
        self._alm_member_cards_signature = None

    def _schedule_alm_member_cards_refresh(self, *, immediate: bool = False) -> None:
        """本地库数据变更后刷新左侧成员卡片计数（合并短时多次落库）。"""
        self._async_schedule_alm_member_cards_refresh(immediate=immediate)

    def _flush_alm_member_cards_refresh(self) -> None:
        self._async_flush_alm_member_cards_refresh()
    def _populate_member_count_caches_from_records(
        self,
        *,
        work_records: list[dict[str, Any]],
        defect_records: list[dict[str, Any]],
        test_case_records: list[dict[str, Any]],
        test_plan_exec_records: list[dict[str, Any]] | None = None,
    ) -> None:
        self._alm_work_item_member_records_cache = list(work_records)
        task_counts: dict[str, int] = {}
        for record in work_records:
            task_count = int(record.get("task_count", 0) or 0)
            task_counts[member_record_identity(record)] = task_count
            for merge_key in member_card_merge_keys(record):
                task_counts[merge_key] = max(task_counts.get(merge_key, 0), task_count)
        self._alm_member_task_counts_sig = self._work_item_member_counts_signature()
        self._alm_member_task_counts_cache = task_counts

        defect_counts: dict[str, int] = {}
        for record in defect_records:
            defect_count = int(record.get("defect_count", 0) or 0)
            defect_counts[member_record_identity(record)] = defect_count
            for merge_key in member_card_merge_keys(record):
                defect_counts[merge_key] = max(defect_counts.get(merge_key, 0), defect_count)
        self._alm_member_defect_counts_sig = self._defect_member_cards_signature()
        self._alm_member_defect_counts_cache = defect_counts

        test_case_counts: dict[str, int] = {}
        for record in test_case_records:
            case_count = int(record.get("test_case_count", 0) or 0)
            test_case_counts[member_record_identity(record)] = case_count
            for merge_key in member_card_merge_keys(record):
                test_case_counts[merge_key] = max(test_case_counts.get(merge_key, 0), case_count)
        self._alm_member_test_case_counts_sig = self._test_case_member_counts_signature()
        self._alm_member_test_case_counts_cache = test_case_counts

        exec_counts: dict[str, int] = {}
        for record in test_plan_exec_records or []:
            exec_count = int(record.get("test_plan_exec_count", 0) or 0)
            exec_counts[member_record_identity(record)] = exec_count
            for merge_key in member_card_merge_keys(record):
                exec_counts[merge_key] = max(exec_counts.get(merge_key, 0), exec_count)
        self._alm_member_test_plan_exec_counts_sig = self._test_plan_executor_member_counts_signature()
        self._alm_member_test_plan_exec_counts_cache = exec_counts
        self._alm_member_card_bundle_sig = self._member_cards_count_cache_signature()

    def _ensure_member_card_db_counts_loaded(self) -> None:
        self._init_alm_perf_helpers()
        bundle_sig = self._member_cards_count_cache_signature()
        if (
            self._alm_member_card_bundle_sig == bundle_sig
            and self._alm_member_task_counts_cache is not None
            and self._alm_member_defect_counts_cache is not None
            and self._alm_member_test_case_counts_cache is not None
            and self._alm_member_test_plan_exec_counts_cache is not None
        ):
            return
        from components.alm.http.alm_test_plan_case_db import load_test_plan_executor_member_cards

        work_records, defect_records, test_case_records = load_member_card_count_bundle(
            work_kwargs=self._work_item_tab_db_filter_kwargs(for_member_cards=True),
            defect_kwargs=self._defect_tab_db_filter_kwargs(for_member_cards=True),
            test_case_kwargs=self._test_case_tab_db_filter_kwargs(for_member_cards=True),
        )
        test_plan_exec_records = load_test_plan_executor_member_cards(
            **self._test_plan_executor_member_cards_kwargs(),
        )
        self._populate_member_count_caches_from_records(
            work_records=work_records,
            defect_records=defect_records,
            test_case_records=test_case_records,
            test_plan_exec_records=test_plan_exec_records,
        )

    def _task_count_by_member_from_db(self) -> dict[str, int]:
        self._ensure_member_card_db_counts_loaded()
        return dict(self._alm_member_task_counts_cache or {})
    def _work_item_task_count_for_member_from_db(
        self,
        record: dict[str, str],
        db_counts: dict[str, int],
    ) -> int:
        return self._member_count_from_db_lookup(record, db_counts)
    def _defect_count_by_member_from_db(self) -> dict[str, int]:
        self._ensure_member_card_db_counts_loaded()
        return dict(self._alm_member_defect_counts_cache or {})
    def _defect_count_for_member_from_db(
        self,
        record: dict[str, str],
        db_counts: dict[str, int],
    ) -> int:
        return self._member_count_from_db_lookup(record, db_counts)
    def _member_count_from_db_lookup(
        self,
        record: dict[str, str],
        db_counts: dict[str, int],
    ) -> int:
        for merge_key in member_card_merge_keys(record):
            if merge_key in db_counts:
                return db_counts[merge_key]
        return db_counts.get(member_record_identity(record), 0)

    def _enrich_member_record_from_work_item_db(
        self,
        record: dict[str, str],
        assign_index: dict[str, dict[str, str]],
    ) -> dict[str, str]:
        if str(record.get("uuid", "")).strip():
            return record
        for merge_key in member_card_merge_keys(record):
            matched = assign_index.get(merge_key)
            if matched is None:
                continue
            uuid = str(matched.get("uuid", "")).strip()
            if uuid:
                enriched = dict(record)
                enriched["uuid"] = uuid
                return normalize_member_record(enriched) or record
        return record

    def _work_item_assignee_index_from_db(self) -> dict[str, dict[str, str]]:
        index: dict[str, dict[str, str]] = {}
        cached_records = getattr(self, "_alm_work_item_member_records_cache", None)
        if cached_records is None:
            self._task_count_by_member_from_db()
            cached_records = getattr(self, "_alm_work_item_member_records_cache", None) or []
        for record in cached_records:
            for merge_key in member_card_merge_keys(record):
                index.setdefault(merge_key, record)
        return index

    def _test_case_count_by_member_from_db(self) -> dict[str, int]:
        self._ensure_member_card_db_counts_loaded()
        return dict(self._alm_member_test_case_counts_cache or {})
    def _test_case_task_count_for_member_from_db(
        self,
        record: dict[str, str],
        db_counts: dict[str, int],
    ) -> int:
        return self._member_count_from_db_lookup(record, db_counts)

    def _test_plan_executor_count_by_member_from_db(self) -> dict[str, int]:
        self._ensure_member_card_db_counts_loaded()
        return dict(self._alm_member_test_plan_exec_counts_cache or {})

    def _test_plan_executor_count_for_member_from_db(
        self,
        record: dict[str, str],
        db_counts: dict[str, int],
    ) -> int:
        return self._member_count_from_db_lookup(record, db_counts)
    def _refresh_work_item_table_from_database(self, *, apply_table: bool | None = None) -> None:
        if apply_table is None:
            apply_table = self._is_alm_tab_active(ALM_TAB_WORK_ITEMS)

        self._enqueue_alm_db_table_load(
            ALM_TAB_WORK_ITEMS,
            self._work_item_tab_db_filter_kwargs(),
            apply_table=apply_table,
        )
    def _apply_work_item_list_display(self, *, apply_table: bool | None = None) -> None:
        if apply_table is None:
            apply_table = self._is_alm_tab_active(ALM_TAB_WORK_ITEMS)
        if self._alm_work_item_list_uses_database():
            self._refresh_work_item_table_from_database(apply_table=apply_table)
            return

        rows = list(self._alm_api_task_rows)
        if self._set_alm_rows_for_tab(ALM_TAB_WORK_ITEMS, rows):
            self._assign_alm_seen_row_keys(ALM_TAB_WORK_ITEMS, rows)
        if apply_table:
            self._defer_or_apply_alm_table(ALM_TAB_WORK_ITEMS)
    def _store_alm_api_task_rows(
        self,
        rows: list[AlmTaskRow],
        *,
        append: bool = False,
    ) -> int:
        if not append:
            self._alm_api_task_rows = list(rows)
            self._alm_api_member_roster = self._build_member_roster_from_rows(self._alm_api_task_rows)
            self._alm_seen_row_keys[ALM_TAB_WORK_ITEMS] = {
                self._alm_task_row_identity(row)
                for row in self._alm_api_task_rows
                if self._alm_task_row_identity(row)
            }
            return len(self._alm_api_task_rows)

        seen_keys = self._alm_seen_row_keys.setdefault(ALM_TAB_WORK_ITEMS, set())
        added = 0
        new_rows: list[AlmTaskRow] = []
        for row in rows:
            identity = self._alm_task_row_identity(row)
            if identity and identity in seen_keys:
                continue
            self._alm_api_task_rows.append(row)
            new_rows.append(row)
            if identity:
                seen_keys.add(identity)
            added += 1
        if new_rows:
            self._merge_member_roster_from_rows(new_rows)
        return added
    def _test_case_panel_assign_scope_for_db(self) -> tuple[list[str], list[str]]:
        concrete_uuids = [
            value
            for value in self._selected_member_uuids()
            if value and not str(value).startswith("$")
        ]
        if concrete_uuids:
            return concrete_uuids, []
        return [], []

    def _test_case_assign_scope_for_db(self) -> tuple[list[str], list[str]]:
        focused_uuids, focused_names = self._focused_member_assign_scope_for_db()
        if focused_uuids or focused_names:
            return focused_uuids, focused_names

        panel_uuids, panel_names = self._test_case_panel_assign_scope_for_db()
        if panel_uuids or panel_names:
            return panel_uuids, panel_names

        selected = self._selected_member_uuids()
        if not selected:
            return [], []

        assign_names: list[str] = []
        seen: set[str] = set()
        source_rows = self._alm_api_test_case_rows or self._alm_all_test_case_rows
        for row in source_rows:
            assign_name = str(row[0] if len(row) > 0 else "").strip()
            if assign_name and assign_name not in seen:
                seen.add(assign_name)
                assign_names.append(assign_name)
        return [], assign_names

    def _test_case_tab_db_filter_kwargs(self, *, for_member_cards: bool = False) -> dict[str, Any]:
        created_start, created_end = self._alm_created_dates_for_tab(ALM_TAB_TEST_CASE)
        if self._alm_filter_panel is not None and self._alm_current_tab_index == ALM_TAB_TEST_CASE:
            self._alm_statuses_by_tab[ALM_TAB_TEST_CASE] = (
                self._alm_filter_panel.selected_status_categories()
            )

        if for_member_cards:
            assign_uuids, assign_names = [], []
        else:
            assign_uuids, assign_names = self._test_case_assign_scope_for_db()
        kwargs: dict[str, Any] = {
            "create_time_start": created_start,
            "create_time_end": created_end,
        }
        if assign_uuids:
            kwargs["assign_uuids"] = assign_uuids
        if assign_names:
            kwargs["assign_names"] = assign_names
        keyword = self._alm_page_search_query_for_tab(ALM_TAB_TEST_CASE)
        if keyword:
            kwargs["keyword"] = keyword
        return kwargs
    def _refresh_test_case_table_from_database(self, *, apply_table: bool | None = None) -> None:
        if apply_table is None:
            apply_table = self._is_alm_tab_active(ALM_TAB_TEST_CASE)

        self._enqueue_alm_db_table_load(
            ALM_TAB_TEST_CASE,
            self._test_case_tab_db_filter_kwargs(),
            apply_table=apply_table,
        )
    def _apply_test_case_list_display(self, *, apply_table: bool | None = None) -> None:
        if apply_table is None:
            apply_table = self._is_alm_tab_active(ALM_TAB_TEST_CASE)
        if self._alm_test_case_list_uses_database():
            self._refresh_test_case_table_from_database(apply_table=apply_table)
            return

        rows = list(self._alm_api_test_case_rows)
        if self._set_alm_rows_for_tab(ALM_TAB_TEST_CASE, rows):
            self._assign_alm_seen_row_keys(ALM_TAB_TEST_CASE, rows)
        if apply_table:
            self._defer_or_apply_alm_table(ALM_TAB_TEST_CASE)
    def _store_alm_api_test_case_rows(
        self,
        rows: list[AlmTaskRow],
        *,
        append: bool = False,
    ) -> int:
        if not append:
            self._alm_api_test_case_rows = list(rows)
            self._alm_api_test_case_member_roster = self._build_member_roster_from_rows(
                self._alm_api_test_case_rows
            )
            self._alm_seen_row_keys[ALM_TAB_TEST_CASE] = {
                self._alm_task_row_identity(row)
                for row in self._alm_api_test_case_rows
                if self._alm_task_row_identity(row)
            }
            return len(self._alm_api_test_case_rows)

        seen_keys = self._alm_seen_row_keys.setdefault(ALM_TAB_TEST_CASE, set())
        added = 0
        new_rows: list[AlmTaskRow] = []
        for row in rows:
            identity = self._alm_task_row_identity(row)
            if identity and identity in seen_keys:
                continue
            self._alm_api_test_case_rows.append(row)
            new_rows.append(row)
            if identity:
                seen_keys.add(identity)
            added += 1
        if new_rows:
            self._merge_test_case_member_roster_from_rows(new_rows)
        return added
    def _merge_test_case_member_roster_from_rows(self, rows: list[AlmTaskRow]) -> None:
        if not rows:
            return
        roster = list(getattr(self, "_alm_api_test_case_member_roster", None) or [])
        seen = {member_record_identity(record) for record in roster}
        for assign_name, *_rest in rows:
            record = self._member_record_from_assign_name(assign_name)
            if record is None:
                continue
            identity = member_record_identity(record)
            if identity in seen:
                continue
            seen.add(identity)
            roster.append(record)
        roster.sort(key=lambda item: self._member_card_title(item))
        self._alm_api_test_case_member_roster = roster
    def _test_plan_panel_member_scope_for_db(self) -> tuple[list[str], list[str]]:
        concrete_uuids = [
            value
            for value in self._selected_member_uuids()
            if value and not str(value).startswith("$")
        ]
        if concrete_uuids:
            return concrete_uuids, []
        return [], []

    def _test_plan_member_scope_for_db(self) -> tuple[list[str], list[str]]:
        focused_uuids, focused_names = self._focused_member_owner_scope_for_db()
        if focused_uuids or focused_names:
            return focused_uuids, focused_names

        panel_uuids, panel_names = self._test_plan_panel_member_scope_for_db()
        if panel_uuids or panel_names:
            return panel_uuids, panel_names

        selected = self._selected_member_uuids()
        if not selected:
            return [], []

        member_names: list[str] = []
        seen: set[str] = set()
        source_rows = self._alm_api_test_plan_rows or self._alm_all_test_plan_rows
        for row in source_rows:
            for index in (0, 1):
                name = str(row[index] if len(row) > index else "").strip()
                if name and name not in seen:
                    seen.add(name)
                    member_names.append(name)
        return [], member_names

    def _test_plan_tab_db_filter_kwargs(self, *, for_member_cards: bool = False) -> dict[str, Any]:
        if self._alm_filter_panel is not None and self._alm_current_tab_index == ALM_TAB_TEST_PLAN:
            self._alm_statuses_by_tab[ALM_TAB_TEST_PLAN] = (
                self._alm_filter_panel.selected_status_categories()
            )

        if for_member_cards:
            member_uuids, member_names = [], []
        else:
            member_uuids, member_names = self._test_plan_member_scope_for_db()
        # 测试计划列表不受「最后更新时间」筛选；日期仅用于左侧成员卡片执行统计。
        kwargs: dict[str, Any] = {
            "status_categories": self._alm_statuses_for_tab(ALM_TAB_TEST_PLAN),
            "create_time_start": "",
            "create_time_end": "",
        }
        if member_uuids:
            kwargs["owner_uuids"] = member_uuids
            kwargs["assign_uuids"] = member_uuids
        if member_names:
            kwargs["owner_names"] = member_names
            kwargs["assign_names"] = member_names
        keyword = self._alm_page_search_query_for_tab(ALM_TAB_TEST_PLAN)
        if keyword:
            kwargs["keyword"] = keyword
        return kwargs

    def _refresh_test_plan_table_from_database(self, *, apply_table: bool | None = None) -> None:
        if apply_table is None:
            apply_table = self._is_alm_tab_active(ALM_TAB_TEST_PLAN)

        self._enqueue_alm_db_table_load(
            ALM_TAB_TEST_PLAN,
            self._test_plan_tab_db_filter_kwargs(),
            apply_table=apply_table,
        )

    def _apply_test_plan_list_display(self, *, apply_table: bool | None = None) -> None:
        if apply_table is None:
            apply_table = self._is_alm_tab_active(ALM_TAB_TEST_PLAN)
        if self._alm_test_plan_list_uses_database():
            self._refresh_test_plan_table_from_database(apply_table=apply_table)
            return

        rows = list(self._alm_api_test_plan_rows)
        self._enqueue_test_plan_rows_enrich(
            rows,
            apply_table=bool(apply_table),
            replace_api_rows=True,
        )

    def _enqueue_test_plan_rows_enrich(
        self,
        rows: list[AlmTaskRow],
        *,
        apply_table: bool,
        replace_api_rows: bool,
    ) -> None:
        """Enrich/sort test-plan rows off the UI thread, then patch memory + table."""
        from components.alm.http.alm_data_processor import AlmDataProcessor

        processor = getattr(self, "_alm_data_processor", None)
        if processor is None:
            processor = AlmDataProcessor(parent=self)
            self._alm_data_processor = processor
            processor.data_processed.connect(self._on_test_plan_rows_enriched)

        self._alm_pending_test_plan_enrich_apply_table = apply_table
        self._alm_pending_test_plan_enrich_replace = replace_api_rows
        # Show raw rows immediately to avoid blank UI while enrich runs.
        if replace_api_rows:
            self._alm_api_test_plan_rows = list(rows)
            if self._set_alm_rows_for_tab(ALM_TAB_TEST_PLAN, rows):
                self._assign_alm_seen_row_keys(ALM_TAB_TEST_PLAN, rows)
            self._sync_alm_test_plans_tab_badge()
            if apply_table:
                self._defer_or_apply_alm_table(ALM_TAB_TEST_PLAN)

        processor.process_test_plan_rows(ALM_TAB_TEST_PLAN, rows)

    def _on_test_plan_rows_enriched(self, tab_index: int, rows: list) -> None:
        if tab_index != ALM_TAB_TEST_PLAN:
            return
        apply_table = bool(getattr(self, "_alm_pending_test_plan_enrich_apply_table", True))
        self._alm_api_test_plan_rows = list(rows)
        if self._set_alm_rows_for_tab(ALM_TAB_TEST_PLAN, rows):
            self._assign_alm_seen_row_keys(ALM_TAB_TEST_PLAN, rows)
        self._sync_alm_test_plans_tab_badge()
        if apply_table:
            self._defer_or_apply_alm_table(ALM_TAB_TEST_PLAN)
        self._maybe_flush_deferred_test_plan_cascade(source="list-display")

    def _store_alm_api_test_plan_rows(
        self,
        rows: list[AlmTaskRow],
        *,
        append: bool = False,
    ) -> int:
        if not append:
            self._alm_api_test_plan_rows = list(rows)
            self._alm_seen_row_keys[ALM_TAB_TEST_PLAN] = {
                self._alm_task_row_identity(row)
                for row in self._alm_api_test_plan_rows
                if self._alm_task_row_identity(row)
            }
            self._enqueue_test_plan_rows_enrich(
                list(rows),
                apply_table=False,
                replace_api_rows=True,
            )
            return len(self._alm_api_test_plan_rows)

        seen_keys = self._alm_seen_row_keys.setdefault(ALM_TAB_TEST_PLAN, set())
        added = 0
        for row in rows:
            identity = self._alm_task_row_identity(row)
            if identity and identity in seen_keys:
                continue
            self._alm_api_test_plan_rows.append(row)
            if identity:
                seen_keys.add(identity)
            added += 1
        self._enqueue_test_plan_rows_enrich(
            list(self._alm_api_test_plan_rows),
            apply_table=False,
            replace_api_rows=True,
        )
        return added
    def _extract_alm_test_plan_rows(self, result: dict) -> list[AlmTaskRow]:
        rows: list[AlmTaskRow] = []
        for plan in collect_alm_test_plan_tasks(result):
            row = alm_test_plan_dict_to_row(plan)
            if row is not None:
                rows.append(row)
        return rows
    def _extract_alm_test_case_rows(self, result: dict) -> list[AlmTaskRow]:
        rows: list[AlmTaskRow] = []
        for case in collect_alm_test_case_records(result):
            row = alm_test_case_dict_to_row(case)
            if row is not None:
                rows.append(row)
        return rows
    def _alm_post_url_for_tab(self, tab_index: int) -> str:
        if tab_index == ALM_TAB_TEST_PLAN:
            return ALM_TEST_PLAN_POST_URL
        if tab_index == ALM_TAB_TEST_CASE:
            return ALM_TEST_CASE_POST_URL
        return ALM_POST_URL
    def _refresh_defect_table_from_database(self, *, apply_table: bool | None = None) -> None:
        """从缺陷库加载列表（单成员卡片聚焦时使用）。"""
        if apply_table is None:
            apply_table = self._is_alm_tab_active(ALM_TAB_DEFECTS)

        self._enqueue_alm_db_table_load(
            ALM_TAB_DEFECTS,
            self._defect_tab_db_filter_kwargs(),
            apply_table=apply_table,
        )
    def _apply_defect_list_display(self, *, apply_table: bool | None = None) -> None:
        """按当前模式刷新缺陷列表：全部成员=接口缓存，单成员=数据库。"""
        if apply_table is None:
            apply_table = self._is_alm_tab_active(ALM_TAB_DEFECTS)
        if self._alm_defect_list_uses_database():
            self._refresh_defect_table_from_database(apply_table=apply_table)
            return

        rows = list(self._alm_api_defect_rows)
        if self._set_alm_rows_for_tab(ALM_TAB_DEFECTS, rows):
            self._assign_alm_seen_row_keys(ALM_TAB_DEFECTS, rows)
        if apply_table:
            self._defer_or_apply_alm_table(ALM_TAB_DEFECTS)
    def _store_alm_api_defect_rows(
        self,
        rows: list[AlmTaskRow],
        *,
        append: bool = False,
    ) -> int:
        if not append:
            self._alm_api_defect_rows = list(rows)
            self._alm_seen_row_keys[ALM_TAB_DEFECTS] = {
                self._alm_task_row_identity(row)
                for row in self._alm_api_defect_rows
                if self._alm_task_row_identity(row)
            }
            return len(self._alm_api_defect_rows)

        seen_keys = self._alm_seen_row_keys.setdefault(ALM_TAB_DEFECTS, set())
        added = 0
        for row in rows:
            identity = self._alm_task_row_identity(row)
            if identity and identity in seen_keys:
                continue
            self._alm_api_defect_rows.append(row)
            if identity:
                seen_keys.add(identity)
            added += 1
        return added
    def _build_member_roster_from_rows(self, rows: list[AlmTaskRow]) -> list[dict[str, str]]:
        members: list[dict[str, str]] = []
        seen: set[str] = set()
        for assign_name, *_rest in rows:
            record = self._member_record_from_assign_name(assign_name)
            if record is None:
                continue
            identity = member_record_identity(record)
            if identity in seen:
                continue
            seen.add(identity)
            members.append(record)
        members.sort(key=lambda item: self._member_card_title(item))
        return members
    def _merge_member_roster_from_rows(self, rows: list[AlmTaskRow]) -> None:
        if not rows:
            return
        roster = list(getattr(self, "_alm_api_member_roster", None) or [])
        seen = {member_record_identity(record) for record in roster}
        for assign_name, *_rest in rows:
            record = self._member_record_from_assign_name(assign_name)
            if record is None:
                continue
            identity = member_record_identity(record)
            if identity in seen:
                continue
            seen.add(identity)
            roster.append(record)
        roster.sort(key=lambda item: self._member_card_title(item))
        self._alm_api_member_roster = roster
    def _member_records_from_work_item_rows(
        self,
        rows: list[AlmTaskRow] | None = None,
    ) -> list[dict[str, str]]:
        if rows is None:
            cached = getattr(self, "_alm_api_member_roster", None)
            if cached is not None:
                return list(cached)
            return self._build_member_roster_from_rows(self._work_item_rows_for_member_cards())
        return self._build_member_roster_from_rows(rows)
    def _work_item_count_for_member(
        self,
        record: dict[str, str],
        work_item_rows: list[AlmTaskRow],
    ) -> int:
        return sum(
            1
            for row in work_item_rows
            if self._assign_matches_members(row[0], self._member_match_tokens([record]))
        )

    def _hydrate_alm_tab_memory_from_database(self, tab_index: int) -> bool:
        """托盘后台落库后，用当前筛选条件下的 DB 快照刷新内存行。"""
        try:
            if tab_index == ALM_TAB_WORK_ITEMS:
                from components.alm.http.alm_task_db_load import load_alm_work_item_table_rows

                rows = load_alm_work_item_table_rows(**self._work_item_tab_db_filter_kwargs())
                self._alm_api_task_rows = list(rows)
            elif tab_index == ALM_TAB_DEFECTS:
                from components.alm.http.alm_task_db_load import load_alm_defect_table_rows

                rows = load_alm_defect_table_rows(**self._defect_tab_db_filter_kwargs())
                self._alm_api_defect_rows = list(rows)
            elif tab_index == ALM_TAB_TEST_PLAN:
                from components.alm.http.alm_test_plan_db import load_alm_test_plan_table_rows
                from components.alm.http.alm_test_plan_case_step_db import (
                    enrich_test_plan_list_rows_with_step_stats,
                )

                rows = enrich_test_plan_list_rows_with_step_stats(
                    load_alm_test_plan_table_rows(**self._test_plan_tab_db_filter_kwargs())
                )
                self._alm_api_test_plan_rows = list(rows)
            elif tab_index == ALM_TAB_TEST_CASE:
                from components.alm.http.alm_test_case_db import load_alm_test_case_table_rows

                rows = load_alm_test_case_table_rows(**self._test_case_tab_db_filter_kwargs())
                self._alm_api_test_case_rows = list(rows)
            else:
                return False
        except Exception as exc:
            global_logger.warning(
                "[ALM] hydrate tab=%s from database failed: %s",
                tab_index,
                exc,
            )
            return False

        if tab_index == ALM_TAB_WORK_ITEMS:
            self._alm_seen_row_keys[ALM_TAB_WORK_ITEMS] = {
                self._alm_task_row_identity(row)
                for row in self._alm_api_task_rows
                if self._alm_task_row_identity(row)
            }
        elif tab_index == ALM_TAB_DEFECTS:
            self._alm_seen_row_keys[ALM_TAB_DEFECTS] = {
                self._alm_task_row_identity(row)
                for row in self._alm_api_defect_rows
                if self._alm_task_row_identity(row)
            }
        elif tab_index == ALM_TAB_TEST_PLAN:
            self._alm_seen_row_keys[ALM_TAB_TEST_PLAN] = {
                self._alm_task_row_identity(row)
                for row in self._alm_api_test_plan_rows
                if self._alm_task_row_identity(row)
            }
        elif tab_index == ALM_TAB_TEST_CASE:
            self._alm_seen_row_keys[ALM_TAB_TEST_CASE] = {
                self._alm_task_row_identity(row)
                for row in self._alm_api_test_case_rows
                if self._alm_task_row_identity(row)
            }
        return True

    def _hydrate_all_alm_tabs_memory_from_database(self) -> None:
        for tab_index in ALM_DATA_TABS:
            if self._alm_list_uses_database(tab_index):
                continue
            self._hydrate_alm_tab_memory_from_database(tab_index)

    def _async_ensure_member_card_db_counts_loaded(
        self,
        on_loaded: Callable[[], None] | None = None,
    ) -> None:
        """异步加载成员卡片数据库计数，不阻塞主线程。"""
        self._init_alm_perf_helpers()
        bundle_sig = self._member_cards_count_cache_signature()
        if (
            self._alm_member_card_bundle_sig == bundle_sig
            and self._alm_member_task_counts_cache is not None
            and self._alm_member_defect_counts_cache is not None
            and self._alm_member_test_case_counts_cache is not None
            and self._alm_member_test_plan_exec_counts_cache is not None
        ):
            if on_loaded is not None:
                on_loaded()
            return

        from components.alm.http.alm_member_cards_async import AlmMemberCardsAsync

        async_loader = AlmMemberCardsAsync(parent=self)
        async_loader.counts_loaded.connect(
            lambda work_records, defect_records, test_case_records, test_plan_exec_records: self._on_member_cards_async_loaded(
                work_records,
                defect_records,
                test_case_records,
                test_plan_exec_records,
                on_loaded,
            )
        )
        async_loader.refresh_member_counts(
            work_kwargs=self._work_item_tab_db_filter_kwargs(for_member_cards=True),
            defect_kwargs=self._defect_tab_db_filter_kwargs(for_member_cards=True),
            test_case_kwargs=self._test_case_tab_db_filter_kwargs(for_member_cards=True),
            test_plan_exec_kwargs=self._test_plan_executor_member_cards_kwargs(),
        )

    def _on_member_cards_async_loaded(
        self,
        work_records: list[dict[str, Any]],
        defect_records: list[dict[str, Any]],
        test_case_records: list[dict[str, Any]],
        test_plan_exec_records: list[dict[str, Any]],
        on_loaded: Callable[[], None] | None = None,
    ) -> None:
        """成员卡片异步加载完成回调。"""
        self._populate_member_count_caches_from_records(
            work_records=work_records,
            defect_records=defect_records,
            test_case_records=test_case_records,
            test_plan_exec_records=test_plan_exec_records,
        )
        self._persist_member_cards_disk_cache(work_records)
        if on_loaded is not None:
            on_loaded()

    def _async_hydrate_alm_tab_memory_from_database(
        self,
        tab_index: int,
        on_loaded: Callable[[bool], None] | None = None,
    ) -> None:
        """异步从数据库加载指定 Tab 的内存数据。"""
        from components.alm.http.alm_db_async_loader import AlmDbAsyncLoader

        async_loader = AlmDbAsyncLoader(parent=self)
        async_loader.single_tab_loaded.connect(
            lambda idx, rows: self._on_tab_data_async_loaded(idx, rows, on_loaded)
        )
        async_loader.error.connect(
            lambda idx, err: self._on_tab_data_async_error(idx, err, on_loaded)
        )

        filter_kwargs: dict[str, Any] = {}
        if tab_index == ALM_TAB_WORK_ITEMS:
            filter_kwargs = self._work_item_tab_db_filter_kwargs()
        elif tab_index == ALM_TAB_DEFECTS:
            filter_kwargs = self._defect_tab_db_filter_kwargs()
        elif tab_index == ALM_TAB_TEST_PLAN:
            filter_kwargs = self._test_plan_tab_db_filter_kwargs()
        elif tab_index == ALM_TAB_TEST_CASE:
            filter_kwargs = self._test_case_tab_db_filter_kwargs()

        async_loader.load_tab_data(tab_index, filter_kwargs)

    def _on_tab_data_async_loaded(
        self,
        tab_index: int,
        rows: list[AlmTaskRow],
        on_loaded: Callable[[bool], None] | None = None,
    ) -> None:
        """Tab 数据异步加载完成回调。"""
        try:
            if tab_index == ALM_TAB_WORK_ITEMS:
                self._alm_api_task_rows = list(rows)
            elif tab_index == ALM_TAB_DEFECTS:
                self._alm_api_defect_rows = list(rows)
            elif tab_index == ALM_TAB_TEST_PLAN:
                self._alm_api_test_plan_rows = list(rows)
            elif tab_index == ALM_TAB_TEST_CASE:
                self._alm_api_test_case_rows = list(rows)

            if tab_index == ALM_TAB_WORK_ITEMS:
                self._alm_seen_row_keys[ALM_TAB_WORK_ITEMS] = {
                    self._alm_task_row_identity(row)
                    for row in self._alm_api_task_rows
                    if self._alm_task_row_identity(row)
                }
            elif tab_index == ALM_TAB_DEFECTS:
                self._alm_seen_row_keys[ALM_TAB_DEFECTS] = {
                    self._alm_task_row_identity(row)
                    for row in self._alm_api_defect_rows
                    if self._alm_task_row_identity(row)
                }
            elif tab_index == ALM_TAB_TEST_PLAN:
                self._alm_seen_row_keys[ALM_TAB_TEST_PLAN] = {
                    self._alm_task_row_identity(row)
                    for row in self._alm_api_test_plan_rows
                    if self._alm_task_row_identity(row)
                }
            elif tab_index == ALM_TAB_TEST_CASE:
                self._alm_seen_row_keys[ALM_TAB_TEST_CASE] = {
                    self._alm_task_row_identity(row)
                    for row in self._alm_api_test_case_rows
                    if self._alm_task_row_identity(row)
                }

            if on_loaded is not None:
                on_loaded(True)
        except Exception as exc:
            global_logger.warning(
                "[ALM] async tab data load callback failed for tab=%s: %s",
                tab_index,
                exc,
            )
            if on_loaded is not None:
                on_loaded(False)

    def _on_tab_data_async_error(
        self,
        tab_index: int,
        error: str,
        on_loaded: Callable[[bool], None] | None = None,
    ) -> None:
        """Tab 数据异步加载错误回调。"""
        global_logger.warning(
            "[ALM] async tab data load failed for tab=%s: %s",
            tab_index,
            error,
        )
        if on_loaded is not None:
            on_loaded(False)

    def _async_hydrate_all_alm_tabs_memory_from_database(
        self,
        on_all_loaded: Callable[[], None] | None = None,
    ) -> None:
        """异步从数据库加载所有 Tab 的内存数据。"""
        tabs_to_load = [
            tab_index
            for tab_index in ALM_DATA_TABS
            if not self._alm_list_uses_database(tab_index)
        ]
        if not tabs_to_load:
            if on_all_loaded is not None:
                on_all_loaded()
            return

        from components.alm.http.alm_db_async_loader import AlmDbAsyncLoader

        async_loader = AlmDbAsyncLoader(parent=self)
        async_loader.all_tabs_loaded.connect(
            lambda results: self._on_all_tabs_data_async_loaded(results, on_all_loaded)
        )

        filter_kwargs_map: dict[int, dict[str, Any]] = {}
        for tab_index in tabs_to_load:
            if tab_index == ALM_TAB_WORK_ITEMS:
                filter_kwargs_map[tab_index] = self._work_item_tab_db_filter_kwargs()
            elif tab_index == ALM_TAB_DEFECTS:
                filter_kwargs_map[tab_index] = self._defect_tab_db_filter_kwargs()
            elif tab_index == ALM_TAB_TEST_PLAN:
                filter_kwargs_map[tab_index] = self._test_plan_tab_db_filter_kwargs()
            elif tab_index == ALM_TAB_TEST_CASE:
                filter_kwargs_map[tab_index] = self._test_case_tab_db_filter_kwargs()

        async_loader.load_all_tabs_data(tabs_to_load, filter_kwargs_map)

    def _on_all_tabs_data_async_loaded(
        self,
        results: dict[int, list[AlmTaskRow]],
        on_all_loaded: Callable[[], None] | None = None,
    ) -> None:
        """所有 Tab 数据异步加载完成回调。"""
        for tab_index, rows in results.items():
            try:
                if tab_index == ALM_TAB_WORK_ITEMS:
                    self._alm_api_task_rows = list(rows)
                elif tab_index == ALM_TAB_DEFECTS:
                    self._alm_api_defect_rows = list(rows)
                elif tab_index == ALM_TAB_TEST_PLAN:
                    self._alm_api_test_plan_rows = list(rows)
                elif tab_index == ALM_TAB_TEST_CASE:
                    self._alm_api_test_case_rows = list(rows)

                if tab_index == ALM_TAB_WORK_ITEMS:
                    self._alm_seen_row_keys[ALM_TAB_WORK_ITEMS] = {
                        self._alm_task_row_identity(row)
                        for row in self._alm_api_task_rows
                        if self._alm_task_row_identity(row)
                    }
                elif tab_index == ALM_TAB_DEFECTS:
                    self._alm_seen_row_keys[ALM_TAB_DEFECTS] = {
                        self._alm_task_row_identity(row)
                        for row in self._alm_api_defect_rows
                        if self._alm_task_row_identity(row)
                    }
                elif tab_index == ALM_TAB_TEST_PLAN:
                    self._alm_seen_row_keys[ALM_TAB_TEST_PLAN] = {
                        self._alm_task_row_identity(row)
                        for row in self._alm_api_test_plan_rows
                        if self._alm_task_row_identity(row)
                    }
                elif tab_index == ALM_TAB_TEST_CASE:
                    self._alm_seen_row_keys[ALM_TAB_TEST_CASE] = {
                        self._alm_task_row_identity(row)
                        for row in self._alm_api_test_case_rows
                        if self._alm_task_row_identity(row)
                    }
            except Exception as exc:
                global_logger.warning(
                    "[ALM] async all tabs load failed for tab=%s: %s",
                    tab_index,
                    exc,
                )

        if on_all_loaded is not None:
            on_all_loaded()
