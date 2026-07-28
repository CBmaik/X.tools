from __future__ import annotations

from components.alm.main_window_alm.mixin_imports import *  # noqa: F403

from components.alm.ui.ui_debounce import UiDebounceTimer
from components.alm.http.alm_test_plan_cascade_sync import (
    clear_test_plan_cascade_pending,
    mark_test_plan_cascade_pending,
)
from components.alm.http.alm_test_plan_db import filter_plans_needing_case_list_sync
from components.alm.http.alm_test_plan_cascade_worker import AlmTestPlanCascadeTask
from components.alm.http.alm_test_plan_case_rows import (
    enrich_test_plan_detail_rows_with_step_stats,
    load_test_plan_case_rows,
    set_test_plan_case_rows,
)
from components.alm.http.alm_test_plan_case_step_db import enrich_test_plan_list_rows_with_step_stats
from components.alm.http.alm_ui_constants import ALM_TAB_TEST_PLAN


class AlmTestPlanCascadeMixin:
    """测试计划列表变更后：级联同步详情列表与弹窗步骤。"""

    _TEST_PLAN_CASCADE_DEBOUNCE_MS = 500

    def _init_alm_test_plan_cascade_state(self) -> None:
        if not hasattr(self, "_alm_test_plan_cascade_tasks"):
            self._alm_test_plan_cascade_tasks: list[AlmTestPlanCascadeTask] = []
        if not hasattr(self, "_alm_test_plan_cascade_debounced_uuids"):
            self._alm_test_plan_cascade_debounced_uuids: set[str] = set()
        if not hasattr(self, "_alm_test_plan_cascade_deferred_uuids"):
            self._alm_test_plan_cascade_deferred_uuids: set[str] = set()
        if not hasattr(self, "_alm_test_plan_cascade_debounce_source"):
            self._alm_test_plan_cascade_debounce_source = "persist-list"
        if not hasattr(self, "_alm_test_plan_cascade_debounce"):
            self._alm_test_plan_cascade_debounce = UiDebounceTimer(
                self,
                self._flush_debounced_test_plan_cascade,
                delay_ms=self._TEST_PLAN_CASCADE_DEBOUNCE_MS,
            )

    def _visible_or_open_test_plan_uuids(self) -> set[str]:
        visible: set[str] = set()
        detail_uuid = str(getattr(self, "_alm_test_plan_detail_plan_uuid", "") or "").strip()
        stack = getattr(self, "_alm_test_plan_page_stack", None)
        detail_index = getattr(self, "_ALM_TEST_PLAN_PAGE_DETAIL", 1)
        if detail_uuid and stack is not None and stack.currentIndex() == detail_index:
            visible.add(detail_uuid)

        for row in self._alm_rows_after_panel_filters(tab_index=ALM_TAB_TEST_PLAN):
            if self._alm_focused_member_record and not self._row_matches_focused_member(
                row,
                tab_index=ALM_TAB_TEST_PLAN,
            ):
                continue
            token = str(row[11] if len(row) > 11 else "").strip()
            if token:
                visible.add(token)
        return visible

    def _resolve_test_plan_cascade_target_uuids(self, changed: list[str]) -> list[str]:
        changed_set = {str(value).strip() for value in changed if str(value).strip()}
        if not changed_set:
            return []
        visible = self._visible_or_open_test_plan_uuids()
        return sorted(changed_set & visible)

    def _test_plan_uuids_for_case_list_sync(self, stats: dict[str, Any]) -> list[str]:
        """从落库统计中取出仍需同步用例详情分页的计划 UUID。"""
        case_sync = stats.get("case_list_sync_plan_uuids")
        if isinstance(case_sync, list):
            return filter_plans_needing_case_list_sync(
                [str(value).strip() for value in case_sync if str(value).strip()]
            )
        changed = stats.get("changed_plan_uuids")
        if not isinstance(changed, list):
            return []
        return filter_plans_needing_case_list_sync(
            [str(value).strip() for value in changed if str(value).strip()]
        )

    def _refresh_test_plan_list_cascade_pending_display(self, *, apply_table: bool = True) -> None:
        if not self._is_alm_tab_active(ALM_TAB_TEST_PLAN):
            return
        if self._alm_test_plan_list_uses_database():
            if apply_table:
                self._refresh_test_plan_table_from_database(apply_table=True)
            return

        rows = enrich_test_plan_list_rows_with_step_stats(list(self._alm_api_test_plan_rows))
        self._alm_api_test_plan_rows = list(rows)
        if self._set_alm_rows_for_tab(ALM_TAB_TEST_PLAN, rows):
            self._assign_alm_seen_row_keys(ALM_TAB_TEST_PLAN, rows)
        self._sync_alm_test_plans_tab_badge()
        if apply_table:
            self._defer_or_apply_alm_table(ALM_TAB_TEST_PLAN)

    def _schedule_debounced_test_plan_cascade(
        self,
        plan_uuids: list[str],
        *,
        source: str = "",
    ) -> None:
        tokens = filter_plans_needing_case_list_sync(
            [str(value).strip() for value in plan_uuids if str(value).strip()]
        )
        if not tokens:
            return
        self._init_alm_test_plan_cascade_state()
        self._alm_test_plan_cascade_debounced_uuids.update(tokens)
        self._alm_test_plan_cascade_debounce_source = str(source or "persist-list").strip() or "persist-list"
        mark_test_plan_cascade_pending(tokens)
        self._refresh_test_plan_list_cascade_pending_display()
        self._alm_test_plan_cascade_debounce.schedule()

    def _flush_debounced_test_plan_cascade(self) -> None:
        self._init_alm_test_plan_cascade_state()
        batch = filter_plans_needing_case_list_sync(
            sorted(self._alm_test_plan_cascade_debounced_uuids)
        )
        self._alm_test_plan_cascade_debounced_uuids.clear()
        if not batch:
            return
        source = self._alm_test_plan_cascade_debounce_source
        self._enqueue_alm_test_plan_cascade_sync(batch, source=source)

    def _maybe_flush_deferred_test_plan_cascade(self, *, source: str = "visible") -> None:
        self._init_alm_test_plan_cascade_state()
        still_pending = filter_plans_needing_case_list_sync(
            sorted(self._alm_test_plan_cascade_deferred_uuids)
        )
        self._alm_test_plan_cascade_deferred_uuids = set(still_pending)
        if not still_pending:
            return
        targets = self._resolve_test_plan_cascade_target_uuids(still_pending)
        if not targets:
            return
        self._alm_test_plan_cascade_deferred_uuids -= set(targets)
        self._schedule_debounced_test_plan_cascade(targets, source=source)

    def _cascade_plan_uuids_for_task(self, task: AlmTestPlanCascadeTask) -> list[str]:
        steps_only = getattr(task, "steps_only_by_plan", None)
        if isinstance(steps_only, dict) and steps_only:
            return [str(value).strip() for value in steps_only if str(value).strip()]
        return [str(value).strip() for value in getattr(task, "plan_uuids", []) if str(value).strip()]

    def _enqueue_alm_test_plan_cascade_sync(
        self,
        plan_uuids: list[str],
        *,
        source: str = "",
        steps_only_by_plan: dict[str, list[dict[str, str]]] | None = None,
    ) -> None:
        tokens = [str(value).strip() for value in plan_uuids if str(value).strip()]
        if steps_only_by_plan:
            if not steps_only_by_plan:
                return
        else:
            tokens = filter_plans_needing_case_list_sync(tokens)
            if not tokens:
                return
        self._init_alm_test_plan_cascade_state()
        if steps_only_by_plan:
            mark_test_plan_cascade_pending(list(steps_only_by_plan.keys()))
            self._refresh_test_plan_list_cascade_pending_display()
        task = AlmTestPlanCascadeTask(
            tokens,
            source=source or "ui",
            steps_only_by_plan=steps_only_by_plan,
        )
        task.signals.finished.connect(
            lambda stats, worker=task: self._on_alm_test_plan_cascade_finished(worker, stats)
        )
        task.signals.error.connect(
            lambda error_text, worker=task: self._on_alm_test_plan_cascade_error(worker, error_text)
        )
        self._alm_test_plan_cascade_tasks.append(task)
        self._alm_task_pool.start(task)

    def _on_alm_test_plan_cascade_finished(
        self,
        task: AlmTestPlanCascadeTask,
        stats: dict,
    ) -> None:
        if self._runtime_is_shutting_down():
            return
        self._remove_alm_test_plan_cascade_task(task)
        if stats.get("queued"):
            return

        plan_tokens = self._cascade_plan_uuids_for_task(task)
        clear_test_plan_cascade_pending(plan_tokens)

        global_logger.info(
            "[ALM Test Plan Cascade] ui finished plans=%s pages=%s cases=%s steps=%s errors=%s",
            stats.get("plans", 0),
            stats.get("pages", 0),
            stats.get("cases_changed", 0),
            stats.get("steps_synced", 0),
            len(stats.get("errors") or []),
        )
        plan_uuid = str(getattr(self, "_alm_test_plan_detail_plan_uuid", "") or "").strip()
        if plan_uuid and getattr(self, "_alm_test_plan_page_stack", None) is not None:
            stack = self._alm_test_plan_page_stack
            if stack.currentIndex() == getattr(self, "_ALM_TEST_PLAN_PAGE_DETAIL", 1):
                rows = enrich_test_plan_detail_rows_with_step_stats(
                    plan_uuid,
                    load_test_plan_case_rows(plan_uuid) or [],
                )
                set_test_plan_case_rows(plan_uuid, rows)
                detail_table = getattr(self, "alm_test_plan_detail_table", None)
                if detail_table is not None:
                    detail_table.set_rows(rows)

        if self._is_alm_tab_active(ALM_TAB_TEST_PLAN):
            if self._alm_test_plan_list_uses_database():
                self._refresh_test_plan_table_from_database(apply_table=True)
            else:
                self._alm_api_test_plan_rows = enrich_test_plan_list_rows_with_step_stats(
                    list(self._alm_api_test_plan_rows)
                )
                self._apply_test_plan_list_display(apply_table=True)

        if int(stats.get("cases_changed", 0) or 0) > 0:
            self._schedule_alm_member_cards_refresh()

        self._maybe_flush_deferred_test_plan_cascade(source="deferred-after-cascade")

    def _on_alm_test_plan_cascade_error(
        self,
        task: AlmTestPlanCascadeTask,
        error_text: str,
    ) -> None:
        if self._runtime_is_shutting_down():
            return
        self._remove_alm_test_plan_cascade_task(task)
        clear_test_plan_cascade_pending(self._cascade_plan_uuids_for_task(task))
        self._refresh_test_plan_list_cascade_pending_display()
        global_logger.error("[ALM Test Plan Cascade] ui error: %s", error_text)

    def _remove_alm_test_plan_cascade_task(self, task: AlmTestPlanCascadeTask) -> None:
        try:
            self._alm_test_plan_cascade_tasks.remove(task)
        except ValueError:
            pass

    def _schedule_alm_test_plan_cascade_from_stats(
        self,
        stats: dict[str, Any],
        *,
        source: str = "",
    ) -> None:
        if not isinstance(stats, dict):
            return
        changed_set = {
            str(value).strip()
            for value in self._test_plan_uuids_for_case_list_sync(stats)
            if str(value).strip()
        }
        if not changed_set:
            self._init_alm_test_plan_cascade_state()
            self._alm_test_plan_cascade_deferred_uuids -= {
                str(value).strip()
                for value in (stats.get("changed_plan_uuids") or [])
                if str(value).strip()
            }
            return

        self._init_alm_test_plan_cascade_state()
        visible = self._visible_or_open_test_plan_uuids()
        deferred = changed_set - visible
        if deferred:
            self._alm_test_plan_cascade_deferred_uuids.update(deferred)
            global_logger.info(
                "[ALM Test Plan Cascade] defer off-screen plans=%s",
                len(deferred),
            )

        targets = sorted(changed_set & visible)
        if not targets:
            return

        self._schedule_debounced_test_plan_cascade(targets, source=source or "persist-list")

    def _sync_test_plan_case_steps_for_changed_cases(
        self,
        plan_uuid: str,
        changed_cases: list[dict[str, str]],
        *,
        source: str = "detail-page",
    ) -> None:
        """详情列表单页落库后，仅对变更用例拉取弹窗步骤（不重复拉列表）。"""
        token = str(plan_uuid or "").strip()
        if not token or not changed_cases:
            return
        self._enqueue_alm_test_plan_cascade_sync(
            [],
            source=source,
            steps_only_by_plan={token: list(changed_cases)},
        )
