from __future__ import annotations

from components.alm.main_window_alm.mixin_imports import *  # noqa: F403


class AlmPersistMixin:
    """ALM mixin: persist"""
    def _persist_alm_defect_snapshots(self, result: dict, *, on_complete=None) -> None:
        tasks = self._extract_alm_tasks(result)
        self._enqueue_alm_snapshot_persist(tasks, defect=True, on_complete=on_complete)
    def _persist_alm_work_item_snapshots(self, result: dict, *, on_complete=None) -> None:
        tasks = self._extract_alm_tasks(result)
        self._enqueue_alm_snapshot_persist(tasks, defect=False, on_complete=on_complete)
    def _persist_alm_test_case_snapshots(self, result: dict, *, on_complete=None) -> None:
        cases = collect_alm_test_case_records(result)
        self._enqueue_alm_snapshot_persist(
            cases,
            defect=False,
            test_case=True,
            on_complete=on_complete,
        )
    def _persist_alm_test_plan_snapshots(self, result: dict, *, on_complete=None) -> None:
        plans = collect_alm_test_plan_tasks(result)
        self._enqueue_alm_snapshot_persist(
            plans,
            defect=False,
            test_plan=True,
            on_complete=on_complete,
        )

    def _persist_alm_snapshots_from_stale_cache(
        self,
        result: dict,
        *,
        tab_index: int,
        on_complete=None,
    ) -> None:
        """HTTP 缓存过期但仍先展示时，后台把缓存响应轻量落库，避免本地库长期落后。"""
        if not isinstance(result, dict) or not result:
            if callable(on_complete):
                on_complete()
            return
        if tab_index == ALM_TAB_DEFECTS:
            self._persist_alm_defect_snapshots(result, on_complete=on_complete)
        elif tab_index == ALM_TAB_WORK_ITEMS:
            self._persist_alm_work_item_snapshots(result, on_complete=on_complete)
        elif tab_index == ALM_TAB_TEST_PLAN:
            self._persist_alm_test_plan_snapshots(result, on_complete=on_complete)
        elif tab_index == ALM_TAB_TEST_CASE:
            self._persist_alm_test_case_snapshots(result, on_complete=on_complete)
        elif callable(on_complete):
            on_complete()

    def _persist_alm_test_plan_detail_snapshots(
        self,
        result: dict,
        plan_uuid: str,
        *,
        replace_cases: bool = False,
        on_complete=None,
    ) -> None:
        token = str(plan_uuid or "").strip()
        if not token:
            if callable(on_complete):
                on_complete()
            return
        cases = collect_alm_test_plan_case_records(result)
        if not cases and not collect_alm_test_plan_tasks(result):
            if callable(on_complete):
                on_complete()
            return
        self._enqueue_alm_snapshot_persist(
            cases,
            defect=False,
            test_plan_detail=True,
            plan_uuid=token,
            replace_plan_cases=replace_cases,
            alm_result=result,
            on_complete=on_complete,
        )
    def _enqueue_alm_snapshot_persist(
        self,
        tasks: list[dict],
        *,
        defect: bool,
        test_case: bool = False,
        test_plan: bool = False,
        test_plan_detail: bool = False,
        plan_uuid: str = "",
        replace_plan_cases: bool = False,
        alm_result: dict | None = None,
        on_complete=None,
    ) -> None:
        if not tasks and not (test_plan_detail and alm_result):
            if callable(on_complete):
                on_complete()
            return

        task = AlmSnapshotPersistTask(
            tasks,
            defect=defect,
            test_case=test_case,
            test_plan=test_plan,
            test_plan_detail=test_plan_detail,
            plan_uuid=plan_uuid,
            replace_plan_cases=replace_plan_cases,
            alm_result=alm_result,
        )
        task.signals.finished.connect(
            lambda stats, worker=task, is_defect=defect, is_test_case=test_case, is_test_plan=test_plan, is_test_plan_detail=test_plan_detail, done=on_complete: (
                self._on_alm_snapshot_persist_finished(
                    worker,
                    stats,
                    defect=is_defect,
                    test_case=is_test_case,
                    test_plan=is_test_plan,
                    test_plan_detail=is_test_plan_detail,
                    on_complete=done,
                )
            )
        )
        task.signals.error.connect(
            lambda error_text, worker=task, done=on_complete: self._on_alm_snapshot_persist_error(
                worker,
                error_text,
                on_complete=done,
            )
        )
        if not hasattr(self, "_alm_snapshot_tasks"):
            self._alm_snapshot_tasks = []
        self._alm_snapshot_tasks.append(task)
        self._alm_task_pool.start(task)
        self._touch_alm_connection_ui()
    def _on_alm_snapshot_persist_finished(
        self,
        task: AlmSnapshotPersistTask,
        stats: dict,
        *,
        defect: bool,
        test_case: bool = False,
        test_plan: bool = False,
        test_plan_detail: bool = False,
        on_complete=None,
    ) -> None:
        if self._runtime_is_shutting_down():
            return
        self._remove_alm_snapshot_task(task)
        if getattr(self, "_alm_full_sync_running", False):
            self._alm_full_sync_cache_dirty = True
        else:
            self._schedule_alm_member_cards_refresh()
        if test_plan_detail:
            case_stats = stats.get("cases") if isinstance(stats.get("cases"), dict) else {}
            coverage = case_stats.get("field_coverage") or {}
            label = "Test Plan Detail"
            global_logger.info(
                "[ALM %s DB] cases inserted=%s updated=%s skipped=%s deleted=%s path=%s coverage_total=%s missing=%s",
                label,
                case_stats.get("inserted", 0),
                case_stats.get("updated", 0),
                case_stats.get("skipped", 0),
                case_stats.get("deleted", 0),
                case_stats.get("db_path", ""),
                coverage.get("total", 0),
                coverage.get("missing", {}),
            )
            plan_stats = stats.get("plans") if isinstance(stats.get("plans"), dict) else {}
            if plan_stats:
                global_logger.info(
                    "[ALM Test Plan DB] detail page plan summary inserted=%s updated=%s skipped=%s",
                    plan_stats.get("inserted", 0),
                    plan_stats.get("updated", 0),
                    plan_stats.get("skipped", 0),
                )
            changed_cases = case_stats.get("changed_cases") if isinstance(case_stats.get("changed_cases"), list) else []
            plan_uuid = str(getattr(task, "plan_uuid", "") or "").strip()
            if plan_uuid and changed_cases:
                self._sync_test_plan_case_steps_for_changed_cases(
                    plan_uuid,
                    changed_cases,
                    source="persist-detail",
                )
            if callable(on_complete):
                on_complete()
            return
        if test_plan:
            self._schedule_alm_test_plan_cascade_from_stats(stats, source="persist-list")
        coverage = stats.get("field_coverage") or {}
        if test_plan:
            label = "Test Plan"
        elif test_case:
            label = "Test Case"
        elif defect:
            label = "Defect"
        else:
            label = "Work Item"
        global_logger.info(
            "[ALM %s DB] batch inserted=%s updated=%s skipped=%s path=%s coverage_total=%s missing=%s",
            label,
            stats.get("inserted", 0),
            stats.get("updated", 0),
            stats.get("skipped", 0),
            stats.get("db_path", ""),
            coverage.get("total", 0),
            coverage.get("missing", {}),
        )
        if not defect:
            from components.alm.http.alm_task_db_save import SNAPSHOT_COVERAGE_OPTIONAL_KEYS

            missing_rate = coverage.get("missing_rate") or {}
            high_gap = [
                key
                for key, rate in missing_rate.items()
                if key not in SNAPSHOT_COVERAGE_OPTIONAL_KEYS
                and isinstance(rate, (int, float))
                and rate >= 0.5
            ]
            if high_gap:
                global_logger.warning(
                    "[ALM Work Item DB] 字段缺失率>=50%%: %s (请核对 GraphQL 与解析逻辑)",
                    ", ".join(high_gap),
                )
        if callable(on_complete):
            on_complete()
        # 全量同步进行中只失效缓存/打 dirty，等 finish 再刷可见页，避免每页落库刷爆。
        refresh_ui = not bool(getattr(self, "_alm_full_sync_running", False))
        if hasattr(self, "_notify_bi_data_changed"):
            kind = "defect" if defect else "work_item"
            self._notify_bi_data_changed(
                f"snapshot_persist_{kind}",
                refresh_ui=refresh_ui,
            )
        elif defect:
            page = getattr(self, "_bi_workspace_page", None)
            if page is not None and hasattr(page, "invalidate_scope_cache"):
                page.invalidate_scope_cache()
            try:
                from components.bi.bi_metrics_resolver import invalidate_bi_metrics_cache

                invalidate_bi_metrics_cache()
            except ImportError:
                pass
            refresh_selector = getattr(self, "_refresh_bi_project_selector", None)
            if callable(refresh_selector):
                refresh_selector(force=True)

    def _on_alm_snapshot_persist_error(
        self,
        task: AlmSnapshotPersistTask,
        error_text: str,
        *,
        on_complete=None,
    ) -> None:
        if self._runtime_is_shutting_down():
            return
        self._remove_alm_snapshot_task(task)
        global_logger.error("[ALM Snapshot DB] save failed: %s", error_text)
        if getattr(self, "_alm_full_sync_running", False):
            self._abort_alm_full_sync(f"snapshot save failed: {error_text}")
            return
        if callable(on_complete):
            on_complete()
    def _remove_alm_snapshot_task(self, task: AlmSnapshotPersistTask) -> None:
        try:
            self._alm_snapshot_tasks.remove(task)
        except ValueError:
            pass
        self._touch_alm_connection_ui()
    def _enqueue_alm_db_table_load(
        self,
        tab_index: int,
        filter_kwargs: dict[str, Any],
        *,
        apply_table: bool,
        on_complete: Callable[[], None] | None = None,
    ) -> None:
        self._init_alm_perf_helpers()
        filter_sig = self._alm_db_filter_signature(filter_kwargs)
        if apply_table:
            cached_sig = self._alm_db_load_filter_signature_by_tab.get(tab_index)
            existing_rows = self._alm_rows_for_tab(tab_index)
            if cached_sig == filter_sig and existing_rows:
                self._defer_or_apply_alm_table(tab_index)
                if callable(on_complete):
                    on_complete()
                return

        if tab_index == ALM_TAB_DEFECTS:
            table_kind = ALM_DB_LOAD_DEFECTS
        elif tab_index == ALM_TAB_TEST_PLAN:
            table_kind = ALM_DB_LOAD_TEST_PLANS
        elif tab_index == ALM_TAB_TEST_CASE:
            table_kind = ALM_DB_LOAD_TEST_CASES
        else:
            table_kind = ALM_DB_LOAD_WORK_ITEMS
        generation = self._alm_db_load_generation_by_tab.get(tab_index, 0) + 1
        self._alm_db_load_generation_by_tab[tab_index] = generation

        task = AlmDbTableLoadTask(table_kind, generation, filter_kwargs=filter_kwargs)
        task.signals.finished.connect(
            lambda gen, rows, worker=task, ti=tab_index, apply=apply_table, done=on_complete: (
                self._on_alm_db_table_load_finished(
                    worker,
                    gen,
                    rows,
                    ti,
                    apply_table=apply,
                    on_complete=done,
                )
            )
        )
        task.signals.error.connect(
            lambda error_text, gen, worker=task, ti=tab_index, done=on_complete: (
                self._on_alm_db_table_load_error(worker, gen, error_text, ti, on_complete=done)
            )
        )
        if not hasattr(self, "_alm_db_load_tasks"):
            self._alm_db_load_tasks = []
        self._alm_db_load_tasks.append(task)
        self._alm_task_pool.start(task)
        self._touch_alm_connection_ui()
    def _on_alm_db_table_load_finished(
        self,
        task: AlmDbTableLoadTask,
        generation: int,
        rows: list[AlmTaskRow],
        tab_index: int,
        *,
        apply_table: bool,
        on_complete: Callable[[], None] | None = None,
    ) -> None:
        if self._runtime_is_shutting_down():
            return
        self._remove_alm_db_load_task(task)
        if self._alm_db_load_generation_by_tab.get(tab_index) != generation:
            return

        self._remember_alm_db_load_filter(tab_index, task.filter_kwargs)
        if self._set_alm_rows_for_tab(tab_index, rows):
            self._assign_alm_seen_row_keys(tab_index, rows)
        if tab_index == ALM_TAB_TEST_PLAN:
            self._sync_alm_test_plans_tab_badge()
        self._clear_alm_tab_fetch_stale(tab_index)
        if apply_table:
            self._defer_or_apply_alm_table(tab_index)
        if self._should_sync_member_cards_on_tab_update(tab_index):
            self._schedule_alm_member_cards_refresh()
        if callable(on_complete):
            on_complete()
    def _on_alm_db_table_load_error(
        self,
        task: AlmDbTableLoadTask,
        generation: int,
        error_text: str,
        tab_index: int,
        *,
        on_complete: Callable[[], None] | None = None,
    ) -> None:
        if self._runtime_is_shutting_down():
            return
        self._remove_alm_db_load_task(task)
        if self._alm_db_load_generation_by_tab.get(tab_index) != generation:
            return
        global_logger.error("[ALM DB Load] tab=%s failed: %s", tab_index, error_text)
        if callable(on_complete):
            on_complete()
    def _remove_alm_db_load_task(self, task: AlmDbTableLoadTask) -> None:
        try:
            self._alm_db_load_tasks.remove(task)
        except ValueError:
            pass
        self._touch_alm_connection_ui()
