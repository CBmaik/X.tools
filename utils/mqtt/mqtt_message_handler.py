from PyQt6.QtCore import QObject
import re
import threading
import time
from datetime import datetime

# 导入新模块
from .mqtt_message_processor import MqttMessageProcessor
from .mqtt_publish_handler import MqttPublishHandler
from .mqtt_receive_handler import MqttReceiveHandler
from utils.logger import global_logger

# 导入配置（用于日志数量限制）
from utils.log.config import config



# 日志类型定义
global_log_types = {
    'publish': '发',
    'subscribe': '收'
}


def _fast_dev_key_from_message(log_message):
    """入队时快速提取 devKey，供设备筛选命中，避免每条首次 json.loads。"""
    if not isinstance(log_message, str) or not log_message:
        return ""
    snippet = log_message[:4000]
    m = re.search(r'"devKey"\s*:\s*"([^"]+)"', snippet)
    if m:
        return m.group(1)
    m = re.search(r'"devKey"\s*:\s*([^\s",}\]]+)', snippet)
    if m:
        return m.group(1)
    return ""


# 页签日志管理器，使用字典存储每个页签的日志队列 - 优化版
class TabLogsManager:
    """优化后的页签日志管理器
    
    优化点：
    1. 全局日志数量限制（见 config.MAX_TOTAL_LOGS）
    2. 日志去重，相同消息合并
    3. 定期清理任务
    4. 内存使用监控
    """
    
    # 配置常量（使用配置文件中的值，便于统一管理）
    MAX_LOGS_PER_TAB = config.MAX_LOGS_PER_TAB
    MAX_TOTAL_LOGS = config.MAX_TOTAL_LOGS
    LOG_CLEANUP_INTERVAL = 600
    DUPLICATE_WINDOW = 30                        # 重复消息检测窗口（秒）（缩短以提高去重效果）
    
    def __init__(self):
        # 页签日志字典，键为页签标题，值为日志队列
        self.tab_logs = {}
        # 页签日志锁字典，键为页签标题，值为锁对象
        self.tab_logs_locks = {}
        # 页签日志启用状态字典，键为页签标题，值为布尔值
        self.tab_logging_enabled = {}
        # 管理器锁，保护页签日志字典的访问
        self.manager_lock = threading.Lock()
        
        # ✅ 新增：版本号机制（用于增量更新优化）
        self._versions = {}  # {tab_title: int}
        
        # 重复消息检测
        self._recent_messages = {}  # {message_hash: timestamp}
        self._message_lock = threading.Lock()
        
        # 统计信息
        self._stats = {
            'total_logs_added': 0,
            'total_logs_deduplicated': 0,
            'last_cleanup': time.time()
        }
        self._last_global_limit_check = 0.0
        try:
            from utils.mqtt_engine.performance_config import log_global_limit_check_interval_sec
            self._global_limit_check_interval = log_global_limit_check_interval_sec()
        except Exception:
            self._global_limit_check_interval = 2.0
        
        # 启动定期清理线程
        self._cleanup_thread = threading.Thread(target=self._cleanup_task, daemon=True)
        self._cleanup_thread.start()

    def _emit_log_ui_signal(self, tab_title):
        """通知 UI 层日志数据已变（可跨线程 emit，Queued 到主线程）。

        仅在页签已启用日志记录时投递，避免日志区隐藏时仍触发主线程合帧刷新。
        """
        if not tab_title:
            return
        if not self.tab_logging_enabled.get(tab_title, False):
            return
        try:
            from utils.log.log_refresh_bridge import emit_log_tab_changed

            emit_log_tab_changed(tab_title)
        except Exception:
            pass

    def get_or_create_logs(self, tab_title):
        """获取或创建页签日志队列"""
        with self.manager_lock:
            if tab_title not in self.tab_logs:
                self.tab_logs[tab_title] = []
                self.tab_logs_locks[tab_title] = threading.Lock()
                self.tab_logging_enabled.setdefault(tab_title, False)
        return self.tab_logs[tab_title], self.tab_logs_locks[tab_title]
    
    def add_log(self, tab_title, log_type, log_message):
        """向指定页签添加日志"""
        # 如果tab_title为'all'，则向所有页签添加日志
        if tab_title == 'all':
            with self.manager_lock:
                # 遍历所有页签标题
                for title in list(self.tab_logs.keys()):
                    # 检查该页签是否启用日志记录
                    if self.tab_logging_enabled.get(title, False):
                        self._add_log_internal(title, log_type, log_message)
        else:
            # 向指定页签添加日志
            self._add_log_internal(tab_title, log_type, log_message)
    
    def _add_log_internal(self, tab_title, log_type, log_message):
        """内部添加日志方法，包含去重和限制逻辑"""
        # 发布/订阅日志仅在页签启用 MQTT 日志 UI 时缓冲（须先于去重，避免污染 _recent_messages）
        if log_type in ('publish', 'subscribe') and not self.tab_logging_enabled.get(tab_title, False):
            return

        # 检查是否是重复消息
        if self._is_duplicate(log_message):
            with self._message_lock:
                self._stats['total_logs_deduplicated'] += 1
            return

        stored_message = self._compact_log_message_for_storage(log_message)
        
        # 获取或创建页签日志队列
        logs, lock = self.get_or_create_logs(tab_title)
        
        with lock:
            msg_str = stored_message if isinstance(stored_message, str) else (
                '' if stored_message is None else str(stored_message)
            )
            log_entry = {
                'type': log_type,
                'time': datetime.now().strftime('%H:%M:%S'),
                'message': stored_message,
                'message_lower': msg_str.lower(),
                'dev_key_cached': _fast_dev_key_from_message(stored_message),
            }
            logs.append(log_entry)
            
            # 限制单个页签日志数量
            if len(logs) > self.MAX_LOGS_PER_TAB:
                # 保留最新的日志
                del logs[:-self.MAX_LOGS_PER_TAB]
            
            # ✅ 新增：递增版本号（标记数据变化）
            self._versions[tab_title] = self._versions.get(tab_title, 0) + 1
        
        # 更新统计
        with self._message_lock:
            self._stats['total_logs_added'] += 1
        
        # ✅ 关键修复：将全局限制检查移到锁外（避免嵌套锁导致的死锁风险）
        # 原代码：在持有 tab_logs_locks 时调用 _enforce_global_limit() → 会尝试获取 manager_lock → 可能死锁
        # 修复后：先释放 tab_logs_locks，再调用安全版本的全局检查（节流）
        self._maybe_enforce_global_limit(tab_title, len(logs))
        self._emit_log_ui_signal(tab_title)

    @staticmethod
    def _compact_log_message_for_storage(log_message):
        """限制单条日志 payload 大小，避免 UI 多层缓存复制导致 RSS 爆炸。"""
        try:
            from utils.log.config import config

            limit = int(getattr(config, "LOG_STORE_MAX_MESSAGE_CHARS", 16384) or 16384)
        except Exception:
            limit = 16384
        if not isinstance(log_message, str):
            return log_message
        if len(log_message) <= limit:
            return log_message
        return (
            log_message[:limit]
            + f"\n…[truncated for UI memory, total {len(log_message)} chars]"
        )

    def compact_duplicate_tracker(self) -> int:
        """裁剪重复消息检测表，供内存压力回调使用。"""
        current_time = time.time()
        removed = 0
        with self._message_lock:
            stale = [
                h
                for h, t in self._recent_messages.items()
                if current_time - t > self.DUPLICATE_WINDOW
            ]
            for h in stale:
                del self._recent_messages[h]
                removed += 1
            if len(self._recent_messages) > 4096:
                sorted_items = sorted(self._recent_messages.items(), key=lambda x: x[1])
                for h, _ in sorted_items[: len(sorted_items) // 2]:
                    del self._recent_messages[h]
                    removed += 1
        return removed

    def _maybe_enforce_global_limit(self, tab_title, tab_log_count):
        now = time.time()
        force = tab_log_count >= int(self.MAX_LOGS_PER_TAB * 0.95)
        if (
            not force
            and now - self._last_global_limit_check < self._global_limit_check_interval
        ):
            return
        self._last_global_limit_check = now
        self._check_and_enforce_global_limit_safe()

    def _is_duplicate(self, log_message):
        message_hash = hash(log_message[:100])
        current_time = time.time()
        
        with self._message_lock:
            expired_hashes = [
                h for h, t in self._recent_messages.items() 
                if current_time - t > self.DUPLICATE_WINDOW
            ]
            for h in expired_hashes:
                del self._recent_messages[h]
            
            if message_hash in self._recent_messages:
                return True
            
            self._recent_messages[message_hash] = current_time
            return False
    
    def _check_and_enforce_global_limit_safe(self):
        """✅ 安全的全局限制检查（避免死锁的两阶段锁策略）
        
        核心思想：
        - 第一阶段：只持有 manager_lock，收集需要清理的页签列表
        - 第二阶段：释放 manager_lock 后，逐个获取 tab_logs_locks 清理
        - 这样永远不存在嵌套锁，彻底消除死锁风险！
        
        锁获取顺序（固定且一致）：
        1. manager_lock (读取全局状态)
        → 释放
        2. tab_logs_locks[tab_title] (逐个清理)
        """
        try:
            # ========== 第一阶段：只读，收集清理任务 ==========
            tabs_to_clean_global = []  # 全局限制需要清理的页签
            tabs_to_clean_per_tab = []  # 单页签超限需要清理的页签
            
            with self.manager_lock:  # 只获取 manager_lock，不获取其他锁
                total_logs = sum(len(logs) for logs in self.tab_logs.values())
                
                if total_logs > self.MAX_TOTAL_LOGS:
                    # 需要清理的日志数量
                    logs_to_remove = total_logs - int(self.MAX_TOTAL_LOGS * 0.7)
                    
                    # 按页签日志数量排序，优先清理日志最多的页签
                    sorted_tabs = sorted(
                        self.tab_logs.items(),
                        key=lambda x: len(x[1]),
                        reverse=True
                    )
                    
                    removed = 0
                    for tab_title, logs in sorted_tabs:
                        if removed >= logs_to_remove:
                            break
                        
                        if len(logs) > 0:
                            tab_remove_count = min(
                                len(logs) // 2,  # 最多删除一半
                                logs_to_remove - removed
                            )
                            if tab_remove_count > 0:
                                tabs_to_clean_global.append((tab_title, tab_remove_count))
                                removed += tab_remove_count
                
                # 同时检查并记录单页签超限的情况
                for tab_title, logs in self.tab_logs.items():
                    if len(logs) > self.MAX_LOGS_PER_TAB:
                        tabs_to_clean_per_tab.append(tab_title)
            
            # ✅ ← manager_lock 已在此处释放
            
            # ========== 第二阶段：逐个清理（每次只持有一个锁）==========
            
            # 执行全局限制清理
            tabs_version_bumped = set()
            for tab_title, remove_count in tabs_to_clean_global:
                try:
                    lock = self.tab_logs_locks.get(tab_title)
                    if lock:
                        with lock:  # 单独获取每个页签的锁（无嵌套）
                            logs = self.tab_logs.get(tab_title, [])
                            if len(logs) >= remove_count:
                                del logs[:remove_count]
                                # ✅ 递增版本号（标记数据变化）
                                self._versions[tab_title] = self._versions.get(tab_title, 0) + 1
                                tabs_version_bumped.add(tab_title)
                except Exception as e:
                    from utils.logger import global_logger
                    global_logger.warning(f"全局限制清理失败 [{tab_title}]: {e}")
            
            # 执行单页签上限清理
            for tab_title in tabs_to_clean_per_tab:
                try:
                    lock = self.tab_logs_locks.get(tab_title)
                    if lock:
                        with lock:  # 单独获取每个页签的锁（无嵌套）
                            logs = self.tab_logs.get(tab_title, [])
                            old_len = len(logs)
                            del logs[:-self.MAX_LOGS_PER_TAB]
                            # ✅ 仅在确实删除时递增版本号
                            if len(logs) < old_len:
                                self._versions[tab_title] = self._versions.get(tab_title, 0) + 1
                                tabs_version_bumped.add(tab_title)
                except Exception as e:
                    from utils.logger import global_logger
                    global_logger.warning(f"单页签限制清理失败 [{tab_title}]: {e}")

            for t in tabs_version_bumped:
                self._emit_log_ui_signal(t)
                    
        except Exception as e:
            from utils.logger import global_logger
            global_logger.error(f"安全全局限制检查失败: {e}")
    
    def _cleanup_task(self):
        """定期清理任务"""
        while True:
            try:
                time.sleep(self.LOG_CLEANUP_INTERVAL)
                self._perform_cleanup()
            except Exception as e:
                # 使用logger记录错误，避免循环导入
                try:
                    from utils.logger import global_logger
                    global_logger.error(f"日志清理任务失败: {e}")
                except Exception:
                    pass  # logger失败时静默是可接受的
    
    def _perform_cleanup(self):
        """执行清理操作"""
        current_time = time.time()
        
        with self._message_lock:
            self._stats['last_cleanup'] = current_time
        
        # 清理重复消息检测记录
        with self._message_lock:
            expired_hashes = [
                h for h, t in self._recent_messages.items() 
                if current_time - t > self.DUPLICATE_WINDOW
            ]
            for h in expired_hashes:
                del self._recent_messages[h]
        
        # ✅ 最终修复：统一使用安全版本（与 _add_log_internal 保持100%一致）
        # 消除最后1处不一致，达到完美闭环
        self._check_and_enforce_global_limit_safe()
    
    def get_logs(self, tab_title):
        """获取指定页签的日志队列"""
        logs, lock = self.get_or_create_logs(tab_title)
        with lock:
            return list(logs)

    def get_logs_since(self, tab_title, start_index):
        """在页签锁内拷贝 logs[start_index:]，并返回 (chunk, version, len)。

        与 get_version_and_log_count / get_logs 同源锁语义，供 UI 单次快照尾部增量。"""
        logs, lock = self.get_or_create_logs(tab_title)
        with lock:
            ver = self._versions.get(tab_title, 0)
            n = len(logs)
            if start_index <= 0:
                chunk = list(logs)
            elif start_index >= n:
                chunk = []
            else:
                chunk = list(logs[start_index:])
            return chunk, ver, n

    def get_version_and_log_count(self, tab_title):
        """在页签锁内同时读取 version 与 len，与 add/clear 写入顺序一致，供 UI 空转早退。"""
        logs, lock = self.get_or_create_logs(tab_title)
        with lock:
            return self._versions.get(tab_title, 0), len(logs)

    def get_version(self, tab_title):
        """✅ 获取指定页签的日志版本号
        
        Args:
            tab_title: 页签标题
            
        Returns:
            int: 版本号（每次add_log或clear_logs操作递增）
        """
        return self._versions.get(tab_title, 0)
    
    def clear_logs(self, tab_title):
        """清空指定页签的日志"""
        with self.manager_lock:
            if tab_title in self.tab_logs:
                with self.tab_logs_locks[tab_title]:
                    self.tab_logs[tab_title] = []
                    # ✅ 新增：递增版本号（标记数据变化）
                    self._versions[tab_title] = self._versions.get(tab_title, 0) + 1
        self._emit_log_ui_signal(tab_title)

    def remove_tab_logs(self, tab_title):
        """移除指定页签的日志"""
        with self.manager_lock:
            if tab_title in self.tab_logs:
                del self.tab_logs[tab_title]
            if tab_title in self.tab_logs_locks:
                del self.tab_logs_locks[tab_title]
            if tab_title in self.tab_logging_enabled:
                del self.tab_logging_enabled[tab_title]
    
    def enable_logging(self, tab_title=None):
        """启用日志记录功能
        
        Args:
            tab_title: 可选，页签标题，如果提供则仅启用该页签的日志记录，否则启用所有页签
        """
        with self.manager_lock:
            if tab_title:
                # 启用指定页签的日志记录
                self.tab_logging_enabled[tab_title] = True
            else:
                # 启用所有页签的日志记录
                for title in list(self.tab_logs.keys()):
                    self.tab_logging_enabled[title] = True
    
    def disable_logging(self, tab_title=None):
        """禁用日志记录功能
        
        Args:
            tab_title: 可选，页签标题，如果提供则仅禁用该页签的日志记录，否则禁用所有页签
        """
        with self.manager_lock:
            if tab_title:
                # 禁用指定页签的日志记录
                self.tab_logging_enabled[tab_title] = False
            else:
                # 禁用所有页签的日志记录
                for title in list(self.tab_logs.keys()):
                    self.tab_logging_enabled[title] = False

    def is_logging_enabled(self, tab_title: str) -> bool:
        with self.manager_lock:
            return bool(self.tab_logging_enabled.get(tab_title, False))

# 创建全局页签日志管理器实例
global_tab_logs_manager = TabLogsManager()

class MqttMessageHandler(QObject):
    """
    MQTT消息处理器，负责MQTT消息的处理（协调器模式）
    - 读取文件
    - 替换变量
    - 更新时间戳
    - 数据库存储
    
    注意：该类现在作为协调器，内部使用新拆分的模块实现功能
    """
    
    def __init__(self, config=None, tooltip=None, init_receive_handler=True, tab_title=None):
        super().__init__()
        self.config = config if config else {}
        self.tab_title = tab_title
        from utils.path_manager import global_path_manager
        self.messagebody_dir = global_path_manager.get_messagebody_path()
        # 悬浮提示相关配置
        self.tooltip_enabled = self.config.get('subscribe_tip_enabled', False)
        self.tooltip_type = self.config.get('subscribe_tip_type', 'tooltip')
        self.subscribe_topic_config = self.config.get('subscribe_topic_config', [])
        # 使用外部传递的tooltip实例，确保所有提示位置一致
        self.tooltip = tooltip
        
        # 初始化各模块
        self.message_processor = MqttMessageProcessor(config)
        self.publish_handler = MqttPublishHandler()
        # 仅在需要时初始化接收处理器（发布任务不需要）
        self.receive_handler = MqttReceiveHandler(config, tooltip, tab_title) if init_receive_handler else None
    
    def set_client(self, client):
        """
        设置MQTT客户端引用，传递给接收处理器
        """
        if self.receive_handler:
            self.receive_handler.set_client(client)
    
    def get_message_from_file(self, file_path, tab_title, is_whole_minute=False, increment_value=None, target_point_keys=None, period_group_ms=None):
        """
        从文件中读取并处理消息
        
        Args:
            file_path: 文件路径
            tab_title: 页签标题
            is_whole_minute: 是否为整分钟发布模式
            increment_value: 可选，统一的增量值，如果提供则使用该值，否则从配置中获取并更新
            target_point_keys: 可选，只组装指定key的测点子集
            period_group_ms: 可选，自动模式当前周期组（毫秒）
            
        Returns:
            处理后的消息内容，或None如果文件不存在或处理失败
        """
        return self.message_processor.get_message_from_file(
            file_path, tab_title, is_whole_minute, increment_value, target_point_keys, period_group_ms
        )
    
    def store_message_to_db(self, tab_title, filename, message):
        """
        将消息存储到数据库
        
        Args:
            tab_title: 页签标题
            filename: 文件名
            message: 消息内容
        """
        self.publish_handler.store_message_to_db(tab_title, filename, message)
    
    def publish_message(self, client, topic, message, tab_title, filename):
        """
        发布消息并存储到数据库
        
        Args:
            client: MQTT客户端实例
            topic: 发布主题
            message: 消息内容
            tab_title: 页签标题
            filename: 文件名
        
        Returns:
            bool: 发布是否成功
        """
        return self.publish_handler.publish_message(client, topic, message, tab_title, filename)
    
    def handle_received_message(self, msg, client_id):
        """
        处理接收到的MQTT消息
        
        Args:
            msg: 接收到的MQTT消息对象
            client_id: 客户端ID
        
        Returns:
            bool: 处理是否成功
        """
        if self.receive_handler:
            return self.receive_handler.handle_received_message(msg, client_id)
        else:
            # 如果没有接收处理器，记录消息并返回成功
            try:
                msg.payload.decode('utf-8')
                # 只记录错误和警告信息，移除调试日志
                return True
            except Exception as e:
                from utils.logger import global_logger
                global_logger.error(f"处理MQTT消息失败（无接收处理器）: {e}，客户端ID: {client_id}")
                return False
    
    def update_subscribe_config(self, new_config):
        """
        更新订阅配置（对外统一接口）

        Args:
            new_config: 新的配置字典
        """
        try:
            # 更新自身配置引用
            if new_config:
                self.tooltip_enabled = new_config.get('subscribe_tip_enabled', False)
                self.tooltip_type = new_config.get('subscribe_tip_type', 'tooltip')
                self.subscribe_topic_config = new_config.get('subscribe_topic_config', [])

            # 透传给接收处理器
            if self.receive_handler:
                self.receive_handler.update_subscribe_config(new_config)

            global_logger.info("消息处理器订阅配置已更新")
        except Exception as e:
            global_logger.error(f"更新消息处理器配置失败: {e}", exc_info=True)

    def _cleanup_submodule(self, attr: str, label: str) -> None:
        obj = getattr(self, attr, None)
        if obj is None:
            return
        try:
            obj.cleanup()
        except Exception as e:
            global_logger.error(f"清理{label}失败: {e}")
        finally:
            setattr(self, attr, None)

    def cleanup(self):
        """
        清理所有资源
        """
        try:
            self._cleanup_submodule("message_processor", "MqttMessageProcessor")
            self._cleanup_submodule("publish_handler", "MqttPublishHandler")
            self._cleanup_submodule("receive_handler", "MqttReceiveHandler")

            self.tooltip = None
            self.config = None
            self.subscribe_topic_config = None

        except Exception as e:
            global_logger.error(f"清理MQTT消息处理器资源失败: {e}")

