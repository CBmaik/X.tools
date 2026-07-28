from __future__ import annotations

from PyQt6.QtCore import QRunnable, QThreadPool


class AlmAiPrewarmTask(QRunnable):
    """全量同步后在后台预热 AI 库概览与分析上下文。"""

    def run(self) -> None:
        try:
            from components.ai.alm_data_tools import get_analysis_context, get_db_overview

            get_db_overview(force_refresh=True)
            get_analysis_context(sample_limit=4, deep=False, force_refresh=True)
        except Exception:
            pass


def schedule_alm_ai_prewarm() -> None:
    QThreadPool.globalInstance().start(AlmAiPrewarmTask())
