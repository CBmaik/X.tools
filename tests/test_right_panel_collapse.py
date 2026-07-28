"""右侧整体容器收起/展开闭环。"""

from __future__ import annotations

from PyQt6.QtCore import Qt
from PyQt6.QtWidgets import (
    QApplication,
    QHBoxLayout,
    QPushButton,
    QSplitter,
    QWidget,
)

from components.common.icon_button import IconButton
from components.window_controls import WindowControls
from utils.right_panel_collapse_manager import RightPanelCollapseManager
from utils.sidebar_animation_manager import SidebarAnimationManager

_APP = None


def _qapp() -> QApplication:
    global _APP
    _APP = QApplication.instance() or QApplication([])
    return _APP


class _FakeLCM:
    def __init__(self, main_window: QWidget, left_container: QWidget | None = None):
        self.main_window = main_window
        self.left_container = left_container
        self._settings_button_spacers: dict = {}

        self.settings_button_container = QWidget(main_window)
        root = QHBoxLayout(self.settings_button_container)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)

        self.settings_actions_host = QWidget(self.settings_button_container)
        self.settings_actions_layout = QHBoxLayout(self.settings_actions_host)
        self.settings_actions_layout.setContentsMargins(0, 0, 0, 0)
        self.settings_actions_layout.setSpacing(0)
        root.addStretch(1)
        root.addWidget(self.settings_actions_host)

        self.collapsed_chrome_host = QWidget(self.settings_button_container)
        self.collapsed_chrome_layout = QHBoxLayout(self.collapsed_chrome_host)
        self.collapsed_chrome_layout.setContentsMargins(0, 0, 0, 0)
        self.collapsed_chrome_layout.setSpacing(0)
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
        layout = self.settings_actions_layout
        if layout.indexOf(button) >= 0 or button in self._settings_button_spacers:
            self.detach_settings_button(button)
        insert_at = layout.count()
        if before_button is not None:
            spacer_before = self._settings_button_spacers.get(before_button)
            if spacer_before is not None:
                sidx = layout.indexOf(spacer_before)
                if sidx >= 0:
                    insert_at = sidx
            else:
                bidx = layout.indexOf(before_button)
                if bidx >= 0:
                    insert_at = bidx
        spacer = QWidget(self.settings_actions_host)
        spacer.setFixedWidth(5)
        layout.insertWidget(insert_at, spacer)
        layout.insertWidget(insert_at + 1, button)
        self._settings_button_spacers[button] = spacer


class _FakeMSM:
    def __init__(self, lcm: _FakeLCM):
        self.gateway_icon = QPushButton("网关", lcm.settings_actions_host)
        self.subscribe_icon = QPushButton("订阅", lcm.settings_actions_host)
        self.mqtt_status_btn = QPushButton("连接", lcm.settings_actions_host)
        self.settings_btn = QPushButton("配置", lcm.settings_actions_host)
        for btn in (
            self.gateway_icon,
            self.subscribe_icon,
            self.mqtt_status_btn,
            self.settings_btn,
        ):
            lcm.add_settings_button(btn)


class _FakeTabManager:
    def __init__(self, main_window: QWidget):
        self.window_controls = WindowControls(main_window, main_window=main_window)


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
    right.setObjectName("right_container")
    splitter = QSplitter(Qt.Orientation.Horizontal, mw)
    splitter.addWidget(left)
    splitter.addWidget(right)
    splitter.setSizes([360, 570])
    root.addWidget(splitter, 1)

    mw.main_splitter = splitter
    mw.right_container = right
    mw.sidebar = sidebar
    mw.left_container_fixed_width = 360
    mw.left_container_min_width = 360
    mw.sidebar_width = lambda: sidebar.width()
    mw._sync_window_chrome = lambda: None

    lcm = _FakeLCM(mw, left_container=left)
    msm = _FakeMSM(lcm)
    tm = _FakeTabManager(mw)
    mw.left_container_manager = lcm
    mw.mqtt_status_manager = msm
    mw.mqtt_tab_manager = tm
    # WindowControls needs manager on mw for toggle
    mw.right_panel_collapse_manager = RightPanelCollapseManager(mw)
    mw.show()
    lcm.settings_button_container.show()
    lcm.settings_actions_host.show()
    right.show()
    tm.window_controls.show()
    _qapp().processEvents()
    return mw, lcm, msm, tm


def _chrome_order(host: QWidget) -> list[str]:
    layout = host.layout()
    names = []
    for i in range(layout.count()):
        w = layout.itemAt(i).widget()
        if w is None:
            continue
        if isinstance(w, IconButton):
            names.append("panel")
        elif w.toolTip() == "最小化" or (
            hasattr(w, "toolTip") and "最小化" in (w.toolTip() or "")
        ):
            names.append("min")
        elif w.toolTip() == "关闭" or (w.toolTip() or "") == "关闭":
            names.append("close")
        elif isinstance(w, QPushButton) and w.text() == "连接":
            names.append("mqtt")
        else:
            names.append(w.__class__.__name__)
    return names


def test_collapse_hides_right_and_assembles_chrome():
    mw, lcm, msm, tm = _build_harness()
    rpc = mw.right_panel_collapse_manager
    controls = tm.window_controls

    rpc.collapse()

    assert rpc.is_collapsed is True
    assert not mw.right_container.isVisible()
    assert lcm.collapsed_chrome_host.isVisible()
    assert not lcm.settings_actions_host.isVisible()
    assert not controls.isVisible()
    assert not controls.maximize_btn.isVisible()
    assert not msm.gateway_icon.isVisible()
    assert not msm.subscribe_icon.isVisible()
    assert not msm.settings_btn.isVisible()

    order = _chrome_order(lcm.collapsed_chrome_host)
    assert order == ["mqtt", "panel", "min", "close"]
    assert msm.mqtt_status_btn.parentWidget() is lcm.collapsed_chrome_host
    assert controls.sidebar_btn.toolTip() == "展开右侧容器"


def test_expand_restores_roundtrip():
    mw, lcm, msm, tm = _build_harness()
    rpc = mw.right_panel_collapse_manager
    controls = tm.window_controls
    saved = list(mw.main_splitter.sizes())
    saved_win_w = mw.width()

    rpc.collapse()
    rpc.expand()
    _qapp().processEvents()

    assert rpc.is_collapsed is False
    assert mw.right_container.isVisible()
    assert not lcm.collapsed_chrome_host.isVisible()
    assert lcm.settings_actions_host.isVisible()
    assert controls.isVisible()
    assert controls.maximize_btn.isVisible()
    assert msm.gateway_icon.isVisible()
    assert msm.subscribe_icon.isVisible()
    assert msm.settings_btn.isVisible()
    assert msm.mqtt_status_btn.parentWidget() is lcm.settings_actions_host
    assert controls.sidebar_btn.parentWidget() is controls
    assert controls.minimize_btn.parentWidget() is controls
    assert controls.close_btn.parentWidget() is controls
    assert controls.sidebar_btn.toolTip() == "收起右侧容器"
    assert mw.width() == saved_win_w
    assert mw.main_splitter.sizes() == saved


def test_toggle_idempotent_and_double_roundtrip():
    mw, lcm, msm, tm = _build_harness()
    rpc = mw.right_panel_collapse_manager

    rpc.collapse()
    rpc.collapse()
    assert rpc.is_collapsed is True
    assert _chrome_order(lcm.collapsed_chrome_host) == ["mqtt", "panel", "min", "close"]

    rpc.expand()
    rpc.expand()
    assert rpc.is_collapsed is False
    assert msm.mqtt_status_btn.parentWidget() is lcm.settings_actions_host

    rpc.toggle()
    assert rpc.is_collapsed is True
    rpc.toggle()
    assert rpc.is_collapsed is False
    assert tm.window_controls.layout().indexOf(tm.window_controls.sidebar_btn) == 0


def test_window_controls_toggle_uses_right_panel_manager():
    mw, lcm, msm, tm = _build_harness()
    controls = tm.window_controls
    controls.toggle_right_panel()
    assert mw.right_panel_collapse_manager.is_collapsed is True
    controls.toggle_sidebar()
    assert mw.right_panel_collapse_manager.is_collapsed is False


def test_collapse_keeps_only_left_container_width():
    """收起后窗口收窄为侧栏+左栏，左栏不再被拉满整窗。"""
    mw, lcm, msm, tm = _build_harness()
    rpc = mw.right_panel_collapse_manager
    left = lcm.get_left_container()
    assert mw.width() == 1000

    rpc.collapse()
    _qapp().processEvents()

    assert mw.main_splitter.sizes()[0] == 360
    assert mw.main_splitter.sizes()[1] == 0
    assert left.maximumWidth() == 360
    # 70(sidebar) + 360(left)
    assert mw.width() == 430

    rpc.expand()
    _qapp().processEvents()
    assert mw.width() == 1000
    assert left.maximumWidth() >= 1000 or left.maximumWidth() == 16777215
    sizes = mw.main_splitter.sizes()
    assert sizes[1] > 0
    assert abs(sizes[0] - 360) <= 4


def test_sidebar_toggle_extends_window_when_right_collapsed():
    """右侧已收起时：展开侧栏扩展窗口，收起侧栏收缩窗口，左容器宽度不变。"""
    mw, lcm, msm, tm = _build_harness()
    rpc = mw.right_panel_collapse_manager
    left = lcm.get_left_container()
    sidebar = mw.sidebar
    sidebar.parent = mw
    am = SidebarAnimationManager(sidebar)
    from components.common.icon_button import IconButton

    sidebar.menu_btn = IconButton(IconButton.ICON_SIDEBAR, mw)

    rpc.collapse()
    _qapp().processEvents()
    assert mw.width() == 430
    assert left.maximumWidth() == 360

    am.collapse_sidebar()
    _qapp().processEvents()
    assert sidebar.width() == 0
    assert left.maximumWidth() == 360
    assert mw.main_splitter.sizes()[0] == 360
    # 0(sidebar) + 360(left)
    assert mw.width() == 360

    am.expand_sidebar()
    _qapp().processEvents()
    assert sidebar.width() == SidebarAnimationManager.EXPANDED_WIDTH
    assert left.maximumWidth() == 360
    assert mw.main_splitter.sizes()[0] == 360
    # 70 + 360
    assert mw.width() == 430
