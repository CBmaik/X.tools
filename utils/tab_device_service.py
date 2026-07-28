"""Tab 级设备服务：devices.db 唯一运行时访问层。"""

from __future__ import annotations

import hashlib
import os
import time
from typing import Any

from utils.tab_device_paths import (
    get_logical_device_path,
    normalize_device_file_name,
    resolve_file_name_from_path,
)
from utils.logger import global_logger
from utils.tab_device_store import TabDeviceStore


def _now() -> float:
    return time.time()


def _opt_from_counts(points_count: int, events_count: int, services_count: int) -> int:
    return 2


def _event_started_int(item: dict | None) -> int:
    """事件「是否发布」→ SQLite INTEGER（默认 0）。"""
    if not isinstance(item, dict):
        return 0
    raw = item.get("started", item.get("is_started", False))
    if raw in (True, 1, "1", "true", "True", "yes", "on"):
        return 1
    try:
        return 1 if int(raw) else 0
    except (TypeError, ValueError):
        return 0


def _event_started_bool(row) -> bool:
    """从 sqlite Row/映射读取 started，缺列视为 False。"""
    try:
        keys = row.keys() if hasattr(row, "keys") else ()
        if keys and "started" not in keys:
            return False
        return bool(int(row["started"] or 0))
    except (KeyError, IndexError, TypeError, ValueError):
        return False


class TabDeviceService:
    """Tab 级 devices.db 的统一数据访问层。"""

    @staticmethod
    def _store(tab_title: str) -> TabDeviceStore:
        return TabDeviceStore.for_tab(tab_title)

    @staticmethod
    def _get_device_row(conn, tab_title: str, file_name: str):

        file_name = normalize_device_file_name(file_name)
        row = conn.execute(
            "SELECT * FROM devices WHERE lower(trim(file_name)) = lower(trim(?))",
            (file_name,),
        ).fetchone()
        return row

    @staticmethod
    def _purge_device_children(conn, device_id: int) -> None:
        """清理指定 device_id 下全部子表数据（删除设备 / 导入前防孤儿冲突）。"""
        device_id = int(device_id)
        conn.execute(
            "DELETE FROM event_out_params WHERE event_id IN "
            "(SELECT id FROM events WHERE device_id = ?)",
            (device_id,),
        )
        conn.execute("DELETE FROM events WHERE device_id = ?", (device_id,))
        conn.execute("DELETE FROM point_sync WHERE device_id = ?", (device_id,))
        conn.execute("DELETE FROM points WHERE device_id = ?", (device_id,))
        conn.execute("DELETE FROM services WHERE device_id = ?", (device_id,))
        try:
            conn.execute("DELETE FROM param_config WHERE device_id = ?", (device_id,))
        except Exception:
            pass
        conn.execute("DELETE FROM device_stats WHERE device_id = ?", (device_id,))
        conn.execute("DELETE FROM migration_log WHERE device_id = ?", (device_id,))

    @staticmethod
    def _dedupe_points_by_key(points: list | None) -> list[dict]:
        """按 key 去重（后者覆盖前者），并跳过空标识符。"""
        by_key: dict[str, dict] = {}
        for item in points or []:
            if not isinstance(item, dict):
                continue
            key = str(item.get("key") or "").strip()
            if not key:
                continue
            by_key[key] = item
        return list(by_key.values())

    @staticmethod
    def _touch_device_mtime(conn, device_id: int) -> None:
        conn.execute(
            "UPDATE devices SET mtime = ? WHERE id = ?",
            (_now(), device_id),
        )

    @staticmethod
    def _refresh_device_stats(conn, device_id: int) -> None:
        points = conn.execute(
            "SELECT COUNT(*) FROM points WHERE device_id = ?", (device_id,)
        ).fetchone()[0]
        events = conn.execute(
            "SELECT COUNT(*) FROM events WHERE device_id = ?", (device_id,)
        ).fetchone()[0]
        services = conn.execute(
            "SELECT COUNT(*) FROM services WHERE device_id = ?", (device_id,)
        ).fetchone()[0]
        conn.execute(
            """
            INSERT INTO device_stats (device_id, points_count, events_count, services_count)
            VALUES (?, ?, ?, ?)
            ON CONFLICT(device_id) DO UPDATE SET
                points_count = excluded.points_count,
                events_count = excluded.events_count,
                services_count = excluded.services_count
            """,
            (device_id, points, events, services),
        )

    @classmethod
    def device_exists(cls, tab_title: str, file_name: str) -> bool:
        store = cls._store(tab_title)
        if not store.tab_db_exists():
            return False
        store.ensure_schema()
        with store.connection() as conn:
            row = cls._get_device_row(conn, tab_title, file_name)
            return row is not None

    @classmethod
    def find_by_dev_key(cls, tab_title: str, dev_key: str) -> str | None:
        dev_key = cls._normalize_dev_key(dev_key)
        if not dev_key:
            return None
        store = cls._store(tab_title)
        if not store.tab_db_exists():
            return None
        store.ensure_schema()
        with store.connection() as conn:
            row = conn.execute(
                "SELECT file_name FROM devices WHERE lower(trim(dev_key)) = lower(trim(?))",
                (dev_key,),
            ).fetchone()
            return str(row["file_name"]) if row else None

    @classmethod
    def find_file_name_by_dev_sn(cls, tab_title: str, dev_sn: str) -> str | None:
        dev_sn = str(dev_sn or "").strip()
        if not dev_sn:
            return None
        store = cls._store(tab_title)
        if not store.tab_db_exists():
            return None
        store.ensure_schema()
        with store.connection() as conn:
            row = conn.execute(
                "SELECT file_name FROM devices WHERE trim(dev_sn) = trim(?) LIMIT 1",
                (dev_sn,),
            ).fetchone()
            return str(row["file_name"]) if row else None

    @classmethod
    def list_devices(
        cls,
        tab_title: str,
        disabled_map: dict[str, bool] | None = None,
    ) -> list[tuple]:
        """返回与 LoadFilesWorker 兼容的 8 元组列表。"""
        disabled_map = disabled_map or {}
        store = cls._store(tab_title)
        if not store.tab_db_exists():
            return []
        store.ensure_schema()
        items: list[tuple] = []
        with store.connection() as conn:
            rows = conn.execute(
                """
                SELECT d.file_name, d.dev_key, d.dev_sn, d.ctime,
                       COALESCE(s.points_count, 0),
                       COALESCE(s.events_count, 0),
                       COALESCE(s.services_count, 0)
                FROM devices d
                LEFT JOIN device_stats s ON s.device_id = d.id
                ORDER BY d.ctime DESC, d.file_name
                """
            ).fetchall()
            for row in rows:
                file_name = str(row["file_name"])
                is_disabled = bool(disabled_map.get(file_name, False))
                opt = _opt_from_counts(row[4], row[5], row[6])
                items.append(
                    (
                        file_name,
                        int(row[4]),
                        int(row[5]),
                        int(row[6]),
                        str(row["dev_key"] or ""),
                        str(row["dev_sn"] or ""),
                        is_disabled,
                        opt,
                    )
                )
        return items

    @classmethod
    def get_file_info(cls, tab_title: str, file_name: str) -> tuple:
        store = cls._store(tab_title)
        if not store.tab_db_exists():
            return 0, 0, 0, "", "", 1
        store.ensure_schema()
        with store.connection() as conn:
            row = conn.execute(
                """
                SELECT d.dev_key, d.dev_sn,
                       COALESCE(s.points_count, 0),
                       COALESCE(s.events_count, 0),
                       COALESCE(s.services_count, 0)
                FROM devices d
                LEFT JOIN device_stats s ON s.device_id = d.id
                WHERE d.file_name = ?
                """,
                (file_name,),
            ).fetchone()
            if not row:
                return 0, 0, 0, "", "", 1
            return (
                int(row[2]),
                int(row[3]),
                int(row[4]),
                str(row["dev_key"] or ""),
                str(row["dev_sn"] or ""),
                _opt_from_counts(int(row[2]), int(row[3]), int(row[4])),
            )

    @classmethod
    def read_device(
        cls,
        tab_title: str,
        file_name: str,
        page_size=None,
        page=1,
        table_name=None,
    ) -> dict:
        data: dict[str, Any] = {
            "points": [],
            "events": [],
            "services": [],
            "devKey": "",
            "devSn": "",
            "param": {},
            "measurePoints": [],
        }
        store = cls._store(tab_title)
        if not store.tab_db_exists():
            return data
        store.ensure_schema()
        with store.connection() as conn:
            device = cls._get_device_row(conn, tab_title, file_name)
            if not device:
                global_logger.error(f"设备不存在(per_tab): {tab_title}/{file_name}")
                return data
            device_id = int(device["id"])
            data["devKey"] = str(device["dev_key"] or "")
            data["devSn"] = str(device["dev_sn"] or "")

            if not table_name or table_name == "points":
                sync_rows = conn.execute(
                    "SELECT point_key, strategy, param FROM point_sync WHERE device_id = ?",
                    (device_id,),
                ).fetchall()
                sync_map: dict[str, list] = {}
                for sr in sync_rows:
                    pk = str(sr["point_key"])
                    sync_map.setdefault(pk, []).append(
                        {
                            "strategy": str(sr["strategy"]),
                            "param": int(sr["param"]) if sr["param"] else 0,
                        }
                    )

                query = "SELECT * FROM points WHERE device_id = ? ORDER BY id"
                params = (device_id,)
                if page_size:
                    total = conn.execute(
                        "SELECT COUNT(*) FROM points WHERE device_id = ?",
                        (device_id,),
                    ).fetchone()[0]
                    offset = (page - 1) * page_size
                    query += " LIMIT ? OFFSET ?"
                    params = (device_id, page_size, offset)
                    data["pagination"] = {
                        "total": total,
                        "page": page,
                        "page_size": page_size,
                        "total_pages": (total + page_size - 1) // page_size,
                    }

                for row in conn.execute(query, params).fetchall():
                    point_key = str(row["key"])
                    item = {
                        "_name": str(row["_name"]),
                        "key": point_key,
                        "val": str(row["val"]) if row["val"] else "",
                        "ts": int(row["ts"]) if row["ts"] else 0,
                        "unit": str(row["unit"]) if row["unit"] else "",
                        "readWrite": str(row["read_write"]) if row["read_write"] else "",
                        "dataType": str(row["data_type"]) if row["data_type"] else "",
                    }
                    if point_key in sync_map:
                        item["sync"] = sync_map[point_key]
                    data["points"].append(item)

            if not table_name or table_name == "events":
                base = """
                    SELECT e.*, GROUP_CONCAT(ep.key) as point_keys,
                           GROUP_CONCAT(ep.val) as param_vals
                    FROM events e
                    LEFT JOIN event_out_params ep ON e.id = ep.event_id
                    WHERE e.device_id = ?
                """
                if page_size:
                    total = conn.execute(
                        "SELECT COUNT(*) FROM events WHERE device_id = ?",
                        (device_id,),
                    ).fetchone()[0]
                    offset = (page - 1) * page_size
                    q = base + " GROUP BY e.id ORDER BY e.id LIMIT ? OFFSET ?"
                    rows = conn.execute(q, (device_id, page_size, offset)).fetchall()
                    data["pagination"] = {
                        "total": total,
                        "page": page,
                        "page_size": page_size,
                        "total_pages": (total + page_size - 1) // page_size,
                    }
                else:
                    q = base + " GROUP BY e.id ORDER BY e.id"
                    rows = conn.execute(q, (device_id,)).fetchall()

                for row in rows:
                    point_keys = row["point_keys"].split(",") if row["point_keys"] else []
                    param_vals = row["param_vals"].split(",") if row["param_vals"] else []
                    out_params = []
                    for i, key in enumerate(point_keys):
                        if i < len(param_vals):
                            out_params.append(
                                {
                                    "key": key,
                                    "val": param_vals[i],
                                    "ts": int(row["ts"]) if row["ts"] else 0,
                                }
                            )
                    data["events"].append(
                        {
                            "type": str(row["type"]) if row["type"] else "",
                            "code": str(row["code"]) if row["code"] else "",
                            "ts": int(row["ts"]) if row["ts"] else 0,
                            "outParams": out_params,
                            "_name": str(row["_name"]) if row["_name"] else "",
                            "expression": str(row["expression"]) if row["expression"] else "",
                            "started": _event_started_bool(row),
                        }
                    )

            if not table_name or table_name == "services":
                q = "SELECT * FROM services WHERE device_id = ? ORDER BY id"
                params: tuple = (device_id,)
                if page_size:
                    total = conn.execute(
                        "SELECT COUNT(*) FROM services WHERE device_id = ?",
                        (device_id,),
                    ).fetchone()[0]
                    offset = (page - 1) * page_size
                    q += " LIMIT ? OFFSET ?"
                    params = (device_id, page_size, offset)
                    data["pagination"] = {
                        "total": total,
                        "page": page,
                        "page_size": page_size,
                        "total_pages": (total + page_size - 1) // page_size,
                    }
                for row in conn.execute(q, params).fetchall():
                    data["services"].append(
                        {
                            "key": str(row["key"]),
                            "val": str(row["val"]) if row["val"] else "",
                            "ts": int(row["ts"]) if row["ts"] else 0,
                            "identifier": str(row["identifier"]) if row["identifier"] else "",
                            "ServiceName": str(row["ServiceName"]) if row["ServiceName"] else "",
                        }
                    )

            if not table_name or table_name == "param":
                for row in conn.execute(
                    "SELECT param_key, param_value FROM param_config WHERE device_id = ?",
                    (device_id,),
                ).fetchall():
                    data["param"][row["param_key"]] = str(row["param_value"])

        return data

    @staticmethod
    def _normalize_dev_key(dev_key: str) -> str:
        return str(dev_key or "").strip().lower()

    @classmethod
    def create_device(
        cls,
        tab_title: str,
        file_name: str,
        dev_key: str,
        dev_sn: str = "",
        param_data: dict | None = None,
    ) -> bool:
        import sqlite3

        from utils.base_classes import BaseUtils

        file_name = normalize_device_file_name(file_name)
        dev_key = cls._normalize_dev_key(dev_key)
        dev_sn = str(dev_sn or "")

        if dev_key:
            valid, message = BaseUtils.validate_dev_key(dev_key)
            if not valid:
                global_logger.warning(
                    f"创建设备失败(dev_key 非法): {tab_title}/{file_name}, {message}"
                )
                return False

        store = cls._store(tab_title)
        try:
            with store.get_write_lock():
                store.ensure_schema()
                with store.connection() as conn:
                    existing = cls._get_device_row(conn, tab_title, file_name)
                    if existing:
                        global_logger.warning(f"设备已存在(per_tab): {file_name}")
                        return False

                    if not dev_key:
                        try:
                            dev_key = cls._generate_unique_dev_key(conn)
                        except Exception as e:
                            global_logger.error(
                                f"创建设备失败(生成 dev_key): {tab_title}/{file_name}, {e}"
                            )
                            return False

                    if not cls._dev_key_available(conn, dev_key):
                        global_logger.warning(
                            f"dev_key 已存在(per_tab): {dev_key}, tab={tab_title}"
                        )
                        return False

                    now = _now()
                    cur = conn.execute(
                        """
                        INSERT INTO devices (file_name, dev_key, dev_sn, ctime, mtime)
                        VALUES (?, ?, ?, ?, ?)
                        """,
                        (file_name, dev_key, dev_sn, now, now),
                    )
                    device_id = int(cur.lastrowid)
                    cls._purge_device_children(conn, device_id)
                    conn.execute(
                        """
                        INSERT OR IGNORE INTO device_stats
                        (device_id, points_count, events_count, services_count)
                        VALUES (?, 0, 0, 0)
                        """,
                        (device_id,),
                    )
                    conn.execute(
                        """
                        INSERT INTO points
                        (device_id, _name, key, val, read_write, data_type)
                        VALUES (?, ?, ?, ?, ?, ?)
                        """,
                        (
                            device_id,
                            "设备连接状态",
                            "@online_status",
                            "${fixed}:1",
                            "r",
                            "ENUM",
                        ),
                    )
                    default_param = {
                        "protocol": "ModbusRTU",
                        "address": "000000241122",
                        "baudRate": 19200,
                        "dataBits": 8,
                        "parityBit": "Even",
                        "stopBit": 1,
                        "port": "/dev/ttyS4",
                    }
                    final_param = param_data if param_data else default_param
                    for key, value in final_param.items():
                        conn.execute(
                            """
                            INSERT INTO param_config (device_id, param_key, param_value)
                            VALUES (?, ?, ?)
                            """,
                            (device_id, str(key), str(value)),
                        )
                    cls._refresh_device_stats(conn, device_id)
                    conn.commit()
            global_logger.info(f"创建 Tab 设备: {tab_title}/{file_name}")
            return True
        except sqlite3.IntegrityError as e:
            global_logger.error(f"创建设备失败(唯一约束): {tab_title}/{file_name}, {e}")
            return False
        except Exception as e:
            global_logger.error(f"创建设备失败: {tab_title}/{file_name}, {e}")
            return False

    @staticmethod
    def _dev_key_available(conn, dev_key: str) -> bool:
        dev_key = TabDeviceService._normalize_dev_key(dev_key)
        if not dev_key:
            return True
        row = conn.execute(
            "SELECT 1 FROM devices WHERE lower(trim(dev_key)) = lower(trim(?)) LIMIT 1",
            (dev_key,),
        ).fetchone()
        return row is None

    @staticmethod
    def _generate_unique_dev_key(conn) -> str:
        import secrets
        import string

        alphabet = string.ascii_lowercase + string.digits
        for _ in range(200):
            candidate = "".join(secrets.choice(alphabet) for _ in range(15))
            if TabDeviceService._dev_key_available(conn, candidate):
                return candidate
        raise RuntimeError("无法生成唯一 dev_key")

    @classmethod
    def import_device_from_dict(
        cls,
        tab_title: str,
        file_name: str,
        file_data: dict,
        source_path: str | None = None,
        ctime: float | None = None,
    ) -> int | None:
        """从 legacy read_db_file 结果导入一台设备，返回 device_id。"""
        store = cls._store(tab_title)
        with store.get_write_lock():
            store.ensure_schema()
            with store.connection() as conn:
                existing = cls._get_device_row(conn, tab_title, file_name)
                if existing:
                    return int(existing["id"])

                dev_key = cls._normalize_dev_key(str(file_data.get("devKey") or ""))
                dev_sn = str(file_data.get("devSn") or "")
                if dev_key and not cls._dev_key_available(conn, dev_key):
                    global_logger.warning(
                        f"跳过重复 dev_key 设备导入: {tab_title}/{file_name} dev_key={dev_key}"
                    )
                    return None

                now = _now()
                cur = conn.execute(
                    """
                    INSERT INTO devices (file_name, dev_key, dev_sn, ctime, mtime)
                    VALUES (?, ?, ?, ?, ?)
                    """,
                    (file_name, dev_key, dev_sn, ctime or now, now),
                )
                device_id = int(cur.lastrowid)
                # 防孤儿 device_id 复用：先清掉该 id 下残留子行
                cls._purge_device_children(conn, device_id)

                for item in cls._dedupe_points_by_key(file_data.get("points")):
                    point_key = str(item.get("key") or "").strip()
                    conn.execute(
                        """
                        INSERT INTO points
                        (device_id, _name, key, val, ts, unit, read_write, data_type)
                        VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                        """,
                        (
                            device_id,
                            item.get("_name", ""),
                            point_key,
                            item.get("val", ""),
                            int(item.get("ts", 0)),
                            item.get("unit", ""),
                            item.get("readWrite", ""),
                            str(item.get("dataType") or item.get("modelPointDataType") or ""),
                        ),
                    )
                    for sync_item in item.get("sync") or []:
                        if isinstance(sync_item, dict) and "strategy" in sync_item:
                            conn.execute(
                                """
                                INSERT INTO point_sync (device_id, point_key, strategy, param)
                                VALUES (?, ?, ?, ?)
                                """,
                                (
                                    device_id,
                                    point_key,
                                    sync_item.get("strategy", ""),
                                    int(sync_item.get("param", 0)) if sync_item.get("param") else 0,
                                ),
                            )

                for item in file_data.get("events") or []:
                    cur_ev = conn.execute(
                        """
                        INSERT INTO events (_name, type, code, ts, expression, started, device_id)
                        VALUES (?, ?, ?, ?, ?, ?, ?)
                        """,
                        (
                            item.get("_name", ""),
                            item.get("eventType", item.get("type", "")),
                            item.get("identifier", item.get("code", "")),
                            int(item.get("ts", 0)),
                            item.get("expression", ""),
                            _event_started_int(item),
                            device_id,
                        ),
                    )
                    event_id = int(cur_ev.lastrowid)
                    for param in item.get("outParams") or []:
                        if isinstance(param, dict):
                            conn.execute(
                                """
                                INSERT INTO event_out_params (event_id, key, val, ts)
                                VALUES (?, ?, ?, ?)
                                """,
                                (
                                    event_id,
                                    param.get("key", ""),
                                    param.get("val", ""),
                                    int(item.get("ts", 0)),
                                ),
                            )

                for item in file_data.get("services") or []:
                    conn.execute(
                        """
                        INSERT INTO services
                        (device_id, key, val, ts, identifier, ServiceName)
                        VALUES (?, ?, ?, ?, ?, ?)
                        """,
                        (
                            device_id,
                            item.get("key", ""),
                            item.get("val", ""),
                            int(item.get("ts", 0)),
                            item.get("identifier", ""),
                            item.get("ServiceName", ""),
                        ),
                    )

                for key, value in (file_data.get("param") or {}).items():
                    conn.execute(
                        """
                        INSERT INTO param_config (device_id, param_key, param_value)
                        VALUES (?, ?, ?)
                        """,
                        (device_id, str(key), str(value)),
                    )

                cls._refresh_device_stats(conn, device_id)

                checksum = ""
                if source_path and os.path.isfile(source_path):
                    try:
                        with open(source_path, "rb") as fh:
                            checksum = hashlib.sha256(fh.read()).hexdigest()
                    except OSError:
                        pass
                conn.execute(
                    """
                    INSERT INTO migration_log
                    (device_id, source_path, checksum, status, migrated_at)
                    VALUES (?, ?, ?, ?, ?)
                    """,
                    (device_id, source_path or "", checksum, "ok", _now()),
                )
                conn.commit()
                return device_id

    @classmethod
    def update_db_file(
        cls,
        tab_title: str,
        file_name: str,
        file_path: str,
        updated_data: list,
        table_name: str | None = None,
    ) -> bool:
        if not updated_data:
            return True
        if not table_name:
            if updated_data and "type" in updated_data[0] and "code" in updated_data[0]:
                table_name = "events"
            elif updated_data and "identifier" in updated_data[0]:
                table_name = "services"
            else:
                table_name = "points"

        store = cls._store(tab_title)
        with store.get_write_lock():
            store.ensure_schema()
            with store.connection() as conn:
                device = cls._get_device_row(conn, tab_title, file_name)
                if not device:
                    return False
                device_id = int(device["id"])

                if table_name == "points":
                    existing_data = {}
                    for row in conn.execute(
                        "SELECT key, val, ts, unit, _name, data_type FROM points WHERE device_id = ?",
                        (device_id,),
                    ).fetchall():
                        existing_data[str(row["key"])] = {
                            "val": str(row["val"]) if row["val"] else "",
                            "ts": int(row["ts"]) if row["ts"] else 0,
                            "unit": str(row["unit"]) if row["unit"] else "",
                            "_name": str(row["_name"]) if row["_name"] else "",
                            "data_type": str(row["data_type"]) if row["data_type"] else "",
                        }

                    conn.execute("DELETE FROM point_sync WHERE device_id = ?", (device_id,))
                    conn.execute("DELETE FROM points WHERE device_id = ?", (device_id,))
                    changed_items = []
                    for item in cls._dedupe_points_by_key(updated_data):
                        point_key = str(item.get("key") or "").strip()
                        conn.execute(
                            """
                            INSERT INTO points
                            (device_id, _name, key, val, ts, unit, read_write, data_type)
                            VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                            """,
                            (
                                device_id,
                                item.get("_name", ""),
                                point_key,
                                item.get("val", ""),
                                int(item.get("ts", 0)),
                                item.get("unit", ""),
                                item.get("readWrite", ""),
                                str(item.get("dataType") or item.get("modelPointDataType") or ""),
                            ),
                        )
                        for sync_item in item.get("sync") or []:
                            if isinstance(sync_item, dict) and "strategy" in sync_item:
                                conn.execute(
                                    """
                                    INSERT INTO point_sync (device_id, point_key, strategy, param)
                                    VALUES (?, ?, ?, ?)
                                    """,
                                    (
                                        device_id,
                                        point_key,
                                        sync_item.get("strategy", ""),
                                        int(sync_item.get("param", 0)) if sync_item.get("param") else 0,
                                    ),
                                )
                        if point_key in existing_data:
                            old = existing_data[point_key]
                            new_dt = str(item.get("dataType") or item.get("modelPointDataType") or "")
                            if (
                                str(item.get("val", "")) != old["val"]
                                or int(item.get("ts", 0)) != old["ts"]
                                or str(item.get("unit", "")) != old["unit"]
                                or str(item.get("_name", "")) != old["_name"]
                                or new_dt != old.get("data_type", "")
                            ):
                                changed_items.append(item)
                        else:
                            changed_items.append(item)

                elif table_name == "events":
                    conn.execute(
                        "DELETE FROM event_out_params WHERE event_id IN "
                        "(SELECT id FROM events WHERE device_id = ?)",
                        (device_id,),
                    )
                    conn.execute("DELETE FROM events WHERE device_id = ?", (device_id,))
                    changed_items = list(updated_data)
                    for item in updated_data:
                        cur_ev = conn.execute(
                            """
                            INSERT INTO events (_name, type, code, ts, expression, started, device_id)
                            VALUES (?, ?, ?, ?, ?, ?, ?)
                            """,
                            (
                                item.get("_name", ""),
                                item.get("eventType", item.get("type", "")),
                                item.get("identifier", item.get("code", "")),
                                int(item.get("ts", 0)),
                                item.get("expression", ""),
                                _event_started_int(item),
                                device_id,
                            ),
                        )
                        event_id = int(cur_ev.lastrowid)
                        for param in item.get("outParams") or [{}]:
                            if isinstance(param, dict) and ("key" in param or "val" in param):
                                conn.execute(
                                    """
                                    INSERT INTO event_out_params (event_id, key, val, ts)
                                    VALUES (?, ?, ?, ?)
                                    """,
                                    (
                                        event_id,
                                        param.get("key", ""),
                                        param.get("val", ""),
                                        int(item.get("ts", 0)),
                                    ),
                                )
                elif table_name == "services":
                    conn.execute("DELETE FROM services WHERE device_id = ?", (device_id,))
                    changed_items = list(updated_data)
                    for item in updated_data:
                        conn.execute(
                            """
                            INSERT INTO services
                            (device_id, key, val, ts, identifier, ServiceName)
                            VALUES (?, ?, ?, ?, ?, ?)
                            """,
                            (
                                device_id,
                                item.get("key", ""),
                                item.get("val", ""),
                                int(item.get("ts", 0)),
                                item.get("identifier", ""),
                                item.get("ServiceName", ""),
                            ),
                        )
                else:
                    changed_items = []

                cls._refresh_device_stats(conn, device_id)
                cls._touch_device_mtime(conn, device_id)
                conn.commit()

        cls._notify_data_change(file_path, table_name, updated_data, changed_items if table_name == "points" else updated_data)
        return True

    @staticmethod
    def _notify_data_change(file_path, table_name, updated_data, changed_items):
        try:
            from utils.data_change_notifier import global_data_change_notifier

            if table_name == "points":
                if len(changed_items) == 1:
                    item = changed_items[0]
                    global_data_change_notifier.notify_data_changed(
                        file_path=file_path,
                        key=item.get("key", ""),
                        data={
                            "val": item.get("val", ""),
                            "ts": int(item.get("ts", 0)),
                            "unit": item.get("unit", ""),
                            "_name": item.get("_name", ""),
                        },
                    )
                elif len(changed_items) > 1:
                    for item in changed_items:
                        global_data_change_notifier.notify_data_changed(
                            file_path=file_path,
                            key=item.get("key", ""),
                            data={
                                "val": item.get("val", ""),
                                "ts": int(item.get("ts", 0)),
                                "unit": item.get("unit", ""),
                                "_name": item.get("_name", ""),
                            },
                        )
            elif updated_data and isinstance(updated_data, list) and updated_data and "key" in updated_data[0]:
                keys = [item.get("key", "") for item in updated_data if item.get("key")]
                global_data_change_notifier.notify_batch_changed(file_path=file_path, keys=keys)
        except Exception as e:
            global_logger.debug(f"per_tab 数据变更通知失败（不影响保存）: {e}")

    @classmethod
    def update_single_row(
        cls,
        tab_title: str,
        file_name: str,
        file_path: str,
        row_data: dict,
        table_name: str | None = None,
    ) -> bool:
        if not row_data:
            return True
        if not table_name:
            if "type" in row_data and "code" in row_data:
                table_name = "events"
            elif "identifier" in row_data:
                table_name = "services"
            else:
                table_name = "points"

        store = cls._store(tab_title)
        with store.get_write_lock():
            store.ensure_schema()
            with store.connection() as conn:
                device = cls._get_device_row(conn, tab_title, file_name)
                if not device:
                    return False
                device_id = int(device["id"])

                if table_name == "points":
                    point_key = row_data.get("key", "")
                    conn.execute(
                        """
                        UPDATE points SET _name=?, key=?, val=?, ts=?, unit=?, read_write=?, data_type=?
                        WHERE device_id=? AND key=? AND ts=?
                        """,
                        (
                            row_data.get("_name", ""),
                            point_key,
                            row_data.get("val", ""),
                            int(row_data.get("ts", 0)),
                            row_data.get("unit", ""),
                            row_data.get("readWrite", ""),
                            str(row_data.get("dataType") or row_data.get("modelPointDataType") or ""),
                            device_id,
                            point_key,
                            int(row_data.get("ts", 0)),
                        ),
                    )
                    if conn.total_changes == 0:
                        conn.execute("DELETE FROM points WHERE device_id=? AND key=?", (device_id, point_key))
                        conn.execute(
                            """
                            INSERT INTO points
                            (device_id, _name, key, val, ts, unit, read_write, data_type)
                            VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                            """,
                            (
                                device_id,
                                row_data.get("_name", ""),
                                point_key,
                                row_data.get("val", ""),
                                int(row_data.get("ts", 0)),
                                row_data.get("unit", ""),
                                row_data.get("readWrite", ""),
                                str(row_data.get("dataType") or row_data.get("modelPointDataType") or ""),
                            ),
                        )
                    conn.execute(
                        "DELETE FROM point_sync WHERE device_id=? AND point_key=?",
                        (device_id, point_key),
                    )
                    for sync_item in row_data.get("sync") or []:
                        if isinstance(sync_item, dict) and "strategy" in sync_item:
                            conn.execute(
                                """
                                INSERT INTO point_sync (device_id, point_key, strategy, param)
                                VALUES (?, ?, ?, ?)
                                """,
                                (
                                    device_id,
                                    point_key,
                                    sync_item.get("strategy", ""),
                                    int(sync_item.get("param", 0)) if sync_item.get("param") else 0,
                                ),
                            )
                elif table_name == "events":
                    event_code = row_data.get("identifier", row_data.get("code", ""))
                    conn.execute(
                        """
                        UPDATE events SET _name=?, type=?, code=?, ts=?, expression=?, started=?
                        WHERE device_id=? AND code=? AND ts=?
                        """,
                        (
                            row_data.get("_name", ""),
                            row_data.get("eventType", row_data.get("type", "")),
                            event_code,
                            int(row_data.get("ts", 0)),
                            row_data.get("expression", ""),
                            _event_started_int(row_data),
                            device_id,
                            event_code,
                            int(row_data.get("ts", 0)),
                        ),
                    )
                    if conn.total_changes == 0:
                        cur_ev = conn.execute(
                            """
                            INSERT INTO events (_name, type, code, ts, expression, started, device_id)
                            VALUES (?, ?, ?, ?, ?, ?, ?)
                            """,
                            (
                                row_data.get("_name", ""),
                                row_data.get("eventType", row_data.get("type", "")),
                                event_code,
                                int(row_data.get("ts", 0)),
                                row_data.get("expression", ""),
                                _event_started_int(row_data),
                                device_id,
                            ),
                        )
                        event_id = int(cur_ev.lastrowid)
                    else:
                        event_id = int(
                            conn.execute(
                                "SELECT id FROM events WHERE device_id=? AND code=? AND ts=?",
                                (device_id, event_code, int(row_data.get("ts", 0))),
                            ).fetchone()[0]
                        )
                    conn.execute("DELETE FROM event_out_params WHERE event_id=?", (event_id,))
                    for param in row_data.get("outParams") or [{}]:
                        if isinstance(param, dict) and ("key" in param or "val" in param):
                            conn.execute(
                                """
                                INSERT INTO event_out_params (event_id, key, val, ts)
                                VALUES (?, ?, ?, ?)
                                """,
                                (
                                    event_id,
                                    param.get("key", ""),
                                    param.get("val", ""),
                                    int(row_data.get("ts", 0)),
                                ),
                            )
                elif table_name == "services":
                    identifier = row_data.get("identifier", "")
                    conn.execute(
                        """
                        UPDATE services SET key=?, val=?, ts=?, identifier=?, ServiceName=?
                        WHERE device_id=? AND identifier=? AND ts=?
                        """,
                        (
                            row_data.get("key", ""),
                            row_data.get("val", ""),
                            int(row_data.get("ts", 0)),
                            identifier,
                            row_data.get("ServiceName", ""),
                            device_id,
                            identifier,
                            int(row_data.get("ts", 0)),
                        ),
                    )
                    if conn.total_changes == 0:
                        conn.execute(
                            """
                            INSERT INTO services
                            (device_id, key, val, ts, identifier, ServiceName)
                            VALUES (?, ?, ?, ?, ?, ?)
                            """,
                            (
                                device_id,
                                row_data.get("key", ""),
                                row_data.get("val", ""),
                                int(row_data.get("ts", 0)),
                                identifier,
                                row_data.get("ServiceName", ""),
                            ),
                        )

                cls._refresh_device_stats(conn, device_id)
                cls._touch_device_mtime(conn, device_id)
                conn.commit()

        cls._notify_data_change(file_path, table_name, [row_data], [row_data] if table_name == "points" else [row_data])
        return True

    @classmethod
    def update_device_info(
        cls,
        tab_title: str,
        old_file_name: str,
        new_file_name: str,
        new_dev_key: str,
        new_dev_sn: str = "",
        param_data: dict | None = None,
    ) -> bool:
        import sqlite3

        from utils.base_classes import BaseUtils

        old_file_name = normalize_device_file_name(old_file_name)
        new_file_name = normalize_device_file_name(new_file_name)
        incoming_key = cls._normalize_dev_key(new_dev_key)
        incoming_sn = str(new_dev_sn or "")

        store = cls._store(tab_title)
        try:
            with store.get_write_lock():
                store.ensure_schema()
                with store.connection() as conn:
                    device = cls._get_device_row(conn, tab_title, old_file_name)
                    if not device:
                        return False
                    device_id = int(device["id"])
                    old_key = cls._normalize_dev_key(str(device["dev_key"] or ""))
                    old_sn = str(device["dev_sn"] or "")
                    # 空值不覆盖已有字段，避免二次同步/编辑抹掉 sn、key
                    final_key = incoming_key or old_key
                    final_sn = incoming_sn if incoming_sn else old_sn

                    if final_key and final_key != old_key:
                        valid, message = BaseUtils.validate_dev_key(final_key)
                        if not valid:
                            global_logger.warning(
                                f"更新失败(dev_key 非法): {final_key}, {message}"
                            )
                            return False
                        dup = conn.execute(
                            """
                            SELECT file_name FROM devices
                            WHERE lower(trim(dev_key)) = lower(trim(?)) AND id != ?
                            """,
                            (final_key, device_id),
                        ).fetchone()
                        if dup:
                            global_logger.warning(f"更新失败，dev_key 已存在: {final_key}")
                            return False
                    conn.execute(
                        """
                        UPDATE devices SET file_name=?, dev_key=?, dev_sn=?, mtime=?
                        WHERE id=?
                        """,
                        (new_file_name, final_key, final_sn, _now(), device_id),
                    )
                    if param_data:
                        conn.execute("DELETE FROM param_config WHERE device_id=?", (device_id,))
                        for key, value in param_data.items():
                            conn.execute(
                                """
                                INSERT INTO param_config (device_id, param_key, param_value)
                                VALUES (?, ?, ?)
                                """,
                                (device_id, str(key), str(value)),
                            )
                    conn.commit()
        except sqlite3.IntegrityError as e:
            global_logger.error(f"更新设备信息失败(唯一约束): {old_file_name}, {e}")
            return False
        except Exception as e:
            global_logger.error(f"更新设备信息失败: {old_file_name}, {e}")
            return False

        if old_file_name != new_file_name:
            try:
                from utils.runtime_tuning import publish_tab_db_only_enabled
                from utils.tab_publish_store import TabPublishStore

                TabPublishStore.for_tab(tab_title).rename_file_name(
                    old_file_name, new_file_name
                )
                if not publish_tab_db_only_enabled():
                    from utils.db_manager import global_db_manager

                    global_db_manager.rename_file_name(
                        tab_title, old_file_name, new_file_name
                    )
            except Exception as e:
                global_logger.warning(f"同步发布数据 file_name 失败: {e}")
        return True

    @classmethod
    def delete_device(cls, tab_title: str, file_name: str) -> bool:
        store = cls._store(tab_title)
        with store.get_write_lock():
            store.ensure_schema()
            with store.connection() as conn:
                device = cls._get_device_row(conn, tab_title, file_name)
                if not device:
                    return False
                device_id = int(device["id"])
                cls._purge_device_children(conn, device_id)
                conn.execute("DELETE FROM devices WHERE id=?", (device_id,))
                conn.commit()
        try:
            from utils.runtime_tuning import publish_tab_db_only_enabled
            from utils.tab_publish_store import TabPublishStore

            TabPublishStore.for_tab(tab_title).delete_by_file_name(file_name)
            if not publish_tab_db_only_enabled():
                from utils.db_manager import global_db_manager

                global_db_manager.delete_by_file_name(tab_title, file_name)
        except Exception as e:
            global_logger.warning(f"删除发布数据失败: {e}")
        return True

    @classmethod
    def remove_bogus_publish_device_records(cls, tab_title: str) -> bool:
        """移除误将 publish.db 当作 legacy 设备导入的伪设备行（不删 publish.db 文件）。"""
        from utils.tab_publish_paths import TAB_PUBLISH_DB_FILENAME

        tab_title = str(tab_title or "").strip()
        if not tab_title:
            return False
        store = cls._store(tab_title)
        if not store.tab_db_exists():
            return False
        with store.get_write_lock():
            store.ensure_schema()
            with store.connection() as conn:
                device = cls._get_device_row(conn, tab_title, TAB_PUBLISH_DB_FILENAME)
                if not device:
                    return False
                device_id = int(device["id"])
                cls._purge_device_children(conn, device_id)
                conn.execute("DELETE FROM devices WHERE id=?", (device_id,))
                conn.commit()
        global_logger.info(
            f"已清理误导入设备记录: {tab_title}/{TAB_PUBLISH_DB_FILENAME}"
        )
        return True

    @classmethod
    def check_dev_key_unique_in_tab(
        cls,
        tab_title: str,
        dev_key: str,
        exclude_file_name: str | None = None,
    ) -> bool:

        normalized = dev_key.lower().strip() if dev_key else ""
        if not normalized:
            return True
        store = cls._store(tab_title)
        if not store.tab_db_exists():
            return True
        store.ensure_schema()
        exclude_file_name = (
            normalize_device_file_name(exclude_file_name) if exclude_file_name else None
        )
        with store.connection() as conn:
            rows = conn.execute("SELECT file_name, dev_key FROM devices").fetchall()
            for r in rows:
                fn = str(r["file_name"])
                if exclude_file_name and fn == exclude_file_name:
                    continue
                dk = str(r["dev_key"] or "").lower().strip()
                if dk and dk == normalized:
                    return False
        return True

    @classmethod
    def check_file_name_unique_in_tab(
        cls,
        tab_title: str,
        file_name: str,
        exclude_file_name: str | None = None,
    ) -> bool:

        file_name = normalize_device_file_name(file_name)
        exclude_file_name = (
            normalize_device_file_name(exclude_file_name) if exclude_file_name else None
        )
        store = cls._store(tab_title)
        if not store.tab_db_exists():
            return True
        store.ensure_schema()
        with store.connection() as conn:
            row = conn.execute(
                "SELECT file_name FROM devices WHERE lower(trim(file_name)) = lower(trim(?))",
                (file_name,),
            ).fetchone()
            if not row:
                return True
            if exclude_file_name and str(row["file_name"]).lower() == exclude_file_name.lower():
                return True
            return False

    @classmethod
    def get_device_mtime(cls, tab_title: str, file_name: str) -> float | None:
        store = cls._store(tab_title)
        if not store.tab_db_exists():
            return None
        store.ensure_schema()
        with store.connection() as conn:
            row = conn.execute(
                "SELECT mtime FROM devices WHERE file_name = ?",
                (file_name,),
            ).fetchone()
            if row and row["mtime"] is not None:
                return float(row["mtime"])
        return None

    @classmethod
    def upsert_edge_device(
        cls,
        tab_title: str,
        device_key: str,
        dev_sn: str = "",
        param_data: dict | None = None,
        file_name: str | None = None,
    ) -> bool:
        """Edge 同步：按 dev_key upsert 设备（per_tab）。"""
        target_name = file_name or f"edge-sync-{device_key}.db"
        existing_name = cls.find_by_dev_key(tab_title, device_key)
        if existing_name:
            return cls.update_device_info(
                tab_title, existing_name, existing_name, device_key, dev_sn, param_data
            )
        if cls.device_exists(tab_title, target_name):
            return cls.update_device_info(
                tab_title, target_name, target_name, device_key, dev_sn, param_data
            )
        return cls.create_device(tab_title, target_name, device_key, dev_sn, param_data)

    @classmethod
    def resolve_context(cls, file_path: str) -> tuple[str, str] | None:
        from utils.mqtt.device_source_sync import resolve_tab_title_from_device_path

        tab_title = resolve_tab_title_from_device_path(file_path)
        file_name = resolve_file_name_from_path(file_path)
        if tab_title and file_name:
            return tab_title, file_name
        return None

    @classmethod
    def clone_device(
        cls,
        tab_title: str,
        src_file_name: str,
        dst_file_name: str | None = None,
    ) -> str | None:
        """复制设备到同 Tab 新逻辑文件名，返回新设备虚拟路径。"""
        src_file_name = normalize_device_file_name(src_file_name)
        if not cls.device_exists(tab_title, src_file_name):
            global_logger.error(f"克隆源设备不存在: {tab_title}/{src_file_name}")
            return None

        if not dst_file_name:
            base, ext = os.path.splitext(src_file_name)
            stem = base
            dst_file_name = f"{stem}-副本{ext}"
            counter = 1
            while cls.device_exists(tab_title, dst_file_name):
                dst_file_name = f"{stem}-副本({counter}){ext}"
                counter += 1
        else:
            dst_file_name = normalize_device_file_name(dst_file_name)
            if cls.device_exists(tab_title, dst_file_name):
                global_logger.warning(f"克隆目标已存在: {tab_title}/{dst_file_name}")
                return None

        try:
            cls._store(tab_title).cleanup_orphan_rows()
        except Exception as e:
            global_logger.debug("克隆前清理孤儿行失败: %s", e)

        file_data = cls.read_device(tab_title, src_file_name)
        if not file_data:
            return None
        file_data = dict(file_data)
        file_data["devKey"] = ""

        device_id = cls.import_device_from_dict(tab_title, dst_file_name, file_data)
        if device_id is None:
            return None
        return get_logical_device_path(tab_title, dst_file_name)

    @classmethod
    def resolve(cls, file_path: str) -> tuple[str, str] | None:
        return cls.resolve_context(file_path)

    @classmethod
    def logical_path(cls, tab_title: str, file_name: str) -> str:
        return get_logical_device_path(tab_title, file_name)

    @classmethod
    def ensure_tab_ready(cls, tab_title: str) -> None:
        from utils.tab_device_migrator import maybe_migrate_tab

        cls.remove_bogus_publish_device_records(tab_title)
        maybe_migrate_tab(tab_title)
        try:
            cls._store(tab_title).cleanup_orphan_rows()
        except Exception as e:
            global_logger.debug("清理孤儿设备行失败: %s", e)

    @classmethod
    def read_file(cls, file_path: str, **kwargs):
        ctx = cls.resolve_context(file_path)
        if not ctx:
            return None
        return cls.read_device(ctx[0], ctx[1], **kwargs)

    @classmethod
    def get_file_info_from_path(cls, file_path: str) -> tuple:
        ctx = cls.resolve_context(file_path)
        if not ctx:
            return 0, 0, 0, "", "", 1
        return cls.get_file_info(ctx[0], ctx[1])

    @classmethod
    def get_points_data(cls, file_path: str):
        data = cls.read_file(file_path, table_name="points")
        return data.get("points", []) if data else []

    @classmethod
    def get_events_data(cls, file_path: str):
        data = cls.read_file(file_path, table_name="events")
        return data.get("events", []) if data else []

    @classmethod
    def get_services_data(cls, file_path: str):
        data = cls.read_file(file_path, table_name="services")
        return data.get("services", []) if data else []

    @classmethod
    def create_new_db_file(cls, file_path, dev_key, dev_sn="", param_data=None):
        ctx = cls.resolve_context(file_path)
        if not ctx:
            return False
        tab_title, file_name = ctx
        cls.ensure_tab_ready(tab_title)
        return cls.create_device(tab_title, file_name, dev_key, dev_sn, param_data)

    @classmethod
    def update_db_file_at_path(cls, file_path, updated_data, table_name=None):
        ctx = cls.resolve_context(file_path)
        if not ctx:
            return False
        tab_title, file_name = ctx
        return cls.update_db_file(tab_title, file_name, file_path, updated_data, table_name)

    @classmethod
    def update_single_row_at_path(cls, file_path, row_data, table_name=None):
        ctx = cls.resolve_context(file_path)
        if not ctx:
            return False
        tab_title, file_name = ctx
        return cls.update_single_row(tab_title, file_name, file_path, row_data, table_name)

    @classmethod
    def update_db_file_info(
        cls,
        old_file_path,
        new_file_path,
        new_dev_key,
        new_dev_sn="",
        param_data=None,
        tab_title=None,
    ):
        _ = tab_title
        ctx = cls.resolve_context(old_file_path)
        if not ctx:
            return False
        cls.ensure_tab_ready(ctx[0])
        old_tab, old_name = ctx
        new_name = resolve_file_name_from_path(new_file_path) or old_name
        return cls.update_device_info(
            old_tab, old_name, new_name, new_dev_key, new_dev_sn, param_data
        )

    @classmethod
    def delete_device_file(cls, file_path: str) -> bool:
        ctx = cls.resolve_context(file_path)
        if not ctx:
            return False
        cls.ensure_tab_ready(ctx[0])
        tab_title, file_name = ctx
        return cls.delete_device(tab_title, file_name)

    @classmethod
    def device_exists_fast(cls, file_path: str) -> bool:
        """主线程安全的存在性检查：不触发 ensure_tab_ready / 迁移。"""
        ctx = cls.resolve_context(file_path)
        if not ctx:
            return False
        tab_title, file_name = ctx
        store = cls._store(tab_title)
        if not store.tab_db_exists():
            return False
        try:
            with store.connection() as conn:
                return cls._get_device_row(conn, tab_title, file_name) is not None
        except Exception:
            try:
                store.ensure_schema()
                with store.connection() as conn:
                    return cls._get_device_row(conn, tab_title, file_name) is not None
            except Exception:
                return False

    @classmethod
    def device_exists_at_path(cls, file_path: str) -> bool:
        """完整路径存在性（含迁移）；仅用于后台 worker，勿在 GUI 热路径调用。"""
        ctx = cls.resolve_context(file_path)
        if not ctx:
            return False
        cls.ensure_tab_ready(ctx[0])
        return cls.device_exists(ctx[0], ctx[1])

    @classmethod
    def list_devices_for_tab(cls, tab_title: str, disabled_map: dict | None = None) -> list[tuple]:
        cls.ensure_tab_ready(tab_title)
        return cls.list_devices(tab_title, disabled_map)

    @classmethod
    def upsert_edge_device_at_path(
        cls,
        tab_title: str,
        file_path: str,
        dev_key: str,
        dev_sn: str = "",
        param_data=None,
    ) -> bool:
        file_name = resolve_file_name_from_path(file_path) or f"edge-sync-{dev_key}.db"
        cls.ensure_tab_ready(tab_title)
        return cls.upsert_edge_device(
            tab_title, dev_key, dev_sn, param_data, file_name=file_name
        )

    @classmethod
    def find_path_by_dev_key(cls, tab_title: str, dev_key: str) -> str | None:
        cls.ensure_tab_ready(tab_title)
        file_name = cls.find_by_dev_key(tab_title, dev_key)
        if file_name:
            return get_logical_device_path(tab_title, file_name)
        return None

    @classmethod
    def check_dev_key_unique(cls, dev_key, exclude_file_path=None, file_type=None):
        _ = file_type
        from utils.path_manager import global_path_manager
        from utils.mqtt.device_source_sync import resolve_tab_title_from_device_path

        normalized = cls._normalize_dev_key(dev_key)
        if not normalized:
            return True
        exclude_name = (
            normalize_device_file_name(resolve_file_name_from_path(exclude_file_path))
            if exclude_file_path
            else None
        )
        exclude_tab = (
            resolve_tab_title_from_device_path(exclude_file_path)
            if exclude_file_path
            else None
        )

        messagebody_dir = global_path_manager.get_messagebody_path()
        if not os.path.isdir(messagebody_dir):
            return True

        for tab_dir in os.listdir(messagebody_dir):
            tab_path = os.path.join(messagebody_dir, tab_dir)
            if not os.path.isdir(tab_path):
                continue
            if not cls.check_dev_key_unique_in_tab(
                tab_dir,
                normalized,
                exclude_file_name=exclude_name if exclude_tab == tab_dir else None,
            ):
                return False
        return True

    @classmethod
    def check_file_name_unique(cls, file_name, directory_path, exclude_file_path=None):
        tab_title = os.path.basename(directory_path.rstrip(os.sep))
        db_file_name = normalize_device_file_name(file_name)
        exclude_name = (
            normalize_device_file_name(resolve_file_name_from_path(exclude_file_path))
            if exclude_file_path
            else None
        )
        cls.ensure_tab_ready(tab_title)
        return cls.check_file_name_unique_in_tab(
            tab_title, db_file_name, exclude_file_name=exclude_name
        )

    @classmethod
    def get_device_mtime_for_path(cls, tab_title: str, file_name: str, file_path: str) -> float | None:
        _ = file_path
        return cls.get_device_mtime(tab_title, file_name)

    @classmethod
    def normalize_existing_dev_keys(cls, tab_title: str) -> int:
        """一次性将 Tab 内 dev_key 规范化为 lower(trim)，返回更新行数。"""
        store = cls._store(tab_title)
        if not store.tab_db_exists():
            return 0
        store.ensure_schema()
        updated = 0
        with store.get_write_lock():
            with store.connection() as conn:
                rows = conn.execute("SELECT id, dev_key FROM devices").fetchall()
                for row in rows:
                    normalized = cls._normalize_dev_key(str(row["dev_key"] or ""))
                    if normalized and normalized != str(row["dev_key"] or ""):
                        try:
                            conn.execute(
                                "UPDATE devices SET dev_key = ? WHERE id = ?",
                                (normalized, int(row["id"])),
                            )
                            updated += 1
                        except Exception as e:
                            global_logger.warning(
                                f"dev_key 规范化失败 id={row['id']}: {e}"
                            )
                conn.commit()
        return updated

    @classmethod
    def export_tab_snapshot(cls, tab_title: str) -> list[dict]:
        """导出 Tab 全部设备 JSON 快照。"""
        cls.ensure_tab_ready(tab_title)
        snapshot: list[dict] = []
        for item in cls.list_devices(tab_title):
            file_name = item[0]
            data = cls.read_device(tab_title, file_name)
            if data:
                data["_fileName"] = file_name
                snapshot.append(data)
        return snapshot


global_tab_device_service = TabDeviceService()
