"""状态栏轻量日志显隐。"""
from __future__ import annotations

import sys
from unittest.mock import MagicMock, patch

from PyQt6.QtWidgets import QApplication, QPushButton, QSplitter, QVBoxLayout, QWidget
from PyQt6.QtCore import Qt

_APP = None


def _qapp() -> QApplication:
    global _APP
    _APP = QApplication.instance() or QApplication(sys.argv)
    return _APP


def test_sync_log_toggle_ui_states():
    _qapp()
    from utils.log.log_panel_visibility import (
        TEXT_OFF,
        TEXT_ON,
        TOOLTIP_OFF,
        TOOLTIP_ON,
        sync_log_toggle_ui,
    )

    btn = QPushButton()
    sync_log_toggle_ui(btn, visible=False, ready=False)
    assert btn.text() == TEXT_OFF
    assert btn.toolTip() == TOOLTIP_OFF
    assert btn.property("logVisible") is False
    assert not btn.isEnabled()

    sync_log_toggle_ui(btn, visible=True, ready=True)
    assert btn.text() == TEXT_ON
    assert btn.toolTip() == TOOLTIP_ON
    assert btn.property("logVisible") is True
    assert btn.isEnabled()

    btn.deleteLater()


def test_attach_set_log_visible_toggles_flag_and_splitter():
    _qapp()
    from utils.log.log_panel_visibility import (
        TEXT_OFF,
        TEXT_ON,
        attach_log_panel_visibility,
    )

    host = QWidget()
    layout = QVBoxLayout(host)
    splitter = QSplitter(Qt.Orientation.Vertical, host)
    top = QWidget()
    log = QWidget()
    splitter.addWidget(top)
    splitter.addWidget(log)
    layout.addWidget(splitter)
    toggle = QPushButton("日志", host)

    page_data = {
        "title": "tab-ut",
        "is_log_container_visible": False,
    }

    with (
        patch("utils.mqtt.mqtt_message_handler.global_tab_logs_manager") as logs_mgr,
        patch("utils.log.log_memory_guard.register_log_page"),
        patch("utils.log.log_memory_guard.release_tab_log_ui_memory"),
        patch("utils.log.log_memory_guard.unregister_log_page"),
        patch("utils.log.log_refresh_coordinator.on_log_container_shown"),
        patch("utils.log.log_refresh_coordinator.on_log_container_hidden"),
    ):
        set_visible = attach_log_panel_visibility(
            page_data=page_data,
            log_container=log,
            main_splitter=splitter,
            log_toggle=toggle,
            display_manager=MagicMock(),
        )
        assert toggle.isEnabled()
        assert toggle.text() == TEXT_OFF

        set_visible(True)
        assert page_data["is_log_container_visible"] is True
        assert not log.isHidden()
        assert toggle.text() == TEXT_ON
        assert splitter.sizes()[1] > 0
        logs_mgr.enable_logging.assert_called_with("tab-ut")

        set_visible(False)
        assert page_data["is_log_container_visible"] is False
        assert log.isHidden()
        assert toggle.text() == TEXT_OFF
        assert splitter.sizes()[1] == 0
        logs_mgr.disable_logging.assert_called_with("tab-ut")

        # programmatic hide 走同一路径
        set_visible(True)
        log.hide()
        assert page_data["is_log_container_visible"] is False
        assert toggle.text() == TEXT_OFF

    host.close()
    host.deleteLater()


def test_status_bar_centers_log_toggle():
    _qapp()
    from utils.tab_page_creator import TabPageCreator

    host = QWidget()
    creator = TabPageCreator()
    status_bar, widgets = creator._create_status_bar(host)
    toggle = widgets["log_toggle"]
    assert toggle.objectName() == "MqttLogToggle"
    assert not toggle.isEnabled()

    layout = status_bar.layout()
    toggle_idx = None
    for i in range(layout.count()):
        item = layout.itemAt(i)
        if item is not None and item.widget() is toggle:
            toggle_idx = i
            break
    assert toggle_idx is not None
    # 两侧应有 stretch，保证水平居中
    assert layout.itemAt(toggle_idx - 1).spacerItem() is not None
    assert layout.itemAt(toggle_idx + 1).spacerItem() is not None

    host.close()
    host.deleteLater()
