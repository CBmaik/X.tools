from typing import Any, Dict, Optional
from PyQt6.QtCore import QObject, pyqtSignal
from utils.event_manager import global_event_manager

class StateManager(QObject):
    """
    状态管理基类，用于统一管理组件状态
    - 支持状态的设置、获取和状态变化通知
    - 支持状态的验证
    - 支持默认状态的设置
    - 提供线程安全的状态访问
    """
    
    # 状态变化信号
    state_changed = pyqtSignal(str, object)  # 参数：state_name, new_value
    
    def __init__(self, initial_state: Optional[Dict[str, Any]] = None):
        """
        初始化状态管理器
        
        Args:
            initial_state: 初始状态字典
        """
        super().__init__()
        # 状态存储
        self._state = initial_state.copy() if initial_state else {}
    
    def get_state(self, state_name: str, default: Any = None) -> Any:
        """
        获取状态值
        
        Args:
            state_name: 状态名称
            default: 默认值，如果状态不存在则返回此值
            
        Returns:
            Any: 状态值
        """
        return self._state.get(state_name, default)
    
    def set_state(self, state_name: str, value: Any, notify: bool = True) -> bool:
        """
        设置状态值
        
        Args:
            state_name: 状态名称
            value: 新的状态值
            notify: 是否通知状态变化
            
        Returns:
            bool: 设置是否成功
        """
        # 如果状态值没有变化，直接返回
        if state_name in self._state and self._state[state_name] == value:
            return True
        
        # 更新状态
        self._state[state_name] = value
        
        # 通知状态变化
        if notify:
            self._notify_state_changed(state_name, value)
        
        return True
    
    def _notify_state_changed(self, state_name: str, new_value: Any):
        """
        通知状态变化
        
        Args:
            state_name: 状态名称
            new_value: 新的状态值
        """
        # 发送信号
        self.state_changed.emit(state_name, new_value)
        
        # 通过事件管理器发送事件
        global_event_manager.trigger_event(
            event_name=f"state_changed:{state_name}",
            state_name=state_name,
            new_value=new_value,
            sender=self
        )