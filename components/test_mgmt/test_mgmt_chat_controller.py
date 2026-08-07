"""测试管理对话控制器：DeepSeek 多轮流式。"""

from __future__ import annotations

from pathlib import Path
from typing import TYPE_CHECKING, Any

from PyQt6.QtCore import QEvent, QObject, QThreadPool, QTimer, Qt, pyqtSignal
from PyQt6.QtWidgets import QApplication

from components.ai.conversation_history import build_openai_messages, trim_messages
from components.ai.deepseek_alm_query_task import DeepSeekChatSignals, DeepSeekChatTask
from components.ai.deepseek_config_store import (
    API_KEY_KEY,
    MODEL_KEY,
    VISION_MODEL_KEY,
    apply_vision_model_if_needed,
    load_deepseek_config,
)
from components.ai.deepseek_stream import THINKING_ENABLED_KEY, strip_duplicated_reasoning

from components.alm.support.text_limits import append_bounded
from components.test_mgmt.test_mgmt_agent_tools import (
    AGENT_OPENAI_TOOLS,
    AGENT_TOOLS_SYSTEM_EXTRA,
    MAX_TOOL_ROUNDS,
    count_raw_tool_call_blocks,
    execute_tool,
    format_malformed_tool_call_feedback,
    format_salvaged_workbook_feedback,
    format_salvaged_write_feedback,
    format_tool_results_for_model,
    format_truncated_tool_call_feedback,
    has_incomplete_tool_call,
    has_unexecutable_tool_call_markup,
    is_retryable_stream_error,
    parse_tool_calls,
    salvage_truncated_write_file,
    salvage_truncated_write_workbook,
    strip_tool_calls,
    visible_assistant_text,
    warn_missing_artifacts,
    written_paths_from_results,
)
from components.test_mgmt.test_mgmt_attachment_extract import (
    build_attachment_text_block,
    build_multimodal_user_content,
    build_tool_feedback_content,
    collect_browser_screenshot_paths,
    history_text_for_user_turn,
)
from components.test_mgmt.test_mgmt_plan_parse import (
    EXECUTE_ASK_SYSTEM_EXTRA,
    PLAN_SYSTEM_EXTRA,
    format_approved_plan_block,
    parse_ask_from_assistant_text,
    parse_plan_from_assistant_text,
    strip_ask_json_fence,
    strip_plan_json_fence,
)
from components.test_mgmt.test_mgmt_plan_panel import (
    merge_plan_todos,
    normalize_plan,
    plan_progress_summary,
)
from components.test_mgmt.test_mgmt_prepare_task import (
    TestMgmtPrepareSignals,
    TestMgmtPrepareTask,
)
from components.test_mgmt.test_mgmt_project_fs import (
    commit_staged_write,
    normalize_root,
    read_project_file,
    reject_staged_write,
    write_project_text,
)
from components.test_mgmt.test_mgmt_session_run import (
    MAX_PARALLEL_SESSION_RUNS,
    SessionRun,
)
from components.test_mgmt.test_mgmt_chat_runtime import ChatSessionRuntimeMixin
from components.test_mgmt.test_mgmt_session_store import (
    DEFAULT_SESSION_TITLE,
    SessionStore,
    TaskSession,
    title_from_user_text,
)
from components.test_mgmt.test_mgmt_skill_registry import pack_skill_context
from components.test_mgmt.test_mgmt_timeline import (
    STEP_TOOL_ATTACH,
    STEP_TOOL_PREFETCH,
    TimelineItem,
    default_step_title,
    deserialize_timeline,
    format_tool_args_preview,
    format_tool_result_body,
    format_tool_result_summary,
    format_tool_running_summary,
    new_item_id,
    serialize_timeline,
    step_summary_from_paths,
)

if TYPE_CHECKING:
    from components.test_mgmt.test_mgmt_composer import TestMgmtComposer
    from components.test_mgmt.test_mgmt_transcript import TestMgmtTranscriptView

TEST_MGMT_SYSTEM_PROMPT = """你是「测试管理」助手，帮助用户整理测试用例、做用例评审、分析覆盖缺口并撰写测试报告。
回答使用清晰中文，结构简洁；必须使用 Markdown 排版（标题、列表、表格、加粗）突出重点，禁止无结构长段落。
最终可见回复结构（对标 Cursor）：最多 1 句过程说明 → 空行 → 以 `##` 开头的结果标题 → 列表/表格/要点；禁止大段「好的我将…确保覆盖…」铺垫。
若消息中提供了「附件正文」或图片（OCR/识图），必须基于这些真实材料作答，禁止声称无法读取已提供的附件。
若提供了「Project Workspace」项目目录树或预读文件，必须优先基于这些真实项目内容作答，禁止编造未列出的文件。
附件正文已剔除 Word/Markdown 删除线文本；带删除线的需求一律不识别、不写入需求清单。
图文并存时：以文档正文为准，图片作为交互/布局/界面补充。
需要落盘（md/xlsx 等）时，必须通过 Agent Tools 的 write_file / write_workbook 写入项目目录，禁止假装已生成文件。
若提到本地产物文件，请用反引号或 `[文件] 路径` 写出完整绝对路径，便于界面展示文件卡片。
若仅有文件名而无正文，可结合文件名理解意图，但不要编造未提供的文件内容。"""


class TestMgmtChatController(ChatSessionRuntimeMixin, QObject):
    """连接 Composer 提交与 Transcript 流式展示。"""

    busy_changed = pyqtSignal(bool)
    busy_sessions_changed = pyqtSignal(object)  # set[str] of busy session ids
    session_run_finished = pyqtSignal(str)  # 非前台会话 run 结束（含停止）
    model_changed = pyqtSignal(str)
    session_changed = pyqtSignal(str)  # session_id；草稿态为空串
    session_meta_changed = pyqtSignal(str)  # session_id（标题等）
    draft_started = pyqtSignal()
    project_required = pyqtSignal()  # 草稿提交但未选项目
    plan_updated = pyqtSignal(object)  # plan dict | None
    plan_phase_changed = pyqtSignal(str)
    user_choice_requested = pyqtSignal(object)  # ask dict
    preview_file_requested = pyqtSignal(str)  # abs path → 侧栏预览
    shell_output_requested = pyqtSignal(str, str, str, int)  # cmd, stdout, stderr, exit
    shell_begin_requested = pyqtSignal(str)  # command
    shell_chunk_requested = pyqtSignal(str, str)  # stdout_chunk, stderr_chunk
    browser_panel_requested = pyqtSignal()  # 展开功能区并确保浏览器页签

    MAX_ASSISTANT_CHARS = 120_000
    MAX_THINKING_CHARS = 80_000
    EXECUTE_PLAN_PROMPT = "请按已批准计划执行，逐步完成并标注进度。"

    def __init__(
        self,
        transcript: "TestMgmtTranscriptView",
        composer: "TestMgmtComposer",
        parent: QObject | None = None,
        *,
        store: SessionStore | None = None,
    ):
        super().__init__(parent)
        self._transcript = transcript
        self._composer = composer
        self._store = store if store is not None else SessionStore()
        self._session_id: str | None = None
        self._pending_project_id: str | None = None
        self._pending_project_name: str | None = None
        self._pending_project_path: str | None = None
        self._is_draft = False
        self._messages: list[dict[str, str]] = []
        self._pool = QThreadPool.globalInstance()
        self._runs: dict[str, SessionRun] = {}
        self._run_id_seq = 0
        self._task: DeepSeekChatTask | None = None
        self._assistant_buffer = ""
        self._thinking_buffer = ""
        self._answer_started = False
        self._busy = False
        self._title_locked = False
        self._plan_mode = False
        self._plan_phase = "idle"
        self._plan: dict[str, Any] | None = None
        self._awaiting_plan_result = False
        self._execute_submit = False
        self._pending_ask: dict[str, Any] | None = None
        self._run_id = 0
        self._prepare_task: TestMgmtPrepareTask | None = None
        self._attach_step_id: str | None = None
        self._prefetch_step_id: str | None = None
        self._submit_ctx: dict[str, Any] | None = None
        self._signals_alive = True
        self._agent_api_messages: list[dict[str, Any]] = []
        self._agent_config: dict[str, Any] = {}
        self._tool_round = 0
        self._thinking_mode = True
        self._turn_artifact_paths: list[str] = []
        self._turn_exec_tools: list[str] = []
        self._turn_exec_ok_tools: list[str] = []
        self._session_exec_ok_tools: list[str] = []
        self._ask_mode = False
        self._agent_mode = "agent"  # agent | ask | plan
        self._last_prefetch_chars = 0
        self._last_attachment_chars = 0
        self._last_system_extra_chars = 0
        self._persist_dirty = False
        self._persist_timer = QTimer(self)
        self._persist_timer.setSingleShot(True)
        self._persist_timer.setInterval(400)
        self._persist_timer.timeout.connect(self._flush_persist_active)
        self._last_context_file_chars = 0
        self._preferred_model: str | None = None
        self._browser_action_handler = None  # Callable[[str, dict], dict] | None
        # Wave1：每会话最多 1 条排队 follow-up（session_id → {text, paths}）
        self._pending_followup: dict[str, dict[str, Any]] = {}

        # 兼容旧路径；并行 generation 使用每会话独立 signals
        self._signals = DeepSeekChatSignals(self)
        queued = Qt.ConnectionType.QueuedConnection
        self._signals.thinking_chunk.connect(self._on_thinking_chunk, queued)
        self._signals.thinking_final.connect(self._on_thinking_final, queued)
        self._signals.chunk.connect(self._on_chunk, queued)
        self._signals.finished.connect(self._on_finished, queued)
        self._signals.error.connect(self._on_error, queued)

        self._prepare_signals = TestMgmtPrepareSignals(self)
        self._prepare_signals.finished.connect(self._on_prepare_finished, queued)
        self._prepare_signals.error.connect(self._on_prepare_error, queued)

        try:
            self._composer.model_selected.connect(self._on_model_selected)
        except Exception:
            pass

        self._refresh_model_label()

    @property
    def busy(self) -> bool:
        """前台会话是否正在生成。"""
        return self._busy

    @property
    def store(self) -> SessionStore:
        return self._store

    def busy_session_ids(self) -> set[str]:
        return {sid for sid, run in self._runs.items() if run.busy}

    @property
    def tool_round(self) -> int:
        return int(self._tool_round or 0)

    def current_model_name(self) -> str:
        try:
            btn = getattr(self._composer, "_model_btn", None)
            if btn is not None:
                text = str(btn.text() or "").strip()
                if text:
                    return text
        except Exception:
            pass
        return str(self._preferred_model or "").strip() or "模型"

    @staticmethod
    def _strip_image_urls_from_messages(messages: list[dict[str, Any]]) -> None:
        """原地将 multimodal content 中的 image_url data URL 换成短占位。"""
        for msg in messages or []:
            if not isinstance(msg, dict):
                continue
            content = msg.get("content")
            if not isinstance(content, list):
                continue
            new_parts: list[Any] = []
            changed = False
            for part in content:
                if (
                    isinstance(part, dict)
                    and str(part.get("type") or "") == "image_url"
                ):
                    url = ""
                    image = part.get("image_url")
                    if isinstance(image, dict):
                        url = str(image.get("url") or "")
                    elif isinstance(image, str):
                        url = image
                    if url.startswith("data:"):
                        new_parts.append(
                            {
                                "type": "text",
                                "text": "[image attachment omitted after first tool round]",
                            }
                        )
                        changed = True
                        continue
                new_parts.append(part)
            if changed:
                msg["content"] = new_parts

    def _strip_image_urls_from_api_messages(self) -> None:
        self._strip_image_urls_from_messages(self._agent_api_messages)
        sid = str(self._session_id or "")
        run = self._runs.get(sid) if sid else None
        if run is not None:
            self._strip_image_urls_from_messages(run.agent_api_messages)

    def _count_busy_runs(self) -> int:
        return sum(1 for run in self._runs.values() if run.busy)

    @property
    def active_session_id(self) -> str | None:
        return self._session_id

    @property
    def is_draft(self) -> bool:
        return bool(self._is_draft) and not self._session_id

    @property
    def pending_project_id(self) -> str | None:
        return self._pending_project_id

    @property
    def pending_project_name(self) -> str | None:
        return self._pending_project_name

    @property
    def pending_project_path(self) -> str | None:
        return self._pending_project_path

    def messages(self) -> list[dict[str, str]]:
        return list(self._messages)

    @property
    def plan_mode(self) -> bool:
        return bool(self._plan_mode)

    @property
    def plan_phase(self) -> str:
        return str(self._plan_phase or "idle")

    @property
    def plan(self) -> dict[str, Any] | None:
        return self._plan

    @property
    def agent_mode(self) -> str:
        return str(self._agent_mode or "agent")

    def set_browser_action_handler(self, handler) -> None:
        """由 Workspace 注入：在 UI 线程执行内嵌浏览器动作。"""
        self._browser_action_handler = handler

    def _browser_runner(self, action: str, arguments: dict[str, Any]) -> dict[str, Any]:
        # 仅发信号展开侧栏；避免 processEvents 重入导致 WebEngine/等待器嵌套
        try:
            self.browser_panel_requested.emit()
        except Exception:
            pass
        handler = self._browser_action_handler
        if handler is None:
            return {
                "ok": False,
                "tool": action,
                "error": "浏览器宿主未接线",
            }
        try:
            result = handler(
                str(action or ""),
                arguments if isinstance(arguments, dict) else {},
            )
            return result
        except Exception as exc:  # noqa: BLE001
            return {"ok": False, "tool": action, "error": str(exc)}

    def _browser_trace_collector(self) -> list[dict[str, Any]]:
        """从当前会话时间线收集近期 browser_* 调用，供 e2e_from_trace 自动填充。"""
        from components.test_mgmt.test_mgmt_e2e_trace import (
            collect_browser_trace_from_timeline,
        )

        items = getattr(self._transcript, "_items", None)
        if items is None:
            items = self._transcript.timeline_snapshot()
        return collect_browser_trace_from_timeline(items)

    def set_agent_mode(self, mode: str) -> None:
        value = str(mode or "agent").strip().lower()
        if value not in {"agent", "ask", "plan"}:
            value = "agent"
        self._agent_mode = value
        self._ask_mode = value == "ask"
        if value == "plan":
            if not self._plan_mode:
                self._plan_mode = True
                self._persist_active()
        elif self._plan_mode:
            self._plan_mode = False
            self._awaiting_plan_result = False
            if self._plan_phase == "planning":
                self._set_plan_phase("idle")
            self._persist_active()
        try:
            if self._composer.agent_mode() != value:
                self._composer.set_agent_mode(value)
        except Exception:
            pass

    def set_plan_mode(self, enabled: bool) -> None:
        if bool(enabled):
            self.set_agent_mode("plan")
            return
        if self._agent_mode == "plan":
            self.set_agent_mode("agent")
            return
        value = bool(enabled)
        if value == self._plan_mode:
            return
        self._plan_mode = value
        if not value:
            self._awaiting_plan_result = False
            if self._plan_phase == "planning":
                self._set_plan_phase("idle")
        try:
            self._composer.set_plan_mode(value)
        except Exception:
            pass
        self._persist_active()
        self.plan_updated.emit(self._plan)

    def set_plan(self, plan: dict[str, Any] | None) -> None:
        if self._busy:
            return
        self._plan = normalize_plan(plan) if plan else None
        if self._plan and self._plan.get("todos"):
            if self._plan_phase not in {"executing", "planning", "awaiting_choice"}:
                self._set_plan_phase("ready")
        self.plan_updated.emit(self._plan)
        self._persist_active()

    def apply_todo_write(self, args: dict[str, Any] | None) -> dict[str, Any]:
        """Agent todo_write：仅执行期/追问期可改 todos，并回写 session。"""
        from components.test_mgmt.test_mgmt_todo_gate import validate_todo_write

        phase = str(self._plan_phase or "")
        if phase not in {"executing", "awaiting_choice"}:
            return {
                "ok": False,
                "error": (
                    f"todo_write 仅在 plan_phase=executing|awaiting_choice 可用，"
                    f"当前为 {phase or 'idle'}。"
                ),
            }
        payload = args if isinstance(args, dict) else {}
        todos_arg = payload.get("todos")
        if not isinstance(todos_arg, list):
            return {"ok": False, "error": "todo_write 需要 arguments.todos 为数组。"}
        merge = bool(payload.get("merge", True))
        sid = str(self._session_id or "")
        run = self._runs.get(sid) if sid else None
        turn_ok = list(getattr(self, "_turn_exec_ok_tools", None) or [])
        if run is not None:
            for t in getattr(run, "turn_exec_ok_tools", None) or []:
                if t and t not in turn_ok:
                    turn_ok.append(t)
        session_ok = list(getattr(self, "_session_exec_ok_tools", None) or [])
        if run is not None:
            for t in getattr(run, "session_exec_ok_tools", None) or []:
                if t and t not in session_ok:
                    session_ok.append(t)
        artifacts = list(getattr(self, "_turn_artifact_paths", None) or [])
        if run is not None:
            for p in getattr(run, "turn_artifact_paths", None) or []:
                if p and p not in artifacts:
                    artifacts.append(p)
        accepted, errors = validate_todo_write(
            self._plan,
            todos_arg,
            merge=merge,
            turn_exec_ok_tools=turn_ok,
            turn_artifact_paths=artifacts,
            session_exec_ok_tools=session_ok,
        )
        if accepted is None:
            err = "；".join(errors) if errors else "todo_write 被宿主拒绝"
            plan = dict(self._plan or {}) if isinstance(self._plan, dict) else {}
            plan["last_todo_error"] = err
            self._plan = normalize_plan(plan)
            self.plan_updated.emit(self._plan)
            self._persist_active()
            return {"ok": False, "error": err}
        try:
            self._plan = merge_plan_todos(self._plan, accepted, merge=merge)
            if isinstance(self._plan, dict):
                self._plan.pop("last_todo_error", None)
        except Exception as exc:
            return {"ok": False, "error": f"todo_write 合并失败: {exc}"}
        summary = plan_progress_summary(self._plan)
        self.plan_updated.emit(self._plan)
        self._persist_active()
        return {
            "ok": True,
            "summary": summary,
            "todos": list((self._plan or {}).get("todos") or []),
        }

    def clear_plan(self) -> None:
        if self._busy:
            return
        self._session_exec_ok_tools = []
        sid_clr = str(self._session_id or "")
        run_clr = self._runs.get(sid_clr) if sid_clr else None
        if run_clr is not None:
            run_clr.session_exec_ok_tools = []
        self._plan = None
        self._pending_ask = None
        self._awaiting_plan_result = False
        self._execute_submit = False
        if self._plan_phase != "idle":
            self._set_plan_phase("idle")
        self.plan_updated.emit(None)
        self._persist_active()

    def request_replan(self) -> None:
        """清空待办，保持 Plan 模式以便重新生成。"""
        if self._busy:
            return
        self._plan = None
        self._pending_ask = None
        self._awaiting_plan_result = False
        self._execute_submit = False
        self.set_agent_mode("plan")
        self._set_plan_phase("idle")
        self.plan_updated.emit(None)
        self._persist_active()

    @property
    def pending_ask(self) -> dict[str, Any] | None:
        return self._pending_ask

    def execute_plan(self, supplement: str | None = None) -> None:
        """按当前审阅计划进入执行轮。"""
        if self._busy:
            return
        plan = normalize_plan(self._plan)
        if not plan.get("todos"):
            return
        # 去掉 cancelled
        plan["todos"] = [
            t for t in plan["todos"] if str(t.get("status")) != "cancelled"
        ]
        if not plan["todos"]:
            return
        self._plan = plan
        self._pending_ask = None
        self.set_agent_mode("agent")
        self._set_plan_phase("executing")
        self._session_exec_ok_tools = []
        sid_exec = str(self._session_id or "")
        run_exec = self._runs.get(sid_exec) if sid_exec else None
        if run_exec is not None:
            run_exec.session_exec_ok_tools = []
        self.plan_updated.emit(self._plan)
        self._execute_submit = True
        prompt = self.EXECUTE_PLAN_PROMPT
        extra = str(supplement or "").strip()
        if extra:
            prompt = f"{prompt}\n\n用户补充：{extra}"
        self.submit(prompt, [])

    def resume_after_choice(
        self,
        selection: dict[str, Any] | None,
        supplement: str | None = None,
    ) -> None:
        """用户在 ask 卡确认选项后继续执行。"""
        if self._busy:
            return
        labels = []
        if isinstance(selection, dict):
            raw_labels = selection.get("labels") or []
            if isinstance(raw_labels, list):
                labels = [str(x).strip() for x in raw_labels if str(x).strip()]
        self._pending_ask = None
        self._set_plan_phase("executing")
        self.plan_updated.emit(self._plan)
        self._execute_submit = True
        chosen = "、".join(labels) if labels else "（未命名选项）"
        prompt = f"用户选择：{chosen}"
        extra = str(supplement or "").strip()
        if extra:
            prompt = f"{prompt}\n补充：{extra}"
        # 若关联 todo，提示模型将该步视为已确认
        todo_id = ""
        if isinstance(selection, dict):
            todo_id = str(selection.get("todo_id") or "").strip()
        if todo_id:
            prompt = f"{prompt}\n对应步骤：{todo_id}（用户已确认，请继续后续步骤）"
        self.submit(prompt, [])

    def dismiss_choice(self) -> None:
        """关闭 ask 卡，回到 executing，允许用户自行输入（不清空计划）。"""
        self._pending_ask = None
        if self._plan_phase == "awaiting_choice":
            self._set_plan_phase("executing")
        self.plan_updated.emit(self._plan)
        self._persist_active()

    def _set_plan_phase(self, phase: str) -> None:
        value = str(phase or "idle")
        if value not in {"idle", "planning", "ready", "executing", "awaiting_choice"}:
            value = "idle"
        if value == self._plan_phase:
            return
        self._plan_phase = value
        self.plan_phase_changed.emit(value)

    def _restore_plan_from_session(self, session: TaskSession) -> None:
        self._plan_mode = bool(session.plan_mode)
        phase = str(session.plan_phase or "idle")
        if phase not in {"idle", "planning", "ready", "executing", "awaiting_choice"}:
            phase = "idle"
        # planning 中断后回退；awaiting_choice 需保留并恢复 Ask 卡
        if phase == "planning":
            phase = "idle"
        ask = session.pending_ask if isinstance(session.pending_ask, dict) else None
        if ask and not ask.get("options"):
            ask = None
        if phase == "awaiting_choice" and not ask:
            # 无选项无法展示卡，回退 executing（非静默降级有选项的 awaiting_choice）
            phase = "executing"
        self._plan_phase = phase
        self._plan = normalize_plan(session.plan) if session.plan else None
        self._pending_ask = dict(ask) if ask else None
        self._awaiting_plan_result = False
        self._execute_submit = False
        try:
            if self._plan_mode:
                self._composer.set_agent_mode("plan")
            else:
                self._composer.set_agent_mode("agent")
        except Exception:
            pass
        self.plan_phase_changed.emit(self._plan_phase)
        self.plan_updated.emit(self._plan)
        if self._pending_ask and self._plan_phase == "awaiting_choice":
            self.user_choice_requested.emit(self._pending_ask)

    def _reset_plan_state(self) -> None:
        self._plan_mode = False
        self._plan_phase = "idle"
        self._plan = None
        self._pending_ask = None
        self._awaiting_plan_result = False
        self._execute_submit = False
        try:
            self._composer.set_agent_mode("agent")
        except Exception:
            pass
        self.plan_phase_changed.emit("idle")
        self.plan_updated.emit(None)

    def begin_draft(self, project_id: str | None = None, project_name: str | None = None) -> None:
        """新建项目：进入草稿态，不落盘、不挂树。"""
        prev_sid = self._session_id
        if self._session_id:
            self._flush_active_to_run()
            self._persist_active()
        elif self._busy:
            self.stop()
        if prev_sid:
            self._pending_followup.pop(str(prev_sid), None)
        self._session_id = None
        self._is_draft = True
        self._pending_project_id = str(project_id or "").strip() or None
        self._pending_project_name = str(project_name or "").strip() or None
        self._pending_project_path = None
        self._messages = []
        self._title_locked = False
        self._clear_flat_stream()
        try:
            self._composer.set_busy(False)
        except Exception:
            pass
        self.busy_changed.emit(False)
        self._reset_plan_state()
        try:
            self._composer.set_active_skill(None)
        except Exception:
            pass
        self._transcript.clear()
        self._flush_deferred_deletes()
        self._prune_idle_runs()
        self.draft_started.emit()
        self.session_changed.emit("")
        self._refresh_context_usage()
        self._emit_busy_sessions()

    def set_pending_project(
        self,
        project_id: str | None,
        project_name: str | None = None,
        *,
        path: str | None = None,
    ) -> None:
        pid = str(project_id or "").strip() or None
        name = str(project_name or "").strip() or None
        folder = str(path or "").strip() or None
        self._pending_project_id = pid
        self._pending_project_name = name
        if folder is not None:
            self._pending_project_path = folder
        if self._session_id and pid:
            session = self._store.get_session(self._session_id)
            if session is not None and session.project_id != pid:
                self._store.ensure_project(pid, name, path=folder)
                session.project_id = pid
                self._store.save_session(session)
                self.session_meta_changed.emit(session.id)

    def ensure_active_session(self) -> str | None:
        """提交前保证有会话；草稿态需已选项目，否则返回 None。"""
        if self._session_id:
            return self._session_id
        pid = self._pending_project_id
        pname = self._pending_project_name
        if not pid:
            self.project_required.emit()
            return None
        session = self._store.create_session(
            pid,
            project_name=pname or None,
            project_path=self._pending_project_path,
        )
        self._session_id = session.id
        self._is_draft = False
        self._title_locked = False
        self.session_changed.emit(session.id)
        self.session_meta_changed.emit(session.id)
        return session.id

    def bind_session(self, session_id: str) -> bool:
        """切换会话：持久化当前 → park 后台 run → 清空 transcript → 重放/hydrate。"""
        sid = str(session_id or "").strip()
        if not sid:
            return False
        if self._session_id == sid:
            session = self._store.get_session(sid)
            if session is None:
                return False
            self._apply_session_skill(session.active_skill_id)
            self.session_changed.emit(sid)
            self._refresh_context_usage()
            return True

        # 切走：park 当前 run，禁止 stop（须同步落盘，不能走防抖）
        if self._session_id:
            self._flush_active_to_run()
            self.persist_active_now()

        session = self._store.get_session(sid)
        if session is None:
            return False

        self._session_id = session.id
        self._is_draft = False
        self._pending_project_id = session.project_id
        project = self._store.get_project(session.project_id)
        self._pending_project_name = project.name if project else session.project_id
        self._pending_project_path = project.path if project else None
        self._messages = [
            {"role": str(m.get("role")), "content": str(m.get("content", ""))}
            for m in session.messages
            if isinstance(m, dict) and m.get("role") in {"user", "assistant"}
        ]
        self._title_locked = bool(self._messages) and session.title != DEFAULT_SESSION_TITLE
        self._apply_session_skill(session.active_skill_id)
        self._restore_plan_from_session(session)
        self._replay_session(session)
        self._hydrate_from_run(sid)
        self._prune_idle_runs()
        self.session_changed.emit(self._session_id)
        self._refresh_context_usage()
        self._emit_busy_sessions()
        return True

    def reset_to_empty_session(self, session_id: str) -> bool:
        """绑定已有空会话（兼容）。"""
        sid = str(session_id or "").strip()
        if not sid:
            return False
        if self._session_id and self._session_id != sid:
            self._flush_active_to_run()
            self.persist_active_now()
        session = self._store.get_session(sid)
        if session is None:
            return False
        self._session_id = sid
        self._is_draft = False
        self._pending_project_id = session.project_id
        project = self._store.get_project(session.project_id)
        self._pending_project_name = project.name if project else session.project_id
        self._pending_project_path = project.path if project else None
        self._messages = []
        self._title_locked = False
        self._apply_session_skill(session.active_skill_id)
        self._restore_plan_from_session(session)
        self._transcript.clear()
        self._flush_deferred_deletes()
        self._hydrate_from_run(sid)
        self._prune_idle_runs()
        self.session_changed.emit(sid)
        self._refresh_context_usage()
        return True

    def persist_active(self) -> None:
        """将当前会话消息/技能写入 store（同步，供关闭/外部调用）。"""
        self.persist_active_now()

    def detach_session(self, *, persist: bool = True) -> None:
        """解除当前会话绑定（删除任务前应 persist=False）。"""
        sid = self._session_id
        if sid:
            self.stop_session(sid)
            self._pending_followup.pop(str(sid), None)
        if persist:
            self.persist_active_now()
        self._session_id = None
        self._is_draft = False
        self._pending_project_id = None
        self._pending_project_name = None
        self._pending_project_path = None
        self._messages = []
        self._title_locked = False
        self._clear_flat_stream()
        try:
            self._composer.set_busy(False)
        except Exception:
            pass
        self.busy_changed.emit(False)
        self._reset_plan_state()
        self._refresh_context_usage()
        self._emit_busy_sessions()

    def _apply_session_skill(self, skill_id: str | None) -> None:
        try:
            self._composer.set_active_skill(skill_id)
        except Exception:
            pass

    @staticmethod
    def _flush_deferred_deletes() -> None:
        """transcript clear 后尽快消化 DeferredDelete，减轻 remount 时峰值。"""
        try:
            QApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)
        except Exception:
            pass

    def _replay_messages(self, messages: list[dict[str, str]]) -> None:
        self._transcript.clear()
        self._flush_deferred_deletes()
        for msg in messages:
            role = str(msg.get("role") or "")
            content = str(msg.get("content") or "")
            if role == "user":
                self._transcript.append_user(content)
            elif role == "assistant" and content.strip():
                self._transcript.begin_assistant(thinking_mode=False)
                self._transcript.set_assistant_body(visible_assistant_text(content))
                self._transcript.end_assistant()

    def _replay_session(self, session: TaskSession) -> None:
        """优先回放 timeline；旧会话无 timeline 时退化为 messages。"""
        timeline = list(session.timeline or [])
        if timeline:
            self._transcript.load_timeline(timeline)
            return
        self._replay_messages(self._messages)

    def _persist_active(self) -> None:
        """防抖落盘：合并短时间内多次 persist，避免 UI 线程连写。"""
        self._persist_dirty = True
        if not self._persist_timer.isActive():
            self._persist_timer.start()

    def _flush_persist_active(self) -> None:
        if not self._persist_dirty:
            return
        self._persist_dirty = False
        self._persist_active_now()

    def persist_active_now(self) -> None:
        """立即落盘（停止/切会话等关键路径）。"""
        self._persist_timer.stop()
        self._persist_dirty = False
        self._persist_active_now()

    def _persist_active_now(self) -> None:
        if not self._session_id:
            self._refresh_context_usage()
            return
        session = self._store.get_session(self._session_id)
        if session is None:
            from datetime import datetime, timezone

            now = datetime.now(timezone.utc).isoformat()
            pid = (
                str(self._pending_project_id or "").strip()
                or "default"
            )
            session = TaskSession(
                id=self._session_id,
                project_id=pid,
                title=DEFAULT_SESSION_TITLE,
                created_at=now,
                updated_at=now,
                active_skill_id=None,
                messages=[],
                timeline=[],
            )
            preexisting = False
        else:
            preexisting = True

        new_messages = [
            {"role": m["role"], "content": m["content"]} for m in self._messages
        ]
        new_timeline = self._transcript.timeline_snapshot()
        try:
            skill_id = self._composer.active_skill_id()
        except Exception:
            skill_id = None
        new_title = session.title
        title_will_lock = False
        if not self._title_locked:
            first_user = next(
                (m["content"] for m in self._messages if m.get("role") == "user"),
                "",
            )
            if first_user.strip():
                new_title = title_from_user_text(first_user)
                title_will_lock = True

        if preexisting:
            old_messages = [
                {
                    "role": str(m.get("role") or ""),
                    "content": str(m.get("content") or ""),
                }
                for m in (session.messages or [])
                if isinstance(m, dict) and m.get("role") in {"user", "assistant"}
            ]
            old_plan = session.plan if isinstance(session.plan, dict) else None
            old_timeline = [
                dict(item)
                for item in (session.timeline or [])
                if isinstance(item, dict)
            ]
            timeline_unchanged = old_timeline == new_timeline
            if (
                not timeline_unchanged
                and not old_timeline
                and old_messages == new_messages
            ):
                # 旧会话无 timeline：浏览时由 messages 重建 UI，不算内容变更
                timeline_unchanged = True
            old_ask = (
                session.pending_ask
                if isinstance(session.pending_ask, dict)
                else None
            )
            new_ask = self._pending_ask if isinstance(self._pending_ask, dict) else None
            if (
                old_messages == new_messages
                and timeline_unchanged
                and session.active_skill_id == skill_id
                and session.title == new_title
                and bool(session.plan_mode) == bool(self._plan_mode)
                and str(session.plan_phase or "idle") == str(self._plan_phase or "idle")
                and old_plan == self._plan
                and old_ask == new_ask
            ):
                # 仅切换浏览：不落盘、不刷新 updated_at，避免列表乱序
                self._refresh_context_usage()
                return

        session.messages = new_messages
        session.timeline = new_timeline
        session.active_skill_id = skill_id
        session.title = new_title
        session.plan_mode = bool(self._plan_mode)
        session.plan_phase = str(self._plan_phase or "idle")
        session.plan = self._plan
        session.pending_ask = (
            dict(self._pending_ask) if isinstance(self._pending_ask, dict) else None
        )
        if title_will_lock:
            self._title_locked = True
        self._store.save_session(session)
        self.session_meta_changed.emit(session.id)
        self._refresh_context_usage()

    def _refresh_context_usage(self) -> None:
        """把当前对话窗口占用推到输入栏圆环。"""
        skill_chars = None
        try:
            extras = getattr(self._composer, "_usage_extras", None) or {}
            if "skill_chars" in extras:
                skill_chars = int(extras.get("skill_chars") or 0)
        except Exception:
            skill_chars = None
        try:
            kwargs: dict[str, Any] = {
                "history": list(self._messages),
                "system_extra_chars": self._last_system_extra_chars,
                "prefetch_chars": self._last_prefetch_chars,
                "attachment_chars": self._last_attachment_chars,
            }
            if skill_chars is not None:
                kwargs["skill_chars"] = skill_chars
            self._composer.set_context_usage(**kwargs)
        except Exception:
            pass

    def _build_user_context_block(
        self, paths: list[str], *, project_root: str | None = None
    ) -> tuple[str, int]:
        """读取 composer @ 上下文文件/文件夹，打包为系统块。"""
        from components.test_mgmt.test_mgmt_project_fs import pack_folder_context

        cleaned = [str(p).strip() for p in (paths or []) if str(p).strip()]
        if not cleaned:
            return "", 0
        root = project_root or self._resolve_project_root()
        lines: list[str] = ["# User Selected Context", ""]
        budget = 24_000
        used = 0
        for raw in cleaned:
            p = Path(raw)
            is_dir = False
            try:
                is_dir = p.is_dir()
            except OSError:
                is_dir = False
            if is_dir:
                header = f"## `{raw}/`"
                body = pack_folder_context(root, raw)
            else:
                header = f"## `{raw}`"
                body = ""
                if root:
                    try:
                        rel = str(Path(raw).resolve().relative_to(Path(root).resolve()))
                    except ValueError:
                        rel = Path(raw).name
                    result = read_project_file(root, rel, max_chars=8000)
                    if result.ok and result.text:
                        body = result.text
                    else:
                        try:
                            body = Path(raw).read_text(encoding="utf-8")[:8000]
                        except OSError:
                            body = f"（无法读取：{result.error or '文件不可用'}）"
                else:
                    try:
                        body = Path(raw).read_text(encoding="utf-8")[:8000]
                    except OSError as exc:
                        body = f"（无法读取：{exc}）"
            chunk = f"{header}\n\n{body}".strip()
            if used + len(chunk) > budget:
                remain = max(0, budget - used - len(header) - 4)
                if remain > 0:
                    chunk = f"{header}\n\n{body[:remain]}\n…（已截断）"
                else:
                    lines.append("…（上下文预算已满）")
                    break
            lines.extend([chunk, ""])
            used += len(chunk)
        block = "\n".join(lines).strip()
        return block, len(block)

    def _on_model_selected(self, model: str) -> None:
        chosen = str(model or "").strip()
        self._preferred_model = chosen or None
        self._refresh_model_label(active_model=chosen)

    def _apply_preferred_model(self, config: dict[str, Any]) -> dict[str, Any]:
        out = dict(config)
        if self._preferred_model:
            out[MODEL_KEY] = self._preferred_model
        return out

    def _agent_tools_for_config(self, config: dict[str, Any], *, planning: bool) -> list[dict[str, Any]] | None:
        if planning:
            return None
        # 默认关闭原生 FC，直至流式累积集成测试绿灯后再允许配置开启
        use_native = config.get("use_native_tools")
        if use_native is True:
            return list(AGENT_OPENAI_TOOLS)
        return None

    def regenerate_assistant(self, assistant_item_id: str) -> None:
        """重新生成：移除该助手回复并复用前一条用户消息。"""
        if self._busy:
            return
        user_text, attach_paths = self._transcript.prepare_regenerate(str(assistant_item_id))
        if not user_text:
            return
        self._messages = self._transcript.messages_snapshot()
        self._persist_active()
        self._refresh_context_usage()
        self.submit(user_text, attach_paths)

    def retry_error(self, error_item_id: str) -> None:
        """错误气泡重试：优先走 regenerate；无助手气泡则复用上一轮用户消息。"""
        if self._busy:
            return
        eid = str(error_item_id or "").strip()
        items = list(getattr(self._transcript, "_items", []) or [])
        err_idx = next((i for i, it in enumerate(items) if it.id == eid), -1)
        if err_idx < 0:
            for i in range(len(items) - 1, -1, -1):
                if items[i].kind == "error":
                    err_idx = i
                    break
        if err_idx < 0:
            return
        assistant_id = None
        user_id = None
        user_text = ""
        attach_paths: list[str] = []
        for j in range(err_idx - 1, -1, -1):
            prev = items[j]
            if prev.kind == "assistant" and assistant_id is None:
                assistant_id = prev.id
            if prev.kind == "user":
                user_id = prev.id
                user_text = str(prev.body or "").strip()
                meta = prev.meta or {}
                raw_paths = meta.get("attachment_paths") or []
                if isinstance(raw_paths, list):
                    attach_paths = [str(p) for p in raw_paths if str(p).strip()]
                break
        if assistant_id:
            self.regenerate_assistant(assistant_id)
            return
        if not user_id or not user_text:
            return
        self._transcript.truncate_from_user(str(user_id))
        self._messages = self._transcript.messages_snapshot()
        self._persist_active()
        self._refresh_context_usage()
        self.submit(user_text, attach_paths)

    def edit_user_turn(self, user_item_id: str, text: str) -> None:
        """编辑用户消息：截断该轮及之后，回填后自动提交（忙时入队）。"""
        self._transcript.truncate_from_user(str(user_item_id))
        self._messages = self._transcript.messages_snapshot()
        prompt = str(text or "")
        try:
            self._composer.set_prompt_text(prompt)
        except Exception:
            pass
        self._persist_active()
        self._refresh_context_usage()
        if prompt.strip():
            self.submit(prompt, [])

    def accept_write_step(self, step_item_id: str) -> None:
        item = self._transcript.get_item(str(step_item_id))
        if item is None:
            return
        meta = dict(item.meta or {})
        if meta.get("write_accepted") or meta.get("write_rejected"):
            return
        root = self._resolve_project_root()
        stage_id = str(meta.get("stage_id") or "").strip()
        if not root or not stage_id:
            self._transcript.append_notice("无法接受：缺少项目路径或暂存 id", title="写入")
            return
        committed, err = commit_staged_write(root, stage_id)
        if committed is None:
            self._transcript.append_notice(err or "接受失败", title="写入")
            return
        meta["write_accepted"] = True
        meta["write_rejected"] = False
        meta["pending_review"] = False
        meta["paths"] = [committed]
        meta.pop("prev_text", None)
        meta.pop("new_text", None)
        self._transcript.update_item(
            str(step_item_id),
            meta=meta,
            body=f"已接受并落盘 · {committed}",
            summary="已接受",
        )
        self._transcript.append_notice(f"已接受 {Path(committed).name}", title="写入")
        self._persist_active()
        try:
            self._transcript.refresh_explored_review_counts()
        except Exception:
            pass
        try:
            self.preview_file_requested.emit(committed)
        except Exception:
            pass

    def accept_all_pending_writes(self) -> None:
        ids = [
            item.id
            for item in list(self._transcript._items)
            if item.kind == "step"
            and (item.meta or {}).get("pending_review")
            and not (item.meta or {}).get("write_accepted")
            and not (item.meta or {}).get("write_rejected")
        ]
        for sid in ids:
            self.accept_write_step(sid)

    def reject_all_pending_writes(self) -> None:
        ids = [
            item.id
            for item in list(self._transcript._items)
            if item.kind == "step"
            and (item.meta or {}).get("pending_review")
            and not (item.meta or {}).get("write_rejected")
        ]
        for sid in ids:
            self.reject_write_step(sid)

    def reject_write_step(self, step_item_id: str) -> None:
        # Wave1：生成中也允许审阅拒绝写入（与 accept 一致）
        item = self._transcript.get_item(str(step_item_id))
        if item is None:
            return
        meta = dict(item.meta or {})
        if meta.get("write_rejected"):
            return
        root = self._resolve_project_root()
        stage_id = str(meta.get("stage_id") or "").strip()
        rel_path = str(meta.get("rel_path") or meta.get("write_path") or "").strip()
        if not root:
            self._transcript.append_notice("无法还原：缺少项目路径", title="写入")
            return
        if stage_id:
            restored, err, info = reject_staged_write(root, stage_id)
            if restored is None and err:
                self._transcript.append_notice(err or "拒绝失败", title="写入")
                return
            action = str((info or {}).get("action") or "discard")
            label = {
                "deleted": "已拒绝并删除新建",
                "restored": "已拒绝并还原",
                "discard": "已拒绝并丢弃暂存",
            }.get(action, "已拒绝")
            meta["write_rejected"] = True
            meta["write_accepted"] = False
            meta["pending_review"] = False
            meta.pop("prev_text", None)
            meta.pop("new_text", None)
            hint = restored or rel_path
            self._transcript.update_item(
                str(step_item_id),
                meta=meta,
                body=f"{label} · {hint}",
                summary=label,
            )
            self._transcript.append_notice(
                f"{label} {Path(str(hint)).name if hint else ''}".strip(),
                title="写入",
            )
            self._persist_active()
            try:
                self._transcript.refresh_explored_review_counts()
            except Exception:
                pass
            if action == "restored" and restored:
                try:
                    self.preview_file_requested.emit(restored)
                except Exception:
                    pass
            return

        # 兼容旧会话：无 stage_id 时回退 prev_text（可能截断）
        prev_text = str(meta.get("prev_text") or "")
        if not rel_path:
            self._transcript.append_notice("无法还原：缺少文件路径", title="写入")
            return
        try:
            if Path(rel_path).is_absolute():
                try:
                    rel_path = str(
                        Path(rel_path).resolve().relative_to(Path(root).resolve())
                    )
                except ValueError:
                    rel_path = Path(rel_path).name
        except OSError:
            pass
        is_new = not prev_text and bool(meta.get("is_new", True))
        if is_new and not prev_text:
            from components.test_mgmt.test_mgmt_project_fs import delete_project_file

            deleted, err = delete_project_file(root, rel_path)
            if deleted is None and err and "不存在" not in err:
                self._transcript.append_notice(err or "删除失败", title="写入")
                return
            meta["write_rejected"] = True
            meta["write_accepted"] = False
            meta.pop("prev_text", None)
            meta.pop("new_text", None)
            self._transcript.update_item(
                str(step_item_id),
                meta=meta,
                body=f"已拒绝并删除新建 · {rel_path}",
                summary="已拒绝并删除新建",
            )
            self._transcript.append_notice(f"已删除 {Path(rel_path).name}", title="写入")
            self._persist_active()
            return
        restored, err = write_project_text(root, rel_path, prev_text, overwrite=True)
        if restored is None:
            self._transcript.append_notice(err or "还原失败", title="写入")
            return
        meta["write_rejected"] = True
        meta["write_accepted"] = False
        meta.pop("prev_text", None)
        meta.pop("new_text", None)
        self._transcript.update_item(
            str(step_item_id),
            meta=meta,
            body=f"已还原 · {restored}",
            summary="已拒绝并还原",
        )
        self._transcript.append_notice(f"已还原 {Path(restored).name}", title="写入")
        self._persist_active()
        try:
            self.preview_file_requested.emit(restored)
        except Exception:
            pass

    def _resolve_project_root(self, session_id: str | None = None) -> str | None:
        """当前会话/草稿（或指定会话）的本机项目根目录。"""
        sid = str(session_id or self._session_id or "").strip()
        run = self._runs.get(sid) if sid else None
        if run is not None and isinstance(run.submit_ctx, dict):
            ctx_root = str(run.submit_ctx.get("root") or "").strip()
            if ctx_root and normalize_root(ctx_root) is not None:
                return str(normalize_root(ctx_root))
        if not sid or sid == str(self._session_id or ""):
            path = self._pending_project_path
            if path and normalize_root(path) is not None:
                return str(normalize_root(path))
        if sid:
            session = self._store.get_session(sid)
            if session is not None:
                project = self._store.get_project(session.project_id)
                if project is not None and project.path:
                    root = normalize_root(project.path)
                    if root is not None:
                        if sid == str(self._session_id or ""):
                            self._pending_project_path = str(root)
                        return str(root)
        return None

    def _build_project_workspace_block(
        self,
        user_prompt: str,
        *,
        config: dict[str, Any] | None = None,
    ) -> tuple[str, list[str]]:
        """同步预读（测试/兼容）；正式 submit 走后台 PrepareTask。"""
        from components.test_mgmt.test_mgmt_project_prefetch import prefetch_project_files

        root = self._resolve_project_root()
        if not root:
            return "", []
        try:
            paths, block = prefetch_project_files(
                root,
                user_prompt,
                history=self._messages,
                config=config,
                use_llm_planner=True,
                cancelled=self._cancelled_prefetch,
            )
        except Exception:
            return "", []
        return block, paths

    def _cancelled_prefetch(self) -> bool:
        return (not self._signals_alive) or (not self._busy)

    def _bump_run_id(self) -> int:
        self._run_id_seq += 1
        self._run_id = self._run_id_seq
        return self._run_id

    def _is_active_run(self, run_id: int) -> bool:
        """指定 run_id 是否仍为对应会话的有效 busy run。"""
        if not self._signals_alive:
            return False
        run = self._find_run_by_run_id(run_id)
        if run is not None:
            return bool(run.busy) and int(run.run_id) == int(run_id)
        return (
            self._busy
            and int(run_id) == int(self._run_id)
        )

    def submit(self, text: str, paths: list[str] | None = None) -> None:
        prompt = str(text or "").strip()
        file_paths = [str(p) for p in (paths or []) if str(p).strip()]
        names = [Path(p).name for p in file_paths]
        if not prompt and not names:
            return

        if self._busy:
            sid = str(self._session_id or "").strip()
            if not sid:
                return
            self._pending_followup[sid] = {
                "text": prompt,
                "paths": list(file_paths),
            }
            self._transcript.append_notice("已排队下一条消息", title="排队")
            try:
                self._composer.clear_after_submit()
            except Exception:
                pass
            return

        if self._count_busy_runs() >= MAX_PARALLEL_SESSION_RUNS:
            self._transcript.append_notice(
                f"已有 {MAX_PARALLEL_SESSION_RUNS} 路生成进行中，请稍后再试。",
                title="并发上限",
            )
            return

        execute_submit = bool(self._execute_submit)
        self._execute_submit = False

        planning = bool(self._plan_mode) and not execute_submit
        if planning:
            self._set_plan_phase("planning")
            self._awaiting_plan_result = True
        else:
            self._awaiting_plan_result = False

        self.ensure_active_session()
        if not self._session_id:
            self._awaiting_plan_result = False
            if planning:
                self._set_plan_phase("idle")
            return

        config = self._apply_preferred_model(dict(load_deepseek_config()))
        api_key = str(config.get(API_KEY_KEY, "")).strip()
        if not api_key:
            self._awaiting_plan_result = False
            if planning:
                self._set_plan_phase("idle")
            self._transcript.set_error(
                "未配置 API Key，请在 config/xiaotai_config.json 的 credentials 中填写。"
            )
            return

        attach_line = f"[附件: {', '.join(names)}]" if names else ""
        display_prompt = prompt
        user_lead = (
            f"{prompt}\n{attach_line}".strip()
            if prompt and attach_line
            else (prompt or attach_line)
        )

        skill_id = None
        try:
            skill_id = self._composer.active_skill_id()
        except Exception:
            skill_id = None

        context_paths: list[str] = []
        try:
            context_paths = list(self._composer.context_paths())
        except Exception:
            context_paths = []

        run_id = self._bump_run_id()
        self._cancel_task()
        self._cancel_prepare()
        sid = self._session_id
        run = self._ensure_run(sid)
        run.run_id = run_id
        run.awaiting_plan_result = bool(self._awaiting_plan_result)
        self._bind_chat_signals(run)
        self._set_session_busy(sid, True)
        self._assistant_buffer = ""
        self._thinking_buffer = ""
        self._answer_started = False
        run.assistant_buffer = ""
        run.thinking_buffer = ""
        run.answer_started = False

        self._transcript.append_user(
            display_prompt,
            names,
            attachment_paths=file_paths,
            skill_id=skill_id,
        )

        self._attach_step_id = None
        self._prefetch_step_id = None
        if file_paths:
            attach_step = self._transcript.begin_step(
                "解析附件",
                tool=STEP_TOOL_ATTACH,
                summary=format_tool_running_summary(
                    STEP_TOOL_ATTACH, {"count": len(file_paths)}
                ),
                args_preview=format_tool_args_preview(
                    STEP_TOOL_ATTACH, {"count": len(file_paths)}
                ),
            )
            self._attach_step_id = attach_step.id
            self._transcript.set_turn_status(
                "解析附件", phase="tools", hint=f"{len(file_paths)} 个文件"
            )

        root = self._resolve_project_root()
        if root:
            prefetch_step = self._transcript.begin_step(
                "读取项目文件",
                tool=STEP_TOOL_PREFETCH,
                summary=format_tool_running_summary(
                    STEP_TOOL_PREFETCH, {"root": root}
                ),
                args_preview=format_tool_args_preview(
                    STEP_TOOL_PREFETCH, {"root": root}
                ),
            )
            self._prefetch_step_id = prefetch_step.id
            self._transcript.set_turn_status(
                "预读项目", phase="tools", hint=Path(root).name or root
            )

        self._composer.clear_after_submit()

        self._submit_ctx = {
            "run_id": run_id,
            "prompt": prompt,
            "attach_line": attach_line,
            "user_lead": user_lead,
            "file_paths": file_paths,
            "context_paths": context_paths,
            "skill_id": skill_id,
            "planning": planning,
            "config": config,
            "root": root,
            "session_id": sid,
        }
        run.submit_ctx = dict(self._submit_ctx)
        run.attach_step_id = self._attach_step_id
        run.prefetch_step_id = self._prefetch_step_id

        self._prepare_task = TestMgmtPrepareTask(
            run_id=run_id,
            file_paths=file_paths,
            project_root=root,
            user_prompt=prompt or attach_line,
            history=list(self._messages),
            config=config,
            exclude_paths=list(context_paths or []),
            cancelled=lambda rid=run_id, s=sid: (
                (not self._signals_alive)
                or (not self._is_active_run(rid))
            ),
            signals=self._prepare_signals,
        )
        run.prepare_task = self._prepare_task
        self._pool.start(self._prepare_task)

    def _on_prepare_finished(self, run_id: int, result: object) -> None:
        if not self._is_active_run(run_id):
            return
        run = self._find_run_by_run_id(run_id)
        fg = self._is_foreground_run(run)
        data = result if isinstance(result, dict) else {}
        ctx = dict(
            (run.submit_ctx if run and run.submit_ctx else None)
            or self._submit_ctx
            or {}
        )
        if int(ctx.get("run_id") or 0) != int(run_id):
            return

        extract_results = list(data.get("extract_results") or [])
        extract_notes = list(data.get("extract_notes") or [])
        project_block = str(data.get("project_block") or "")
        prefetched = [str(p) for p in (data.get("prefetched") or []) if str(p).strip()]
        root = str(data.get("project_root") or ctx.get("root") or "")

        if fg:
            self._last_prefetch_chars = len(project_block)
            attach_block = build_attachment_text_block(extract_results)
            self._last_attachment_chars = len(attach_block)

            if self._attach_step_id:
                note_body = "\n".join(
                    str(n).strip() for n in extract_notes if str(n).strip()
                )
                paths = list(ctx.get("file_paths") or [])
                self._transcript.complete_step(
                    self._attach_step_id,
                    body=note_body or f"已处理 {len(paths)} 个附件",
                    paths=paths,
                    summary=step_summary_from_paths(paths),
                    status="done",
                )
                self._attach_step_id = None

            if self._prefetch_step_id:
                if project_block or prefetched:
                    body_lines = [f"项目目录：{root}"] if root else []
                    if prefetched:
                        body_lines.append(f"预读 {len(prefetched)} 个文件")
                        body_lines.extend(f"- {p}" for p in prefetched)
                    self._transcript.complete_step(
                        self._prefetch_step_id,
                        body="\n".join(body_lines) or "预读完成",
                        paths=prefetched,
                        summary=step_summary_from_paths(prefetched)
                        if prefetched
                        else "目录树已载入",
                        status="done",
                    )
                else:
                    self._transcript.complete_step(
                        self._prefetch_step_id,
                        body=(
                            f"已载入项目目录：{root}（无额外预读文件）"
                            if root
                            else "无项目目录"
                        ),
                        paths=[],
                        summary="目录树已载入",
                        status="done",
                    )
                self._prefetch_step_id = None

            self._prepare_task = None
        else:
            if run is not None:
                run.prepare_task = None
                run.attach_step_id = None
                run.prefetch_step_id = None

        self._start_chat_after_prepare(
            ctx,
            extract_results=extract_results,
            project_block=project_block,
            run=run,
        )

    def _on_prepare_error(self, run_id: int, message: str) -> None:
        if not self._is_active_run(run_id):
            return
        run = self._find_run_by_run_id(run_id)
        fg = self._is_foreground_run(run)
        sid = run.session_id if run else (self._session_id or "")
        if fg:
            self._prepare_task = None
            self._awaiting_plan_result = False
            if (self._submit_ctx or {}).get("planning"):
                self._set_plan_phase("idle")
            self._transcript.fail_running_steps(reason="预处理失败")
            self._transcript.set_error(str(message or "预处理失败"))
            self._attach_step_id = None
            self._prefetch_step_id = None
            self._submit_ctx = None
            self._set_session_busy(sid, False)
            self._persist_active()
        elif run is not None:
            run.prepare_task = None
            run.submit_ctx = None
            self._set_session_busy(sid, False)
            self.session_meta_changed.emit(sid)

    def _start_chat_after_prepare(
        self,
        ctx: dict[str, Any],
        *,
        extract_results: list,
        project_block: str,
        run: SessionRun | None = None,
    ) -> None:
        run_id = int(ctx.get("run_id") or 0)
        if not self._is_active_run(run_id):
            return
        if run is None:
            run = self._find_run_by_run_id(run_id)
        fg = self._is_foreground_run(run)
        sid = (
            (run.session_id if run else "")
            or str(ctx.get("session_id") or "")
            or (self._session_id or "")
        )

        prompt = str(ctx.get("prompt") or "")
        attach_line = str(ctx.get("attach_line") or "")
        user_lead = str(ctx.get("user_lead") or "")
        skill_id = ctx.get("skill_id")
        planning = bool(ctx.get("planning"))
        config = self._apply_preferred_model(dict(ctx.get("config") or {}))
        context_paths = list(ctx.get("context_paths") or [])
        root = str(ctx.get("root") or "")

        body_block = build_attachment_text_block(extract_results)
        user_context_block, user_ctx_chars = self._build_user_context_block(
            context_paths, project_root=root or None
        )
        if fg:
            self._last_context_file_chars = user_ctx_chars
            try:
                if hasattr(self._composer, "_usage_extras"):
                    self._composer._usage_extras["context_file_chars"] = int(
                        user_ctx_chars
                    )
            except Exception:
                pass
            self._last_system_extra_chars = user_ctx_chars
            self._refresh_context_usage()
        api_text = user_lead
        if body_block:
            api_text = f"{user_lead}\n\n{body_block}".strip() if user_lead else body_block

        history_text = history_text_for_user_turn(prompt or attach_line, extract_results)
        if not history_text:
            history_text = user_lead or "（空消息）"

        has_images = any(r.ok and r.image_data_url for r in extract_results)
        if has_images and not str(config.get(VISION_MODEL_KEY, "") or "").strip():
            if fg:
                self._awaiting_plan_result = False
                if planning:
                    self._set_plan_phase("idle")
                self._transcript.fail_running_steps(reason="配置缺失")
                self._transcript.set_error(
                    "已附加图片，但未配置视觉模型（vision_model）。请配置 qwen-vl 或去掉图片附件。"
                )
                self._attach_step_id = None
                self._prefetch_step_id = None
                self._submit_ctx = None
                self._set_session_busy(sid, False)
                self._persist_active()
            elif run is not None:
                run.submit_ctx = None
                self._set_session_busy(sid, False)
            return

        if not has_images:
            config[THINKING_ENABLED_KEY] = True
        config = apply_vision_model_if_needed(config, has_images=has_images)

        system_prompt = TEST_MGMT_SYSTEM_PROMPT
        if skill_id:
            packed = pack_skill_context(str(skill_id))
            if fg:
                try:
                    self._composer.set_context_usage(skill_chars=len(packed or ""))
                except Exception:
                    pass
            if packed:
                system_prompt = (
                    f"{TEST_MGMT_SYSTEM_PROMPT}\n\n# Active Skill\n\n{packed}"
                )
        if project_block:
            system_prompt = f"{system_prompt}\n\n{project_block}"
        project_root = root or self._resolve_project_root()
        rules = ""
        try:
            from components.test_mgmt.test_mgmt_rules import load_project_rules

            rules = load_project_rules(project_root)
        except Exception:
            rules = ""
        if rules:
            system_prompt = f"{system_prompt}\n\n# Project Rules\n\n{rules}"
        if user_context_block:
            system_prompt = f"{system_prompt}\n\n{user_context_block}"
        if self._ask_mode and not planning:
            system_prompt = (
                f"{system_prompt}\n\n# Ask Mode\n只读，禁止写文件/删除/shell。"
            )
        if planning:
            system_prompt = f"{system_prompt}\n\n{PLAN_SYSTEM_EXTRA}"
        elif fg and self._plan_phase in {"executing", "awaiting_choice"} and self._plan:
            system_prompt = (
                f"{system_prompt}\n\n{format_approved_plan_block(self._plan)}"
                f"\n\n{EXECUTE_ASK_SYSTEM_EXTRA}"
            )
        if not planning:
            system_prompt = f"{system_prompt}\n\n{AGENT_TOOLS_SYSTEM_EXTRA}"

        # 消息列表：前台用 flat；后台用 run.messages_snapshot / store
        if fg:
            messages = self._messages
        else:
            if run is not None and run.messages_snapshot:
                messages = list(run.messages_snapshot)
            else:
                session = self._store.get_session(sid) if sid else None
                messages = [
                    {
                        "role": str(m.get("role")),
                        "content": str(m.get("content", "")),
                    }
                    for m in ((session.messages if session else []) or [])
                    if isinstance(m, dict) and m.get("role") in {"user", "assistant"}
                ]

        was_empty = not messages
        messages.append({"role": "user", "content": history_text})
        messages = trim_messages(messages)
        if fg:
            self._messages = messages
            if was_empty and not self._title_locked:
                self._persist_active()
        else:
            if run is not None:
                run.messages_snapshot = list(messages)
            self._persist_session_messages(sid, messages)

        request_messages: list[dict[str, Any]] = build_openai_messages(
            system_prompt=system_prompt,
            history=messages[:-1],
            user_prompt=api_text,
        )
        multimodal = build_multimodal_user_content(api_text, extract_results)
        if request_messages and request_messages[-1].get("role") == "user":
            request_messages[-1]["content"] = multimodal
        elif multimodal:
            request_messages.append({"role": "user", "content": multimodal})

        thinking_mode = not has_images
        if run is not None:
            run.assistant_buffer = ""
            run.thinking_buffer = ""
            run.answer_started = False
            run.tool_round = 0
            run.turn_artifact_paths = []
            run.agent_api_messages = list(request_messages)
            run.agent_config = dict(config)
            run.thinking_mode = thinking_mode
            run.awaiting_plan_result = bool(planning)

        if fg:
            self._assistant_buffer = ""
            self._thinking_buffer = ""
            self._answer_started = False
            self._tool_round = 0
            self._turn_artifact_paths = []
            self._turn_exec_tools = []
            self._turn_exec_ok_tools = []
            self._agent_api_messages = list(request_messages)
            self._agent_config = dict(config)
            self._thinking_mode = thinking_mode
            if self._thinking_mode:
                self._transcript.clear_turn_status()
            else:
                self._transcript.set_turn_status(
                    "生成回复中",
                    phase="running",
                    hint="你尽管天马行空，琐碎的活交给我",
                )
            self._transcript.begin_assistant(thinking_mode=self._thinking_mode)
            self._refresh_model_label(active_model=str(config.get(MODEL_KEY, "") or ""))

        chat_tools = self._agent_tools_for_config(config, planning=planning)
        signals = (
            self._bind_chat_signals(run)
            if run is not None
            else self._signals
        )
        if fg:
            self._cancel_task()
        elif run is not None and run.task is not None:
            try:
                run.task.cancel()
            except Exception:
                pass
            run.task = None
        task = DeepSeekChatTask(
            request_messages,
            config=config,
            signals=signals,
            run_id=run_id,
            tools=chat_tools,
        )
        if run is not None:
            run.task = task
        if fg:
            self._task = task
        self._pool.start(task)

    def _persist_session_messages(
        self, session_id: str, messages: list[dict[str, str]]
    ) -> None:
        sid = str(session_id or "").strip()
        if not sid:
            return
        session = self._store.get_session(sid)
        if session is None:
            return
        session.messages = [
            {"role": m["role"], "content": m["content"]} for m in messages
        ]
        if session.title == DEFAULT_SESSION_TITLE:
            first_user = next(
                (m["content"] for m in messages if m.get("role") == "user"),
                "",
            )
            if first_user.strip():
                session.title = title_from_user_text(first_user)
        self._store.save_session(session)
        self.session_meta_changed.emit(sid)

    def stop(self) -> None:
        """停止前台会话生成。"""
        sid = self._session_id
        if sid:
            self.stop_session(sid)
            return
        try:
            from components.test_mgmt.test_mgmt_agent_tools import request_shell_kill

            request_shell_kill()
        except Exception:
            pass
        self._bump_run_id()
        self._cancel_prepare()
        self._cancel_task()
        self._transcript.fail_running_steps(reason="已停止")
        self._transcript.clear_turn_status()
        if not self._busy:
            return
        self._finish_stop_foreground()

    def stop_and_submit(self, text: str, paths: list[str] | None = None) -> None:
        """停止当前生成、清空排队，并立即提交草稿。"""
        sid = str(self._session_id or "").strip()
        if sid:
            self._pending_followup.pop(sid, None)
        self.stop()
        prompt = str(text or "").strip()
        file_paths = [str(p) for p in (paths or []) if str(p).strip()]
        if not prompt and not file_paths:
            return
        self.submit(prompt, file_paths)

    def _drain_pending_followup(self) -> None:
        """前台空闲后自动提交排队的下一条（每会话最多 1 条）。"""
        if not getattr(self, "_signals_alive", True):
            return
        if self._busy:
            return
        sid = str(self._session_id or "").strip()
        if not sid:
            return
        payload = self._pending_followup.pop(sid, None)
        if not payload or not isinstance(payload, dict):
            return
        text = str(payload.get("text") or "")
        paths = [str(p) for p in (payload.get("paths") or []) if str(p).strip()]
        if not text.strip() and not paths:
            return
        self.submit(text, paths)

    def stop_session(self, session_id: str) -> None:
        """只停止指定会话的生成；不影响其它并行 run。"""
        sid = str(session_id or "").strip()
        if not sid:
            return
        run = self._runs.get(sid)
        fg = sid == self._session_id
        if fg:
            try:
                from components.test_mgmt.test_mgmt_agent_tools import request_shell_kill

                request_shell_kill()
            except Exception:
                pass
            # 使该会话旧 run 失效（兼容手动设置 _run_id 的路径）
            current = max(
                int(self._run_id_seq or 0),
                int(self._run_id or 0),
                int(run.run_id if run is not None else 0),
            )
            self._run_id_seq = current + 1
            self._run_id = self._run_id_seq
            if run is not None:
                run.run_id = self._run_id_seq
            self._cancel_prepare()
            self._cancel_task()
            self._transcript.fail_running_steps(reason="已停止")
            self._transcript.clear_turn_status()
            if not self._busy and (run is None or not run.busy):
                return
            self._finish_stop_foreground()
            return

        if run is None or not run.busy:
            return
        # 后台：取消任务并落盘部分内容
        current = max(
            int(self._run_id_seq or 0),
            int(run.run_id or 0),
        )
        self._run_id_seq = current + 1
        run.run_id = self._run_id_seq
        if run.prepare_task is not None:
            try:
                run.prepare_task.cancel()
            except Exception:
                pass
            run.prepare_task = None
        if run.task is not None:
            try:
                run.task.cancel()
            except Exception:
                pass
            run.task = None
        content = strip_duplicated_reasoning(
            run.assistant_buffer, run.thinking_buffer
        ).strip()
        visible = visible_assistant_text(content) if content else ""
        messages = list(run.messages_snapshot)
        if visible:
            messages.append({"role": "assistant", "content": visible})
            messages = trim_messages(messages)
            self._persist_session_messages(sid, messages)
            self._append_bg_timeline(sid, thinking=run.thinking_buffer, assistant=visible)
        self._set_session_busy(sid, False)
        self.session_meta_changed.emit(sid)

    def _finish_stop_foreground(self) -> None:
        content = strip_duplicated_reasoning(
            self._assistant_buffer, self._thinking_buffer
        ).strip()
        if self._awaiting_plan_result:
            self._awaiting_plan_result = False
            if content:
                plan = parse_plan_from_assistant_text(content)
                display = strip_plan_json_fence(content)
                self._transcript.set_assistant_body(display or content)
                self._transcript.end_assistant()
                self._messages.append(
                    {"role": "assistant", "content": display or content}
                )
                self._messages = trim_messages(self._messages)
                self._plan = plan
                self._set_plan_phase("ready")
                self.plan_updated.emit(self._plan)
            else:
                self._transcript.append_notice("已停止生成。", title="已停止")
                self._set_plan_phase("idle")
        elif content or self._thinking_buffer.strip():
            visible = visible_assistant_text(content) if content else ""
            if visible:
                self._transcript.set_assistant_body(visible)
            self._transcript.end_assistant()
            if visible:
                self._messages.append({"role": "assistant", "content": visible})
                self._messages = trim_messages(self._messages)
        else:
            self._transcript.append_notice("已停止生成。", title="已停止")
        self._assistant_buffer = ""
        self._thinking_buffer = ""
        self._answer_started = False
        self._submit_ctx = None
        self._attach_step_id = None
        self._prefetch_step_id = None
        self._agent_api_messages = []
        self._tool_round = 0
        sid = self._session_id or ""
        if sid:
            self._set_session_busy(sid, False)
        else:
            self._set_busy(False)
        self._persist_active()

    def _append_bg_timeline(
        self,
        session_id: str,
        *,
        thinking: str = "",
        assistant: str = "",
    ) -> None:
        sid = str(session_id or "").strip()
        if not sid:
            return
        session = self._store.get_session(sid)
        if session is None:
            return
        items = deserialize_timeline(list(session.timeline or []))
        if str(thinking or "").strip():
            items.append(
                TimelineItem(
                    id=new_item_id(),
                    kind="thinking",
                    status="done",
                    title="深度思考",
                    body=str(thinking),
                    meta={"collapsed": True},
                )
            )
        if str(assistant or "").strip():
            items.append(
                TimelineItem(
                    id=new_item_id(),
                    kind="assistant",
                    status="done",
                    title="助手",
                    body=str(assistant),
                    meta={},
                )
            )
        session.timeline = serialize_timeline(items)
        self._store.save_session(session)

    def _cancel_prepare(self) -> None:
        task = self._prepare_task
        self._prepare_task = None
        if task is not None:
            try:
                task.cancel()
            except Exception:
                pass

    def _cancel_task(self) -> None:
        task = self._task
        self._task = None
        if task is not None:
            try:
                task.cancel()
            except Exception:
                pass

    def _display_assistant(self, *, strip: bool | None = None) -> None:
        """刷新 transcript 缓冲；剥离/可见化在 transcript ``_flush_live`` 执行。

        ``strip`` 保留参数以兼容调用方，流式路径不再每 token 做全文剥离。
        """
        del strip  # flush 时按 thinking 缓冲决定是否剥离
        if not self._assistant_buffer.strip() and not self._answer_started:
            return
        self._transcript.set_assistant_body(self._assistant_buffer)

    def _on_thinking_chunk(self, text: str) -> None:
        """兼容共享 signals / 单测：作用于前台会话。"""
        sid = self._session_id
        if sid:
            self._on_thinking_chunk_for(sid, text)
            return
        if not self._busy or not self._signals_alive:
            return
        chunk = str(text or "")
        if not chunk:
            return
        self._thinking_buffer = append_bounded(
            self._thinking_buffer, chunk, self.MAX_THINKING_CHARS
        )
        self._transcript.set_thinking_body(self._thinking_buffer)
        if self._answer_started or self._assistant_buffer.strip():
            self._display_assistant(strip=True)

    def _on_thinking_chunk_for(self, session_id: str, text: str) -> None:
        self._stream_to_run(session_id, kind="thinking_chunk", text=text)

    def _on_thinking_final(self, text: str) -> None:
        sid = self._session_id
        if sid:
            self._on_thinking_final_for(sid, text)
            return
        if not self._busy or not self._signals_alive:
            return
        body = str(text or "")
        if not body.strip():
            return
        if len(body) > self.MAX_THINKING_CHARS:
            body = body[-self.MAX_THINKING_CHARS :]
        if len(body) >= len(self._thinking_buffer):
            self._thinking_buffer = body
            self._transcript.set_thinking_body(self._thinking_buffer)
            if self._answer_started or self._assistant_buffer.strip():
                self._display_assistant(strip=True)

    def _on_thinking_final_for(self, session_id: str, text: str) -> None:
        self._stream_to_run(session_id, kind="thinking_final", text=text)

    def _on_chunk(self, text: str) -> None:
        sid = self._session_id
        if sid:
            self._on_chunk_for(sid, text)
            return
        if not self._busy or not self._signals_alive:
            return
        chunk = str(text or "")
        if not chunk:
            return
        self._answer_started = True
        self._assistant_buffer = append_bounded(
            self._assistant_buffer, chunk, self.MAX_ASSISTANT_CHARS
        )
        self._display_assistant()

    def _on_chunk_for(self, session_id: str, text: str) -> None:
        self._stream_to_run(session_id, kind="chunk", text=text)

    def _on_finished(self, full_text: str) -> None:
        sid = self._session_id
        if sid:
            self._on_finished_for(sid, full_text)
            return
        self._on_finished_legacy(full_text)

    def _on_finished_for(self, session_id: str, full_text: str) -> None:
        run = self._runs.get(str(session_id or ""))
        if run is None or not run.busy or not self._signals_alive:
            return
        fg = self._is_foreground_run(run)
        if fg:
            # 同步 flat 后走原有前台完成逻辑
            self._task = run.task
            self._assistant_buffer = run.assistant_buffer
            self._thinking_buffer = run.thinking_buffer
            self._answer_started = run.answer_started
            self._agent_api_messages = list(run.agent_api_messages)
            self._agent_config = dict(run.agent_config)
            self._tool_round = run.tool_round
            self._turn_artifact_paths = list(run.turn_artifact_paths)
            self._awaiting_plan_result = run.awaiting_plan_result
            self._thinking_mode = run.thinking_mode
            self._run_id = run.run_id
            self._on_finished_legacy(full_text)
            self._sync_run_from_flat()
            return
        self._on_finished_background(run, full_text)

    def _on_finished_background(self, run: SessionRun, full_text: str) -> None:
        task = run.task
        if task is not None and getattr(task, "run_id", 0) != run.run_id:
            return
        raw = str(full_text or "").strip() or run.assistant_buffer.strip()
        thinking = run.thinking_buffer
        content = strip_duplicated_reasoning(raw, thinking).strip()
        run.assistant_buffer = content

        # 与前台一致：解析 tool_call → 执行 → 续轮（上限 MAX_TOOL_ROUNDS）
        if not run.awaiting_plan_result and run.tool_round < MAX_TOOL_ROUNDS:
            calls = parse_tool_calls(content)
            native = list(getattr(task, "native_tool_calls", None) or [])
            if native and not calls:
                calls = native
            incomplete = has_incomplete_tool_call(content)
            malformed = (not calls) and has_unexecutable_tool_call_markup(content)
            if calls:
                if self._continue_after_tool_calls_background(
                    run, content, incomplete=incomplete, calls=calls
                ):
                    return
            elif incomplete:
                if self._continue_after_truncated_tool_call_background(run, content):
                    return
            elif malformed:
                if self._continue_after_malformed_tool_call_background(run, content):
                    return

        display = visible_assistant_text(content)
        if run.awaiting_plan_result and content:
            plan = parse_plan_from_assistant_text(content)
            display = strip_plan_json_fence(content)
            run.awaiting_plan_result = False
            session = self._store.get_session(run.session_id)
            if session is not None:
                session.plan = plan
                session.plan_phase = "ready"
                self._store.save_session(session)
        else:
            # 后台 ask：写入 session，切回时由 _restore_plan_from_session 还原
            session = self._store.get_session(run.session_id)
            if session is not None and str(session.plan_phase or "") in {
                "executing",
                "awaiting_choice",
            }:
                ask = parse_ask_from_assistant_text(content)
                if ask and ask.get("options"):
                    display = strip_ask_json_fence(visible_assistant_text(content))
                    session.pending_ask = dict(ask)
                    session.plan_phase = "awaiting_choice"
                    self._store.save_session(session)
        messages = list(run.messages_snapshot)
        if display:
            messages.append({"role": "assistant", "content": display})
            messages = trim_messages(messages)
            self._persist_session_messages(run.session_id, messages)
            self._append_bg_timeline(
                run.session_id, thinking=thinking, assistant=display
            )
        elif thinking.strip():
            self._append_bg_timeline(run.session_id, thinking=thinking, assistant="")
        run.task = None
        run.submit_ctx = None
        run.agent_api_messages = []
        run.tool_round = 0
        run.turn_artifact_paths = []
        self._set_session_busy(run.session_id, False)
        self.session_meta_changed.emit(run.session_id)

    def _append_bg_timeline_items(
        self, session_id: str, items: list[TimelineItem]
    ) -> None:
        sid = str(session_id or "").strip()
        if not sid or not items:
            return
        session = self._store.get_session(sid)
        if session is None:
            return
        existing = deserialize_timeline(list(session.timeline or []))
        existing.extend(items)
        session.timeline = serialize_timeline(existing)
        self._store.save_session(session)

    def _project_root_for_run(self, run: SessionRun) -> str | None:
        return self._resolve_project_root(run.session_id)

    def _confirm_shell_command(self, command: str, run: SessionRun | None) -> bool:
        """首次 shell 或疑似危险命令时弹一次确认；支持本会话始终允许。"""
        import os

        cmd = str(command or "").strip()
        if not cmd:
            return False
        if run is not None and run.shell_allow_session:
            return True
        needs_confirm = True
        if run is not None and run.shell_confirmed_once:
            needs_confirm = self._shell_needs_soft_confirm(cmd)
        if not needs_confirm:
            return True
        # pytest 下不弹窗，避免卡住；专项用例可 mock 本方法
        if os.environ.get("PYTEST_CURRENT_TEST"):
            if run is not None:
                run.shell_confirmed_once = True
            return True
        try:
            from components.confirm_dialog import ConfirmDialog

            parent = self.parent() if hasattr(self, "parent") else None
            dialog = ConfirmDialog(
                parent,
                title="确认执行命令",
                message=f"Agent 将执行 shell 命令：\n\n{cmd}",
            )
            always = {"ok": False}

            def _always() -> None:
                always["ok"] = True
                dialog.result = True
                dialog.accept()

            dialog.add_action_button("本会话始终允许", _always)
            dialog.exec()
            if not dialog.result:
                return False
            if run is not None:
                run.shell_confirmed_once = True
                if always["ok"]:
                    run.shell_allow_session = True
            return True
        except Exception:
            if run is not None:
                run.shell_confirmed_once = True
            return True

    @staticmethod
    def _shell_needs_soft_confirm(command: str) -> bool:
        """软危险模式：未硬拦截但仍建议确认。"""
        try:
            from components.test_mgmt.test_mgmt_agent_tools import shell_needs_confirm

            return bool(shell_needs_confirm(command))
        except Exception:
            cmd = str(command or "").lower()
            needles = (
                "rm ",
                "del ",
                "rmdir",
                "remove-item",
                "format ",
                "git push",
                "pip install",
                "npm publish",
                "curl ",
                "wget ",
                "invoke-webrequest",
            )
            return any(n in cmd for n in needles)

    def _continue_after_tool_calls_background(
        self,
        run: SessionRun,
        content: str,
        *,
        incomplete: bool = False,
        calls: list[dict[str, Any]] | None = None,
    ) -> bool:
        """后台会话工具环：执行 → 写入 timeline → 续 LLM。"""
        tool_calls = list(calls) if calls is not None else parse_tool_calls(content)
        if not tool_calls:
            return False
        run_id = int(run.run_id or 0)
        if content.strip():
            run.agent_api_messages.append({"role": "assistant", "content": content})

        project_root = self._project_root_for_run(run)
        step_items: list[TimelineItem] = []
        if str(run.thinking_buffer or "").strip():
            step_items.append(
                TimelineItem(
                    id=new_item_id(),
                    kind="thinking",
                    status="done",
                    title="深度思考",
                    body=str(run.thinking_buffer),
                    meta={"collapsed": True},
                )
            )
            run.thinking_buffer = ""

        results: list[dict[str, Any]] = []
        for call in tool_calls:
            if not self._is_active_run(run_id):
                if step_items:
                    self._append_bg_timeline_items(run.session_id, step_items)
                return True
            if not isinstance(call, dict):
                continue
            tool_name = str(call.get("name") or "tool")
            args = (
                call.get("arguments")
                if isinstance(call.get("arguments"), dict)
                else {}
            )
            preview = format_tool_args_preview(tool_name, args)
            running_sum = format_tool_running_summary(tool_name, args)
            step_id = new_item_id()

            if tool_name == "todo_write":
                # 后台：直接合并到 session.plan
                result = self._apply_todo_write_background(run, args)
            elif tool_name == "shell":
                cmd = str(args.get("command") or "").strip()
                if not self._confirm_shell_command(cmd, run):
                    result = {
                        "ok": False,
                        "tool": "shell",
                        "command": cmd,
                        "error": "用户取消了命令执行",
                        "exit_code": -1,
                    }
                else:
                    try:
                        self.shell_begin_requested.emit(cmd)
                    except Exception:
                        pass

                    def _on_shell_chunk(out: str, err: str) -> None:
                        try:
                            self.shell_chunk_requested.emit(
                                str(out or ""), str(err or "")
                            )
                        except Exception:
                            pass

                    result = execute_tool(
                        tool_name,
                        args,
                        project_root=project_root,
                        ask_mode=False,
                        shell_on_output=_on_shell_chunk,
                        browser_runner=self._browser_runner,
                        browser_trace=self._browser_trace_collector,
                    )
                    try:
                        exit_code = result.get("exit_code")
                        self.shell_output_requested.emit(
                            str(result.get("command") or cmd),
                            str(result.get("stdout") or ""),
                            str(result.get("stderr") or ""),
                            int(exit_code if exit_code is not None else -1),
                        )
                    except Exception:
                        pass
            else:
                result = execute_tool(
                    tool_name,
                    args,
                    project_root=project_root,
                    ask_mode=False,
                    browser_runner=self._browser_runner,
                    browser_trace=self._browser_trace_collector,
                )
            results.append(result)
            path = str(result.get("path") or "").strip()
            step_items.append(
                TimelineItem(
                    id=step_id,
                    kind="step",
                    status="done" if result.get("ok") else "error",
                    title=default_step_title(tool_name),
                    body=format_tool_result_body(tool_name, result),
                    meta={
                        "tool": tool_name,
                        "summary": format_tool_result_summary(tool_name, result),
                        "args_preview": preview,
                        "paths": [path] if path else [],
                        "collapsed": True,
                    },
                )
            )
            if path and path not in run.turn_artifact_paths:
                run.turn_artifact_paths.append(path)

        if incomplete:
            salvaged = salvage_truncated_write_file(content)
            if salvaged and project_root:
                salvaged_result = execute_tool(
                    "write_file",
                    salvaged.get("arguments")
                    if isinstance(salvaged.get("arguments"), dict)
                    else {},
                    project_root=project_root,
                    ask_mode=False,
                )
                results.append(salvaged_result)
                salvaged_path = str(salvaged_result.get("path") or "").strip()
                step_items.append(
                    TimelineItem(
                        id=new_item_id(),
                        kind="step",
                        status="done" if salvaged_result.get("ok") else "error",
                        title="抢救截断写入",
                        body=format_tool_result_body("write_file", salvaged_result),
                        meta={
                            "tool": "write_file",
                            "summary": format_tool_result_summary(
                                "write_file", salvaged_result
                            ),
                            "paths": [salvaged_path] if salvaged_path else [],
                        },
                    )
                )
                if salvaged_path and salvaged_path not in run.turn_artifact_paths:
                    run.turn_artifact_paths.append(salvaged_path)

        self._append_bg_timeline_items(run.session_id, step_items)
        tool_msg = format_tool_results_for_model(results)
        written = written_paths_from_results(results)
        if written:
            tool_msg += "\n\n已暂存文件（待用户接受后落盘，绝对路径）：\n" + "\n".join(
                f"- `{p}`" for p in written
            )
        if incomplete:
            tool_msg += "\n\n" + format_truncated_tool_call_feedback()
        run.agent_api_messages.append({"role": "user", "content": tool_msg})
        run.tool_round = int(run.tool_round or 0) + 1
        run.assistant_buffer = ""
        run.thinking_buffer = ""
        run.answer_started = False
        run.task = None

        if not self._is_active_run(run_id):
            return True
        if run.tool_round >= MAX_TOOL_ROUNDS:
            notice = "工具轮次已达上限，请根据已写入文件继续。"
            if written:
                notice += "\n\n" + "\n".join(f"- `{p}`" for p in written)
            messages = list(run.messages_snapshot)
            messages.append({"role": "assistant", "content": notice})
            messages = trim_messages(messages)
            self._persist_session_messages(run.session_id, messages)
            self._append_bg_timeline(run.session_id, assistant=notice)
            run.submit_ctx = None
            run.agent_api_messages = []
            run.tool_round = 0
            run.turn_artifact_paths = []
            self._set_session_busy(run.session_id, False)
            self.session_meta_changed.emit(run.session_id)
            return True

        self._restart_llm_after_tool_feedback(
            run_id=run_id,
            messages=list(run.agent_api_messages),
            config=dict(run.agent_config or {}),
            planning=False,
            session_id=run.session_id,
        )
        return True

    def _apply_todo_write_background(
        self, run: SessionRun, args: dict[str, Any]
    ) -> dict[str, Any]:
        from components.test_mgmt.test_mgmt_todo_gate import validate_todo_write

        session = self._store.get_session(run.session_id)
        if session is None:
            return {"ok": False, "tool": "todo_write", "error": "会话不存在"}
        phase = str(session.plan_phase or "")
        if phase not in {"executing", "awaiting_choice"}:
            return {
                "ok": False,
                "tool": "todo_write",
                "error": (
                    f"todo_write 仅在 plan_phase=executing|awaiting_choice 可用，"
                    f"当前为 {phase or 'idle'}。"
                ),
            }
        todos_arg = args.get("todos") if isinstance(args, dict) else None
        merge = bool(args.get("merge", True)) if isinstance(args, dict) else True
        base_plan = session.plan if isinstance(session.plan, dict) else None
        accepted, errors = validate_todo_write(
            base_plan,
            todos_arg,
            merge=merge,
            turn_exec_ok_tools=list(getattr(run, "turn_exec_ok_tools", None) or []),
            turn_artifact_paths=list(getattr(run, "turn_artifact_paths", None) or []),
            session_exec_ok_tools=list(
                getattr(run, "session_exec_ok_tools", None) or []
            ),
        )
        if accepted is None:
            err = "；".join(errors) if errors else "todo_write 被宿主拒绝"
            plan = dict(base_plan or {})
            plan["last_todo_error"] = err
            session.plan = normalize_plan(plan)
            self._store.save_session(session)
            if str(run.session_id) == str(self._session_id or ""):
                self._plan = session.plan
                self.plan_updated.emit(self._plan)
            return {"ok": False, "tool": "todo_write", "error": err}
        try:
            plan = merge_plan_todos(base_plan, accepted, merge=merge)
            if isinstance(plan, dict):
                plan.pop("last_todo_error", None)
        except Exception as exc:
            return {"ok": False, "tool": "todo_write", "error": f"todo_write 失败: {exc}"}
        session.plan = plan
        self._store.save_session(session)
        if str(run.session_id) == str(self._session_id or ""):
            self._plan = plan
            self.plan_updated.emit(plan)
        return {
            "ok": True,
            "tool": "todo_write",
            "summary": plan_progress_summary(plan),
            "todos": list((plan or {}).get("todos") or []),
        }
    def _continue_after_truncated_tool_call_background(
        self, run: SessionRun, content: str
    ) -> bool:
        run.agent_api_messages.append({"role": "assistant", "content": content})
        salvaged = salvage_truncated_write_file(content)
        project_root = self._project_root_for_run(run)
        if salvaged and project_root:
            result = execute_tool(
                "write_file",
                salvaged.get("arguments")
                if isinstance(salvaged.get("arguments"), dict)
                else {},
                project_root=project_root,
                ask_mode=False,
            )
            tool_msg = format_tool_results_for_model([result])
            if result.get("ok"):
                tool_msg += "\n\n" + format_salvaged_write_feedback(
                    str(result.get("path") or ""),
                    chars=int(salvaged.get("chars") or 0),
                )
            else:
                tool_msg += "\n\n" + format_truncated_tool_call_feedback()
            self._append_bg_timeline_items(
                run.session_id,
                [
                    TimelineItem(
                        id=new_item_id(),
                        kind="step",
                        status="done" if result.get("ok") else "error",
                        title="抢救截断写入",
                        body=format_tool_result_body("write_file", result),
                        meta={"tool": "write_file"},
                    )
                ],
            )
        else:
            tool_msg = format_truncated_tool_call_feedback()
            self._append_bg_timeline_items(
                run.session_id,
                [
                    TimelineItem(
                        id=new_item_id(),
                        kind="step",
                        status="error",
                        title="工具调用截断",
                        body="tool_call 未闭合",
                        meta={"tool": "write_file"},
                    )
                ],
            )
        run.agent_api_messages.append({"role": "user", "content": tool_msg})
        run.tool_round = int(run.tool_round or 0) + 1
        run.assistant_buffer = ""
        run.thinking_buffer = ""
        run.answer_started = False
        run.task = None
        run_id = int(run.run_id or 0)
        if not self._is_active_run(run_id) or run.tool_round >= MAX_TOOL_ROUNDS:
            if run.tool_round >= MAX_TOOL_ROUNDS:
                self._set_session_busy(run.session_id, False)
            return True
        self._restart_llm_after_tool_feedback(
            run_id=run_id,
            messages=list(run.agent_api_messages),
            config=dict(run.agent_config or {}),
            planning=False,
            session_id=run.session_id,
        )
        return True

    def _continue_after_malformed_tool_call_background(
        self, run: SessionRun, content: str
    ) -> bool:
        run.agent_api_messages.append({"role": "assistant", "content": content})
        tool_msg = format_malformed_tool_call_feedback()
        run.agent_api_messages.append({"role": "user", "content": tool_msg})
        self._append_bg_timeline_items(
            run.session_id,
            [
                TimelineItem(
                    id=new_item_id(),
                    kind="step",
                    status="error",
                    title="工具调用无效",
                    body="tool_call JSON 无效，已要求模型重试",
                    meta={"tool": "write_workbook"},
                )
            ],
        )
        run.tool_round = int(run.tool_round or 0) + 1
        run.assistant_buffer = ""
        run.thinking_buffer = ""
        run.answer_started = False
        run.task = None
        run_id = int(run.run_id or 0)
        if not self._is_active_run(run_id) or run.tool_round >= MAX_TOOL_ROUNDS:
            if run.tool_round >= MAX_TOOL_ROUNDS:
                self._set_session_busy(run.session_id, False)
            return True
        self._restart_llm_after_tool_feedback(
            run_id=run_id,
            messages=list(run.agent_api_messages),
            config=dict(run.agent_config or {}),
            planning=False,
            session_id=run.session_id,
        )
        return True

    def _on_finished_legacy(self, full_text: str) -> None:
        if not self._busy or not self._signals_alive:
            return
        task = self._task
        if task is not None and getattr(task, "run_id", 0) != self._run_id:
            return
        raw = str(full_text or "").strip() or self._assistant_buffer.strip()
        thinking = self._thinking_buffer
        try:
            live = getattr(self._transcript, "_thinking_buffer", "") or ""
            if len(str(live)) > len(thinking):
                thinking = str(live)
        except Exception:
            pass
        content = strip_duplicated_reasoning(raw, thinking).strip()
        self._assistant_buffer = content

        # 工具环：非规划轮，解析 <tool_call> / 原生 tool_calls 并继续
        if not self._awaiting_plan_result and self._tool_round < MAX_TOOL_ROUNDS:
            calls = parse_tool_calls(content)
            native = list(getattr(task, "native_tool_calls", None) or [])
            if native and not calls:
                calls = native
            incomplete = has_incomplete_tool_call(content)
            malformed = (not calls) and has_unexecutable_tool_call_markup(content)
            if calls:
                if self._continue_after_tool_calls(
                    content, incomplete=incomplete, calls=calls
                ):
                    return
            elif incomplete:
                if self._continue_after_truncated_tool_call(content):
                    return
            elif malformed:
                if self._continue_after_malformed_tool_call(content):
                    return

        display = visible_assistant_text(content)
        project_root = self._resolve_project_root()
        warn = warn_missing_artifacts(
            display,
            project_root=project_root,
            known_paths=list(self._turn_artifact_paths),
        )
        if warn:
            display = (display.rstrip() + warn).strip()
        store_content = display
        if self._awaiting_plan_result and content:
            plan = parse_plan_from_assistant_text(content)
            display = strip_plan_json_fence(content)
            store_content = display
            self._awaiting_plan_result = False
            self._plan = plan
            self._set_plan_phase("ready")
            if display:
                self._transcript.set_assistant_body(display)
            self._transcript.end_assistant()
            if store_content:
                self._messages.append({"role": "assistant", "content": store_content})
                self._messages = trim_messages(self._messages)
            if plan and plan.get("todos"):
                self._transcript.append_notice("计划已就绪，可选择执行方案", title="计划")
            self.plan_updated.emit(self._plan)
        elif self._awaiting_plan_result and not content:
            self._awaiting_plan_result = False
            self._set_plan_phase("idle")
            self._transcript.set_error("规划未生成有效内容。")
        else:
            ask = None
            if self._plan_phase in {"executing", "awaiting_choice"}:
                ask = parse_ask_from_assistant_text(content)
                if ask:
                    display = strip_ask_json_fence(visible_assistant_text(content))
                    warn = warn_missing_artifacts(
                        display,
                        project_root=project_root,
                        known_paths=list(self._turn_artifact_paths),
                    )
                    if warn:
                        display = (display.rstrip() + warn).strip()
                    store_content = display
            if display:
                self._transcript.set_assistant_body(display)
            self._end_assistant_turn()
            if store_content:
                self._messages.append({"role": "assistant", "content": store_content})
                self._messages = trim_messages(self._messages)
            if ask and ask.get("options"):
                self._pending_ask = ask
                self._set_plan_phase("awaiting_choice")
                self.user_choice_requested.emit(ask)
                self.plan_updated.emit(self._plan)
            if warn:
                self._transcript.append_notice(
                    "正文提到的文件路径不存在，可能未成功写入",
                    title="文件未落盘",
                )
        self._assistant_buffer = ""
        self._thinking_buffer = ""
        self._answer_started = False
        self._task = None
        self._submit_ctx = None
        self._agent_api_messages = []
        self._tool_round = 0
        self._turn_artifact_paths = []
        self._turn_exec_tools = []
        self._turn_exec_ok_tools = []
        sid = self._session_id or ""
        if sid:
            self._set_session_busy(sid, False)
        else:
            self._set_busy(False)
        self._persist_active()

    def _end_assistant_turn(self) -> None:
        """定稿助手气泡，并挂上本轮工具已写入路径。"""
        paths = list(self._turn_artifact_paths)
        self._transcript.end_assistant(artifact_paths=paths or None)
        self._turn_artifact_paths = []
        self._turn_exec_tools = []
        self._turn_exec_ok_tools = []
        self._transcript.clear_turn_status()

    def _continue_after_malformed_tool_call(self, content: str) -> bool:
        """完整闭合但 JSON 非法：尽量抢救完整行，否则提示模型重发。"""
        if salvage_truncated_write_workbook(content):
            return self._continue_after_truncated_tool_call(content)
        run_id = self._run_id
        visible = strip_tool_calls(content)
        notice = (
            "⚠️ **工具调用 JSON 无法解析，文件未写入。**\n"
            "上一轮 `<tool_call>` 已闭合但内容不是合法 JSON（截断或未转义引号常见）。"
            "请缩小单次写入并重新输出完整合法的 tool_call。"
        )
        body = f"{visible}\n\n{notice}".strip() if visible else notice
        self._transcript.set_assistant_body(body)
        self._transcript.end_assistant()
        self._transcript.clear_turn_status()
        step = self._transcript.begin_step(title="工具调用无效", tool="write_workbook")
        self._transcript.complete_step(
            step.id,
            status="error",
            summary="tool_call JSON 无效",
            body="检测到 tool_call 标记但无法解析，已要求模型重试",
        )
        tool_msg = format_malformed_tool_call_feedback()
        self._agent_api_messages.append({"role": "assistant", "content": content})
        self._agent_api_messages.append({"role": "user", "content": tool_msg})
        self._tool_round += 1
        self._assistant_buffer = ""
        self._thinking_buffer = ""
        self._answer_started = False
        self._task = None

        if not self._is_active_run(run_id):
            return True
        if self._tool_round >= MAX_TOOL_ROUNDS:
            fail = (
                "工具调用多次无效，未能写入文件。"
                "请缩小单次 write_workbook rows，并确保 JSON 引号正确转义。"
            )
            self._transcript.begin_assistant(thinking_mode=False)
            self._transcript.set_assistant_body(fail)
            self._transcript.end_assistant()
            self._messages.append({"role": "assistant", "content": fail})
            self._messages = trim_messages(self._messages)
            self._submit_ctx = None
            self._agent_api_messages = []
            self._tool_round = 0
            sid = self._session_id or ""
            if sid:
                self._set_session_busy(sid, False)
            else:
                self._set_busy(False)
            self._persist_active()
            return True

        self._transcript.begin_assistant(thinking_mode=self._thinking_mode)
        config = dict(self._agent_config or load_deepseek_config())
        chat_tools = self._agent_tools_for_config(config, planning=False)
        self._cancel_task()
        signals = self._signals
        if self._session_id:
            signals = self._bind_chat_signals(self._ensure_run(self._session_id))
        self._task = DeepSeekChatTask(
            list(self._agent_api_messages),
            config=config,
            signals=signals,
            run_id=run_id,
            tools=chat_tools,
        )
        if self._session_id:
            run = self._ensure_run(self._session_id)
            run.task = self._task
            self._sync_run_from_flat()
        self._pool.start(self._task)
        return True

    def _continue_after_truncated_tool_call(self, content: str) -> bool:
        """未闭合 tool_call：尽量抢救 write_file / write_workbook，否则让模型分片重试。"""
        run_id = self._run_id
        salvaged = salvage_truncated_write_file(content)
        salvaged_wb = None if salvaged else salvage_truncated_write_workbook(content)
        project_root = self._resolve_project_root()
        salvaged_result: dict[str, Any] | None = None
        if salvaged and project_root:
            salvaged_result = execute_tool(
                "write_file",
                salvaged.get("arguments")
                if isinstance(salvaged.get("arguments"), dict)
                else {},
                project_root=project_root,
                ask_mode=bool(self._ask_mode),
            )
        elif salvaged_wb and project_root:
            salvaged_result = execute_tool(
                "write_workbook",
                salvaged_wb.get("arguments")
                if isinstance(salvaged_wb.get("arguments"), dict)
                else {},
                project_root=project_root,
                ask_mode=bool(self._ask_mode),
            )

        visible = strip_tool_calls(content)
        if salvaged_result and salvaged_result.get("ok") and salvaged:
            path = str(salvaged_result.get("path") or "").strip()
            chars = int(salvaged.get("chars") or 0) if salvaged else 0
            notice = (
                "⚠️ **工具调用被截断，已抢救写入部分内容。**\n"
                f"路径：`{path}`（待审阅）。请等待助手用 `append:true` 继续补全。"
            )
            body = f"{visible}\n\n{notice}".strip() if visible else notice
            self._transcript.discard_open_assistant_body()
            self._transcript.set_assistant_body(body)
            self._transcript.end_assistant()
            self._transcript.clear_turn_status()
            step = self._transcript.begin_step(
                title="抢救截断写入", tool="write_file"
            )
            from components.test_mgmt.test_mgmt_timeline import (
                format_tool_result_body,
                format_tool_result_summary,
            )

            self._transcript.complete_step(
                step.id,
                status="done",
                summary=format_tool_result_summary("write_file", salvaged_result),
                body=format_tool_result_body("write_file", salvaged_result)
                + f"\n（截断抢救 · 约 {chars} 字）",
                paths=[path] if path else None,
                collapsed=False,
            )
            if path and path not in self._turn_artifact_paths:
                self._turn_artifact_paths.append(path)
            try:
                self.preview_file_requested.emit(path)
            except Exception:
                pass
            feedback = format_salvaged_write_feedback(path, chars=chars)
            tool_msg = format_tool_results_for_model([salvaged_result]) + "\n\n" + feedback
        elif salvaged_result and salvaged_result.get("ok") and salvaged_wb:
            path = str(salvaged_result.get("path") or "").strip()
            rows = int(salvaged_wb.get("rows") or 0)
            notice = (
                "⚠️ **write_workbook 被截断/超时，已抢救写入完整行。**\n"
                f"路径：`{path}`（约 {rows} 行含表头）。请分片补写剩余用例。"
            )
            body = f"{visible}\n\n{notice}".strip() if visible else notice
            self._transcript.discard_open_assistant_body()
            self._transcript.set_assistant_body(body)
            self._transcript.end_assistant()
            self._transcript.clear_turn_status()
            step = self._transcript.begin_step(
                title="抢救截断表格", tool="write_workbook"
            )
            from components.test_mgmt.test_mgmt_timeline import (
                format_tool_result_body,
                format_tool_result_summary,
            )

            self._transcript.complete_step(
                step.id,
                status="done",
                summary=format_tool_result_summary("write_workbook", salvaged_result),
                body=format_tool_result_body("write_workbook", salvaged_result)
                + f"\n（截断抢救 · {rows} 行）",
                paths=[path] if path else None,
                collapsed=False,
            )
            if path and path not in self._turn_artifact_paths:
                self._turn_artifact_paths.append(path)
            try:
                self.preview_file_requested.emit(path)
            except Exception:
                pass
            feedback = format_salvaged_workbook_feedback(path, rows=rows)
            tool_msg = format_tool_results_for_model([salvaged_result]) + "\n\n" + feedback
        else:
            notice = (
                "⚠️ **工具调用被截断，文件未写入。**\n"
                "上一轮 `<tool_call>` 缺少闭合标签（内容过长/超时常见）。"
                "请分片写入：`write_workbook` 单次 rows≤40；或先写表头再用更小分片。"
            )
            body = f"{visible}\n\n{notice}".strip() if visible else notice
            self._transcript.set_assistant_body(body)
            self._transcript.end_assistant()
            self._transcript.clear_turn_status()
            step = self._transcript.begin_step(title="工具调用截断", tool="write_file")
            self._transcript.complete_step(
                step.id,
                status="error",
                summary="tool_call 未闭合",
                body="JSON 过长被截断，未能抢救写入",
            )
            tool_msg = format_truncated_tool_call_feedback()

        self._agent_api_messages.append({"role": "assistant", "content": content})
        self._agent_api_messages.append({"role": "user", "content": tool_msg})
        self._tool_round += 1
        self._assistant_buffer = ""
        self._thinking_buffer = ""
        self._answer_started = False
        self._task = None

        if not self._is_active_run(run_id):
            return True
        if self._tool_round >= MAX_TOOL_ROUNDS:
            fail = (
                "工具调用多次被截断，未能完整写入文件。"
                "请缩小单次 content，用 append 分批生成。"
            )
            self._transcript.begin_assistant(thinking_mode=False)
            self._transcript.set_assistant_body(fail)
            self._transcript.end_assistant()
            self._messages.append({"role": "assistant", "content": fail})
            self._messages = trim_messages(self._messages)
            self._submit_ctx = None
            self._agent_api_messages = []
            self._tool_round = 0
            sid = self._session_id or ""
            if sid:
                self._set_session_busy(sid, False)
            else:
                self._set_busy(False)
            self._persist_active()
            return True

        self._transcript.begin_assistant(thinking_mode=self._thinking_mode)
        self._restart_llm_after_tool_feedback(
            run_id=run_id,
            messages=list(self._agent_api_messages),
            planning=False,
        )
        return True

    def _continue_after_tool_calls(
        self,
        content: str,
        *,
        incomplete: bool = False,
        calls: list[dict[str, Any]] | None = None,
    ) -> bool:
        """执行 tool_call 并启动下一轮 LLM；成功启动返回 True。"""
        tool_calls = list(calls) if calls is not None else parse_tool_calls(content)
        if not tool_calls:
            return False
        run_id = self._run_id
        # Cursor 式：工具前寒暄不进时间线，只保留思考块；步骤条承接过程
        self._transcript.discard_open_assistant_body()
        self._transcript.end_assistant()

        # API 历史：保留含 tool_call 的原文，便于模型续写
        if content.strip():
            self._agent_api_messages.append({"role": "assistant", "content": content})

        project_root = self._resolve_project_root()
        n_calls = len(tool_calls)
        self._transcript.set_turn_status(
            f"调用工具 0/{n_calls}",
            phase="tools",
            hint="你尽管天马行空，琐碎的活交给我",
        )

        results: list[dict[str, Any]] = []
        round_step_ids: list[str] = []
        for idx, call in enumerate(tool_calls):
            if not self._is_active_run(run_id):
                self._transcript.fail_running_steps(reason="已停止")
                self._transcript.clear_turn_status()
                return True
            if not isinstance(call, dict):
                continue
            tool_name = str(call.get("name") or "tool")
            args = (
                call.get("arguments")
                if isinstance(call.get("arguments"), dict)
                else {}
            )
            preview = format_tool_args_preview(tool_name, args)
            running_sum = format_tool_running_summary(tool_name, args)
            self._transcript.set_turn_status(
                f"调用工具 {idx + 1}/{n_calls}",
                phase="tools",
                hint=running_sum or preview,
            )
            # Cursor 式：先展示 running 卡与参数，再执行（body 空，避免与 args 双通道 MD 误伤）
            store_args = tool_name.startswith("browser_")
            step = self._transcript.begin_step(
                title=default_step_title(tool_name),
                tool=tool_name,
                summary=running_sum,
                args_preview=preview,
                body="",
                arguments=args if store_args else None,
            )
            round_step_ids.append(step.id)

            if tool_name == "todo_write":
                result = self.apply_todo_write(args)
            elif tool_name == "shell":
                cmd = str(args.get("command") or "").strip()
                shell_run = (
                    self._ensure_run(self._session_id) if self._session_id else None
                )
                if not self._confirm_shell_command(cmd, shell_run):
                    result = {
                        "ok": False,
                        "tool": "shell",
                        "command": cmd,
                        "error": "用户取消了命令执行",
                        "exit_code": -1,
                    }
                    results.append(result)
                    self._transcript.complete_step(
                        step.id,
                        status="error",
                        summary="用户取消",
                        body="用户取消了 shell 命令执行",
                        args_preview=preview,
                    )
                    continue
                try:
                    self.shell_begin_requested.emit(cmd)
                except Exception:
                    pass

                def _on_shell_chunk(out: str, err: str) -> None:
                    # 禁止 processEvents：终端面板自行 80ms 合并刷新
                    try:
                        self.shell_chunk_requested.emit(str(out or ""), str(err or ""))
                    except Exception:
                        pass

                result = execute_tool(
                    tool_name,
                    args,
                    project_root=project_root,
                    ask_mode=bool(self._ask_mode),
                    shell_on_output=_on_shell_chunk,
                    browser_runner=self._browser_runner,
                    browser_trace=self._browser_trace_collector,
                )
            else:
                result = execute_tool(
                    tool_name,
                    args,
                    project_root=project_root,
                    ask_mode=bool(self._ask_mode),
                    browser_runner=self._browser_runner,
                    browser_trace=self._browser_trace_collector,
                )
            results.append(result)

            if tool_name == "shell":
                try:
                    exit_code = result.get("exit_code")
                    self.shell_output_requested.emit(
                        str(result.get("command") or args.get("command") or ""),
                        str(result.get("stdout") or ""),
                        str(result.get("stderr") or ""),
                        int(exit_code if exit_code is not None else -1),
                    )
                except Exception:
                    pass

            if tool_name in {"case_run", "case_run_suite", "e2e_run"}:
                if tool_name not in self._turn_exec_tools:
                    self._turn_exec_tools.append(tool_name)
                if result.get("ok"):
                    if tool_name not in self._turn_exec_ok_tools:
                        self._turn_exec_ok_tools.append(tool_name)
                    if tool_name not in self._session_exec_ok_tools:
                        self._session_exec_ok_tools.append(tool_name)
            if tool_name == "e2e_run" and result.get("ok"):
                path = str(result.get("path") or "").strip()
                if path:
                    try:
                        self.preview_file_requested.emit(path)
                    except Exception:
                        pass
                tool_meta = (
                    result.get("meta") if isinstance(result.get("meta"), dict) else {}
                )
                shots = tool_meta.get("shots") if isinstance(tool_meta.get("shots"), list) else []
                first_shot = ""
                for shot in shots:
                    s = str(shot or "").strip()
                    if s.lower().endswith(".png"):
                        first_shot = s
                        break
                if first_shot:
                    try:
                        self.preview_file_requested.emit(first_shot)
                    except Exception:
                        pass

            if not self._is_active_run(run_id):
                self._transcript.complete_step(
                    step.id,
                    status="error",
                    summary="已停止",
                    body="用户停止，工具未完成",
                    args_preview=preview,
                )
                self._transcript.clear_turn_status()
                return True

            path = str(result.get("path") or "").strip()
            expand = tool_name in {
                "write_file",
                "search_replace",
                "write_workbook",
                "e2e_from_trace",
            } and bool(result.get("ok"))
            step_meta: dict[str, Any] | None = None
            if tool_name in {"write_file", "search_replace"} and result.get("ok"):
                tool_meta = (
                    result.get("meta") if isinstance(result.get("meta"), dict) else {}
                )
                rel = str(
                    tool_meta.get("rel_path")
                    or args.get("path")
                    or path
                    or ""
                ).strip()
                step_meta = {
                    "prev_text": str(tool_meta.get("prev_text") or ""),
                    "new_text": str(tool_meta.get("new_text") or ""),
                    "rel_path": rel or path,
                    "write_path": path,
                    "stage_id": str(tool_meta.get("stage_id") or ""),
                    "is_new": bool(tool_meta.get("is_new")),
                    "pending_review": True,
                    "staged_path": str(tool_meta.get("staged_path") or ""),
                }
            elif store_args:
                step_meta = {"arguments": dict(args)}
            preview_open = ""
            if isinstance(step_meta, dict):
                preview_open = str(step_meta.get("staged_path") or "").strip()
            if not preview_open:
                preview_open = path
            self._transcript.complete_step(
                step.id,
                status="done" if result.get("ok") else "error",
                summary=format_tool_result_summary(tool_name, result),
                body=format_tool_result_body(tool_name, result),
                paths=[preview_open] if preview_open else None,
                args_preview=preview,
                collapsed=not expand,
                meta=step_meta,
            )

        salvaged_chars = 0
        salvaged_path = ""
        if incomplete:
            salvaged = salvage_truncated_write_file(content)
            if salvaged and project_root:
                salvaged_result = execute_tool(
                    "write_file",
                    salvaged.get("arguments")
                    if isinstance(salvaged.get("arguments"), dict)
                    else {},
                    project_root=project_root,
                    ask_mode=bool(self._ask_mode),
                )
                results.append(salvaged_result)
                salvaged_chars = int(salvaged.get("chars") or 0)
                salvaged_path = str(salvaged_result.get("path") or "").strip()
                step = self._transcript.begin_step(
                    title="抢救截断写入", tool="write_file"
                )
                round_step_ids.append(step.id)
                ok = bool(salvaged_result.get("ok"))
                self._transcript.complete_step(
                    step.id,
                    status="done" if ok else "error",
                    summary=format_tool_result_summary("write_file", salvaged_result),
                    body=format_tool_result_body("write_file", salvaged_result)
                    + (f"\n（截断抢救 · 约 {salvaged_chars} 字）" if ok else ""),
                    paths=[salvaged_path] if salvaged_path else None,
                    collapsed=False,
                )
            else:
                step = self._transcript.begin_step(
                    title="工具调用截断", tool="write_file"
                )
                round_step_ids.append(step.id)
                self._transcript.complete_step(
                    step.id,
                    status="error",
                    summary="另有未闭合 tool_call",
                    body="部分 tool_call 未闭合，未能抢救写入",
                )

        written = written_paths_from_results(results)
        for p in written:
            if p and p not in self._turn_artifact_paths:
                self._turn_artifact_paths.append(p)
        preview_path = ""
        for item in reversed(results or []):
            if not isinstance(item, dict) or not item.get("ok"):
                continue
            if str(item.get("tool") or "") not in {"write_file", "search_replace"}:
                continue
            tool_meta = item.get("meta") if isinstance(item.get("meta"), dict) else {}
            preview_path = str(
                tool_meta.get("staged_path") or item.get("path") or ""
            ).strip()
            if preview_path:
                break
        if not preview_path and written:
            preview_path = written[-1]
        # 截图仅预览本轮最后一张（无写入预览时），避免每张都强制打开侧栏
        if not preview_path:
            for item in reversed(results or []):
                if not isinstance(item, dict) or not item.get("ok"):
                    continue
                if str(item.get("tool") or "") != "browser_screenshot":
                    continue
                preview_path = str(item.get("path") or "").strip()
                if preview_path:
                    break
        if preview_path:
            try:
                self.preview_file_requested.emit(preview_path)
            except Exception:
                pass
        tool_msg = format_tool_results_for_model(results)
        if written:
            tool_msg += "\n\n已暂存文件（待用户接受后落盘，绝对路径）：\n" + "\n".join(
                f"- `{p}`" for p in written
            )
        if incomplete:
            if salvaged_chars > 0 and salvaged_path:
                tool_msg += "\n\n" + format_salvaged_write_feedback(
                    salvaged_path, chars=salvaged_chars
                )
            else:
                tool_msg += "\n\n" + format_truncated_tool_call_feedback()
        self._agent_api_messages.append({"role": "user", "content": tool_msg})
        # 首轮工具后剥离历史中的 data URL，避免多轮撑爆上下文
        if self._tool_round == 0:
            self._strip_image_urls_from_api_messages()

        self._tool_round += 1
        self._assistant_buffer = ""
        self._thinking_buffer = ""
        self._answer_started = False
        self._task = None

        if not self._is_active_run(run_id):
            self._transcript.clear_turn_status()
            return True
        if self._tool_round >= MAX_TOOL_ROUNDS:
            # 超过轮次：把结果摘要当作最终回复
            notice = "工具轮次已达上限，请根据已写入文件继续。"
            if written:
                notice += "\n\n" + "\n".join(f"- `{p}`" for p in written)
            self._transcript.show_explored_tools(len(results), round_step_ids)
            self._transcript.begin_assistant(thinking_mode=False)
            self._transcript.set_assistant_body(notice)
            self._end_assistant_turn()
            self._messages.append({"role": "assistant", "content": notice})
            self._messages = trim_messages(self._messages)
            self._submit_ctx = None
            self._agent_api_messages = []
            self._tool_round = 0
            self._turn_artifact_paths = []
            self._turn_exec_tools = []
            self._turn_exec_ok_tools = []
            self._transcript.clear_turn_status()
            sid = self._session_id or ""
            if sid:
                self._set_session_busy(sid, False)
            else:
                self._set_busy(False)
            self._persist_active()
            return True

        self._transcript.show_explored_tools(len(results), round_step_ids)
        if self._thinking_mode:
            self._transcript.clear_turn_status()
        else:
            self._transcript.set_turn_status(
                "生成回复中",
                phase="running",
                hint="你尽管天马行空，琐碎的活交给我",
            )
        self._transcript.begin_assistant(thinking_mode=self._thinking_mode)
        config = dict(self._agent_config or load_deepseek_config())
        chat_tools = self._agent_tools_for_config(config, planning=False)
        self._cancel_task()
        signals = self._signals
        if self._session_id:
            signals = self._bind_chat_signals(self._ensure_run(self._session_id))
        self._task = DeepSeekChatTask(
            list(self._agent_api_messages),
            config=config,
            signals=signals,
            run_id=run_id,
            tools=chat_tools,
        )
        if self._session_id:
            self._ensure_run(self._session_id).task = self._task
        self._pool.start(self._task)
        return True

    def _on_error(self, message: str) -> None:
        sid = self._session_id
        if sid:
            self._on_error_for(sid, message)
            return
        self._on_error_legacy(message)

    def _on_error_for(self, session_id: str, message: str) -> None:
        run = self._runs.get(str(session_id or ""))
        if run is None or not run.busy or not self._signals_alive:
            return
        if self._is_foreground_run(run):
            self._task = run.task
            self._assistant_buffer = run.assistant_buffer
            self._thinking_buffer = run.thinking_buffer
            self._awaiting_plan_result = run.awaiting_plan_result
            self._run_id = run.run_id
            self._on_error_legacy(message)
            return
        # 后台错误：尽量落盘部分内容
        partial = strip_duplicated_reasoning(
            run.assistant_buffer, run.thinking_buffer
        ).strip()
        visible = visible_assistant_text(partial) if partial else ""
        messages = list(run.messages_snapshot)
        if visible:
            messages.append({"role": "assistant", "content": visible})
            messages = trim_messages(messages)
            self._persist_session_messages(run.session_id, messages)
            self._append_bg_timeline(
                run.session_id,
                thinking=run.thinking_buffer,
                assistant=visible,
            )
        run.task = None
        run.submit_ctx = None
        self._set_session_busy(run.session_id, False)
        self.session_meta_changed.emit(run.session_id)

    def _on_error_legacy(self, message: str) -> None:
        if not self._busy or not self._signals_alive:
            return
        task = self._task
        if task is not None and getattr(task, "run_id", 0) != self._run_id:
            return
        partial = strip_duplicated_reasoning(
            self._assistant_buffer, self._thinking_buffer
        ).strip()
        err_text = str(message or "请求失败")
        incomplete = has_incomplete_tool_call(partial) if partial else False
        malformed = (
            bool(partial)
            and (not incomplete)
            and has_unexecutable_tool_call_markup(partial)
        )

        # 超时等可恢复错误：剥离 JSON 展示，并自动续写工具环（避免气泡堆满残缺 tool_call）
        if (
            is_retryable_stream_error(err_text)
            and not self._awaiting_plan_result
            and self._tool_round < MAX_TOOL_ROUNDS
            and partial
            and (incomplete or malformed or salvage_truncated_write_workbook(partial))
        ):
            self._transcript.fail_running_steps(reason="流式超时，自动续写")
            self._assistant_buffer = partial
            if incomplete or salvage_truncated_write_workbook(partial):
                if self._continue_after_truncated_tool_call(partial):
                    return
            if malformed and self._continue_after_malformed_tool_call(partial):
                return

        visible = visible_assistant_text(partial) if partial else ""
        if visible or self._thinking_buffer.strip():
            if visible:
                self._transcript.set_assistant_body(visible)
            self._transcript.end_assistant()
            if visible:
                self._messages.append({"role": "assistant", "content": visible})
                self._messages = trim_messages(self._messages)
        if self._awaiting_plan_result:
            self._awaiting_plan_result = False
            self._set_plan_phase("idle")
        self._assistant_buffer = ""
        self._thinking_buffer = ""
        self._answer_started = False
        self._transcript.fail_running_steps(reason="请求失败")
        self._transcript.set_error(err_text)
        self._task = None
        self._submit_ctx = None
        self._agent_api_messages = []
        self._tool_round = 0
        self._turn_artifact_paths = []
        self._turn_exec_tools = []
        self._turn_exec_ok_tools = []
        sid = self._session_id or ""
        if sid:
            self._set_session_busy(sid, False)
        else:
            self._set_busy(False)
        self._persist_active()

    def _set_busy(self, busy: bool) -> None:
        """前台 busy（无 session 时的兼容路径）。"""
        was_busy = bool(self._busy)
        self._busy = bool(busy)
        try:
            self._composer.set_busy(self._busy)
        except Exception:
            pass
        self.busy_changed.emit(self._busy)
        if self._session_id:
            run = self._ensure_run(self._session_id)
            run.busy = bool(busy)
            if not busy:
                run.clear_stream()
        self._emit_busy_sessions()
        if was_busy and not self._busy:
            QTimer.singleShot(0, self._drain_pending_followup)

    def _refresh_model_label(self, active_model: str | None = None) -> None:
        try:
            config = load_deepseek_config()
            model = (
                str(active_model or "").strip()
                or str(self._preferred_model or "").strip()
                or str(config.get(MODEL_KEY, "")).strip()
                or "模型"
            )
        except Exception:
            model = "模型"
        self._composer.set_model_label(model)
        self.model_changed.emit(model)

    def cleanup(self) -> None:
        self._signals_alive = False
        self._run_id_seq += 1
        self._run_id = self._run_id_seq
        self._pending_followup.clear()
        for run in list(self._runs.values()):
            if run.prepare_task is not None:
                try:
                    run.prepare_task.cancel()
                except Exception:
                    pass
            if run.task is not None:
                try:
                    run.task.cancel()
                except Exception:
                    pass
            run.busy = False
            run.clear_stream()
            self._unbind_chat_signals(run)
        self._runs.clear()
        self._cancel_prepare()
        self._cancel_task()
        try:
            self._signals.thinking_chunk.disconnect(self._on_thinking_chunk)
            self._signals.thinking_final.disconnect(self._on_thinking_final)
            self._signals.chunk.disconnect(self._on_chunk)
            self._signals.finished.disconnect(self._on_finished)
            self._signals.error.disconnect(self._on_error)
        except (TypeError, RuntimeError):
            pass
        try:
            self._prepare_signals.finished.disconnect(self._on_prepare_finished)
            self._prepare_signals.error.disconnect(self._on_prepare_error)
        except (TypeError, RuntimeError):
            pass
        # 关闭/卸载须同步落盘，不能走防抖
        self.persist_active_now()
        self._set_busy(False)
        self._emit_busy_sessions()
