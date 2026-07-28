"""上报策略标签渲染测试。

测试 get_sync_tags() helper、PointsTableModel 的 SYNC_TAGS_ROLE，
以及 ThemeAwareTableDelegate 的 _paint_sync_tags 绘制逻辑。
"""

from __future__ import annotations

from unittest.mock import MagicMock, patch

import pytest
from PyQt6.QtCore import Qt
from PyQt6.QtGui import QColor

from utils.sync_config_helper import get_sync_tags
from components.table.points_table_model import PointsTableModel


@pytest.fixture(scope="module")
def qapp():
    from PyQt6.QtWidgets import QApplication
    app = QApplication.instance()
    if app is None:
        app = QApplication([])
    return app


def _make_model(qapp, points, is_event=False, is_service=False, editing_rows=None):
    table = MagicMock()
    table.is_event_data = is_event
    table.is_service_data = is_service
    table.editing_rows = editing_rows or set()
    table.checkbox_states = {}
    table.points_data = points
    table.get_point_for_display_row = lambda r: (
        points[r] if 0 <= r < len(points) else None
    )
    from components.table.publish_snapshot_store import PublishSnapshotStore
    table.publish_snapshot_store = PublishSnapshotStore()
    table.extract_publish_key_from_point = lambda p: str(p.get("key", "") or "")
    table.format_timestamp = lambda ts: "2024-01-01 12:00:00"

    model = PointsTableModel(table, column_count=9)
    model.set_display_row_count(len(points))
    return model, table


# ---------- helper 层 ----------

def test_get_sync_tags_loop_only():
    point = {"readWrite": "r", "sync": [{"strategy": "loop", "param": 60000}]}
    tags = get_sync_tags(point)
    assert tags == [{"tag": "周期", "color_key": "sync_loop", "suffix": "60s"}]


def test_get_sync_tags_loop_and_change():
    point = {"readWrite": "rw", "sync": [
        {"strategy": "loop", "param": 60000},
        {"strategy": "change", "param": 60000}]}
    tags = get_sync_tags(point)
    assert tags == [
        {"tag": "周期", "color_key": "sync_loop", "suffix": "60s"},
        {"tag": "变位", "color_key": "sync_change", "suffix": ""}]


def test_get_sync_tags_write_only_empty():
    point = {"readWrite": "w", "sync": []}
    assert get_sync_tags(point) == []


def test_get_sync_tags_default_readonly():
    point = {"readWrite": "r"}
    assert get_sync_tags(point) == [{"tag": "周期", "color_key": "sync_loop", "suffix": "60s"}]


def test_get_sync_tags_loop_ms_not_round_seconds():
    point = {"readWrite": "r", "sync": [{"strategy": "loop", "param": 1500}]}
    assert get_sync_tags(point) == [{"tag": "周期", "color_key": "sync_loop", "suffix": "1500ms"}]


def test_get_sync_tags_unknown_strategy_filtered():
    point = {"readWrite": "r", "sync": [{"strategy": "custom", "param": 1000}]}
    assert get_sync_tags(point) == []


# ---------- model 层 ----------

def test_model_sync_tags_role_loop(qapp):
    points = [{"_name": "P1", "key": "k1", "readWrite": "r",
               "sync": [{"strategy": "loop", "param": 60000}]}]
    model, _ = _make_model(qapp, points)
    idx = model.index(0, 7)
    tags = model.data(idx, PointsTableModel.SYNC_TAGS_ROLE)
    assert tags == [{"tag": "周期", "color_key": "sync_loop", "suffix": "60s"}]


def test_model_sync_tags_role_write_only_empty(qapp):
    points = [{"_name": "P2", "key": "k2", "readWrite": "w", "sync": []}]
    model, _ = _make_model(qapp, points)
    idx = model.index(0, 7)
    assert model.data(idx, PointsTableModel.SYNC_TAGS_ROLE) == []
    assert model.data(idx, Qt.ItemDataRole.DisplayRole) == "—"


def test_model_sync_tags_role_display_role_unchanged(qapp):
    points = [{"_name": "P3", "key": "k3", "readWrite": "rw", "sync": [
        {"strategy": "loop", "param": 60000},
        {"strategy": "change", "param": 60000}]}]
    model, _ = _make_model(qapp, points)
    idx = model.index(0, 7)
    assert model.data(idx, Qt.ItemDataRole.DisplayRole) == "周期 60s · 变位"
    tags = model.data(idx, PointsTableModel.SYNC_TAGS_ROLE)
    assert len(tags) == 2


# ---------- delegate 层 ----------

def test_delegate_paint_sync_tags(qapp):
    from components.table.theme_aware_table_delegate import ThemeAwareTableDelegate
    from PyQt6.QtWidgets import QStyleOptionViewItem, QWidget

    widget = QWidget()
    delegate = ThemeAwareTableDelegate()
    tags = [
        {"tag": "周期", "color_key": "sync_loop", "suffix": "60s"},
        {"tag": "变位", "color_key": "sync_change", "suffix": ""},
    ]

    painter = MagicMock()
    fm = MagicMock()
    fm.horizontalAdvance.return_value = 50
    fm.height.return_value = 16
    painter.fontMetrics.return_value = fm

    option = QStyleOptionViewItem()
    option.widget = widget
    option.font = widget.font()
    option.rect = widget.rect()

    delegate._paint_sync_tags(painter, option, MagicMock(), tags)

    assert painter.drawRoundedRect.call_count == 2
    assert painter.drawText.call_count == 3


def test_delegate_paint_empty_tags_falls_through(qapp):
    from components.table.theme_aware_table_delegate import ThemeAwareTableDelegate
    from PyQt6.QtGui import QPainter, QPixmap
    from PyQt6.QtWidgets import QStyleOptionViewItem, QWidget

    widget = QWidget()
    delegate = ThemeAwareTableDelegate()

    index = MagicMock()
    index.data.side_effect = lambda role: {
        Qt.ItemDataRole.DisplayRole: "—",
        Qt.ItemDataRole.ForegroundRole: None,
        Qt.ItemDataRole.UserRole: None,
        PointsTableModel.FRESHNESS_DOT_ROLE: None,
        PointsTableModel.SYNC_TAGS_ROLE: [],
    }.get(role)
    index.isValid.return_value = True

    pixmap = QPixmap(100, 30)
    painter = QPainter(pixmap)
    option = QStyleOptionViewItem()
    option.rect = pixmap.rect()
    option.widget = widget
    option.font = widget.font()

    with patch.object(ThemeAwareTableDelegate, "_paint_sync_tags") as mock_tags:
        try:
            delegate.paint(painter, option, index)
        except Exception:
            pass
        mock_tags.assert_not_called()
    painter.end()
