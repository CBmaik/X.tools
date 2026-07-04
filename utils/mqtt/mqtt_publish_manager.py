from PyQt6.QtCore import QObject, pyqtSignal

from utils.mqtt.mqtt_auto_publish_mixin import MqttAutoPublishMixin
from utils.mqtt.mqtt_manual_publish_mixin import MqttManualPublishMixin
from utils.mqtt.mqtt_publish_config_mixin import MqttPublishConfigMixin
from utils.mqtt.mqtt_publish_lifecycle_mixin import MqttPublishLifecycleMixin
from utils.mqtt.mqtt_publish_resource_mixin import MqttPublishResourceMixin
from utils.mqtt.mqtt_publish_timer_mixin import MqttPublishTimerMixin


class MqttPublishManager(
    MqttAutoPublishMixin,
    MqttManualPublishMixin,
    MqttPublishTimerMixin,
    MqttPublishLifecycleMixin,
    MqttPublishResourceMixin,
    MqttPublishConfigMixin,
    QObject,
):
    """
    MQTT发布管理器，负责MQTT消息的发布管理
    - 循环发布
    - 间隔发布
    - 整分钟发布
    """

    publish_config_changed = pyqtSignal(str, dict)

