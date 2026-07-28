"""
变位同步检测器

当测点的同步策略为"变位"(change)时，监听值变更事件并立即发送opt=1的报文。
"""

import uuid
import os
import time
import threading
from PyQt6.QtCore import QObject, QTimer

from utils.logger import global_logger
from utils.mqtt_engine.serde import dumps
from utils.file_handler import global_file_handler


class ChangeSyncDetector(QObject):
    """变位同步检测器
    
    职责：
    1. 监听测点值变更事件（通过DataChangeNotifier信号）
    2. 检查测点的sync策略是否包含"change"
    3. 值变更时立即发送opt=1的变位报文
    4. 实现去重、缓存、异常处理等机制
    """
    
    def __init__(self, parent=None):
        super().__init__(parent)
        
        self._mqtt_client = None
        self._client_id = None
        self._topic = None
        
        # 值缓存：{file_path:key: last_sent_val}
        self._last_sent_values = {}
        self._values_lock = threading.Lock()
        
        # 去重窗口：200ms内相同key不重复发送
        self._dedup_window_ms = 200
        self._last_send_time = {}
        self._dedup_lock = threading.Lock()
        
        # 待发送任务队列：存储待发送的变位报文信息
        # 格式：{task_id: {'dev_key': str, 'key': str, 'val': str, 'file_path': str}}
        self._pending_sends = {}
        self._pending_lock = threading.Lock()
        self._task_counter = 0
        
        # 统计信息
        self._stats = {
            'total_changes_detected': 0,
            'messages_sent': 0,
            'messages_skipped_no_change': 0,
            'messages_skipped_no_strategy': 0,
            'messages_skipped_dedup': 0,
            'send_failures': 0,
            'start_time': time.time()
        }

        # 设备文件索引缓存：{file_path: {mtime, points_by_key, dev_key}}
        self._file_index: dict[str, dict] = {}
        self._file_index_lock = threading.Lock()
        self._file_index_loading: set[str] = set()
        
        global_logger.info("ChangeSyncDetector 初始化完成")
    
    def set_mqtt_client(self, mqtt_client, client_id, topic):
        """设置MQTT客户端信息
        
        Args:
            mqtt_client: MqttClient实例
            client_id: 客户端ID
            topic: 发布主题
        """
        self._mqtt_client = mqtt_client
        self._client_id = client_id
        self._topic = topic or f'test/{client_id.lower()}' if client_id else 'test/default'
        
        global_logger.debug(f"ChangeSyncDetector 已设置MQTT客户端: client_id={client_id}, topic={self._topic}")

    def _resolve_publish_tab_title(self, original_file_path=None):
        """与 AsyncPublishTask 一致：publish_message 第 4 参须为页签标题，便于入库与 get_messages 对齐。"""
        if self._mqtt_client is not None:
            tab_title = getattr(self._mqtt_client, 'tab_title', None)
            if tab_title:
                return tab_title
        if original_file_path:
            try:
                from utils.mqtt.device_source_sync import resolve_tab_title_from_device_path
                resolved = resolve_tab_title_from_device_path(original_file_path)
                if resolved:
                    return resolved
            except Exception:
                pass
        filename = self._extract_filename_from_path(original_file_path) if original_file_path else ''
        return self._client_id or filename or ''

    def on_value_changed(self, file_path, key, data):
        """数据变更回调（由DataChangeNotifier信号触发）
        
        Args:
            file_path: 文件路径
            key: 测点key
            data: 变更数据字典 {val, ts, ...}
        """
        try:
            if not key or not file_path:
                return
            
            current_time = time.time()
            
            # 1. 去重检查
            dedup_key = f"{file_path}:{key}"
            with self._dedup_lock:
                if dedup_key in self._last_send_time:
                    last_time = self._last_send_time[dedup_key]
                    if (current_time - last_time) * 1000 < self._dedup_window_ms:
                        self._stats['messages_skipped_dedup'] += 1
                        return
                
                # 记录本次发送时间
                self._last_send_time[dedup_key] = current_time
            
            # 2. 获取测点完整信息（包含sync配置）
            entry = self._get_file_index_entry(file_path)
            if entry is None:
                self._ensure_file_index_async(file_path)
                return
            point_info = entry.get("points_by_key", {}).get(key)
            if not point_info:
                global_logger.debug(f"未找到测点信息，跳过变位检测: file={file_path}, key={key}")
                return
            
            # 3. 检查是否有change策略
            if not self._has_change_strategy(point_info):
                self._stats['messages_skipped_no_strategy'] += 1
                return
            
            # 4. 获取设备标识
            dev_key = entry.get("dev_key") or ""
            if not dev_key:
                global_logger.warning(f"无法获取devKey，跳过变位同步: file={file_path}, key={key}")
                return
            
            # 5. 提取当前值
            current_val = data.get('val', '')
            
            # 6. 标准化当前值
            normalized_current = self._normalize_value(current_val)
            
            # 7. 【关键】检查是否为有效值变更
            if not self._is_valid_value(normalized_current):
                self._stats['messages_skipped_no_change'] += 1
                return
            
            # 7.2 对比上一次发送的值
            with self._values_lock:
                cache_key = f"{file_path}:{key}"
                last_val = self._last_sent_values.get(cache_key)
                
                normalized_last = self._normalize_value(last_val) if last_val else None
                
                if normalized_last is not None and normalized_current == normalized_last:
                    self._stats['messages_skipped_no_change'] += 1
                    return
                
                # 更新缓存（记录本次发送的原始值，用于下次比对）
                self._last_sent_values[cache_key] = current_val
            
            # 8. 更新统计
            self._stats['total_changes_detected'] += 1
            
            global_logger.info(
                f"✅ 检测到真实值变更，准备发送变位报文: key={key}, "
                f"val='{normalized_current}'"
            )
            
            # 9. 创建待发送任务，记录正确的文件路径信息
            with self._pending_lock:
                self._task_counter += 1
                task_id = f"task_{self._task_counter}_{int(time.time() * 1000)}"
                self._pending_sends[task_id] = {
                    'dev_key': dev_key,
                    'key': key,
                    'val': normalized_current,
                    'file_path': file_path  # 记录原始的 .db 文件路径
                }
            
            # 10. 异步发送变位报文（不阻塞当前线程）
            QTimer.singleShot(0, lambda tid=task_id: self._send_change_message_async(tid))
            
        except Exception as e:
            global_logger.error(f"变位检测处理失败: file={file_path}, key={key}, error={e}", exc_info=True)
    
    def _send_change_message_async(self, task_id):
        """异步发送变位报文
        
        Args:
            task_id: 任务ID，用于从队列中获取任务信息
        """
        # 从队列中获取任务信息
        with self._pending_lock:
            task_info = self._pending_sends.pop(task_id, None)
        
        if not task_info:
            global_logger.debug(f"待发送任务不存在或已过期: task_id={task_id}")
            return
        
        dev_key = task_info['dev_key']
        key = task_info['key']
        val = task_info['val']
        original_file_path = task_info['file_path']
        try:
            # 检查MQTT客户端是否可用
            if not self._mqtt_client:
                global_logger.debug("未设置MQTT客户端，跳过变位同步")
                return
            
            # 检查连接状态
            if not self._mqtt_client.is_connected():
                global_logger.debug(f"MQTT客户端未连接，跳过变位同步: key={key}")
                return
            
            # 标准化值：去除变量名前缀（如 ${fixed}:），只保留实际数值
            normalized_val = self._normalize_value(val)
            
            # 构建变位报文（使用标准化后的值）
            message = self._build_change_message(dev_key, key, normalized_val)
            
            # 发布报文（传递原始文件路径用于获取正确的filename）
            success = self._publish_message(message, original_file_path)
            
            if success:
                self._stats['messages_sent'] += 1
                global_logger.debug(
                    f"✅ 变位同步报文已发送: key={key}, val={val}, "
                    f"devKey={dev_key}, msgId={message.get('msgId', '')[:8]}..."
                )
            else:
                self._stats['send_failures'] += 1
                global_logger.warning(f"❌ 变位同步报文发送失败: key={key}, devKey={dev_key}")
                
        except Exception as e:
            self._stats['send_failures'] += 1
            global_logger.error(f"发送变位报文失败: {e}")
    
    def _build_change_message(self, dev_key, key, val):
        """构建opt=1的变位报文
        
        Args:
            dev_key: 设备标识
            key: 测点key
            val: 当前值（会自动标准化，去除${fixed}:等前缀）
            
        Returns:
            dict: 符合格式的MQTT消息
        """
        current_ts = int(time.time() * 1000)
        
        # 标准化值：去除变量名前缀（如 ${fixed}:），只保留实际数值
        normalized_val = self._normalize_value(val)
        
        message = {
            "msgId": str(uuid.uuid4()),
            "ts": current_ts,
            "opt": 1,
            "ver": "1.0",
            "data": {
                "devs": [{
                    "devKey": dev_key,
                    "points": [{
                        "key": key,
                        "val": normalized_val,
                        "ts": current_ts
                    }]
                }]
            }
        }
        
        return message
    
    def _publish_message(self, message, original_file_path=None):
        """发布消息到MQTT
        
        Args:
            message: 消息字典
            original_file_path: 原始文件路径（用于获取正确的filename）
            
        Returns:
            bool: 是否发布成功
        """
        try:
            if not self._topic:
                global_logger.warning("发布主题为空，无法发送变位报文")
                return False
            
            # 从原始文件路径提取正确的 filename
            filename = self._extract_filename_from_path(original_file_path)
            pub_tab_title = self._resolve_publish_tab_title(original_file_path)

            handler = self._mqtt_client.message_handler
            try:
                client = self._mqtt_client.connection_manager.get_client()
                if client:
                    return handler.publish_message(
                        client,
                        self._topic,
                        message,
                        pub_tab_title,
                        filename,
                    )
            except Exception as e:
                global_logger.debug(f"通过connection_manager获取client失败: {e}")

            try:
                from utils.mqtt_engine.publish_queue import mqtt_client_publish
                from utils.mqtt_engine.qos_policy import resolve_publish_qos
                paho_client = self._mqtt_client.connection_manager.get_client()
                if paho_client:
                    cfg = getattr(self._mqtt_client, 'config', {}) or {}
                    qos = resolve_publish_qos(message, self._topic, config=cfg)
                    result = mqtt_client_publish(
                        paho_client, self._topic, dumps(message), qos=qos, retain=False
                    )
                    return getattr(result, "rc", 1) == 0
            except Exception as e:
                global_logger.debug(f"通过paho_client.publish失败: {e}")
            
            global_logger.warning("无法找到合适的发布方法")
            return False
            
        except Exception as e:
            global_logger.error(f"发布变位报文异常: {e}")
            return False
    
    def _file_mtime(self, file_path: str) -> float | None:
        try:
            return os.path.getmtime(file_path)
        except OSError:
            return None

    @staticmethod
    def _build_file_index(file_path: str, mtime: float | None) -> dict | None:
        try:
            file_data = global_file_handler.read_file(file_path)
        except Exception as exc:
            global_logger.error(f"构建变位索引失败: file={file_path}, error={exc}")
            return None
        if not file_data:
            return None
        points = file_data.get("points", []) or []
        by_key = {
            p.get("key"): p
            for p in points
            if isinstance(p, dict) and p.get("key")
        }
        return {
            "mtime": mtime,
            "points_by_key": by_key,
            "dev_key": file_data.get("devKey", "") or "",
        }

    def _get_file_index_entry(self, file_path: str) -> dict | None:
        mtime = self._file_mtime(file_path)
        with self._file_index_lock:
            entry = self._file_index.get(file_path)
            if entry is not None and entry.get("mtime") == mtime:
                return entry
        return None

    def _ensure_file_index_async(self, file_path: str) -> None:
        with self._file_index_lock:
            if file_path in self._file_index_loading:
                return
            self._file_index_loading.add(file_path)
        mtime = self._file_mtime(file_path)

        def _on_built(result) -> None:
            with self._file_index_lock:
                self._file_index_loading.discard(file_path)
            if not result.get("success"):
                return
            entry = result.get("data")
            if isinstance(entry, dict):
                with self._file_index_lock:
                    self._file_index[file_path] = entry

        from utils.async_utils import run_async

        run_async(self._build_file_index, file_path, mtime, callback=_on_built)

    def invalidate_file_index(self, file_path: str | None = None) -> None:
        with self._file_index_lock:
            if file_path:
                self._file_index.pop(file_path, None)
                self._file_index_loading.discard(file_path)
            else:
                self._file_index.clear()
                self._file_index_loading.clear()

    def _get_point_info(self, file_path, key):
        """获取测点完整信息（优先文件索引缓存）。"""
        entry = self._get_file_index_entry(file_path)
        if entry is None:
            self._ensure_file_index_async(file_path)
            return None
        return entry.get("points_by_key", {}).get(key)
    
    def _has_change_strategy(self, point_info):
        """检查测点是否配置了change策略
        
        Args:
            point_info: 测点信息字典
            
        Returns:
            bool: 是否有change策略
        """
        if not point_info:
            return False
        
        sync_list = point_info.get('sync', [])
        if not sync_list or not isinstance(sync_list, list):
            return False
        
        for sync_item in sync_list:
            if isinstance(sync_item, dict):
                strategy = sync_item.get('strategy', '')
                if strategy == 'change':
                    return True
        
        return False
    
    def _get_dev_key(self, file_path):
        """从文件索引缓存获取设备标识。"""
        entry = self._get_file_index_entry(file_path)
        if entry is None:
            self._ensure_file_index_async(file_path)
            return ""
        return entry.get("dev_key") or ""
    
    def _normalize_value(self, value):
        """标准化值（用于比对）
        
        去除${fixed}:等前缀，统一格式
        
        Args:
            value: 原始值
            
        Returns:
            str: 标准化后的值
        """
        if value is None:
            return ''
        
        value_str = str(value).strip()
        
        # 去除${fixed}:前缀
        if value_str.startswith('${fixed}:'):
            value_str = value_str[len('${fixed}:'):]
        
        return value_str
    
    def _is_valid_value(self, normalized_val):
        """检查标准化后的值是否为有效值（非空且有意义）
        
        Args:
            normalized_val: 标准化后的值（字符串类型）
            
        Returns:
            bool: 是否为有效值
        """
        # 1. 空字符串无效
        if not normalized_val or normalized_val.strip() == '':
            return False
        
        # 2. 纯空白字符无效
        if normalized_val.isspace():
            return False
        
        # 3. 占位符或特殊标记无效
        invalid_markers = [
            'null', 'none', 'undefined', 'nil',
            'N/A', 'n/a', '-', '--', '...', ''
        ]
        if normalized_val.lower() in [m.lower() for m in invalid_markers]:
            return False
        
        # 4. 通过所有检查，视为有效值
        return True
    
    def _extract_filename_from_path(self, file_path):
        """从文件路径中提取文件名
        
        Args:
            file_path: 完整的文件路径（如 C:\\path\\to\\edge-sync-xxx.db）
            
        Returns:
            str: 文件名（如 edge-sync-xxx.db），如果无法提取则返回 'change_sync'
        """
        if not file_path:
            return 'change_sync'
        
        try:
            # 使用 os.path.basename 提取文件名
            filename = os.path.basename(file_path)
            
            # 验证文件名是否有效（非空且包含 .db 扩展名）
            if filename and (filename.endswith('.db') or '.' in filename):
                return filename
            else:
                global_logger.debug(
                    f"无法从路径提取有效文件名: {file_path}, 使用默认值 'change_sync'"
                )
                return 'change_sync'
                
        except Exception as e:
            global_logger.debug(f"提取文件名失败: {e}, 使用默认值 'change_sync'")
            return 'change_sync'
    
    def clear_cache(self, file_path=None):
        """清除缓存
        
        Args:
            file_path: 可选，指定文件的缓存，None表示全部清除
        """
        with self._values_lock:
            if file_path:
                keys_to_remove = [k for k in self._last_sent_values.keys() if k.startswith(f"{file_path}:")]
                for key in keys_to_remove:
                    del self._last_sent_values[key]
            else:
                self._last_sent_values.clear()
        
        with self._dedup_lock:
            if file_path:
                keys_to_remove = [k for k in self._last_send_time.keys() if k.startswith(f"{file_path}:")]
                for key in keys_to_remove:
                    del self._last_send_time[key]
            else:
                self._last_send_time.clear()

        self.invalidate_file_index(file_path)
        
        global_logger.debug(f"已清除变位同步缓存: {'全部' if file_path is None else file_path}")
    
    def cleanup(self):
        """清理资源"""
        try:
            global_logger.debug("开始清理 ChangeSyncDetector 资源")
            
            self.clear_cache()
            
            # 清理待发送任务队列
            with self._pending_lock:
                self._pending_sends.clear()
                self._task_counter = 0
            
            self._mqtt_client = None
            self._client_id = None
            self._topic = None
            
            global_logger.debug("ChangeSyncDetector 资源清理完成")
        except Exception as e:
            global_logger.error(f"清理 ChangeSyncDetector 失败: {e}")
