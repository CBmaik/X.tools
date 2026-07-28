"""事件/服务发布读不得回退到无 data_type 的全局测点库。"""

from unittest.mock import MagicMock, patch

from utils.publish_scope import PublishScope


def test_event_batch_does_not_merge_global_point_data():
    from utils import publish_read_service as prs

    scope = PublishScope.from_parts("tab", "dev.db", data_type="event")
    store = MagicMock()
    store.get_point_latest_batch.return_value = {}

    gdb = MagicMock()
    gdb.get_point_latest_batch.return_value = {
        "Ala_X": {"publish_val": "1", "ts": 100},
    }

    with patch("utils.tab_publish_store.TabPublishStore.for_tab", return_value=store):
        with patch.object(prs, "_global_read_enabled", return_value=True):
            with patch.object(prs, "_global_db", return_value=gdb):
                batch = prs.get_point_latest_batch(scope, ["Ala_X"])

    assert batch == {}
    gdb.get_point_latest_batch.assert_not_called()


def test_point_batch_still_falls_back_to_global():
    from utils import publish_read_service as prs

    scope = PublishScope.from_parts("tab", "dev.db", data_type="point")
    store = MagicMock()
    store.get_point_latest_batch.return_value = {}

    gdb = MagicMock()
    gdb.get_point_latest_batch.return_value = {
        "Ala_X": {"publish_val": "1", "ts": 100},
    }

    with patch("utils.tab_publish_store.TabPublishStore.for_tab", return_value=store):
        with patch.object(prs, "_global_read_enabled", return_value=True):
            with patch.object(prs, "_global_db", return_value=gdb):
                batch = prs.get_point_latest_batch(scope, ["Ala_X"])

    assert batch["Ala_X"]["publish_val"] == "1"
    gdb.get_point_latest_batch.assert_called()


def test_event_file_hydrate_skips_global_point_rows():
    from utils import publish_read_service as prs

    scope = PublishScope.from_parts("tab", "dev.db", data_type="event")
    store = MagicMock()
    store.get_point_latest_for_file.return_value = []

    gdb = MagicMock()
    gdb.get_point_latest_for_file.return_value = [
        {"point_key": "Ala_X", "publish_val": "1", "ts": 1},
    ]

    with patch("utils.tab_publish_store.TabPublishStore.for_tab", return_value=store):
        with patch.object(prs, "_global_read_enabled", return_value=True):
            with patch.object(prs, "_global_db", return_value=gdb):
                rows = prs.get_point_latest_for_file(scope)

    assert rows == []
    gdb.get_point_latest_for_file.assert_not_called()
