"""双表 Stretch 持久化与排序表头图标预留。"""

from __future__ import annotations

import sys

from PyQt6.QtCore import Qt
from PyQt6.QtWidgets import QApplication, QHeaderView


_APP = None


def _qapp():
    global _APP
    _APP = QApplication.instance() or QApplication(sys.argv)
    return _APP


def test_sort_header_icon_reserve():
    from components.table.sort_indicator_header_view import SortIndicatorHeaderView

    _qapp()
    header = SortIndicatorHeaderView(Qt.Orientation.Horizontal)
    header.set_sortable_columns({2, 3})
    assert header.icon_reserve_right(2) == (
        SortIndicatorHeaderView.ICON_SLOT_W
        + SortIndicatorHeaderView.ICON_RIGHT_MARGIN
    )
    assert header.icon_reserve_right(6) == 0
    tw = header.text_draw_width(100, 2)
    assert tw == 100 - 2 * SortIndicatorHeaderView.TEXT_PAD_H - (
        SortIndicatorHeaderView.ICON_SLOT_W
        + SortIndicatorHeaderView.ICON_RIGHT_MARGIN
    )


def test_stretch_last_visible_and_restore():
    from components.table.fixed_action_column_container import (
        FixedActionColumnContainer,
        _MIN_STRATEGY_PX,
    )
    from components.table.points_table_model import PointsTableModel
    from components.table.points_table_view import PointsTableView

    _qapp()
    view = PointsTableView()
    view.is_event_data = False
    view.is_service_data = False
    model = PointsTableModel(view, 9)
    view.attach_model(model)
    # 窄视口：最后一列应保底可读，并允许横向滚动（非 Stretch 挤扁）
    view.setFixedWidth(420)
    container = FixedActionColumnContainer(view)
    container.resize(600, 360)
    container.show()
    _qapp().processEvents()
    container.ensure_stretch()
    _qapp().processEvents()

    header = view.horizontalHeader()
    assert container._stretch_col == 7
    assert header.sectionResizeMode(7) == QHeaderView.ResizeMode.Interactive
    assert header.sectionSize(7) >= _MIN_STRATEGY_PX
    assert view.horizontalScrollBarPolicy() == Qt.ScrollBarPolicy.ScrollBarAsNeeded
    assert "FixedActionColumnTable" == container._action_table.objectName()


def test_sort_header_icon_slot_no_opaque_fill_patch():
    """排序图标槽不得用半透明 fillsRect 补色（会显出灰块）。"""
    import inspect

    from components.table.sort_indicator_header_view import SortIndicatorHeaderView

    src = inspect.getsource(SortIndicatorHeaderView.paintSection)
    assert "fillsRect" not in src
    assert "setClipRect" in src


def test_action_column_edge_shadow_left_of_action_table():
    """操作列左缘阴影贴缝、透鼠、宽度正确。"""
    from components.table.fixed_action_column_container import (
        ACTION_COLUMN_EDGE_SHADOW_WIDTH_PX,
        FixedActionColumnContainer,
        _ActionColumnEdgeShadow,
    )
    from components.table.points_table_model import PointsTableModel
    from components.table.points_table_view import PointsTableView

    _qapp()
    view = PointsTableView()
    view.is_event_data = False
    view.is_service_data = False
    model = PointsTableModel(view, 9)
    view.attach_model(model)
    container = FixedActionColumnContainer(view)
    container.resize(800, 400)
    container.show()
    _qapp().processEvents()
    container._position_edge_shadow()

    shadow = container._edge_shadow
    assert isinstance(shadow, _ActionColumnEdgeShadow)
    assert shadow.testAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
    assert shadow.isVisible()
    assert shadow.width() == ACTION_COLUMN_EDGE_SHADOW_WIDTH_PX
    action = container._action_table
    assert shadow.x() + shadow.width() == action.x()
    assert shadow.height() == container.height()


def test_action_table_header_keeps_no_side_borders():
    """操作列表头强制无左右边框，避免与主表竖线叠成双线。"""
    from components.table.fixed_action_column_container import FixedActionColumnContainer
    from components.table.points_table_model import PointsTableModel
    from components.table.points_table_view import PointsTableView

    _qapp()
    view = PointsTableView()
    view.is_event_data = False
    view.is_service_data = False
    model = PointsTableModel(view, 9)
    view.attach_model(model)
    container = FixedActionColumnContainer(view)
    ss = container._action_table.styleSheet()
    assert "FixedActionColumnTable" in ss
    assert "border-left: none" in ss
    assert "border-right: none" in ss


def test_sort_header_vdiv_matches_border_subtle_token():
    from components.table.sort_indicator_header_view import SortIndicatorHeaderView
    from utils.design_tokens import color as token_color
    from utils.theme_palette import is_app_dark

    _qapp()
    color = SortIndicatorHeaderView._header_vdiv_color()
    assert color.name().lower() == token_color("border-subtle", dark=is_app_dark()).lower()
