import os
import time
import random
import string
from utils.config_manager import global_config_manager
from utils.folder_manager import global_folder_manager
from utils.mqtt import global_mqtt_manager
from utils.page_config_manager import PageConfigManager
from utils.logger import global_logger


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

    def update_tab_title(self, old_title: str, new_title: str) -> tuple[bool, str]:
        """同步重命名 config 文件与 MessageBody 子目录，并刷新内存状态。"""
        old_title = str(old_title or "").strip()
        new_title = str(new_title or "").strip()
        if not new_title:
            return False, "新页签名称不能为空"
        if old_title == new_title:
            return True, ""

        try:
            from utils.tab_device_store import TabDeviceStore
            from utils.tab_publish_store import TabPublishStore
            from utils.mqtt_engine.device_file_index import DeviceFileIndex

            TabDeviceStore.drop_tab(old_title)
            TabPublishStore.drop_tab(old_title)
            DeviceFileIndex.drop_tab(old_title)
        except Exception as e:
            global_logger.debug("drop tab stores before rename failed: %s", e)

        old_config_path = global_config_manager.get_config_path(old_title)
        new_config_path = global_config_manager.get_config_path(new_title)
        old_msg_path = os.path.join(global_folder_manager.messagebody_dir, old_title)
        new_msg_path = os.path.join(global_folder_manager.messagebody_dir, new_title)

        if os.path.exists(new_config_path) and (
            not os.path.exists(old_config_path)
            or os.path.normcase(old_config_path) != os.path.normcase(new_config_path)
        ):
            return False, f'配置文件已存在: {new_title}'
        if os.path.exists(old_msg_path) and os.path.exists(new_msg_path):
            return False, f"MessageBody 文件夹已存在: {new_title}"

        if os.path.exists(old_config_path) and not os.path.exists(new_config_path):
            try:
                os.rename(old_config_path, new_config_path)
                global_logger.info("配置文件已重命名: %s -> %s", old_config_path, new_config_path)
            except OSError as e:
                return False, f"配置文件重命名失败: {e}"
        elif not os.path.exists(old_config_path):
            global_logger.warning("原配置文件不存在，跳过重命名: %s", old_config_path)

        if os.path.exists(old_msg_path):
            if not global_folder_manager.rename_messagebody_folder(old_title, new_title):
                return False, "MessageBody 文件夹重命名失败"
        else:
            global_logger.warning("原 MessageBody 文件夹不存在，跳过重命名: %s", old_msg_path)
            global_folder_manager.ensure_messagebody_folder(new_title)

        global_mqtt_manager.update_tab_title(old_title, new_title)

        try:
            from utils.db_manager import global_db_manager
            global_db_manager.reload_storage_config(new_title)
        except Exception as e:
            global_logger.warning("reload_storage_config failed after rename: %s", e)

        return True, ""
