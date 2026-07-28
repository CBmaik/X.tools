"""opt=8 A2 后设备卡片测点/事件/服务绝对计数回填。"""

from __future__ import annotations

from unittest.mock import MagicMock, patch


def test_apply_file_path_payload_notifies_absolute_stats():
    from utils.mqtt.edge_sync_file_path_ops import apply_file_path_payload

    payload = {
        "points": [{"key": "p1"}],
        "events": [{"key": "e1"}],
        "services": [{"key": "s1"}],
    }
    file_path = r"C:\MessageBody\tab_x\edge-sync-dk1.db"

    with patch(
        "utils.mqtt.edge_sync_file_path_ops.update_file_with_points"
    ) as upd_p, patch(
        "utils.mqtt.edge_sync_file_path_ops.update_file_with_events"
    ) as upd_e, patch(
        "utils.mqtt.edge_sync_file_path_ops.update_file_with_services"
    ) as upd_s, patch(
        "utils.mqtt.edge_sync_device_index.find_file_by_dev_key",
        return_value=file_path,
    ), patch(
        "utils.tab_device_service.TabDeviceService.get_file_info",
        return_value=(12, 3, 2, "dk1", "sn1", 1),
    ) as get_info, patch(
        "utils.data_change_notifier.global_data_change_notifier.notify_file_stats_absolute"
    ) as notify_abs, patch(
        "utils.mqtt.mqtt_manager.global_mqtt_manager.notify_device_source_changed"
    ) as notify_src:
        apply_file_path_payload(payload, "dk1", "tab_x")

    upd_p.assert_called_once()
    upd_e.assert_called_once()
    upd_s.assert_called_once()
    get_info.assert_called_once_with("tab_x", "edge-sync-dk1.db")
    notify_abs.assert_called_once_with(file_path, 12, 3, 2)
    notify_src.assert_called_once_with("tab_x", file_path, False)


def test_on_file_stats_absolute_sets_counts_not_delta():
    from PyQt6.QtWidgets import QApplication

    app = QApplication.instance() or QApplication([])
    _ = app

    from components.virtual_file_card_list import VirtualFileCardList

    vlist = VirtualFileCardList.__new__(VirtualFileCardList)
    vlist.items = [
        ("网关.db", 32, 0, 4, "gw", "", False, 1),
        ("edge-sync-dk1.db", 0, 0, 0, "dk1", "sn1", False, 1),
    ]
    vlist.item_widgets = {}
    vlist._file_to_index_map = {item[0]: i for i, item in enumerate(vlist.items)}

    dm = MagicMock()
    dm.all_items = list(vlist.items)
    dm.items = list(vlist.items)
    dm.data_mutex = __import__("PyQt6.QtCore", fromlist=["QMutex"]).QMutex()
    vlist.data_manager = dm

    sync_mgr = MagicMock()
    vlist.card_label_sync_manager = sync_mgr

    path = r"C:\MessageBody\t\edge-sync-dk1.db"
    vlist._on_file_stats_absolute(path, 10, 2, 1)
    # 再次绝对回填不应累加
    vlist._on_file_stats_absolute(path, 10, 2, 1)

    assert vlist.items[1][1:4] == (10, 2, 1)
    assert dm.all_items[1][1:4] == (10, 2, 1)
    assert sync_mgr.sync_cache.call_count == 2
    sync_mgr.sync_cache.assert_called_with(path, 10, 2, 1)
