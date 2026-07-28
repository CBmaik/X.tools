"""根级 ts / @online_status 用精确当前时间；其它测点保持 batch_ts。"""

from unittest.mock import patch

from utils.mqtt_processing.timestamp_manager import (
    ONLINE_STATUS_POINT_KEY,
    TimestampManager,
)


def _sample_message():
    return {
        "ts": 0,
        "data": {
            "devs": [
                {
                    "devKey": "d1",
                    "points": [
                        {"key": "Ua", "val": "1", "ts": 0},
                        {"key": ONLINE_STATUS_POINT_KEY, "val": "1", "ts": 0},
                    ],
                    "event": [
                        {
                            "ts": 0,
                            "outParams": [{"key": "k", "val": "1", "ts": 0}],
                        }
                    ],
                }
            ]
        },
    }


def test_whole_minute_root_and_online_status_use_now_others_use_minute():
    mgr = TimestampManager()
    msg = _sample_message()
    minute_ts = 1_700_000_000_000
    now_ts = 1_700_000_012_345
    with patch.object(mgr, "get_current_minute_ts", return_value=minute_ts), patch.object(
        mgr, "get_current_timestamp", return_value=now_ts
    ):
        mgr.update_message_timestamps(msg, is_whole_minute=True)

    assert msg["ts"] == now_ts
    points = {p["key"]: p["ts"] for p in msg["data"]["devs"][0]["points"]}
    assert points["Ua"] == minute_ts
    assert points[ONLINE_STATUS_POINT_KEY] == now_ts
    assert msg["data"]["devs"][0]["event"][0]["ts"] == minute_ts
    assert msg["data"]["devs"][0]["event"][0]["outParams"][0]["ts"] == minute_ts


def test_non_whole_minute_all_use_current_including_online_status():
    mgr = TimestampManager()
    msg = _sample_message()
    with patch.object(mgr, "get_current_timestamp", return_value=1_800_000_000_999):
        mgr.update_message_timestamps(msg, is_whole_minute=False)

    assert msg["ts"] == 1_800_000_000_999
    points = {p["key"]: p["ts"] for p in msg["data"]["devs"][0]["points"]}
    assert points["Ua"] == 1_800_000_000_999
    assert points[ONLINE_STATUS_POINT_KEY] == 1_800_000_000_999
