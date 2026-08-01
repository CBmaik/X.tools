"""多会话并行 busy：切换不停跑、stop 作用域、列表 busy set。"""

from __future__ import annotations

from pathlib import Path
from types import SimpleNamespace

import pytest
from PyQt6.QtWidgets import QApplication

from components.test_mgmt.test_mgmt_chat_controller import TestMgmtChatController
from components.test_mgmt.test_mgmt_composer import TestMgmtComposer
from components.test_mgmt.test_mgmt_left_panel import TestMgmtLeftPanel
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
    return store, transcript, composer, controller


def _mark_busy(controller: TestMgmtChatController, session_id: str, *, run_id: int = 1):
    run = controller._ensure_run(session_id)
    run.run_id = run_id
    run.busy = True
    run.task = SimpleNamespace(run_id=run_id, cancel=lambda: None)
    controller._runs[session_id] = run
    if controller.active_session_id == session_id:
        controller._busy = True
        controller._run_id = run_id
        controller._task = run.task
        controller._composer.set_busy(True)
    controller._emit_busy_sessions()
    return run


def test_left_panel_set_busy_sessions_multi(qapp, tmp_path: Path):
    store = SessionStore(tmp_path)
    panel = TestMgmtLeftPanel(store=store)
    a = store.create_session(title="A", project_name="P")
    b = store.create_session(title="B", project_name="P")
    panel.refresh_tree(select_session_id=a.id)

    panel.set_busy_sessions({a.id, b.id})
    assert panel._busy_session_ids == {a.id, b.id}
    assert panel._delegate._busy_session_ids == {a.id, b.id}
    assert panel._breath_timer.isActive()

    panel.set_session_activity(a.id, busy=False)
    assert panel._busy_session_ids == {b.id}

    panel.set_busy_sessions([])
    assert panel._busy_session_ids == set()
    assert not panel._breath_timer.isActive()


def test_two_sessions_parallel_busy_set(harness):
    store, _transcript, composer, controller = harness
    a = store.create_session(title="A")
    b = store.create_session(title="B")
    controller.bind_session(a.id)
    _mark_busy(controller, a.id, run_id=11)

    busy_events: list[set[str]] = []
    controller.busy_sessions_changed.connect(
        lambda ids: busy_events.append(set(ids or []))
    )

    controller.bind_session(b.id)
    assert controller.active_session_id == b.id
    assert controller.busy is False  # 前台 B 未 busy
    assert composer._busy is False
    assert a.id in controller.busy_session_ids()
    # A 的 task 仍在
    assert controller._runs[a.id].busy is True
    assert controller._runs[a.id].task is not None

    _mark_busy(controller, b.id, run_id=22)
    assert controller.busy is True
    assert controller.busy_session_ids() == {a.id, b.id}


def test_bind_does_not_stop_background(harness):
    store, _transcript, _composer, controller = harness
    a = store.create_session(title="A")
    b = store.create_session(title="B")
    controller.bind_session(a.id)
    run = _mark_busy(controller, a.id, run_id=7)
    cancelled = {"n": 0}

    def _cancel():
        cancelled["n"] += 1

    run.task = SimpleNamespace(run_id=7, cancel=_cancel)
    controller._task = run.task

    controller.bind_session(b.id)
    assert cancelled["n"] == 0
    assert controller._runs[a.id].busy is True
    assert controller._runs[a.id].task is not None


def test_stop_only_clears_target_session(harness):
    store, _transcript, _composer, controller = harness
    a = store.create_session(title="A")
    b = store.create_session(title="B")
    controller.bind_session(a.id)
    _mark_busy(controller, a.id, run_id=1)
    controller.bind_session(b.id)
    _mark_busy(controller, b.id, run_id=2)

    assert controller.busy_session_ids() == {a.id, b.id}
    controller.stop()  # 只停前台 B
    assert a.id in controller.busy_session_ids()
    assert b.id not in controller.busy_session_ids()
    assert controller.busy is False

    controller.stop_session(a.id)
    assert controller.busy_session_ids() == set()


def test_hydrate_restores_streaming_buffers(harness):
    store, transcript, composer, controller = harness
    a = store.create_session(title="A")
    b = store.create_session(title="B")
    controller.bind_session(a.id)
    run = _mark_busy(controller, a.id, run_id=9)
    run.assistant_buffer = "半段回复"
    run.thinking_buffer = "思考中"
    run.answer_started = True
    controller._assistant_buffer = "半段回复"
    controller._thinking_buffer = "思考中"
    controller._answer_started = True

    controller.bind_session(b.id)
    assert "半段回复" not in (transcript._assistant_buffer or "")

    controller.bind_session(a.id)
    assert controller.busy is True
    assert composer._busy is True or controller._busy is True
    assert controller._assistant_buffer == "半段回复"
    assert controller._thinking_buffer == "思考中"


def test_background_chunk_does_not_touch_foreground(harness):
    store, transcript, _composer, controller = harness
    a = store.create_session(title="A")
    b = store.create_session(title="B")
    controller.bind_session(a.id)
    _mark_busy(controller, a.id, run_id=3)
    controller.bind_session(b.id)
    transcript.begin_assistant(thinking_mode=False)
    transcript.set_assistant_body("前台B")

    controller._on_chunk_for(a.id, "后台A增量")
    assert controller._runs[a.id].assistant_buffer.endswith("后台A增量")
    assert "后台A增量" not in (transcript._assistant_buffer or "")
    assert "前台B" in (transcript._assistant_buffer or "")


def test_session_run_clear_stream():
    run = SessionRun(session_id="x", busy=True, assistant_buffer="z")
    run.clear_stream()
    assert run.busy is False
    assert run.assistant_buffer == ""


def test_background_finished_runs_tool_loop(harness, monkeypatch, tmp_path: Path):
    """后台 _on_finished 须跑 tool 环并写 timeline，而非直接落盘跳过。"""
    store, _transcript, _composer, controller = harness
    a = store.create_session(title="BgTools")
    b = store.create_session(title="Fg")
    controller.bind_session(a.id)
    controller.bind_session(b.id)

    run = controller._ensure_run(a.id)
    run.busy = True
    run.run_id = 99
    run.tool_round = 0
    run.awaiting_plan_result = False
    run.messages_snapshot = [{"role": "user", "content": "ls"}]
    run.agent_api_messages = [{"role": "user", "content": "ls"}]
    run.agent_config = {}
    run.submit_ctx = {"root": str(tmp_path)}
    run.task = SimpleNamespace(run_id=99, native_tool_calls=None)

    exec_names: list[str] = []

    def fake_execute(name, args, **kwargs):
        exec_names.append(str(name))
        return {"ok": True, "tool": name, "path": "", "files": [], "summary": "ok"}

    restarts: list[str] = []

    def fake_restart(*, run_id, messages, config=None, planning=False, session_id=None):
        restarts.append(str(session_id or ""))
        run.task = SimpleNamespace(run_id=run_id, cancel=lambda: None)
        return run.task

    monkeypatch.setattr(
        "components.test_mgmt.test_mgmt_chat_controller.execute_tool", fake_execute
    )
    monkeypatch.setattr(controller, "_restart_llm_after_tool_feedback", fake_restart)

    body = (
        '<tool_call>\n{"name":"list_files","arguments":{"pattern":"**/*"}}\n'
        "</tool_call>"
    )
    controller._on_finished_background(run, body)
    assert exec_names == ["list_files"]
    assert restarts == [a.id]
    assert run.tool_round == 1
    session = store.get_session(a.id)
    assert session is not None
    assert any(it.get("kind") == "step" for it in (session.timeline or []))
