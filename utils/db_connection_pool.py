"""SQLite 连接池（MQTT 消息库专用）。"""

import sqlite3
import threading
import time
from queue import Empty, Queue

from utils.logger import global_logger


class ConnectionPool:
    """数据库连接池"""

    def __init__(self, db_path, max_connections=5, connection_timeout=30):
        self.db_path = db_path
        self.max_connections = max_connections
        self.connection_timeout = connection_timeout
        self._pool = Queue(maxsize=max_connections)
        self._lock = threading.Lock()
        self._created_connections = 0
        self._connection_times = {}
        self._checked_out = set()
        self._live_connections = {}

    def _create_connection(self):
        try:
            conn = sqlite3.connect(self.db_path, check_same_thread=False)
            conn.row_factory = sqlite3.Row
            self._apply_connection_pragmas(conn)
            self._created_connections += 1
            self._connection_times[id(conn)] = time.time()
            self._live_connections[id(conn)] = conn
            return conn
        except Exception as e:
            global_logger.error(f"创建数据库连接失败: {e}")
            return None

    def _discard_connection(self, conn):
        if conn is None:
            return
        conn_id = id(conn)
        try:
            conn.close()
        except Exception:
            pass
        self._connection_times.pop(conn_id, None)
        self._checked_out.discard(conn_id)
        self._live_connections.pop(conn_id, None)
        self._created_connections = max(0, self._created_connections - 1)

    @staticmethod
    def _apply_connection_pragmas(conn):
        try:
            conn.execute("PRAGMA journal_mode=WAL")
            conn.execute("PRAGMA synchronous=NORMAL")
            conn.execute("PRAGMA busy_timeout=15000")
            conn.execute("PRAGMA wal_autocheckpoint=1000")
            # 启用外键，删除 devices 时级联清理 points 等子表，避免孤儿行导致复制冲突
            conn.execute("PRAGMA foreign_keys=ON")
        except Exception as e:
            global_logger.warning(f"设置 SQLite PRAGMA 失败: {e}")

    def get_connection(self, timeout=None):
        timeout = timeout or self.connection_timeout
        conn = None

        try:
            conn = self._pool.get_nowait()
        except Empty:
            conn = None

        if conn is not None:
            if self._is_connection_valid(conn):
                self._checked_out.add(id(conn))
                return conn
            self._discard_connection(conn)
            conn = None

        with self._lock:
            if self._created_connections < self.max_connections:
                conn = self._create_connection()
                if conn is not None:
                    self._checked_out.add(id(conn))
                return conn

        try:
            conn = self._pool.get(timeout=timeout)
            if self._is_connection_valid(conn):
                self._checked_out.add(id(conn))
                return conn
            self._discard_connection(conn)
        except Empty:
            pass

        with self._lock:
            if self._created_connections < self.max_connections:
                conn = self._create_connection()
                if conn is not None:
                    self._checked_out.add(id(conn))
                return conn

        global_logger.warning("连接池已满且等待超时，无法获取数据库连接")
        return None

    def _is_connection_valid(self, conn):
        try:
            conn.execute("SELECT 1")
            return True
        except Exception:
            return False

    def return_connection(self, conn):
        if conn is None:
            return

        conn_id = id(conn)
        self._checked_out.discard(conn_id)

        try:
            if self._is_connection_valid(conn):
                create_time = self._connection_times.get(conn_id, 0)
                if time.time() - create_time > 3600:
                    self._discard_connection(conn)
                    conn = self._create_connection()
                    if conn is None:
                        return
                    conn_id = id(conn)

                try:
                    self._pool.put_nowait(conn)
                except Exception:
                    self._discard_connection(conn)
            else:
                self._discard_connection(conn)
        except Exception as e:
            global_logger.error(f"归还连接失败: {e}")
            self._discard_connection(conn)

    def close_all(self):
        for conn in list(self._live_connections.values()):
            self._discard_connection(conn)

        while not self._pool.empty():
            try:
                conn = self._pool.get_nowait()
                self._discard_connection(conn)
            except Empty:
                break
            except Exception:
                pass

        for conn_id in list(self._checked_out):
            conn = self._live_connections.get(conn_id)
            if conn:
                self._discard_connection(conn)

        self._checked_out.clear()
        self._live_connections.clear()
        self._created_connections = 0
        self._connection_times.clear()
