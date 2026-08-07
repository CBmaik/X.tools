"""每会话独立的生成运行态（支持多会话并行）。"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any


@dataclass
class SessionRun:
    """单个会话上的一次/当前生成任务。"""

    session_id: str
    run_id: int = 0
    busy: bool = False
    task: Any = None
    prepare_task: Any = None
    assistant_buffer: str = ""
    thinking_buffer: str = ""
    answer_started: bool = False
    agent_api_messages: list[dict[str, Any]] = field(default_factory=list)
    agent_config: dict[str, Any] = field(default_factory=dict)
    tool_round: int = 0
    turn_artifact_paths: list[str] = field(default_factory=list)
    turn_exec_tools: list[str] = field(default_factory=list)
    turn_exec_ok_tools: list[str] = field(default_factory=list)
    session_exec_ok_tools: list[str] = field(default_factory=list)
    submit_ctx: dict[str, Any] | None = None
    thinking_mode: bool = True
    attach_step_id: str | None = None
    prefetch_step_id: str | None = None
    awaiting_plan_result: bool = False
    messages_snapshot: list[dict[str, str]] = field(default_factory=list)
    chat_signals: Any = None
    # shell 轻确认：本会话始终允许 / 是否已确认过一次（跨 turn 保留）
    shell_allow_session: bool = False
    shell_confirmed_once: bool = False

    def clear_stream(self) -> None:
        self.assistant_buffer = ""
        self.thinking_buffer = ""
        self.answer_started = False
        self.task = None
        self.prepare_task = None
        self.submit_ctx = None
        self.agent_api_messages = []
        self.tool_round = 0
        self.turn_artifact_paths = []
        self.turn_exec_tools = []
        self.turn_exec_ok_tools = []
        self.attach_step_id = None
        self.prefetch_step_id = None
        self.awaiting_plan_result = False
        self.busy = False
        # shell_allow_session / shell_confirmed_once 跨 turn 保留


MAX_PARALLEL_SESSION_RUNS = 3
