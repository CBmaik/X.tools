from PyQt6.QtCore import QObject, pyqtSignal


class MqttCoreAbstract(QObject):
    """MQTT 客户端信号与基础字段（实现见 MqttClient）。"""

    status_changed = pyqtSignal(str, str)
    publishing_status_changed = pyqtSignal(str, bool)
    file_list_updated = pyqtSignal(str, bool, bool)
    devices_created = pyqtSignal(str, list, object)
    publish_config_changed = pyqtSignal(str, dict)

    def __init__(self, client_id, config, tab_title):
        super().__init__()
        self.client_id = client_id
        self.tab_title = tab_title
        self.config = config
        self._last_message_time = 0
