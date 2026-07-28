"""ImportExportManager 批量改测点：SQLite 三段 run_async 编排与陈旧回调。"""

from __future__ import annotations

from unittest.mock import MagicMock, patch

import pytest


def _sync_run_async(func, *args, callback=None, **kwargs):
    """将 run_async 同步化，便于单测断言编排。"""
    try:
        data = func(*args, **kwargs)
        result = {"success": True, "data": data, "error": None}
    except Exception as exc:
        result = {"success": False, "data": None, "error": str(exc)}
    if callback is not None:
        callback(result)


@pytest.fixture
def mgr():
    from utils.left_container.import_export_manager import ImportExportManager

    cm = MagicMock()
    mw = MagicMock()
    tm = MagicMock()
    tm.active_tab_index = 0
    return ImportExportManager(cm, mw, tm)


def test_batch_update_happy_path_calls_db_off_ui_and_refresh(mgr):
    store = MagicMock()
    store.list_distinct_point_keys.return_value = ["la", "lb"]
    store.count_points_by_key.return_value = 3
    store.update_points_val_by_key.return_value = 3

    with (
        patch(
            "utils.left_container.import_export_manager.get_tab_title",
            return_value="tab_a",
        ),
        patch(
            "utils.left_container.import_export_manager.run_async",
            side_effect=_sync_run_async,
        ),
        patch(
            "utils.tab_device_store.TabDeviceStore.for_tab",
            return_value=store,
        ),
        patch(
            "components.dialogs.batch_update_points_dialog.BatchUpdatePointsDialog.run",
            return_value=(True, "la", "fixed:1"),
        ),
        patch("components.confirm_dialog.ConfirmDialog.show_confirm", return_value=True),
        patch("components.confirm_dialog.ConfirmDialog.show_info") as show_info,
        patch.object(mgr, "_refresh_open_points_tables") as refresh,
        patch("PyQt6.QtCore.QTimer.singleShot", side_effect=lambda _ms, fn: fn()),
    ):
        mgr.handle_batch_update_points()

    store.list_distinct_point_keys.assert_called_once()
    store.count_points_by_key.assert_called_once_with("la")
    store.update_points_val_by_key.assert_called_once_with("la", "fixed:1")
    refresh.assert_called_once_with("tab_a", "la", "fixed:1")
    show_info.assert_called_once()
    assert mgr._busy is False


def test_batch_update_cancel_dialog_skips_count_and_update(mgr):
    store = MagicMock()
    store.list_distinct_point_keys.return_value = ["la"]

    with (
        patch(
            "utils.left_container.import_export_manager.get_tab_title",
            return_value="tab_a",
        ),
        patch(
            "utils.left_container.import_export_manager.run_async",
            side_effect=_sync_run_async,
        ),
        patch(
            "utils.tab_device_store.TabDeviceStore.for_tab",
            return_value=store,
        ),
        patch(
            "components.dialogs.batch_update_points_dialog.BatchUpdatePointsDialog.run",
            return_value=(False, "", ""),
        ),
        patch.object(mgr, "_refresh_open_points_tables") as refresh,
    ):
        mgr.handle_batch_update_points()

    store.count_points_by_key.assert_not_called()
    store.update_points_val_by_key.assert_not_called()
    refresh.assert_not_called()
    assert mgr._busy is False


def test_batch_update_cancel_confirm_skips_update(mgr):
    store = MagicMock()
    store.list_distinct_point_keys.return_value = ["la"]
    store.count_points_by_key.return_value = 2

    with (
        patch(
            "utils.left_container.import_export_manager.get_tab_title",
            return_value="tab_a",
        ),
        patch(
            "utils.left_container.import_export_manager.run_async",
            side_effect=_sync_run_async,
        ),
        patch(
            "utils.tab_device_store.TabDeviceStore.for_tab",
            return_value=store,
        ),
        patch(
            "components.dialogs.batch_update_points_dialog.BatchUpdatePointsDialog.run",
            return_value=(True, "la", "v"),
        ),
        patch("components.confirm_dialog.ConfirmDialog.show_confirm", return_value=False),
        patch.object(mgr, "_refresh_open_points_tables") as refresh,
    ):
        mgr.handle_batch_update_points()

    store.update_points_val_by_key.assert_not_called()
    refresh.assert_not_called()
    assert mgr._busy is False


def test_batch_update_stale_callback_after_tab_switch_skips_ui(mgr):
    store = MagicMock()
    store.list_distinct_point_keys.return_value = ["la"]

    titles = iter(["tab_a", "tab_b"])

    def _title(_tm, _idx):
        return next(titles, "tab_b")

    with (
        patch(
            "utils.left_container.import_export_manager.get_tab_title",
            side_effect=_title,
        ),
        patch(
            "utils.left_container.import_export_manager.run_async",
            side_effect=_sync_run_async,
        ),
        patch(
            "utils.tab_device_store.TabDeviceStore.for_tab",
            return_value=store,
        ),
        patch(
            "components.dialogs.batch_update_points_dialog.BatchUpdatePointsDialog.run"
        ) as dialog_run,
        patch.object(mgr, "_refresh_open_points_tables") as refresh,
    ):
        mgr.handle_batch_update_points()

    dialog_run.assert_not_called()
    store.count_points_by_key.assert_not_called()
    refresh.assert_not_called()
    assert mgr._busy is False


def test_batch_update_stale_after_cleanup_skips_finish(mgr):
    store = MagicMock()
    store.list_distinct_point_keys.return_value = ["la"]
    store.count_points_by_key.return_value = 1
    store.update_points_val_by_key.return_value = 1

    with (
        patch(
            "utils.left_container.import_export_manager.get_tab_title",
            return_value="tab_a",
        ),
        patch(
            "utils.left_container.import_export_manager.run_async",
            side_effect=_sync_run_async,
        ),
        patch(
            "utils.tab_device_store.TabDeviceStore.for_tab",
            return_value=store,
        ),
        patch(
            "components.dialogs.batch_update_points_dialog.BatchUpdatePointsDialog.run",
            return_value=(True, "la", "v"),
        ),
        patch("components.confirm_dialog.ConfirmDialog.show_confirm", return_value=True),
        patch("components.confirm_dialog.ConfirmDialog.show_info") as show_info,
        patch.object(mgr, "_refresh_open_points_tables") as refresh,
        patch(
            "PyQt6.QtCore.QTimer.singleShot",
            side_effect=lambda _ms, fn: (mgr.cleanup(), fn()),
        ),
    ):
        mgr.handle_batch_update_points()

    refresh.assert_not_called()
    show_info.assert_not_called()
    assert mgr.main_window is None
    assert mgr.tab_manager is None


def test_batch_update_empty_keys_warns_without_dialog(mgr):
    store = MagicMock()
    store.list_distinct_point_keys.return_value = []

    with (
        patch(
            "utils.left_container.import_export_manager.get_tab_title",
            return_value="tab_a",
        ),
        patch(
            "utils.left_container.import_export_manager.run_async",
            side_effect=_sync_run_async,
        ),
        patch(
            "utils.tab_device_store.TabDeviceStore.for_tab",
            return_value=store,
        ),
        patch(
            "components.dialogs.batch_update_points_dialog.BatchUpdatePointsDialog.run"
        ) as dialog_run,
        patch("components.confirm_dialog.ConfirmDialog.show_warning") as warn,
    ):
        mgr.handle_batch_update_points()

    dialog_run.assert_not_called()
    warn.assert_called_once()
    assert mgr._busy is False
