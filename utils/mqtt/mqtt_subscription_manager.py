from PyQt6.QtCore import QObject
import paho.mqtt.client as mqtt

from utils.mqtt_engine.qos_policy import resolve_subscribe_qos

# 使用全局日志管理器
from utils.logger import global_logger as logger

class MqttSubscriptionManager(QObject):
    """
    MQTT订阅管理器，负责处理MQTT主题订阅、取消订阅等逻辑
    - 订阅主题列表管理
    - 主题订阅和取消订阅
    - 配置更新时重新订阅
    """
    
    def __init__(self, client_id, config):
        super().__init__()
        self.client_id = client_id
        self.config = config
        self.client = None
        self.subscribed_topics = []  # 已订阅的主题列表
    
    def set_client(self, client):
        """
        设置MQTT客户端实例
        """
        # 如果客户端更换，清空已订阅主题列表
        if self.client != client:
            # 取消之前的订阅（如果客户端仍然有效）
            if self.client:
                self.unsubscribe_topics()
            # 清空已订阅主题列表
            self.subscribed_topics.clear()
            # 设置新客户端
            self.client = client
        else:
            # 客户端没有变化，不需要处理
            self.client = client
    
    def set_config(self, config):
        """
        设置配置
        """
        self.config = config
    
    def _get_subscribe_topics(self):
        """
        从配置中获取订阅主题列表
        """
        sub_topics_str = self.config.get('sub_topics', '')
        if not sub_topics_str:
            return []
        
        # 按换行符分割，过滤空行和空白主题，去重
        topics = [topic.strip() for topic in sub_topics_str.split('\n') if topic.strip()]
        return list(set(topics))

    def _unsubscribe_one(self, topic):
        return self.client.unsubscribe(topic)[0]

    def _subscribe_one(self, topic):
        qos = resolve_subscribe_qos(topic, config=self.config)
        return self.client.subscribe(topic, qos)[0]
    
    def subscribe_topics(self):
        """
        订阅所有配置的主题，优化版本：只取消需要取消的主题，只订阅需要新订阅的主题
        """
        if not self.client:
            logger.warning(f"无法订阅主题，客户端未初始化，客户端ID: {self.client_id}")
            return
        
        topics = self._get_subscribe_topics()
        
        # 获取当前已订阅的主题集合和新主题集合
        current_topics_set = set(self.subscribed_topics)
        new_topics_set = set(topics)
        
        # 计算需要取消订阅的主题（当前已订阅但不在新主题列表中的主题）
        topics_to_unsubscribe = current_topics_set - new_topics_set
        # 计算需要新订阅的主题（新主题列表中但当前未订阅的主题）
        topics_to_subscribe = new_topics_set - current_topics_set
        
        # 如果没有主题变化，直接返回
        if not topics_to_unsubscribe and not topics_to_subscribe:
            return
        
        # 取消需要取消的主题
        if topics_to_unsubscribe:
            for topic in topics_to_unsubscribe:
                try:
                    result = self._unsubscribe_one(topic)
                    if result != mqtt.MQTT_ERR_SUCCESS:
                        logger.error(f"取消订阅主题失败: {topic}, 错误代码: {result}, 客户端ID: {self.client_id}")
                    # 从已订阅主题列表中移除
                    if topic in self.subscribed_topics:
                        self.subscribed_topics.remove(topic)
                except Exception as e:
                    logger.error(f"取消订阅主题异常: {topic}, 错误: {e}, 客户端ID: {self.client_id}", exc_info=True)
                    # 无论如何都从本地列表中移除，避免状态不一致
                    if topic in self.subscribed_topics:
                        self.subscribed_topics.remove(topic)
        
        # 订阅需要新订阅的主题
        if topics_to_subscribe:
            for topic in topics_to_subscribe:
                try:
                    result = self._subscribe_one(topic)
                    if result == mqtt.MQTT_ERR_SUCCESS:
                        self.subscribed_topics.append(topic)
                    else:
                        logger.error(f"订阅主题失败: {topic}, 错误代码: {result}, 客户端ID: {self.client_id}")
                except Exception as e:
                    logger.error(f"订阅主题异常: {topic}, 错误: {e}, 客户端ID: {self.client_id}", exc_info=True)
        
        logger.info(f"MQTT主题订阅更新完成，已订阅: {len(self.subscribed_topics)}个主题，客户端ID: {self.client_id}")
    
    def unsubscribe_topics(self):
        """
        取消所有已订阅的主题（安全版本，避免在连接不稳定时执行）
        """
        if not self.client:
            # 只有当距离上次记录超过5秒时才记录告警，避免短时间内重复打印
            import time
            if not hasattr(self, '_last_unsubscribe_warning_time'):
                self._last_unsubscribe_warning_time = 0
            current_time = time.time()
            if current_time - self._last_unsubscribe_warning_time > 5:
                logger.warning(f"无法取消订阅主题，客户端未初始化，客户端ID: {self.client_id}")
                self._last_unsubscribe_warning_time = current_time
            # 清空已订阅主题列表，避免下次订阅出错
            self.subscribed_topics.clear()
            return
        
        # 检查客户端连接状态，如果未连接则跳过取消订阅
        try:
            if hasattr(self.client, 'is_connected') and not self.client.is_connected():
                logger.info(f"MQTT客户端未连接，跳过取消订阅，客户端ID: {self.client_id}")
                self.subscribed_topics.clear()
                return
        except Exception:
            pass
        
        if not self.subscribed_topics:
            logger.info(f"没有需要取消订阅的主题，客户端ID: {self.client_id}")
            return
        
        success_count = 0
        fail_count = 0
        
        for topic in self.subscribed_topics.copy():
            try:
                result = self._unsubscribe_one(topic)
                if result == mqtt.MQTT_ERR_SUCCESS:
                    success_count += 1
                else:
                    logger.error(f"取消订阅主题失败: {topic}, 错误代码: {result}, 客户端ID: {self.client_id}")
                    fail_count += 1
            except Exception as e:
                logger.error(f"取消订阅主题异常: {topic}, 错误: {e}, 客户端ID: {self.client_id}", exc_info=True)
                fail_count += 1
        
        # 清空已订阅主题列表（无论取消订阅结果如何，都清空列表，避免下次订阅出错）
        self.subscribed_topics.clear()
        
        logger.info(f"MQTT主题取消订阅完成，成功: {success_count}, 失败: {fail_count}, 客户端ID: {self.client_id}")
    
    def update_topics(self):
        """
        更新订阅的主题（根据配置变化）
        """
        # 直接调用subscribe_topics，它会处理主题比较和订阅更新
        self.subscribe_topics()
    
    def cleanup(self):
        """
        清理所有资源
        """
        try:
            logger.info(f"开始清理MQTT订阅管理器资源，客户端ID: {self.client_id}")
            
            # 取消所有订阅
            try:
                self.unsubscribe_topics()
            except Exception as unsub_e:
                logger.error(f"取消订阅失败: {unsub_e}")
            
            # 清理客户端引用
            self.client = None
            
            # 清理配置引用
            self.config = None
            
            # 清理已订阅主题列表
            if hasattr(self, 'subscribed_topics') and self.subscribed_topics:
                self.subscribed_topics.clear()
                self.subscribed_topics = None
            
            # 清理客户端ID
            self.client_id = None
            
            logger.info(f"MQTT订阅管理器资源清理完成")
        except Exception as e:
            logger.error(f"清理MQTT订阅管理器资源失败: {e}", exc_info=True)
