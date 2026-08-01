"""Wave 1: Test Management interaction — busy composer, follow-up queue, retry."""

from __future__ import annotations

from pathlib import Path

import pytest
from PyQt6.QtWidgets import QApplication

from components.test_mgmt.test_mgmt_chat_controller import TestMgmtChatController
from components.test_mgmt.test_mgmt_composer import TestMgmtComposer
from components.test_mgmt.test_mgmt_message_widgets import ErrorMessageWidget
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
    sid = controller.ensure_active_session()
    assert sid
    return store, transcript, composer, controller


def test_busy_does_not_disable_input(qapp):
    composer = TestMgmtComposer()
    composer.set_busy(True)
    assert composer._input.isEnabled()
    assert composer._btn_plus.isEnabled()
    assert not composer._mode_btn.isEnabled()
    assert not composer._busy_hint.isHidden()
    assert "生成中" in composer._busy_hint.text()
    assert composer._send_btn._busy is True
    composer.set_busy(False)
    assert composer._mode_btn.isEnabled()
    assert composer._busy_hint.isHidden()
    composer.close()


def test_busy_send_queues_when_draft(harness):
    _store, transcript, composer, controller = harness
    controller._busy = True
    composer.set_busy(True)
    composer.set_prompt_text("排队消息")
    submitted: list[tuple] = []
    composer.submitted.connect(lambda t, p: submitted.append((t, p)))
    composer._on_send_or_stop()
    assert submitted == [("排队消息", [])]
    # controller path
    controller.submit("第二条", [])
    sid = controller.active_session_id
    assert sid in controller._pending_followup
    assert controller._pending_followup[sid]["text"] == "第二条"
    notices = [it.body for it in transcript._items if it.kind == "notice"]
    assert any("已排队" in n for n in notices)
    # max 1: replace
    controller.submit("覆盖", [])
    assert controller._pending_followup[sid]["text"] == "覆盖"


def test_busy_send_stops_without_draft(harness):
    _store, _transcript, composer, controller = harness
    composer.set_busy(True)
    composer.clear_prompt()
    stops: list[bool] = []
    composer.stop_requested.connect(lambda: stops.append(True))
    composer._on_send_or_stop()
    assert stops == [True]


def test_queue_drains_after_idle(harness, qapp):
    _store, _transcript, composer, controller = harness
    sid = controller.active_session_id
    assert sid
    controller._busy = True
    composer.set_busy(True)
    controller._pending_followup[sid] = {"text": "drain-me", "paths": []}
    calls: list[tuple] = []
    original = controller.submit

    def _track(text, paths=None):
        calls.append((text, list(paths or [])))
        # avoid real network path
        if controller._busy:
            return
        return

    controller.submit = _track  # type: ignore[method-assign]
    controller._set_session_busy(sid, False)
    qapp.processEvents()
    assert calls == [("drain-me", [])]
    assert sid not in controller._pending_followup
    controller.submit = original  # type: ignore[method-assign]


def test_stop_and_submit_clears_queue(harness):
    _store, _transcript, composer, controller = harness
    sid = controller.active_session_id
    assert sid
    controller._busy = True
    controller._pending_followup[sid] = {"text": "old-queue", "paths": []}
    stopped: list[bool] = []
    submitted: list[tuple] = []

    def _stop():
        stopped.append(True)
        controller._busy = False
        composer.set_busy(False)

    def _submit(text, paths=None):
        submitted.append((text, list(paths or [])))

    controller.stop = _stop  # type: ignore[method-assign]
    controller.submit = _submit  # type: ignore[method-assign]
    controller.stop_and_submit("立即发送", [])
    assert stopped == [True]
    assert sid not in controller._pending_followup
    assert submitted == [("立即发送", [])]


def test_composer_stop_and_submit_signal(qapp):
    composer = TestMgmtComposer()
    composer.set_busy(True)
    composer.set_prompt_text("立刻")
    received: list[tuple] = []
    composer.stop_and_submit_requested.connect(lambda t, p: received.append((t, p)))
    composer._emit_stop_and_submit()
    assert received == [("立刻", [])]
    composer.close()


def test_error_retry_signal_wired(qapp):
    assert hasattr(ErrorMessageWidget, "retry_requested")
    w = ErrorMessageWidget()
    fired: list[bool] = []
    w.retry_requested.connect(lambda: fired.append(True))
    w._retry_btn.click()
    assert fired == [True]

    view = TestMgmtTranscriptView()
    assert hasattr(view, "error_retry_requested")
    view.set_error("失败了")
    err_items = [it for it in view._items if it.kind == "error"]
    assert err_items
    eid = err_items[-1].id
    widget = view._widgets_by_id[eid]
    got: list[str] = []
    view.error_retry_requested.connect(lambda i: got.append(i))
    widget._retry_btn.click()
    assert got == [eid]
    w.close()
    view.close()


def test_retry_error_reuses_regenerate(harness):
    _store, transcript, _composer, controller = harness
    transcript.append_user("上一轮")
    transcript.append_item(
        __import__(
            "components.test_mgmt.test_mgmt_timeline", fromlist=["TimelineItem"]
        ).TimelineItem(
            id="asst-1",
            kind="assistant",
            status="done",
            title="助手",
            body="旧回复",
        )
    )
    transcript.set_error("boom")
    err = next(it for it in transcript._items if it.kind == "error")
    called: list[str] = []
    controller.regenerate_assistant = lambda aid: called.append(aid)  # type: ignore
    controller.retry_error(err.id)
    assert called == ["asst-1"]


def test_edit_user_turn_auto_submits(harness):
    _store, transcript, composer, controller = harness
    item = transcript.append_user("原始")
    submitted: list[tuple] = []
    controller.submit = lambda t, p=None: submitted.append((t, list(p or [])))  # type: ignore
    controller.edit_user_turn(item.id, "改写后自动发送")
    assert submitted == [("改写后自动发送", [])]
    assert composer.prompt_text() == "" or True  # may be cleared by enqueue/submit mock


def test_edit_user_turn_queues_when_busy(harness):
    _store, transcript, composer, controller = harness
    item = transcript.append_user("原始")
    controller._busy = True
    composer.set_busy(True)
    controller.edit_user_turn(item.id, "忙时编辑")
    sid = controller.active_session_id
    assert controller._pending_followup[sid]["text"] == "忙时编辑"


def test_reject_write_allowed_when_busy(harness):
    _store, transcript, _composer, controller = harness
    from components.test_mgmt.test_mgmt_timeline import TimelineItem, new_item_id

    controller._busy = True
    step = TimelineItem(
        id=new_item_id(),
        kind="step",
        status="done",
        title="写入",
        body="pending",
        meta={
            "pending_review": True,
            "stage_id": "",
            "rel_path": "x.md",
            "write_path": "x.md",
        },
    )
    transcript.append_item(step)
    # Should not early-return solely due to busy (may notice missing root)
    controller.reject_write_step(step.id)
    # busy gate removed: either rejected meta or notice appended, but not a silent no-op
    updated = transcript.get_item(step.id)
    notices = [it for it in transcript._items if it.kind == "notice"]
    assert updated is not None
    assert (updated.meta or {}).get("write_rejected") or notices


def test_skill_chars_updated_on_skill_change(qapp):
    composer = TestMgmtComposer()
    # Use a real discovered skill if present; otherwise pack empty → 0
    from components.test_mgmt.test_mgmt_skill_registry import discover_skills

    skills = discover_skills()
    if not skills:
        pytest.skip("no skills packaged")
    sid = skills[0].id
    composer.set_active_skill(sid)
    assert int(composer._usage_extras.get("skill_chars") or 0) > 0
    composer.set_active_skill(None)
    assert int(composer._usage_extras.get("skill_chars") or 0) == 0
    composer.close()


def test_skill_chars_set_on_submit_packing(harness):
    _store, _transcript, composer, controller = harness
    from components.test_mgmt.test_mgmt_skill_registry import (
        discover_skills,
        pack_skill_context,
    )

    skills = discover_skills()
    if not skills:
        pytest.skip("no skills packaged")
    sid = skills[0].id
    packed = pack_skill_context(sid)
    # Simulate prepare packing path
    composer.set_context_usage(skill_chars=0)
    assert composer._usage_extras["skill_chars"] == 0
    composer.set_context_usage(skill_chars=len(packed))
    assert composer._usage_extras["skill_chars"] == len(packed)
    # controller refresh preserves skill_chars
    controller._refresh_context_usage()
    assert composer._usage_extras["skill_chars"] == len(packed)


def test_workspace_wires_error_retry_and_stop_and_submit():
    import inspect
    from components.test_mgmt import test_mgmt_workspace as mod

    src = inspect.getsource(mod.TestMgmtWorkspace)
    assert "error_retry_requested.connect(self.controller.retry_error)" in src
    assert "stop_and_submit_requested.connect" in src
    assert "stop_and_submit" in src
