"""MQTT连接池管理模块"""

from typing import Dict, Optional


class MqttConnectionPool:
    """MQTT连接池管理器"""
    
    def __init__(self):
        self._connections: Dict[str, object] = {}
    
    def get_connection(self, key: str) -> Optional[object]:
        """获取连接"""
        return self._connections.get(key)
    
    def put_connection(self, key: str, connection: object) -> None:
        """放入连接"""
        self._connections[key] = connection
    
    def remove_connection(self, key: str) -> None:
        """移除连接"""
        self._connections.pop(key, None)
    
    def clear(self) -> None:
        """清空连接池"""
        self._connections.clear()


global_connection_pool = MqttConnectionPool()