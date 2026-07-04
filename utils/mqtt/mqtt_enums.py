# MQTT连接状态枚举
class MqttConnectionStatus:
    DISCONNECTED = "disconnected"  # 未连接
    CONNECTING = "connecting"      # 正在连接
    RECONNECTING = "reconnecting"    # 正在重连
    CONNECTED = "connected"        # 已连接
    FAILED = "failed"              # 连接失败
