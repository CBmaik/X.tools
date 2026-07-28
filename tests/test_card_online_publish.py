"""卡片展示 @online_status 发布时间与新鲜度圆点（展开/收起均显示）。"""

from __future__ import annotations

import time
from unittest.mock import MagicMock, patch

from PyQt6.QtWidgets import QApplication, QWidget

from components.card_online_publish_sync import CardOnlinePublishSync
from components.file_card import FileCard
from utils.mqtt_processing.timestamp_manager import ONLINE_STATUS_POINT_KEY
from utils.publish_freshness import (
    DEFAULT_PERIOD_MS,
    FRESHNESS_ABNORMAL,
    FRESHNESS_DELAYED,
    FRESHNESS_NORMAL,
    freshness_dot_hex,
    freshness_level_from_ts,
)

_APP = None


def _qapp() -> QApplication:
    global _APP
    _APP = QApplication.instance() or QApplication([])
    return _APP


def test_file_card_online_publish_label_format_and_height():
    _qapp()
    parent = QWidget()
    parent.show()
    card = FileCard(parent, file_name="电暖炉", points_count=1, full_file_name="电暖炉.db")
    card.resize(320, 100)
    card.show()
    _qapp().processEvents()

    assert card.height() == 100
    assert not card.online_publish_row.isVisible()

    # 有 ts 即显示（不再依赖收起 mode）
    card.set_online_publish_ts(1_721_200_000_000)
    assert card.online_publish_row.isVisible()
    assert card._online_publish_dot.isVisible()
    text = card.online_publish_label.toolTip() or card.online_publish_label.text()
    assert text.startswith("发布时间：")
    # 卡片发布时间带毫秒：MM-DD HH:MM:SS.mmm
    body = text.split("：", 1)[-1]
    assert "." in body
    assert len(body.split(".")[-1]) == 3
    assert card.height() == 100

    card.set_online_publish_mode(False)
    assert not card.online_publish_row.isVisible()
    assert card.height() == 100


def test_file_card_online_publish_hides_without_ts():
    _qapp()
    card = FileCard(None, file_name="电暖炉", points_count=1, full_file_name="电暖炉.db")
    card.show()
    _qapp().processEvents()
    card.set_online_publish_ts(0)
    assert not card.online_publish_row.isVisible()


def test_file_card_freshness_dot_matches_helper():
    _qapp()
    card = FileCard(None, file_name="电暖炉", points_count=1, full_file_name="电暖炉.db")
    card.show()
    now = time.time()
    # NORMAL: 30s ago, T=60s
    ts_ms = int((now - 30) * 1000)
    card.set_online_publish_ts(ts_ms, period_ms=DEFAULT_PERIOD_MS)
    assert card.online_publish_row.isVisible()
    level = freshness_level_from_ts(ts_ms, period_ms=DEFAULT_PERIOD_MS, now=now)
    assert level == FRESHNESS_NORMAL
    assert card._online_publish_level == FRESHNESS_NORMAL
    assert card._online_publish_dot_hex == freshness_dot_hex(FRESHNESS_NORMAL)

    # DELAYED: 120s ago
    ts_ms = int((now - 120) * 1000)
    card.set_online_publish_ts(ts_ms, period_ms=DEFAULT_PERIOD_MS)
    assert card._online_publish_level == FRESHNESS_DELAYED
    assert card._online_publish_dot_hex == freshness_dot_hex(FRESHNESS_DELAYED)

    # ABNORMAL: 300s ago
    ts_ms = int((now - 300) * 1000)
    card.set_online_publish_ts(ts_ms, period_ms=DEFAULT_PERIOD_MS)
    assert card._online_publish_level == FRESHNESS_ABNORMAL
    assert card._online_publish_dot_hex == freshness_dot_hex(FRESHNESS_ABNORMAL)


def test_online_publish_sync_batch_updates_visible_card():
    _qapp()
    card_list = MagicMock()
    card_list.data_manager.tab_title = "天枢"
    card_list.items = [("电暖炉.db", 1, 0, 0, "abc", "", False, 2)]
    card_list.visible_items = [0]
    card = FileCard(None, file_name="电暖炉", points_count=1, full_file_name="电暖炉.db")
    card.show()
    _qapp().processEvents()
    card_list.item_widgets = {0: card}

    sync = CardOnlinePublishSync(card_list)
    with patch.object(sync, "hydrate_all_items"):
        sync.set_enabled(True)
    assert sync.enabled

    with patch(
        "utils.tab_device_paths.resolve_file_name_from_path",
        return_value="电暖炉.db",
    ), patch(
        "utils.mqtt.device_source_sync.resolve_tab_title_from_device_path",
        return_value="天枢",
    ):
        sync._on_publish_batch(
            r"C:\x\MessageBody\天枢\电暖炉.db",
            {ONLINE_STATUS_POINT_KEY: {"publish_val": "1", "ts": 1_721_200_001_000}},
            "point",
        )

    assert sync._cache.get("电暖炉.db")[0] == 1_721_200_001_000
    assert card.online_publish_row.isVisible()
    tip = card.online_publish_label.toolTip()
    assert tip.startswith("发布时间：")
    assert card._online_publish_dot.isVisible()
    assert card.height() == 100

    # set_enabled(False) 仍可强制隐藏（tear-down）
    sync.set_enabled(False)
    assert not card.online_publish_row.isVisible()


def test_collapse_manager_keeps_online_publish_on_expand():
    from utils.right_panel_collapse_manager import RightPanelCollapseManager

    mw = MagicMock()
    card_list = MagicMock()
    lcm = MagicMock()
    lcm.file_card_list = card_list
    mw.left_container_manager = lcm

    rpc = RightPanelCollapseManager(mw)
    rpc._set_collapsed_online_publish(True)
    card_list.set_collapsed_online_publish.assert_called_with(True)
    # 展开路径传入 False 时仍确保常开
    rpc._set_collapsed_online_publish(False)
    card_list.set_collapsed_online_publish.assert_called_with(True)


def test_file_card_freshness_updates_as_time_passes():
    """同一 ts：随时间从 NORMAL → DELAYED → ABNORMAL（对齐测点表）。"""
    _qapp()
    card = FileCard(None, file_name="电暖炉", points_count=1, full_file_name="电暖炉.db")
    card.show()
    _qapp().processEvents()

    base_ts = 1_700_000_000  # seconds
    ts_ms = base_ts * 1000
    card.set_online_publish_ts(ts_ms, period_ms=DEFAULT_PERIOD_MS)

    with patch("utils.publish_freshness.time.time", return_value=base_ts + 30):
        card.refresh_online_publish_freshness()
    assert card._online_publish_level == FRESHNESS_NORMAL
    assert card._online_publish_dot_hex == freshness_dot_hex(FRESHNESS_NORMAL)

    with patch("utils.publish_freshness.time.time", return_value=base_ts + 120):
        card.refresh_online_publish_freshness()
    assert card._online_publish_level == FRESHNESS_DELAYED
    assert card._online_publish_dot_hex == freshness_dot_hex(FRESHNESS_DELAYED)

    with patch("utils.publish_freshness.time.time", return_value=base_ts + 300):
        card.refresh_online_publish_freshness()
    assert card._online_publish_level == FRESHNESS_ABNORMAL
    assert card._online_publish_dot_hex == freshness_dot_hex(FRESHNESS_ABNORMAL)


def test_online_publish_sync_freshness_tick_updates_visible_card():
    _qapp()
    card_list = MagicMock()
    card_list.data_manager.tab_title = "天枢"
    card_list.items = [("电暖炉.db", 1, 0, 0, "abc", "", False, 2)]
    card_list.visible_items = [0]
    card = FileCard(None, file_name="电暖炉", points_count=1, full_file_name="电暖炉.db")
    card.show()
    _qapp().processEvents()
    card_list.item_widgets = {0: card}

    sync = CardOnlinePublishSync(card_list)
    with patch.object(sync, "hydrate_all_items"):
        sync.set_enabled(True)
    assert sync._freshness_timer.isActive()

    base_ts = 1_700_000_000
    card.set_online_publish_ts(base_ts * 1000, period_ms=DEFAULT_PERIOD_MS)
    with patch("utils.publish_freshness.time.time", return_value=base_ts + 30):
        sync.refresh_visible_freshness()
    assert card._online_publish_level == FRESHNESS_NORMAL

    with patch("utils.publish_freshness.time.time", return_value=base_ts + 120):
        sync.refresh_visible_freshness()
    assert card._online_publish_level == FRESHNESS_DELAYED

    sync.set_enabled(False)
    assert not sync._freshness_timer.isActive()


def test_file_card_freshness_skip_noop_ui():
    """等级未变时 refresh 不触发 setText / set_color。"""
    _qapp()
    card = FileCard(None, file_name="电暖炉", points_count=1, full_file_name="电暖炉.db")
    card.show()
    _qapp().processEvents()

    base_ts = 1_700_000_000
    with patch("utils.publish_freshness.time.time", return_value=base_ts + 30):
        card.set_online_publish_ts(base_ts * 1000, period_ms=DEFAULT_PERIOD_MS)
    assert card._online_publish_level == FRESHNESS_NORMAL

    with patch("utils.publish_freshness.time.time", return_value=base_ts + 30), patch.object(
        card.online_publish_label, "setText"
    ) as set_text, patch.object(
        card._online_publish_dot, "set_color"
    ) as set_color:
        card.refresh_online_publish_freshness()
        set_text.assert_not_called()
        set_color.assert_not_called()


def test_async_hydrate_applies_cache_and_visible_card():
    _qapp()
    card_list = MagicMock()
    card_list.data_manager.tab_title = "天枢"
    card_list.items = [("电暖炉.db", 1, 0, 0, "abc", "", False, 2)]
    card_list.visible_items = [0]
    card = FileCard(None, file_name="电暖炉", points_count=1, full_file_name="电暖炉.db")
    card.show()
    _qapp().processEvents()
    card_list.item_widgets = {0: card}

    sync = CardOnlinePublishSync(card_list)
    sync._enabled = True
    gen = sync._hydrate_gen
    sync._apply_hydrate_result(
        gen,
        {
            "success": True,
            "data": {"电暖炉.db": {"publish_val": "1", "ts": 1_721_200_001_000}},
            "error": None,
        },
    )
    assert sync._cache.get("电暖炉.db")[0] == 1_721_200_001_000
    assert card.online_publish_row.isVisible()


def test_async_hydrate_stale_generation_ignored():
    _qapp()
    card_list = MagicMock()
    card_list.data_manager.tab_title = "天枢"
    card_list.items = []
    card_list.visible_items = []
    card_list.item_widgets = {}

    sync = CardOnlinePublishSync(card_list)
    sync._enabled = True
    stale_gen = sync._hydrate_gen
    sync.clear_cache()  # bumps generation
    sync._apply_hydrate_result(
        stale_gen,
        {
            "success": True,
            "data": {"电暖炉.db": {"publish_val": "1", "ts": 1_721_200_001_000}},
            "error": None,
        },
    )
    assert "电暖炉.db" not in sync._cache


def test_apply_to_card_does_not_sync_hydrate_on_miss():
    _qapp()
    card_list = MagicMock()
    card_list.data_manager.tab_title = "天枢"
    card_list.items = [("电暖炉.db", 1)]
    card_list.visible_items = [0]
    card = FileCard(None, file_name="电暖炉", points_count=1, full_file_name="电暖炉.db")
    card.show()
    _qapp().processEvents()
    card_list.item_widgets = {0: card}

    sync = CardOnlinePublishSync(card_list)
    sync._enabled = True
    with patch(
        "utils.publish_read_service.get_point_latest_batch"
    ) as mock_batch:
        sync.apply_to_card(card, "电暖炉.db")
        mock_batch.assert_not_called()
    assert not card.online_publish_row.isVisible()
