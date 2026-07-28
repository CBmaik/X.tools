"""网关平台地址：手动修改关闭后应持久化，不被自动表单旧值覆盖。"""

from __future__ import annotations

import sys

import pytest
import yaml
from PyQt6.QtWidgets import QApplication

ADDR_A = "https://test-workbench.chintx.com:443"
ADDR_B = "https://uat-workbench.chintx.com:8443"
ADDR_CUSTOM = "https://example.local:9443"


@pytest.fixture(scope="module")
def qapp():
    app = QApplication.instance() or QApplication(sys.argv)
    return app


@pytest.fixture
def gateway_config_dir(tmp_path, monkeypatch):
    config_dir = tmp_path / "config"
    config_dir.mkdir()
    monkeypatch.setattr(
        "utils.path_manager.global_path_manager.get_config_path",
        lambda: str(config_dir),
    )
    from utils.config_manager import global_config_manager

    global_config_manager.invalidate_cache("gateway_config")
    yield config_dir
    global_config_manager.invalidate_cache("gateway_config")


def _seed_gateway_config(config_dir, platform_address: str) -> None:
    path = config_dir / "gateway_config.yaml"
    path.write_text(
        yaml.safe_dump(
            {
                "platform_address": platform_address,
                "connect_tab": "manual",
                "device_key": "dk",
                "product_key": "pk",
                "prod_secret": "ps",
            },
            allow_unicode=True,
        ),
        encoding="utf-8",
    )
    from utils.config_manager import global_config_manager

    global_config_manager.invalidate_cache("gateway_config")


def _read_saved_address(config_dir) -> str:
    from utils.config_manager import global_config_manager

    global_config_manager.invalidate_cache("gateway_config")
    data = global_config_manager.load_config("gateway_config") or {}
    return data.get("platform_address") or ""


def test_manual_edit_persists_on_save(qapp, gateway_config_dir):
    """手动页签改地址后 save_config 应写出新值，不被 auto 表单旧值覆盖。"""
    _seed_gateway_config(gateway_config_dir, ADDR_A)

    from components.gateway_container import GatewayContainer

    dlg = GatewayContainer(None)
    assert dlg.form_widget.get_value("platform_address") == ADDR_A
    # 模拟 auto 仍停留在旧地址、手动改为新地址
    dlg.auto_form_widget.set_value("platform_address", ADDR_A)
    dlg.form_widget.set_value("platform_address", ADDR_B)
    dlg._connect_tab = "manual"
    dlg.save_config()

    assert _read_saved_address(gateway_config_dir) == ADDR_B
    dlg.close()


def test_tab_switch_syncs_then_persists(qapp, gateway_config_dir):
    """手动改为 B 后切到 auto 再保存，仍应为 B。"""
    _seed_gateway_config(gateway_config_dir, ADDR_A)

    from components.gateway_container import GatewayContainer

    dlg = GatewayContainer(None)
    dlg.form_widget.set_value("platform_address", ADDR_B)
    dlg.auto_form_widget.set_value("platform_address", ADDR_A)
    dlg._apply_connect_tab("auto")
    assert dlg.auto_form_widget.get_value("platform_address") == ADDR_B
    dlg.save_config()

    assert _read_saved_address(gateway_config_dir) == ADDR_B
    dlg.close()


def test_combo_get_value_resolves_display_label(qapp):
    """combo 显示环境名时 get_value 应返回真实 URL。"""
    from components.form_widget import FormWidget
    from components.gateway.edge_auto_discover import GATEWAY_PLATFORM_ADDRESS_OPTIONS

    form = FormWidget(None)
    form.add_field(
        field_name="platform_address",
        field_type="combo_box",
        label_text="平台地址",
        editable=True,
        options=GATEWAY_PLATFORM_ADDRESS_OPTIONS,
    )
    label = GATEWAY_PLATFORM_ADDRESS_OPTIONS[ADDR_A]
    combo = form.fields["platform_address"]
    # 直接设为展示名（绕过 currentTextChanged 改写），验证 get_value 映射
    combo.blockSignals(True)
    combo.setCurrentText(label)
    combo.blockSignals(False)
    assert form.get_value("platform_address") == ADDR_A

    form.set_value("platform_address", ADDR_CUSTOM)
    assert form.get_value("platform_address") == ADDR_CUSTOM
