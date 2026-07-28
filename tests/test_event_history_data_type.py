"""事件历史抽屉必须按 data_type=event 读取，不得默认测点分区。"""

from unittest.mock import MagicMock, patch

from utils.publish_scope import PublishScope


def test_async_load_history_uses_event_data_type():
    from utils.async_task import AsyncLoadHistoryTask

    signal = MagicMock()
    task = AsyncLoadHistoryTask(
        "tab",
        "dev.db",
        "Err_GridUnderFreq",
        signal,
        data_type="event",
    )

    captured = {}

    def _collect(scope, point_key, **kwargs):
        captured["scope"] = scope
        captured["point_key"] = point_key
        return [{"val": "evt-only", "ts": 100}]

    with patch(
        "utils.publish_read_service.collect_point_history_series",
        side_effect=_collect,
    ):
        task._run()

    assert captured["scope"].data_type == "event"
    assert captured["point_key"] == "Err_GridUnderFreq"
    signal.history_loaded.emit.assert_called()
    payload = signal.history_loaded.emit.call_args[0][0]
    assert payload["history_data"][0]["val"] == "evt-only"
    assert payload["_filter_key"][-1] == "event"


def test_async_load_history_defaults_to_point():
    from utils.async_task import AsyncLoadHistoryTask

    signal = MagicMock()
    task = AsyncLoadHistoryTask("tab", "dev.db", "k1", signal)
    captured = {}

    def _collect(scope, point_key, **kwargs):
        captured["scope"] = scope
        return []

    with patch(
        "utils.publish_read_service.collect_point_history_series",
        side_effect=_collect,
    ):
        task._run()

    assert captured["scope"].data_type == "point"


def test_event_history_collect_does_not_return_point_rows(tmp_path):
    """同 key 下事件历史不得混入测点分区样本。"""
    from utils.tab_publish_store import TabPublishStore
    from utils import publish_read_service as prs

    tab_title = "hist_iso_tab"
    messagebody = tmp_path / "MessageBody"
    (messagebody / tab_title).mkdir(parents=True)
    TabPublishStore.drop_tab(tab_title)

    point_msg = {
        "opt": 1,
        "data": {
            "devs": [
                {"points": [{"key": "shared", "val": "point-1", "ts": 1000}]}
            ]
        },
    }
    event_msg = {
        "opt": 2,
        "data": {
            "devs": [
                {
                    "event": [
                        {
                            "ts": 2000,
                            "outParams": [
                                {"key": "shared", "val": "event-9", "ts": 2000}
                            ],
                        }
                    ]
                }
            ]
        },
    }

    with patch(
        "utils.path_manager.global_path_manager.get_messagebody_path",
        return_value=str(messagebody),
    ):
        store = TabPublishStore.for_tab(tab_title)
        store.store_message("device.db", "dev1", point_msg)
        store.store_message("device.db", "dev1", event_msg)

        # 再写几条测点，模拟 dense point history
        for i in range(5):
            store.store_message(
                "device.db",
                "dev1",
                {
                    "opt": 1,
                    "data": {
                        "devs": [
                            {
                                "points": [
                                    {
                                        "key": "shared",
                                        "val": str(i),
                                        "ts": 3000 + i,
                                    }
                                ]
                            }
                        ]
                    },
                },
            )

        event_scope = PublishScope.from_parts(
            tab_title, "device.db", data_type="event"
        )
        point_scope = PublishScope.from_parts(
            tab_title, "device.db", data_type="point"
        )

        with patch.object(prs, "_global_read_enabled", return_value=False):
            event_rows = prs.collect_point_history_series(event_scope, "shared")
            point_rows = prs.collect_point_history_series(point_scope, "shared")

    assert len(event_rows) == 1
    assert event_rows[0]["val"] == "event-9"
    assert len(point_rows) >= 5
    assert all(r["val"] != "event-9" for r in point_rows)


def test_show_point_history_callback_accepts_data_type():
    """page_manager 回调签名需接受 data_type，避免事件点击 TypeError。"""
    import inspect
    from page_manager import PageManager

    # 取闭包内签名较难，改为直接检查 build_history_content / AsyncLoadHistoryTask
    from utils.pages.history_page_creator import HistoryPageCreator
    from utils.async_task import AsyncLoadHistoryTask

    sig = inspect.signature(HistoryPageCreator.build_history_content)
    assert "data_type" in sig.parameters
    sig2 = inspect.signature(AsyncLoadHistoryTask.__init__)
    assert "data_type" in sig2.parameters
    # PageManager 模块级源码约定
    import page_manager as pm

    src = inspect.getsource(pm.PageManager._create_other_page)
    assert "data_type" in src
