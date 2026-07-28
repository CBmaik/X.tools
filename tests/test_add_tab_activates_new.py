"""点击「+」新建页签后应切换到新页签，并在需引导时打开网关弹窗。"""

from __future__ import annotations

from unittest.mock import MagicMock

from utils.mqtt_tab_manager import MqttTabManager


def _make_mgr():
    mgr = MqttTabManager.__new__(MqttTabManager)
    mgr.__dict__.update(
        {
            "tabs": [object(), object()],
            "tab_pages": [{"title": "玉衡"}, {"title": "天枢"}],
            "active_tab_index": 0,
            "tooltip": None,
            "main_window": MagicMock(),
            "tab_state_manager": MagicMock(),
            "tab_ui_manager": MagicMock(),
            "_gateway_setup_auto_prompted": False,
        }
    )
    mgr.main_window.mqtt_status_manager = MagicMock()
    mgr.tab_state_manager._restoring = False
    mgr.tab_ui_manager.max_tabs = 20
    mgr.tab_ui_manager.is_tab_title_exists.return_value = False
    return mgr


def _wire_add_success(mgr):
    switched = []

    def _add_new_tab(title, *, is_mqtt=None):
        mgr.tabs.append(object())
        mgr.tab_pages.append({"title": title})
        return True

    def _on_tab_clicked(idx):
        switched.append(idx)
        mgr.active_tab_index = idx

    mgr.add_new_tab = _add_new_tab
    mgr.on_tab_clicked = _on_tab_clicked
    return switched


def test_on_add_tab_clicked_switches_to_new_tab(monkeypatch):
    mgr = _make_mgr()
    switched = _wire_add_success(mgr)
    monkeypatch.setattr(
        MqttTabManager, "_tab_needs_gateway_setup", classmethod(lambda cls, title, page=None: False)
    )
    monkeypatch.setattr("random.choice", lambda names: names[0])

    mgr.on_add_tab_clicked()

    assert switched == [2]


def test_tab_needs_gateway_setup_when_empty_tab(monkeypatch):
    """无设备且 MQTT 不全 → 需要引导。"""
    monkeypatch.setattr(
        "utils.tab_device_service.TabDeviceService.list_devices",
        lambda title: [],
    )
    monkeypatch.setattr(
        MqttTabManager,
        "_mqtt_config_incomplete",
        staticmethod(lambda title, page_data=None: True),
    )
    assert MqttTabManager._tab_needs_gateway_setup("灵泽") is True


def test_tab_needs_gateway_setup_false_when_has_devices_even_if_mqtt_incomplete(monkeypatch):
    """已有设备则不算「无任何数据」，不自动弹窗。"""
    monkeypatch.setattr(
        "utils.tab_device_service.TabDeviceService.list_devices",
        lambda title: [("设备A", 1, 0, 0, "k", "s", False, {})],
    )
    monkeypatch.setattr(
        MqttTabManager,
        "_mqtt_config_incomplete",
        staticmethod(lambda title, page_data=None: True),
    )
    assert MqttTabManager._tab_needs_gateway_setup("灵泽") is False


def test_tab_needs_gateway_setup_false_when_no_devices_but_mqtt_ready(monkeypatch):
    monkeypatch.setattr(
        "utils.tab_device_service.TabDeviceService.list_devices",
        lambda title: [],
    )
    monkeypatch.setattr(
        "utils.tab_config_store.load_tab_config",
        lambda title: {
            "name": "灵泽",
            "server": "mqtt.example.com",
            "port": "1883",
            "password": "secret",
            "topic": "t/1",
        },
    )
    assert MqttTabManager._tab_needs_gateway_setup("灵泽") is False


def test_mqtt_incomplete_prefers_disk_over_empty_form(monkeypatch):
    """表单尚未回填时，不得用空表单覆盖落盘完整配置。"""
    monkeypatch.setattr(
        "utils.tab_config_store.load_tab_config",
        lambda title: {
            "name": "冰魄",
            "server": "mqtt.example.com",
            "port": "1883",
            "password": "secret",
            "topic": "t/1",
        },
    )
    form = MagicMock()
    form.get_form_data.return_value = {
        "name": "冰魄",
        "server": "",
        "port": "",
        "password": "",
        "topic": "",
    }
    page = {"title": "冰魄", "mqtt_form": form}
    assert MqttTabManager._mqtt_config_incomplete("冰魄", page) is False


def test_tab_needs_gateway_setup_false_when_ready(monkeypatch):
    monkeypatch.setattr(
        "utils.tab_device_service.TabDeviceService.list_devices",
        lambda title: [("设备A", 1, 0, 0, "k", "s", False, {})],
    )
    monkeypatch.setattr(
        "utils.tab_config_store.load_tab_config",
        lambda title: {
            "name": "灵泽",
            "server": "mqtt.example.com",
            "port": "1883",
            "password": "secret",
            "topic": "t/1",
        },
    )
    assert MqttTabManager._tab_needs_gateway_setup("灵泽") is False


def test_on_add_tab_clicked_opens_gateway_when_needs_setup(monkeypatch):
    mgr = _make_mgr()
    switched = _wire_add_success(mgr)
    opened = []
    mgr.main_window.mqtt_status_manager.toggle_gateway_container = lambda: opened.append(True)

    monkeypatch.setattr(
        MqttTabManager, "_tab_needs_gateway_setup", classmethod(lambda cls, title, page=None: True)
    )
    monkeypatch.setattr(
        "utils.mqtt_tab_manager.QTimer.singleShot",
        lambda _ms, cb: cb(),
    )
    monkeypatch.setattr("random.choice", lambda names: names[0])

    mgr.on_add_tab_clicked()

    assert switched == [2]
    assert opened == [True]


def test_on_add_tab_clicked_skips_gateway_when_ready(monkeypatch):
    mgr = _make_mgr()
    switched = _wire_add_success(mgr)
    opened = []
    mgr.main_window.mqtt_status_manager.toggle_gateway_container = lambda: opened.append(True)

    monkeypatch.setattr(
        MqttTabManager, "_tab_needs_gateway_setup", classmethod(lambda cls, title, page=None: False)
    )
    monkeypatch.setattr(
        "utils.mqtt_tab_manager.QTimer.singleShot",
        lambda _ms, cb: cb(),
    )
    monkeypatch.setattr("random.choice", lambda names: names[0])

    mgr.on_add_tab_clicked()

    assert switched == [2]
    assert opened == []


def test_startup_maybe_prompt_opens_when_active_tab_needs_setup(monkeypatch):
    """初始化后活动页签完全无数据时应弹网关注册。"""
    mgr = _make_mgr()
    mgr.tab_pages = [{"title": "冰魄"}]
    mgr.active_tab_index = 0
    opened = []
    mgr._open_gateway_dialog = lambda: opened.append(True)
    monkeypatch.setattr(
        MqttTabManager, "_tab_needs_gateway_setup", classmethod(lambda cls, title, page=None: True)
    )
    monkeypatch.setattr(
        "utils.mqtt_tab_manager.QTimer.singleShot",
        lambda _ms, cb: cb(),
    )

    mgr.maybe_prompt_gateway_setup(delay_ms=0)

    assert opened == [True]
    assert mgr.tab_pages[0]["_gateway_setup_prompted"] is True


def test_startup_maybe_prompt_once_per_tab(monkeypatch):
    mgr = _make_mgr()
    mgr.tab_pages = [{"title": "冰魄"}]
    mgr.active_tab_index = 0
    opened = []
    mgr._open_gateway_dialog = lambda: opened.append(True)
    monkeypatch.setattr(
        MqttTabManager, "_tab_needs_gateway_setup", classmethod(lambda cls, title, page=None: True)
    )
    monkeypatch.setattr(
        "utils.mqtt_tab_manager.QTimer.singleShot",
        lambda _ms, cb: cb(),
    )

    mgr.maybe_prompt_gateway_setup(delay_ms=0)
    mgr.maybe_prompt_gateway_setup(delay_ms=0)

    assert opened == [True]


def test_startup_maybe_prompt_skips_when_ready(monkeypatch):
    mgr = _make_mgr()
    mgr.tab_pages = [{"title": "冰魄"}]
    mgr.active_tab_index = 0
    opened = []
    mgr._open_gateway_dialog = lambda: opened.append(True)
    monkeypatch.setattr(
        MqttTabManager, "_tab_needs_gateway_setup", classmethod(lambda cls, title, page=None: False)
    )
    monkeypatch.setattr(
        "utils.mqtt_tab_manager.QTimer.singleShot",
        lambda _ms, cb: cb(),
    )

    mgr.maybe_prompt_gateway_setup(delay_ms=0)

    assert opened == []
    assert mgr.tab_pages[0]["_gateway_setup_prompted"] is True
