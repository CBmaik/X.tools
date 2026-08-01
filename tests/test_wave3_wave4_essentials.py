"""Wave 3–4 essentials: rules, MCP, native tools, history compression."""

from __future__ import annotations

import json

import pytest

from components.ai.conversation_history import (
    MAX_CHAT_MESSAGES,
    RECENT_MESSAGES_KEEP,
    summarize_old_messages,
    trim_messages,
)
from components.test_mgmt.test_mgmt_agent_tools import (
    AGENT_OPENAI_TOOLS,
    execute_tool,
    tool_calls_from_openai_message,
)
from components.test_mgmt.test_mgmt_mcp_registry import (
    execute_mcp_tool,
    list_mcp_tools,
    register_mcp_tool,
)
from components.test_mgmt.test_mgmt_rules import load_project_rules
from components.test_mgmt.test_mgmt_terminal_panel import TestMgmtTerminalPanel


def test_max_chat_messages_is_32():
    assert MAX_CHAT_MESSAGES == 32
    assert RECENT_MESSAGES_KEEP == 24


def test_summarize_old_messages_compresses():
    messages = [
        {"role": "user" if i % 2 == 0 else "assistant", "content": f"msg-{i}"}
        for i in range(40)
    ]
    out = summarize_old_messages(messages)
    assert len(out) <= MAX_CHAT_MESSAGES
    assert any("对话摘要" in m["content"] for m in out if m["role"] == "assistant")
    assert out[-1]["content"] == "msg-39"


def test_trim_messages_applies_summarize():
    messages = [
        {"role": "user" if i % 2 == 0 else "assistant", "content": f"x{i}"}
        for i in range(50)
    ]
    out = trim_messages(messages)
    assert len(out) <= MAX_CHAT_MESSAGES


def test_agent_openai_tools_exported():
    names = {item["function"]["name"] for item in AGENT_OPENAI_TOOLS}
    assert "shell" in names
    assert "grep" in names
    assert len(names) >= 10


def test_tool_calls_from_openai_message_dict():
    message = {
        "role": "assistant",
        "content": "",
        "tool_calls": [
            {
                "function": {
                    "name": "grep",
                    "arguments": json.dumps({"pattern": "foo"}),
                }
            }
        ],
    }
    calls = tool_calls_from_openai_message(message)
    assert len(calls) == 1
    assert calls[0]["name"] == "grep"
    assert calls[0]["arguments"]["pattern"] == "foo"


def test_mcp_registry_dispatch():
    register_mcp_tool("demo", lambda args: {"ok": True, "text": args.get("x", "")})
    assert "demo" in list_mcp_tools()
    r = execute_mcp_tool("mcp__demo", {"x": "hi"})
    assert r["ok"] is True
    assert r["text"] == "hi"


def test_execute_tool_mcp_prefix(tmp_path):
    register_mcp_tool("ping", lambda _args: {"ok": True, "text": "pong"})
    root = tmp_path / "p"
    root.mkdir()
    r = execute_tool("mcp__ping", {}, project_root=str(root))
    assert r["ok"] is True
    assert r["text"] == "pong"


def test_task_tool_stub(tmp_path):
    root = tmp_path / "p"
    root.mkdir()
    r = execute_tool("task", {"prompt": "analyze"}, project_root=str(root))
    assert r["ok"] is False
    assert "尚未启用" in str(r.get("error") or "")


def test_load_project_rules_agents_md(tmp_path):
    (tmp_path / "AGENTS.md").write_text("# Rules\nBe nice.", encoding="utf-8")
    text = load_project_rules(tmp_path)
    assert "Be nice" in text


def test_load_project_rules_cursor_dir(tmp_path):
    rules_dir = tmp_path / ".cursor" / "rules"
    rules_dir.mkdir(parents=True)
    (rules_dir / "test.md").write_text("Always test.", encoding="utf-8")
    text = load_project_rules(tmp_path)
    assert "Always test" in text


@pytest.fixture(scope="module")
def qapp():
    from PyQt6.QtWidgets import QApplication

    app = QApplication.instance()
    if app is None:
        app = QApplication([])
    return app


def test_terminal_panel_append(qapp):
    panel = TestMgmtTerminalPanel()
    panel.append_shell_output("echo hi", "hi\n", "", 0)
    body = panel._output.toPlainText()
    assert "$ echo hi" in body
    assert "hi" in body
    assert "[exit 0]" in body
    panel.clear()
    assert panel._output.toPlainText() == ""
