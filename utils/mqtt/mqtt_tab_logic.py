import os
import time
import random
import string
from utils.config_manager import global_config_manager
from utils.folder_manager import global_folder_manager
from utils.mqtt import global_mqtt_manager
from utils.page_config_manager import PageConfigManager


class MqttTabLogic:
    """MQTT 页签业务逻辑：默认配置与标题重命名。"""

    def create_default_config(self, title):
        """创建默认配置文件"""
        config_path = global_config_manager.get_config_path(title)
        if not os.path.exists(config_path):
            timestamp = int(time.time())
            default_config = PageConfigManager.FULL_DEFAULT_CONFIG.copy()
            default_config['client_id'] = f'mqtt_publisher_{timestamp}'
            default_config['topic'] = ''
            default_config['gateway_sn'] = self.generate_gateway_sn()
            global_config_manager.save_config(title, default_config)

    def generate_gateway_sn(self):
        """生成GatewaySn：01070106+12位数字或大写字母"""
        prefix = "01070106"
        chars = string.ascii_uppercase + string.digits
        random_suffix = ''.join(random.choice(chars) for _ in range(12))
        return prefix + random_suffix

    def update_tab_title(self, old_title, new_title):
        """更新页签标题相关的配置"""
        old_config_path = global_config_manager.get_config_path(old_title)
        new_config_path = global_config_manager.get_config_path(new_title)
        if os.path.exists(old_config_path) and not os.path.exists(new_config_path):
            os.rename(old_config_path, new_config_path)

        global_folder_manager.rename_messagebody_folder(old_title, new_title)
        global_mqtt_manager.update_tab_title(old_title, new_title)
