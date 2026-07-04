from typing import Callable, Dict, List
from PyQt6.QtCore import QObject, QMutex
from utils.logger import global_logger

class EventManager(QObject):
    """
    事件管理类，用于统一管理组件间的事件通信
    - 支持事件的触发
    - 提供线程安全的事件处理
    """
    
    def __init__(self):
        super().__init__()
        # 事件注册表，格式：{event_group: {event_name: [callbacks]}}
        self.event_registry: Dict[str, Dict[str, List[Callable]]] = {
            'global': {}  # 全局事件组
        }
        # 线程安全锁
        self.mutex = QMutex()
    
    def trigger_event(self, event_name: str, *args, group_name: str = 'global', **kwargs):
        """
        触发一个事件
        
        Args:
            event_name: 事件名称
            *args: 位置参数
            group_name: 事件组名称，默认为'global'
            **kwargs: 关键字参数
        """
        self.mutex.lock()
        try:
            # 复制回调列表，避免在触发过程中修改导致的问题
            if group_name in self.event_registry and event_name in self.event_registry[group_name]:
                callbacks = self.event_registry[group_name][event_name].copy()
            else:
                callbacks = []
        finally:
            self.mutex.unlock()
        
        # 触发所有回调函数
        for callback in callbacks:
            try:
                callback(*args, **kwargs)
            except Exception as e:
                global_logger.error(f"触发事件 '{event_name}' 时回调函数执行失败: {e}", exc_info=True)

# 创建全局事件管理器实例
global_event_manager = EventManager()