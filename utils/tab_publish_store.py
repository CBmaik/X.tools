"""Tab 级 publish.db 存储引擎：发布值/时间、历史、MQTT 归档。"""

from __future__ import annotations

import json
import os
import sqlite3
import threading
import time
from contextlib import contextmanager
from typing import Iterator, Optional

from utils.db_connection_pool import ConnectionPool
from utils.logger import global_logger
from utils.path_manager import global_path_manager
from utils.tab_device_paths import normalize_device_file_name
from utils.tab_publish_paths import get_tab_publish_db_path

SCHEMA_VERSION = "2"
POOL_MAX_CONNECTIONS = 3
_POINT_LATEST_PK = ("file_name", "data_type", "point_key")

_FREELIST_RATIO_THRESHOLD = 0.20
_MIN_RECLAIM_BYTES = 5 * 1024 * 1024


def _extract_points_from_message(message: dict) -> list:
    from utils.db_manager import global_db_manager

    return global_db_manager._extract_points_from_message(message)


class TabPublishStore:
    """每个 Tab 一个 publish.db，带连接池与 schema 管理。"""

    _instances: dict[str, TabPublishStore] = {}
    _instances_lock = threading.Lock()

    def __init__(self, tab_title: str):
        self.tab_title = str(tab_title or "").strip()
        self.db_path = get_tab_publish_db_path(self.tab_title)
        self._pool: ConnectionPool | None = None
        self._pool_lock = threading.Lock()
        self._write_lock = threading.RLock()
        self._schema_ready = False
        self._schema_lock = threading.Lock()
        self._storage_limit = 50 * 1024 * 1024
        self._cleanup_threshold = 0.6
        self._cleanup_batch_size = 1000
        self._last_cleanup_time = 0
        self._last_cleanup_log_time = 0

    @classmethod
    def for_tab(cls, tab_title: str) -> TabPublishStore:
        key = str(tab_title or "").strip()
        if not key:
            raise ValueError("tab_title 不能为空")
        with cls._instances_lock:
            store = cls._instances.get(key)
            if store is None:
                store = TabPublishStore(key)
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

    def tab_db_exists(self) -> bool:
        return os.path.isfile(self.db_path)

    def _ensure_pool(self) -> ConnectionPool:
        with self._pool_lock:
            if self._pool is None:
                tab_folder = os.path.dirname(self.db_path)
                global_path_manager.ensure_directory(tab_folder)
                self._pool = ConnectionPool(
                    self.db_path,
                    max_connections=POOL_MAX_CONNECTIONS,
                    connection_timeout=30,
                )
            return self._pool

    def ensure_schema(self) -> None:
        with self._schema_lock:
            if self._schema_ready and os.path.isfile(self.db_path):
                return
            pool = self._ensure_pool()
            conn = pool.get_connection()
            if not conn:
                raise RuntimeError(f"无法初始化 Tab 发布库: {self.db_path}")
            try:
                schema_ok = self._init_schema(conn)
                conn.commit()
                if not schema_ok:
                    raise RuntimeError(f"Tab 发布库 schema 修复失败: {self.db_path}")
                self._schema_ready = True
            finally:
                pool.return_connection(conn)

    @contextmanager
    def connection(self) -> Iterator[sqlite3.Connection]:
        self.ensure_schema()
        pool = self._ensure_pool()
        conn = pool.get_connection()
        if not conn:
            raise RuntimeError(f"无法获取 Tab 发布库连接: {self.db_path}")
        conn.row_factory = sqlite3.Row
        try:
            yield conn
        finally:
            pool.return_connection(conn)

    @staticmethod
    def _table_columns(cursor, table_name: str) -> list[str]:
        cursor.execute(f"PRAGMA table_info({table_name})")
        return [col[1] for col in cursor.fetchall()]

    @staticmethod
    def _primary_key_columns(cursor, table_name: str) -> list[str]:
        cursor.execute(f"PRAGMA index_list({table_name})")
        for idx in cursor.fetchall():
            # (seq, name, unique, origin, partial)
            if len(idx) >= 4 and idx[3] == "pk":
                cursor.execute(f"PRAGMA index_info({idx[1]})")
                infos = sorted(cursor.fetchall(), key=lambda row: row[0])
                return [info[2] for info in infos]
        cursor.execute(f"PRAGMA table_info({table_name})")
        pk_cols = sorted(
            ((col[5], col[1]) for col in cursor.fetchall() if col[5] > 0),
            key=lambda item: item[0],
        )
        return [name for _, name in pk_cols]

    @staticmethod
    def _point_latest_needs_rebuild(cursor) -> bool:
        columns = TabPublishStore._table_columns(cursor, "point_latest")
        if not columns:
            return False
        if "data_type" not in columns:
            return True
        return tuple(TabPublishStore._primary_key_columns(cursor, "point_latest")) != _POINT_LATEST_PK

    @staticmethod
    def _point_history_needs_rebuild(cursor) -> bool:
        columns = TabPublishStore._table_columns(cursor, "point_history")
        if not columns:
            return False
        return "data_type" not in columns

    @staticmethod
    def _rebuild_point_latest(cursor) -> None:
        columns = TabPublishStore._table_columns(cursor, "point_latest")
        has_data_type = "data_type" in columns
        cursor.execute("ALTER TABLE point_latest RENAME TO point_latest_old")
        cursor.execute(
            """
            CREATE TABLE point_latest (
                file_name TEXT NOT NULL,
                data_type TEXT NOT NULL DEFAULT 'point',
                point_key TEXT NOT NULL,
                publish_val TEXT NOT NULL DEFAULT '',
                ts INTEGER NOT NULL DEFAULT 0,
                message_id INTEGER,
                PRIMARY KEY (file_name, data_type, point_key)
            )
            """
        )
        if has_data_type:
            cursor.execute(
                """
                INSERT INTO point_latest (
                    file_name, data_type, point_key, publish_val, ts, message_id
                )
                SELECT
                    file_name,
                    COALESCE(NULLIF(data_type, ''), 'point'),
                    point_key,
                    publish_val,
                    ts,
                    message_id
                FROM point_latest_old
                """
            )
        else:
            cursor.execute(
                """
                INSERT INTO point_latest (
                    file_name, data_type, point_key, publish_val, ts, message_id
                )
                SELECT file_name, 'point', point_key, publish_val, ts, message_id
                FROM point_latest_old
                """
            )
        cursor.execute("DROP INDEX IF EXISTS idx_point_latest_file")
        cursor.execute(
            "CREATE INDEX idx_point_latest_file ON point_latest (file_name, data_type)"
        )
        cursor.execute("DROP TABLE point_latest_old")

    @staticmethod
    def _rebuild_point_history(cursor) -> None:
        columns = TabPublishStore._table_columns(cursor, "point_history")
        has_data_type = "data_type" in columns
        cursor.execute("ALTER TABLE point_history RENAME TO point_history_old")
        cursor.execute(
            """
            CREATE TABLE point_history (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                file_name TEXT NOT NULL,
                data_type TEXT NOT NULL DEFAULT 'point',
                point_key TEXT NOT NULL,
                publish_val TEXT NOT NULL DEFAULT '',
                ts INTEGER NOT NULL DEFAULT 0,
                message_id INTEGER
            )
            """
        )
        if has_data_type:
            cursor.execute(
                """
                INSERT INTO point_history (
                    file_name, data_type, point_key, publish_val, ts, message_id
                )
                SELECT
                    file_name,
                    COALESCE(NULLIF(data_type, ''), 'point'),
                    point_key,
                    publish_val,
                    ts,
                    message_id
                FROM point_history_old
                """
            )
        else:
            cursor.execute(
                """
                INSERT INTO point_history (
                    file_name, data_type, point_key, publish_val, ts, message_id
                )
                SELECT file_name, 'point', point_key, publish_val, ts, message_id
                FROM point_history_old
                """
            )
        cursor.execute("DROP INDEX IF EXISTS idx_point_history_lookup")
        cursor.execute(
            """
            CREATE INDEX idx_point_history_lookup
            ON point_history (file_name, data_type, point_key, ts DESC)
            """
        )
        cursor.execute("DROP TABLE point_history_old")

    @staticmethod
    def _repair_schema_to_v2(cursor) -> bool:
        """将 point_latest / point_history 修复为 v2 形态；成功返回 True。"""
        try:
            if TabPublishStore._point_latest_needs_rebuild(cursor):
                TabPublishStore._rebuild_point_latest(cursor)
            if TabPublishStore._point_history_needs_rebuild(cursor):
                TabPublishStore._rebuild_point_history(cursor)
            if TabPublishStore._point_latest_needs_rebuild(cursor):
                return False
            if TabPublishStore._point_history_needs_rebuild(cursor):
                return False
            return True
        except Exception as e:
            global_logger.warning(f"Schema v2 修复失败: {e}", exc_info=True)
            return False

    @staticmethod
    def _init_schema(conn: sqlite3.Connection) -> bool:
        conn.row_factory = sqlite3.Row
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
            "INSERT OR IGNORE INTO schema_meta (key, value) VALUES ('version', '1')",
        )
        cursor.execute("SELECT value FROM schema_meta WHERE key = 'version'")
        row = cursor.fetchone()
        current_version = str(row[0] if row else "1")

        cursor.execute(
            """
            CREATE TABLE IF NOT EXISTS point_latest (
                file_name TEXT NOT NULL,
                data_type TEXT NOT NULL DEFAULT 'point',
                point_key TEXT NOT NULL,
                publish_val TEXT NOT NULL DEFAULT '',
                ts INTEGER NOT NULL DEFAULT 0,
                message_id INTEGER,
                PRIMARY KEY (file_name, data_type, point_key)
            )
            """
        )
        cursor.execute(
            "CREATE INDEX IF NOT EXISTS idx_point_latest_file ON point_latest (file_name, data_type)"
        )
        cursor.execute(
            """
            CREATE TABLE IF NOT EXISTS point_history (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                file_name TEXT NOT NULL,
                data_type TEXT NOT NULL DEFAULT 'point',
                point_key TEXT NOT NULL,
                publish_val TEXT NOT NULL DEFAULT '',
                ts INTEGER NOT NULL DEFAULT 0,
                message_id INTEGER
            )
            """
        )
        cursor.execute(
            """
            CREATE INDEX IF NOT EXISTS idx_point_history_lookup
            ON point_history (file_name, data_type, point_key, ts DESC)
            """
        )
        cursor.execute(
            """
            CREATE TABLE IF NOT EXISTS mqtt_messages (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                file_name TEXT NOT NULL,
                dev_key TEXT NOT NULL,
                message TEXT NOT NULL,
                publish_time TIMESTAMP DEFAULT CURRENT_TIMESTAMP
            )
            """
        )
        cursor.execute(
            "CREATE INDEX IF NOT EXISTS idx_mqtt_file ON mqtt_messages (file_name, dev_key)"
        )

        schema_incompatible = (
            TabPublishStore._point_latest_needs_rebuild(cursor)
            or TabPublishStore._point_history_needs_rebuild(cursor)
        )
        needs_repair = current_version != SCHEMA_VERSION or schema_incompatible
        if needs_repair:
            if not TabPublishStore._repair_schema_to_v2(cursor):
                return False

        cursor.execute(
            "REPLACE INTO schema_meta (key, value) VALUES ('version', ?)",
            (SCHEMA_VERSION,),
        )
        return True

    @staticmethod
    def _execute_with_retry(
        conn,
        query,
        params=None,
        max_retries=8,
        allow_sleep=True,
    ):
        retries = 0
        while retries < max_retries:
            try:
                cursor = conn.cursor()
                if params:
                    cursor.execute(query, params)
                else:
                    cursor.execute(query)
                return cursor
            except sqlite3.OperationalError as e:
                if "database is locked" in str(e) and retries < max_retries - 1:
                    retries += 1
                    if allow_sleep:
                        time.sleep(0.02 * retries)
                    continue
                raise

    def store_message(
        self,
        file_name: str,
        dev_key: str,
        message: dict,
        *,
        notify: bool = False,
    ) -> None:
        """写入 MQTT 消息并更新物化表（UI 通知由 db_store_mixin 统一触发）。"""
        del notify
        file_name = normalize_device_file_name(file_name)
        if not file_name:
            return

        with self._write_lock:
            with self.connection() as conn:
                try:
                    cursor = self._execute_with_retry(
                        conn,
                        """
                        INSERT INTO mqtt_messages (file_name, dev_key, message)
                        VALUES (?, ?, ?)
                        """,
                        (file_name, dev_key or "", json.dumps(message)),
                        allow_sleep=True,
                    )
                    message_id = cursor.lastrowid
                    from utils.db_store_mixin import DBStoreMixin
                    from utils.service_publish_keys import publish_data_type_from_opt

                    data_type = publish_data_type_from_opt(
                        DBStoreMixin.message_opt(message)
                    )
                    self._write_materialized_points(
                        conn, file_name, message_id, message, data_type=data_type, allow_sleep=True
                    )
                    conn.commit()
                except Exception as e:
                    try:
                        conn.rollback()
                    except Exception:
                        pass
                    global_logger.error(f"Tab publish 存储失败: {e}", exc_info=True)
                    return

            self._maybe_trigger_cleanup()

    def _maybe_trigger_cleanup(self):
        current_time = time.time()
        if current_time - self._last_cleanup_time < 30:
            return
        self._last_cleanup_time = current_time
        self._check_and_cleanup_old_data()

    def _write_materialized_points(
        self, conn, file_name, message_id, message, data_type='point', allow_sleep=False
    ):
        points = _extract_points_from_message(message)
        if not points:
            return

        default_ts = int(time.time() * 1000)
        upsert_sql = """
            INSERT INTO point_latest (
                file_name, data_type, point_key, publish_val, ts, message_id
            ) VALUES (?, ?, ?, ?, ?, ?)
            ON CONFLICT(file_name, data_type, point_key) DO UPDATE SET
                publish_val = excluded.publish_val,
                ts = excluded.ts,
                message_id = excluded.message_id
            WHERE excluded.ts >= point_latest.ts
        """
        history_sql = """
            INSERT INTO point_history (
                file_name, data_type, point_key, publish_val, ts, message_id
            ) VALUES (?, ?, ?, ?, ?, ?)
        """
        history_rows = []
        for point in points:
            key = point.get("key", "")
            if not key:
                continue
            val = "" if point.get("val") is None else str(point.get("val"))
            try:
                ts = int(point.get("ts") or default_ts)
            except (TypeError, ValueError):
                ts = default_ts
            self._execute_with_retry(
                conn,
                upsert_sql,
                (file_name, data_type, key, val, ts, message_id),
                allow_sleep=allow_sleep,
            )
            history_rows.append((file_name, data_type, key, val, ts, message_id))

        if history_rows:
            retries = 0
            while retries < 8:
                try:
                    conn.executemany(history_sql, history_rows)
                    break
                except sqlite3.OperationalError as e:
                    if "database is locked" in str(e) and retries < 7:
                        retries += 1
                        if allow_sleep:
                            time.sleep(0.02 * retries)
                        continue
                    raise

    @staticmethod
    def _normalize_data_type(data_type: str | None) -> str:
        from utils.publish_scope import normalize_publish_data_type

        return normalize_publish_data_type(data_type)

    def has_point_latest_data(
        self, file_name: str, data_type: str = "point"
    ) -> bool:
        file_name = normalize_device_file_name(file_name)
        data_type = self._normalize_data_type(data_type)
        if not file_name:
            return False
        try:
            with self.connection() as conn:
                cursor = self._execute_with_retry(
                    conn,
                    """
                    SELECT 1 FROM point_latest
                    WHERE file_name = ? AND data_type = ?
                    LIMIT 1
                    """,
                    (file_name, data_type),
                    allow_sleep=False,
                )
                if cursor.fetchone() is not None:
                    return True
                if file_name.lower().endswith(".db"):
                    alt = file_name[:-4]
                    cursor = self._execute_with_retry(
                        conn,
                        """
                        SELECT 1 FROM point_latest
                        WHERE file_name = ? AND data_type = ?
                        LIMIT 1
                        """,
                        (alt, data_type),
                        allow_sleep=False,
                    )
                    return cursor.fetchone() is not None
        except Exception:
            return False
        return False

    def get_point_latest_batch(
        self,
        file_name: str,
        keys: list,
        chunk_size: int = 400,
        data_type: str = "point",
    ) -> dict:
        file_name = normalize_device_file_name(file_name)
        data_type = self._normalize_data_type(data_type)
        if not keys or not file_name:
            return {}

        unique_keys = []
        seen = set()
        for key in keys:
            if not key or key in seen:
                continue
            seen.add(key)
            unique_keys.append(str(key))
        if not unique_keys:
            return {}

        result = {}
        file_candidates = list(
            dict.fromkeys(
                [file_name]
                + ([file_name[:-4]] if file_name.lower().endswith(".db") else [])
            )
        )

        try:
            with self.connection() as conn:
                for fn in file_candidates:
                    for i in range(0, len(unique_keys), chunk_size):
                        batch = unique_keys[i : i + chunk_size]
                        placeholders = ",".join("?" * len(batch))
                        params = [fn, data_type, *batch]
                        cursor = self._execute_with_retry(
                            conn,
                            f"""
                            SELECT point_key, publish_val, ts
                            FROM point_latest
                            WHERE file_name = ?
                              AND data_type = ?
                              AND point_key IN ({placeholders})
                            """,
                            params,
                            allow_sleep=False,
                        )
                        for row in cursor.fetchall():
                            pk = row["point_key"]
                            if pk not in result or int(row["ts"] or 0) >= int(
                                result[pk].get("ts") or 0
                            ):
                                result[pk] = {
                                    "publish_val": row["publish_val"]
                                    if row["publish_val"] is not None
                                    else "",
                                    "ts": int(row["ts"] or 0),
                                }
        except Exception as e:
            global_logger.error(f"Tab publish 批量读取失败: {e}", exc_info=True)

        for key in unique_keys:
            result.setdefault(key, {"publish_val": "", "ts": 0})
        return result

    def get_online_status_latest_for_tab(
        self, data_type: str = "point"
    ) -> dict:
        """一次查询返回 Tab 内全部设备的 @online_status 最新 ts。

        Returns:
            {normalized_file_name: {"publish_val": str, "ts": int}}
        """
        from utils.mqtt_processing.timestamp_manager import ONLINE_STATUS_POINT_KEY
        from utils.tab_device_paths import normalize_device_file_name

        data_type = self._normalize_data_type(data_type)
        result: dict = {}
        try:
            with self.connection() as conn:
                cursor = self._execute_with_retry(
                    conn,
                    """
                    SELECT file_name, publish_val, ts
                    FROM point_latest
                    WHERE data_type = ? AND point_key = ?
                    """,
                    (data_type, ONLINE_STATUS_POINT_KEY),
                    allow_sleep=False,
                )
                for row in cursor.fetchall():
                    fn = normalize_device_file_name(row["file_name"] or "")
                    if not fn:
                        continue
                    ts = int(row["ts"] or 0)
                    if ts <= 0:
                        continue
                    prev = result.get(fn)
                    if prev is None or ts >= int(prev.get("ts") or 0):
                        result[fn] = {
                            "publish_val": row["publish_val"]
                            if row["publish_val"] is not None
                            else "",
                            "ts": ts,
                        }
        except Exception as e:
            global_logger.error(
                f"Tab publish online_status 批量读取失败: {e}", exc_info=True
            )
        return result

    def get_point_latest_for_file(
        self, file_name: str, limit: int = 10000, data_type: str = "point"
    ) -> list:
        file_name = normalize_device_file_name(file_name)
        data_type = self._normalize_data_type(data_type)
        if not file_name:
            return []
        rows: list = []
        file_candidates = list(
            dict.fromkeys(
                [file_name]
                + ([file_name[:-4]] if file_name.lower().endswith(".db") else [])
            )
        )
        try:
            with self.connection() as conn:
                for fn in file_candidates:
                    cursor = self._execute_with_retry(
                        conn,
                        """
                        SELECT point_key, publish_val, ts, message_id
                        FROM point_latest
                        WHERE file_name = ? AND data_type = ?
                        ORDER BY ts DESC
                        LIMIT ?
                        """,
                        (fn, data_type, int(limit)),
                        allow_sleep=False,
                    )
                    for row in cursor.fetchall():
                        rows.append(
                            {
                                "point_key": row["point_key"],
                                "publish_val": row["publish_val"]
                                if row["publish_val"] is not None
                                else "",
                                "ts": int(row["ts"] or 0),
                                "message_id": int(row["message_id"] or 0),
                            }
                        )
                    if rows:
                        break
        except Exception as e:
            global_logger.error(f"Tab publish 全文件读取失败: {e}", exc_info=True)
        return rows

    def query_point_history_series(
        self,
        file_name: str,
        point_key: str,
        search_text: str = "",
        start_time=None,
        end_time=None,
        data_type: str = "point",
    ) -> Optional[list]:
        file_name = normalize_device_file_name(file_name)
        data_type = self._normalize_data_type(data_type)
        if not file_name or not point_key:
            return None
        try:
            with self.connection() as conn:
                count = self._execute_with_retry(
                    conn,
                    """
                    SELECT COUNT(*) FROM point_history
                    WHERE file_name = ? AND data_type = ?
                    """,
                    (file_name, data_type),
                    allow_sleep=False,
                ).fetchone()[0]
                if count == 0:
                    return None

                query = """
                    SELECT publish_val, ts FROM point_history
                    WHERE file_name = ? AND data_type = ? AND point_key = ?
                """
                params: list = [file_name, data_type, point_key]
                if start_time is not None:
                    query += " AND ts >= ?"
                    params.append(int(start_time * 1000))
                if end_time is not None:
                    query += " AND ts <= ?"
                    params.append(int(end_time * 1000))
                if search_text:
                    query += " AND LOWER(publish_val) LIKE ?"
                    params.append(f"%{search_text.lower()}%")
                query += " ORDER BY ts DESC"
                cursor = self._execute_with_retry(
                    conn, query, params, allow_sleep=False
                )
                return [
                    {"val": row["publish_val"], "ts": int(row["ts"] or 0)}
                    for row in cursor.fetchall()
                ]
        except Exception as e:
            global_logger.warning(f"Tab publish 历史查询失败: {e}")
            return None

    def rename_file_name(self, old_file_name: str, new_file_name: str) -> None:
        old_file_name = normalize_device_file_name(old_file_name)
        new_file_name = normalize_device_file_name(new_file_name)
        if not old_file_name or not new_file_name or old_file_name == new_file_name:
            return
        with self._write_lock:
            with self.connection() as conn:
                for table in ("point_history", "point_latest", "mqtt_messages"):
                    self._execute_with_retry(
                        conn,
                        f"UPDATE {table} SET file_name = ? WHERE file_name = ?",
                        (new_file_name, old_file_name),
                        allow_sleep=True,
                    )
                conn.commit()

    def delete_by_file_name(self, file_name: str) -> None:
        file_name = normalize_device_file_name(file_name)
        if not file_name:
            return
        with self._write_lock:
            with self.connection() as conn:
                for table in ("point_history", "point_latest", "mqtt_messages"):
                    self._execute_with_retry(
                        conn,
                        f"DELETE FROM {table} WHERE file_name = ?",
                        (file_name,),
                        allow_sleep=True,
                    )
                conn.commit()

    def delete_all(self) -> None:
        """删除本 Tab 全部发布数据（页签关闭时 publish.db 随目录删除，此方法供显式清理）。"""
        with self._write_lock:
            with self.connection() as conn:
                for table in ("point_history", "point_latest", "mqtt_messages"):
                    self._execute_with_retry(
                        conn, f"DELETE FROM {table}", allow_sleep=True
                    )
                conn.commit()

    def _load_storage_config(self):
        try:
            from utils.config_manager import global_config_manager
            default_limit = 50
            config = global_config_manager.load_config(self.tab_title, {
                'data_retention_size': str(default_limit)
            })
            storage_limit_str = config.get('data_retention_size', str(default_limit))
            storage_limit_str = storage_limit_str.strip().lower()
            if storage_limit_str.endswith('g'):
                storage_limit = float(storage_limit_str[:-1]) * 1024
            elif storage_limit_str.endswith('m'):
                storage_limit = float(storage_limit_str[:-1])
            else:
                storage_limit = int(storage_limit_str)
            self._storage_limit = storage_limit * 1024 * 1024
            self._cleanup_threshold = 0.6
            current_time = time.time()
            if current_time - self._last_cleanup_log_time > 60:
                global_logger.info(
                    f"Tab {self.tab_title} 加载存储配置: 限制={storage_limit}MB, "
                    f"清理阈值={self._cleanup_threshold*100:.1f}%"
                )
                self._last_cleanup_log_time = current_time
        except Exception as e:
            self._storage_limit = 50 * 1024 * 1024
            self._cleanup_threshold = 0.6
            global_logger.error(f"加载存储配置失败，使用默认值: {e}")

    def _get_db_size(self) -> int:
        if not os.path.isfile(self.db_path):
            return 0
        try:
            return os.path.getsize(self.db_path)
        except Exception:
            return 0

    def _check_and_cleanup_old_data(self, allow_sleep=True) -> int:
        self._load_storage_config()
        
        current_time = time.time()
        last_log = getattr(self, "_last_cleanup_log_time", None)
        if last_log is not None and current_time - last_log < 60:
            log_enabled = False
        else:
            log_enabled = True
            self._last_cleanup_log_time = current_time
        
        if log_enabled:
            global_logger.info(
                f"Tab {self.tab_title} 开始检查清理: "
                f"限制={self._storage_limit/1024/1024:.2f}MB, "
                f"清理阈值={self._cleanup_threshold*100:.1f}%"
            )
        
        try:
            db_size = self._get_db_size()
            if log_enabled:
                global_logger.info(f"Tab {self.tab_title} 当前数据库大小: {db_size/1024/1024:.2f}MB")
            
            if db_size > self._storage_limit:
                target_size = int(self._storage_limit * self._cleanup_threshold)
                initial_db_size = db_size
                global_logger.info(
                    f"Tab {self.tab_title} 数据库大小 {db_size/1024/1024:.2f}MB 超过限制 "
                    f"{self._storage_limit/1024/1024:.2f}MB，开始清理至 {target_size/1024/1024:.2f}MB"
                )
                
                total_deleted = 0
                cleanup_attempts = 0
                max_attempts = 3
                
                while db_size > target_size and cleanup_attempts < max_attempts:
                    cleanup_attempts += 1
                    global_logger.info(f"Tab {self.tab_title} 清理尝试 {cleanup_attempts}/{max_attempts}")
                    
                    with self._write_lock:
                        with self.connection() as conn:
                            cursor = self._execute_with_retry(
                                conn, "SELECT COUNT(*) FROM mqtt_messages",
                                allow_sleep=allow_sleep
                            )
                            total_count = cursor.fetchone()[0]
                            
                            if total_count == 0:
                                global_logger.info(f"Tab {self.tab_title} 数据库中没有数据可删除")
                                break
                            
                            size_ratio = target_size / db_size
                            keep_ratio = max(0.1, size_ratio)
                            keep_count = int(total_count * keep_ratio)
                            if keep_count < 1:
                                keep_count = 1
                            delete_count = total_count - keep_count
                            if delete_count < 1:
                                delete_count = 1
                            
                            global_logger.info(
                                f"Tab {self.tab_title} 中有 {total_count} 条数据，"
                                f"计划删除 {delete_count} 条，保留 {keep_count} 条"
                            )
                            
                            deleted_count = self._delete_oldest_messages(
                                conn, delete_count, allow_sleep=allow_sleep
                            )
                            total_deleted += deleted_count
                            
                            if deleted_count > 0:
                                global_logger.info(f"Tab {self.tab_title} 已删除 {deleted_count} 条旧数据")
                            
                            conn.commit()
                    
                    db_size = self._get_db_size()
                    global_logger.info(f"Tab {self.tab_title} 清理后数据库大小: {db_size/1024/1024:.2f}MB")
                
                if total_deleted > 0:
                    with self._write_lock:
                        with self.connection() as conn:
                            self._post_cleanup_checkpoint(conn, allow_sleep=allow_sleep)
                
                final_db_size = self._get_db_size()
                if final_db_size > target_size and total_deleted > 0:
                    with self._write_lock:
                        with self.connection() as conn:
                            self._reclaim_db_file_space(conn, target_size, allow_sleep=allow_sleep)
                    final_db_size = self._get_db_size()
                
                global_logger.info(f"Tab {self.tab_title} 最终清理后数据库大小: {final_db_size/1024/1024:.2f}MB")
                
                if final_db_size <= target_size:
                    global_logger.info(
                        f"Tab {self.tab_title} 清理成功！数据库大小已降至 "
                        f"{final_db_size/1024/1024:.2f}MB，达到目标大小 {target_size/1024/1024:.2f}MB"
                    )
                elif total_deleted > 0 and final_db_size < initial_db_size:
                    global_logger.info(
                        f"Tab {self.tab_title} 清理已删除 {total_deleted} 条记录，库文件 "
                        f"{initial_db_size/1024/1024:.2f}MB → {final_db_size/1024/1024:.2f}MB"
                    )
                
                return total_deleted
            else:
                if log_enabled:
                    global_logger.info(
                        f"Tab {self.tab_title} 数据库大小 {db_size/1024/1024:.2f}MB "
                        f"未超过限制 {self._storage_limit/1024/1024:.2f}MB，无需清理"
                    )
                try:
                    with self.connection() as conn:
                        self._maybe_reclaim_fragmented_space(conn, allow_sleep=allow_sleep)
                except Exception:
                    pass
                return 0
        except Exception as e:
            global_logger.error(f"Tab {self.tab_title} 清理旧数据失败: {e}", exc_info=True)
            return 0

    def _delete_oldest_messages(self, conn, delete_count, allow_sleep=True) -> int:
        if delete_count <= 0:
            return 0
        
        total_deleted = 0
        remaining = int(delete_count)
        batch_size = self._cleanup_batch_size
        
        while remaining > 0:
            chunk = min(batch_size, remaining)
            ids = self._fetch_oldest_message_ids(conn, chunk, allow_sleep=allow_sleep)
            if not ids:
                break
            deleted = self._delete_messages_by_ids(conn, ids, allow_sleep=allow_sleep)
            if deleted <= 0:
                break
            total_deleted += deleted
            remaining -= deleted
        
        if total_deleted > 0:
            self._reconcile_point_latest(conn, allow_sleep=allow_sleep)
        
        return total_deleted

    def _fetch_oldest_message_ids(self, conn, limit, allow_sleep=True) -> list:
        if limit <= 0:
            return []
        cursor = self._execute_with_retry(
            conn,
            """
            SELECT id FROM mqtt_messages
            ORDER BY publish_time ASC
            LIMIT ?
            """,
            (int(limit),),
            allow_sleep=allow_sleep,
        )
        return [row[0] for row in cursor.fetchall()]

    def _delete_messages_by_ids(self, conn, message_ids, allow_sleep=True) -> int:
        if not message_ids:
            return 0
        placeholders = ','.join('?' * len(message_ids))
        params = tuple(message_ids)
        self._execute_with_retry(
            conn,
            f'DELETE FROM point_history WHERE message_id IN ({placeholders})',
            params,
            allow_sleep=allow_sleep,
        )
        self._execute_with_retry(
            conn,
            f'DELETE FROM point_latest WHERE message_id IN ({placeholders})',
            params,
            allow_sleep=allow_sleep,
        )
        self._execute_with_retry(
            conn,
            f'DELETE FROM mqtt_messages WHERE id IN ({placeholders})',
            params,
            allow_sleep=allow_sleep,
        )
        return len(message_ids)

    def _reconcile_point_latest(self, conn, allow_sleep=True):
        try:
            self._execute_with_retry(
                conn,
                """
                DELETE FROM point_latest
                WHERE message_id NOT IN (SELECT id FROM mqtt_messages)
                """,
                allow_sleep=allow_sleep,
            )
            
            refill_sql = """
                INSERT INTO point_latest (
                    file_name, data_type, point_key, publish_val, ts, message_id
                )
                SELECT
                    h.file_name,
                    h.data_type,
                    h.point_key,
                    h.publish_val,
                    h.ts,
                    h.message_id
                FROM point_history h
                INNER JOIN (
                    SELECT file_name, data_type, point_key, MAX(ts) AS max_ts
                    FROM point_history
                    GROUP BY file_name, data_type, point_key
                ) g ON h.file_name = g.file_name
                   AND h.data_type = g.data_type
                   AND h.point_key = g.point_key
                   AND h.ts = g.max_ts
                WHERE NOT EXISTS (
                    SELECT 1 FROM point_latest pl
                    WHERE pl.file_name = h.file_name
                      AND pl.data_type = h.data_type
                      AND pl.point_key = h.point_key
                )
                GROUP BY h.file_name, h.data_type, h.point_key
                ON CONFLICT(file_name, data_type, point_key) DO UPDATE SET
                    publish_val = excluded.publish_val,
                    ts = excluded.ts,
                    message_id = excluded.message_id
                WHERE excluded.ts >= point_latest.ts
            """
            self._execute_with_retry(conn, refill_sql, allow_sleep=allow_sleep)
        except Exception as e:
            global_logger.warning(f"Tab {self.tab_title} 回填 point_latest 失败: {e}")

    def _fragmentation_stats(self, conn):
        page_count = int(conn.execute('PRAGMA page_count').fetchone()[0])
        freelist = int(conn.execute('PRAGMA freelist_count').fetchone()[0])
        wal_path = self.db_path + '-wal'
        wal_bytes = os.path.getsize(wal_path) if os.path.isfile(wal_path) else 0
        return page_count, freelist, wal_bytes

    def _maybe_reclaim_fragmented_space(self, conn, allow_sleep=True):
        try:
            page_count, freelist, wal_bytes = self._fragmentation_stats(conn)
            if page_count <= 0:
                return
            db_size = self._get_db_size()
            ratio = freelist / page_count
            needs_reclaim = (
                db_size >= _MIN_RECLAIM_BYTES
                and ratio > _FREELIST_RATIO_THRESHOLD
            )
            if not needs_reclaim and wal_bytes <= 4 * 1024 * 1024:
                return

            before = db_size
            if needs_reclaim:
                used_pages = max(page_count - freelist, 1)
                target_size = int(used_pages * 4096 * 1.05)
                global_logger.info(
                    f"Tab {self.tab_title} 数据库碎片回收: 空闲页 {freelist}/{page_count} "
                    f"({ratio * 100:.1f}%), 文件 {before / 1024 / 1024:.2f}MB"
                )
                self._reclaim_db_file_space(conn, target_size, allow_sleep=allow_sleep)
            elif wal_bytes > 4 * 1024 * 1024:
                global_logger.info(
                    f"Tab {self.tab_title} WAL 文件 {wal_bytes / 1024 / 1024:.2f}MB，执行 checkpoint 回收"
                )
                self._post_cleanup_checkpoint(conn, allow_sleep=allow_sleep)

            after = self._get_db_size()
            if after < before:
                global_logger.info(
                    f"Tab {self.tab_title} 数据库文件回收完成: "
                    f"{before / 1024 / 1024:.2f}MB → {after / 1024 / 1024:.2f}MB"
                )
        except Exception as e:
            global_logger.warning(f"Tab {self.tab_title} 碎片回收失败: {e}")

    def _reclaim_db_file_space(self, conn, target_size, allow_sleep=True):
        try:
            row = conn.execute('PRAGMA auto_vacuum').fetchone()
            mode = int(row[0]) if row else 0
            if mode == 0:
                self._execute_with_retry(
                    conn, 'PRAGMA auto_vacuum=INCREMENTAL', allow_sleep=allow_sleep
                )
                self._execute_with_retry(conn, 'VACUUM', allow_sleep=allow_sleep)
            pages_per_pass = 512
            for _ in range(24):
                current = self._get_db_size()
                if current <= target_size:
                    break
                before = current
                self._execute_with_retry(
                    conn,
                    f'PRAGMA incremental_vacuum({pages_per_pass})',
                    allow_sleep=allow_sleep,
                )
                after = self._get_db_size()
                if after >= before:
                    break
            self._post_cleanup_checkpoint(conn, allow_sleep=allow_sleep)
        except Exception as e:
            global_logger.warning(f"Tab {self.tab_title} 回收数据库文件空间失败: {e}")

    def _post_cleanup_checkpoint(self, conn, allow_sleep=True):
        try:
            self._execute_with_retry(
                conn, 'PRAGMA wal_checkpoint(TRUNCATE)', allow_sleep=allow_sleep
            )
        except Exception as e:
            global_logger.warning(f"Tab {self.tab_title} WAL checkpoint 失败: {e}")
