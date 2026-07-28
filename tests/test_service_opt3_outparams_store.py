"""opt=3 服务出参：extract / store / UI cols 8/9 / gateway+devs。"""

from __future__ import annotations

from unittest.mock import MagicMock, patch

import pytest
from PyQt6.QtCore import Qt

from utils.db_store_mixin import DBStoreMixin


def _devs_opt3_out_message(
    *,
    root_ts=1784942670442,
    service="ARCCheckCmd",
    param_key="@online_status",
    param_val="1",
    param_ts=0,
    dev_key="l3cbodcztyl9btm",
    result_code=0,
):
    return {
        "msgId": "8459f32c-58ac-4de5-b5d4-6cd87386502c",
        "ts": root_ts,
        "opt": 3,
        "ver": "1.0",
        "data": {
            "devs": [
                {
                    "devKey": dev_key,
                    "resultCode": result_code,
                    "outParams": [
                        {"key": param_key, "val": param_val, "ts": param_ts},
                    ],
                }
            ],
            "service": service,
        },
    }


def _gateway_opt3_out_message(
    *,
    root_ts=1784942670442,
    service="ARCCheckCmd",
    param_key="@online_status",
    param_val="1",
    param_ts=0,
    dev_key="gw1",
    result_code=0,
):
    return {
        "msgId": "g1",
        "ts": root_ts,
        "opt": 3,
        "ver": "1.0",
        "data": {
            "service": service,
            "devs": None,
            "gateway": {
                "devKey": dev_key,
                "resultCode": result_code,
                "outParams": [
                    {"key": param_key, "val": param_val, "ts": param_ts},
                ],
            },
        },
    }


def test_extract_opt3_devs_outparams_uses_root_ts():
    mixin = DBStoreMixin()
    rows = mixin._extract_points_from_message(_devs_opt3_out_message())
    assert rows == [
        {
            "key": "ARCCheckCmd:@online_status",
            "val": "1",
            "ts": 1784942670442,
        }
    ]


def test_extract_opt3_gateway_outparams_uses_root_ts():
    mixin = DBStoreMixin()
    rows = mixin._extract_points_from_message(_gateway_opt3_out_message())
    assert rows == [
        {
            "key": "ARCCheckCmd:@online_status",
            "val": "1",
            "ts": 1784942670442,
        }
    ]


def test_extract_opt3_in_and_out_together():
    mixin = DBStoreMixin()
    message = {
        "ts": 100,
        "opt": 3,
        "data": {
            "service": "Svc",
            "devs": [
                {
                    "devKey": "d1",
                    "inParams": [{"key": "in1", "val": "a", "ts": 1}],
                    "outParams": [{"key": "out1", "val": "b", "ts": 2}],
                }
            ],
        },
    }
    rows = mixin._extract_points_from_message(message)
    assert {(r["key"], r["val"], r["ts"]) for r in rows} == {
        ("Svc:in1", "a", 100),
        ("Svc:out1", "b", 100),
    }


def test_store_outparams_skips_nonzero_result_code():
    from utils.mqtt.mqtt_receive_handler import MqttReceiveHandler

    handler = MqttReceiveHandler(tab_title="tab")
    handler._find_device_file_by_devkey = MagicMock(
        return_value=r"MessageBody\tab\dev.db"
    )
    handler._read_services_data = MagicMock(
        return_value=[{"identifier": "ARCCheckCmd"}]
    )
    with patch("utils.db_manager.global_db_manager") as db:
        handler._store_opt3_service_outparams(
            _devs_opt3_out_message(result_code=1), "cid"
        )
        db.store_mqtt_message.assert_not_called()


def test_store_outparams_writes_devs_when_service_matches():
    from utils.mqtt.mqtt_receive_handler import MqttReceiveHandler

    handler = MqttReceiveHandler(tab_title="tab")
    handler._find_device_file_by_devkey = MagicMock(
        return_value=r"MessageBody\tab\dev.db"
    )
    handler._read_services_data = MagicMock(
        return_value=[{"identifier": "ARCCheckCmd", "val": "@online_status"}]
    )
    with patch("utils.db_manager.global_db_manager") as db:
        handler._store_opt3_service_outparams(_devs_opt3_out_message(), "cid")
        db.store_mqtt_message.assert_called_once()
        stored = db.store_mqtt_message.call_args[0][2]
        assert stored["opt"] == 3
        assert stored["data"]["service"] == "ARCCheckCmd"
        assert stored["data"]["devs"][0]["outParams"][0]["val"] == "1"


def test_service_query_response_stores_outparams_locally():
    """本机 PUB 的 opt=3 应答也要写入 service 分区（入站通常无 outParams）。"""
    from utils.mqtt.mqtt_receive_handler import MqttReceiveHandler

    handler = MqttReceiveHandler(tab_title="tab", config={"topic": "pub/topic"})
    handler.client = MagicMock()
    handler._find_device_file_by_devkey = MagicMock(
        return_value=r"MessageBody\tab\dev.db"
    )
    handler._read_services_data = MagicMock(
        return_value=[{"identifier": "SetLog", "val": "@online_status"}]
    )
    handler._batch_get_point_values = MagicMock(
        return_value={"@online_status": {"val": "1", "ts": 0}}
    )
    handler._publish_opt3_response = MagicMock()
    handler._store_opt3_service_outparams = MagicMock()

    inbound = {
        "msgId": "q1",
        "ts": 100,
        "opt": 3,
        "ver": "1.0",
        "data": {
            "service": "SetLog",
            "devs": [{"devKey": "m95g7ksrsspgjgi"}],
        },
    }
    handler._handle_opt3_service_query(inbound, "cid", mqtt_topic="sub/topic")

    handler._store_opt3_service_outparams.assert_called_once()
    response = handler._store_opt3_service_outparams.call_args[0][0]
    assert handler._store_opt3_service_outparams.call_args[0][1] == "cid"
    assert response["opt"] == 3
    assert response["data"]["service"] == "SetLog"
    assert response["data"]["devs"][0]["outParams"][0] == {
        "key": "@online_status",
        "val": "1",
        "ts": 0,
    }
    handler._publish_opt3_response.assert_called_once_with(response)


def test_store_outparams_writes_gateway_when_service_matches():
    from utils.mqtt.mqtt_receive_handler import MqttReceiveHandler

    handler = MqttReceiveHandler(tab_title="tab")
    handler._find_device_file_by_devkey = MagicMock(
        return_value=r"MessageBody\tab\dev.db"
    )
    handler._read_services_data = MagicMock(
        return_value=[{"identifier": "ARCCheckCmd"}]
    )
    with patch("utils.db_manager.global_db_manager") as db:
        handler._store_opt3_service_outparams(_gateway_opt3_out_message(), "cid")
        db.store_mqtt_message.assert_called_once()
        stored = db.store_mqtt_message.call_args[0][2]
        assert stored["data"]["gateway"]["outParams"][0]["key"] == "@online_status"
        assert stored["data"]["devs"] is None


def test_store_outparams_partition(tmp_path):
    from utils.tab_publish_store import TabPublishStore

    tab_title = "svc_out_tab"
    messagebody = tmp_path / "MessageBody"
    (messagebody / tab_title).mkdir(parents=True)
    TabPublishStore.drop_tab(tab_title)

    with patch(
        "utils.path_manager.global_path_manager.get_messagebody_path",
        return_value=str(messagebody),
    ):
        store = TabPublishStore.for_tab(tab_title)
        store.store_message("device.db", "d1", _devs_opt3_out_message())
        batch = store.get_point_latest_batch(
            "device.db",
            ["ARCCheckCmd:@online_status"],
            data_type="service",
        )
        point = store.get_point_latest_batch(
            "device.db",
            ["ARCCheckCmd:@online_status"],
            data_type="point",
        )

    assert batch["ARCCheckCmd:@online_status"]["publish_val"] == "1"
    assert batch["ARCCheckCmd:@online_status"]["ts"] == 1784942670442
    assert "ARCCheckCmd:@online_status" not in point or not point[
        "ARCCheckCmd:@online_status"
    ].get("publish_val")


@pytest.fixture(scope="module")
def qapp():
    from PyQt6.QtWidgets import QApplication

    app = QApplication.instance()
    if app is None:
        app = QApplication([])
    return app


def test_service_model_output_cols_from_snapshot(qapp):
    from components.table.points_table_model import PointsTableModel
    from components.table.publish_snapshot_store import PublishSnapshotStore

    points = [
        {
            "ServiceName": "ARC",
            "identifier": "ARCCheckCmd",
            "key": "InKey",
            "val": "@online_status",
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
        {
            "ARCCheckCmd:@online_status": {
                "publish_val": "1",
                "ts": 1784942670442,
            }
        }
    )
    table.extract_publish_key_from_point = lambda p: str(
        p.get("identifier") or ""
    )
    table.format_timestamp = lambda ts: f"fmt-{ts}"
    table.data_formatter = None
    table._action_column_index = None

    model = PointsTableModel(table, column_count=13)
    model.set_display_row_count(1)
    assert model.data(model.index(0, 8), Qt.ItemDataRole.DisplayRole) == "1"
    assert (
        model.data(model.index(0, 9), Qt.ItemDataRole.DisplayRole)
        == "fmt-1784942670442"
    )


def test_bridge_matches_output_param_keys():
    from components.table.publish_display_bridge import PublishDisplayBridge

    points = [{"identifier": "ARCCheckCmd", "key": "In", "val": "@online_status"}]
    table = MagicMock()
    table.is_service_data = True
    table.get_display_row_count = lambda: 1
    table.get_point_for_display_row = lambda r: points[0]

    bridge = PublishDisplayBridge.__new__(PublishDisplayBridge)
    bridge._table = table
    row_map = bridge._build_service_row_map_for_keys(
        ["ARCCheckCmd:@online_status"]
    )
    assert row_map == {0: "ARCCheckCmd:@online_status"}


def test_message_parser_service_outparams():
    from components.table.query.message_parser import MessageParser

    messages = [{"message": _devs_opt3_out_message()}]
    key_index, remaining = MessageParser.parse_messages_for_keys(
        messages,
        {"ARCCheckCmd:@online_status"},
        confidence_threshold=1,
        data_type="service",
    )
    assert remaining == set()
    assert key_index["ARCCheckCmd:@online_status"] == ("1", 1784942670442)


def test_inverted_index_service_outparams_gateway():
    from components.table.cache.inverted_index_manager import InvertedIndexManager

    mgr = InvertedIndexManager(ttl=60, max_keys=100)
    mgr.build_index(
        [{"message": _gateway_opt3_out_message()}], data_type="service"
    )
    hit = mgr.get_keys(["ARCCheckCmd:@online_status"], confidence_threshold=1)
    assert hit["ARCCheckCmd:@online_status"]["publish_val"] == "1"
    assert hit["ARCCheckCmd:@online_status"]["ts"] == 1784942670442
