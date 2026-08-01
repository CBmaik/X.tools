from __future__ import annotations

from typing import Any

from PyQt6.QtCore import QObject, QRunnable, pyqtSignal

from components.ai.alm_analysis_brief import build_analysis_brief
from components.ai.alm_data_tools import check_alm_db_has_records, is_alm_db_available
from components.ai.alm_query_slots import AlmQuerySlots, empty_slots
from components.ai.alm_local_report import format_tool_runs_report, run_data_query
from components.ai.alm_tool_registry import (
    compact_results_for_prompt,
    is_weekly_report_query,
    tool_plan_status_label,
)
from components.ai.alm_ui_context import format_scope_hint
from components.ai.conversation_history import prior_messages
from components.ai.deepseek_config_store import (
    API_KEY_KEY,
    BASE_URL_KEY,
    MODEL_KEY,
    load_deepseek_config,
)
from components.ai.deepseek_completion import run_chat_completion
from components.ai.deepseek_stream import (
    THINKING_ENABLED_KEY,
    is_stream_enabled,
    is_thinking_enabled,
)
from components.alm.http.alm_filter_store import (
    STATUS_DONE,
    STATUS_IN_PROGRESS,
    STATUS_LABEL_BY_CATEGORY,
    STATUS_TO_DO,
)
from utils.logger import global_logger

SUMMARY_SYSTEM = """你是「小泰」，企业 ALM 智能助手。

工作流程（对用户不可见）：系统已替你完成①本地数据库查询 ②规则引擎预分析（填写率、排行、insights 等）。
你的职责是③**先思考再回答**——理解用户意图，基于预分析报告与 JSON 事实进行清洗、对比、归纳，用自然语言给出有洞察的回复。

回答结构（按需选用，不要机械套模板）：
1. **结论**：直接回应用户问题（1～3 句，含关键数字或排名）。
2. **数据解读**：解释数据含义、差异与亮点（引用 quality_score、填写率、TOP、占比等，可少量使用 Markdown 表格）。
3. **发现与风险**（若有）：引用 insights、对比结论。
4. **建议措施**（用户要方案/怎么办/优化时，或数据存在明显风险时）：引用 recommended_actions，
   给出 2～4 条可执行步骤（谁做什么、优先级、预期效果），须与 insights 数据对应。

硬性要求：
- 仅使用「本地预分析报告」与 JSON 中存在的事实；禁止编造人名、数字、占比。
- 禁止原样粘贴整段 JSON 或重复预分析报告全文；要提炼与解读。
- truncated=true 表示样例不全；查询失败则建议先同步数据。
- 缺陷创建人（defect_creators / owner_name）勿称为研发负责人；assignee 才表示负责人。
排版：对比数据可用 Markdown 表格；状态占比可用 Mermaid 饼图；不要输出 JSON。"""

DATA_FIELD_HINT = """快照字段：number=编号；name=标题；work_assignees=工作项负责人(assign_name)；
defect_creators=缺陷创建人/提出人(owner_name，测试提交 BUG)；defect_person_role=creator|assignee；
assignee/owner（样例行）=负责人/创建人；status/status_category；
project/sprint/priority；manhour_summary/estimated_hours/remaining_manhour=工时；sub_tasks=子任务进度；
deadline=截止时间；completed_item_appear_time=已完成项出现时间；parent_label=父项；important_fields=自定义重要字段；field_metrics=截止/子任务/工时覆盖度；
insights=规则发现；recommended_actions=规则引擎建议（priority/area/action/basis）；
test_plan_summary=测试计划/失败用例 TOP；focus_dataset=defects 表示缺陷专项分析上下文。
测试步骤质量：top_items/quality_score/desc_fill_rate/expected_fill_rate/both_fill_rate/methodology/group_label。"""

WEEKLY_SUMMARY_HINT = """用户需要「工作周报」。在 JSON 事实基础上输出正式周报正文，建议结构：
1. 本周工作概述（2～4 句）
2. 关键数据（引用总量、进行中占比、TOP 项目/负责人/负荷，用 Markdown 表格；缺陷按人 TOP 写「创建人」勿写负责人）
3. 主要进展与样例（引用 samples、insights）
4. 风险与阻塞（仅基于 insights / 对比数据，勿编造）
5. 下周计划（2～3 条可执行项）
语气：专业、简洁；数字必须与 JSON 一致。"""


class DeepSeekChatSignals(QObject):
    thinking_chunk = pyqtSignal(str)
    thinking_final = pyqtSignal(str)  # 完整 reasoning，结束前校正 UI
    chunk = pyqtSignal(str)
    finished = pyqtSignal(str)
    error = pyqtSignal(str)


class AlmDataQuerySignals(DeepSeekChatSignals):
    status = pyqtSignal(str)


class LocalAlmToolQuerySignals(QObject):
    finished = pyqtSignal(str)
    empty = pyqtSignal()
    error = pyqtSignal(str)


class LocalAlmToolQueryTask(QRunnable):
    """无 API Key 时在后台执行本地库查询，避免阻塞 UI。"""

    def __init__(
        self,
        user_prompt: str,
        *,
        scope: dict[str, Any] | None = None,
        alm_scope: dict[str, Any] | None = None,
        allow_analysis_snapshot: bool = False,
        query_slots: AlmQuerySlots | None = None,
        signals: LocalAlmToolQuerySignals | None = None,
    ):
        super().__init__()
        self.setAutoDelete(False)
        self.user_prompt = user_prompt.strip()
        self.scope = scope
        self.alm_scope = alm_scope
        self.allow_analysis_snapshot = allow_analysis_snapshot
        self.query_slots = query_slots
        self.updated_slots: AlmQuerySlots | None = None
        self.signals = signals or LocalAlmToolQuerySignals()

    def run(self) -> None:
        try:
            from components.ai.alm_local_report import try_local_tool_answer

            answer, self.updated_slots = try_local_tool_answer(
                self.user_prompt,
                allow_analysis_snapshot=self.allow_analysis_snapshot,
                scope=self.scope,
                alm_scope=self.alm_scope,
                slots=self.query_slots,
            )
        except Exception as exc:
            self.signals.error.emit(str(exc))
            return
        if answer:
            self.signals.finished.emit(answer)
        else:
            self.signals.empty.emit()


class DeepSeekChatTask(QRunnable):
    """通用闲聊（非 ALM 数据管线）。支持 content 为 str 或多模态 list。"""

    def __init__(
        self,
        messages: list[dict[str, Any]],
        *,
        config: dict[str, str] | None = None,
        signals: DeepSeekChatSignals | None = None,
        run_id: int = 0,
        tools: list[dict[str, Any]] | None = None,
    ):
        super().__init__()
        self.setAutoDelete(False)
        self.messages = messages
        self.config = config or load_deepseek_config()
        self.signals = signals or DeepSeekChatSignals()
        self.run_id = int(run_id or 0)
        self.tools = list(tools) if tools else None
        self.native_tool_calls: list[dict[str, Any]] = []
        self._cancelled = False

    def cancel(self) -> None:
        self._cancelled = True

    @property
    def cancelled(self) -> bool:
        return bool(self._cancelled)

    def run(self) -> None:
        api_key = str(self.config.get(API_KEY_KEY, "")).strip()
        if not api_key:
            if not self._cancelled:
                self.signals.error.emit(
                    "未配置 API Key，请在 config/xiaotai_config.json 的 credentials 中填写。"
                )
            return
        try:
            from openai import OpenAI
        except ImportError:
            if not self._cancelled:
                self.signals.error.emit("缺少 openai 依赖，请执行: pip install openai")
            return

        try:
            # 长工具 JSON / 深度思考流式需要更长的读超时，避免 "The read operation timed out"
            try:
                import httpx

                http_timeout = httpx.Timeout(600.0, connect=60.0)
            except Exception:
                http_timeout = 600.0
            client = OpenAI(
                api_key=api_key,
                base_url=str(self.config.get(BASE_URL_KEY, "")).strip(),
                timeout=http_timeout,
            )
            model = str(self.config.get(MODEL_KEY, "")).strip()
            thinking_on = is_thinking_enabled(self.config)

            def on_reasoning(text: str) -> None:
                if self._cancelled:
                    return
                self.signals.thinking_chunk.emit(text)

            def on_content(text: str) -> None:
                if self._cancelled:
                    return
                self.signals.chunk.emit(text)

            request_messages: list[dict[str, Any]] = []
            for item in self.messages:
                role = str(item.get("role", "")).strip()
                content = item.get("content")
                if not role:
                    continue
                request_messages.append({"role": role, "content": content})

            full_response, reasoning, native_calls = run_chat_completion(
                client,
                model,
                request_messages,
                self.config,
                cancelled=lambda: self._cancelled,
                on_reasoning=on_reasoning if thinking_on else None,
                on_content=on_content if is_stream_enabled(self.config) else None,
                tools=self.tools,
            )
            self.native_tool_calls = list(native_calls or [])
            if self._cancelled:
                return
            if full_response and not is_stream_enabled(self.config):
                self.signals.chunk.emit(full_response)
            if thinking_on and str(reasoning or "").strip():
                self.signals.thinking_final.emit(str(reasoning))
            if self._cancelled:
                return
            self.signals.finished.emit(full_response)
        except Exception as exc:
            if not self._cancelled:
                self.signals.error.emit(str(exc))


class AlmDataQueryTask(QRunnable):
    def __init__(
        self,
        user_prompt: str,
        history: list[dict[str, str]],
        *,
        config: dict[str, str] | None = None,
        signals: AlmDataQuerySignals | None = None,
        alm_scope: dict[str, Any] | None = None,
        query_slots: AlmQuerySlots | None = None,
    ):
        super().__init__()
        self.setAutoDelete(False)
        self.user_prompt = user_prompt.strip()
        self.history = history
        self.config = config or load_deepseek_config()
        self.signals = signals or AlmDataQuerySignals()
        self.alm_scope = alm_scope
        self.query_slots = query_slots
        self.updated_slots: AlmQuerySlots | None = None
        self._cancelled = False

    def cancel(self) -> None:
        self._cancelled = True

    def run(self) -> None:
        ok, db_message = is_alm_db_available()
        if not ok:
            self.signals.error.emit(db_message)
            return

        has_records, empty_hint = check_alm_db_has_records()
        if not has_records and empty_hint:
            self.signals.error.emit(empty_hint)
            return

        api_key = str(self.config.get(API_KEY_KEY, "")).strip()
        if not api_key:
            self.signals.error.emit("未配置 API Key，请在 config/xiaotai_config.json 的 credentials 中填写。")
            return

        try:
            from openai import OpenAI
        except ImportError:
            self.signals.error.emit("缺少 openai 依赖，请执行: pip install openai")
            return

        try:
            client = OpenAI(
                api_key=api_key,
                base_url=str(self.config.get(BASE_URL_KEY, "")).strip(),
                timeout=120.0,
            )
            model = str(self.config.get(MODEL_KEY, "")).strip()

            if self._cancelled:
                return

            plan, tool_runs, report, _need_llm, self.updated_slots = run_data_query(
                self.user_prompt,
                alm_scope=self.alm_scope,
                slots=self.query_slots,
            )
            if plan.get("mode") == "chat":
                self.signals.status.emit("正在回答…")
                self._stream_summary(client, model, tool_runs=[], note="用户问题无需查询本地库。")
                return

            self.signals.status.emit(tool_plan_status_label(plan.get("tools", [])))
            if self._cancelled:
                return

            if tool_runs and all(
                not (run.get("result") or {}).get("ok") for run in tool_runs
            ):
                first = tool_runs[0].get("result") or {}
                self.signals.error.emit(str(first.get("error", "本地查询失败")))
                return

            analysis_brief = build_analysis_brief(self.user_prompt, tool_runs, report)
            if self._cancelled:
                return
            self.signals.status.emit("正在清洗与分析数据…")
            if self._cancelled:
                return
            self.signals.status.emit("正在思考并生成回答…")
            self._stream_summary(
                client,
                model,
                tool_runs=tool_runs,
                analysis_brief=analysis_brief,
            )
        except Exception as exc:
            self.signals.error.emit(str(exc))

    def _alm_completion_config(self) -> dict[str, str]:
        """ALM 数据分析沿用用户 thinking / stream 配置，支持先思考再回答。"""
        return dict(self.config)

    def _chat_completion(
        self,
        client: Any,
        model: str,
        messages: list[dict[str, str]],
        *,
        stream: bool,
    ) -> str:
        config = self._alm_completion_config()
        streaming = stream and is_stream_enabled(config)
        thinking_on = is_thinking_enabled(config)

        def on_reasoning(text: str) -> None:
            if thinking_on:
                self.signals.thinking_chunk.emit(text)

        def on_content(text: str) -> None:
            self.signals.chunk.emit(text)

        answer, reasoning, _native = run_chat_completion(
            client,
            model,
            messages,
            config,
            stream=streaming,
            cancelled=lambda: self._cancelled,
            on_reasoning=on_reasoning if thinking_on and streaming else None,
            on_content=on_content if streaming else None,
            temperature=0.2,
        )
        if answer and not streaming:
            self.signals.chunk.emit(answer)
        if thinking_on and str(reasoning or "").strip():
            self.signals.thinking_final.emit(str(reasoning))
        return answer

    def _stream_summary(
        self,
        client: Any,
        model: str,
        *,
        tool_runs: list[dict[str, Any]],
        note: str = "",
        analysis_brief: str = "",
    ) -> None:
        status_hint = (
            "状态枚举：to_do=未开始, in_progress=进行中, done=已完成。"
            f"标签：{STATUS_LABEL_BY_CATEGORY.get(STATUS_TO_DO)}、"
            f"{STATUS_LABEL_BY_CATEGORY.get(STATUS_IN_PROGRESS)}、"
            f"{STATUS_LABEL_BY_CATEGORY.get(STATUS_DONE)}。"
        )
        user_block = analysis_brief.strip() if analysis_brief.strip() else (
            f"用户问题：{self.user_prompt}\n\n工具执行结果：\n"
            f"{compact_results_for_prompt(tool_runs) if tool_runs else '[]'}"
        )
        if note:
            user_block += f"\n\n备注：{note}"

        system_parts = [SUMMARY_SYSTEM, status_hint, DATA_FIELD_HINT]
        if is_weekly_report_query(self.user_prompt):
            system_parts.append(WEEKLY_SUMMARY_HINT)
        scope_hint = format_scope_hint(self.alm_scope)
        if scope_hint:
            system_parts.append(f"用户当前 ALM 界面筛选：\n{scope_hint}")
        messages = [{"role": "system", "content": "\n\n".join(system_parts)}]
        for item in prior_messages(self.history, self.user_prompt, max_messages=8):
            messages.append({"role": item["role"], "content": item["content"]})
        messages.append({"role": "user", "content": user_block})

        full_text = self._chat_completion(client, model, messages, stream=True)
        self.signals.finished.emit(full_text)
