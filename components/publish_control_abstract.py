from PyQt6.QtWidgets import QWidget
from utils.logger import global_logger


class PublishControlAbstract(QWidget):
    """发布控制抽象基类，封装核心逻辑"""

    def __init__(self, parent=None, tooltip=None, tab_manager=None):
        super().__init__(parent)
        self.parent = parent
        self.tooltip = tooltip
        self.tab_manager = tab_manager

        self.field_data = {
            'publish_mode': '自动',
            'interval': '60',
            'decimal_place': '2',
            'incremental_value': '1',
            'step_size': '0.1',
            'whole_minute': False
        }

        self.publish_config_cache = {}

    @property
    def config_manager(self):
        page_manager = getattr(self.tab_manager, 'page_manager', None)
        if page_manager is not None:
            return page_manager.page_config_manager
        return None

    def get_current_tab_data(self):
        """获取当前活动页签数据"""
        if not self.tab_manager or self.tab_manager.active_tab_index >= len(self.tab_manager.tab_pages):
            return None
        return self.tab_manager.tab_pages[self.tab_manager.active_tab_index]

    def set_field_data(self, field_data):
        """设置字段数据"""
        old_interval = self.field_data.get('interval', '60')
        old_publish_mode = self.field_data.get('publish_mode', '自动')

        self.field_data.update(field_data)

        new_interval = self.field_data.get('interval', '60')
        new_publish_mode = self.field_data.get('publish_mode', '自动')

        if old_publish_mode != new_publish_mode:
            self.publish_mode = new_publish_mode

        if old_interval != new_interval and self.get_publishing_status():
            current_tab_data = self.get_current_tab_data()
            if current_tab_data:
                self._sync_publish_interval(current_tab_data['title'], new_interval)

    def _sync_publish_interval(self, tab_title, interval_seconds):
        from utils.mqtt import global_mqtt_manager
        global_mqtt_manager.set_publish_interval(tab_title, int(interval_seconds) * 1000)

    def _sync_runtime_publish_settings(self, tab_title):
        from utils.mqtt import global_mqtt_manager
        global_mqtt_manager.set_publish_mode(tab_title, self.publish_mode)
        self._sync_publish_interval(tab_title, self.field_data.get('interval', '60'))

    def get_field_data(self):
        """获取字段数据"""
        return self.field_data

    def get_publishing_status(self):
        """获取发布状态"""
        current_tab_data = self.get_current_tab_data()
        if current_tab_data:
            return current_tab_data.get('is_publishing', False)
        return False

    def get_publish_mode(self):
        """获取发布模式"""
        return self.publish_mode

    def load_publish_config(self, tab_title=None):
        """从配置文件加载发布控制配置"""
        publish_config = {}
        is_publishing = False
        config_manager = self.config_manager

        if not tab_title and self.tab_manager and self.tab_manager.active_tab_index < len(self.tab_manager.tab_pages):
            current_tab_data = self.tab_manager.tab_pages[self.tab_manager.active_tab_index]
            tab_title = current_tab_data['title']

            if tab_title in self.publish_config_cache:
                publish_config = self.publish_config_cache[tab_title]
            elif config_manager:
                publish_config = config_manager.load_publish_config(tab_title)
                self.publish_config_cache[tab_title] = publish_config
                global_logger.info(f"程序启动时加载发布控制配置: {publish_config}，页签: {tab_title}")

            is_publishing = current_tab_data.get('is_publishing', False)
        else:
            if 'default' in self.publish_config_cache:
                publish_config = self.publish_config_cache['default']
            elif config_manager:
                publish_config = config_manager.load_publish_config('default')
                self.publish_config_cache['default'] = publish_config

        self.set_field_data(publish_config)

        return publish_config, is_publishing

    def save_publish_config(self, field_data, tab_title=None):
        """保存发布控制配置到文件"""
        if not tab_title and (not self.tab_manager or self.tab_manager.active_tab_index >= len(self.tab_manager.tab_pages)):
            return

        if not tab_title:
            current_tab_data = self.tab_manager.tab_pages[self.tab_manager.active_tab_index]
            tab_title = current_tab_data['title']

        config_manager = self.config_manager
        if config_manager:
            config_manager.save_publish_config(tab_title, field_data)

        self.publish_config_cache[tab_title] = field_data

    def cleanup(self):
        """清理所有资源"""
        try:
            global_logger.debug("开始清理发布控制抽象资源")
            self.parent = None
            self.tooltip = None
            self.tab_manager = None
            global_logger.debug("发布控制抽象资源清理完成")
        except Exception as e:
            global_logger.error(f"清理发布控制抽象资源失败: {e}")
