"""事件发布值不得从测点分区 / 共享倒排索引串读。"""

from unittest.mock import MagicMock, patch

from utils.publish_scope import PublishScope


def test_shared_index_registry_partitions_by_data_type():
    from components.table.shared.shared_index_registry import SharedIndexRegistry

    # 独立实例，避免污染全局单例
    registry = object.__new__(SharedIndexRegistry)
    registry._entries = {}

    point_idx = registry.acquire("tab", "dev.db", "point")
    event_idx = registry.acquire("tab", "dev.db", "event")
    point_again = registry.acquire("tab", "dev.db", "point")

    assert point_idx is not event_idx
    assert point_idx is point_again
    assert registry.get_entry_count() == 2

    registry.release("tab", "dev.db", "point")
    registry.release("tab", "dev.db", "point")
    assert registry.get_entry_count() == 1
    registry.release("tab", "dev.db", "event")
    assert registry.get_entry_count() == 0


def test_inverted_index_build_respects_data_type():
    from components.table.cache.inverted_index_manager import InvertedIndexManager

    mgr = InvertedIndexManager(ttl=60, max_keys=100)
    messages = [
        {
            "message": {
                "data": {
                    "devs": [
                        {
                            "points": [{"key": "shared", "val": "from-point", "ts": 1}],
                            "event": [
                                {
                                    "outParams": [
                                        {"key": "shared", "val": "from-event", "ts": 2}
                                    ]
                                }
                            ],
                        }
                    ]
                }
            }
        }
    ]

    mgr.build_index(messages, data_type="point")
    point_hit = mgr.get_keys(["shared"], confidence_threshold=1)
    assert point_hit["shared"]["publish_val"] == "from-point"

    mgr.build_index(messages, data_type="event")
    event_hit = mgr.get_keys(["shared"], confidence_threshold=1)
    assert event_hit["shared"]["publish_val"] == "from-event"


def test_event_fetch_publish_batch_does_not_fallback_to_query_engine():
    from components.table.points_table_data_fetcher import PointsTableDataFetcher

    table = MagicMock()
    table.is_event_data = True
    table.is_service_data = False
    table.tab_title = "tab"
    table.file_name = "dev.db"
    table.file_path = r"MessageBody\tab\dev.db"

    fetcher = PointsTableDataFetcher.__new__(PointsTableDataFetcher)
    fetcher.table = table
    fetcher._fetch_publish_batch_fallback = MagicMock(
        return_value={"shared": {"publish_val": "point-leak", "ts": 1}}
    )

    scope = PublishScope.from_parts("tab", "dev.db", data_type="event")
    with patch.object(fetcher, "_resolve_scope", return_value=scope):
        with patch(
            "components.table.publish_hydrator.global_publish_hydrator.get_batch_from_cache",
            return_value={},
        ):
            with patch(
                "utils.publish_read_service.has_point_latest_data", return_value=False
            ):
                result = fetcher.fetch_publish_batch_direct(["shared"])

    assert result == {}
    fetcher._fetch_publish_batch_fallback.assert_not_called()


def test_store_message_string_opt2_writes_event_partition(tmp_path):
    from utils.tab_publish_store import TabPublishStore

    tab_title = "opt2_str_tab"
    messagebody = tmp_path / "MessageBody"
    (messagebody / tab_title).mkdir(parents=True)
    TabPublishStore.drop_tab(tab_title)

    message = {
        "opt": "2",
        "data": {
            "devs": [
                {
                    "points": [{"key": "shared", "val": "from-points", "ts": 1}],
                    "event": [
                        {
                            "ts": 10,
                            "outParams": [
                                {"key": "shared", "val": "from-event", "ts": 11}
                            ],
                        }
                    ],
                }
            ]
        },
    }

    with patch(
        "utils.path_manager.global_path_manager.get_messagebody_path",
        return_value=str(messagebody),
    ):
        store = TabPublishStore.for_tab(tab_title)
        store.store_message("device.db", "dev1", message)

        event_batch = store.get_point_latest_batch(
            "device.db", ["shared"], data_type="event"
        )
        point_batch = store.get_point_latest_batch(
            "device.db", ["shared"], data_type="point"
        )

    assert event_batch["shared"]["publish_val"] == "from-event"
    assert "shared" not in point_batch or not point_batch["shared"].get("publish_val")


def test_extract_points_accepts_string_opt2():
    from utils.db_store_mixin import DBStoreMixin

    mixin = DBStoreMixin()
    message = {
        "opt": "2",
        "data": {
            "devs": [
                {
                    "points": [{"key": "p1", "val": "skip", "ts": 1}],
                    "event": [
                        {
                            "ts": 10,
                            "outParams": [{"key": "e1", "val": "evt", "ts": 11}],
                        }
                    ],
                }
            ]
        },
    }
    rows = mixin._extract_points_from_message(message)
    assert rows == [{"key": "e1", "val": "evt", "ts": 11}]
