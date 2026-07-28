"""Background situation build for Xiaotai autonomous speech."""

from __future__ import annotations

from typing import Any, Dict

from PyQt6.QtCore import QObject, QRunnable, pyqtSignal


class SituationBuildSignals(QObject):
    situation_built = pyqtSignal(str, object)  # mode, XiaotaiSituation
    error = pyqtSignal(str, str)


class SituationBuildTask(QRunnable):
    def __init__(
        self,
        mode: str,
        snapshot: Dict[str, Any],
        signals: SituationBuildSignals,
    ) -> None:
        super().__init__()
        self.mode = mode
        self.snapshot = dict(snapshot or {})
        self.signals = signals

    def run(self) -> None:
        try:
            from components.ai.xiaotai_insight_engine import build_situation_from_snapshot

            situation = build_situation_from_snapshot(self.snapshot)
            self.signals.situation_built.emit(self.mode, situation)
        except Exception as exc:
            self.signals.error.emit(self.mode, str(exc))


class SituationBuildAsync(QObject):
    situation_built = pyqtSignal(str, object)
    error = pyqtSignal(str, str)

    def __init__(self, parent: QObject | None = None) -> None:
        super().__init__(parent)
        self._signals = SituationBuildSignals()
        self._signals.situation_built.connect(self.situation_built)
        self._signals.error.connect(self.error)

    def build(self, mode: str, snapshot: Dict[str, Any]) -> None:
        from components.alm.http.alm_task_scheduler import TaskPriority, TaskType, resolve_alm_task_scheduler

        task = SituationBuildTask(mode, snapshot, self._signals)
        resolve_alm_task_scheduler(self).schedule(
            task,
            priority=TaskPriority.LOW,
            task_type=TaskType.DATA_PROCESS,
            merge_key=f"xiaotai_situation_{mode}",
        )
