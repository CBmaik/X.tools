# MQTT 全局单例入口
from .mqtt_client_manager import MqttClientManager

global_mqtt_manager = MqttClientManager()
