"""事件「是否发布」开关：改测点配置值、门禁发送、started 映射。"""

from __future__ import annotations

from types import SimpleNamespace
from unittest.mock import patch

from utils.mqtt.event_publish_toggle import (
    apply_expression_point_val,
    handle_event_publish_toggled,
    persist_event_started,
)
from utils.mqtt.event_report_manager import EventReportManager
from utils.tab_device_service import _event_started_bool, _event_started_int


def test_event_started_int_mapping():
    assert _event_started_int(None) == 0
    assert _event_started_int({}) == 0
    assert _event_started_int({"started": False}) == 0
    assert _event_started_int({"started": True}) == 1
    assert _event_started_int({"started": 1}) == 1
    assert _event_started_int({"is_started": "true"}) == 1


def test_event_started_bool_from_row():
    row = {"started": 1}
    assert _event_started_bool(row) is True
    row0 = {"started": 0}
    assert _event_started_bool(row0) is False

    class _Row:
        def keys(self):
            return ["code"]

        def __getitem__(self, k):
            raise KeyError(k)

    assert _event_started_bool(_Row()) is False


def test_apply_expression_sets_fixed_val():
    point = {"key": "Ala_X", "val": "0", "ts": 1}
    points_table = SimpleNamespace(
        points_data=[point],
        original_data=[point],
        get_display_row_count=lambda: 1,
        get_point_for_display_row=lambda r: point,
        publish_key_row_index=None,
        points_model=None,
    )
    page = SimpleNamespace(_points_list_ctx={"tab_table_cache": {0: points_table}})
    event_table = SimpleNamespace(
        parent=page,
        tab_title="t",
        file_name="d.db",
        messagebody_dir="/mb",
        tooltip=None,
    )
    event = {"code": "E1", "expression": "Ala_X == 1", "started": False}

    with patch(
        "utils.mqtt.event_publish_toggle._persist_row", return_value=True
    ) as persist:
        ok, err = apply_expression_point_val(event_table, event)
        assert ok is True
        assert err == ""
        assert point["val"] == "${fixed}:1"
        assert persist.called


def test_apply_expression_missing_point():
    page = SimpleNamespace(_points_list_ctx={"tab_table_cache": {0: None}})
    event_table = SimpleNamespace(
        parent=page,
        tab_title="t",
        file_name="d.db",
        messagebody_dir="/mb",
        tooltip=None,
    )
    event = {"code": "E1", "expression": "MissingKey == 1"}

    with patch(
        "utils.mqtt.event_publish_toggle._find_point_in_db", return_value=None
    ):
        ok, err = apply_expression_point_val(event_table, event)
    assert ok is False
    assert "MissingKey" in err


def test_handle_toggle_on_fails_reverts_started():
    event = {"code": "E1", "expression": "Bad", "started": False}
    event_table = SimpleNamespace(tooltip=None)

    with patch(
        "utils.mqtt.event_publish_toggle.apply_expression_point_val",
        return_value=(False, "输出条件无法解析，请检查表达式"),
    ):
        with patch("utils.mqtt.event_publish_toggle._notify"):
            final = handle_event_publish_toggled(event_table, event, True)
    assert final is False
    assert event["started"] is False


def test_handle_toggle_off_persists():
    event = {"code": "E1", "expression": "Ala_X == 1", "started": True}
    event_table = SimpleNamespace(
        tab_title="t",
        file_name="d.db",
        messagebody_dir="/mb",
        original_data=[event],
    )
    with patch(
        "utils.mqtt.event_publish_toggle._persist_row", return_value=True
    ) as persist:
        with patch(
            "utils.mqtt.event_report_manager.global_event_report_manager"
        ) as mgr:
            final = handle_event_publish_toggled(event_table, event, False)
            assert final is False
            assert event["started"] is False
            persist.assert_called()
            mgr.invalidate.assert_called()


def test_event_report_skips_when_started_off():
    from utils.mqtt.event_report_manager import _norm

    mgr = EventReportManager()
    path = _norm("/dev/a.db")
    mgr._index_cache[path] = {
        "Ala_X": [
            {
                "type": "Alert",
                "code": "E1",
                "expression": "Ala_X == 1",
                "started": False,
                "outParams": [{"key": "Ala_X"}],
            }
        ]
    }
    mgr._devkey_cache[path] = "dev1"
    published = []

    def _pub(message, tab_title, file_path):
        published.append(message)
        return True

    mgr._publish_message = _pub  # type: ignore[method-assign]
    mgr.on_point_publish_batch(
        "tab",
        "a.db",
        path,
        {"Ala_X": {"publish_val": "1"}},
    )
    assert published == []


def test_event_report_sends_when_started_on():
    from utils.mqtt.event_report_manager import _norm

    mgr = EventReportManager()
    path = _norm("/dev/b.db")
    mgr._index_cache[path] = {
        "Ala_X": [
            {
                "type": "Alert",
                "code": "E1",
                "expression": "Ala_X == 1",
                "started": True,
                "outParams": [{"key": "Ala_X"}],
            }
        ]
    }
    mgr._devkey_cache[path] = "dev1"
    published = []

    def _pub(message, tab_title, file_path):
        published.append(message)
        return True

    mgr._publish_message = _pub  # type: ignore[method-assign]
    mgr.on_point_publish_batch(
        "tab",
        "b.db",
        path,
        {"Ala_X": {"publish_val": "1"}},
    )
    assert len(published) == 1
    assert published[0]["opt"] == 2
    assert published[0]["data"]["devs"][0]["event"][0]["code"] == "E1"


def test_persist_row_uses_sync_update_not_queue():
    """同文件连续写测点+事件时不得走会互相覆盖的 queue_single_save。"""
    event_table = SimpleNamespace(
        tab_title="t",
        file_name="d.db",
        messagebody_dir="/mb",
    )
    point = {"key": "Ala_X", "val": "${fixed}:1", "ts": 1}
    with patch(
        "utils.file_handler.global_file_handler.update_single_point",
        return_value=True,
    ) as upd:
        with patch(
            "utils.mqtt_processing.file_reader.FileReader.invalidate_cache"
        ):
            with patch(
                "utils.mqtt_engine.device_file_index.DeviceFileIndex.invalidate_tab"
            ):
                # 禁止走会拆掉事件表的整页刷新
                with patch(
                    "utils.mqtt.global_mqtt_manager.notify_device_source_changed"
                ) as notify:
                    from utils.mqtt.event_publish_toggle import _persist_row

                    assert _persist_row(event_table, point) is True
                    upd.assert_called_once()
                    assert upd.call_args[0][1]["val"] == "${fixed}:1"
                    notify.assert_not_called()


def test_persist_event_started_sets_flag():
    event = {"code": "E1", "started": False}
    table = SimpleNamespace(
        tab_title="t",
        file_name="d.db",
        messagebody_dir="/mb",
        original_data=[{"code": "E1", "started": False}],
    )
    with patch("utils.mqtt.event_publish_toggle._persist_row", return_value=True):
        with patch(
            "utils.mqtt.event_report_manager.global_event_report_manager"
        ) as mgr:
            assert persist_event_started(table, event, True) is True
            assert event["started"] is True
            assert table.original_data[0]["started"] is True
            mgr.invalidate.assert_called_once()
