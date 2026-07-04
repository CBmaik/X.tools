from PyQt6.QtCore import QObject
import time
import uuid

# 使用全局日志管理器
from utils.logger import global_logger as logger
from utils.mqtt_engine.serde import dumps
from utils.mqtt_engine.publish_queue import mqtt_client_publish
from utils.mqtt_engine.qos_policy import resolve_publish_qos

class MqttHeartbeatManager(QObject):
    """
    MQTT心跳管理器，负责MQTT心跳消息的发布和管理
    - 定时发布心跳消息
    - 心跳状态管理
    - 心跳配置管理
    """
    
    def __init__(self, client_id, tab_title):
        super().__init__()
        self.client_id = client_id
        self.tab_title = tab_title
        
        # 心跳相关属性
        self.heartbeat_timer = None
        self.heartbeat_interval = 45000  # 45秒
        self.is_heartbeat_running = False
        
        # MQTT客户端引用
        self.client = None
        
        # MQTT配置
        self.config = None
        self._initial_heartbeat_sent = False
    
    def set_client(self, client):
        """
        设置MQTT客户端引用
        """
        self.client = client
    
    def set_config(self, config):
        """
        设置MQTT配置
        """
        self.config = config
    
    def start_heartbeat(self):
        """
        启动心跳定时器
        """
        if not self.is_heartbeat_running:
            self.is_heartbeat_running = True
            # 减法优化：移除连接后立即发布心跳，等待定时器首次触发
            # 避免连接成功后立即发送消息触发Broker速率限制或格式检查失败
            # 使用QTimer.singleShot在主线程中创建和启动定时器
            from PyQt6.QtCore import QTimer
            def create_and_start_timer():
                if not self.heartbeat_timer:
                    self.heartbeat_timer = QTimer()
                    self.heartbeat_timer.timeout.connect(self._publish_heartbeat)
                    self.heartbeat_timer.start(self.heartbeat_interval)
                    logger.info(f"网关心跳定时器已启动: {self.client_id}")
            QTimer.singleShot(0, create_and_start_timer)
    
    def stop_heartbeat(self):
        """
        停止心跳定时器
        """
        if self.is_heartbeat_running:
            try:
                if hasattr(self, 'heartbeat_timer') and self.heartbeat_timer is not None:
                    try:
                        self.heartbeat_timer.stop()
                    except RuntimeError:
                        pass
                    self.is_heartbeat_running = False
                    self._initial_heartbeat_sent = False
                    logger.info(f"网关心跳定时器已停止: {self.client_id}")
            except RuntimeError:
                self.is_heartbeat_running = False
                self._initial_heartbeat_sent = False
    
    def reset_initial_heartbeat_flag(self) -> None:
        """停止发布后允许下次 start_publishing 再次发送初始心跳。"""
        self._initial_heartbeat_sent = False

    def publish_heartbeat_once(self):
        """发布开始时发送一次网关心跳（同一会话内仅一次）。"""
        if self._initial_heartbeat_sent:
            return
        if not self.client or not self.client.is_connected():
            return
        if not self.config:
            return
        self._initial_heartbeat_sent = True
        self._publish_heartbeat()
        logger.info(f"网关心跳已随发布启动发送: {self.client_id}")
    
    def _publish_heartbeat(self):
        """
        发布网关心跳报文
        """
        try:
            # 快速检查客户端连接状态
            if not self.client or not self.client.is_connected():
                return
            
            # 生成心跳报文
            current_ts = int(time.time() * 1000)
            msg_id = str(uuid.uuid4())
            
            # 构建心跳消息（保持简洁）
            heartbeat_message = {
                "msgId": msg_id,
                "ts": current_ts,
                "opt": 1010,
                "ver": "1.0",
                "data": {}  # 减法优化：改为空字典而非None，避免Broker格式检查失败
            }
            
            # 获取主题
            topic = self.config.get('topic', f'test/{self.client_id.lower()}')
            qos = resolve_publish_qos(heartbeat_message, topic, config=self.config)
            
            # 发布消息
            result = mqtt_client_publish(
                self.client, topic, dumps(heartbeat_message), qos=qos, retain=False, wait=False
            )
            if getattr(result, "rc", 1) != 0:
                logger.error(f"网关心跳报文入队失败: {getattr(result, 'rc', 1)}, 客户端ID: {self.client_id}")
            elif getattr(result, "queued", False):
                try:
                    from .mqtt_message_handler import global_tab_logs_manager
                    global_tab_logs_manager.add_log(
                        self.tab_title, "publish", dumps(heartbeat_message)
                    )
                except ImportError:
                    pass
        except Exception as e:
            logger.error(f"发布网关心跳报文失败: {e}")
    
    def is_running(self):
        """
        检查心跳是否正在运行
        """
        return self.is_heartbeat_running
    
    def cleanup(self):
        """
        清理所有资源
        """
        try:
            logger.info(f"开始清理MQTT心跳管理器资源，客户端ID: {self.client_id}")
            
            # 停止心跳
            if hasattr(self, 'is_heartbeat_running') and self.is_heartbeat_running:
                self.is_heartbeat_running = False
            self._initial_heartbeat_sent = False
            
            # 清理心跳定时器
            if hasattr(self, 'heartbeat_timer') and self.heartbeat_timer is not None:
                try:
                    self.heartbeat_timer.stop()
                    try:
                        self.heartbeat_timer.timeout.disconnect()
                    except TypeError:
                        pass
                    try:
                        self.heartbeat_timer.deleteLater()
                    except RuntimeError:
                        pass
                except RuntimeError:
                    pass
                self.heartbeat_timer = None
            
            # 清理客户端引用
            self.client = None
            
            # 清理配置引用
            self.config = None
            
            # 清理客户端ID和页签标题
            self.client_id = None
            self.tab_title = None
            
            logger.info(f"MQTT心跳管理器资源清理完成")
        except Exception as e:
            logger.error(f"清理MQTT心跳管理器资源失败: {e}", exc_info=True)
