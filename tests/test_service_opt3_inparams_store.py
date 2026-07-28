"""opt=3 服务入参：extract / store 隔离 / 根级 ts / gateway-only。"""

from __future__ import annotations

from unittest.mock import MagicMock, patch

import pytest
from PyQt6.QtCore import Qt

from utils.db_store_mixin import DBStoreMixin
from utils.service_publish_keys import make_service_publish_key, publish_data_type_from_opt


def _gateway_opt3_message(
    *,
    root_ts=1784937623212,
    service="SetLog",
    param_key="Log",
    param_val="11",
    param_ts=999,
    dev_key="gw1",
):
    return {
        "msgId": "m1",
        "ts": root_ts,
        "opt": 3,
        "ver": "V1.0",
        "data": {
            "service": service,
            "devs": None,
            "gateway": {
                "devKey": dev_key,
                "inParams": [
                    {"key": param_key, "val": param_val, "ts": param_ts},
                ],
            },
        },
    }


def test_publish_data_type_from_opt():
    assert publish_data_type_from_opt(1) == "point"
    assert publish_data_type_from_opt(2) == "event"
    assert publish_data_type_from_opt(3) == "service"


def test_extract_opt3_gateway_only_uses_root_ts():
    mixin = DBStoreMixin()
    rows = mixin._extract_points_from_message(_gateway_opt3_message())
    assert rows == [
        {
            "key": "SetLog:Log",
            "val": "11",
            "ts": 1784937623212,
        }
    ]


def test_extract_opt3_devs_inparams():
    mixin = DBStoreMixin()
    message = {
        "ts": 100,
        "opt": 3,
        "data": {
            "service": "SvcA",
            "devs": [
                {
                    "devKey": "d1",
                    "inParams": [
                        {"key": "a", "val": 1, "ts": 1},
                        {"key": "b", "val": 2},
                    ],
                }
            ],
        },
    }
    rows = mixin._extract_points_from_message(message)
    assert {(r["key"], r["val"], r["ts"]) for r in rows} == {
        ("SvcA:a", "1", 100),
        ("SvcA:b", "2", 100),
    }


def test_extract_opt_not_3_skips_service_inparams():
    mixin = DBStoreMixin()
    message = {
        "opt": 1,
        "ts": 50,
        "data": {
            "service": "SetLog",
            "devs": [
                {
                    "points": [{"key": "p1", "val": "x", "ts": 1}],
                    "inParams": [{"key": "Log", "val": "11"}],
                }
            ],
            "gateway": {
                "devKey": "gw",
                "inParams": [{"key": "Log", "val": "11"}],
            },
        },
    }
    rows = mixin._extract_points_from_message(message)
    assert rows == [{"key": "p1", "val": "x", "ts": 1}]


def test_primary_dev_key_gateway_only():
    assert (
        DBStoreMixin.primary_dev_key_from_message(_gateway_opt3_message()) == "gw1"
    )


def test_store_partitions_point_event_service_isolation(tmp_path):
    from utils.tab_publish_store import TabPublishStore

    tab_title = "svc_iso_tab"
    messagebody = tmp_path / "MessageBody"
    (messagebody / tab_title).mkdir(parents=True)
    TabPublishStore.drop_tab(tab_title)

    shared = "shared"
    with patch(
        "utils.path_manager.global_path_manager.get_messagebody_path",
        return_value=str(messagebody),
    ):
        store = TabPublishStore.for_tab(tab_title)
        store.store_message(
            "device.db",
            "d1",
            {
                "opt": 1,
                "ts": 1,
                "data": {"devs": [{"devKey": "d1", "points": [{"key": shared, "val": "P", "ts": 1}]}]},
            },
        )
        store.store_message(
            "device.db",
            "d1",
            {
                "opt": 2,
                "ts": 2,
                "data": {
                    "devs": [
                        {
                            "devKey": "d1",
                            "event": [
                                {
                                    "ts": 2,
                                    "outParams": [{"key": shared, "val": "E", "ts": 2}],
                                }
                            ],
                        }
                    ]
                },
            },
        )
        composite = make_service_publish_key("SetLog", shared)
        store.store_message(
            "device.db",
            "d1",
            {
                "opt": 3,
                "ts": 3,
                "data": {
                    "service": "SetLog",
                    "gateway": {
                        "devKey": "d1",
                        "inParams": [{"key": shared, "val": "S"}],
                    },
                },
            },
        )

        point = store.get_point_latest_batch("device.db", [shared], data_type="point")
        event = store.get_point_latest_batch("device.db", [shared], data_type="event")
        service = store.get_point_latest_batch(
            "device.db", [composite], data_type="service"
        )

    assert point[shared]["publish_val"] == "P"
    assert event[shared]["publish_val"] == "E"
    assert service[composite]["publish_val"] == "S"
    assert service[composite]["ts"] == 3


def test_notify_after_store_emits_service_data_type():
    mixin = DBStoreMixin()
    mixin._build_publish_batch_payload = MagicMock(
        return_value=(
            r"MessageBody\t\d.db",
            {"SetLog:Log": {"publish_val": "11", "ts": 1784937623212}},
        )
    )
    with patch(
        "utils.db_store_mixin.global_data_change_notifier"
    ) as notifier:
        mixin._notify_after_store("t", "d.db", _gateway_opt3_message())
        notifier.notify_publish_batch.assert_called_once()
        kwargs = notifier.notify_publish_batch.call_args.kwargs
        assert kwargs.get("data_type") == "service"


def test_store_opt3_skips_when_service_missing():
    from utils.mqtt.mqtt_receive_handler import MqttReceiveHandler

    handler = MqttReceiveHandler(tab_title="tab")
    handler._find_device_file_by_devkey = MagicMock(
        return_value=r"MessageBody\tab\dev.db"
    )
    handler._read_services_data = MagicMock(return_value=[])
    with patch("utils.db_manager.global_db_manager") as db:
        handler._store_opt3_service_inparams(_gateway_opt3_message(), "cid")
        db.store_mqtt_message.assert_not_called()


def test_store_opt3_writes_when_service_matches():
    from utils.mqtt.mqtt_receive_handler import MqttReceiveHandler

    handler = MqttReceiveHandler(tab_title="tab")
    handler._find_device_file_by_devkey = MagicMock(
        return_value=r"MessageBody\tab\dev.db"
    )
    handler._read_services_data = MagicMock(
        return_value=[{"identifier": "SetLog", "key": "Log"}]
    )
    with patch("utils.db_manager.global_db_manager") as db:
        handler._store_opt3_service_inparams(_gateway_opt3_message(), "cid")
        db.store_mqtt_message.assert_called_once()
        args = db.store_mqtt_message.call_args[0]
        assert args[0] == "tab"
        assert args[1] == "dev.db"
        stored = args[2]
        assert stored["opt"] == 3
        assert stored["data"]["service"] == "SetLog"
        assert stored["data"]["gateway"]["inParams"][0]["val"] == "11"


@pytest.fixture(scope="module")
def qapp():
    from PyQt6.QtWidgets import QApplication

    app = QApplication.instance()
    if app is None:
        app = QApplication([])
    return app


def test_service_model_cols_from_snapshot(qapp):
    from components.table.points_table_model import PointsTableModel
    from components.table.publish_snapshot_store import PublishSnapshotStore

    points = [
        {
            "ServiceName": "SetLog",
            "identifier": "SetLog",
            "key": "Log",
            "val": "",
        }
    ]
    table = MagicMock()
    table.is_event_data = False
    table.is_service_data = True
    table.editing_rows = set()
    table.checkbox_states = {}
    table.points_data = points
    table.get_point_for_display_row = lambda r: (
        points[r] if 0 <= r < len(points) else None
    )
    table.publish_snapshot_store = PublishSnapshotStore()
    table.publish_snapshot_store.apply_batch(
        {"SetLog:Log": {"publish_val": "11", "ts": 1784937623212}}
    )
    table.extract_publish_key_from_point = lambda p: str(
        p.get("identifier") or p.get("key", "") or ""
    )
    table.format_timestamp = lambda ts: f"fmt-{ts}"
    table.data_formatter = None
    table._action_column_index = None

    model = PointsTableModel(table, column_count=13)
    model.set_display_row_count(1)
    assert model.data(model.index(0, 5), Qt.ItemDataRole.DisplayRole) == "11"
    assert model.data(model.index(0, 6), Qt.ItemDataRole.DisplayRole) == "fmt-1784937623212"


def test_bridge_service_row_map_and_point_table_ignores_service_batch():
    from components.table.publish_display_bridge import PublishDisplayBridge
    from components.table.publish_snapshot_store import PublishSnapshotStore

    points = [{"identifier": "SetLog", "key": "Log"}]
    table = MagicMock()
    table.is_service_data = True
    table.is_event_data = False
    table.file_path = r"MessageBody\t\d.db"
    table.tab_title = "t"
    table.file_name = "d.db"
    table.publish_snapshot_store = PublishSnapshotStore()
    table.get_display_row_count = lambda: 1
    table.get_point_for_display_row = lambda r: points[0]
    table.extract_publish_key_from_point = lambda p: "SetLog"
    table.publish_key_row_index = None

    bridge = PublishDisplayBridge.__new__(PublishDisplayBridge)
    bridge._table = table
    row_map = bridge._build_service_row_map_for_keys(["SetLog:Log"])
    assert row_map == {0: "SetLog:Log"}

    point_table = MagicMock()
    point_table.is_service_data = False
    point_table.is_event_data = False
    point_table.file_path = r"MessageBody\t\d.db"
    point_table.tab_title = "t"
    point_table.file_name = "d.db"
    point_table.publish_snapshot_store = PublishSnapshotStore()
    point_bridge = PublishDisplayBridge.__new__(PublishDisplayBridge)
    point_bridge._table = point_table
    point_bridge._ui_active = True
    point_bridge._pending_keys = set()
    point_bridge._flush_interval_ms = 0
    point_bridge._path_matches = lambda fp: True
    # data_type mismatch → early return, store untouched
    point_bridge._on_publish_batch(
        r"MessageBody\t\d.db",
        {"SetLog:Log": {"publish_val": "11", "ts": 1}},
        data_type="service",
    )
    assert point_table.publish_snapshot_store.get("SetLog:Log") is None


def test_message_parser_service_inparams_gateway_only():
    from components.table.query.message_parser import MessageParser

    messages = [{"message": _gateway_opt3_message()}]
    key_index, remaining = MessageParser.parse_messages_for_keys(
        messages, {"SetLog:Log"}, confidence_threshold=1, data_type="service"
    )
    assert remaining == set()
    assert key_index["SetLog:Log"] == ("11", 1784937623212)


def test_inverted_index_service_inparams():
    from components.table.cache.inverted_index_manager import InvertedIndexManager

    mgr = InvertedIndexManager(ttl=60, max_keys=100)
    messages = [{"message": _gateway_opt3_message()}]
    mgr.build_index(messages, data_type="service")
    hit = mgr.get_keys(["SetLog:Log"], confidence_threshold=1)
    assert hit["SetLog:Log"]["publish_val"] == "11"
    assert hit["SetLog:Log"]["ts"] == 1784937623212
