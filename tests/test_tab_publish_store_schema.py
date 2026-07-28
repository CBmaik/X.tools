"""TabPublishStore schema 修复与 ON CONFLICT upsert 回归测试。"""

from __future__ import annotations

import os
import sqlite3
from types import SimpleNamespace
from unittest.mock import patch

from utils.db_store_mixin import DBStoreMixin
from utils.publish_scope import PublishScope
from utils.tab_publish_store import SCHEMA_VERSION, TabPublishStore, _POINT_LATEST_PK


def _create_broken_publish_db(db_path: str) -> None:
    """模拟不完整升级：已有 data_type 列，但 PK 仍是 (file_name, point_key)。"""
    os.makedirs(os.path.dirname(db_path), exist_ok=True)
    conn = sqlite3.connect(db_path)
    try:
        conn.executescript(
            """
            CREATE TABLE schema_meta (
                key TEXT PRIMARY KEY,
                value TEXT
            );
            INSERT INTO schema_meta (key, value) VALUES ('version', '2');

            CREATE TABLE point_latest (
                file_name TEXT NOT NULL,
                point_key TEXT NOT NULL,
                publish_val TEXT NOT NULL DEFAULT '',
                ts INTEGER NOT NULL DEFAULT 0,
                message_id INTEGER,
                data_type TEXT NOT NULL DEFAULT 'point',
                PRIMARY KEY (file_name, point_key)
            );
            CREATE INDEX idx_point_latest_file ON point_latest (file_name, data_type);

            CREATE TABLE point_history (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                file_name TEXT NOT NULL,
                point_key TEXT NOT NULL,
                publish_val TEXT NOT NULL DEFAULT '',
                ts INTEGER NOT NULL DEFAULT 0,
                message_id INTEGER,
                data_type TEXT NOT NULL DEFAULT 'point'
            );
            CREATE INDEX idx_point_history_lookup
            ON point_history (file_name, data_type, point_key, ts DESC);

            CREATE TABLE mqtt_messages (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                file_name TEXT NOT NULL,
                dev_key TEXT NOT NULL,
                message TEXT NOT NULL,
                publish_time TIMESTAMP DEFAULT CURRENT_TIMESTAMP
            );

            INSERT INTO point_latest (
                file_name, point_key, publish_val, ts, message_id, data_type
            ) VALUES ('device.db', 'shared.key', 'old', 100, 1, 'point');
            """
        )
        conn.commit()
    finally:
        conn.close()


def _pk_columns(db_path: str) -> tuple[str, ...]:
    conn = sqlite3.connect(db_path)
    try:
        cur = conn.cursor()
        cur.execute("PRAGMA index_list(point_latest)")
        for idx in cur.fetchall():
            if len(idx) >= 4 and idx[3] == "pk":
                cur.execute(f"PRAGMA index_info({idx[1]})")
                infos = sorted(cur.fetchall(), key=lambda row: row[0])
                return tuple(info[2] for info in infos)
        return ()
    finally:
        conn.close()


def _schema_version(db_path: str) -> str:
    conn = sqlite3.connect(db_path)
    try:
        row = conn.execute(
            "SELECT value FROM schema_meta WHERE key = 'version'"
        ).fetchone()
        return str(row[0]) if row else ""
    finally:
        conn.close()


class TestTabPublishStoreSchemaRepair:
    def test_repairs_incomplete_alter_and_upserts(self, tmp_path):
        tab_title = "schema_repair_tab"
        messagebody = tmp_path / "MessageBody"
        tab_dir = messagebody / tab_title
        tab_dir.mkdir(parents=True)
        db_path = tab_dir / "publish.db"
        _create_broken_publish_db(str(db_path))

        assert _pk_columns(str(db_path)) == ("file_name", "point_key")

        TabPublishStore.drop_tab(tab_title)
        with patch(
            "utils.path_manager.global_path_manager.get_messagebody_path",
            return_value=str(messagebody),
        ), patch(
            "utils.tab_publish_store._extract_points_from_message",
            return_value=[{"key": "shared.key", "val": "new", "ts": 200}],
        ):
            store = TabPublishStore.for_tab(tab_title)
            assert store.db_path == str(db_path)
            store.ensure_schema()

            assert _pk_columns(str(db_path)) == _POINT_LATEST_PK
            assert _schema_version(str(db_path)) == SCHEMA_VERSION

            store.store_message(
                "device.db",
                "dev1",
                {"opt": 1, "data": {"devs": []}},
            )
            store.store_message(
                "device.db",
                "dev1",
                {"opt": 2, "data": {"devs": []}},
            )

        conn = sqlite3.connect(str(db_path))
        try:
            rows = conn.execute(
                """
                SELECT data_type, publish_val, ts
                FROM point_latest
                WHERE file_name = ? AND point_key = ?
                ORDER BY data_type
                """,
                ("device.db", "shared.key"),
            ).fetchall()
            assert rows == [
                ("event", "new", 200),
                ("point", "new", 200),
            ]
            msg_count = conn.execute("SELECT COUNT(*) FROM mqtt_messages").fetchone()[0]
            assert msg_count == 2
        finally:
            conn.close()
            TabPublishStore.drop_tab(tab_title)


class TestPublishDataTypeIsolation:
    def test_batch_read_isolates_point_and_event(self, tmp_path):
        tab_title = "datatype_isolation_tab"
        messagebody = tmp_path / "MessageBody"
        (messagebody / tab_title).mkdir(parents=True)
        TabPublishStore.drop_tab(tab_title)

        with patch(
            "utils.path_manager.global_path_manager.get_messagebody_path",
            return_value=str(messagebody),
        ):
            store = TabPublishStore.for_tab(tab_title)
            with patch(
                "utils.tab_publish_store._extract_points_from_message",
                return_value=[{"key": "shared.key", "val": "p-val", "ts": 100}],
            ):
                store.store_message(
                    "device.db", "dev1", {"opt": 1, "data": {"devs": []}}
                )
            with patch(
                "utils.tab_publish_store._extract_points_from_message",
                return_value=[{"key": "shared.key", "val": "e-val", "ts": 200}],
            ):
                store.store_message(
                    "device.db", "dev1", {"opt": 2, "data": {"devs": []}}
                )

            point_batch = store.get_point_latest_batch(
                "device.db", ["shared.key"], data_type="point"
            )
            event_batch = store.get_point_latest_batch(
                "device.db", ["shared.key"], data_type="event"
            )
            assert point_batch["shared.key"]["publish_val"] == "p-val"
            assert event_batch["shared.key"]["publish_val"] == "e-val"

            point_scope = PublishScope.from_parts(
                tab_title, "device.db", data_type="point"
            )
            event_scope = PublishScope.from_parts(
                tab_title, "device.db", data_type="event"
            )
            from utils import publish_read_service as prs

            with patch.object(prs, "_global_read_enabled", return_value=False):
                assert (
                    prs.get_point_latest_batch(point_scope, ["shared.key"])[
                        "shared.key"
                    ]["publish_val"]
                    == "p-val"
                )
                assert (
                    prs.get_point_latest_batch(event_scope, ["shared.key"])[
                        "shared.key"
                    ]["publish_val"]
                    == "e-val"
                )

        TabPublishStore.drop_tab(tab_title)

    def test_from_table_maps_event_and_service(self):
        event_table = SimpleNamespace(
            tab_title="t",
            file_name="d.db",
            file_path=None,
            is_event_data=True,
            is_service_data=False,
        )
        service_table = SimpleNamespace(
            tab_title="t",
            file_name="d.db",
            file_path=None,
            is_event_data=False,
            is_service_data=True,
        )
        point_table = SimpleNamespace(
            tab_title="t",
            file_name="d.db",
            file_path=None,
            is_event_data=False,
            is_service_data=False,
        )
        with patch(
            "utils.path_manager.global_path_manager.get_messagebody_path",
            return_value="C:\\mb",
        ):
            assert PublishScope.from_table(event_table).data_type == "event"
            assert PublishScope.from_table(service_table).data_type == "service"
            assert PublishScope.from_table(point_table).data_type == "point"

    def test_extract_by_opt_ignores_other_payload(self):
        mixin = DBStoreMixin.__new__(DBStoreMixin)
        message = {
            "opt": 2,
            "data": {
                "devs": [
                    {
                        "points": [{"key": "p1", "val": "should-skip", "ts": 1}],
                        "event": [
                            {
                                "ts": 10,
                                "outParams": [
                                    {"key": "shared.key", "val": "evt", "ts": 11}
                                ],
                            }
                        ],
                    }
                ]
            },
        }
        rows = mixin._extract_points_from_message(message)
        assert rows == [{"key": "shared.key", "val": "evt", "ts": 11}]

        point_msg = {
            "opt": 1,
            "data": {
                "devs": [
                    {
                        "points": [{"key": "p1", "val": "pv", "ts": 2}],
                        "event": [
                            {
                                "outParams": [
                                    {"key": "shared.key", "val": "should-skip"}
                                ]
                            }
                        ],
                    }
                ]
            },
        }
        rows = mixin._extract_points_from_message(point_msg)
        assert rows == [{"key": "p1", "val": "pv", "ts": 2}]

    def test_opt2_store_does_not_write_points_payload(self, tmp_path):
        tab_title = "opt2_extract_tab"
        messagebody = tmp_path / "MessageBody"
        (messagebody / tab_title).mkdir(parents=True)
        TabPublishStore.drop_tab(tab_title)

        message = {
            "opt": 2,
            "data": {
                "devs": [
                    {
                        "points": [{"key": "p1", "val": "from-points", "ts": 1}],
                        "event": [
                            {
                                "ts": 20,
                                "outParams": [
                                    {"key": "shared.key", "val": "from-event", "ts": 21}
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

            event_rows = store.get_point_latest_for_file(
                "device.db", data_type="event"
            )
            point_rows = store.get_point_latest_for_file(
                "device.db", data_type="point"
            )
            assert {r["point_key"]: r["publish_val"] for r in event_rows} == {
                "shared.key": "from-event"
            }
            assert point_rows == []

        TabPublishStore.drop_tab(tab_title)
