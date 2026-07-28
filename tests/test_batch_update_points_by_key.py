"""按标识符跨设备批量更新测点配置值。"""

from __future__ import annotations

from unittest.mock import patch

import pytest


@pytest.fixture
def tab_store(tmp_path):
    tab = "batch_update_points_tab"
    messagebody = tmp_path / "MessageBody"
    (messagebody / tab).mkdir(parents=True)

    with patch(
        "utils.path_manager.global_path_manager.get_messagebody_path",
        return_value=str(messagebody),
    ):
        from utils.tab_device_store import TabDeviceStore

        TabDeviceStore.drop_tab(tab)
        store = TabDeviceStore.for_tab(tab)
        store.ensure_schema()
        with store.get_write_lock():
            with store.connection() as conn:
                cur = conn.cursor()
                cur.execute(
                    "INSERT INTO devices (file_name, dev_key, dev_sn, ctime, mtime) VALUES (?, ?, ?, 1, 1)",
                    ("a.db", "keyA", "snA"),
                )
                did_a = cur.lastrowid
                cur.execute(
                    "INSERT INTO devices (file_name, dev_key, dev_sn, ctime, mtime) VALUES (?, ?, ?, 1, 1)",
                    ("b.db", "keyB", "snB"),
                )
                did_b = cur.lastrowid
                rows = [
                    (did_a, "点A", "la", "0"),
                    (did_a, "点B", "lb", "keep"),
                    (did_b, "点C", "la", "old"),
                    (did_b, "点D", "lc", "x"),
                ]
                cur.executemany(
                    "INSERT INTO points (device_id, _name, key, val) VALUES (?, ?, ?, ?)",
                    rows,
                )
                conn.commit()
        yield store, tab
        TabDeviceStore.drop_tab(tab)


def test_update_points_val_by_key_updates_all_devices(tab_store):
    store, _tab = tab_store
    assert store.count_points_by_key("la") == 2
    updated = store.update_points_val_by_key("la", "fixed:1")
    assert updated == 2

    with store.connection() as conn:
        rows = conn.execute("SELECT key, val FROM points ORDER BY id").fetchall()
        by_key = {}
        for r in rows:
            by_key.setdefault(str(r["key"]), []).append(str(r["val"]))
    assert by_key["la"] == ["fixed:1", "fixed:1"]
    assert by_key["lb"] == ["keep"]
    assert by_key["lc"] == ["x"]


def test_update_points_val_by_key_empty_or_missing(tab_store):
    store, _tab = tab_store
    assert store.update_points_val_by_key("", "1") == 0
    assert store.update_points_val_by_key("   ", "1") == 0
    assert store.count_points_by_key("no-such-key") == 0
    assert store.update_points_val_by_key("no-such-key", "1") == 0

    with store.connection() as conn:
        lb = conn.execute(
            "SELECT val FROM points WHERE key = ?", ("lb",)
        ).fetchone()
    assert str(lb["val"]) == "keep"


def test_list_distinct_point_keys(tab_store):
    store, _tab = tab_store
    keys = store.list_distinct_point_keys()
    assert keys == ["la", "lb", "lc"]


def test_single_select_selector_keeps_one_value():
    from PyQt6.QtWidgets import QApplication
    import sys

    app = QApplication.instance() or QApplication(sys.argv)
    assert app is not None

    from components.service_points_multi_selector import ServicePointsMultiSelector

    sel = ServicePointsMultiSelector(single_select=True)
    sel.set_options(["la", "lb", "lc"])
    sel.set_value("la")
    assert sel.get_value() == "la"
    sel.set_value("lc")
    assert sel.get_value() == "lc"
    sel.set_value("")
    assert sel.get_value() == ""
