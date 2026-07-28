"""canonical format_timestamp 参数化行为。"""

from components.common.data_formatter import format_timestamp


def test_format_timestamp_seconds_and_millis():
    # 2024-07-17 近似：1721200000 秒
    sec = format_timestamp(1_721_200_000)
    assert sec  # 非空
    assert ":" in sec
    ms = format_timestamp(1_721_200_000_000)
    assert ms == sec


def test_format_timestamp_with_ms():
    # 精确到毫秒：1721200000123 → ...00.123
    text = format_timestamp(1_721_200_000_123, with_ms=True)
    assert text.endswith(".123")
    assert len(text.split(".")[-1]) == 3
    plain = format_timestamp(1_721_200_000_123)
    assert plain == text.rsplit(".", 1)[0]


def test_format_timestamp_empty_and_zero():
    assert format_timestamp(None) == ""
    assert format_timestamp("") == ""
    assert format_timestamp(0) == ""
    assert format_timestamp(0, zero="-") == "-"


def test_format_timestamp_assume_ms_and_on_error():
    # assume_ms=True：始终 /1000（与 PointDetailDialog 旧语义一致）
    a = format_timestamp(1_721_200_000_000, assume_ms=True)
    b = format_timestamp(1_721_200_000, assume_ms=True)
    assert a != b  # 秒值被误当毫秒
    assert format_timestamp("bad", on_error="str") == "bad"
    assert format_timestamp("bad", on_error="empty") == ""
