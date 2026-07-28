"""publish_batch data_type：事件表忽略测点 batch，测点表忽略事件 batch。"""

from unittest.mock import MagicMock

from PyQt6.QtWidgets import QApplication, QWidget

_APP = None


def _qapp():
    global _APP
    _APP = QApplication.instance() or QApplication([])
    return _APP


def _make_table(*, is_event: bool, file_path: str = r"C:\mb\tab\dev.db"):
    table = QWidget()
    table.is_event_data = is_event
    table.is_service_data = False
    table.tab_title = "tab"
    table.file_name = "dev.db"
    table.file_path = file_path
    table.publish_key_row_index = None
    table.get_display_row_count = lambda: 0
    table.get_point_for_display_row = lambda _r: None
    table.extract_publish_key_from_point = lambda _p: None

    store = MagicMock()
    store.apply_batch = MagicMock(return_value=["shared_key"])
    table.publish_snapshot_store = store
    table.points_model = None
    return table, store


def test_bridge_ignores_point_batch_on_event_table():
    _qapp()
    from components.table.publish_display_bridge import PublishDisplayBridge

    table, store = _make_table(is_event=True)
    bridge = PublishDisplayBridge(table)
    try:
        bridge._on_publish_batch(
            table.file_path,
            {"shared_key": {"publish_val": "1", "ts": 100}},
            "point",
        )
        store.apply_batch.assert_not_called()

        bridge._on_publish_batch(
            table.file_path,
            {"shared_key": {"publish_val": "9", "ts": 200}},
            "event",
        )
        store.apply_batch.assert_called_once()
        args = store.apply_batch.call_args[0][0]
        assert args["shared_key"]["publish_val"] == "9"
    finally:
        bridge.cleanup()


def test_bridge_ignores_event_batch_on_point_table():
    _qapp()
    from components.table.publish_display_bridge import PublishDisplayBridge

    table, store = _make_table(is_event=False)
    bridge = PublishDisplayBridge(table)
    try:
        bridge._on_publish_batch(
            table.file_path,
            {"shared_key": {"publish_val": "e", "ts": 1}},
            "event",
        )
        store.apply_batch.assert_not_called()

        bridge._on_publish_batch(
            table.file_path,
            {"shared_key": {"publish_val": "p", "ts": 2}},
            "point",
        )
        store.apply_batch.assert_called_once()
    finally:
        bridge.cleanup()


def test_notify_publish_batch_stores_data_type():
    from utils.data_change_notifier import DataChangeNotifier
    from utils.publish_scope import normalize_publish_data_type

    n = DataChangeNotifier()
    path = r"C:\mb\tab\dev.db"
    n.notify_publish_batch(
        path,
        {"k": {"publish_val": "1", "ts": 10}},
        emit_ui=False,
        data_type="event",
    )
    assert normalize_publish_data_type(n.get_last_publish_data_type()) == "event"
    assert n.get_last_publish_batch(path, data_type="event") == {
        "k": {"publish_val": "1", "ts": 10}
    }
    assert n.get_last_publish_batch(path, data_type="point") == {}


def test_message_parser_event_dtype_ignores_points():
    from components.table.query.message_parser import MessageParser

    messages = [
        {
            "message": {
                "data": {
                    "devs": [
                        {
                            "points": [{"key": "shared", "val": "from_point", "ts": 1}],
                            "event": [
                                {
                                    "outParams": [
                                        {"key": "shared", "val": "from_event", "ts": 2}
                                    ]
                                }
                            ],
                        }
                    ]
                }
            }
        }
    ]
    keys = {"shared"}
    idx, _ = MessageParser.parse_messages_for_keys(
        messages, keys, confidence_threshold=1, data_type="event"
    )
    assert idx["shared"][0] == "from_event"

    idx2, _ = MessageParser.parse_messages_for_keys(
        messages, set(keys), confidence_threshold=1, data_type="point"
    )
    assert idx2["shared"][0] == "from_point"
