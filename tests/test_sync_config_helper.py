"""上报策略格式化单元测试。"""

from utils.sync_config_helper import format_sync_for_table


def test_format_sync_loop_60s():
    point = {"readWrite": "r", "sync": [{"strategy": "loop", "param": 60000}]}
    assert format_sync_for_table(point) == "周期 60s"


def test_format_sync_loop_and_change():
    point = {
        "readWrite": "rw",
        "sync": [
            {"strategy": "loop", "param": 60000},
            {"strategy": "change", "param": 60000},
        ],
    }
    assert format_sync_for_table(point) == "周期 60s · 变位"


def test_format_sync_write_only_empty():
    point = {"readWrite": "w", "sync": []}
    assert format_sync_for_table(point) == "—"


def test_format_sync_default_readonly():
    point = {"readWrite": "r"}
    assert format_sync_for_table(point) == "周期 60s"


def test_format_sync_loop_ms_not_round_seconds():
    point = {"readWrite": "r", "sync": [{"strategy": "loop", "param": 1500}]}
    assert format_sync_for_table(point) == "周期 1500ms"
