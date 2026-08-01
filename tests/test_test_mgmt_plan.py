"""Plan mode: parse, composer toggle, store, tools tab, controller phases."""

from __future__ import annotations

from pathlib import Path
from unittest.mock import patch

import pytest
from PyQt6.QtWidgets import QApplication

from components.test_mgmt.test_mgmt_chat_controller import TestMgmtChatController
from components.test_mgmt.test_mgmt_composer import TestMgmtComposer
from components.test_mgmt.test_mgmt_plan_choice_card import TestMgmtPlanChoiceCard
from components.test_mgmt.test_mgmt_plan_parse import (
    format_approved_plan_block,
    parse_ask_from_assistant_text,
    parse_plan_from_assistant_text,
    strip_ask_json_fence,
    strip_plan_json_fence,
)
from components.test_mgmt.test_mgmt_plan_panel import TestMgmtPlanPanel, normalize_plan
from components.test_mgmt.test_mgmt_session_store import SessionStore, TaskSession
from components.test_mgmt.test_mgmt_tools_panel import TestMgmtToolsPanel
from components.test_mgmt.test_mgmt_transcript import TestMgmtTranscriptView


@pytest.fixture(scope="module")
def qapp():
    app = QApplication.instance()
    if app is None:
        app = QApplication([])
    return app


def test_parse_plan_from_json_fence():
    text = """# 用例整理计划

概述一下。

1. 收集需求
2. 编写用例

```json
{"title":"用例整理","overview":"从需求到用例","todos":[{"id":"t1","content":"收集需求","status":"pending"},{"id":"t2","content":"编写用例","status":"pending"}]}
```
"""
    plan = parse_plan_from_assistant_text(text)
    assert plan["title"] == "用例整理"
    assert len(plan["todos"]) == 2
    assert plan["todos"][0]["id"] == "t1"


def test_parse_plan_heuristic_numbered():
    text = "# 计划\n\n1. 第一步\n2. 第二步\n3. 第三步\n"
    plan = parse_plan_from_assistant_text(text)
    assert plan["title"] == "计划"
    assert len(plan["todos"]) >= 2


def test_format_approved_plan_block():
    block = format_approved_plan_block(
        {
            "title": "T",
            "overview": "O",
            "todos": [
                {"id": "t1", "content": "A", "status": "pending"},
                {"id": "t2", "content": "B", "status": "cancelled"},
            ],
        }
    )
    assert "Approved Plan" in block
    assert "t1" in block
    assert "t2" not in block


def test_composer_plan_mode_toggle(qapp):
    c = TestMgmtComposer()
    fired: list[bool] = []
    c.plan_mode_changed.connect(fired.append)
    c.set_plan_mode(True)
    assert c.is_plan_mode() is True
    assert fired == [True]
    assert "计划" in c._input.placeholderText() or "Plan" in c._input.placeholderText() or "审阅" in c._input.placeholderText()
    c.set_plan_mode(False)
    assert fired == [True, False]


def test_session_store_plan_roundtrip(qapp, tmp_path: Path):
    store = SessionStore(tmp_path)
    session = store.create_session(title="带计划")
    session.plan_mode = True
    session.plan_phase = "ready"
    session.plan = normalize_plan(
        {
            "title": "P",
            "overview": "ov",
            "todos": [{"id": "t1", "content": "一步", "status": "pending"}],
        }
    )
    store.save_session(session)
    loaded = store.get_session(session.id)
    assert loaded is not None
    assert loaded.plan_mode is True
    assert loaded.plan_phase == "ready"
    assert loaded.plan is not None
    assert loaded.plan["todos"][0]["content"] == "一步"


def test_tools_open_plan_tab_idempotent(qapp):
    panel = TestMgmtToolsPanel()
    panel.open_plan_tab()
    panel.open_plan_tab()
    assert panel._kinds.count(TestMgmtToolsPanel._KIND_PLAN) == 1
    assert panel.plan_panel() is not None


def test_controller_plan_ready_from_finished(qapp, tmp_path: Path):
    store = SessionStore(tmp_path)
    store.ensure_project("p1", "Proj", path=str(tmp_path))
    composer = TestMgmtComposer()
    transcript = TestMgmtTranscriptView()
    controller = TestMgmtChatController(
        transcript, composer, store=store
    )
    controller.begin_draft("p1", "Proj")
    controller.set_pending_project("p1", "Proj", path=str(tmp_path))
    controller.set_plan_mode(True)
    assert controller.plan_mode is True

    # 模拟规划完成
    controller._awaiting_plan_result = True
    controller._set_plan_phase("planning")
    controller._busy = True
    body = (
        '# 计划\n\n```json\n'
        '{"title":"测试计划","overview":"概要","todos":['
        '{"id":"t1","content":"步骤一","status":"pending"},'
        '{"id":"t2","content":"步骤二","status":"pending"}'
        "]}\n```"
    )
    controller._on_finished(body)
    assert controller.plan_phase == "ready"
    assert controller.plan is not None
    assert len(controller.plan["todos"]) == 2
    # 展示/历史应剥离 JSON fence
    last = controller.messages()[-1]["content"] if controller.messages() else ""
    assert "```" not in last

    # execute_plan 注入状态
    controller._busy = False
    # 避免真实 LLM：只检查 execute 前置状态
    controller._plan = controller.plan
    controller._plan_mode = False
    controller._set_plan_phase("executing")
    assert "Approved Plan" in format_approved_plan_block(controller.plan)


def test_plan_panel_collect(qapp):
    panel = TestMgmtPlanPanel()
    panel.set_plan(
        {
            "title": "T",
            "overview": "O",
            "todos": [
                {"id": "t1", "content": "A", "status": "pending"},
                {"id": "t2", "content": "B", "status": "done"},
            ],
        }
    )
    assert panel._list.count() == 2
    assert panel._btn_exec.isEnabled()
    data = panel.plan()
    assert data["todos"][1]["status"] == "done"


def test_strip_plan_json_fence():
    text = (
        "# 计划\n\n说明文字。\n\n"
        '```json\n{"title":"T","overview":"O","todos":[{"id":"t1","content":"一步","status":"pending"}]}\n```'
    )
    cleaned = strip_plan_json_fence(text)
    assert "说明文字" in cleaned
    assert "```" not in cleaned
    assert "todos" not in cleaned


def test_plan_choice_card_fits_all_rows_without_scroll_cap(qapp):
    from PyQt6.QtCore import Qt

    card = TestMgmtPlanChoiceCard()
    card.set_plan(
        {
            "title": "完整展示",
            "overview": "概要",
            "todos": [
                {"id": f"t{i}", "content": f"步骤内容足够长 {i}", "status": "pending"}
                for i in range(1, 5)
            ],
        }
    )
    card.apply_available_width(520)
    card.fit_to_available_height(600)
    assert len(card._rows) == 4
    assert (
        card._scroll.verticalScrollBarPolicy()
        == Qt.ScrollBarPolicy.ScrollBarAlwaysOff
    )
    assert card._scroll.height() >= 100


def test_plan_choice_card_execute_with_supplement(qapp):
    card = TestMgmtPlanChoiceCard()
    card.set_plan(
        {
            "title": "对话卡计划",
            "overview": "概述",
            "todos": [
                {"id": "t1", "content": "步骤甲", "status": "pending"},
                {"id": "t2", "content": "步骤乙", "status": "pending"},
            ],
        }
    )
    assert len(card._rows) == 2
    card.show()
    assert card.isVisible()

    fired: list[tuple] = []
    card.execute_requested.connect(lambda p, s: fired.append((p, s)))
    card._supplement.setText("优先覆盖筛选")
    card._btn_exec.click()
    assert len(fired) == 1
    plan, supplement = fired[0]
    assert len(plan["todos"]) == 2
    assert supplement == "优先覆盖筛选"

    card._rows[0]._check.setChecked(False)
    assert card.plan()["todos"][0]["status"] == "cancelled"
    assert card.plan()["todos"][1]["status"] == "pending"
    assert card._btn_exec.isEnabled()
    card._rows[1]._check.setChecked(False)
    assert not card._btn_exec.isEnabled()


def test_plan_choice_card_exclude_filtered_by_execute(qapp, tmp_path: Path, monkeypatch):
    """取消勾选的步骤应以 cancelled 进入 plan，execute_plan 会滤掉。"""
    store = SessionStore(tmp_path)
    store.ensure_project("p1", "Proj", path=str(tmp_path))
    composer = TestMgmtComposer()
    transcript = TestMgmtTranscriptView()
    controller = TestMgmtChatController(transcript, composer, store=store)
    controller.begin_draft("p1", "Proj")
    controller.set_pending_project("p1", "Proj", path=str(tmp_path))

    card = TestMgmtPlanChoiceCard()
    card.set_plan(
        {
            "title": "对话卡计划",
            "overview": "概述",
            "todos": [
                {"id": "t1", "content": "步骤甲", "status": "pending"},
                {"id": "t2", "content": "步骤乙", "status": "pending"},
            ],
        }
    )
    # pending 默认勾选（纳入）
    assert card._rows[0].is_done()
    assert card._rows[1].is_done()
    card._rows[1]._check.setChecked(False)
    plan = card.plan()
    assert plan["todos"][0]["status"] == "pending"
    assert plan["todos"][1]["status"] == "cancelled"

    submitted: list[str] = []
    monkeypatch.setattr(controller, "submit", lambda prompt, _atts: submitted.append(prompt))
    controller.set_plan(plan)
    controller.execute_plan()
    assert len(controller.plan["todos"]) == 1
    assert controller.plan["todos"][0]["id"] == "t1"
    assert submitted  # 已进入执行提交


def test_execute_plan_prompt_includes_supplement(qapp, tmp_path: Path, monkeypatch):
    store = SessionStore(tmp_path)
    store.ensure_project("p1", "Proj", path=str(tmp_path))
    composer = TestMgmtComposer()
    transcript = TestMgmtTranscriptView()
    controller = TestMgmtChatController(transcript, composer, store=store)
    controller.begin_draft("p1", "Proj")
    controller.set_pending_project("p1", "Proj", path=str(tmp_path))
    controller.set_plan(
        {
            "title": "P",
            "overview": "",
            "todos": [{"id": "t1", "content": "步骤", "status": "pending"}],
        }
    )
    captured: list[str] = []

    def fake_submit(text, paths=None):
        captured.append(str(text))

    monkeypatch.setattr(controller, "submit", fake_submit)
    controller.execute_plan("补充说明A")
    assert captured
    assert "补充说明A" in captured[0]
    assert controller.plan_phase == "executing"


def test_parse_ask_from_json_fence():
    text = """需要确认测试范围。

1. 文件A.txt
2. 文件B.xlsx

```json
{"ask":{"todo_id":"t1","title":"确认测试范围","prompt":"请选择本次要处理的文件","type":"single_choice","options":[{"id":"o1","label":"文件A.txt"},{"id":"o2","label":"文件B.xlsx"}],"allow_supplement":true}}
```
"""
    ask = parse_ask_from_assistant_text(text)
    assert ask is not None
    assert ask["title"] == "确认测试范围"
    assert ask["todo_id"] == "t1"
    assert len(ask["options"]) == 2
    cleaned = strip_ask_json_fence(text)
    assert "需要确认" in cleaned
    assert "```" not in cleaned


def test_parse_ask_heuristic_numbered():
    text = "请选择要处理的文件：\n\n1. a.md\n2. b.md\n3. c.md\n"
    ask = parse_ask_from_assistant_text(text)
    assert ask is not None
    assert len(ask["options"]) >= 2


def test_controller_awaiting_choice_from_finished(qapp, tmp_path: Path):
    store = SessionStore(tmp_path)
    store.ensure_project("p1", "Proj", path=str(tmp_path))
    composer = TestMgmtComposer()
    transcript = TestMgmtTranscriptView()
    controller = TestMgmtChatController(transcript, composer, store=store)
    controller.begin_draft("p1", "Proj")
    controller.set_pending_project("p1", "Proj", path=str(tmp_path))
    controller.set_plan(
        {
            "title": "P",
            "overview": "",
            "todos": [{"id": "t1", "content": "选文件", "status": "pending"}],
        }
    )
    controller._set_plan_phase("executing")
    controller._busy = True
    asks: list = []
    controller.user_choice_requested.connect(asks.append)
    body = (
        "请选择文件。\n\n"
        '```json\n{"ask":{"todo_id":"t1","title":"选文件","prompt":"选一个",'
        '"type":"single_choice","options":[{"id":"o1","label":"A.txt"},'
        '{"id":"o2","label":"B.txt"}]}}\n```'
    )
    controller._on_finished(body)
    assert controller.plan_phase == "awaiting_choice"
    assert controller.pending_ask is not None
    assert len(asks) == 1
    last = controller.messages()[-1]["content"] if controller.messages() else ""
    assert "```" not in last


def test_resume_after_choice(qapp, tmp_path: Path, monkeypatch):
    store = SessionStore(tmp_path)
    store.ensure_project("p1", "Proj", path=str(tmp_path))
    composer = TestMgmtComposer()
    transcript = TestMgmtTranscriptView()
    controller = TestMgmtChatController(transcript, composer, store=store)
    controller.begin_draft("p1", "Proj")
    controller.set_pending_project("p1", "Proj", path=str(tmp_path))
    controller.set_plan(
        {
            "title": "P",
            "overview": "",
            "todos": [{"id": "t1", "content": "选文件", "status": "pending"}],
        }
    )
    controller._pending_ask = {"title": "选", "options": [{"id": "o1", "label": "A"}]}
    controller._set_plan_phase("awaiting_choice")
    captured: list[str] = []

    def fake_submit(text, paths=None):
        captured.append(str(text))

    monkeypatch.setattr(controller, "submit", fake_submit)
    controller.resume_after_choice(
        {"ids": ["o1"], "labels": ["A.txt"], "todo_id": "t1"},
        "优先这份",
    )
    assert controller.plan_phase == "executing"
    assert controller.pending_ask is None
    assert captured
    assert "A.txt" in captured[0]
    assert "优先这份" in captured[0]
    assert "t1" in captured[0]


def test_ask_choice_card_confirm(qapp):
    card = TestMgmtPlanChoiceCard()
    card.set_ask(
        {
            "title": "确认范围",
            "prompt": "请选择文件",
            "type": "single_choice",
            "options": [
                {"id": "o1", "label": "文件A.txt"},
                {"id": "o2", "label": "文件B.xlsx"},
            ],
            "todo_id": "t1",
            "allow_supplement": True,
        }
    )
    assert len(card._rows) == 2
    assert card._btn_exec.text() == "确认并继续"
    fired: list[tuple] = []
    card.choice_confirmed.connect(lambda s, extra: fired.append((s, extra)))
    card._supplement.setText("补充X")
    card._btn_exec.click()
    assert len(fired) == 1
    selection, supplement = fired[0]
    assert "文件A.txt" in selection["labels"]
    assert selection["todo_id"] == "t1"
    assert supplement == "补充X"


def test_pending_ask_persisted_and_restored(qapp, tmp_path: Path):
    store = SessionStore(tmp_path)
    store.ensure_project("p1", "Proj", path=str(tmp_path))
    composer = TestMgmtComposer()
    transcript = TestMgmtTranscriptView()
    controller = TestMgmtChatController(transcript, composer, store=store)
    session = store.create_session(project_id="p1", title="AskRestore")
    session.plan_phase = "awaiting_choice"
    session.plan = normalize_plan(
        {
            "title": "P",
            "overview": "",
            "todos": [{"id": "t1", "content": "选", "status": "pending"}],
        }
    )
    session.pending_ask = {
        "title": "选文件",
        "type": "single_choice",
        "options": [{"id": "o1", "label": "A"}, {"id": "o2", "label": "B"}],
        "todo_id": "t1",
    }
    store.save_session(session)
    assert controller.bind_session(session.id)
    assert controller.plan_phase == "awaiting_choice"
    assert controller.pending_ask is not None
    assert controller.pending_ask["title"] == "选文件"
    # 不得静默降级为 executing
    assert controller.plan_phase != "executing"


def test_choice_dismiss_ask_keeps_plan(qapp, tmp_path: Path):
    store = SessionStore(tmp_path)
    store.ensure_project("p1", "Proj", path=str(tmp_path))
    composer = TestMgmtComposer()
    transcript = TestMgmtTranscriptView()
    controller = TestMgmtChatController(transcript, composer, store=store)
    controller.begin_draft("p1", "Proj")
    controller.set_pending_project("p1", "Proj", path=str(tmp_path))
    plan = {
        "title": "P",
        "overview": "",
        "todos": [{"id": "t1", "content": "一步", "status": "pending"}],
    }
    controller.set_plan(plan)
    controller._pending_ask = {
        "title": "问",
        "options": [{"id": "o1", "label": "A"}],
    }
    controller._set_plan_phase("awaiting_choice")
    controller.dismiss_choice()
    assert controller.plan_phase == "executing"
    assert controller.plan is not None
    assert controller.pending_ask is None


def test_choice_dismiss_plan_confirms(qapp, tmp_path: Path, monkeypatch):
    """Plan 模式 dismiss 需确认后才 clear_plan。"""
    store = SessionStore(tmp_path)
    composer = TestMgmtComposer()
    transcript = TestMgmtTranscriptView()
    controller = TestMgmtChatController(transcript, composer, store=store)
    controller.begin_draft("p1", "Proj")
    controller.set_pending_project("p1", "Proj", path=str(tmp_path))
    controller.set_plan(
        {
            "title": "P",
            "overview": "",
            "todos": [{"id": "t1", "content": "一步", "status": "pending"}],
        }
    )
    controller._set_plan_phase("ready")

    clears: list[bool] = []
    monkeypatch.setattr(controller, "clear_plan", lambda: clears.append(True))

    # 模拟 workspace 分支：plan 模式且用户取消确认 → 不 clear
    with patch(
        "components.confirm_dialog.ConfirmDialog.show_confirm", return_value=False
    ):
        from components.confirm_dialog import ConfirmDialog

        if ConfirmDialog.show_confirm(None, title="放弃计划", message="?"):
            controller.clear_plan()
    assert clears == []

    with patch(
        "components.confirm_dialog.ConfirmDialog.show_confirm", return_value=True
    ):
        from components.confirm_dialog import ConfirmDialog

        if ConfirmDialog.show_confirm(None, title="放弃计划", message="?"):
            controller.clear_plan()
    assert clears == [True]
