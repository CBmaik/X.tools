"""Left panel draft / refresh (QTest-light)."""

from __future__ import annotations

from pathlib import Path

import pytest
from PyQt6.QtWidgets import QApplication, QWidget

from components.test_mgmt.test_mgmt_left_panel import (
    TestMgmtLeftPanel,
    _KIND_PROJECT,
    _KIND_SESSION,
    _ROLE_KIND,
)
from components.test_mgmt.test_mgmt_session_store import SessionStore
from utils.left_container.layout_constants import (
    LEFT_TOP_BAR_GAP_BELOW,
    LEFT_TOP_BAR_HEIGHT,
    left_top_bar_margins,
)


@pytest.fixture(scope="module")
def qapp():
    app = QApplication.instance()
    if app is None:
        app = QApplication([])
    return app


def _counts(panel: TestMgmtLeftPanel) -> tuple[int, int]:
    projects = sessions = 0
    for i in range(panel._list.count()):
        item = panel._list.item(i)
        kind = str(item.data(_ROLE_KIND) or "")
        if kind == _KIND_PROJECT:
            projects += 1
        elif kind == _KIND_SESSION:
            sessions += 1
    return projects, sessions


def test_new_task_does_not_create_session(qapp, tmp_path: Path):
    store = SessionStore(tmp_path)
    panel = TestMgmtLeftPanel(store=store)
    fired: list[bool] = []
    panel.new_task_requested.connect(lambda: fired.append(True))

    panel._btn_new_task.click()
    assert fired == [True]
    assert store.list_sessions() == []
    assert panel.selected_session_id is None
    assert panel._tree_empty.isVisible() or panel._list.count() == 0


def test_list_appears_after_session_exists(qapp, tmp_path: Path):
    store = SessionStore(tmp_path)
    panel = TestMgmtLeftPanel(store=store)
    assert panel._list.count() == 0

    session = store.create_session(title="带内容", project_name="测试管理")
    session.messages = [{"role": "user", "content": "hi"}]
    store.save_session(session)
    panel.refresh_tree(select_session_id=session.id)
    assert panel.selected_session_id == session.id
    projects, sessions = _counts(panel)
    assert projects == 1
    assert sessions == 1


def test_left_panel_delete_reselect(qapp, tmp_path: Path):
    store = SessionStore(tmp_path)
    panel = TestMgmtLeftPanel(store=store)
    a = store.create_session(title="A")
    b = store.create_session(title="B")
    panel.refresh_tree(select_session_id=b.id)
    assert panel.selected_session_id == b.id
    next_id = panel.delete_session_and_reselect(b.id)
    assert next_id == a.id
    assert store.get_session(b.id) is None
    assert panel.selected_session_id == a.id


def test_project_new_session_signal(qapp, tmp_path: Path):
    store = SessionStore(tmp_path)
    panel = TestMgmtLeftPanel(store=store)
    session = store.create_session(title="旧", project_name="P")
    panel.refresh_tree(select_session_id=session.id)
    fired: list[str] = []
    panel.project_new_session_requested.connect(fired.append)
    project = store.list_projects(only_with_sessions=True)[0]
    panel.project_new_session_requested.emit(project.id)
    assert fired == [project.id]


def test_left_panel_reserves_mqtt_top_bar_height(qapp, tmp_path: Path):
    panel = TestMgmtLeftPanel(store=SessionStore(tmp_path))
    assert panel._top_bar.minimumHeight() == LEFT_TOP_BAR_HEIGHT
    assert panel._top_bar.maximumHeight() == LEFT_TOP_BAR_HEIGHT
    margins = panel._top_bar.layout().contentsMargins()
    assert (
        margins.left(),
        margins.top(),
        margins.right(),
        margins.bottom(),
    ) == left_top_bar_margins()
    gap = panel.findChild(QWidget, "TestMgmtLeftTopGap")
    assert gap is not None
    assert gap.minimumHeight() == LEFT_TOP_BAR_GAP_BELOW
    assert gap.maximumHeight() == LEFT_TOP_BAR_GAP_BELOW
    assert panel._top_actions is not None
    assert panel._top_actions_layout is not None


def test_left_panel_busy_sessions_breath(qapp, tmp_path: Path):
    store = SessionStore(tmp_path)
    panel = TestMgmtLeftPanel(store=store)
    a = store.create_session(title="生成中A")
    b = store.create_session(title="生成中B")
    panel.refresh_tree()
    panel.set_busy_sessions([a.id, b.id])
    assert a.id in panel._busy_session_ids
    assert b.id in panel._busy_session_ids
    assert panel._breath_timer.isActive()
    panel.refresh_tree(select_session_id=a.id)
    # refresh 后 busy set 仍绘制
    assert panel._delegate._busy_session_ids == {a.id, b.id}
