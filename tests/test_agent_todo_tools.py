"""Agent todo_write：门禁 / merge / 进度摘要 / 面板执行模式。"""

from __future__ import annotations

from pathlib import Path

import pytest
from PyQt6.QtCore import Qt
from PyQt6.QtWidgets import QApplication

from components.test_mgmt.test_mgmt_agent_tools import AGENT_TOOLS_SYSTEM_EXTRA
from components.test_mgmt.test_mgmt_chat_controller import TestMgmtChatController
from components.test_mgmt.test_mgmt_composer import TestMgmtComposer
from components.test_mgmt.test_mgmt_plan_parse import (
    EXECUTE_ASK_SYSTEM_EXTRA,
    format_approved_plan_block,
)
from components.test_mgmt.test_mgmt_plan_panel import (
    TestMgmtPlanPanel,
    merge_plan_todos,
    normalize_plan,
    plan_progress_summary,
)
from components.test_mgmt.test_mgmt_session_store import SessionStore
from components.test_mgmt.test_mgmt_timeline import (
    format_tool_args_preview,
    format_tool_result_summary,
    tool_badge_label,
)
from components.test_mgmt.test_mgmt_transcript import TestMgmtTranscriptView


@pytest.fixture(scope="module")
def qapp():
    app = QApplication.instance()
    if app is None:
        app = QApplication([])
    return app


SAMPLE_PLAN = {
    "title": "进度计划",
    "overview": "测 todo",
    "todos": [
        {"id": "t1", "content": "一步", "status": "pending"},
        {"id": "t2", "content": "二步", "status": "pending"},
        {"id": "t3", "content": "三步", "status": "pending"},
    ],
}


def test_todo_write_in_prompts():
    assert "`todo_write`" in AGENT_TOOLS_SYSTEM_EXTRA
    assert "in_progress" in AGENT_TOOLS_SYSTEM_EXTRA
    assert "todo_write" in EXECUTE_ASK_SYSTEM_EXTRA


def test_normalize_plan_allows_in_progress():
    plan = normalize_plan(
        {
            "title": "T",
            "todos": [
                {"id": "t1", "content": "A", "status": "in_progress"},
                {"id": "t2", "content": "B", "status": "bogus"},
            ],
        }
    )
    assert plan["todos"][0]["status"] == "in_progress"
    assert plan["todos"][1]["status"] == "pending"


def test_normalize_plan_keeps_single_in_progress():
    plan = normalize_plan(
        {
            "title": "T",
            "todos": [
                {"id": "t1", "content": "A", "status": "in_progress"},
                {"id": "t2", "content": "B", "status": "in_progress"},
            ],
        }
    )
    statuses = [t["status"] for t in plan["todos"]]
    assert statuses.count("in_progress") == 1
    assert statuses[-1] == "in_progress"
    assert statuses[0] == "pending"


def test_merge_plan_todos_incremental():
    base = normalize_plan(SAMPLE_PLAN)
    merged = merge_plan_todos(
        base,
        [{"id": "t1", "status": "done"}, {"id": "t2", "status": "in_progress"}],
        merge=True,
    )
    by_id = {t["id"]: t for t in merged["todos"]}
    assert by_id["t1"]["status"] == "done"
    assert by_id["t1"]["content"] == "一步"
    assert by_id["t2"]["status"] == "in_progress"
    assert by_id["t3"]["status"] == "pending"
    assert plan_progress_summary(merged) == "1/3 完成"


def test_format_approved_plan_shows_in_progress():
    block = format_approved_plan_block(
        {
            "title": "T",
            "todos": [
                {"id": "t1", "content": "A", "status": "done"},
                {"id": "t2", "content": "B", "status": "in_progress"},
                {"id": "t3", "content": "C", "status": "cancelled"},
            ],
        }
    )
    assert "[~]" in block
    assert "in_progress" in block
    assert "t3" not in block
    assert "todo_write" in block


def test_timeline_todo_write_preview():
    assert tool_badge_label("todo_write") == "TODO"
    preview = format_tool_args_preview(
        "todo_write",
        {
            "merge": True,
            "todos": [
                {"id": "t2", "status": "done"},
                {"id": "t3", "status": "in_progress"},
            ],
        },
    )
    assert "完成 t2" in preview
    assert "进行中 t3" in preview
    summary = format_tool_result_summary(
        "todo_write",
        {"ok": True, "summary": "2/5 完成"},
    )
    assert summary == "2/5 完成"


def _make_controller(tmp_path: Path) -> TestMgmtChatController:
    store = SessionStore(tmp_path)
    store.ensure_project("p1", "Proj", path=str(tmp_path))
    composer = TestMgmtComposer()
    transcript = TestMgmtTranscriptView()
    controller = TestMgmtChatController(transcript, composer, store=store)
    controller.begin_draft("p1", "Proj")
    controller.set_pending_project("p1", "Proj", path=str(tmp_path))
    controller.ensure_active_session()
    return controller


def test_todo_write_phase_gate(qapp, tmp_path: Path):
    controller = _make_controller(tmp_path)
    controller._plan = normalize_plan(SAMPLE_PLAN)
    controller._set_plan_phase("ready")
    denied = controller.apply_todo_write(
        {"merge": True, "todos": [{"id": "t1", "status": "in_progress"}]}
    )
    assert denied["ok"] is False
    assert "executing" in str(denied.get("error") or "")


def test_todo_write_merge_and_persist(qapp, tmp_path: Path):
    controller = _make_controller(tmp_path)
    controller._plan = normalize_plan(SAMPLE_PLAN)
    controller._set_plan_phase("executing")
    emitted: list = []
    controller.plan_updated.connect(emitted.append)

    result = controller.apply_todo_write(
        {
            "merge": True,
            "todos": [
                {"id": "t1", "status": "done"},
                {"id": "t2", "status": "in_progress"},
            ],
        }
    )
    assert result["ok"] is True
    assert result["summary"] == "1/3 完成"
    assert controller.plan["todos"][0]["status"] == "done"
    assert controller.plan["todos"][1]["status"] == "in_progress"
    assert emitted and emitted[-1]["todos"][1]["status"] == "in_progress"

    controller.persist_active_now()
    sid = controller.active_session_id
    assert sid
    loaded = controller._store.get_session(sid)
    assert loaded is not None
    assert loaded.plan is not None
    assert loaded.plan["todos"][1]["status"] == "in_progress"


def test_todo_write_awaiting_choice_allowed(qapp, tmp_path: Path):
    controller = _make_controller(tmp_path)
    controller._plan = normalize_plan(SAMPLE_PLAN)
    controller._set_plan_phase("awaiting_choice")
    result = controller.apply_todo_write(
        {"merge": True, "todos": [{"id": "t1", "status": "in_progress"}]}
    )
    assert result["ok"] is True


def test_plan_panel_execution_mode_readonly(qapp):
    panel = TestMgmtPlanPanel()
    panel.set_plan(
        {
            "title": "T",
            "overview": "O",
            "todos": [
                {"id": "t1", "content": "A", "status": "done"},
                {"id": "t2", "content": "B", "status": "in_progress"},
                {"id": "t3", "content": "C", "status": "pending"},
            ],
        }
    )
    panel.set_execution_mode(True)
    assert panel._btn_exec.isHidden()
    assert panel._btn_replan.isHidden()
    assert not panel._progress.isHidden()
    assert "1/3" in panel._progress.text()
    assert "◉" in panel._list.item(1).text()
    flags = panel._list.item(0).flags()
    assert not (flags & Qt.ItemFlag.ItemIsUserCheckable)
    # 用户改勾选被忽略：plan 保持原状
    before = panel.plan()
    panel._on_item_changed(panel._list.item(0))
    assert panel.plan() == before
    assert "当前：B" in panel._hint.text()


def test_infer_todo_kind_case_run():
    from components.test_mgmt.test_mgmt_todo_gate import infer_todo_kind

    assert infer_todo_kind("执行冒烟用例") == "case_run"
    assert infer_todo_kind("打开百度并搜索", kind="case_run") == "case_run"
    assert infer_todo_kind("生成用例表并导出") == "write"


def test_todo_write_rejects_case_run_done_without_evidence(qapp, tmp_path: Path):
    controller = _make_controller(tmp_path)
    controller._plan = normalize_plan(
        {
            "title": "跑例",
            "todos": [
                {"id": "t1", "content": "执行冒烟用例", "status": "in_progress"},
                {"id": "t2", "content": "汇总结果", "status": "pending"},
            ],
        }
    )
    controller._set_plan_phase("executing")
    denied = controller.apply_todo_write(
        {"merge": True, "todos": [{"id": "t1", "status": "done"}]}
    )
    assert denied["ok"] is False
    assert "case_run" in str(denied.get("error") or "")
    assert controller.plan["todos"][0]["status"] == "in_progress"
    assert "case_run" in str(controller.plan.get("last_todo_error") or "")

    controller._turn_exec_ok_tools = ["case_run"]
    ok = controller.apply_todo_write(
        {
            "merge": True,
            "todos": [
                {"id": "t1", "status": "done"},
                {"id": "t2", "status": "in_progress"},
            ],
        }
    )
    assert ok["ok"] is True
    assert controller.plan["todos"][0]["status"] == "done"
    assert "last_todo_error" not in (controller.plan or {})


def test_todo_write_rejects_batch_done_without_tools(qapp, tmp_path: Path):
    controller = _make_controller(tmp_path)
    controller._plan = normalize_plan(SAMPLE_PLAN)
    controller._set_plan_phase("executing")
    denied = controller.apply_todo_write(
        {
            "merge": True,
            "todos": [
                {"id": "t1", "status": "done"},
                {"id": "t2", "status": "done"},
            ],
        }
    )
    assert denied["ok"] is False
    assert "多条" in str(denied.get("error") or "") or "禁止" in str(
        denied.get("error") or ""
    )


def test_bg_todo_write_emits_plan_updated_when_foreground(qapp, tmp_path: Path):
    from components.test_mgmt.test_mgmt_session_run import SessionRun

    controller = _make_controller(tmp_path)
    sid = controller.active_session_id
    assert sid
    session = controller._store.get_session(sid)
    assert session is not None
    session.plan = normalize_plan(SAMPLE_PLAN)
    session.plan_phase = "executing"
    controller._store.save_session(session)
    controller._plan = session.plan
    controller._set_plan_phase("executing")

    run = SessionRun(session_id=sid)
    controller._runs[sid] = run
    emitted: list = []
    controller.plan_updated.connect(emitted.append)

    result = controller._apply_todo_write_background(
        run,
        {
            "merge": True,
            "todos": [
                {"id": "t1", "status": "done"},
                {"id": "t2", "status": "in_progress"},
            ],
        },
    )
    assert result["ok"] is True
    assert emitted
    assert emitted[-1]["todos"][0]["status"] == "done"
    assert emitted[-1]["todos"][1]["status"] == "in_progress"


def test_plan_panel_shows_todo_error_hint(qapp):
    panel = TestMgmtPlanPanel()
    panel.set_plan(
        {
            "title": "T",
            "todos": [
                {"id": "t1", "content": "执行冒烟用例", "status": "in_progress"},
            ],
            "last_todo_error": "t1 标为 done 前需成功调用 case_run。",
        }
    )
    panel.set_execution_mode(True)
    assert "todo_write 被拒" in panel._hint.text()
    assert "case_run" in panel._hint.text()


def test_timeline_todo_write_error_summary():
    summary = format_tool_result_summary(
        "todo_write",
        {"ok": False, "error": "t1 标为 done 前需成功调用 case_run。"},
    )
    assert "case_run" in summary
