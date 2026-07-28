"""服务表入参/出参值、时间列（前端占位）相关断言。"""

from __future__ import annotations

from unittest.mock import MagicMock

import pytest
from PyQt6.QtCore import Qt

from components.table.points_table_model import PointsTableModel


@pytest.fixture(scope="module")
def qapp():
    from PyQt6.QtWidgets import QApplication

    app = QApplication.instance()
    if app is None:
        app = QApplication([])
    return app


def _make_service_model(points):
    table = MagicMock()
    table.is_event_data = False
    table.is_service_data = True
    table.editing_rows = set()
    table.checkbox_states = {}
    table.points_data = points
    table.get_point_for_display_row = lambda r: (
        points[r] if 0 <= r < len(points) else None
    )
    from components.table.publish_snapshot_store import PublishSnapshotStore

    table.publish_snapshot_store = PublishSnapshotStore()
    table.extract_publish_key_from_point = lambda p: str(
        p.get("identifier") or p.get("key", "") or ""
    )
    table.format_timestamp = lambda ts: "2024-01-01 12:00:00"
    table.data_formatter = None
    table._action_column_index = None

    model = PointsTableModel(table, column_count=13)
    model.set_display_row_count(len(points))
    return model, table


def test_service_column_field_mapping():
    model, _ = _make_service_model([{"identifier": "S1", "key": "a"}])
    assert model._column_for_field("key") == 4
    assert model._column_for_field("input_val") == 5
    assert model._column_for_field("input_ts") == 6
    assert model._column_for_field("val") == 7
    assert model._column_for_field("output_val") == 8
    assert model._column_for_field("output_ts") == 9
    assert model._column_for_field("publish_val") == 10
    assert model._column_for_field("ts") == 11
    assert model._publish_column_indices() == (10, 11)
    assert model._action_column_index() == 12


def test_service_io_value_time_placeholder_empty(qapp):
    points = [
        {
            "ServiceName": "AntiRev",
            "identifier": "AntiRevFlowEn",
            "key": "AntiRevFlowEn",
            "val": "OutKey",
        }
    ]
    model, _ = _make_service_model(points)
    assert model.data(model.index(0, 4), Qt.ItemDataRole.DisplayRole)  # 入参测点
    assert model.data(model.index(0, 5), Qt.ItemDataRole.DisplayRole) == ""
    assert model.data(model.index(0, 6), Qt.ItemDataRole.DisplayRole) == ""
    assert "OutKey" in str(model.data(model.index(0, 7), Qt.ItemDataRole.DisplayRole) or "")
    assert model.data(model.index(0, 8), Qt.ItemDataRole.DisplayRole) == ""
    assert model.data(model.index(0, 9), Qt.ItemDataRole.DisplayRole) == ""


def test_service_io_value_time_from_point_fields(qapp):
    points = [
        {
            "ServiceName": "AntiRev",
            "identifier": "AntiRevFlowEn",
            "key": "AntiRevFlowEn",
            "val": "",
            "input_val": "1",
            "input_ts": "1700000000000",
            "output_val": "ok",
            "output_ts": "1700000001000",
        }
    ]
    model, table = _make_service_model(points)
    table.data_formatter = MagicMock()
    table.data_formatter.format_timestamp.side_effect = lambda ts: f"fmt-{ts}"
    assert model.data(model.index(0, 5), Qt.ItemDataRole.DisplayRole) == "1"
    assert model.data(model.index(0, 6), Qt.ItemDataRole.DisplayRole) == "fmt-1700000000000"
    assert model.data(model.index(0, 8), Qt.ItemDataRole.DisplayRole) == "ok"
    assert model.data(model.index(0, 9), Qt.ItemDataRole.DisplayRole) == "fmt-1700000001000"
