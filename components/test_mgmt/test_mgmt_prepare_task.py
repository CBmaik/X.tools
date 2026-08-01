"""测试管理：附件解析 + 项目预读（后台线程，避免阻塞 UI）。"""

from __future__ import annotations

from typing import Any, Callable

from PyQt6.QtCore import QObject, QRunnable, pyqtSignal

from components.test_mgmt.test_mgmt_attachment_extract import (
    extract_attachments,
    summarize_extract_notes,
)
from components.test_mgmt.test_mgmt_project_prefetch import prefetch_project_files


class TestMgmtPrepareSignals(QObject):
    finished = pyqtSignal(int, object)  # run_id, result dict
    error = pyqtSignal(int, str)


class TestMgmtPrepareTask(QRunnable):
    """在线程池中完成 extract + prefetch。"""

    def __init__(
        self,
        *,
        run_id: int,
        file_paths: list[str],
        project_root: str | None,
        user_prompt: str,
        history: list[dict[str, str]],
        config: dict[str, Any] | None,
        cancelled: Callable[[], bool] | None = None,
        signals: TestMgmtPrepareSignals | None = None,
        exclude_paths: list[str] | None = None,
    ) -> None:
        super().__init__()
        self.setAutoDelete(False)
        self.run_id = int(run_id)
        self.file_paths = list(file_paths or [])
        self.project_root = str(project_root or "").strip() or None
        self.user_prompt = str(user_prompt or "")
        self.history = list(history or [])
        self.config = dict(config or {})
        self.exclude_paths = list(exclude_paths or [])
        self._cancelled_fn = cancelled
        self.signals = signals or TestMgmtPrepareSignals()
        self._cancelled = False

    def cancel(self) -> None:
        self._cancelled = True

    def _is_cancelled(self) -> bool:
        if self._cancelled:
            return True
        if self._cancelled_fn is not None:
            try:
                return bool(self._cancelled_fn())
            except Exception:
                return True
        return False

    def run(self) -> None:
        if self._is_cancelled():
            return
        try:
            extract_results = (
                extract_attachments(self.file_paths) if self.file_paths else []
            )
            if self._is_cancelled():
                return
            notes = summarize_extract_notes(extract_results)
            project_block = ""
            prefetched: list[str] = []
            if self.project_root:
                try:
                    paths, block = prefetch_project_files(
                        self.project_root,
                        self.user_prompt,
                        history=self.history,
                        config=self.config,
                        use_llm_planner=True,
                        cancelled=self._is_cancelled,
                        exclude_paths=self.exclude_paths + self.file_paths,
                    )
                    project_block = str(block or "")
                    prefetched = list(paths or [])
                except Exception:
                    project_block = ""
                    prefetched = []
            if self._is_cancelled():
                return
            self.signals.finished.emit(
                self.run_id,
                {
                    "extract_results": extract_results,
                    "extract_notes": notes,
                    "project_block": project_block,
                    "prefetched": prefetched,
                    "project_root": self.project_root,
                },
            )
        except Exception as exc:
            if not self._is_cancelled():
                self.signals.error.emit(self.run_id, str(exc))
