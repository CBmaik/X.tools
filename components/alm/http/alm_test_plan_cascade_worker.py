from __future__ import annotations

from typing import Any

from PyQt6.QtCore import QObject, QRunnable, pyqtSignal

from components.alm.http.alm_session_store import load_alm_session
from components.alm.http.alm_test_plan_cascade_sync import (
    merge_test_plan_cascade_queue,
    run_test_plan_cascade_batches,
)
from components.alm.support.alm_logger import global_logger


class AlmTestPlanCascadeSignals(QObject):
    finished = pyqtSignal(dict)
    error = pyqtSignal(str)


class AlmTestPlanCascadeTask(QRunnable):
    """后台执行：测试计划详情列表分页 + 用例步骤弹窗数据落库。"""

    def __init__(
        self,
        plan_uuids: list[str],
        *,
        source: str = "",
        steps_only_by_plan: dict[str, list[dict[str, str]]] | None = None,
    ) -> None:
        super().__init__()
        self.plan_uuids = [str(value).strip() for value in plan_uuids if str(value).strip()]
        self.source = str(source or "").strip() or "ui-cascade"
        self.steps_only_by_plan = steps_only_by_plan if isinstance(steps_only_by_plan, dict) else {}
        self.signals = AlmTestPlanCascadeSignals()

    def run(self) -> None:
        if self.steps_only_by_plan:
            try:
                from components.alm.http.alm_test_plan_cascade_sync import sync_test_plan_case_steps_for_cases

                session = load_alm_session()
                totals = {"plans": 0, "steps_synced": 0, "errors": []}
                for plan_uuid, changed_cases in self.steps_only_by_plan.items():
                    token = str(plan_uuid or "").strip()
                    if not token or not changed_cases:
                        continue
                    stats = sync_test_plan_case_steps_for_cases(
                        token,
                        changed_cases,
                        session,
                        source=self.source,
                    )
                    totals["plans"] = int(totals.get("plans", 0) or 0) + 1
                    totals["steps_synced"] = int(totals.get("steps_synced", 0) or 0) + int(
                        stats.get("steps_synced", 0) or 0
                    )
                    errors = stats.get("errors")
                    if isinstance(errors, list):
                        totals["errors"].extend(errors)
                self.signals.finished.emit(totals)
            except Exception as exc:
                global_logger.error("[ALM Test Plan Cascade] steps-only failed: %s", exc)
                self.signals.error.emit(str(exc))
            return

        batch = merge_test_plan_cascade_queue(self.plan_uuids)
        if not batch:
            self.signals.finished.emit({"plans": 0, "queued": True})
            return
        try:
            session = load_alm_session()
            stats = run_test_plan_cascade_batches(batch, session, source=self.source)
            self.signals.finished.emit(stats)
        except Exception as exc:
            global_logger.error("[ALM Test Plan Cascade] worker failed: %s", exc)
            from components.alm.http.alm_test_plan_cascade_sync import finish_test_plan_cascade_batch

            finish_test_plan_cascade_batch()
            self.signals.error.emit(str(exc))
