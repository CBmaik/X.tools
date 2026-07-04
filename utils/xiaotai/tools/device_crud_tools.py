"""小泰AI设备文件CRUD工具类"""
from __future__ import annotations

import time
from enum import Enum
from typing import Any, Callable, TypedDict, Optional

from PyQt6.QtCore import QRunnable, QThreadPool, pyqtSlot

from utils.tab_device_store import TabDeviceStore
from utils.logger import global_logger


class DeviceCrudError(Enum):
    """设备CRUD错误类型枚举"""
    SUCCESS = 0
    DEVICE_NOT_FOUND = 1
    DEV_KEY_EXISTS = 2
    POINT_KEY_EXISTS = 3
    EVENT_NOT_FOUND = 4
    SERVICE_NOT_FOUND = 5
    INVALID_PARAMS = 6
    DATABASE_ERROR = 7
    PERMISSION_DENIED = 8
    BATCH_LIMIT_EXCEEDED = 9


class OperationResult(TypedDict):
    """统一操作结果返回格式"""
    success: bool
    error_code: int
    message: str
    data: Any | None


class DeviceInfo(TypedDict):
    id: int
    file_name: str
    dev_key: str
    dev_sn: str
    is_disabled: bool
    ctime: float
    mtime: float
    points_count: int
    events_count: int
    services_count: int


class PointInfo(TypedDict):
    id: int
    device_id: int
    _name: str
    key: str
    val: str
    ts: int
    unit: str
    read_write: str
    data_type: str


class EventInfo(TypedDict):
    id: int
    device_id: int
    _name: str
    type: str
    code: str
    ts: int
    expression: str


class ServiceInfo(TypedDict):
    id: int
    device_id: int
    key: str
    val: str
    ts: int
    identifier: str
    ServiceName: str


class _DeviceCache:
    """设备数据缓存机制"""
    _cache: dict[str, tuple[float, Any]] = {}  # key -> (timestamp, data)
    _TTL = 30  # 30秒缓存过期

    @classmethod
    def get(cls, key: str) -> Any | None:
        entry = cls._cache.get(key)
        if entry and time.time() - entry[0] < cls._TTL:
            return entry[1]
        return None

    @classmethod
    def set(cls, key: str, value: Any) -> None:
        cls._cache[key] = (time.time(), value)

    @classmethod
    def invalidate(cls, pattern: str) -> None:
        keys_to_remove = [k for k in cls._cache if pattern in k]
        for k in keys_to_remove:
            del cls._cache[k]


class _AsyncTask(QRunnable):
    """异步任务封装"""
    def __init__(self, func: Callable, args: tuple, callback: Callable | None = None):
        super().__init__()
        self._func = func
        self._args = args
        self._callback = callback

    @pyqtSlot()
    def run(self) -> None:
        try:
            result = self._func(*self._args)
            if self._callback:
                from utils.qt_main_thread import run_on_main_thread
                run_on_main_thread(lambda: self._callback(result))
        except Exception as e:
            global_logger.error(f"异步任务执行失败: {e}", exc_info=True)
            if self._callback:
                from utils.qt_main_thread import run_on_main_thread
                run_on_main_thread(lambda: self._callback(None))


class XiaotaiDeviceCrudTools:
    """小泰AI设备文件CRUD工具类"""

    _instance: "XiaotaiDeviceCrudTools | None" = None

    def __new__(cls):
        if cls._instance is None:
            cls._instance = super().__new__(cls)
            cls._instance._pool = QThreadPool.globalInstance()
        return cls._instance

    def _execute_async(self, func: Callable, *args, callback: Callable | None = None) -> None:
        """异步执行数据库操作"""
        task = _AsyncTask(func, args, callback)
        self._pool.start(task)

    # ==================== 设备文件操作 ====================

    def query_devices(self, tab_title: str) -> list[DeviceInfo]:
        """
        查询当前页签的所有设备
        
        Args:
            tab_title: 页签标题
            
        Returns:
            设备信息列表
        """
        cache_key = f"{tab_title}:devices"
        cached = _DeviceCache.get(cache_key)
        if cached is not None:
            return cached

        try:
            store = TabDeviceStore.for_tab(tab_title)
            with store.connection() as conn:
                cursor = conn.execute(
                    """
                    SELECT d.id, d.file_name, d.dev_key, d.dev_sn, d.is_disabled, 
                           d.ctime, d.mtime, 
                           COALESCE(s.points_count, 0) as points_count,
                           COALESCE(s.events_count, 0) as events_count,
                           COALESCE(s.services_count, 0) as services_count
                    FROM devices d
                    LEFT JOIN device_stats s ON d.id = s.device_id
                    ORDER BY d.ctime DESC
                    """
                )
                devices = []
                for row in cursor.fetchall():
                    devices.append(DeviceInfo(
                        id=row["id"],
                        file_name=row["file_name"],
                        dev_key=row["dev_key"],
                        dev_sn=row["dev_sn"],
                        is_disabled=bool(row["is_disabled"]),
                        ctime=row["ctime"],
                        mtime=row["mtime"],
                        points_count=row["points_count"],
                        events_count=row["events_count"],
                        services_count=row["services_count"]
                    ))
            _DeviceCache.set(cache_key, devices)
            return devices
        except Exception as e:
            global_logger.error(f"查询设备列表失败: {e}", exc_info=True)
            return []

    def query_devices_async(self, tab_title: str, callback: Callable[[list[DeviceInfo]], None]) -> None:
        """异步查询设备列表"""
        self._execute_async(self.query_devices, tab_title, callback=callback)

    def create_device(
        self,
        tab_title: str,
        name: str,
        dev_key: str,
        dev_sn: str = "",
        param_data: dict | None = None
    ) -> tuple[bool, str]:
        """
        新建一个设备文件
        
        Args:
            tab_title: 页签标题
            name: 设备名称
            dev_key: 设备唯一标识
            dev_sn: 设备序列号（可选）
            param_data: 参数配置（可选）
            
        Returns:
            (success: bool, message: str)
        """
        from utils.tab_device_paths import normalize_device_file_name
        
        try:
            name = normalize_device_file_name(name)
            store = TabDeviceStore.for_tab(tab_title)
            
            # 检查设备名称唯一性
            with store.connection() as conn:
                cursor = conn.execute(
                    "SELECT id FROM devices WHERE lower(trim(file_name)) = lower(trim(?))",
                    (name,)
                )
                if cursor.fetchone():
                    return False, "设备名称已存在"

            # 检查devKey唯一性
            with store.connection() as conn:
                cursor = conn.execute(
                    "SELECT id FROM devices WHERE dev_key = ?",
                    (dev_key,)
                )
                if cursor.fetchone():
                    return False, "devKey已存在"

            # 创建新设备
            with store.connection() as conn:
                now = time.time()
                cursor = conn.execute(
                    """
                    INSERT INTO devices (file_name, dev_key, dev_sn, ctime, mtime)
                    VALUES (?, ?, ?, ?, ?)
                    """,
                    (name, dev_key, dev_sn, now, now)
                )
                conn.commit()
                device_id = cursor.lastrowid

            # 处理参数配置
            if param_data and device_id:
                with store.connection() as conn:
                    for key, value in param_data.items():
                        conn.execute(
                            """
                            INSERT INTO param_config (device_id, param_key, param_value)
                            VALUES (?, ?, ?)
                            """,
                            (device_id, key, str(value))
                        )
                    conn.commit()

            _DeviceCache.invalidate(f"{tab_title}:")

            # 通知MQTT管理器
            try:
                from utils.mqtt import global_mqtt_manager
                global_mqtt_manager.notify_device_source_changed(tab_title, name, True)
            except Exception:
                pass

            return True, f"设备创建成功，ID: {device_id}"
        except Exception as e:
            global_logger.error(f"创建设备失败: {e}", exc_info=True)
            return False, str(e)

    def create_device_async(
        self,
        tab_title: str,
        name: str,
        dev_key: str,
        dev_sn: str = "",
        param_data: dict | None = None,
        callback: Callable[[tuple[bool, str]], None] | None = None
    ) -> None:
        """异步创建设备"""
        self._execute_async(
            self.create_device, tab_title, name, dev_key, dev_sn, param_data,
            callback=callback
        )

    def batch_create_devices(
        self,
        tab_title: str,
        devices: list[dict]
    ) -> tuple[int, int]:
        """
        批量创建设备（事务操作，最多1000条）
        
        Args:
            tab_title: 页签标题
            devices: 设备数据列表，每个元素包含 name, dev_key, dev_sn(可选), param_data(可选)
            
        Returns:
            (成功数量, 失败数量)
        """
        if not devices:
            return 0, 0
        
        if len(devices) > 1000:
            global_logger.warning("批量创建设备数量超过限制(1000)")
            devices = devices[:1000]
        
        success_count = 0
        fail_count = 0
        
        try:
            store = TabDeviceStore.for_tab(tab_title)
            
            with store.connection() as conn:
                cursor = conn.cursor()
                cursor.execute("BEGIN TRANSACTION")
                
                for device in devices:
                    name = device.get("name")
                    dev_key = device.get("dev_key")
                    dev_sn = device.get("dev_sn", "")
                    param_data = device.get("param_data")
                    
                    if not name:
                        fail_count += 1
                        continue
                    
                    try:
                        if dev_key:
                            cursor.execute(
                                "SELECT id FROM devices WHERE dev_key = ?",
                                (dev_key,)
                            )
                            if cursor.fetchone():
                                fail_count += 1
                                continue
                            
                        now = time.time()
                        cursor.execute(
                            """
                            INSERT INTO devices (file_name, dev_key, dev_sn, ctime, mtime)
                            VALUES (?, ?, ?, ?, ?)
                            """,
                            (name, dev_key, dev_sn, now, now)
                        )
                        device_id = cursor.lastrowid
                        
                        if param_data and device_id:
                            for key, value in param_data.items():
                                cursor.execute(
                                    """
                                    INSERT INTO param_config (device_id, param_key, param_value)
                                    VALUES (?, ?, ?)
                                    """,
                                    (device_id, key, str(value))
                                )
                        
                        success_count += 1
                    except Exception:
                        fail_count += 1
                
                cursor.execute("COMMIT")
            
            _DeviceCache.invalidate(f"{tab_title}:")
            
            return success_count, fail_count
        except Exception as e:
            global_logger.error(f"批量创建设备失败: {e}", exc_info=True)
            return success_count, fail_count + (len(devices) - success_count)

    def update_device(
        self,
        tab_title: str,
        device_id: int,
        updates: dict
    ) -> tuple[bool, str]:
        """
        更新设备信息
        
        Args:
            tab_title: 页签标题
            device_id: 设备ID
            updates: 更新字段字典（支持: dev_key, dev_sn, is_disabled, file_name）
            
        Returns:
            (success: bool, message: str)
        """
        valid_fields = {"dev_key", "dev_sn", "is_disabled", "file_name"}
        update_fields = {k: v for k, v in updates.items() if k in valid_fields}
        
        if not update_fields:
            return False, "没有有效的更新字段"

        try:
            store = TabDeviceStore.for_tab(tab_title)

            # 检查devKey唯一性（如果更新了devKey）
            if "dev_key" in update_fields:
                with store.connection() as conn:
                    cursor = conn.execute(
                        "SELECT id FROM devices WHERE dev_key = ? AND id != ?",
                        (update_fields["dev_key"], device_id)
                    )
                    if cursor.fetchone():
                        return False, "devKey已存在"

            # 执行更新
            set_clause = ", ".join(f"{k} = ?" for k in update_fields.keys())
            params = list(update_fields.values()) + [device_id]

            with store.connection() as conn:
                conn.execute(
                    f"UPDATE devices SET {set_clause}, mtime = ? WHERE id = ?",
                    params + [time.time(), device_id]
                )
                conn.commit()

            _DeviceCache.invalidate(f"{tab_title}:")

            return True, "设备更新成功"
        except Exception as e:
            global_logger.error(f"更新设备失败: {e}", exc_info=True)
            return False, str(e)

    def update_device_async(
        self,
        tab_title: str,
        device_id: int,
        updates: dict,
        callback: Callable[[tuple[bool, str]], None] | None = None
    ) -> None:
        """异步更新设备"""
        self._execute_async(self.update_device, tab_title, device_id, updates, callback=callback)

    def delete_device(self, tab_title: str, device_id: int) -> tuple[bool, str]:
        """
        删除设备文件（级联删除相关数据）
        
        Args:
            tab_title: 页签标题
            device_id: 设备ID
            
        Returns:
            (success: bool, message: str)
        """
        try:
            store = TabDeviceStore.for_tab(tab_title)

            # 获取设备信息用于通知
            with store.connection() as conn:
                cursor = conn.execute(
                    "SELECT file_name FROM devices WHERE id = ?",
                    (device_id,)
                )
                row = cursor.fetchone()
                if not row:
                    return False, "设备不存在"
                file_name = row["file_name"]

            # 删除设备（级联删除所有关联数据）
            with store.connection() as conn:
                conn.execute("DELETE FROM devices WHERE id = ?", (device_id,))
                conn.commit()

            _DeviceCache.invalidate(f"{tab_title}:")

            # 清理对应的发布数据
            try:
                from utils.tab_publish_store import TabPublishStore
                TabPublishStore.for_tab(tab_title).delete_by_file_name(file_name)
            except Exception as e:
                global_logger.warning(f"清理设备发布数据失败: {e}")

            # 通知MQTT管理器
            try:
                from utils.mqtt import global_mqtt_manager
                global_mqtt_manager.notify_device_source_changed(tab_title, file_name, False)
            except Exception:
                pass

            return True, "设备删除成功"
        except Exception as e:
            global_logger.error(f"删除设备失败: {e}", exc_info=True)
            return False, str(e)

    def delete_device_async(
        self,
        tab_title: str,
        device_id: int,
        callback: Callable[[tuple[bool, str]], None] | None = None
    ) -> None:
        """异步删除设备"""
        self._execute_async(self.delete_device, tab_title, device_id, callback=callback)

    def batch_delete_devices(
        self,
        tab_title: str,
        device_ids: list[int]
    ) -> tuple[int, int]:
        """
        批量删除设备（事务操作）
        
        Args:
            tab_title: 页签标题
            device_ids: 设备ID列表（最多1000条）
            
        Returns:
            (成功数量, 失败数量)
        """
        if not device_ids:
            return 0, 0
        
        if len(device_ids) > 1000:
            global_logger.warning("批量删除设备数量超过限制(1000)")
            device_ids = device_ids[:1000]
        
        success_count = 0
        fail_count = 0
        deleted_file_names = []
        
        try:
            store = TabDeviceStore.for_tab(tab_title)
            
            with store.connection() as conn:
                for device_id in device_ids:
                    try:
                        cursor = conn.execute(
                            "SELECT file_name FROM devices WHERE id = ?",
                            (device_id,)
                        )
                        row = cursor.fetchone()
                        if row:
                            deleted_file_names.append(row["file_name"])
                            conn.execute("DELETE FROM devices WHERE id = ?", (device_id,))
                            success_count += 1
                        else:
                            fail_count += 1
                    except Exception:
                        fail_count += 1
                conn.commit()
            
            _DeviceCache.invalidate(f"{tab_title}:")
            
            # 批量清理对应的发布数据
            if deleted_file_names:
                try:
                    from utils.tab_publish_store import TabPublishStore
                    publish_store = TabPublishStore.for_tab(tab_title)
                    for file_name in deleted_file_names:
                        publish_store.delete_by_file_name(file_name)
                except Exception as e:
                    global_logger.warning(f"批量清理设备发布数据失败: {e}")
            
            return success_count, fail_count
        except Exception as e:
            global_logger.error(f"批量删除设备失败: {e}", exc_info=True)
            return success_count, fail_count + (len(device_ids) - success_count)

    def query_devices_paginated(
        self,
        tab_title: str,
        page: int = 1,
        page_size: int = 20,
        filters: dict | None = None
    ) -> tuple[list[DeviceInfo], int]:
        """
        分页查询设备列表
        
        Args:
            tab_title: 页签标题
            page: 页码（从1开始）
            page_size: 每页数量
            filters: 过滤条件（支持: device_name, dev_key, is_disabled）
            
        Returns:
            (设备列表, 总记录数)
        """
        try:
            store = TabDeviceStore.for_tab(tab_title)
            
            query = """
                SELECT d.id, d.file_name, d.dev_key, d.dev_sn, d.is_disabled, 
                       d.ctime, d.mtime, 
                       COALESCE(s.points_count, 0) as points_count,
                       COALESCE(s.events_count, 0) as events_count,
                       COALESCE(s.services_count, 0) as services_count
                FROM devices d
                LEFT JOIN device_stats s ON d.id = s.device_id
            """
            
            count_query = "SELECT COUNT(*) FROM devices d"
            params = []
            conditions = []
            
            if filters:
                if "device_name" in filters:
                    conditions.append("d.file_name LIKE ?")
                    params.append(f"%{filters['device_name']}%")
                if "dev_key" in filters:
                    conditions.append("d.dev_key = ?")
                    params.append(filters["dev_key"])
                if "is_disabled" in filters:
                    conditions.append("d.is_disabled = ?")
                    params.append(int(filters["is_disabled"]))
            
            if conditions:
                query += " WHERE " + " AND ".join(conditions)
                count_query += " WHERE " + " AND ".join(conditions)
            
            query += " ORDER BY d.ctime DESC LIMIT ? OFFSET ?"
            params.extend([page_size, (page - 1) * page_size])
            
            with store.connection() as conn:
                cursor = conn.execute(count_query, params[:-2])
                total = cursor.fetchone()[0]
                
                cursor = conn.execute(query, params)
                devices = []
                for row in cursor.fetchall():
                    devices.append(DeviceInfo(
                        id=row["id"],
                        file_name=row["file_name"],
                        dev_key=row["dev_key"],
                        dev_sn=row["dev_sn"],
                        is_disabled=bool(row["is_disabled"]),
                        ctime=row["ctime"],
                        mtime=row["mtime"],
                        points_count=row["points_count"],
                        events_count=row["events_count"],
                        services_count=row["services_count"]
                    ))
            
            return devices, total
        except Exception as e:
            global_logger.error(f"分页查询设备失败: {e}", exc_info=True)
            return [], 0

    # ==================== 测点数据操作 ====================

    def query_points(self, tab_title: str, device_id: int) -> list[PointInfo]:
        """
        查询指定设备的所有测点
        
        Args:
            tab_title: 页签标题
            device_id: 设备ID
            
        Returns:
            测点信息列表
        """
        cache_key = f"{tab_title}:{device_id}:points"
        cached = _DeviceCache.get(cache_key)
        if cached is not None:
            return cached

        try:
            store = TabDeviceStore.for_tab(tab_title)
            with store.connection() as conn:
                cursor = conn.execute(
                    """
                    SELECT id, device_id, _name, key, val, ts, unit, read_write, data_type
                    FROM points
                    WHERE device_id = ?
                    ORDER BY id
                    """,
                    (device_id,)
                )
                points = []
                for row in cursor.fetchall():
                    points.append(PointInfo(
                        id=row["id"],
                        device_id=row["device_id"],
                        _name=row["_name"],
                        key=row["key"],
                        val=row["val"],
                        ts=row["ts"],
                        unit=row["unit"],
                        read_write=row["read_write"],
                        data_type=row["data_type"]
                    ))
            _DeviceCache.set(cache_key, points)
            return points
        except Exception as e:
            global_logger.error(f"查询测点列表失败: {e}", exc_info=True)
            return []

    def query_points_async(
        self,
        tab_title: str,
        device_id: int,
        callback: Callable[[list[PointInfo]], None]
    ) -> None:
        """异步查询测点列表"""
        self._execute_async(self.query_points, tab_title, device_id, callback=callback)

    def create_point(
        self,
        tab_title: str,
        device_id: int,
        point_data: dict
    ) -> tuple[bool, str]:
        """
        新增一个测点
        
        Args:
            tab_title: 页签标题
            device_id: 设备ID
            point_data: 测点数据（_name, key, val, unit, read_write, data_type）
            
        Returns:
            (success: bool, message: str)
        """
        required_fields = ["_name", "key"]
        if not all(f in point_data for f in required_fields):
            return False, "缺少必要字段(_name, key)"

        try:
            store = TabDeviceStore.for_tab(tab_title)

            # 检查测点key唯一性
            with store.connection() as conn:
                cursor = conn.execute(
                    "SELECT id FROM points WHERE device_id = ? AND key = ?",
                    (device_id, point_data["key"])
                )
                if cursor.fetchone():
                    return False, "测点key已存在"

            # 新增测点
            with store.connection() as conn:
                conn.execute(
                    """
                    INSERT INTO points (device_id, _name, key, val, ts, unit, read_write, data_type)
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        device_id,
                        point_data["_name"],
                        point_data["key"],
                        point_data.get("val", ""),
                        point_data.get("ts", 0),
                        point_data.get("unit", ""),
                        point_data.get("read_write", ""),
                        point_data.get("data_type", "")
                    )
                )
                conn.commit()

            _DeviceCache.invalidate(f"{tab_title}:{device_id}:")

            return True, "测点创建成功"
        except Exception as e:
            global_logger.error(f"创建测点失败: {e}", exc_info=True)
            return False, str(e)

    def create_point_async(
        self,
        tab_title: str,
        device_id: int,
        point_data: dict,
        callback: Callable[[tuple[bool, str]], None] | None = None
    ) -> None:
        """异步新增测点"""
        self._execute_async(self.create_point, tab_title, device_id, point_data, callback=callback)

    def update_point(
        self,
        tab_title: str,
        device_id: int,
        point_key: str,
        updates: dict
    ) -> tuple[bool, str]:
        """
        更新测点数据
        
        Args:
            tab_title: 页签标题
            device_id: 设备ID
            point_key: 测点标识
            updates: 更新字段字典
            
        Returns:
            (success: bool, message: str)
        """
        valid_fields = {"_name", "val", "ts", "unit", "read_write", "data_type", "key"}
        update_fields = {k: v for k, v in updates.items() if k in valid_fields}

        if not update_fields:
            return False, "没有有效的更新字段"

        try:
            store = TabDeviceStore.for_tab(tab_title)

            # 检查新key的唯一性（如果更新了key）
            if "key" in update_fields and update_fields["key"] != point_key:
                with store.connection() as conn:
                    cursor = conn.execute(
                        "SELECT id FROM points WHERE device_id = ? AND key = ?",
                        (device_id, update_fields["key"])
                    )
                    if cursor.fetchone():
                        return False, "测点key已存在"

            # 执行更新
            set_clause = ", ".join(f"{k} = ?" for k in update_fields.keys())
            params = list(update_fields.values()) + [device_id, point_key]

            with store.connection() as conn:
                conn.execute(
                    f"UPDATE points SET {set_clause} WHERE device_id = ? AND key = ?",
                    params
                )
                conn.commit()

            _DeviceCache.invalidate(f"{tab_title}:{device_id}:")

            return True, "测点更新成功"
        except Exception as e:
            global_logger.error(f"更新测点失败: {e}", exc_info=True)
            return False, str(e)

    def update_point_async(
        self,
        tab_title: str,
        device_id: int,
        point_key: str,
        updates: dict,
        callback: Callable[[tuple[bool, str]], None] | None = None
    ) -> None:
        """异步更新测点"""
        self._execute_async(
            self.update_point, tab_title, device_id, point_key, updates,
            callback=callback
        )

    def delete_point(
        self,
        tab_title: str,
        device_id: int,
        point_key: str
    ) -> tuple[bool, str]:
        """
        删除测点
        
        Args:
            tab_title: 页签标题
            device_id: 设备ID
            point_key: 测点标识
            
        Returns:
            (success: bool, message: str)
        """
        try:
            store = TabDeviceStore.for_tab(tab_title)

            with store.connection() as conn:
                conn.execute(
                    "DELETE FROM points WHERE device_id = ? AND key = ?",
                    (device_id, point_key)
                )
                conn.commit()

            _DeviceCache.invalidate(f"{tab_title}:{device_id}:")

            return True, "测点删除成功"
        except Exception as e:
            global_logger.error(f"删除测点失败: {e}", exc_info=True)
            return False, str(e)

    def delete_point_async(
        self,
        tab_title: str,
        device_id: int,
        point_key: str,
        callback: Callable[[tuple[bool, str]], None] | None = None
    ) -> None:
        """异步删除测点"""
        self._execute_async(self.delete_point, tab_title, device_id, point_key, callback=callback)

    def batch_create_points(self, tab_title: str, device_id: int, points: list[dict]) -> tuple[bool, str]:
        """
        批量新增测点
        
        Args:
            tab_title: 页签标题
            device_id: 设备ID
            points: 测点数据列表
            
        Returns:
            (success: bool, message: str)
        """
        if not points:
            return False, "测点列表为空"

        try:
            store = TabDeviceStore.for_tab(tab_title)
            with store.connection() as conn:
                cursor = conn.cursor()
                cursor.execute("BEGIN TRANSACTION")
                success_count = 0
                failed_count = 0
                for point in points:
                    if "_name" not in point or "key" not in point:
                        failed_count += 1
                        continue
                    try:
                        cursor.execute(
                            """INSERT INTO points (device_id, _name, key, val, ts, unit, read_write, data_type)
                            VALUES (?, ?, ?, ?, ?, ?, ?, ?)""",
                            (
                                device_id,
                                point["_name"],
                                point["key"],
                                point.get("val", ""),
                                point.get("ts", 0),
                                point.get("unit", ""),
                                point.get("read_write", ""),
                                point.get("data_type", "")
                            )
                        )
                        success_count += 1
                    except Exception:
                        failed_count += 1
                cursor.execute("COMMIT")

            _DeviceCache.invalidate(f"{tab_title}:{device_id}:")

            if failed_count == 0:
                return True, f"成功创建{success_count}个测点"
            else:
                return True, f"成功创建{success_count}个测点，失败{failed_count}个"
        except Exception as e:
            global_logger.error(f"批量创建测点失败: {e}", exc_info=True)
            return False, str(e)

    def batch_update_points(
        self,
        tab_title: str,
        device_id: int,
        updates: list[dict]
    ) -> tuple[int, int]:
        """
        批量更新测点（事务操作）
        
        Args:
            tab_title: 页签标题
            device_id: 设备ID
            updates: 更新列表，每个元素包含{"key": "测点key", "updates": {...}}
            
        Returns:
            (成功数量, 失败数量)
        """
        if not updates:
            return 0, 0
        
        valid_fields = {"_name", "val", "ts", "unit", "read_write", "data_type", "key"}
        
        success_count = 0
        fail_count = 0
        
        try:
            store = TabDeviceStore.for_tab(tab_title)
            
            with store.connection() as conn:
                for update_item in updates:
                    point_key = update_item.get("key")
                    update_fields = update_item.get("updates", {})
                    
                    if not point_key or not update_fields:
                        fail_count += 1
                        continue
                    
                    filtered_fields = {k: v for k, v in update_fields.items() if k in valid_fields}
                    if not filtered_fields:
                        fail_count += 1
                        continue
                    
                    try:
                        if "key" in filtered_fields and filtered_fields["key"] != point_key:
                            cursor = conn.execute(
                                "SELECT id FROM points WHERE device_id = ? AND key = ?",
                                (device_id, filtered_fields["key"])
                            )
                            if cursor.fetchone():
                                fail_count += 1
                                continue
                        
                        set_clause = ", ".join(f"{k} = ?" for k in filtered_fields.keys())
                        params = list(filtered_fields.values()) + [device_id, point_key]
                        
                        conn.execute(
                            f"UPDATE points SET {set_clause} WHERE device_id = ? AND key = ?",
                            params
                        )
                        success_count += 1
                    except Exception:
                        fail_count += 1
                
                conn.commit()
            
            _DeviceCache.invalidate(f"{tab_title}:{device_id}:")
            
            return success_count, fail_count
        except Exception as e:
            global_logger.error(f"批量更新测点失败: {e}", exc_info=True)
            return success_count, fail_count + (len(updates) - success_count)

    def batch_delete_points(
        self,
        tab_title: str,
        device_id: int,
        point_keys: list[str]
    ) -> tuple[int, int]:
        """
        批量删除测点（事务操作）
        
        Args:
            tab_title: 页签标题
            device_id: 设备ID
            point_keys: 测点key列表
            
        Returns:
            (成功数量, 失败数量)
        """
        if not point_keys:
            return 0, 0
        
        try:
            store = TabDeviceStore.for_tab(tab_title)
            
            with store.connection() as conn:
                placeholders = ", ".join("?" * len(point_keys))
                params = [device_id] + point_keys
                cursor = conn.execute(
                    f"DELETE FROM points WHERE device_id = ? AND key IN ({placeholders})",
                    params
                )
                deleted_count = cursor.rowcount
                conn.commit()
            
            _DeviceCache.invalidate(f"{tab_title}:{device_id}:")
            
            return deleted_count, len(point_keys) - deleted_count
        except Exception as e:
            global_logger.error(f"批量删除测点失败: {e}", exc_info=True)
            return 0, len(point_keys)

    def query_points_paginated(
        self,
        tab_title: str,
        device_id: int,
        page: int = 1,
        page_size: int = 20,
        filters: dict | None = None
    ) -> tuple[list[PointInfo], int]:
        """
        分页查询测点列表
        
        Args:
            tab_title: 页签标题
            device_id: 设备ID
            page: 页码（从1开始）
            page_size: 每页数量
            filters: 过滤条件（支持: point_key, data_type）
            
        Returns:
            (测点列表, 总记录数)
        """
        try:
            store = TabDeviceStore.for_tab(tab_title)
            
            query = """
                SELECT id, device_id, _name, key, val, ts, unit, read_write, data_type
                FROM points
                WHERE device_id = ?
            """
            
            count_query = "SELECT COUNT(*) FROM points WHERE device_id = ?"
            params = [device_id]
            
            if filters:
                if "point_key" in filters:
                    query += " AND key LIKE ?"
                    count_query += " AND key LIKE ?"
                    params.append(f"%{filters['point_key']}%")
                if "data_type" in filters:
                    query += " AND data_type = ?"
                    count_query += " AND data_type = ?"
                    params.append(filters["data_type"])
            
            query += " ORDER BY id LIMIT ? OFFSET ?"
            limit_params = [page_size, (page - 1) * page_size]
            
            with store.connection() as conn:
                cursor = conn.execute(count_query, params)
                total = cursor.fetchone()[0]
                
                cursor = conn.execute(query, params + limit_params)
                points = []
                for row in cursor.fetchall():
                    points.append(PointInfo(
                        id=row["id"],
                        device_id=row["device_id"],
                        _name=row["_name"],
                        key=row["key"],
                        val=row["val"],
                        ts=row["ts"],
                        unit=row["unit"],
                        read_write=row["read_write"],
                        data_type=row["data_type"]
                    ))
            
            return points, total
        except Exception as e:
            global_logger.error(f"分页查询测点失败: {e}", exc_info=True)
            return [], 0

    # ==================== 事件数据操作 ====================

    def query_events(self, tab_title: str, device_id: int) -> list[EventInfo]:
        """
        查询指定设备的所有事件
        
        Args:
            tab_title: 页签标题
            device_id: 设备ID
            
        Returns:
            事件信息列表
        """
        cache_key = f"{tab_title}:{device_id}:events"
        cached = _DeviceCache.get(cache_key)
        if cached is not None:
            return cached

        try:
            store = TabDeviceStore.for_tab(tab_title)
            with store.connection() as conn:
                cursor = conn.execute(
                    """
                    SELECT id, device_id, _name, type, code, ts, expression
                    FROM events
                    WHERE device_id = ?
                    ORDER BY id
                    """,
                    (device_id,)
                )
                events = []
                for row in cursor.fetchall():
                    events.append(EventInfo(
                        id=row["id"],
                        device_id=row["device_id"],
                        _name=row["_name"],
                        type=row["type"],
                        code=row["code"],
                        ts=row["ts"],
                        expression=row["expression"]
                    ))
            _DeviceCache.set(cache_key, events)
            return events
        except Exception as e:
            global_logger.error(f"查询事件列表失败: {e}", exc_info=True)
            return []

    def query_events_async(
        self,
        tab_title: str,
        device_id: int,
        callback: Callable[[list[EventInfo]], None]
    ) -> None:
        """异步查询事件列表"""
        self._execute_async(self.query_events, tab_title, device_id, callback=callback)

    def create_event(
        self,
        tab_title: str,
        device_id: int,
        event_data: dict
    ) -> tuple[bool, str]:
        """
        新增事件
        
        Args:
            tab_title: 页签标题
            device_id: 设备ID
            event_data: 事件数据（_name, type, code, ts, expression）
            
        Returns:
            (success: bool, message: str)
        """
        required_fields = ["_name", "type", "code"]
        if not all(f in event_data for f in required_fields):
            return False, "缺少必要字段(_name, type, code)"

        try:
            store = TabDeviceStore.for_tab(tab_title)
            
            with store.connection() as conn:
                conn.execute(
                    """
                    INSERT INTO events (device_id, _name, type, code, ts, expression)
                    VALUES (?, ?, ?, ?, ?, ?)
                    """,
                    (
                        device_id,
                        event_data["_name"],
                        event_data["type"],
                        event_data["code"],
                        event_data.get("ts", 0),
                        event_data.get("expression", "")
                    )
                )
                conn.commit()

            _DeviceCache.invalidate(f"{tab_title}:{device_id}:")

            return True, "事件创建成功"
        except Exception as e:
            global_logger.error(f"创建事件失败: {e}", exc_info=True)
            return False, str(e)

    def update_event(
        self,
        tab_title: str,
        event_id: int,
        updates: dict
    ) -> tuple[bool, str]:
        """
        更新事件
        
        Args:
            tab_title: 页签标题
            event_id: 事件ID
            updates: 更新字段字典
            
        Returns:
            (success: bool, message: str)
        """
        valid_fields = {"_name", "type", "code", "ts", "expression"}
        update_fields = {k: v for k, v in updates.items() if k in valid_fields}

        if not update_fields:
            return False, "没有有效的更新字段"

        try:
            store = TabDeviceStore.for_tab(tab_title)

            set_clause = ", ".join(f"{k} = ?" for k in update_fields.keys())
            params = list(update_fields.values()) + [event_id]

            with store.connection() as conn:
                conn.execute(
                    f"UPDATE events SET {set_clause} WHERE id = ?",
                    params
                )
                conn.commit()

            _DeviceCache.invalidate(f"{tab_title}:")

            return True, "事件更新成功"
        except Exception as e:
            global_logger.error(f"更新事件失败: {e}", exc_info=True)
            return False, str(e)

    def delete_event(self, tab_title: str, event_id: int) -> tuple[bool, str]:
        """
        删除事件
        
        Args:
            tab_title: 页签标题
            event_id: 事件ID
            
        Returns:
            (success: bool, message: str)
        """
        try:
            store = TabDeviceStore.for_tab(tab_title)

            with store.connection() as conn:
                conn.execute("DELETE FROM events WHERE id = ?", (event_id,))
                conn.commit()

            _DeviceCache.invalidate(f"{tab_title}:")

            return True, "事件删除成功"
        except Exception as e:
            global_logger.error(f"删除事件失败: {e}", exc_info=True)
            return False, str(e)

    def batch_create_events(self, tab_title: str, device_id: int, events: list[dict]) -> tuple[bool, str]:
        """
        批量新增事件（事务操作）
        
        Args:
            tab_title: 页签标题
            device_id: 设备ID
            events: 事件数据列表
            
        Returns:
            (success: bool, message: str)
        """
        if not events:
            return False, "事件列表为空"

        try:
            store = TabDeviceStore.for_tab(tab_title)
            with store.connection() as conn:
                cursor = conn.cursor()
                cursor.execute("BEGIN TRANSACTION")
                success_count = 0
                failed_count = 0
                for event in events:
                    if "_name" not in event or "type" not in event or "code" not in event:
                        failed_count += 1
                        continue
                    try:
                        cursor.execute(
                            """INSERT INTO events (device_id, _name, type, code, ts, expression)
                            VALUES (?, ?, ?, ?, ?, ?)""",
                            (
                                device_id,
                                event["_name"],
                                event["type"],
                                event["code"],
                                event.get("ts", 0),
                                event.get("expression", "")
                            )
                        )
                        success_count += 1
                    except Exception:
                        failed_count += 1
                cursor.execute("COMMIT")

            _DeviceCache.invalidate(f"{tab_title}:{device_id}:")

            if failed_count == 0:
                return True, f"成功创建{success_count}个事件"
            else:
                return True, f"成功创建{success_count}个事件，失败{failed_count}个"
        except Exception as e:
            global_logger.error(f"批量创建事件失败: {e}", exc_info=True)
            return False, str(e)

    # ==================== 服务数据操作 ====================

    def query_services(self, tab_title: str, device_id: int) -> list[ServiceInfo]:
        """
        查询指定设备的所有服务
        
        Args:
            tab_title: 页签标题
            device_id: 设备ID
            
        Returns:
            服务信息列表
        """
        cache_key = f"{tab_title}:{device_id}:services"
        cached = _DeviceCache.get(cache_key)
        if cached is not None:
            return cached

        try:
            store = TabDeviceStore.for_tab(tab_title)
            with store.connection() as conn:
                cursor = conn.execute(
                    """
                    SELECT id, device_id, key, val, ts, identifier, ServiceName
                    FROM services
                    WHERE device_id = ?
                    ORDER BY id
                    """,
                    (device_id,)
                )
                services = []
                for row in cursor.fetchall():
                    services.append(ServiceInfo(
                        id=row["id"],
                        device_id=row["device_id"],
                        key=row["key"],
                        val=row["val"],
                        ts=row["ts"],
                        identifier=row["identifier"],
                        ServiceName=row["ServiceName"]
                    ))
            _DeviceCache.set(cache_key, services)
            return services
        except Exception as e:
            global_logger.error(f"查询服务列表失败: {e}", exc_info=True)
            return []

    def query_services_async(
        self,
        tab_title: str,
        device_id: int,
        callback: Callable[[list[ServiceInfo]], None]
    ) -> None:
        """异步查询服务列表"""
        self._execute_async(self.query_services, tab_title, device_id, callback=callback)

    def create_service(
        self,
        tab_title: str,
        device_id: int,
        service_data: dict
    ) -> tuple[bool, str]:
        """
        新增服务
        
        Args:
            tab_title: 页签标题
            device_id: 设备ID
            service_data: 服务数据（key, val, identifier, ServiceName）
            
        Returns:
            (success: bool, message: str)
        """
        required_fields = ["key"]
        if not all(f in service_data for f in required_fields):
            return False, "缺少必要字段(key)"

        try:
            store = TabDeviceStore.for_tab(tab_title)
            
            with store.connection() as conn:
                conn.execute(
                    """
                    INSERT INTO services (device_id, key, val, ts, identifier, ServiceName)
                    VALUES (?, ?, ?, ?, ?, ?)
                    """,
                    (
                        device_id,
                        service_data["key"],
                        service_data.get("val", ""),
                        service_data.get("ts", 0),
                        service_data.get("identifier", ""),
                        service_data.get("ServiceName", "")
                    )
                )
                conn.commit()

            _DeviceCache.invalidate(f"{tab_title}:{device_id}:")

            return True, "服务创建成功"
        except Exception as e:
            global_logger.error(f"创建服务失败: {e}", exc_info=True)
            return False, str(e)

    def update_service(
        self,
        tab_title: str,
        service_id: int,
        updates: dict
    ) -> tuple[bool, str]:
        """
        更新服务
        
        Args:
            tab_title: 页签标题
            service_id: 服务ID
            updates: 更新字段字典
            
        Returns:
            (success: bool, message: str)
        """
        valid_fields = {"key", "val", "ts", "identifier", "ServiceName"}
        update_fields = {k: v for k, v in updates.items() if k in valid_fields}

        if not update_fields:
            return False, "没有有效的更新字段"

        try:
            store = TabDeviceStore.for_tab(tab_title)

            set_clause = ", ".join(f"{k} = ?" for k in update_fields.keys())
            params = list(update_fields.values()) + [service_id]

            with store.connection() as conn:
                conn.execute(
                    f"UPDATE services SET {set_clause} WHERE id = ?",
                    params
                )
                conn.commit()

            _DeviceCache.invalidate(f"{tab_title}:")

            return True, "服务更新成功"
        except Exception as e:
            global_logger.error(f"更新服务失败: {e}", exc_info=True)
            return False, str(e)

    def delete_service(self, tab_title: str, service_id: int) -> tuple[bool, str]:
        """
        删除服务
        
        Args:
            tab_title: 页签标题
            service_id: 服务ID
            
        Returns:
            (success: bool, message: str)
        """
        try:
            store = TabDeviceStore.for_tab(tab_title)

            with store.connection() as conn:
                conn.execute("DELETE FROM services WHERE id = ?", (service_id,))
                conn.commit()

            _DeviceCache.invalidate(f"{tab_title}:")

            return True, "服务删除成功"
        except Exception as e:
            global_logger.error(f"删除服务失败: {e}", exc_info=True)
            return False, str(e)

    def batch_create_services(self, tab_title: str, device_id: int, services: list[dict]) -> tuple[bool, str]:
        """
        批量新增服务（事务操作）
        
        Args:
            tab_title: 页签标题
            device_id: 设备ID
            services: 服务数据列表
            
        Returns:
            (success: bool, message: str)
        """
        if not services:
            return False, "服务列表为空"

        try:
            store = TabDeviceStore.for_tab(tab_title)
            with store.connection() as conn:
                cursor = conn.cursor()
                cursor.execute("BEGIN TRANSACTION")
                success_count = 0
                failed_count = 0
                for service in services:
                    if "key" not in service:
                        failed_count += 1
                        continue
                    try:
                        cursor.execute(
                            """INSERT INTO services (device_id, key, val, ts, identifier, ServiceName)
                            VALUES (?, ?, ?, ?, ?, ?)""",
                            (
                                device_id,
                                service["key"],
                                service.get("val", ""),
                                service.get("ts", 0),
                                service.get("identifier", ""),
                                service.get("ServiceName", "")
                            )
                        )
                        success_count += 1
                    except Exception:
                        failed_count += 1
                cursor.execute("COMMIT")

            _DeviceCache.invalidate(f"{tab_title}:{device_id}:")

            if failed_count == 0:
                return True, f"成功创建{success_count}个服务"
            else:
                return True, f"成功创建{success_count}个服务，失败{failed_count}个"
        except Exception as e:
            global_logger.error(f"批量创建服务失败: {e}", exc_info=True)
            return False, str(e)


# 创建单例实例
device_crud_tools = XiaotaiDeviceCrudTools()