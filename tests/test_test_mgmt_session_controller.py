"""Controller session bind / persist / replay (no live API)."""

from __future__ import annotations

from pathlib import Path

import pytest
from PyQt6.QtWidgets import QApplication

from components.test_mgmt.test_mgmt_chat_controller import TestMgmtChatController
from components.test_mgmt.test_mgmt_composer import TestMgmtComposer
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
    controller = TestMgmtChatController(
        transcript, composer, store=store
    )
    return store, transcript, composer, controller


def test_ensure_active_session_creates(harness):
    store, _transcript, _composer, controller = harness
    controller.set_pending_project("default", "测试管理")
    sid = controller.ensure_active_session()
    assert sid
    assert controller.active_session_id == sid
    assert store.get_session(sid) is not None
    assert controller.messages() == []


def test_ensure_active_requires_project(harness):
    _store, _transcript, _composer, controller = harness
    required: list[bool] = []
    controller.project_required.connect(lambda: required.append(True))
    assert controller.ensure_active_session() is None
    assert required == [True]
    assert controller.active_session_id is None


def test_begin_draft_clears_without_persist(harness):
    store, _transcript, _composer, controller = harness
    session = store.create_session(title="旧")
    session.messages = [{"role": "user", "content": "keep"}]
    store.save_session(session)
    controller.bind_session(session.id)
    controller.begin_draft()
    assert controller.is_draft
    assert controller.active_session_id is None
    # 原会话仍在树上
    assert store.get_session(session.id) is not None
    assert store.get_session(session.id).messages[0]["content"] == "keep"


def test_bind_session_replays_messages(harness):
    store, transcript, composer, controller = harness
    session = store.create_session(title="旧任务")
    session.messages = [
        {"role": "user", "content": "生成登录用例"},
        {"role": "assistant", "content": "## 用例\n- 登录成功"},
    ]
    session.active_skill_id = "web-test-case"
    store.save_session(session)

    assert controller.bind_session(session.id) is True
    assert controller.active_session_id == session.id
    assert len(controller.messages()) == 2
    assert composer.active_skill_id() == "web-test-case"
    html = transcript._prefix_html
    assert "生成登录用例" in html
    assert "登录成功" in html or "用例" in html


def test_switch_persists_previous(harness):
    store, _transcript, composer, controller = harness
    a = store.create_session(title="A")
    b = store.create_session(title="B")
    controller.bind_session(a.id)
    controller._messages = [{"role": "user", "content": "来自 A 的消息"}]
    composer.set_active_skill("test-case-review")
    controller.bind_session(b.id)

    restored = store.get_session(a.id)
    assert restored is not None
    assert restored.messages[0]["content"] == "来自 A 的消息"
    assert restored.active_skill_id == "test-case-review"
    assert controller.active_session_id == b.id
    assert controller.messages() == []


def test_switch_without_edits_does_not_reorder(harness):
    """仅点击切换会话时不应改写 updated_at，避免左侧列表乱序。"""
    store, _transcript, _composer, controller = harness
    a = store.create_session(title="A", project_name="P")
    b = store.create_session(title="B", project_name="P")
    a.messages = [{"role": "user", "content": "消息 A"}]
    b.messages = [{"role": "user", "content": "消息 B"}]
    store.save_session(a)
    store.save_session(b)
    order_before = [s.id for s in store.list_sessions(a.project_id)]
    stamp_a = store.get_session(a.id).updated_at
    stamp_b = store.get_session(b.id).updated_at

    controller.bind_session(a.id)
    controller.bind_session(b.id)
    controller.bind_session(a.id)

    assert store.get_session(a.id).updated_at == stamp_a
    assert store.get_session(b.id).updated_at == stamp_b
    assert [s.id for s in store.list_sessions(a.project_id)] == order_before


def test_auto_title_on_persist(harness):
    store, _transcript, _composer, controller = harness
    session = store.create_session()
    controller.reset_to_empty_session(session.id)
    controller._messages = [{"role": "user", "content": "请评审这份用例文档"}]
    controller.persist_active()
    again = store.get_session(session.id)
    assert again is not None
    assert again.title == "请评审这份用例文档"


def test_detach_without_persist_then_delete(harness):
    store, _transcript, _composer, controller = harness
    session = store.create_session(title="待删")
    controller.bind_session(session.id)
    controller._messages = [{"role": "user", "content": "不应写回"}]
    controller.detach_session(persist=False)
    assert store.delete_session(session.id) is True
    assert store.get_session(session.id) is None


def test_bind_session_replays_timeline(harness):
    store, transcript, _composer, controller = harness
    session = store.create_session(title="带时间线")
    session.messages = [
        {"role": "user", "content": "生成登录用例"},
        {"role": "assistant", "content": "## 用例\n- 登录成功"},
    ]
    session.timeline = [
        {
            "id": "u1",
            "kind": "user",
            "status": "done",
            "title": "你",
            "body": "生成登录用例",
            "meta": {"html_body": "生成登录用例"},
        },
        {
            "id": "s1",
            "kind": "step",
            "status": "done",
            "title": "读取项目文件",
            "body": "预读 1 个文件",
            "meta": {"paths": [r"C:\demo\a.xlsx"], "collapsed": False, "tool": "prefetch_project"},
        },
        {
            "id": "t1",
            "kind": "thinking",
            "status": "done",
            "title": "深度思考",
            "body": "先确认需求文件",
            "meta": {"collapsed": False, "duration_ms": 12000},
        },
        {
            "id": "a1",
            "kind": "assistant",
            "status": "done",
            "title": "助手",
            "body": "## 用例\n- 登录成功",
            "meta": {},
        },
    ]
    store.save_session(session)

    assert controller.bind_session(session.id) is True
    html = transcript._prefix_html
    assert "生成登录用例" in html
    assert "读取项目文件" in html
    assert "深度思考" in html
    # 回放默认折叠 step/thinking
    assert transcript._items_by_id["s1"].meta.get("collapsed") is True
    assert transcript._items_by_id["t1"].meta.get("collapsed") is True


def test_persist_writes_timeline(harness):
    store, transcript, _composer, controller = harness
    session = store.create_session(title="落盘时间线")
    controller.reset_to_empty_session(session.id)
    transcript.append_user("你好")
    step = transcript.begin_step("解析附件", tool="extract_attachments")
    transcript.complete_step(step.id, body="ok", paths=[r"C:\x.docx"])
    transcript.begin_assistant(thinking_mode=True)
    transcript.set_thinking_body("思考一下")
    transcript.set_assistant_body("回复内容")
    transcript.end_assistant()
    controller._messages = [
        {"role": "user", "content": "你好"},
        {"role": "assistant", "content": "回复内容"},
    ]
    controller.persist_active()
    again = store.get_session(session.id)
    assert again is not None
    kinds = [i.get("kind") for i in (again.timeline or [])]
    assert "user" in kinds
    assert "step" in kinds
    assert "thinking" in kinds
    assert "assistant" in kinds


def test_thinking_continues_after_answer_started(harness):
    """正文开始后仍应继续接收 reasoning，避免深度思考只剩几个字。"""
    _store, transcript, _composer, controller = harness
    controller._busy = True
    controller._answer_started = False
    transcript.begin_assistant(thinking_mode=True)

    controller._on_thinking_chunk("我们")
    controller._on_chunk("最终回答开头")
    assert controller._answer_started is True
    controller._on_thinking_chunk("先确认用户要哪些文件，再生成用例。")
    assert "先确认用户要哪些文件" in controller._thinking_buffer
    assert controller._thinking_buffer.startswith("我们")

    controller._on_thinking_final("我们先确认用户要哪些文件，再生成用例。完整推理。")
    assert "完整推理" in controller._thinking_buffer
    transcript._flush_live()
    assert "完整推理" in transcript._thinking_buffer
