import time
import threading
import os
from PyQt6.QtCore import QObject, pyqtSignal
from utils.logger import global_logger, throttled_debug_log


class DataChangeNotifier(QObject):
    """数据变更通知管理器（单例模式）

    职责：
    1. 接收数据变更通知（单行/批量）
    2. 变更去重（防止高频重复通知）
    3. 通过 pyqtSignal 发射信号给前端
    4. 线程安全的跨线程通信
    """

    _instance = None
    _lock = threading.Lock()

    # 定义信号（跨线程安全，使用 QueuedConnection）
    data_changed = pyqtSignal(str, str, dict)  # file_path, key, changed_data
    batch_data_changed = pyqtSignal(str, list)  # file_path, keys[]
    # file_path, {key: {publish_val, ts}}, data_type ('point'|'event'|'service')
    publish_batch_changed = pyqtSignal(str, dict, str)

    # ✅ 新增：文件统计数变更信号（用于卡片标签实时同步）
    file_stats_changed = pyqtSignal(str, str, int, int, int)  # file_path, data_type, delta_points, delta_events, delta_services
    # 绝对统计（opt=8 A2 灌模型后回填卡片标签，避免 delta 累加）
    file_stats_absolute = pyqtSignal(str, int, int, int)  # file_path, points, events, services

    def __new__(cls):
        """单例模式"""
        if cls._instance is None:
            with cls._lock:
                if cls._instance is None:
                    cls._instance = super(DataChangeNotifier, cls).__new__(cls)
        return cls._instance

    def __init__(self):
        """初始化"""
        # 始终调用父类构造函数（PyQt6要求）
        try:
            super().__init__()
        except RuntimeError:
            pass  # 已初始化过，忽略

        if hasattr(self, '_initialized') and self._initialized:
            return

        # 变更去重相关属性
        self._recent_notifications = {}  # {key: last_notify_time}
        self._dedup_window_ms = 200  # 去重窗口：200ms内相同key不重复通知

        # 清理频率控制（优化：降低清理频率，从每次通知改为每N次）
        self._cleanup_counter = 0
        self._cleanup_interval = 100  # 每100次通知清理一次

        # ✅ 新增（v2.0修复）：批量数据缓存的线程安全锁
        self._batch_data_lock = threading.RLock()  # 可重入锁，防止死锁

        # ✅ 新增（v2.1修复）：去重记录字典的线程安全锁
        self._dedup_lock = threading.RLock()  # 可重入锁，保护 _recent_notifications

        # ✅ 新增（v2.0修复）：预加载数据缓存（正确初始化，避免AttributeError）
        self._last_batch_data = {}           # {key: data} 字典
        self._last_batch_file_path = None    # str or None

        self._last_publish_batch = {}
        self._last_publish_file_path = None
        self._last_publish_data_type = "point"

        # 统计信息
        self._stats = {
            'total_notifications': 0,
            'deduplicated_count': 0,
            'error_count': 0,
            'start_time': time.time()
        }

        self._initialized = True
        global_logger.info("DataChangeNotifier 初始化完成")

    def notify_data_changed(self, file_path, key, data=None):
        """通知单行数据变更

        Args:
            file_path: 文件路径（用于识别属于哪个表格）
            key: 测点key（用于定位具体行）
            data: 变更的数据字典 {val, ts, _name, unit, ...}

        注意：
        - 此方法可从任意线程调用（包括数据库写入线程）
        - 内部会自动进行变更去重和线程安全处理
        - 异常不会传播到调用方（保证数据写入流程不受影响）
        """
        try:
            if not key:
                return

            current_time = time.time()

            # 1. 变更去重检查（✅ v2.1修复：使用线程安全方法）
            dedup_key = f"{file_path}:{key}"
            if self._check_dedup_record(dedup_key, current_time):
                self._stats['deduplicated_count'] += 1
                return

            # 2. 记录通知时间（✅ v2.1修复：使用线程安全方法）
            self._update_dedup_record(dedup_key, current_time)

            # 3. 清理过期的去重记录（优化：降低清理频率，从每次改为每N次）
            self._cleanup_counter += 1
            if self._cleanup_counter >= self._cleanup_interval:
                self._cleanup_expired_dedup_records(current_time)
                self._cleanup_counter = 0

            # 4. 准备数据（确保是字典格式）
            if data is None:
                data = {}
            elif not isinstance(data, dict):
                global_logger.warning(f"通知数据格式异常（期望dict）: {type(data)}")
                data = {'raw_data': str(data)}

            # 5. 更新统计
            self._stats['total_notifications'] += 1

            # 6. 发射信号（跨线程安全）
            # 方案：使用 pyqtSignal 直接发射 + 内部定时器确保主线程执行
            # 原理：
            #   - data_changed 是 pyqtSignal，从任意线程调用 .emit() 都是安全的
            #   - Qt 会自动将信号投递到接收者所在的主线程事件队列（如果连接类型为 QueuedConnection）
            #   - RealtimeUpdater 连接时已指定 Qt.ConnectionType.QueuedConnection
            emit_data = {
                'file_path': file_path,
                'key': key,
                'data': data.copy()  # 避免外部修改影响
            }

            # 直接发射信号（PyQt6 自动处理跨线程投递到主线程）
            self.data_changed.emit(
                emit_data['file_path'],
                emit_data['key'],
                emit_data['data']
            )

            # 7. 数据变更监控日志记录（已移至批量方法中汇总输出，避免逐条打印）

        except Exception as e:
            self._stats['error_count'] += 1
            # 关键：异常不抛出，不影响调用方（如数据库保存流程）
            global_logger.warning(f"数据变更通知失败（不影响业务）: {e}")

    def notify_batch_changed(self, file_path, keys):
        """通知批量数据变更

        Args:
            file_path: 文件路径
            keys: 变更的key列表 []
        """
        try:
            if not keys or not isinstance(keys, list):
                return

            current_time = time.time()

            # 过滤掉在去重窗口内的keys（✅ v2.1修复：使用线程安全方法）
            valid_keys = []
            for key in keys:
                if not key:
                    continue

                dedup_key = f"{file_path}:{key}"
                if self._check_dedup_record(dedup_key, current_time):
                    self._stats['deduplicated_count'] += 1
                    continue

                # 记录有效通知（✅ v2.1修复：使用线程安全方法）
                self._update_dedup_record(dedup_key, current_time)
                valid_keys.append(key)

            if not valid_keys:
                return

            # 清理过期记录
            self._cleanup_expired_dedup_records(current_time)

            # 更新统计
            self._stats['total_notifications'] += len(valid_keys)

            # 发射批量变更信号（跨线程安全）
            emit_keys = valid_keys.copy()
            self.batch_data_changed.emit(file_path, emit_keys)

            # 数据变更监控日志记录（高频路径，使用节流输出）
            file_name = os.path.basename(file_path) if file_path else 'unknown'
            throttled_debug_log(
                f"[数据变更监控] [NOTIFY_SEND] 文件={file_name}, 批量变更数量={len(valid_keys)}, "
                f"变更keys={valid_keys[:5]}..., 状态=成功"
            )

        except Exception as e:
            self._stats['error_count'] += 1
            global_logger.warning(f"批量变更通知失败（不影响业务）: {e}")

    def notify_publish_batch(self, file_path, batch_data, *, emit_ui=True, data_type="point"):
        """发布列专用批量通知：payload 仅含 keys + publish_val/ts（不含完整 MQTT JSON）。"""
        try:
            if not batch_data or not isinstance(batch_data, dict):
                return

            from utils.publish_scope import normalize_publish_data_type

            dtype = normalize_publish_data_type(data_type)

            valid_batch = {}
            for key, data in batch_data.items():
                if not key or not isinstance(data, dict):
                    continue
                try:
                    ts = int(data.get("ts") or 0)
                except (TypeError, ValueError):
                    ts = 0
                valid_batch[key] = {
                    "publish_val": data.get("publish_val", data.get("val", "")),
                    "ts": ts,
                }

            if not valid_batch:
                return

            batch_size = len(valid_batch)
            self._stats['total_notifications'] += batch_size

            payload = {k: v.copy() for k, v in valid_batch.items()}
            with self._batch_data_lock:
                self._last_publish_batch = payload.copy()
                self._last_publish_file_path = file_path
                self._last_publish_data_type = dtype

            if emit_ui:
                self.publish_batch_changed.emit(file_path, payload, dtype)

            if batch_size > 10:
                throttled_debug_log(
                    f"[性能监控] [PUBLISH_BATCH] 文件={os.path.basename(file_path)}, "
                    f"类型={dtype}, 批量大小={batch_size}, 状态=成功"
                )
        except Exception as e:
            self._stats['error_count'] += 1
            global_logger.warning(f"发布批量通知失败（不影响业务）: {e}")

    def notify_publish_store_batch(self, file_path, batch_data, *, data_type="point"):
        """仅更新发布 batch 内存缓存，不发射 UI 信号。"""
        self.notify_publish_batch(
            file_path, batch_data, emit_ui=False, data_type=data_type
        )

    def get_last_publish_batch(self, file_path=None, *, data_type=None):
        with self._batch_data_lock:
            if not self._last_publish_batch:
                return {}
            if file_path and self._last_publish_file_path:
                if file_path != self._last_publish_file_path:
                    return {}
            if data_type is not None:
                from utils.publish_scope import normalize_publish_data_type

                if normalize_publish_data_type(data_type) != normalize_publish_data_type(
                    self._last_publish_data_type
                ):
                    return {}
            return self._last_publish_batch.copy()

    def get_last_publish_data_type(self) -> str:
        with self._batch_data_lock:
            return str(self._last_publish_data_type or "point")

    def notify_batch_data_changed(self, file_path, batch_data):
        """✅ 新增：高性能批量数据变更通知（v2.0核心优化）

        与 notify_batch_changed() 的区别：
        - notify_batch_changed(): 仅传递keys列表，下游需再次查询数据
        - notify_batch_data_changed(): 传递完整{key:data}字典，避免重复查询

        性能优势：
        1. 一次调用替代N次notify_data_changed()调用
        2. 一次signal发射替代N次signal发射
        3. 批量去重检查（O(N)复杂度）
        4. 预加载数据传递，减少下游查询开销

        Args:
            file_path: 文件路径
            batch_data: {key: data} 字典，格式：{
                'key1': {'publish_val': val1, 'ts': ts1},
                'key2': {'publish_val': val2, 'ts': ts2},
                ...
            }
        """
        try:
            if not batch_data or not isinstance(batch_data, dict):
                return

            publish_only = all(
                isinstance(v, dict) and set(v.keys()) <= {"publish_val", "ts"}
                for v in batch_data.values()
            )
            if publish_only:
                self.notify_publish_batch(file_path, batch_data)
                return

            current_time = time.time()

            # 批量去重检查 + 数据验证（✅ v2.1修复：使用线程安全方法）
            valid_batch = {}
            for key, data in batch_data.items():
                if not key:
                    continue

                dedup_key = f"{file_path}:{key}"
                if self._check_dedup_record(dedup_key, current_time):
                    self._stats['deduplicated_count'] += 1
                    continue

                # 记录有效通知（✅ v2.1修复：使用线程安全方法）
                self._update_dedup_record(dedup_key, current_time)
                valid_batch[key] = data

            if not valid_batch:
                return

            # 清理过期记录（降低频率：每批只清理一次）
            self._cleanup_counter += 1
            if self._cleanup_counter >= self._cleanup_interval:
                self._cleanup_expired_dedup_records(current_time)
                self._cleanup_counter = 0

            # 更新统计
            batch_size = len(valid_batch)
            self._stats['total_notifications'] += batch_size

            # ✅ 核心优化：发射批量信号（1次替代N次）
            emit_keys = list(valid_batch.keys())
            self.batch_data_changed.emit(file_path, emit_keys)

            # ✅ 线程安全地缓存完整数据供下游使用（防止数据竞争）
            with self._batch_data_lock:
                self._last_batch_data = valid_batch.copy()  # 浅拷贝，防止外部修改影响内部状态
                self._last_batch_file_path = file_path

            # 性能监控日志（节流输出，避免高频刷屏）
            if batch_size > 10:  # 仅大批量时记录日志
                throttled_debug_log(
                    f"[性能监控] [BATCH_NOTIFY] 文件={os.path.basename(file_path)}, "
                    f"批量大小={batch_size}个测点, 状态=成功"
                )

        except Exception as e:
            self._stats['error_count'] += 1
            global_logger.warning(f"批量数据变更通知失败（不影响业务）: {e}")

    def get_last_batch_data(self, file_path=None):
        """获取最近一批通知的完整数据（线程安全版 - v2.0修复）

        Args:
            file_path: 可选，文件路径过滤

        Returns:
            dict: {key: data} 字典的**副本**（防止外部修改影响内部状态）
        """
        with self._batch_data_lock:  # ✅ 线程安全读取
            if not self._last_batch_data:
                return {}

            if file_path and self._last_batch_file_path:
                if file_path != self._last_batch_file_path:
                    return {}

            # ✅ 返回副本，防止外部意外修改影响内部状态
            return self._last_batch_data.copy()

    def notify_file_stats_changed(self, file_path, data_type='point', delta_points=0, delta_events=0, delta_services=0):
        """通知文件统计数据变更（用于卡片标签实时同步）

        Args:
            file_path: 文件完整路径
            data_type: 数据类型 ('point' | 'event' | 'service')
            delta_points: 测点数变化量 (+1/-1)
            delta_events: 事件数变化量 (+1/-1)
            delta_services: 服务数变化量 (+1/-1)
        """
        try:
            if not file_path or not any([delta_points, delta_events, delta_services]):
                return

            # 发射信号（跨线程安全）
            self.file_stats_changed.emit(file_path, data_type, delta_points, delta_events, delta_services)

            # ✅ 改进：使用节流日志（每5秒最多输出一次，避免高频刷屏）
            throttled_debug_log(
                f"[卡片标签同步] 文件={os.path.basename(file_path)}, "
                f"类型={data_type}, Δ=({delta_points},{delta_events},{delta_services})"
            )
        except Exception as e:
            global_logger.warning(f"文件统计变更通知失败: {e}")

    def notify_file_stats_absolute(self, file_path, points_count=0, events_count=0, services_count=0):
        """通知文件统计绝对数量（用于 opt=8 A2 后回填卡片标签）。

        可在工作线程调用；槽侧应使用 QueuedConnection。
        """
        try:
            if not file_path:
                return
            points_count = max(0, int(points_count or 0))
            events_count = max(0, int(events_count or 0))
            services_count = max(0, int(services_count or 0))
            if not any([points_count, events_count, services_count]):
                return
            self.file_stats_absolute.emit(
                file_path, points_count, events_count, services_count
            )
            throttled_debug_log(
                f"[卡片标签绝对同步] 文件={os.path.basename(file_path)}, "
                f"counts=({points_count},{events_count},{services_count})"
            )
        except Exception as e:
            global_logger.warning(f"文件绝对统计通知失败: {e}")

    def _cleanup_expired_dedup_records(self, current_time):
        """清理过期的去重记录（防止内存泄漏）

        策略：删除超过去重窗口10倍的旧记录
        """
        expiry_threshold = (self._dedup_window_ms * 10) / 1000  # 转换为秒

        with self._dedup_lock:
            expired_keys = [
                k for k, t in self._recent_notifications.items()
                if (current_time - t) > expiry_threshold
            ]
            for key in expired_keys:
                del self._recent_notifications[key]

    def _check_dedup_record(self, dedup_key, current_time):
        """线程安全地检查去重记录（v2.1新增）

        Args:
            dedup_key: 去重键（格式：file_path:key）
            current_time: 当前时间戳

        Returns:
            bool: True=在去重窗口内应跳过，False=应该处理
        """
        with self._dedup_lock:
            if dedup_key in self._recent_notifications:
                last_time = self._recent_notifications[dedup_key]
                if (current_time - last_time) * 1000 < self._dedup_window_ms:
                    return True  # 在去重窗口内，跳过
            return False  # 应该处理

    def _update_dedup_record(self, dedup_key, current_time):
        """线程安全地更新去重记录（v2.1新增）

        Args:
            dedup_key: 去重键（格式：file_path:key）
            current_time: 当前时间戳
        """
        with self._dedup_lock:
            self._recent_notifications[dedup_key] = current_time

    def cleanup(self):
        """清理资源"""
        try:
            global_logger.debug("开始清理 DataChangeNotifier 资源")

            # ✅ v2.1修复：加锁清理去重记录
            with self._dedup_lock:
                if hasattr(self, '_recent_notifications'):
                    self._recent_notifications.clear()

            # ✅ v2.0已有锁：清理批量数据缓存
            with self._batch_data_lock:
                if hasattr(self, '_last_batch_data'):
                    self._last_batch_data.clear()
                self._last_batch_file_path = None

            # 断开所有信号连接
            try:
                self.data_changed.disconnect()
            except TypeError:
                pass

            try:
                self.batch_data_changed.disconnect()
            except TypeError:
                pass

            try:
                self.file_stats_changed.disconnect()
            except TypeError:
                pass

            try:
                self.file_stats_absolute.disconnect()
            except TypeError:
                pass

            try:
                self.publish_batch_changed.disconnect()
            except TypeError:
                pass

            with self._batch_data_lock:
                self._last_publish_batch.clear()
                self._last_publish_file_path = None
                self._last_publish_data_type = "point"

            global_logger.debug("DataChangeNotifier 资源清理完成")
        except Exception as e:
            global_logger.error(f"清理 DataChangeNotifier 失败: {e}")


# 创建全局单例实例
global_data_change_notifier = DataChangeNotifier()
