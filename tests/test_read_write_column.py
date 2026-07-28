"""读写类型列测试。

测试 _read_write_tag 方法和读写类型列（col=8）的 READ_WRITE_ROLE 返回值。
"""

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


def _make_model(qapp, points, is_event=False, is_service=False):
    table = MagicMock()
    table.is_event_data = is_event
    table.is_service_data = is_service
    table.editing_rows = set()
    table.checkbox_states = {}
    table.points_data = points
    table.get_point_for_display_row = lambda r: (
        points[r] if 0 <= r < len(points) else None
    )
    from components.table.publish_snapshot_store import PublishSnapshotStore
    table.publish_snapshot_store = PublishSnapshotStore()
    table.extract_publish_key_from_point = lambda p: str(p.get("key", "") or "")
    table.format_timestamp = lambda ts: "2024-01-01 12:00:00"
    table._action_column_index = None

    cols = 13 if is_service else (11 if is_event else 10)
    model = PointsTableModel(table, column_count=cols)
    model.set_display_row_count(len(points))
    return model, table


def test_read_write_tag_r():
    point = {"readWrite": "r"}
    model, _ = _make_model(None, [point])
    tag = model._read_write_tag(point)
    assert tag == {'tag': '只读', 'color_key': 'read_write_r'}


def test_read_write_tag_w():
    point = {"readWrite": "w"}
    model, _ = _make_model(None, [point])
    tag = model._read_write_tag(point)
    assert tag == {'tag': '只写', 'color_key': 'read_write_w'}


def test_read_write_tag_rw():
    point = {"readWrite": "rw"}
    model, _ = _make_model(None, [point])
    tag = model._read_write_tag(point)
    assert tag == {'tag': '读写', 'color_key': 'read_write_rw'}


def test_read_write_tag_default():
    point = {}
    model, _ = _make_model(None, [point])
    tag = model._read_write_tag(point)
    assert tag == {'tag': '只读', 'color_key': 'read_write_r'}


def test_read_write_role_display(qapp):
    points = [{"_name": "P1", "key": "test_key", "readWrite": "rw"}]
    model, _ = _make_model(qapp, points)
    idx = model.index(0, 8)
    tag = model.data(idx, PointsTableModel.READ_WRITE_ROLE)
    assert tag == {'tag': '读写', 'color_key': 'read_write_rw'}


def test_read_write_role_display_r(qapp):
    points = [{"_name": "P1", "key": "test_key", "readWrite": "r"}]
    model, _ = _make_model(qapp, points)
    idx = model.index(0, 8)
    tag = model.data(idx, PointsTableModel.READ_WRITE_ROLE)
    assert tag == {'tag': '只读', 'color_key': 'read_write_r'}


def test_read_write_role_display_w(qapp):
    points = [{"_name": "P1", "key": "test_key", "readWrite": "w"}]
    model, _ = _make_model(qapp, points)
    idx = model.index(0, 8)
    tag = model.data(idx, PointsTableModel.READ_WRITE_ROLE)
    assert tag == {'tag': '只写', 'color_key': 'read_write_w'}


def test_column_for_field_read_write():
    points = [{"_name": "P1"}]
    model, _ = _make_model(None, points)
    assert model._column_for_field('readWrite') == 8


def test_action_column_index_points():
    points = [{"_name": "P1"}]
    model, _ = _make_model(None, points)
    assert model._action_column_index() == 9


def test_display_role_chinese_label(qapp):
    points = [{"_name": "P1", "key": "test_key", "readWrite": "rw"}]
    model, _ = _make_model(qapp, points)
    idx = model.index(0, 8)
    text = model.data(idx, Qt.ItemDataRole.DisplayRole)
    assert text == '读写'


def test_service_action_column_no_read_write_role(qapp):
    """服务表 col=12 是操作列，不应返回读写标签。"""
    points = [{"ServiceName": "", "identifier": "AntiRev", "key": "k", "readWrite": "r"}]
    model, _ = _make_model(qapp, points, is_service=True)
    assert model._action_column_index() == 12
    assert model._column_for_field("readWrite") is None
    idx = model.index(0, 12)
    assert model.data(idx, PointsTableModel.READ_WRITE_ROLE) is None


def test_event_action_column_no_read_write_role(qapp):
    """事件表操作列为 10，col=8 是发布时间，不应返回读写标签。"""
    points = [{"type": "event", "code": "c1", "key": "ek", "readWrite": "r"}]
    model, _ = _make_model(qapp, points, is_event=True)
    assert model._action_column_index() == 10
    assert model._column_for_field("readWrite") is None
    idx = model.index(0, 8)
    assert model.data(idx, PointsTableModel.READ_WRITE_ROLE) is None


def test_service_publish_time_no_sync_tags_role(qapp):
    """服务表 col=11 是发布时间，不应返回上报策略标签。"""
    points = [{"ServiceName": "", "identifier": "AntiRev", "key": "k",
               "sync": [{"strategy": "loop", "param": 60000}]}]
    model, _ = _make_model(qapp, points, is_service=True)
    assert model._column_for_field("sync") is None
    idx = model.index(0, 11)
    assert model.data(idx, PointsTableModel.SYNC_TAGS_ROLE) is None
