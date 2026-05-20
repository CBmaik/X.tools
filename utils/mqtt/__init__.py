from enum import Enum

from utils.frontend_stub import global_mqtt_manager


class MqttConnectionStatus(Enum):
    DISCONNECTED = "disconnected"
    CONNECTING = "connecting"
    CONNECTED = "connected"

