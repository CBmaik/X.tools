"""设备卡片 devKey/devSn 持久化：提取别名、upsert 保留、create key 守卫。"""

from __future__ import annotations

from unittest.mock import patch

from utils.mqtt.edge_sync_device_ops import extract_device_info
from utils.tab_device_service import TabDeviceService


class TestExtractDeviceInfoSnAliases:
    def test_prefers_hardware_sn(self):
        device = {
            "cloud": {"deviceKey": "abc123456789012"},
            "hardware": {"sn": "SN-PRIMARY", "devSn": "SN-ALT"},
            "devSn": "SN-ROOT",
        }
        key, sn, _ = extract_device_info(device)
        assert key == "abc123456789012"
        assert sn == "SN-PRIMARY"

    def test_falls_back_to_hardware_dev_sn(self):
        device = {
            "cloud": {"deviceKey": "abc123456789012"},
            "hardware": {"devSn": "SN-FROM-DEVSN"},
        }
        _key, sn, _ = extract_device_info(device)
        assert sn == "SN-FROM-DEVSN"

    def test_falls_back_to_serial_number_then_root(self):
        device = {
            "cloud": {"deviceKey": "abc123456789012"},
            "hardware": {"serialNumber": "SN-SERIAL"},
        }
        _key, sn, _ = extract_device_info(device)
        assert sn == "SN-SERIAL"

        device2 = {
            "cloud": {"deviceKey": "abc123456789012"},
            "hardware": {},
            "devSn": "SN-ROOT",
        }
        _key, sn, _ = extract_device_info(device2)
        assert sn == "SN-ROOT"


class TestCreateDeviceKeyGuard:
    def test_empty_key_generates_unique_key(self, tmp_path):
        tab = "persist_create_empty_key"
        messagebody = tmp_path / "MessageBody"
        (messagebody / tab).mkdir(parents=True)

        with patch(
            "utils.path_manager.global_path_manager.get_messagebody_path",
            return_value=str(messagebody),
        ), patch(
            "utils.tab_device_service.TabDeviceService.ensure_tab_ready",
            return_value=None,
        ), patch(
            "utils.tab_device_migrator.maybe_migrate_tab",
            return_value=None,
        ):
            from utils.tab_device_store import TabDeviceStore

            TabDeviceStore.drop_tab(tab)
            ok = TabDeviceService.create_device(tab, "device_a.db", "", "SN12345678901234567")
            assert ok is True
            info = TabDeviceService.get_file_info(tab, "device_a.db")
            # (points, events, services, dev_key, dev_sn, opt)
            assert len(info[3]) == 15
            assert info[3].isalnum()
            assert info[4] == "SN12345678901234567"
            TabDeviceStore.drop_tab(tab)

    def test_invalid_chinese_key_rejected(self, tmp_path):
        tab = "persist_create_bad_key"
        messagebody = tmp_path / "MessageBody"
        (messagebody / tab).mkdir(parents=True)

        with patch(
            "utils.path_manager.global_path_manager.get_messagebody_path",
            return_value=str(messagebody),
        ), patch(
            "utils.tab_device_service.TabDeviceService.ensure_tab_ready",
            return_value=None,
        ), patch(
            "utils.tab_device_migrator.maybe_migrate_tab",
            return_value=None,
        ):
            from utils.tab_device_store import TabDeviceStore

            TabDeviceStore.drop_tab(tab)
            ok = TabDeviceService.create_device(tab, "测试.db", "测试", "SN12345678901234567")
            assert ok is False
            assert TabDeviceService.device_exists(tab, "测试.db") is False
            TabDeviceStore.drop_tab(tab)


class TestUpsertPreservesFields:
    def test_empty_sn_and_key_do_not_wipe(self, tmp_path):
        tab = "persist_upsert_keep"
        messagebody = tmp_path / "MessageBody"
        (messagebody / tab).mkdir(parents=True)
        device_key = "kuobsvmzcptex9z"

        with patch(
            "utils.path_manager.global_path_manager.get_messagebody_path",
            return_value=str(messagebody),
        ), patch(
            "utils.tab_device_service.TabDeviceService.ensure_tab_ready",
            return_value=None,
        ), patch(
            "utils.tab_device_migrator.maybe_migrate_tab",
            return_value=None,
        ):
            from utils.tab_device_store import TabDeviceStore

            TabDeviceStore.drop_tab(tab)
            assert TabDeviceService.create_device(
                tab,
                f"edge-sync-{device_key}.db",
                device_key,
                "23478267846326784327",
            )
            assert TabDeviceService.upsert_edge_device(
                tab, device_key, "", None, file_name=f"edge-sync-{device_key}.db"
            )
            info = TabDeviceService.get_file_info(tab, f"edge-sync-{device_key}.db")
            assert info[3] == device_key
            assert info[4] == "23478267846326784327"

            assert TabDeviceService.update_device_info(
                tab,
                f"edge-sync-{device_key}.db",
                f"edge-sync-{device_key}.db",
                "",
                "",
                None,
            )
            info2 = TabDeviceService.get_file_info(tab, f"edge-sync-{device_key}.db")
            assert info2[3] == device_key
            assert info2[4] == "23478267846326784327"
            TabDeviceStore.drop_tab(tab)
