"""测点表 ToolTipRole 省略悬停逻辑测试。"""

from __future__ import annotations

from unittest.mock import MagicMock

import pytest
from PyQt6.QtCore import Qt
from PyQt6.QtGui import QFontMetrics
from PyQt6.QtWidgets import QApplication, QHeaderView, QWidget

from components.table.points_table_model import PointsTableModel


@pytest.fixture(scope="module")
def qapp():
    app = QApplication.instance()
    if app is None:
        app = QApplication([])
    return app


@pytest.fixture
def point_model(qapp):
    table = MagicMock()
    table.is_event_data = False
    table.is_service_data = False
    table.editing_rows = set()
    table.checkbox_states = {}
    table.points_data = [
        {
            "_name": "VeryLongPointNameForEllipsisTest",
            "key": "long_key_identifier",
            "val": "0",
            "readWrite": "r",
            "sync": [{"strategy": "loop", "param": 60000}],
        }
    ]
    table.get_point_for_display_row = lambda r: (
        table.points_data[r] if 0 <= r < len(table.points_data) else None
    )
    table.publish_snapshot_store = None
    probe = QWidget()
    metrics = QFontMetrics(probe.font())
    table.fontMetrics = MagicMock(return_value=metrics)

    header = QHeaderView(Qt.Orientation.Horizontal)
    for col in range(9):
        header.resizeSection(col, 120)
    table.horizontalHeader = MagicMock(return_value=header)

    model = PointsTableModel(table, column_count=9)
    model.set_display_row_count(1)
    return model, table


def test_tooltip_none_when_text_fits(point_model):
    model, table = point_model
    table.horizontalHeader().sectionSize = MagicMock(return_value=800)
    idx = model.index(0, 2)
    assert model.data(idx, Qt.ItemDataRole.ToolTipRole) is None


def test_tooltip_full_text_when_elided(point_model):
    model, table = point_model
    table.horizontalHeader().sectionSize = MagicMock(return_value=60)
    idx = model.index(0, 2)
    tip = model.data(idx, Qt.ItemDataRole.ToolTipRole)
    assert tip == "VeryLongPointNameForEllipsisTest"


def test_sync_column_display(point_model):
    model, _ = point_model
    idx = model.index(0, 7)
    assert model.data(idx, Qt.ItemDataRole.DisplayRole) == "周期 60s"


def test_publish_value_hyperlink_roles(point_model):
    model, table = point_model
    from components.table.publish_snapshot_store import PublishSnapshotStore

    table.publish_snapshot_store = PublishSnapshotStore()
    table.publish_snapshot_store.apply_batch(
        {"long_key_identifier": {"publish_val": "12.3", "ts": 1_700_000_000_000}}
    )
    table.extract_publish_key_from_point = lambda p: str(p.get("key", "") or "")
    table.format_timestamp = lambda ts: "2024-01-01 00:00:00"

    idx = model.index(0, 5)
    assert model.data(idx, Qt.ItemDataRole.DisplayRole) == "12.3"
    assert model.data(idx, Qt.ItemDataRole.UserRole) == "hyperlink"
    fg = model.data(idx, Qt.ItemDataRole.ForegroundRole)
    assert fg is not None
    assert fg.red() + fg.green() + fg.blue() > 0


def test_hyperlink_delegate_no_underline(point_model):
    """发布值超链接仅使用链接色，不绘制下划线。"""
    from PyQt6.QtGui import QColor
    from PyQt6.QtWidgets import QStyleOptionViewItem, QApplication
    from components.table.theme_aware_table_delegate import ThemeAwareTableDelegate

    QApplication.instance() or QApplication([])
    model, table = point_model
    from components.table.publish_snapshot_store import PublishSnapshotStore

    table.publish_snapshot_store = PublishSnapshotStore()
    table.publish_snapshot_store.apply_batch(
        {"long_key_identifier": {"publish_val": "1", "ts": 1_700_000_000_000}}
    )
    table.extract_publish_key_from_point = lambda p: str(p.get("key", "") or "")
    table.format_timestamp = lambda ts: "2024-01-01 00:00:00"

    idx = model.index(0, 5)
    delegate = ThemeAwareTableDelegate()
    option = QStyleOptionViewItem()
    delegate.initStyleOption(option, idx)

    assert option.font.underline() is False
    text_color = option.palette.color(option.palette.ColorRole.Text)
    assert text_color != QColor(0, 0, 0)
    assert text_color.red() + text_color.green() + text_color.blue() > 100
