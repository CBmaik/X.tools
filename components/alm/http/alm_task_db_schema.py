from __future__ import annotations

import hashlib
import json
import os
import re
import sqlite3
import threading
from datetime import datetime, time
from types import TracebackType
from typing import Any

from .alm_filter_store import (
    MEMBER_KIND_KEY,
    MEMBER_KIND_MEMBER,
    STATUS_CATEGORY_ORDER,
    member_record_identity,
    normalize_member_record,
)
from .alm_response_parse import (
    build_alm_task_row_tail_from_snapshot,
    extract_task_snapshot_fields,
    pack_alm_task_row,
    task_priority_visual,
    task_sprint_fields,
)
from .alm_ui_constants import AlmTaskRow
from utils.path_manager import global_path_manager

ALM_TASK_DB_FILE = "alm_tasks.db"
ALM_TASK_DB_SCHEMA_VERSION = 12


def get_alm_task_db_path() -> str:
    """ALM SQLite 路径：始终写在可写 data/（开发=项目根，冻结=EXE 旁），勿用 _MEIPASS。"""
    return os.path.join(global_path_manager.get_data_path(), ALM_TASK_DB_FILE)


_alm_db_lock = threading.RLock()


class _LockedSqliteConnection:
    """包装 sqlite3 连接：持锁至 close/上下文退出，供多线程（托盘轮询 + UI）串行访问。"""

    def __init__(self, conn: sqlite3.Connection, lock: threading.RLock) -> None:
        self._conn = conn
        self._lock = lock
        self._released = False

    def __enter__(self) -> sqlite3.Connection:
        self._conn.__enter__()
        return self._conn

    def __exit__(
        self,
        exc_type: type[BaseException] | None,
        exc: BaseException | None,
        tb: TracebackType | None,
    ) -> bool | None:
        try:
            return self._conn.__exit__(exc_type, exc, tb)
        finally:
            self._release()

    def __getattr__(self, name: str) -> Any:
        return getattr(self._conn, name)

    def __setattr__(self, name: str, value: Any) -> None:
        if name in {"_conn", "_lock", "_released"}:
            object.__setattr__(self, name, value)
        else:
            setattr(self._conn, name, value)

    def close(self) -> None:
        try:
            self._conn.close()
        finally:
            self._release()

    def _release(self) -> None:
        if self._released:
            return
        self._released = True
        self._lock.release()


def _configure_sqlite_connection(conn: sqlite3.Connection) -> None:
    conn.execute("PRAGMA journal_mode=WAL")
    conn.execute("PRAGMA synchronous=NORMAL")
    conn.execute("PRAGMA busy_timeout=30000")

# 与 extract_task_snapshot_fields 键名一致；通过 ALTER 增量迁移，raw_json 仍保留完整响应。
SNAPSHOT_STRUCTURED_COLUMN_DEFS: dict[str, str] = {
    "assign_uuid": "TEXT",
    "assign_key": "TEXT",
    "assign_name": "TEXT",
    "task_name": "TEXT",
    "create_time_raw": "TEXT",
    "deadline": "TEXT",
    "server_update_stamp": "TEXT",
    "task_number": "TEXT",
    "status_uuid": "TEXT",
    "status_name": "TEXT",
    "status_category": "TEXT",
    "project_uuid": "TEXT",
    "project_name": "TEXT",
    "project_key": "TEXT",
    "owner_uuid": "TEXT",
    "owner_key": "TEXT",
    "owner_name": "TEXT",
    "priority_uuid": "TEXT",
    "priority_value": "TEXT",
    "priority_bg_color": "TEXT",
    "priority_color": "TEXT",
    "priority_position": "TEXT",
    "sprint_uuid": "TEXT",
    "sprint_name": "TEXT",
    "sprint_key": "TEXT",
    "issue_type_uuid": "TEXT",
    "issue_type_scope_uuid": "TEXT",
    "issue_type_manhour_mode": "TEXT",
    "sub_issue_type_uuid": "TEXT",
    "sub_issue_type_manhour_mode": "TEXT",
    "parent_uuid": "TEXT",
    "path": "TEXT",
    "position": "TEXT",
    "estimated_hours": "TEXT",
    "remaining_manhour": "TEXT",
    "total_estimated_hours": "TEXT",
    "total_manhour": "TEXT",
    "total_remaining_hours": "TEXT",
    "sub_task_count": "TEXT",
    "sub_task_done_count": "TEXT",
    "important_fields_json": "TEXT",
    "description_text": "TEXT",
    "rdm_project_number": "TEXT",
    "completed_item_appear_time_raw": "TEXT",
    "defect_software_type_value": "TEXT",
    "defect_software_type_bg_color": "TEXT",
    "defect_software_type_color": "TEXT",
    "defect_level_value": "TEXT",
    "defect_level_bg_color": "TEXT",
    "defect_level_color": "TEXT",
    "defect_quality_value": "TEXT",
    "defect_quality_bg_color": "TEXT",
    "defect_quality_color": "TEXT",
    "defect_pending_regression_time_raw": "TEXT",
    "defect_regression_fail_stay_count": "TEXT",
    "defect_software_problem_category_value": "TEXT",
    "defect_software_problem_category_bg_color": "TEXT",
    "defect_software_problem_category_color": "TEXT",
    "defect_stage_value": "TEXT",
    "defect_stage_bg_color": "TEXT",
    "defect_stage_color": "TEXT",
}

SNAPSHOT_STRUCTURED_FIELD_KEYS: tuple[str, ...] = tuple(
    key
    for key in SNAPSHOT_STRUCTURED_COLUMN_DEFS
    if key not in {"assign_name", "task_name", "create_time_raw", "status_name"}
)


def _ensure_work_item_snapshots_table(conn: sqlite3.Connection) -> None:
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS alm_task_snapshots (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            task_uuid TEXT NOT NULL UNIQUE,
            task_key TEXT,
            content_hash TEXT NOT NULL,
            raw_json TEXT NOT NULL,
            fetched_at TEXT NOT NULL
        )
        """
    )
    _ensure_columns(conn, "alm_task_snapshots", SNAPSHOT_STRUCTURED_COLUMN_DEFS)
    conn.execute("CREATE INDEX IF NOT EXISTS idx_alm_assign_uuid ON alm_task_snapshots(assign_uuid)")
    conn.execute("CREATE INDEX IF NOT EXISTS idx_alm_status_uuid ON alm_task_snapshots(status_uuid)")
    conn.execute("CREATE INDEX IF NOT EXISTS idx_alm_project_uuid ON alm_task_snapshots(project_uuid)")
    conn.execute("CREATE INDEX IF NOT EXISTS idx_alm_owner_uuid ON alm_task_snapshots(owner_uuid)")
    conn.execute("CREATE INDEX IF NOT EXISTS idx_alm_task_uuid ON alm_task_snapshots(task_uuid)")
    conn.execute("CREATE INDEX IF NOT EXISTS idx_alm_task_key ON alm_task_snapshots(task_key)")
    conn.execute(
        "CREATE INDEX IF NOT EXISTS idx_alm_work_sprint_uuid ON alm_task_snapshots(sprint_uuid)"
    )
    conn.execute(
        "CREATE INDEX IF NOT EXISTS idx_alm_work_parent_uuid ON alm_task_snapshots(parent_uuid)"
    )
    conn.execute(
        "CREATE INDEX IF NOT EXISTS idx_alm_work_task_number ON alm_task_snapshots(task_number)"
    )

def _ensure_defect_snapshots_table(conn: sqlite3.Connection) -> None:
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS alm_defect_snapshots (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            task_uuid TEXT NOT NULL UNIQUE,
            task_key TEXT,
            content_hash TEXT NOT NULL,
            raw_json TEXT NOT NULL,
            fetched_at TEXT NOT NULL
        )
        """
    )
    _ensure_columns(conn, "alm_defect_snapshots", SNAPSHOT_STRUCTURED_COLUMN_DEFS)
    conn.execute(
        "CREATE INDEX IF NOT EXISTS idx_alm_defect_assign_uuid ON alm_defect_snapshots(assign_uuid)"
    )
    conn.execute(
        "CREATE INDEX IF NOT EXISTS idx_alm_defect_owner_uuid ON alm_defect_snapshots(owner_uuid)"
    )
    conn.execute(
        "CREATE INDEX IF NOT EXISTS idx_alm_defect_task_uuid ON alm_defect_snapshots(task_uuid)"
    )
    conn.execute(
        "CREATE INDEX IF NOT EXISTS idx_alm_defect_project_uuid ON alm_defect_snapshots(project_uuid)"
    )
    conn.execute(
        "CREATE INDEX IF NOT EXISTS idx_alm_defect_sprint_uuid ON alm_defect_snapshots(sprint_uuid)"
    )
    conn.execute(
        "CREATE INDEX IF NOT EXISTS idx_alm_defect_parent_uuid ON alm_defect_snapshots(parent_uuid)"
    )
    conn.execute(
        "CREATE INDEX IF NOT EXISTS idx_alm_defect_task_number ON alm_defect_snapshots(task_number)"
    )

def _table_exists(conn: sqlite3.Connection, table: str) -> bool:
    row = conn.execute(
        "SELECT 1 FROM sqlite_master WHERE type = 'table' AND name = ?",
        (table,),
    ).fetchone()
    return row is not None

def _snapshot_table_uses_content_hash_unique(conn: sqlite3.Connection, table: str) -> bool:
    for _seq, name, unique, *_rest in conn.execute(f"PRAGMA index_list({table})"):
        if not unique:
            continue
        columns = [row[2] for row in conn.execute(f"PRAGMA index_info({name})")]
        if columns == ["content_hash"]:
            return True
    return False

def _migrate_snapshot_table_to_uuid_upsert(
    conn: sqlite3.Connection,
    table: str,
    *,
    defect: bool,
) -> None:
    if not _table_exists(conn, table):
        return
    if not _snapshot_table_uses_content_hash_unique(conn, table):
        return

    temp_table = f"{table}__migrate"
    conn.execute(f"DROP TABLE IF EXISTS {temp_table}")

    shared_columns = """
            task_uuid TEXT NOT NULL UNIQUE,
            task_key TEXT,
            content_hash TEXT NOT NULL,
            assign_uuid TEXT,
            assign_name TEXT,
            task_name TEXT,
            create_time_raw TEXT,
            deadline TEXT,
            server_update_stamp TEXT,
            task_number TEXT,
            status_uuid TEXT,
            status_name TEXT,
            status_category TEXT,
            project_uuid TEXT,
            project_name TEXT,
            owner_uuid TEXT,
            owner_name TEXT,
            priority_uuid TEXT,
            priority_value TEXT
    """
    tail_columns = """
            raw_json TEXT NOT NULL,
            fetched_at TEXT NOT NULL
    """
    defect_extra_columns = """
            sprint_uuid TEXT,
            sprint_name TEXT,
            issue_type_uuid TEXT,
            sub_issue_type_uuid TEXT,
    """
    if defect:
        create_sql = f"""
            CREATE TABLE {temp_table} (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                {shared_columns},
                {defect_extra_columns}
                {tail_columns}
            )
        """
        select_columns = """
            task_uuid, task_key, content_hash,
            assign_uuid, assign_name, task_name, create_time_raw,
            deadline, server_update_stamp, task_number,
            status_uuid, status_name, status_category,
            project_uuid, project_name, owner_uuid, owner_name,
            priority_uuid, priority_value,
            sprint_uuid, sprint_name, issue_type_uuid, sub_issue_type_uuid,
            raw_json, fetched_at
        """
    else:
        create_sql = f"""
            CREATE TABLE {temp_table} (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                {shared_columns},
                {tail_columns}
            )
        """
        select_columns = """
            task_uuid, task_key, content_hash,
            assign_uuid, assign_name, task_name, create_time_raw,
            deadline, server_update_stamp, task_number,
            status_uuid, status_name, status_category,
            project_uuid, project_name, owner_uuid, owner_name,
            priority_uuid, priority_value,
            raw_json, fetched_at
        """

    conn.execute(create_sql)
    conn.execute(
        f"""
        INSERT INTO {temp_table} ({select_columns})
        SELECT {select_columns}
        FROM (
            SELECT {select_columns},
                ROW_NUMBER() OVER (
                    PARTITION BY task_uuid
                    ORDER BY fetched_at DESC, id DESC
                ) AS _rn
            FROM {table}
            WHERE TRIM(COALESCE(task_uuid, '')) != ''
        )
        WHERE _rn = 1
        """
    )
    conn.execute(f"DROP TABLE {table}")
    conn.execute(f"ALTER TABLE {temp_table} RENAME TO {table}")

    if defect:
        conn.execute(
            "CREATE INDEX IF NOT EXISTS idx_alm_defect_assign_uuid ON alm_defect_snapshots(assign_uuid)"
        )
        conn.execute(
            "CREATE INDEX IF NOT EXISTS idx_alm_defect_owner_uuid ON alm_defect_snapshots(owner_uuid)"
        )
        conn.execute(
            "CREATE INDEX IF NOT EXISTS idx_alm_defect_task_uuid ON alm_defect_snapshots(task_uuid)"
        )
        conn.execute(
            "CREATE INDEX IF NOT EXISTS idx_alm_defect_project_uuid ON alm_defect_snapshots(project_uuid)"
        )
        conn.execute(
            "CREATE INDEX IF NOT EXISTS idx_alm_defect_sprint_uuid ON alm_defect_snapshots(sprint_uuid)"
        )
    else:
        conn.execute("CREATE INDEX IF NOT EXISTS idx_alm_assign_uuid ON alm_task_snapshots(assign_uuid)")
        conn.execute("CREATE INDEX IF NOT EXISTS idx_alm_status_uuid ON alm_task_snapshots(status_uuid)")
        conn.execute("CREATE INDEX IF NOT EXISTS idx_alm_project_uuid ON alm_task_snapshots(project_uuid)")
        conn.execute("CREATE INDEX IF NOT EXISTS idx_alm_owner_uuid ON alm_task_snapshots(owner_uuid)")
        conn.execute("CREATE INDEX IF NOT EXISTS idx_alm_task_uuid ON alm_task_snapshots(task_uuid)")
        conn.execute("CREATE INDEX IF NOT EXISTS idx_alm_task_key ON alm_task_snapshots(task_key)")

def _run_schema_migrations(conn: sqlite3.Connection) -> None:
    version = int(conn.execute("PRAGMA user_version").fetchone()[0] or 0)
    if version >= ALM_TASK_DB_SCHEMA_VERSION:
        return

    if version < 1:
        _migrate_snapshot_table_to_uuid_upsert(conn, "alm_task_snapshots", defect=False)
        _migrate_snapshot_table_to_uuid_upsert(conn, "alm_defect_snapshots", defect=True)

    if version < 2:
        _ensure_columns(conn, "alm_task_snapshots", SNAPSHOT_STRUCTURED_COLUMN_DEFS)
        _ensure_columns(conn, "alm_defect_snapshots", SNAPSHOT_STRUCTURED_COLUMN_DEFS)
        from .alm_task_db_save import _backfill_structured_fields

        _backfill_structured_fields(conn, "alm_task_snapshots", force=True)
        _backfill_structured_fields(conn, "alm_defect_snapshots", force=True)

    if version < 3:
        from .alm_test_case_db import _ensure_test_case_snapshots_table

        _ensure_test_case_snapshots_table(conn)

    if version < 4:
        _ensure_columns(
            conn,
            "alm_task_snapshots",
            {"description_text": "TEXT"},
        )
        _ensure_columns(
            conn,
            "alm_defect_snapshots",
            {"description_text": "TEXT"},
        )
        from .alm_task_db_save import _backfill_structured_fields

        _backfill_structured_fields(conn, "alm_task_snapshots", force=False)
        _backfill_structured_fields(conn, "alm_defect_snapshots", force=False)

    if version < 5:
        _ensure_columns(
            conn,
            "alm_task_snapshots",
            {"rdm_project_number": "TEXT"},
        )
        from .alm_task_db_save import _backfill_structured_fields

        _backfill_structured_fields(conn, "alm_task_snapshots", force=False)

    if version < 6:
        _ensure_columns(
            conn,
            "alm_task_snapshots",
            {"completed_item_appear_time_raw": "TEXT"},
        )
        from .alm_task_db_save import _backfill_structured_fields

        _backfill_structured_fields(conn, "alm_task_snapshots", force=False)

    if version < 7:
        defect_type_columns = {
            "defect_software_type_value": "TEXT",
            "defect_software_type_bg_color": "TEXT",
            "defect_software_type_color": "TEXT",
        }
        _ensure_columns(conn, "alm_task_snapshots", defect_type_columns)
        _ensure_columns(conn, "alm_defect_snapshots", defect_type_columns)
        from .alm_task_db_save import _backfill_structured_fields

        _backfill_structured_fields(conn, "alm_task_snapshots", force=False)
        _backfill_structured_fields(conn, "alm_defect_snapshots", force=False)

    if version < 8:
        defect_level_columns = {
            "defect_level_value": "TEXT",
            "defect_level_bg_color": "TEXT",
            "defect_level_color": "TEXT",
        }
        _ensure_columns(conn, "alm_task_snapshots", defect_level_columns)
        _ensure_columns(conn, "alm_defect_snapshots", defect_level_columns)
        from .alm_task_db_save import _backfill_structured_fields

        _backfill_structured_fields(conn, "alm_task_snapshots", force=False)
        _backfill_structured_fields(conn, "alm_defect_snapshots", force=False)

    if version < 9:
        defect_quality_columns = {
            "defect_quality_value": "TEXT",
            "defect_quality_bg_color": "TEXT",
            "defect_quality_color": "TEXT",
        }
        _ensure_columns(conn, "alm_task_snapshots", defect_quality_columns)
        _ensure_columns(conn, "alm_defect_snapshots", defect_quality_columns)
        from .alm_task_db_save import _backfill_structured_fields

        _backfill_structured_fields(conn, "alm_task_snapshots", force=False)
        _backfill_structured_fields(conn, "alm_defect_snapshots", force=False)

    if version < 10:
        pending_regression_columns = {"defect_pending_regression_time_raw": "TEXT"}
        _ensure_columns(conn, "alm_task_snapshots", pending_regression_columns)
        _ensure_columns(conn, "alm_defect_snapshots", pending_regression_columns)
        from .alm_task_db_save import _backfill_structured_fields

        _backfill_structured_fields(conn, "alm_task_snapshots", force=False)
        _backfill_structured_fields(conn, "alm_defect_snapshots", force=False)

    if version < 11:
        stay_count_columns = {"defect_regression_fail_stay_count": "TEXT"}
        _ensure_columns(conn, "alm_task_snapshots", stay_count_columns)
        _ensure_columns(conn, "alm_defect_snapshots", stay_count_columns)
        from .alm_task_db_save import _backfill_structured_fields

        _backfill_structured_fields(conn, "alm_task_snapshots", force=False)
        _backfill_structured_fields(conn, "alm_defect_snapshots", force=False)

    if version < 12:
        escape_defect_columns = {
            "defect_software_problem_category_value": "TEXT",
            "defect_software_problem_category_bg_color": "TEXT",
            "defect_software_problem_category_color": "TEXT",
            "defect_stage_value": "TEXT",
            "defect_stage_bg_color": "TEXT",
            "defect_stage_color": "TEXT",
        }
        _ensure_columns(conn, "alm_task_snapshots", escape_defect_columns)
        _ensure_columns(conn, "alm_defect_snapshots", escape_defect_columns)
        from .alm_task_db_save import _backfill_structured_fields

        _backfill_structured_fields(conn, "alm_task_snapshots", force=False)
        _backfill_structured_fields(conn, "alm_defect_snapshots", force=False)

    conn.execute(f"PRAGMA user_version = {ALM_TASK_DB_SCHEMA_VERSION}")
    conn.commit()

def _bootstrap_database_schema(conn: sqlite3.Connection) -> None:
    _ensure_work_item_snapshots_table(conn)
    _ensure_defect_snapshots_table(conn)
    from .alm_test_case_db import _ensure_test_case_snapshots_table

    _ensure_test_case_snapshots_table(conn)
    _run_schema_migrations(conn)


def _connect() -> sqlite3.Connection:
    _alm_db_lock.acquire()
    try:
        path = get_alm_task_db_path()
        os.makedirs(os.path.dirname(path), exist_ok=True)
        conn = sqlite3.connect(path, timeout=30.0, check_same_thread=False)
        _configure_sqlite_connection(conn)
        _bootstrap_database_schema(conn)
        return _LockedSqliteConnection(conn, _alm_db_lock)
    except Exception:
        _alm_db_lock.release()
        raise

def _ensure_columns(conn: sqlite3.Connection, table: str, columns: dict[str, str]) -> None:
    existing_columns = {row[1] for row in conn.execute(f"PRAGMA table_info({table})")}
    for column, definition in columns.items():
        if column not in existing_columns:
            conn.execute(f"ALTER TABLE {table} ADD COLUMN {column} {definition}")
