"""Wave 3: shortcuts, finished badge, left stop, status strip, discoverability."""

from __future__ import annotations

import inspect
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import MagicMock

import pytest
from PyQt6.QtCore import Qt
from PyQt6.QtWidgets import QApplication

from components.test_mgmt.test_mgmt_chat_controller import TestMgmtChatController
from components.test_mgmt.test_mgmt_composer import TestMgmtComposer
from components.test_mgmt.test_mgmt_left_panel import (
    TestMgmtLeftPanel,
    _session_stop_rect,
)
from components.test_mgmt.test_mgmt_message_widgets import (
    AssistantMessageWidget,
    UserMessageWidget,
)
from components.test_mgmt.test_mgmt_session_store import SessionStore
from components.test_mgmt.test_mgmt_transcript import TestMgmtTranscriptView
from components.test_mgmt.test_mgmt_workspace import TestMgmtWorkspace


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


def test_workspace_shortcut_helpers_registered():
    """不实例化完整 Workspace（避免 WebEngine）；检查源码与可测方法。"""
    src = inspect.getsource(TestMgmtWorkspace)
    assert "_install_global_shortcuts" in src
    assert "Ctrl+N" in src
    assert "Ctrl+L" in src
    assert "Ctrl+B" in src
    assert "Key_Escape" in src
    assert "WidgetWithChildrenShortcut" in src
    assert "focus_composer" in src
    assert "_on_shortcut_escape" in src
    assert "_composer_consumes_escape" in src


def test_shortcut_escape_respects_popups_and_plan(qapp):
    ws = MagicMock()
    ws.controller = SimpleNamespace(busy=True)
    stops: list[bool] = []
    ws._on_stop_requested = lambda: stops.append(True)
    ws.plan_choice_card = SimpleNamespace(isVisible=lambda: False)
    ws._composer_consumes_escape = lambda: True
    TestMgmtWorkspace._on_shortcut_escape(ws)
    assert stops == []

    ws._composer_consumes_escape = lambda: False
    ws.plan_choice_card = SimpleNamespace(isVisible=lambda: True)
    TestMgmtWorkspace._on_shortcut_escape(ws)
    assert stops == []

    ws.plan_choice_card = SimpleNamespace(isVisible=lambda: False)
    TestMgmtWorkspace._on_shortcut_escape(ws)
    assert stops == [True]

    stops.clear()
    ws.controller = SimpleNamespace(busy=False)
    TestMgmtWorkspace._on_shortcut_escape(ws)
    assert stops == []


def test_session_run_finished_signal_for_background(harness, qapp):
    store, _transcript, _composer, controller = harness
    a = store.create_session(title="A")
    b = store.create_session(title="B")
    assert controller.bind_session(a.id)
    finished: list[str] = []
    controller.session_run_finished.connect(finished.append)

    # 前台 busy→idle：不发 finished
    controller._set_session_busy(a.id, True)
    controller._set_session_busy(a.id, False)
    qapp.processEvents()
    assert finished == []

    # 后台 busy→idle：发 finished
    controller._set_session_busy(b.id, True)
    controller._set_session_busy(b.id, False)
    qapp.processEvents()
    assert finished == [b.id]


def test_finished_badge_set_and_clear_on_select(qapp, tmp_path: Path):
    store = SessionStore(tmp_path)
    panel = TestMgmtLeftPanel(store=store)
    a = store.create_session(title="A")
    b = store.create_session(title="B")
    panel.refresh_tree(select_session_id=a.id)

    panel.mark_session_finished(b.id)
    assert b.id in panel.finished_session_ids()
    assert b.id in panel._delegate._finished_session_ids

    # 选中即清除
    panel.select_session(b.id, emit=False)
    assert b.id not in panel.finished_session_ids()

    # 当前选中会话不标角标
    panel.mark_session_finished(b.id)
    assert b.id not in panel.finished_session_ids()
    panel.close()


def test_left_panel_stop_signal(qapp, tmp_path: Path):
    from components.test_mgmt.test_mgmt_left_panel import (
        _KIND_SESSION,
        _ROLE_ID,
        _ROLE_KIND,
    )
    from PyQt6.QtCore import QEvent, QPointF
    from PyQt6.QtGui import QMouseEvent

    store = SessionStore(tmp_path)
    panel = TestMgmtLeftPanel(store=store)
    session = store.create_session(title="Busy")
    panel.refresh_tree(select_session_id=session.id)
    panel.set_busy_sessions({session.id})
    panel.resize(280, 400)
    panel.show()
    qapp.processEvents()

    stopped: list[str] = []
    panel.session_stop_requested.connect(stopped.append)

    # 列表 action → panel 信号已接线
    panel._list.action_stop_session.emit(session.id)
    assert stopped == [session.id]
    stopped.clear()

    target = None
    for i in range(panel._list.count()):
        item = panel._list.item(i)
        if (
            str(item.data(_ROLE_KIND) or "") == _KIND_SESSION
            and str(item.data(_ROLE_ID) or "") == session.id
        ):
            target = item
            break
    assert target is not None
    visual = panel._list.visualItemRect(target).adjusted(2, 1, -2, -1)
    stop_r = _session_stop_rect(visual)
    assert stop_r.width() > 0
    press = QMouseEvent(
        QEvent.Type.MouseButtonPress,
        QPointF(stop_r.center()),
        Qt.MouseButton.LeftButton,
        Qt.MouseButton.LeftButton,
        Qt.KeyboardModifier.NoModifier,
    )
    panel._list.mousePressEvent(press)
    assert stopped == [session.id]
    panel.close()


def test_workspace_wires_stop_and_finished():
    src = inspect.getsource(TestMgmtWorkspace)
    assert "session_run_finished.connect" in src
    assert "session_stop_requested.connect" in src
    assert "stop_session" in src
    assert "mark_session_finished" in src


def test_status_strip_refresh_logic(qapp):
    """轻量 seam：不创建完整 Workspace。"""
    ws = MagicMock()
    strip = MagicMock()
    strip.isHidden = MagicMock(return_value=False)
    ws._status_strip = strip
    ws._conversation_active = True
    ws.controller = SimpleNamespace(
        current_model_name=lambda: "deepseek-v3",
        plan_phase="executing",
        tool_round=3,
        busy=True,
    )
    ws.composer = SimpleNamespace(context_usage_ratio=lambda: 0.42)
    TestMgmtWorkspace._refresh_status_strip(ws)
    text = strip.setText.call_args[0][0]
    assert "deepseek-v3" in text
    assert "executing" in text
    assert "3/12" in text
    assert "42%" in text
    strip.setVisible.assert_called()

    # idle：phase / round 显示 —
    ws.controller = SimpleNamespace(
        current_model_name=lambda: "m",
        plan_phase="idle",
        tool_round=0,
        busy=False,
    )
    ws.composer = SimpleNamespace(context_usage_ratio=lambda: 0.0)
    TestMgmtWorkspace._refresh_status_strip(ws)
    text2 = strip.setText.call_args[0][0]
    assert "—" in text2
    assert "0%" in text2


def test_message_actions_hover_or_focus(qapp):
    user = UserMessageWidget()
    user.set_text("hello")
    assert user.focusPolicy() == Qt.FocusPolicy.ClickFocus
    # 行始终占位；reveal 靠 opacity
    assert not user._actions.isHidden()
    assert getattr(user, "_actions_opacity", 1.0) == 0.0
    user._actions_revealed = True
    user._sync_actions_visibility()
    assert user._actions_opacity == 1.0

    asst = AssistantMessageWidget()
    asst.set_body("reply", with_actions=True)
    assert asst.focusPolicy() == Qt.FocusPolicy.ClickFocus
    assert not asst._actions.isHidden()
    asst._actions_revealed = True
    asst._sync_actions_visibility()
    assert asst._actions_opacity == 1.0
    asst.set_busy(True)
    assert asst._regen_btn.isHidden()
    asst.set_busy(False)
    asst._actions_revealed = True
    asst._sync_actions_visibility()
    assert not asst._regen_btn.isHidden()
    user.close()
    asst.close()


def test_composer_project_cta_and_consumes_escape(qapp):
    composer = TestMgmtComposer()
    composer.set_project_context(None)
    assert composer._ctx_project.objectName() == "TestMgmtComposerProjectCta"
    assert "选择项目" in composer._ctx_project.text()
    composer.set_project_context("p1", "Demo")
    assert composer._ctx_project.objectName() == "TestMgmtComposerChip"
    assert not composer.consumes_escape()
    composer.close()


def test_left_tree_empty_points_to_new_task(qapp, tmp_path: Path):
    panel = TestMgmtLeftPanel(store=SessionStore(tmp_path))
    panel.refresh_tree()
    assert not panel._tree_empty.isHidden()
    assert "新建项目" in panel._tree_empty.text()
    panel.close()
