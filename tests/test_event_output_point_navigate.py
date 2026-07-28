"""事件「输出测点」超链接样式与跳转测点编辑助手测试。"""

from __future__ import annotations

from unittest.mock import MagicMock

import pytest
from PyQt6.QtCore import Qt
from PyQt6.QtWidgets import QApplication

from components.table.points_table_model import PointsTableModel
from utils.pages.points_page_creator import PointsPageCreator


@pytest.fixture(scope="module")
def qapp():
    app = QApplication.instance()
    if app is None:
        app = QApplication([])
    return app


@pytest.fixture
def event_model(qapp):
    table = MagicMock()
    table.is_event_data = True
    table.is_service_data = False
    table.editing_rows = set()
    table.checkbox_states = {}
    table.points_data = [
        {
            "code": "AlarmOutFan",
            "type": "Alert",
            "expression": "Ala_OutFan == 1",
            "outParams": [{"key": "Ala_OutFan", "val": "Ala_OutFan", "ts": 1}],
        },
        {
            "code": "EmptyOut",
            "type": "Alert",
            "expression": "",
            "outParams": [{"key": "", "val": "", "ts": 1}],
        },
    ]
    table.get_point_for_display_row = lambda r: (
        table.points_data[r] if 0 <= r < len(table.points_data) else None
    )
    table._get_display_text = lambda v: str(v) if v is not None else ""
    table.publish_snapshot_store = None
    table.is_in_search_mode = lambda: False
    table.get_display_row_count = lambda: len(table.points_data)

    model = PointsTableModel(table, column_count=11)
    model.set_display_row_count(2)
    return model, table


def test_event_output_point_nav_key_prefers_key():
    assert (
        PointsTableModel._event_output_point_nav_key(
            {"outParams": [{"key": "K1", "val": "V1"}]}
        )
        == "K1"
    )
    assert (
        PointsTableModel._event_output_point_nav_key(
            {"outParams": [{"key": "", "val": "V1"}]}
        )
        == "V1"
    )
    assert PointsTableModel._event_output_point_nav_key({"outParams": []}) == ""


def test_event_output_point_hyperlink_roles(event_model):
    model, _ = event_model
    idx = model.index(0, 6)
    assert model.data(idx, Qt.ItemDataRole.DisplayRole) == "Ala_OutFan"
    assert model.data(idx, Qt.ItemDataRole.UserRole) == "hyperlink"
    fg = model.data(idx, Qt.ItemDataRole.ForegroundRole)
    assert fg is not None
    assert fg.red() + fg.green() + fg.blue() > 0


def test_event_output_point_empty_no_hyperlink(event_model):
    model, _ = event_model
    idx = model.index(1, 6)
    assert model.data(idx, Qt.ItemDataRole.UserRole) is None
    assert model.data(idx, Qt.ItemDataRole.ForegroundRole) is None


def _flush_qt_timers(qapp):
    qapp.processEvents()


def test_navigate_to_point_edit_opens_row(qapp):
    page = MagicMock()
    table = MagicMock()
    table.get_display_row_count = MagicMock(return_value=2)
    table.get_point_for_display_row = MagicMock(
        side_effect=lambda r: [
            {"key": "other"},
            {"key": "Ala_OutFan"},
        ][r]
    )
    table.publish_key_row_index = None
    table.scrollToRow = MagicMock()
    table.toggle_edit_mode = MagicMock()
    table.sync_viewport_content = MagicMock()
    table.get_action_column_container = MagicMock(return_value=None)
    table.clear_search_filter = MagicMock()
    table.tooltip = MagicMock()

    switch_tab = MagicMock()
    page._points_list_ctx = {
        "switch_tab": switch_tab,
        "tab_table_cache": {0: table},
    }

    ok = PointsPageCreator.navigate_to_point_edit(page, "Ala_OutFan")
    assert ok is True
    switch_tab.assert_called_once_with(0)
    table.scrollToRow.assert_called_once_with(1, 0)
    table.sync_viewport_content.assert_called_once_with(force_actions=True)
    table.toggle_edit_mode.assert_not_called()
    _flush_qt_timers(qapp)
    table.toggle_edit_mode.assert_called_once_with(1, True, force=True)


def test_navigate_to_point_edit_missing_key_notifies():
    page = MagicMock()
    table = MagicMock()
    table.get_display_row_count = MagicMock(return_value=1)
    table.get_point_for_display_row = MagicMock(return_value={"key": "other"})
    table.publish_key_row_index = None
    table.scrollToRow = MagicMock()
    table.toggle_edit_mode = MagicMock()
    table.clear_search_filter = MagicMock()
    tip = MagicMock()
    table.tooltip = tip

    page._points_list_ctx = {
        "switch_tab": MagicMock(),
        "tab_table_cache": {0: table},
    }

    ok = PointsPageCreator.navigate_to_point_edit(page, "MissingKey")
    assert ok is False
    table.toggle_edit_mode.assert_not_called()
    tip.show_tooltip.assert_called_once()
    assert "MissingKey" in tip.show_tooltip.call_args[0][0]


def test_navigate_to_point_edit_defers_when_table_missing(qapp):
    page = MagicMock()
    ctx = {"switch_tab": MagicMock(), "tab_table_cache": {}}
    page._points_list_ctx = ctx

    ok = PointsPageCreator.navigate_to_point_edit(page, "Ala_OutFan")
    assert ok is True
    assert ctx["pending_point_edit_key"] == "Ala_OutFan"

    table = MagicMock()
    table.get_display_row_count = MagicMock(return_value=1)
    table.get_point_for_display_row = MagicMock(return_value={"key": "Ala_OutFan"})
    table.publish_key_row_index = None
    table.scrollToRow = MagicMock()
    table.toggle_edit_mode = MagicMock()
    table.sync_viewport_content = MagicMock()
    table.get_action_column_container = MagicMock(return_value=None)

    PointsPageCreator._consume_pending_point_edit(page, table)
    assert "pending_point_edit_key" not in ctx
    table.toggle_edit_mode.assert_not_called()
    _flush_qt_timers(qapp)
    table.toggle_edit_mode.assert_called_once_with(0, True, force=True)


def test_table_event_handler_delegates_cell_click_to_events():
    from components.common.table_event_handler import TableEventHandler

    table = MagicMock()
    events = MagicMock()
    table.events = events
    handler = TableEventHandler(table)

    handler.on_cell_clicked(3, 6)

    events.on_cell_clicked.assert_called_once_with(3, 6)


def test_table_event_handler_col6_reaches_navigate(monkeypatch):
    """经 TableEventHandler → PointsTableEvents 到达 navigate_to_point_edit。"""
    from components.common.table_event_handler import TableEventHandler
    from components.table.points_table_events import PointsTableEvents

    page = MagicMock()
    table = MagicMock()
    table.is_event_data = True
    table.is_service_data = False
    table.parent = page
    table.points_data = [
        {"outParams": [{"key": "Ala_OutFan", "val": "Ala_OutFan"}]}
    ]
    table.utils = MagicMock()
    table.utils._get_safe_data_index = MagicMock(return_value=0)

    events = PointsTableEvents(table)
    table.events = events
    called = {}

    def _fake_nav(p, key):
        called["page"] = p
        called["key"] = key
        return True

    monkeypatch.setattr(PointsPageCreator, "navigate_to_point_edit", staticmethod(_fake_nav))

    handler = TableEventHandler(table)
    handler.on_cell_clicked(0, 6)

    assert called.get("key") == "Ala_OutFan"
    assert called.get("page") is page


def test_update_buttons_to_edit_mode_ensures_action_widget():
    from components.common.table_button_manager import TableButtonManager

    table = MagicMock()
    container = MagicMock()
    layout = MagicMock()
    inner = MagicMock()
    container.layout.return_value = layout
    layout.itemAt.return_value.layout.return_value = inner

    state = {"ready": False}

    def _get_action(row):
        return container if state["ready"] else None

    def _ensure(row, force=False):
        state["ready"] = True

    table.get_action_widget = _get_action
    table.ui_manager = MagicMock()
    table.ui_manager.ensure_action_buttons = _ensure

    mgr = TableButtonManager(table)
    mgr.create_buttons = MagicMock()
    mgr.update_buttons_to_edit_mode(3)

    assert state["ready"] is True
    mgr.create_buttons.assert_called_once_with(3, container, inner, "edit")


def test_enter_point_edit_mode_seeds_from_point_data(qapp):
    """item 文本为空时仍用 point_data 填充名称/标识符。"""
    from components.edit_mode_manager import EditModeManager
    from PyQt6.QtWidgets import QTableWidgetItem, QWidget

    table = QWidget()
    table.is_event_data = False
    table.is_service_data = False
    table.editing_rows = set()
    table.points_data = [
        {"_name": "Err_ARCBoard", "key": "Err_ARCBoard", "val": "${fixed}:0"}
    ]
    table.original_data = [dict(table.points_data[0])]
    table.get_display_row_to_original_index = lambda row: 0
    table._get_display_text = lambda v: "0"

    empty_item = QTableWidgetItem("")
    table.item = lambda row, col: empty_item
    table.setItem = MagicMock()
    widgets = {}

    def _set_cell_widget(row, col, w):
        widgets[(row, col)] = w

    table.setCellWidget = _set_cell_widget
    table.cellWidget = lambda r, c: widgets.get((r, c))
    table.resizeEvent = MagicMock()

    mgr = EditModeManager(table)
    mgr.button_manager = MagicMock()
    mgr._span_value_edit_cell = MagicMock()
    mgr._enter_point_edit_mode(0)

    name_edit = widgets.get((0, 2))
    key_edit = widgets.get((0, 3))
    assert name_edit is not None
    assert key_edit is not None
    assert name_edit.text() == "Err_ARCBoard"
    assert key_edit.text() == "Err_ARCBoard"
