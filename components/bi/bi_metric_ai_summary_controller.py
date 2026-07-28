"""BI 指标摘要：调用小泰流式生成并驱动摘要卡片。"""

from __future__ import annotations

from typing import Any, Callable

from PyQt6.QtCore import QObject, QThreadPool, QTimer, Qt

try:
    from components.ai.conversation_history import build_openai_messages
    from components.ai.deepseek_alm_query_task import DeepSeekChatSignals, DeepSeekChatTask
    from components.ai.deepseek_config_store import API_KEY_KEY, STREAM_ENABLED_KEY, load_deepseek_config
    from components.ai.deepseek_stream import THINKING_ENABLED_KEY
    _AI_SUMMARY_AVAILABLE = True
except ImportError:
    build_openai_messages = None  # type: ignore[assignment]
    DeepSeekChatSignals = None  # type: ignore[assignment,misc]
    DeepSeekChatTask = None  # type: ignore[assignment,misc]
    API_KEY_KEY = "api_key"
    STREAM_ENABLED_KEY = "stream_enabled"
    THINKING_ENABLED_KEY = "thinking_enabled"
    load_deepseek_config = None  # type: ignore[assignment]
    _AI_SUMMARY_AVAILABLE = False

from components.bi.bi_metric_ai_summary_card import BiMetricAiSummaryCard
from components.bi.bi_metric_types import BiMetricValue
from components.bi.bi_ui_context import (
    BI_SUMMARY_SYSTEM_PROMPT,
    build_email_summary_context,
    build_local_summary_text,
    format_bi_summary_prompt_packet,
)


class BiMetricAiSummaryController(QObject):
    DEBOUNCE_MS = 3000

    def __init__(self, card: BiMetricAiSummaryCard, parent: QObject | None = None) -> None:
        super().__init__(parent)
        self._card = card
        self._pool = QThreadPool.globalInstance()
        self._task: Any = None
        self._debounce = QTimer(self)
        self._debounce.setSingleShot(True)
        self._debounce.setInterval(self.DEBOUNCE_MS)
        self._debounce.timeout.connect(self._run_summary)

        self._pending_context: dict[str, Any] | None = None
        self._context_provider: Callable[[], dict[str, Any]] | None = None
        self._pending_filters: dict[str, str] = {}
        self._pending_visible_keys: set[str] = set()
        self._pending_values: dict[str, BiMetricValue] = {}
        self._request_token = 0
        self._active_token = 0
        self._buffer = ""
        self._last_signature: tuple[Any, ...] | None = None
        self._streaming_token = 0
        self._shutting_down = False

        self._signals = None
        if _AI_SUMMARY_AVAILABLE and DeepSeekChatSignals is not None:
            self._signals = DeepSeekChatSignals(self)
            queued = Qt.ConnectionType.QueuedConnection
            self._signals.chunk.connect(self._on_chunk, queued)
            self._signals.finished.connect(self._on_finished, queued)
            self._signals.error.connect(self._on_error, queued)

    def schedule_refresh(
        self,
        *,
        context: dict[str, Any] | None = None,
        context_provider: Callable[[], dict[str, Any]] | None = None,
        filters: dict[str, str] | None = None,
        visible_keys: set[str] | None = None,
        values: dict[str, BiMetricValue] | None = None,
    ) -> None:
        if getattr(self, "_shutting_down", False):
            return
        if not _AI_SUMMARY_AVAILABLE:
            self._debounce.stop()
            self._cancel_task()
            self._card.set_summary_text("摘要暂不可用")
            self._card.set_done()
            return
        self._context_provider = context_provider
        self._pending_context = dict(context) if context is not None else None
        self._pending_filters = dict(filters or {})
        self._pending_visible_keys = set(visible_keys or set())
        self._pending_values = dict(values or {})

        resolved_context = self._resolve_context()
        signature = self._build_signature(resolved_context)
        if self._should_skip_refresh(signature):
            self._debounce.stop()
            self._card.set_done()
            return

        self._cancel_task()
        self._card.set_pending()
        self._debounce.stop()
        if self._last_signature is None:
            QTimer.singleShot(0, self._run_summary)
            return
        self._debounce.start()

    def _should_skip_refresh(self, signature: tuple[Any, ...]) -> bool:
        if signature != self._last_signature:
            return False
        return bool(self._card.summary_text().strip())

    def shutdown(self) -> None:
        self._shutting_down = True
        self._debounce.stop()
        self._cancel_task()
        self._request_token += 1
        self._active_token = self._request_token
        self._context_provider = None
        self._pending_context = None

    def _resolve_context(self) -> dict[str, Any]:
        if self._context_provider is not None:
            return dict(self._context_provider() or {})
        if self._pending_context is not None:
            return dict(self._pending_context)
        return build_email_summary_context(
            filters=self._pending_filters,
            visible_keys=self._pending_visible_keys,
            values=self._pending_values,
        )

    def _run_summary(self) -> None:
        if getattr(self, "_shutting_down", False):
            return
        if not _AI_SUMMARY_AVAILABLE:
            self._card.set_summary_text("摘要暂不可用")
            self._card.set_done()
            return
        context = self._resolve_context()
        signature = self._build_signature(context)
        if signature == self._last_signature and self._card.summary_text().strip():
            self._card.set_done()
            return
        self._last_signature = signature

        self._cancel_task()
        self._request_token += 1
        token = self._request_token
        self._active_token = token
        self._streaming_token = token
        self._buffer = ""
        self._card.set_loading("正在深度分析看板数据…")

        if not context.get("ready", True):
            summary = build_local_summary_text(context)
            self._card.set_summary_text(summary)
            self._card.set_done()
            return

        config = load_deepseek_config()
        if not str(config.get(API_KEY_KEY, "") or "").strip():
            summary = build_local_summary_text(context)
            self._card.set_summary_text(summary)
            self._card.set_done()
            return

        packet = format_bi_summary_prompt_packet(context)
        system_prompt = BI_SUMMARY_SYSTEM_PROMPT
        if packet:
            system_prompt = f"{system_prompt}\n\n【看板素材】\n{packet}"
        user_prompt = (
            "请先完整审阅上述看板素材与深度分析，完成交叉验证后，"
            "用 2～4 句完整中文给出专业、有判断力的解读，务必把结论说完整。"
        )
        messages = build_openai_messages(
            system_prompt=system_prompt,
            user_prompt=user_prompt,
        )
        task_config = dict(config)
        task_config[STREAM_ENABLED_KEY] = True
        task_config[THINKING_ENABLED_KEY] = False

        task = DeepSeekChatTask(messages, config=task_config, signals=self._signals)
        self._task = task
        self._card.set_streaming()
        self._pool.start(task)

    def _cancel_task(self) -> None:
        if self._task is not None:
            self._task.cancel()
            self._task = None

    def _build_signature(self, context: dict[str, Any]) -> tuple[Any, ...]:
        return (
            context.get("subpage_title"),
            context.get("project_name"),
            context.get("sprint_name"),
            context.get("created_start"),
            context.get("created_end"),
            context.get("member_filter"),
            context.get("created_period"),
            tuple(context.get("work_item_years") or []),
            tuple(context.get("work_item_months") or []),
            tuple(context.get("escape_years") or []),
            tuple(context.get("escape_quarters") or []),
            tuple(context.get("software_problem_categories") or []),
            tuple(context.get("defect_stage_values") or []),
            tuple(context.get("defect_level_values") or []),
            context.get("ready"),
            context.get("analysis_mode"),
            tuple(context.get("visible_metric_keys") or []),
            tuple(context.get("metrics") or []),
            tuple(context.get("trends") or []),
            tuple(context.get("analysis") or []),
        )

    def _is_active(self) -> bool:
        return self._streaming_token == self._request_token

    def _normalize_summary_text(self, text: str) -> str:
        return str(text or "").strip()

    def _on_chunk(self, text: str) -> None:
        if not self._is_active():
            return
        self._buffer += str(text or "")
        self._card.set_summary_text(self._normalize_summary_text(self._buffer))

    def _on_finished(self, full_text: str) -> None:
        self._task = None
        if not self._is_active():
            return
        final_text = self._normalize_summary_text(self._buffer or str(full_text or ""))
        self._card.set_summary_text(final_text)
        self._card.set_done()

    def _on_error(self, message: str) -> None:
        self._task = None
        if not self._is_active():
            return
        context = self._resolve_context()
        fallback = build_local_summary_text(context)
        detail = str(message or "").strip()
        if detail:
            self._card.set_error(f"{fallback}（AI 暂不可用）")
        else:
            self._card.set_summary_text(fallback)
        self._card.set_done()
