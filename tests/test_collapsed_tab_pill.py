"""收起态顶栏当前页签胶囊：显隐、刷新、切换菜单。"""

from __future__ import annotations

from PyQt6.QtCore import Qt, pyqtSignal
from PyQt6.QtWidgets import (
    QApplication,
    QHBoxLayout,
    QPushButton,
    QSplitter,
    QWidget,
)

from components.window_controls import WindowControls
from utils.left_container.container_manager import LeftContainerManager
from utils.right_panel_collapse_manager import RightPanelCollapseManager

_APP = None


def _qapp() -> QApplication:
    global _APP
    _APP = QApplication.instance() or QApplication([])
    return _APP


class _FakeTabManager(QWidget):
    tab_changed = pyqtSignal(str)

    def __init__(self):
        super().__init__()
        self.active_tab_index = 0
        self.tab_pages = [
            {"title": "天玑测试活动时间和环境211212"},
            {"title": "玉衡"},
        ]
        self.window_controls = None
        self._clicked = []

    def on_tab_clicked(self, index: int) -> None:
        if 0 <= index < len(self.tab_pages):
            self.active_tab_index = index
            self._clicked.append(index)
            self.tab_changed.emit(self.tab_pages[index]["title"])


class _FakeLCM:
    def __init__(self, main_window: QWidget, left_container: QWidget, tab_manager):
        self.main_window = main_window
        self.left_container = left_container
        self.tab_manager = tab_manager
        self._settings_button_spacers: dict = {}

        self.settings_button_container = QWidget(main_window)
        root = QHBoxLayout(self.settings_button_container)
        root.setContentsMargins(0, 0, 0, 0)

        self.settings_actions_host = QWidget(self.settings_button_container)
        self.settings_actions_layout = QHBoxLayout(self.settings_actions_host)
        root.addStretch(1)

        # 使用真实 pill 初始化逻辑
        self.current_tab_pill = None
        LeftContainerManager._init_current_tab_pill(self, root)

        root.addStretch(1)
        root.addWidget(self.settings_actions_host)

        self.collapsed_chrome_host = QWidget(self.settings_button_container)
        self.collapsed_chrome_layout = QHBoxLayout(self.collapsed_chrome_host)
        root.addWidget(self.collapsed_chrome_host)
        self.collapsed_chrome_host.hide()

    def get_left_container(self):
        return self.left_container

    def add_settings_button(self, button):
        spacer = QWidget(self.settings_actions_host)
        spacer.setFixedWidth(5)
        self.settings_actions_layout.addWidget(spacer)
        self.settings_actions_layout.addWidget(button)
        self._settings_button_spacers[button] = spacer

    def detach_settings_button(self, button) -> None:
        layout = self.settings_actions_layout
        spacer = self._settings_button_spacers.pop(button, None)
        idx = layout.indexOf(button)
        if idx >= 0:
            layout.takeAt(idx)
        if spacer is not None:
            sidx = layout.indexOf(spacer)
            if sidx >= 0:
                layout.takeAt(sidx)
            spacer.setParent(None)
            spacer.deleteLater()

    def attach_settings_button_before(self, button, before_button) -> None:
        LeftContainerManager.attach_settings_button_before(
            self, button, before_button
        )

    set_collapsed_tab_pill_visible = LeftContainerManager.set_collapsed_tab_pill_visible
    refresh_current_tab_pill = LeftContainerManager.refresh_current_tab_pill
    show_current_tab_menu = LeftContainerManager.show_current_tab_menu
    _tab_pill_slot_width = LeftContainerManager._tab_pill_slot_width


class _FakeMSM:
    def __init__(self, lcm: _FakeLCM):
        self.gateway_icon = QPushButton("网关")
        self.subscribe_icon = QPushButton("订阅")
        self.mqtt_status_btn = QPushButton("连接")
        self.settings_btn = QPushButton("配置")
        for btn in (
            self.gateway_icon,
            self.subscribe_icon,
            self.mqtt_status_btn,
            self.settings_btn,
        ):
            lcm.add_settings_button(btn)


def _build_harness():
    _qapp()
    mw = QWidget()
    mw.resize(1000, 600)
    root = QHBoxLayout(mw)
    root.setContentsMargins(0, 0, 0, 0)
    root.setSpacing(0)

    sidebar = QWidget(mw)
    sidebar.setFixedWidth(70)
    root.addWidget(sidebar)

    left = QWidget(mw)
    right = QWidget(mw)
    splitter = QSplitter(Qt.Orientation.Horizontal, mw)
    splitter.addWidget(left)
    splitter.addWidget(right)
    splitter.setSizes([360, 570])
    root.addWidget(splitter, 1)

    tm = _FakeTabManager()
    tm.window_controls = WindowControls(mw, main_window=mw)

    mw.main_splitter = splitter
    mw.right_container = right
    mw.sidebar = sidebar
    mw.left_container_fixed_width = 360
    mw.left_container_min_width = 360
    mw.sidebar_width = lambda: sidebar.width()
    mw._sync_window_chrome = lambda: None
    mw.mqtt_tab_manager = tm

    lcm = _FakeLCM(mw, left, tm)
    msm = _FakeMSM(lcm)
    mw.left_container_manager = lcm
    mw.mqtt_status_manager = msm
    mw.right_panel_collapse_manager = RightPanelCollapseManager(mw)

    mw.show()
    lcm.settings_button_container.show()
    lcm.settings_actions_host.show()
    right.show()
    tm.window_controls.show()
    _qapp().processEvents()
    return mw, lcm, msm, tm


def test_pill_hidden_by_default_and_shown_on_collapse():
    mw, lcm, msm, tm = _build_harness()
    assert lcm.current_tab_pill is not None
    assert not lcm.current_tab_pill.isVisible()

    mw.right_panel_collapse_manager.collapse()
    _qapp().processEvents()

    assert lcm.current_tab_pill.isVisible()
    assert "天玑" in lcm._tab_pill_title.text() or "天玑" in lcm._tab_pill_full_title
    assert lcm._tab_pill_full_title == "天玑测试活动时间和环境211212"


def test_pill_hidden_after_expand():
    mw, lcm, msm, tm = _build_harness()
    rpc = mw.right_panel_collapse_manager
    rpc.collapse()
    rpc.expand()
    _qapp().processEvents()
    assert not lcm.current_tab_pill.isVisible()


def test_tab_changed_refreshes_visible_pill():
    mw, lcm, msm, tm = _build_harness()
    mw.right_panel_collapse_manager.collapse()
    _qapp().processEvents()

    tm.on_tab_clicked(1)
    LeftContainerManager._on_tab_changed_refresh_pill(lcm, "玉衡")
    assert lcm._tab_pill_full_title == "玉衡"


def test_menu_lists_all_tabs_and_switches():
    mw, lcm, msm, tm = _build_harness()
    mw.right_panel_collapse_manager.collapse()
    _qapp().processEvents()

    from components.collapsed_tab_switch_menu import build_collapsed_tab_switch_menu
    from utils.mqtt import MqttConnectionStatus

    pages = tm.tab_pages
    assert len(pages) == 2
    tm.on_tab_clicked(1)
    assert tm.active_tab_index == 1
    assert tm._clicked == [1]

    switched = []

    def _switch(i):
        switched.append(i)

    menu = build_collapsed_tab_switch_menu(
        lcm.current_tab_pill,
        pages=pages,
        active_index=1,
        on_switch=_switch,
        get_status=lambda _t: MqttConnectionStatus.CONNECTED,
    )
    assert len(menu.menu_items) == 2
    # 无页签长标题悬停提示
    assert lcm.current_tab_pill.toolTip() == ""


def test_pill_respects_chrome_slot_and_elides_long_title():
    """窄顶栏时胶囊宽度不超过可用槽位，长标题省略且不挤占窗控。"""
    mw, lcm, msm, tm = _build_harness()
    mw.right_panel_collapse_manager.collapse()
    lcm.settings_button_container.setFixedWidth(280)
    _qapp().processEvents()
    lcm.refresh_current_tab_pill()
    _qapp().processEvents()

    pill = lcm.current_tab_pill
    chrome = lcm.collapsed_chrome_host
    slot = lcm._tab_pill_slot_width()
    assert pill.isVisible()
    assert chrome.isVisible()
    assert pill.width() <= slot
    assert pill.width() <= lcm._TAB_PILL_MAX_W
    # 长标题应被省略（省略号或短于全文）
    shown = lcm._tab_pill_title.text()
    full = lcm._tab_pill_full_title
    assert shown != full or "…" in shown or "..." in shown
    assert pill.width() + chrome.sizeHint().width() <= (
        lcm.settings_button_container.width()
    )


def test_pill_mqtt_dot_uses_global_manager_status():
    """收起态页签圆点应读取 utils.mqtt.global_mqtt_manager 的真实状态。"""
    from unittest.mock import patch

    from utils.mqtt import MqttConnectionStatus
    from utils.mqtt_status_colors import mqtt_status_color

    mw, lcm, msm, tm = _build_harness()
    mw.right_panel_collapse_manager.collapse()
    _qapp().processEvents()

    with patch(
        "utils.mqtt.global_mqtt_manager.get_status",
        return_value=MqttConnectionStatus.CONNECTED,
    ):
        lcm.refresh_current_tab_pill()

    expected = mqtt_status_color(MqttConnectionStatus.CONNECTED).lower()
    style = lcm._tab_pill_dot.styleSheet().lower()
    assert expected in style
    assert "已连接" in lcm._tab_pill_dot.toolTip()
