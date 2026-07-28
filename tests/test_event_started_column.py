"""事件表「是否发布」列：表头/索引与默认关闭开关。"""

from __future__ import annotations

from unittest.mock import MagicMock

import pytest
from PyQt6.QtCore import Qt
from PyQt6.QtWidgets import QApplication

from components.table.points_table_model import PointsTableModel
from components.table.points_table_ui import PointsTableUI
from components.table.points_table_view import PointsTableView
from components.toggle_switch import ToggleSwitch


@pytest.fixture(scope="module")
def qapp():
    app = QApplication.instance()
    if app is None:
        app = QApplication([])
    return app


def _make_event_model(points):
    table = MagicMock()
    table.is_event_data = True
    table.is_service_data = False
    table.editing_rows = set()
    table.checkbox_states = {}
    table.points_data = points
    table.get_point_for_display_row = lambda r: (
        points[r] if 0 <= r < len(points) else None
    )
    table._action_column_index = lambda: 10
    table._event_started_column_index = lambda: 9
    from components.table.publish_snapshot_store import PublishSnapshotStore

    table.publish_snapshot_store = PublishSnapshotStore()
    table.extract_publish_key_from_point = lambda p: str(p.get("key", "") or "")
    table.format_timestamp = lambda ts: ""
    table._get_display_text = lambda v: str(v or "")
    table.data_formatter = None

    model = PointsTableModel(table, column_count=11)
    model.set_display_row_count(len(points))
    return model, table


def test_event_started_column_mapping():
    model, _ = _make_event_model([{"code": "E1"}])
    assert model._column_for_field("started") == 9
    assert model._column_for_field("is_started") == 9
    assert model._column_for_field("ts") == 8
    assert model._action_column_index() == 10


def test_event_started_column_display_empty(qapp):
    model, _ = _make_event_model([{"code": "E1", "started": True}])
    idx = model.index(0, 9)
    assert model.data(idx, Qt.ItemDataRole.DisplayRole) == ""


def _make_event_view_for_switch(points):
    view = PointsTableView()
    view.is_event_data = True
    view.is_service_data = False
    view.total_rows = len(points)
    view.points_data = points
    view.get_display_row_count = lambda: len(points)
    view.get_point_for_display_row = lambda r: view.points_data[r]
    view.utils = MagicMock()
    view.utils._is_object_alive = MagicMock(return_value=True)
    view._cleaned = False
    view.editing_rows = set()

    model = PointsTableModel(view, 11)
    model.set_display_row_count(len(points))
    view.attach_model(model)
    view.setRowCount(len(points))

    # 避免 PointsTableUI.__init__ 预创建组件池（Qt 测试环境易崩）
    ui = PointsTableUI.__new__(PointsTableUI)
    ui.table = view
    return view, ui


def test_event_started_switch_default_off(qapp):
    view, ui = _make_event_view_for_switch([{"code": "E1"}])
    ui.ensure_event_started_switch(0)

    cell = view.cellWidget(0, 9)
    assert cell is not None
    switch = cell.findChild(ToggleSwitch)
    assert switch is not None
    assert switch.is_on is False


def test_event_started_switch_reads_memory_flag(qapp):
    view, ui = _make_event_view_for_switch([{"code": "E1", "started": True}])
    ui.ensure_event_started_switch(0)

    switch = view.cellWidget(0, 9).findChild(ToggleSwitch)
    assert switch is not None
    assert switch.is_on is True


def test_view_event_started_column_index(qapp):
    view = PointsTableView()
    view.is_event_data = True
    assert view._event_started_column_index() == 9
    assert view._action_column_index() == 10
    view.is_event_data = False
    assert view._event_started_column_index() == -1
