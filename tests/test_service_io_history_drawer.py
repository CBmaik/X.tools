"""服务 Tab 入参值/出参值可点击打开历史抽屉（data_type=service）。"""

from __future__ import annotations

from unittest.mock import MagicMock

import pytest
from PyQt6.QtCore import Qt

from components.table.points_table_events import PointsTableEvents
from components.table.points_table_model import PointsTableModel
from components.table.publish_snapshot_store import PublishSnapshotStore


@pytest.fixture(scope="module")
def qapp():
    from PyQt6.QtWidgets import QApplication

    app = QApplication.instance()
    if app is None:
        app = QApplication([])
    return app


def _make_service_table(points, *, with_snapshot=True):
    table = MagicMock()
    table.is_event_data = False
    table.is_service_data = True
    table.editing_rows = set()
    table.checkbox_states = {}
    table.points_data = points
    table.file_name = "dev.db"
    table.parent = MagicMock()
    table.parent.show_point_history = MagicMock()
    table.get_point_for_display_row = lambda r: (
        points[r] if 0 <= r < len(points) else None
    )
    table.publish_snapshot_store = PublishSnapshotStore()
    if with_snapshot:
        table.publish_snapshot_store.apply_batch(
            {
                "SetLog:Log": {"publish_val": "11", "ts": 100},
                "SetLog:@online_status": {"publish_val": "1", "ts": 200},
            }
        )
    table.extract_publish_key_from_point = lambda p: str(p.get("identifier") or "")
    table.format_timestamp = lambda ts: f"fmt-{ts}"
    table.data_formatter = None
    table._action_column_index = None
    table.utils = MagicMock()
    table.utils._get_safe_data_index = MagicMock(return_value=0)
    table.utils._get_complete_data_source = MagicMock(return_value=points)

    model = PointsTableModel(table, column_count=13)
    model.set_display_row_count(len(points))
    table.points_model = model
    return table, model


def test_service_io_cols_hyperlink_when_snapshot_present(qapp):
    points = [
        {
            "ServiceName": "SetLog",
            "identifier": "SetLog",
            "key": "Log",
            "val": "@online_status",
        }
    ]
    _, model = _make_service_table(points)
    for col in (5, 8):
        idx = model.index(0, col)
        assert model.data(idx, Qt.ItemDataRole.DisplayRole)
        assert model.data(idx, Qt.ItemDataRole.UserRole) == "hyperlink"
        assert model.data(idx, Qt.ItemDataRole.ForegroundRole) == model._hyperlink_color


def test_service_io_cols_no_hyperlink_when_empty(qapp):
    points = [
        {
            "ServiceName": "SetLog",
            "identifier": "SetLog",
            "key": "Log",
            "val": "@online_status",
        }
    ]
    _, model = _make_service_table(points, with_snapshot=False)
    assert model.data(model.index(0, 5), Qt.ItemDataRole.UserRole) is None
    assert model.data(model.index(0, 8), Qt.ItemDataRole.UserRole) is None


def test_click_input_val_opens_history_with_composite_key(qapp):
    points = [
        {
            "ServiceName": "SetLog",
            "identifier": "SetLog",
            "key": "Log",
            "val": "@online_status",
        }
    ]
    table, _ = _make_service_table(points)
    events = PointsTableEvents(table)
    events.on_cell_clicked(0, 5)
    table.parent.show_point_history.assert_called_once()
    args, kwargs = table.parent.show_point_history.call_args
    assert args[0] == "dev.db"
    assert args[2] == "SetLog:Log"
    assert kwargs.get("data_type") == "service"


def test_click_output_val_opens_history_with_composite_key(qapp):
    points = [
        {
            "ServiceName": "SetLog",
            "identifier": "SetLog",
            "key": "Log",
            "val": "@online_status",
        }
    ]
    table, _ = _make_service_table(points)
    events = PointsTableEvents(table)
    events.on_cell_clicked(0, 8)
    table.parent.show_point_history.assert_called_once()
    args, kwargs = table.parent.show_point_history.call_args
    assert args[2] == "SetLog:@online_status"
    assert kwargs.get("data_type") == "service"


def test_resolve_prefers_param_with_snapshot():
    points = [
        {
            "identifier": "Svc",
            "key": "a\nb",
            "val": "x\ny",
        }
    ]
    table, _ = _make_service_table(points, with_snapshot=False)
    table.publish_snapshot_store.apply_batch(
        {"Svc:b": {"publish_val": "2", "ts": 1}}
    )
    events = PointsTableEvents(table)
    assert events._resolve_service_history_key(points[0], io_column=5) == "Svc:b"
