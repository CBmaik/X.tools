"""测点表末尾「添加」按钮在双表重建后应能恢复。"""

from __future__ import annotations

from unittest.mock import MagicMock

import pytest


@pytest.fixture(scope="module")
def qapp():
    from PyQt6.QtWidgets import QApplication

    app = QApplication.instance()
    if app is None:
        app = QApplication([])
    return app


def test_ensure_add_button_row_recreates_when_missing(qapp):
    from components.table.points_table_ui import PointsTableUI

    table = MagicMock()
    table._cleaned = False
    table.utils._is_object_alive.return_value = True
    table.is_in_search_mode.return_value = False
    table.is_event_data = False
    table.get_display_row_count.return_value = 3
    table.rowCount.return_value = 4
    table.columnCount.return_value = 10
    table.ROW_HEIGHT = 50
    table.get_action_widget.return_value = None

    ui = PointsTableUI.__new__(PointsTableUI)
    ui.table = table
    ui._create_add_button = MagicMock()
    ui._is_widget_alive = MagicMock(return_value=False)

    ui.ensure_add_button_row()
    ui._create_add_button.assert_called_once_with(3)


def test_ensure_add_button_row_skips_when_present(qapp):
    from components.table.points_table_ui import PointsTableUI
    from PyQt6.QtWidgets import QWidget

    table = MagicMock()
    table._cleaned = False
    table.utils._is_object_alive.return_value = True
    table.is_in_search_mode.return_value = False
    table.is_event_data = False
    table.get_display_row_count.return_value = 3
    table.rowCount.return_value = 4
    existing = QWidget()
    table.get_action_widget.return_value = existing

    ui = PointsTableUI.__new__(PointsTableUI)
    ui.table = table
    ui._create_add_button = MagicMock()
    ui._is_widget_alive = MagicMock(return_value=True)

    ui.ensure_add_button_row()
    ui._create_add_button.assert_not_called()


def test_ensure_add_button_row_skips_search_mode(qapp):
    from components.table.points_table_ui import PointsTableUI

    table = MagicMock()
    table._cleaned = False
    table.utils._is_object_alive.return_value = True
    table.is_in_search_mode.return_value = True

    ui = PointsTableUI.__new__(PointsTableUI)
    ui.table = table
    ui._create_add_button = MagicMock()

    ui.ensure_add_button_row()
    ui._create_add_button.assert_not_called()


def test_sync_visible_action_widgets_ensures_add_button(qapp):
    from components.table.points_table_view import PointsTableView

    view = PointsTableView.__new__(PointsTableView)
    view._cleaned = False
    view._is_widget_alive = MagicMock(return_value=True)
    view.viewport_row_range = MagicMock(return_value=(0, 1))
    view.get_display_row_count = MagicMock(return_value=2)
    view.editing_rows = set()
    view.button_manager = None
    view.edit_mode_manager = None

    ui = MagicMock()
    ui.ensure_action_buttons = MagicMock()
    ui.ensure_add_button_row = MagicMock()
    view.ui_manager = ui

    PointsTableView.sync_visible_action_widgets(view, top_row=0, bottom_row=1, force=False)
    ui.ensure_add_button_row.assert_called_once_with()
