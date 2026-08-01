"""Test management tools panel expand / tabs (QTest-light)."""

from __future__ import annotations

from pathlib import Path

import pytest
from PyQt6.QtWidgets import QApplication

from components.test_mgmt.test_mgmt_tools_panel import TestMgmtToolsPanel
from components.test_mgmt.test_mgmt_workspace import TestMgmtWorkspace


@pytest.fixture(scope="module")
def qapp():
    app = QApplication.instance()
    if app is None:
        app = QApplication([])
    return app


def test_tools_panel_open_file_and_browser(qapp, tmp_path: Path):
    panel = TestMgmtToolsPanel()
    panel.set_project_path(str(tmp_path))
    panel.open_file_tab()
    assert len(panel.tabs) == 1
    assert panel._kinds[0] == TestMgmtToolsPanel._KIND_FILE
    panel.open_file_tab()  # focus existing
    assert len(panel.tabs) == 1
    # 浏览器页签：仅断言标题分配与栈同步（避免 WebEngine 在 pytest  teardown 崩溃）
    panel._browser_seq += 1
    title = "浏览器"
    assert not panel.tab_ui_manager.is_tab_title_exists(panel.tab_pages, title)
    ok = panel.tab_ui_manager.add_new_tab(title, panel, is_mqtt=False)
    assert ok is True
    from PyQt6.QtWidgets import QLabel

    stub = QLabel("browser-stub", panel)
    panel._content_widgets.append(stub)
    panel._kinds.append(TestMgmtToolsPanel._KIND_BROWSER)
    panel.content_stack.addWidget(stub)
    panel._activate_tab(len(panel.tabs) - 1)
    assert len(panel.tabs) == 2
    assert panel._kinds[1] == TestMgmtToolsPanel._KIND_BROWSER


def test_workspace_tools_expand(qapp, tmp_path: Path, monkeypatch):
    # Session store under tmp to avoid polluting real agent_ui
    from components.test_mgmt import test_mgmt_session_store as store_mod

    monkeypatch.setattr(store_mod, "agent_ui_root", lambda: tmp_path / "agent_ui")
    ws = TestMgmtWorkspace(main_window=None)
    ws.resize(1200, 800)
    ws.show()
    qapp.processEvents()
    assert ws.is_tools_panel_expanded() is False
    assert ws.left.minimumWidth() == ws._left_width
    assert ws.splitter.isCollapsible(0) is False
    ws.set_tools_panel_expanded(True)
    qapp.processEvents()
    # 等 QTimer.singleShot(0) 再应用 50/50
    qapp.processEvents()
    assert ws.is_tools_panel_expanded() is True
    assert ws.tools.maximumWidth() > 0
    assert ws.splitter.sizes()[0] >= ws._left_width
    chat_w, tools_w = ws.content_splitter.sizes()
    total = chat_w + tools_w
    assert total > 0
    # 打开功能区后对话 / 功能约各占一半
    assert abs(chat_w - tools_w) <= max(2, total // 20)
    ws.toggle_tools_panel()
    qapp.processEvents()
    assert ws.is_tools_panel_expanded() is False
    assert ws.tools.maximumWidth() == 0
    assert ws.splitter.sizes()[0] >= ws._left_width
    ws.hide()
