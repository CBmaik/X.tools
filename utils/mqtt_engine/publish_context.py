"""Tab 级发布上下文：长生命周期复用 processor / publish_handler。"""

import os

from utils.mqtt.mqtt_message_processor import MqttMessageProcessor
from utils.mqtt.mqtt_publish_handler import MqttPublishHandler


class PublishContext:
    """每个 MqttPublishManager 持有一个实例，供出站 Pipeline 与异步任务共享。"""

    __slots__ = ("tab_title", "config", "message_processor", "publish_handler")

    def __init__(self, tab_title, config=None):
        self.tab_title = tab_title
        self.config = config if config else {}
        self.message_processor = MqttMessageProcessor(self.config)
        self.publish_handler = MqttPublishHandler()

    def update_config(self, config):
        cfg = config if config else {}
        self.config = cfg
        mp = self.message_processor
        mp.config = cfg
        mp.variable_processor.config = cfg
        mp.timestamp_manager.config = cfg
        mp.message_formatter.config = cfg
        mp.file_reader.config = cfg

    def build_message(
        self,
        file_path,
        *,
        on_minute=False,
        increment_value=None,
        target_point_keys=None,
        period_group_ms=None,
    ):
        return self.message_processor.get_message_from_file(
            file_path,
            self.tab_title,
            on_minute,
            increment_value,
            target_point_keys,
            period_group_ms,
        )

    def publish(self, mqtt_client, topic, message, file_path):
        """发布单条消息；计数与 DB 存储由 MqttPublishHandler 负责。"""
        return self.publish_handler.publish_message(
            mqtt_client,
            topic,
            message,
            self.tab_title,
            file_path,
        )

    def publish_batch(self, mqtt_client, topic, messages, file_paths):
        return self.publish_handler.publish_batch(
            mqtt_client,
            topic,
            messages,
            file_paths,
            self.tab_title,
        )

    def cleanup(self):
        try:
            if self.message_processor:
                self.message_processor.cleanup()
        except Exception:
            pass
        self.message_processor = None
        self.publish_handler = None
        self.config = None
