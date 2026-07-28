"""Tab 级 devices.db 存储引擎：schema、连接池、元数据。"""

from __future__ import annotations

import os
import sqlite3
import threading
from contextlib import contextmanager
from typing import Iterator

from utils.db_connection_pool import ConnectionPool
from utils.tab_device_paths import get_tab_devices_db_path
from utils.logger import global_logger
from utils.path_manager import global_path_manager

SCHEMA_VERSION = "2"


class TabDeviceStore:
    """每个 Tab 一个 devices.db，带连接池与 schema 管理。"""

    _instances: dict[str, "TabDeviceStore"] = {}
    _instances_lock = threading.Lock()

    def __init__(self, tab_title: str):
        self.tab_title = str(tab_title or "").strip()
        self.db_path = get_tab_devices_db_path(self.tab_title)
        self._pool: ConnectionPool | None = None
        self._pool_lock = threading.Lock()
        self._write_lock = threading.RLock()
        self._schema_ready = False
        self._schema_lock = threading.Lock()

    @classmethod
    def for_tab(cls, tab_title: str) -> "TabDeviceStore":
        key = str(tab_title or "").strip()
        if not key:
            raise ValueError("tab_title 不能为空")
        with cls._instances_lock:
            store = cls._instances.get(key)
            if store is None:
                store = TabDeviceStore(key)
                cls._instances[key] = store
            return store

    @classmethod
    def drop_tab(cls, tab_title: str) -> None:
        key = str(tab_title or "").strip()
        with cls._instances_lock:
            store = cls._instances.pop(key, None)
        if store and store._pool:
            store._pool.close_all()

    def get_write_lock(self) -> threading.RLock:
        return self._write_lock

    def _ensure_pool(self) -> ConnectionPool:
        with self._pool_lock:
            if self._pool is None:
                tab_folder = os.path.dirname(self.db_path)
                global_path_manager.ensure_directory(tab_folder)
                self._pool = ConnectionPool(self.db_path, max_connections=5, connection_timeout=30)
            return self._pool

    def ensure_schema(self) -> None:
        with self._schema_lock:
            if self._schema_ready and os.path.isfile(self.db_path):
                pool = self._ensure_pool()
                conn = pool.get_connection()
                if conn:
                    try:
                        if TabDeviceStore._schema_is_complete(conn):
                            return
                    finally:
                        pool.return_connection(conn)
                self._schema_ready = False

            pool = self._ensure_pool()
            conn = pool.get_connection()
            if not conn:
                raise RuntimeError(f"无法初始化 Tab 设备库: {self.db_path}")
            try:
                self._init_schema(conn)
                conn.commit()
                if not TabDeviceStore._schema_is_complete(conn):
                    raise RuntimeError(
                        f"Tab 设备库 schema 不完整: {self.db_path}"
                    )
                self._schema_ready = True
            finally:
                pool.return_connection(conn)

    @staticmethod
    def _schema_is_complete(conn: sqlite3.Connection) -> bool:
        row = conn.execute(
            """
            SELECT 1 FROM sqlite_master
            WHERE type = 'table' AND name = 'device_stats'
            LIMIT 1
            """
        ).fetchone()
        return row is not None

    @contextmanager
    def connection(self) -> Iterator[sqlite3.Connection]:
        self.ensure_schema()
        pool = self._ensure_pool()
        conn = pool.get_connection()
        if not conn:
            raise RuntimeError(f"无法获取 Tab 设备库连接: {self.db_path}")
        try:
            yield conn
        finally:
            pool.return_connection(conn)

    @staticmethod
    def _init_schema(conn: sqlite3.Connection) -> None:
        cursor = conn.cursor()

        cursor.execute(
            """
            CREATE TABLE IF NOT EXISTS schema_meta (
                key TEXT PRIMARY KEY,
                value TEXT
            )
            """
        )
        cursor.execute(
            "INSERT OR IGNORE INTO schema_meta (key, value) VALUES ('version', ?)",
            ("0",),
        )

        cursor.execute("SELECT value FROM schema_meta WHERE key = 'version'")
        row = cursor.fetchone()
        current_version = row["value"] if row else "0"

        if current_version < SCHEMA_VERSION:
            TabDeviceStore._migrate_v1_devices_table(conn)

        cursor.execute(
            """
            CREATE TABLE IF NOT EXISTS devices (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                file_name TEXT NOT NULL UNIQUE,
                dev_key TEXT DEFAULT '',
                dev_sn TEXT DEFAULT '',
                is_disabled INTEGER DEFAULT 0,
                ctime REAL,
                mtime REAL
            )
            """
        )
        cursor.execute("CREATE INDEX IF NOT EXISTS idx_devices_dev_key ON devices(dev_key)")
        cursor.execute("CREATE INDEX IF NOT EXISTS idx_devices_file_name ON devices(file_name)")

        TabDeviceStore._ensure_all_device_tables(conn)

        cursor.execute(
            "UPDATE schema_meta SET value = ? WHERE key = 'version'",
            (SCHEMA_VERSION,),
        )
        cursor.execute(
            "INSERT OR IGNORE INTO schema_meta (key, value) VALUES ('version', ?)",
            (SCHEMA_VERSION,),
        )

    @staticmethod
    def _migrate_v1_devices_table(conn: sqlite3.Connection) -> None:
        """v1→v2：仅迁移 devices 表结构（rename 路径）。"""
        cursor = conn.cursor()
        cursor.execute("SELECT name FROM sqlite_master WHERE type='table' AND name='devices'")
        if not cursor.fetchone():
            return

        try:
            cursor.execute(
                """
                CREATE TABLE devices_new (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    file_name TEXT NOT NULL UNIQUE,
                    dev_key TEXT DEFAULT '',
                    dev_sn TEXT DEFAULT '',
                    is_disabled INTEGER DEFAULT 0,
                    ctime REAL,
                    mtime REAL
                )
                """
            )
            cursor.execute(
                """
                INSERT INTO devices_new (file_name, dev_key, dev_sn, is_disabled, ctime, mtime)
                SELECT file_name, dev_key, dev_sn, is_disabled, ctime, mtime FROM devices
                """
            )
            cursor.execute("DROP TABLE devices")
            cursor.execute("ALTER TABLE devices_new RENAME TO devices")
            cursor.execute("CREATE INDEX IF NOT EXISTS idx_devices_dev_key ON devices(dev_key)")
            cursor.execute("CREATE INDEX IF NOT EXISTS idx_devices_file_name ON devices(file_name)")
            global_logger.info("数据库 schema 从 v1 迁移到 v2 成功")
        except Exception as e:
            global_logger.error(f"数据库 schema 迁移失败: {e}", exc_info=True)

    @staticmethod
    def _ensure_all_device_tables(conn: sqlite3.Connection) -> None:
        """幂等创建 points/events/services/device_stats 等子表与 stats triggers。"""
        cursor = conn.cursor()
        cursor.execute(
            """
            CREATE TABLE IF NOT EXISTS points (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                device_id INTEGER NOT NULL,
                _name TEXT NOT NULL,
                key TEXT NOT NULL,
                val TEXT DEFAULT '',
                ts INTEGER DEFAULT 0,
                unit TEXT DEFAULT '',
                read_write TEXT DEFAULT '',
                data_type TEXT DEFAULT '',
                FOREIGN KEY (device_id) REFERENCES devices(id) ON DELETE CASCADE,
                UNIQUE(device_id, key)
            )
            """
        )
        cursor.execute("CREATE INDEX IF NOT EXISTS idx_points_device_id ON points(device_id)")
        cursor.execute("CREATE INDEX IF NOT EXISTS idx_points_key ON points(key)")

        cursor.execute(
            """
            CREATE TABLE IF NOT EXISTS point_sync (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                device_id INTEGER NOT NULL,
                point_key TEXT NOT NULL,
                strategy TEXT DEFAULT '',
                param INTEGER DEFAULT 0,
                FOREIGN KEY (device_id) REFERENCES devices(id) ON DELETE CASCADE
            )
            """
        )
        cursor.execute("CREATE INDEX IF NOT EXISTS idx_point_sync_device_id ON point_sync(device_id)")

        cursor.execute(
            """
            CREATE TABLE IF NOT EXISTS events (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                device_id INTEGER NOT NULL,
                _name TEXT DEFAULT '',
                type TEXT DEFAULT '',
                code TEXT DEFAULT '',
                ts INTEGER DEFAULT 0,
                expression TEXT DEFAULT '',
                started INTEGER NOT NULL DEFAULT 0,
                FOREIGN KEY (device_id) REFERENCES devices(id) ON DELETE CASCADE
            )
            """
        )
        cursor.execute("CREATE INDEX IF NOT EXISTS idx_events_device_id ON events(device_id)")
        cursor.execute("PRAGMA table_info(events)")
        event_cols = {str(row[1]).lower() for row in cursor.fetchall()}
        if "started" not in event_cols:
            cursor.execute(
                "ALTER TABLE events ADD COLUMN started INTEGER NOT NULL DEFAULT 0"
            )

        cursor.execute(
            """
            CREATE TABLE IF NOT EXISTS event_out_params (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                event_id INTEGER NOT NULL,
                key TEXT DEFAULT '',
                val TEXT DEFAULT '',
                ts INTEGER DEFAULT 0,
                FOREIGN KEY (event_id) REFERENCES events(id) ON DELETE CASCADE
            )
            """
        )
        cursor.execute(
            "CREATE INDEX IF NOT EXISTS idx_event_out_params_event_id ON event_out_params(event_id)"
        )

        cursor.execute(
            """
            CREATE TABLE IF NOT EXISTS services (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                device_id INTEGER NOT NULL,
                key TEXT NOT NULL,
                val TEXT DEFAULT '',
                ts INTEGER DEFAULT 0,
                identifier TEXT DEFAULT '',
                ServiceName TEXT DEFAULT '',
                FOREIGN KEY (device_id) REFERENCES devices(id) ON DELETE CASCADE
            )
            """
        )
        cursor.execute("CREATE INDEX IF NOT EXISTS idx_services_device_id ON services(device_id)")

        cursor.execute(
            """
            CREATE TABLE IF NOT EXISTS param_config (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                device_id INTEGER NOT NULL,
                param_key TEXT NOT NULL,
                param_value TEXT NOT NULL,
                FOREIGN KEY (device_id) REFERENCES devices(id) ON DELETE CASCADE,
                UNIQUE(device_id, param_key)
            )
            """
        )

        cursor.execute(
            """
            CREATE TABLE IF NOT EXISTS device_stats (
                device_id INTEGER PRIMARY KEY,
                points_count INTEGER DEFAULT 0,
                events_count INTEGER DEFAULT 0,
                services_count INTEGER DEFAULT 0,
                FOREIGN KEY (device_id) REFERENCES devices(id) ON DELETE CASCADE
            )
            """
        )


        cursor.execute(
            """
            CREATE TABLE IF NOT EXISTS migration_log (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                device_id INTEGER NOT NULL,
                source_path TEXT,
                checksum TEXT,
                status TEXT,
                migrated_at REAL,
                FOREIGN KEY (device_id) REFERENCES devices(id) ON DELETE CASCADE
            )
            """
        )
        cursor.execute(
            "CREATE INDEX IF NOT EXISTS idx_migration_log_device_id ON migration_log(device_id)"
        )

        TabDeviceStore._ensure_stats_triggers(cursor)

    @staticmethod
    def _ensure_stats_triggers(cursor: sqlite3.Cursor) -> None:
        triggers = [
            (
                "trg_points_stats_insert",
                "points",
                "INSERT",
                "points_count",
            ),
            (
                "trg_points_stats_delete",
                "points",
                "DELETE",
                "points_count",
            ),
            (
                "trg_events_stats_insert",
                "events",
                "INSERT",
                "events_count",
            ),
            (
                "trg_events_stats_delete",
                "events",
                "DELETE",
                "events_count",
            ),
            (
                "trg_services_stats_insert",
                "services",
                "INSERT",
                "services_count",
            ),
            (
                "trg_services_stats_delete",
                "services",
                "DELETE",
                "services_count",
            ),
        ]
        for name, table, op, col in triggers:
            cursor.execute(
                f"SELECT name FROM sqlite_master WHERE type='trigger' AND name=?",
                (name,),
            )
            if cursor.fetchone():
                continue
            when = "NEW" if op == "INSERT" else "OLD"
            cursor.execute(
                f"""
                CREATE TRIGGER {name}
                AFTER {op} ON {table}
                BEGIN
                    INSERT INTO device_stats (device_id, {col})
                    VALUES ({when}.device_id, 1)
                    ON CONFLICT(device_id) DO UPDATE SET
                        {col} = (
                            SELECT COUNT(*) FROM {table} WHERE device_id = {when}.device_id
                        );
                END
                """
            )

        cursor.execute(
            "SELECT name FROM sqlite_master WHERE type='trigger' AND name='trg_devices_stats_init'"
        )
        if not cursor.fetchone():
            cursor.execute(
                """
                CREATE TRIGGER trg_devices_stats_init
                AFTER INSERT ON devices
                BEGIN
                    INSERT OR IGNORE INTO device_stats (device_id, points_count, events_count, services_count)
                    VALUES (NEW.id, 0, 0, 0);
                END
                """
            )

    def get_meta(self, key: str) -> str | None:
        self.ensure_schema()
        with self.connection() as conn:
            row = conn.execute(
                "SELECT value FROM schema_meta WHERE key = ?", (key,)
            ).fetchone()
            return str(row["value"]) if row and row["value"] is not None else None

    def set_meta(self, key: str, value: str) -> None:
        self.ensure_schema()
        with self.connection() as conn:
            conn.execute(
                "INSERT OR REPLACE INTO schema_meta (key, value) VALUES (?, ?)",
                (key, value),
            )
            conn.commit()

    def tab_db_exists(self) -> bool:
        return os.path.isfile(self.db_path)

    def cleanup_orphan_rows(self) -> int:
        """删除无对应 devices 行的子表孤儿数据，返回清理的 points 行数。"""
        if not self.tab_db_exists():
            return 0
        self.ensure_schema()
        removed = 0
        with self.get_write_lock():
            with self.connection() as conn:
                cur = conn.execute(
                    """
                    DELETE FROM points
                    WHERE device_id NOT IN (SELECT id FROM devices)
                    """
                )
                removed = int(cur.rowcount or 0)
                conn.execute(
                    "DELETE FROM point_sync WHERE device_id NOT IN (SELECT id FROM devices)"
                )
                conn.execute(
                    """
                    DELETE FROM event_out_params WHERE event_id IN (
                        SELECT id FROM events
                        WHERE device_id NOT IN (SELECT id FROM devices)
                    )
                    """
                )
                conn.execute(
                    "DELETE FROM events WHERE device_id NOT IN (SELECT id FROM devices)"
                )
                conn.execute(
                    "DELETE FROM services WHERE device_id NOT IN (SELECT id FROM devices)"
                )
                try:
                    conn.execute(
                        "DELETE FROM param_config WHERE device_id NOT IN (SELECT id FROM devices)"
                    )
                except Exception:
                    pass
                conn.execute(
                    "DELETE FROM device_stats WHERE device_id NOT IN (SELECT id FROM devices)"
                )
                conn.execute(
                    "DELETE FROM migration_log WHERE device_id NOT IN (SELECT id FROM devices)"
                )
                conn.commit()
        if removed:
            global_logger.warning(
                f"已清理 Tab 设备库孤儿测点 {removed} 条: {self.tab_title}"
            )
        return removed

    def list_distinct_point_keys(self) -> list[str]:
        """当前页签全部设备测点标识符去重列表（按 key 排序）。"""
        if not self.tab_db_exists():
            return []
        self.ensure_schema()
        with self.connection() as conn:
            rows = conn.execute(
                """
                SELECT DISTINCT key FROM points
                WHERE key IS NOT NULL AND trim(key) != ''
                ORDER BY key COLLATE NOCASE
                """
            ).fetchall()
        out: list[str] = []
        seen: set[str] = set()
        for row in rows:
            key = str(row["key"] if row is not None else "").strip()
            if not key or key in seen:
                continue
            seen.add(key)
            out.append(key)
        return out

    def count_points_by_key(self, key: str) -> int:
        """精确匹配 points.key 的行数。"""
        point_key = str(key or "").strip()
        if not point_key:
            return 0
        self.ensure_schema()
        with self.connection() as conn:
            row = conn.execute(
                "SELECT COUNT(*) AS c FROM points WHERE key = ?",
                (point_key,),
            ).fetchone()
            return int(row["c"] if row is not None else 0)

    def update_points_val_by_key(self, key: str, val: str) -> int:
        """按标识符精确匹配，批量更新本 Tab 全部设备的配置值 val。返回更新行数。"""
        point_key = str(key or "").strip()
        if not point_key:
            return 0
        new_val = "" if val is None else str(val)
        self.ensure_schema()
        with self.get_write_lock():
            with self.connection() as conn:
                cur = conn.execute(
                    "UPDATE points SET val = ? WHERE key = ?",
                    (new_val, point_key),
                )
                conn.commit()
                return int(cur.rowcount or 0)

    @staticmethod
    def is_legacy_device_file(file_name: str) -> bool:
        from utils.tab_device_paths import is_legacy_device_file

        return is_legacy_device_file(file_name)
