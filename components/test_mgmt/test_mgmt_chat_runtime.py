"""ChatController SessionRun / stream / persist / tool-restart scaffolding.

行为保持与原 chat_controller 内联实现一致；仅去重复样板。
"""

from __future__ import annotations

from typing import Any

from PyQt6.QtCore import Qt, QTimer

from components.ai.deepseek_alm_query_task import DeepSeekChatSignals, DeepSeekChatTask
from components.ai.deepseek_config_store import load_deepseek_config
from components.alm.support.text_limits import append_bounded
from components.test_mgmt.test_mgmt_session_run import SessionRun


class ChatSessionRuntimeMixin:
    """SessionRun 同步、流式扇出、工具反馈后重启 LLM 的共享样板。"""

    # 由 TestMgmtChatController 提供：_runs, _session_id, _run_id, flat buffers, …
    # signals: busy_changed, busy_sessions_changed

    def _ensure_run(self, session_id: str) -> SessionRun:
        sid = str(session_id or "").strip()
        run = self._runs.get(sid)
        if run is None:
            run = SessionRun(session_id=sid)
            self._runs[sid] = run
        return run

    def _find_run_by_run_id(self, run_id: int) -> SessionRun | None:
        rid = int(run_id or 0)
        if rid <= 0:
            return None
        for run in self._runs.values():
            if int(run.run_id) == rid:
                return run
        if self._session_id and int(self._run_id) == rid:
            return self._ensure_run(self._session_id)
        return None

    def _is_foreground_run(self, run: SessionRun | None) -> bool:
        return (
            run is not None
            and bool(self._session_id)
            and run.session_id == self._session_id
        )

    def _flush_active_to_run(self) -> None:
        """把前台 flat 状态写入对应 SessionRun（切走时 park）。"""
        sid = self._session_id
        if not sid:
            return
        run = self._ensure_run(sid)
        run.run_id = int(self._run_id or 0)
        run.busy = bool(self._busy)
        run.task = self._task
        run.prepare_task = self._prepare_task
        run.assistant_buffer = self._assistant_buffer
        run.thinking_buffer = self._thinking_buffer
        run.answer_started = bool(self._answer_started)
        run.agent_api_messages = list(self._agent_api_messages)
        run.agent_config = dict(self._agent_config)
        run.tool_round = int(self._tool_round or 0)
        run.turn_artifact_paths = list(self._turn_artifact_paths)
        run.submit_ctx = dict(self._submit_ctx) if self._submit_ctx else None
        run.thinking_mode = bool(self._thinking_mode)
        run.attach_step_id = self._attach_step_id
        run.prefetch_step_id = self._prefetch_step_id
        run.awaiting_plan_result = bool(self._awaiting_plan_result)
        run.messages_snapshot = [
            {"role": m["role"], "content": m["content"]} for m in self._messages
        ]

    def _clear_flat_stream(self) -> None:
        self._task = None
        self._prepare_task = None
        self._assistant_buffer = ""
        self._thinking_buffer = ""
        self._answer_started = False
        self._submit_ctx = None
        self._attach_step_id = None
        self._prefetch_step_id = None
        self._agent_api_messages = []
        self._agent_config = {}
        self._tool_round = 0
        self._turn_artifact_paths = []
        self._awaiting_plan_result = False
        self._run_id = 0
        self._busy = False

    def _hydrate_from_run(self, session_id: str) -> None:
        """从 SessionRun 恢复前台 flat；busy 时叠加热流式 UI。"""
        sid = str(session_id or "").strip()
        run = self._runs.get(sid)
        if run is None or not run.busy:
            self._clear_flat_stream()
            try:
                self._composer.set_busy(False)
            except Exception:
                pass
            self.busy_changed.emit(False)
            return
        self._run_id = int(run.run_id or 0)
        self._busy = True
        self._task = run.task
        self._prepare_task = run.prepare_task
        self._assistant_buffer = run.assistant_buffer
        self._thinking_buffer = run.thinking_buffer
        self._answer_started = bool(run.answer_started)
        self._agent_api_messages = list(run.agent_api_messages)
        self._agent_config = dict(run.agent_config)
        self._tool_round = int(run.tool_round or 0)
        self._turn_artifact_paths = list(run.turn_artifact_paths)
        self._submit_ctx = dict(run.submit_ctx) if run.submit_ctx else None
        self._thinking_mode = bool(run.thinking_mode)
        self._attach_step_id = run.attach_step_id
        self._prefetch_step_id = run.prefetch_step_id
        self._awaiting_plan_result = bool(run.awaiting_plan_result)
        if run.messages_snapshot:
            self._messages = [
                {"role": m["role"], "content": m["content"]}
                for m in run.messages_snapshot
            ]
        try:
            self._composer.set_busy(True)
        except Exception:
            pass
        self.busy_changed.emit(True)
        if (
            run.assistant_buffer.strip()
            or run.thinking_buffer.strip()
            or run.answer_started
            or run.task is not None
        ):
            self._transcript.begin_assistant(thinking_mode=self._thinking_mode)
            if run.thinking_buffer.strip():
                self._transcript.set_thinking_body(run.thinking_buffer)
            if run.assistant_buffer.strip() or run.answer_started:
                self._display_assistant()

    def _sync_run_from_flat(self) -> None:
        """前台突变后写回 SessionRun。"""
        if not self._session_id:
            return
        self._flush_active_to_run()

    def _emit_busy_sessions(self) -> None:
        self.busy_sessions_changed.emit(self.busy_session_ids())

    def _set_session_busy(self, session_id: str, busy: bool) -> None:
        sid = str(session_id or "").strip()
        if not sid:
            return
        run = self._ensure_run(sid)
        was_run_busy = bool(run.busy)
        run.busy = bool(busy)
        if not busy:
            run.clear_stream()
        if sid == self._session_id:
            was_busy = bool(self._busy)
            self._busy = bool(busy)
            try:
                self._composer.set_busy(self._busy)
            except Exception:
                pass
            self.busy_changed.emit(self._busy)
            if was_busy and not self._busy:
                drain = getattr(self, "_drain_pending_followup", None)
                if callable(drain):
                    QTimer.singleShot(0, drain)
        self._emit_busy_sessions()
        # 后台会话结束：通知左侧完成角标（前台会话不标）
        if was_run_busy and not busy and sid != getattr(self, "_session_id", None):
            finished = getattr(self, "session_run_finished", None)
            if finished is not None:
                try:
                    finished.emit(sid)
                except Exception:
                    pass

    def _bind_chat_signals(self, run: SessionRun) -> DeepSeekChatSignals:
        """每会话独立 signals，避免并行 chunk 串台。"""
        if run.chat_signals is not None:
            return run.chat_signals
        sig = DeepSeekChatSignals(self)
        queued = Qt.ConnectionType.QueuedConnection
        sid = run.session_id
        sig.thinking_chunk.connect(
            lambda text, s=sid: self._on_thinking_chunk_for(s, text), queued
        )
        sig.thinking_final.connect(
            lambda text, s=sid: self._on_thinking_final_for(s, text), queued
        )
        sig.chunk.connect(lambda text, s=sid: self._on_chunk_for(s, text), queued)
        sig.finished.connect(
            lambda text, s=sid: self._on_finished_for(s, text), queued
        )
        sig.error.connect(
            lambda message, s=sid: self._on_error_for(s, message), queued
        )
        run.chat_signals = sig
        return sig

    def _unbind_chat_signals(self, run: SessionRun) -> None:
        sig = run.chat_signals
        run.chat_signals = None
        if sig is None:
            return
        for name in (
            "thinking_chunk",
            "thinking_final",
            "chunk",
            "finished",
            "error",
        ):
            try:
                getattr(sig, name).disconnect()
            except (TypeError, RuntimeError):
                pass
        try:
            sig.deleteLater()
        except RuntimeError:
            pass

    def _prune_idle_runs(self) -> None:
        """丢掉非活跃且空闲的 SessionRun，释放 per-session signals。"""
        active = str(self._session_id or "")
        for sid in list(self._runs.keys()):
            run = self._runs.get(sid)
            if run is None:
                continue
            if run.busy:
                continue
            if sid == active:
                continue
            self._unbind_chat_signals(run)
            self._runs.pop(sid, None)

    def _stream_to_run(
        self,
        session_id: str,
        *,
        kind: str,
        text: str,
    ) -> SessionRun | None:
        """统一流式扇出：写入 SessionRun，前台则同步 flat + UI。

        kind: thinking_chunk | thinking_final | chunk
        """
        run = self._runs.get(str(session_id or ""))
        if run is None or not run.busy or not self._signals_alive:
            return None
        body = str(text or "")
        if kind == "thinking_chunk":
            if not body:
                return run
            run.thinking_buffer = append_bounded(
                run.thinking_buffer, body, self.MAX_THINKING_CHARS
            )
            if self._is_foreground_run(run):
                self._thinking_buffer = run.thinking_buffer
                self._transcript.set_thinking_body(self._thinking_buffer)
                if self._answer_started or self._assistant_buffer.strip():
                    self._display_assistant(strip=True)
            return run
        if kind == "thinking_final":
            if not body.strip():
                return run
            if len(body) > self.MAX_THINKING_CHARS:
                body = body[-self.MAX_THINKING_CHARS :]
            if len(body) >= len(run.thinking_buffer):
                run.thinking_buffer = body
                if self._is_foreground_run(run):
                    self._thinking_buffer = run.thinking_buffer
                    self._transcript.set_thinking_body(self._thinking_buffer)
                    if self._answer_started or self._assistant_buffer.strip():
                        self._display_assistant(strip=True)
            return run
        if kind == "chunk":
            if not body:
                return run
            run.answer_started = True
            run.assistant_buffer = append_bounded(
                run.assistant_buffer, body, self.MAX_ASSISTANT_CHARS
            )
            if self._is_foreground_run(run):
                self._answer_started = True
                self._assistant_buffer = run.assistant_buffer
                self._display_assistant()
            return run
        return run

    def _persist_session(
        self,
        session_id: str | None = None,
        *,
        messages: list[dict[str, str]] | None = None,
    ) -> None:
        """统一落盘：指定 sid+messages 时写该会话；否则 persist 前台 active。"""
        if messages is not None:
            self._persist_session_messages(str(session_id or ""), messages)
            return
        self._persist_active()

    def _restart_llm_after_tool_feedback(
        self,
        *,
        run_id: int,
        messages: list[dict[str, Any]],
        config: dict[str, Any] | None = None,
        planning: bool = False,
        session_id: str | None = None,
    ) -> DeepSeekChatTask:
        """工具反馈后重启 DeepSeekChatTask（前台 flat + SessionRun 双写）。"""
        sid = str(session_id or self._session_id or "").strip()
        run = self._runs.get(sid) if sid else None
        cfg = dict(
            config
            or (run.agent_config if run else None)
            or self._agent_config
            or load_deepseek_config()
        )
        chat_tools = self._agent_tools_for_config(cfg, planning=planning)
        if run is not None and not self._is_foreground_run(run):
            # 后台：只取消该 run 的 task，不影响前台
            old = run.task
            run.task = None
            if old is not None:
                try:
                    old.cancel()
                except Exception:
                    pass
            signals = self._bind_chat_signals(run)
            task = DeepSeekChatTask(
                list(messages),
                config=cfg,
                signals=signals,
                run_id=run_id,
                tools=chat_tools,
            )
            run.task = task
            run.agent_api_messages = list(messages)
            run.agent_config = dict(cfg)
            self._pool.start(task)
            return task

        self._cancel_task()
        signals = self._signals
        if sid:
            signals = self._bind_chat_signals(self._ensure_run(sid))
        task = DeepSeekChatTask(
            list(messages),
            config=cfg,
            signals=signals,
            run_id=run_id,
            tools=chat_tools,
        )
        self._task = task
        if sid:
            fg_run = self._ensure_run(sid)
            fg_run.task = task
            self._sync_run_from_flat()
        self._pool.start(task)
        return task
