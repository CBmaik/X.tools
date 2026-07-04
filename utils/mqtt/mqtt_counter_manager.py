import threading

class MqttCounterManager:
    """
    MQTT计数器管理器，负责管理MQTT相关的计数功能
    - 发布计数管理
    - 线程安全的计数操作
    """
    
    _instance = None
    _lock = threading.Lock()
    
    def __new__(cls):
        """
        单例模式实现
        """
        if cls._instance is None:
            with cls._lock:
                if cls._instance is None:
                    cls._instance = super(MqttCounterManager, cls).__new__(cls)
                    cls._instance._initialize()
        return cls._instance
    
    def _initialize(self):
        """
        初始化计数器
        """
        # 发布计数
        self._publish_counter = {}
        self._publish_counter_lock = threading.Lock()
    
    def increment_publish_count(self, tab_title):
        """
        增加发布计数
        
        Args:
            tab_title: 页签标题
        """
        with self._publish_counter_lock:
            if tab_title not in self._publish_counter:
                self._publish_counter[tab_title] = 0
            self._publish_counter[tab_title] += 1
    
    def get_publish_count(self, tab_title):
        """
        获取发布计数
        
        Args:
            tab_title: 页签标题
            
        Returns:
            int: 发布计数
        """
        with self._publish_counter_lock:
            return self._publish_counter.get(tab_title, 0)
    
    def reset_publish_count(self, tab_title):
        """
        重置发布计数
        
        Args:
            tab_title: 页签标题
        """
        with self._publish_counter_lock:
            if tab_title in self._publish_counter:
                self._publish_counter[tab_title] = 0

# 创建全局计数器管理器实例
global_counter_manager = MqttCounterManager()
