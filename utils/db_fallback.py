"""Minimal DB manager used when DBManager singleton initialization fails."""

import sqlite3
import threading


class FallbackDBManager:
    """No-op / per-path connection fallback when primary DBManager cannot start."""

    def __init__(self):
        self._connections = {}
        self._lock = threading.Lock()

    def get_connection(self, db_path):
        if db_path not in self._connections:
            try:
                conn = sqlite3.connect(db_path, check_same_thread=False)
                conn.row_factory = sqlite3.Row
                self._connections[db_path] = conn
            except Exception as e:
                print(f"[WARNING] Failed to create DB connection: {e}")
                return None
        return self._connections.get(db_path)

    def close_connection(self, db_path):
        with self._lock:
            if db_path in self._connections:
                try:
                    self._connections[db_path].close()
                except Exception:
                    pass
                del self._connections[db_path]

    def cleanup(self):
        with self._lock:
            for db_path, conn in list(self._connections.items()):
                try:
                    conn.close()
                except Exception:
                    pass
            self._connections.clear()

    def execute_query(self, *args, **kwargs):
        return []

    def execute_update(self, *args, **kwargs):
        return 0

    def init_database(self, *args, **kwargs):
        pass
