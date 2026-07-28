"""表头复选框：挂 viewport + 横滚同步。"""

from __future__ import annotations

import sys

from PyQt6.QtCore import Qt
from PyQt6.QtWidgets import QApplication, QCheckBox


_APP = None


def _qapp() -> QApplication:
    global _APP
    _APP = QApplication.instance() or QApplication(sys.argv)
    return _APP


def test_header_checkbox_tracks_horizontal_scroll():
    from components.table.points_table_events import PointsTableEvents
    from components.table.points_table_model import PointsTableModel
    from components.table.points_table_view import PointsTableView
    from components.table.sort_indicator_header_view import ensure_sort_indicator_header

    _qapp()
    view = PointsTableView()
    view.is_event_data = False
    view.is_service_data = False
    model = PointsTableModel(view, 9)
    view.attach_model(model)
    ensure_sort_indicator_header(view)

    # 模拟 Core 上的定位 API
    from components.table.points_table_core import PointsTableCore

    view._update_header_checkbox_position = (  # type: ignore[attr-defined]
        PointsTableCore._update_header_checkbox_position.__get__(view, type(view))
    )
    view._connect_header_checkbox_scroll_signals = (  # type: ignore[attr-defined]
        PointsTableCore._connect_header_checkbox_scroll_signals.__get__(view, type(view))
    )

    header = view.horizontalHeader()
    for col in range(9):
        header.setSectionResizeMode(col, header.ResizeMode.Fixed)
        header.resizeSection(col, 120 if col > 1 else (36 if col == 0 else 48))

    view.resize(360, 260)
    view.show()
    _qapp().processEvents()

    events = PointsTableEvents(view)
    events._add_header_checkbox()
    _qapp().processEvents()
    view._update_header_checkbox_position()

    host = view._header_checkbox_widget
    assert host is not None
    assert host.parent() is header.viewport()
    assert isinstance(view.header_checkbox, QCheckBox)
    assert host.isVisible()
    x0 = host.x()
    assert abs(x0 - header.sectionViewportPosition(0)) <= 1

    # 滚到右侧：复选框列应移出或左移
    sb = view.horizontalScrollBar()
    assert sb.maximum() > 0
    sb.setValue(sb.maximum())
    _qapp().processEvents()
    view._update_header_checkbox_position()
    assert host.x() < x0 or not host.isVisible()
