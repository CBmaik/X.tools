"""收起态页签切换菜单：窗口内定位、MQTT 状态行。"""

from __future__ import annotations

import sys

from PyQt6.QtCore import QPoint
from PyQt6.QtWidgets import QApplication, QWidget

from components.collapsed_tab_switch_menu import (
    TabSwitchMenuRow,
    build_collapsed_tab_switch_menu,
    clamp_menu_global_pos,
)
from components.common_menu import CommonMenu
from utils.mqtt import MqttConnectionStatus


_APP = None


def _qapp() -> QApplication:
    global _APP
    _APP = QApplication.instance() or QApplication(sys.argv)
    return _APP


def test_clamp_menu_stays_inside_window():
    _qapp()
    win = QWidget()
    win.setGeometry(100, 100, 400, 300)
    win.show()
    _qapp().processEvents()

    menu = CommonMenu(win)
    menu.setMinimumWidth(220)
    menu.setMaximumWidth(220)
    # 故意放在窗口右侧外
    raw = win.mapToGlobal(QPoint(win.width() + 50, 10))
    clamped = clamp_menu_global_pos(menu, raw, clamp_widget=win)
    right = win.mapToGlobal(QPoint(win.width(), 0)).x()
    assert clamped.x() + 220 <= right + 1
    assert clamped.x() >= win.mapToGlobal(QPoint(0, 0)).x()
    win.close()


def test_menu_rows_include_mqtt_status_dot():
    _qapp()
    host = QWidget()
    pages = [{"title": "玉衡"}, {"title": "天枢"}]
    menu = build_collapsed_tab_switch_menu(
        host,
        pages=pages,
        active_index=0,
        on_switch=lambda _i: None,
        get_status=lambda t: (
            MqttConnectionStatus.CONNECTED
            if t == "玉衡"
            else MqttConnectionStatus.DISCONNECTED
        ),
    )
    rows = menu.findChildren(TabSwitchMenuRow)
    assert len(rows) == 2
    assert all(isinstance(r, TabSwitchMenuRow) for r in rows)
    assert "background-color" in rows[0]._dot.styleSheet().lower()
    host.close()
