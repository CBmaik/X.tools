"""复制设备时清理孤儿 points，避免 UNIQUE(device_id, key) 冲突。"""

from __future__ import annotations

from unittest.mock import patch

import pytest


@pytest.fixture
def tab_with_orphan(tmp_path):
    tab = "clone_orphan_tab"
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
                cur = conn.execute(
                    "INSERT INTO devices (file_name, dev_key, dev_sn, ctime, mtime) "
                    "VALUES (?, ?, ?, 1, 1)",
                    ("src.db", "k1", "sn1"),
                )
                src_id = int(cur.lastrowid)
                conn.execute(
                    "INSERT INTO points (device_id, _name, key, val) VALUES (?, ?, ?, ?)",
                    (src_id, "在线", "@online_status", "1"),
                )
                conn.execute(
                    "INSERT INTO points (device_id, _name, key, val) VALUES (?, ?, ?, ?)",
                    (src_id, "A", "la", "0"),
                )
                conn.commit()
                # 孤儿落在下一个 AUTOINCREMENT id 上（复现 UNIQUE(device_id,key)）
                next_id = src_id + 1
                conn.execute("PRAGMA foreign_keys=OFF")
                conn.execute(
                    "INSERT INTO points (device_id, _name, key, val) VALUES (?, ?, ?, ?)",
                    (next_id, "在线", "@online_status", "1"),
                )
                conn.commit()
                conn.execute("PRAGMA foreign_keys=ON")

        yield tab
        TabDeviceStore.drop_tab(tab)


def test_clone_succeeds_despite_orphan_points(tab_with_orphan):
    tab = tab_with_orphan
    from utils.tab_device_service import TabDeviceService
    from utils.tab_device_store import TabDeviceStore

    path = TabDeviceService.clone_device(tab, "src.db")
    assert path
    assert TabDeviceService.device_exists(tab, "src-副本.db")

    store = TabDeviceStore.for_tab(tab)
    with store.connection() as conn:
        orphans = conn.execute(
            "SELECT COUNT(*) FROM points WHERE device_id NOT IN (SELECT id FROM devices)"
        ).fetchone()[0]
        assert orphans == 0
        dst = conn.execute(
            "SELECT id FROM devices WHERE file_name=?", ("src-副本.db",)
        ).fetchone()
        assert dst is not None
        keys = [
            r[0]
            for r in conn.execute(
                "SELECT key FROM points WHERE device_id=? ORDER BY key",
                (int(dst["id"]),),
            ).fetchall()
        ]
    assert "@online_status" in keys
    assert "la" in keys


def test_cleanup_orphan_rows(tab_with_orphan):
    tab = tab_with_orphan
    from utils.tab_device_store import TabDeviceStore

    store = TabDeviceStore.for_tab(tab)
    removed = store.cleanup_orphan_rows()
    assert removed >= 1
    with store.connection() as conn:
        orphans = conn.execute(
            "SELECT COUNT(*) FROM points WHERE device_id NOT IN (SELECT id FROM devices)"
        ).fetchone()[0]
    assert orphans == 0
