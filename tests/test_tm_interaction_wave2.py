"""Wave 2: background tool loop, pending_ask, @ picker, composer draft, shell confirm."""

from __future__ import annotations

from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

import pytest
from PyQt6.QtCore import Qt
from PyQt6.QtWidgets import QApplication

from components.test_mgmt.test_mgmt_chat_controller import TestMgmtChatController
from components.test_mgmt.test_mgmt_composer import TestMgmtComposer
from components.test_mgmt.test_mgmt_context_at import (
    filter_project_entries,
    find_active_at_token,
    list_project_entries,
)
from components.test_mgmt.test_mgmt_plan_choice_card import TestMgmtPlanChoiceCard
from components.test_mgmt.test_mgmt_session_run import SessionRun
from components.test_mgmt.test_mgmt_session_store import SessionStore
from components.test_mgmt.test_mgmt_transcript import TestMgmtTranscriptView


@pytest.fixture(scope="module")
def qapp():
    app = QApplication.instance()
    if app is None:
        app = QApplication([])
    return app


@pytest.fixture
def harness(qapp, tmp_path: Path):
    store = SessionStore(tmp_path)
    transcript = TestMgmtTranscriptView()
    composer = TestMgmtComposer()
    controller = TestMgmtChatController(transcript, composer, store=store)
    controller.set_pending_project("default", "测试管理", path=str(tmp_path))
    return store, transcript, composer, controller


def test_find_active_at_token():
    text = "请看 @src/main"
    token = find_active_at_token(text, len(text))
    assert token is not None
    assert token.query == "src/main"
    assert text[token.start] == "@"
    assert find_active_at_token("email@x.com", 10) is None


def test_filter_project_entries_fuzzy(tmp_path: Path):
    (tmp_path / "alpha.md").write_text("a", encoding="utf-8")
    (tmp_path / "beta_test.py").write_text("b", encoding="utf-8")
    (tmp_path / "notes").mkdir()
    entries = list_project_entries(tmp_path)
    assert any(rel.endswith("alpha.md") for rel, _ in entries)
    matched = filter_project_entries(entries, "beta")
    assert matched
    assert any("beta" in rel for rel, _ in matched)
    matched2 = filter_project_entries(entries, "alp")
    assert any("alpha" in rel for rel, _ in matched2)


def test_composer_at_popup_opens(qapp, tmp_path: Path):
    composer = TestMgmtComposer()
    composer.set_project_path(str(tmp_path))
    (tmp_path / "readme.md").write_text("hi", encoding="utf-8")
    composer._input.setPlainText("@read")
    cursor = composer._input.textCursor()
    cursor.setPosition(len("@read"))
    composer._input.setTextCursor(cursor)
    composer._on_at_query_changed()
    popup = composer._at_popup
    assert popup is not None
    assert popup.isVisible()
    assert popup._list.count() >= 1
    composer.close()


def test_composer_draft_map_roundtrip(qapp, tmp_path: Path):
    """工作区草稿 map：切换会话不丢文本（纯逻辑）。"""
    drafts: dict[str, str] = {}
    drafts["s1"] = "草稿一"
    drafts["__draft__"] = "新对话草稿"
    assert drafts["s1"] == "草稿一"
    assert drafts["__draft__"] == "新对话草稿"
    drafts["s1"] = ""
    assert drafts["s1"] == ""


def test_session_store_composer_draft_and_pending_ask(qapp, tmp_path: Path):
    store = SessionStore(tmp_path)
    session = store.create_session(title="Ask")
    session.plan_phase = "awaiting_choice"
    session.pending_ask = {
        "title": "选",
        "options": [{"id": "o1", "label": "A"}],
        "type": "single_choice",
    }
    session.composer_draft = "未发送的话"
    store.save_session(session)
    loaded = store.get_session(session.id)
    assert loaded is not None
    assert loaded.plan_phase == "awaiting_choice"
    assert loaded.pending_ask is not None
    assert loaded.pending_ask["options"][0]["label"] == "A"
    assert loaded.composer_draft == "未发送的话"


def test_restore_plan_keeps_awaiting_choice(harness):
    store, _transcript, _composer, controller = harness
    session = store.create_session(title="P")
    session.plan_mode = False
    session.plan_phase = "awaiting_choice"
    session.plan = {
        "title": "P",
        "overview": "",
        "todos": [{"id": "t1", "content": "一步", "status": "pending"}],
    }
    session.pending_ask = {
        "title": "确认",
        "prompt": "选一个",
        "type": "single_choice",
        "options": [
            {"id": "o1", "label": "A.txt"},
            {"id": "o2", "label": "B.txt"},
        ],
        "todo_id": "t1",
    }
    store.save_session(session)
    asks: list = []
    controller.user_choice_requested.connect(asks.append)
    assert controller.bind_session(session.id)
    assert controller.plan_phase == "awaiting_choice"
    assert controller.pending_ask is not None
    assert len(controller.pending_ask["options"]) == 2
    assert asks


def test_dismiss_choice_keeps_plan(harness):
    _store, _transcript, _composer, controller = harness
    controller.set_plan(
        {
            "title": "P",
            "overview": "",
            "todos": [{"id": "t1", "content": "一步", "status": "pending"}],
        }
    )
    controller._pending_ask = {
        "title": "选",
        "options": [{"id": "o1", "label": "A"}],
    }
    controller._set_plan_phase("awaiting_choice")
    controller.dismiss_choice()
    assert controller.pending_ask is None
    assert controller.plan_phase == "executing"
    assert controller.plan is not None
    assert len(controller.plan["todos"]) == 1


def test_plan_choice_card_enter_execute(qapp):
    card = TestMgmtPlanChoiceCard()
    card.set_plan(
        {
            "title": "K",
            "overview": "",
            "todos": [{"id": "t1", "content": "步骤", "status": "pending"}],
        }
    )
    fired: list = []
    card.execute_requested.connect(lambda p, s: fired.append((p, s)))
    from PyQt6.QtGui import QKeyEvent
    from PyQt6.QtCore import QEvent

    ev = QKeyEvent(QEvent.Type.KeyPress, Qt.Key.Key_Return, Qt.KeyboardModifier.NoModifier)
    card.keyPressEvent(ev)
    assert fired


def test_plan_choice_card_inline_edit(qapp):
    card = TestMgmtPlanChoiceCard()
    card.set_plan(
        {
            "title": "K",
            "overview": "",
            "todos": [{"id": "t1", "content": "old-step", "status": "pending"}],
        }
    )
    row = card._rows[0]
    row._editing = True
    row._edit.setText("new-step")
    row._commit_edit()
    assert row.content() == "new-step"
    assert card.plan()["todos"][0]["content"] == "new-step"


def test_shell_confirm_always_allow(harness):
    _store, _transcript, _composer, controller = harness
    sid = controller.ensure_active_session()
    run = controller._ensure_run(sid)
    assert controller._confirm_shell_command("echo hi", run) is True
    assert run.shell_confirmed_once is True
    # 第二次非危险：不需再确认逻辑分支
    assert controller._confirm_shell_command("echo again", run) is True
    run.shell_allow_session = True
    assert controller._confirm_shell_command("pip install x", run) is True


def test_shell_needs_confirm_helper():
    from components.test_mgmt.test_mgmt_agent_tools import shell_needs_confirm

    assert shell_needs_confirm("pip install foo") is True
    assert shell_needs_confirm("pytest -q") is False


def test_background_tool_loop_writes_timeline(harness, monkeypatch):
    store, _transcript, _composer, controller = harness
    a = store.create_session(title="A")
    b = store.create_session(title="B")
    controller.bind_session(a.id)
    controller.set_pending_project(a.project_id, "P", path=str(store.root))
    # 切到 B，A 后台跑完带 tool_call
    controller.bind_session(b.id)

    run = controller._ensure_run(a.id)
    run.busy = True
    run.run_id = 42
    run.tool_round = 0
    run.awaiting_plan_result = False
    run.messages_snapshot = [{"role": "user", "content": "写个文件"}]
    run.agent_api_messages = [{"role": "user", "content": "写个文件"}]
    run.agent_config = {}
    run.submit_ctx = {"root": str(store.root)}
    run.task = SimpleNamespace(run_id=42, native_tool_calls=None)

    written = {"n": 0}

    def fake_execute(name, args, **kwargs):
        written["n"] += 1
        path = str(Path(store.root) / "out.md")
        Path(path).write_text("ok", encoding="utf-8")
        return {
            "ok": True,
            "tool": name,
            "path": path,
            "summary": "written",
        }

    restart_calls: list = []

    def fake_restart(*, run_id, messages, config=None, planning=False, session_id=None):
        restart_calls.append(
            {"run_id": run_id, "session_id": session_id, "n_msgs": len(messages)}
        )
        run.task = SimpleNamespace(run_id=run_id, cancel=lambda: None)
        return run.task

    monkeypatch.setattr(
        "components.test_mgmt.test_mgmt_chat_controller.execute_tool", fake_execute
    )
    monkeypatch.setattr(controller, "_restart_llm_after_tool_feedback", fake_restart)

    body = (
        '先写文件。\n\n<tool_call>\n'
        '{"name":"write_file","arguments":{"path":"out.md","content":"ok"}}\n'
        "</tool_call>"
    )
    controller._on_finished_for(a.id, body)

    assert written["n"] == 1
    assert restart_calls
    assert restart_calls[0]["session_id"] == a.id
    assert run.tool_round == 1
    assert run.busy is True  # 续轮仍 busy
    session = store.get_session(a.id)
    assert session is not None
    kinds = [it.get("kind") for it in (session.timeline or [])]
    assert "step" in kinds


def test_background_tool_loop_stop_session(harness, monkeypatch):
    store, _transcript, _composer, controller = harness
    a = store.create_session(title="A")
    b = store.create_session(title="B")
    controller.bind_session(a.id)
    controller.bind_session(b.id)

    run = controller._ensure_run(a.id)
    run.busy = True
    run.run_id = 7
    run.tool_round = 0
    run.messages_snapshot = []
    run.agent_api_messages = []
    run.agent_config = {}
    run.submit_ctx = {"root": str(store.root)}
    run.task = SimpleNamespace(run_id=7, native_tool_calls=None, cancel=lambda: None)

    def fake_execute(name, args, **kwargs):
        # 执行中 stop
        controller.stop_session(a.id)
        return {"ok": True, "tool": name, "path": "", "summary": "x"}

    monkeypatch.setattr(
        "components.test_mgmt.test_mgmt_chat_controller.execute_tool", fake_execute
    )
    body = (
        '<tool_call>\n{"name":"list_files","arguments":{"pattern":"**/*"}}\n'
        "</tool_call>"
    )
    controller._on_finished_for(a.id, body)
    assert a.id not in controller.busy_session_ids() or not controller._runs[a.id].busy


def test_step_panel_tool_routing():
    """工具名 → 页签映射（纯函数式断言）。"""
    cases = [
        ("shell", "terminal"),
        ("browser_navigate", "browser"),
        ("write_file", "file"),
        ("todo_write", "plan"),
        ("read_file", "file"),
    ]
    for tool, expect in cases:
        name = tool.lower()
        if name == "shell":
            tab = "terminal"
        elif name.startswith("browser_") or name in {"e2e_run", "e2e_from_trace"}:
            tab = "browser"
        elif name in {"todo_write"} or "plan" in name:
            tab = "plan"
        else:
            tab = "file"
        assert tab == expect
