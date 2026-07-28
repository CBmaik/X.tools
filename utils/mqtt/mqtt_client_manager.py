import time
from PyQt6.QtCore import QObject, pyqtSignal

from .mqtt_client import MqttClient
from .mqtt_enums import MqttConnectionStatus
from utils.config_manager import global_config_manager
from utils.logger import global_logger


class MqttClientManager(QObject):
    """管理各页签 MQTT 客户端实例与信号转发。"""

    connection_status_changed = pyqtSignal(str, str)
    publishing_status_changed = pyqtSignal(str, bool)
    file_list_updated = pyqtSignal(str, bool, bool)
    devices_created = pyqtSignal(str, list, object)
    opt3_device_card_highlight = pyqtSignal(str, str)
    publish_config_changed = pyqtSignal(str, dict)

    def __init__(self):
        super().__init__()
        self.clients = {}
        self.last_connect_time = {}
        self.connect_cooldown = 2

    def _client(self, tab_title):
        return self.clients.get(tab_title)

    def connect_tab(self, tab_title, config=None, tooltip=None):
        if tooltip is None:
            from utils.app_tooltip import resolve_tooltip
            tooltip = resolve_tooltip()

        current_time = time.time()
        if tab_title in self.last_connect_time:
            elapsed = current_time - self.last_connect_time[tab_title]
            if elapsed < self.connect_cooldown:
                return

        try:
            if tab_title in self.clients:
                client = self.clients[tab_title]
                if config:
                    client.update_config(config, tooltip)
                current_status = client.status
                if current_status not in (
                    MqttConnectionStatus.CONNECTING,
                    MqttConnectionStatus.CONNECTED,
                ):
                    client.connect()
                    self.last_connect_time[tab_title] = current_time
            else:
                if not config:
                    default_config = {
                        'server': 'localhost',
                        'port': 1883,
                        'username': 'admin',
                        'password': 'password',
                        'client_id': f'{tab_title}-client',
                        'topic': f'test/{tab_title.lower()}',
                    }
                    config = global_config_manager.load_config(tab_title, default_config)

                client = MqttClient(tab_title, config, tab_title, tooltip)
                client.status_changed.connect(self._on_client_status_changed)
                client.publishing_status_changed.connect(self._on_publishing_status_changed)
                client.file_list_updated.connect(self.file_list_updated)
                client.devices_created.connect(self.devices_created)
                client.opt3_device_card_highlight.connect(self.opt3_device_card_highlight)
                client.publish_config_changed.connect(self._on_publish_config_changed)
                self.clients[tab_title] = client

                from .mqtt_message_handler import global_tab_logs_manager
                global_tab_logs_manager.enable_logging(tab_title)
                client.connect()
                self.last_connect_time[tab_title] = current_time
        except Exception as e:
            global_logger.error(f"连接MQTT失败: {tab_title} - {e}", exc_info=True)

    def disconnect_tab(self, tab_title):
        if tab_title not in self.clients:
            return
        try:
            client = self.clients.pop(tab_title)
            if client:
                client.cleanup()
        except Exception as e:
            global_logger.error(f"断开MQTT连接失败: {tab_title} - {e}", exc_info=True)

    def get_client(self, tab_title):
        return self._client(tab_title)

    def cleanup(self):
        try:
            for tab_title in list(self.clients.keys()):
                try:
                    self.disconnect_tab(tab_title)
                except Exception as e:
                    global_logger.error(f"断开客户端 {tab_title} 失败: {e}")

            if self.last_connect_time:
                self.last_connect_time.clear()

            for signal_name in (
                'connection_status_changed',
                'publishing_status_changed',
                'file_list_updated',
                'devices_created',
                'opt3_device_card_highlight',
            ):
                try:
                    getattr(self, signal_name).disconnect()
                except TypeError:
                    pass

            if self.clients:
                self.clients.clear()
        except Exception as e:
            global_logger.error(f"清理MQTT客户端连接失败: {e}", exc_info=True)

    def update_tab_title(self, old_title, new_title):
        if old_title in self.clients and old_title != new_title:
            client = self.clients[old_title]
            client.client_id = new_title
            client.tab_title = new_title
            client.publish_manager.client_id = new_title
            client.publish_manager.tab_title = new_title
            self.clients[new_title] = client
            del self.clients[old_title]

    def _on_client_status_changed(self, client_id, status):
        self.connection_status_changed.emit(client_id, status)

    def _on_publishing_status_changed(self, client_id, is_publishing):
        self.publishing_status_changed.emit(client_id, is_publishing)

    def _on_publish_config_changed(self, client_id, config):
        self.publish_config_changed.emit(client_id, config)

    def get_status(self, tab_title):
        client = self._client(tab_title)
        return client.status if client else MqttConnectionStatus.DISCONNECTED

    def get_connection_duration(self, tab_title):
        client = self._client(tab_title)
        return client.get_connection_duration() if client else 0

    def start_publishing(
        self,
        tab_title,
        publish_mode="自动",
        publish_interval=1000,
        current_file=None,
        on_minute=False,
        publish_config=None,
    ):
        client = self._client(tab_title)
        if not client:
            return False
        return client.start_publishing(
            publish_mode, publish_interval, current_file, on_minute, publish_config
        )

    def stop_publishing(self, tab_title):
        client = self._client(tab_title)
        return client.stop_publishing() if client else False

    def set_publish_mode(self, tab_title, publish_mode):
        client = self._client(tab_title)
        if client:
            client.set_publish_mode(publish_mode)

    def set_publish_interval(self, tab_title, publish_interval):
        client = self._client(tab_title)
        if client:
            client.set_publish_interval(publish_interval)

    def get_published_count(self, tab_title):
        client = self._client(tab_title)
        return client.get_published_count() if client else 0

    def get_received_count(self, tab_title):
        client = self._client(tab_title)
        return client.get_received_count() if client else 0

    def notify_device_source_changed(self, tab_title, file_path=None, topology_changed=False):
        try:
            client = self._client(tab_title)
            if client:
                client.notify_device_source_changed(file_path, topology_changed)
        except Exception as e:
            global_logger.debug(f"notify_device_source_changed 失败: {e}")
