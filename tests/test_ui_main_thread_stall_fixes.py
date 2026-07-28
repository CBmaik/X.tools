"""主线程阻塞修复相关单测：fast exists、软忙碌、尾部追加。"""

from __future__ import annotations

from unittest.mock import MagicMock, patch


def test_device_exists_fast_skips_ensure_tab_ready():
    from utils.tab_device_service import TabDeviceService

    with patch.object(TabDeviceService, "resolve_context", return_value=("tab_a", "dev.db")):
        with patch.object(TabDeviceService, "ensure_tab_ready") as ensure:
            store = MagicMock()
            store.tab_db_exists.return_value = True
            conn = MagicMock()
            store.connection.return_value.__enter__.return_value = conn
            store.connection.return_value.__exit__.return_value = False
            with patch.object(TabDeviceService, "_store", return_value=store):
                with patch.object(TabDeviceService, "_get_device_row", return_value={"id": 1}):
                    assert TabDeviceService.device_exists_fast("MessageBody/tab_a/dev.db") is True
            ensure.assert_not_called()


def test_device_path_exists_uses_fast_path():
    from utils import tab_device_listing

    with patch.object(
        tab_device_listing.TabDeviceService,
        "device_exists_fast",
        return_value=True,
    ) as fast:
        with patch.object(
            tab_device_listing.TabDeviceService,
            "device_exists_at_path",
        ) as slow:
            assert tab_device_listing.device_path_exists("a/b.db") is True
            fast.assert_called_once()
            slow.assert_not_called()


def test_import_export_set_busy_does_not_disable_main_window():
    from utils.left_container.import_export_manager import ImportExportManager

    mw = MagicMock()
    cm = MagicMock()
    cm.file_list_container = MagicMock()
    cm.file_card_list = MagicMock()
    mgr = ImportExportManager(cm, mw, MagicMock())
    with patch.object(mgr, "_set_list_overlay"):
        mgr._set_busy(True)
    mw.setEnabled.assert_not_called()
    cm.file_list_container.set_import_export_busy.assert_called_with(True)
    with patch.object(mgr, "_set_list_overlay"):
        mgr._set_busy(False)
    cm.file_list_container.set_import_export_busy.assert_called_with(False)


def test_data_manager_prefers_tail_append_without_incremental_flag():
    from components.data_manager import DataManager

    dm = DataManager.__new__(DataManager)
    dm._data_mutex = __import__("PyQt6.QtCore", fromlist=["QMutex"]).QMutex()
    dm.all_items = [("a.db", 0, 0, 0, "", "", False, 1)]
    dm.items = list(dm.all_items)
    dm._incremental_load = False
    dm._last_filter_text = ""
    dm._current_request_id = "rid"
    dm.current_update_tab = "t"
    dm.tab_title = "t"
    dm.items_appended = MagicMock()
    dm.data_changed = MagicMock()
    dm.files_updated = MagicMock()
    dm._pending_workers = []

    new_items = [
        ("a.db", 0, 0, 0, "", "", False, 1),
        ("b.db", 0, 0, 0, "", "", False, 1),
    ]
    with patch.object(dm, "_resolve_active_mqtt_tab_title", return_value="t"):
        with patch.object(dm, "_sync_displayed_tab_title"):
            with patch.object(dm, "_cleanup_completed_workers"):
                dm.on_load_complete(new_items, "t", "rid")

    dm.items_appended.emit.assert_called_once()
    dm.data_changed.emit.assert_not_called()
