"""page_manager 改名判断单元测试。"""

from __future__ import annotations

from types import SimpleNamespace
from unittest.mock import MagicMock

import pytest
from PyQt6.QtWidgets import QApplication

from page_manager import PageManager


@pytest.fixture(scope="module")
def qapp():
    app = QApplication.instance()
    if app is None:
        app = QApplication([])
    return app


def test_page_manager_uses_mqtt_form_title_for_rename(qapp, monkeypatch):
    """改名判断应基于 mqtt_form.title，而非页面创建时的闭包 title。"""
    captured: dict = {}

    class _FakeTabManager:
        tab_pages = [{"mqtt_page": "mqtt_page_ref", "title": "当前名"}]

        def update_tab_title(self, tab_index, new_name):
            captured["tab_index"] = tab_index
            captured["new_name"] = new_name
            return True

    mqtt_page = "mqtt_page_ref"
    clicked_mock = MagicMock()
    mqtt_form = SimpleNamespace(
        title="当前名",
        config={},
        validate_form=lambda: (True, []),
        get_form_data=lambda: {
            "name": "新名称",
            "server": "s",
            "port": "1883",
            "username": "",
            "password": "p",
            "client_id": "c",
            "topic": "t",
            "sub_topics": "",
            "subscribe_topic_config": [],
            "subscribe_tip_enabled": False,
            "subscribe_tip_type": "tooltip",
            "subscribe_write_map_rows": [],
        },
        get_field_names_map=lambda: {},
        get_save_button=lambda: SimpleNamespace(clicked=clicked_mock),
    )

    mock_update_config = MagicMock(return_value=(True, ""))
    mock_build = MagicMock(return_value={"name": "新名称"})
    mock_load = MagicMock(return_value={"name": "新名称"})
    mock_mqtt_cm = SimpleNamespace(
        build_client_config=mock_build,
        update_config=mock_update_config,
        load_config=mock_load,
    )

    pm = PageManager(tab_manager=_FakeTabManager())
    monkeypatch.setattr(
        pm.page_config_manager,
        "load_mqtt_config",
        lambda title: {},
    )
    monkeypatch.setattr(
        pm,
        "_create_mqtt_page",
        lambda title, config: (mqtt_page, mqtt_form, None, None),
    )
    monkeypatch.setitem(
        __import__("sys").modules,
        "utils.mqtt.mqtt_config_manager",
        SimpleNamespace(global_mqtt_config_manager=mock_mqtt_cm),
    )
    monkeypatch.setitem(
        __import__("sys").modules,
        "utils.mqtt",
        SimpleNamespace(global_mqtt_manager=MagicMock()),
    )
    monkeypatch.setitem(
        __import__("sys").modules,
        "utils.mqtt.subscribe_write_map_utils",
        SimpleNamespace(
            normalize_subscribe_write_map_rows=lambda fd: fd.get(
                "subscribe_write_map_rows", []
            )
        ),
    )

    pm.create_mqtt_page("创建时标题")

    assert clicked_mock.connect.call_count == 1
    on_save = clicked_mock.connect.call_args[0][0]
    on_save()

    assert captured == {"tab_index": 0, "new_name": "新名称"}
    assert mqtt_form.title == "新名称"
    mock_update_config.assert_called_once()
    assert mock_update_config.call_args[0][0] == "新名称"
