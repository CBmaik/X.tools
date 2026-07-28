"""opt=8 A1/A2 与分帧追加相关单测。"""

from __future__ import annotations

from unittest.mock import MagicMock, patch


def test_opt8_job_generation_cancels_old():
    from utils.mqtt.opt8_bulk_sync import (
        begin_opt8_job,
        end_opt8_job,
        is_opt8_job_current,
        is_opt8_bulk_sync_active,
    )

    tab = "_opt8_test_tab_"
    j1 = begin_opt8_job(tab)
    assert is_opt8_job_current(tab, j1)
    assert is_opt8_bulk_sync_active(tab)
    j2 = begin_opt8_job(tab)
    assert j2 != j1
    assert not is_opt8_job_current(tab, j1)
    assert is_opt8_job_current(tab, j2)
    end_opt8_job(tab, j2)
    assert not is_opt8_bulk_sync_active(tab)
    # job_id 仍保留，便于迟到的信号校验
    assert is_opt8_job_current(tab, j2)


def test_process_a1_does_not_call_filepath():
    from utils.mqtt.edge_sync_list_ops import process_edge_sync_list_response

    handler = MagicMock()
    handler.devices_created = MagicMock()
    handler.devices_created.emit = MagicMock()
    handler.file_list_updated = MagicMock()
    handler.file_list_updated.emit = MagicMock()

    devices = [
        {
            "cloud": {
                "deviceKey": f"dk{i}",
                "filePath": f"http://example.com/model{i}.json",
            },
            "hardware": {"sn": f"sn{i}"},
        }
        for i in range(3)
    ]
    payload = {"devices": devices}

    with patch(
        "utils.mqtt.edge_sync_list_ops._process_single_edge_sync_device_a1",
        side_effect=lambda device, index, client_id: (
            True,
            True,
            (f"edge-sync-dk{index}.db", 0, 0, 0, f"dk{index}", f"sn{index}", False, 1),
            (device["cloud"]["filePath"], device["cloud"]["deviceKey"]),
        ),
    ), patch(
        "utils.mqtt.edge_sync_list_ops.fetch_and_process_file_path"
    ) as fetch_mock, patch(
        "utils.mqtt.edge_sync_list_ops.run_async"
    ) as run_async_mock, patch(
        "utils.mqtt.edge_sync_list_ops._validate_device_count",
        return_value=True,
    ), patch(
        "utils.config_manager.global_config_manager.load_config",
        return_value={"sync_cloud": True},
    ), patch(
        "utils.mqtt.edge_sync_list_ops.opt8_device_create_interval_ms",
        return_value=0,
    ), patch(
        "utils.mqtt.edge_sync_list_ops.opt8_create_batch_size",
        return_value=2,
    ), patch(
        "utils.tab_device_service.TabDeviceService.list_devices_for_tab",
        return_value=[],
    ):
        process_edge_sync_list_response(handler, payload, "tab_x")

    fetch_mock.assert_not_called()
    assert run_async_mock.called
    # A2 以 run_async(_run_opt8_a2_models, ...) 调度
    args = run_async_mock.call_args[0]
    assert args[0].__name__ == "_run_opt8_a2_models"
    assert handler.devices_created.emit.call_count >= 1


def test_append_items_chunked_dedupes_and_emits():
    from PyQt6.QtWidgets import QApplication

    app = QApplication.instance() or QApplication([])
    from components.data_manager import DataManager

    dm = DataManager(tab_title="t1")
    received = []
    dm.items_appended.connect(lambda items: received.extend(items))

    batch = [
        ("a.db", 0, 0, 0, "k1", "s1", False, 1),
        ("b.db", 0, 0, 0, "k2", "s2", False, 1),
        ("a.db", 0, 0, 0, "k1", "s1", False, 1),
    ]
    with patch(
        "utils.runtime_tuning.opt8_ui_append_per_frame",
        return_value=8,
    ):
        dm.append_items_chunked(batch)
        for _ in range(5):
            app.processEvents()

    names = [x[0] for x in dm.all_items]
    assert names.count("a.db") == 1
    assert "b.db" in names
    assert len(received) >= 1


def test_append_after_load_does_not_double_items():
    """复现 items/all_items 共享引用时，分帧追加把 1+7 变成 15 的问题。"""
    from PyQt6.QtWidgets import QApplication

    app = QApplication.instance() or QApplication([])
    from components.data_manager import DataManager

    dm = DataManager(tab_title="t_dup")
    dm._current_request_id = "rid"
    dm.current_update_tab = "t_dup"

    gateway = ("网关.db", 0, 0, 0, "gwkey", "", False, 1)
    with patch.object(dm, "_resolve_active_mqtt_tab_title", return_value="t_dup"), patch.object(
        dm, "_sync_displayed_tab_title"
    ), patch.object(dm, "_cleanup_completed_workers"):
        dm.on_load_complete([gateway], "t_dup", "rid")

    # 旧 bug：on_load_complete 曾令 items is all_items；此处强制共享以覆盖防护路径
    dm.items = dm.all_items
    assert dm.items is dm.all_items

    batch = [
        (f"edge-sync-dk{i}.db", 0, 0, 0, f"dk{i}", f"sn{i}", False, 1)
        for i in range(7)
    ]
    with patch(
        "utils.runtime_tuning.opt8_ui_append_per_frame",
        return_value=16,
    ):
        dm.append_items_chunked(batch)
        for _ in range(5):
            app.processEvents()

    names = [x[0] for x in dm.all_items]
    assert len(dm.all_items) == 8
    assert len(dm.items) == 8
    assert names.count("网关.db") == 1
    for i in range(7):
        assert names.count(f"edge-sync-dk{i}.db") == 1
