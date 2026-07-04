from PyQt6.QtCore import QObject, pyqtSignal

from utils.logger import global_logger


class BaseConnectionManager(QObject):
    """连接管理基类：状态跟踪、冷却与配置更新。"""

    status_changed = pyqtSignal(str, str)

    connected = pyqtSignal(str)

    def __init__(self, object_id=None, config=None):
        super().__init__()
        self.object_id = object_id
        self.config = config
        self._status = None
        self.is_manual_disconnect = False
        self.last_connect_attempt = 0
        self.connect_cooldown = 2

    def get_status(self):
        return self._status

    def set_status(self, status):
        if self._status != status:
            old_status = self._status
            self._status = status
            self._on_status_changed(old_status, status)
            if self.object_id:
                self.status_changed.emit(self.object_id, status)

    def _on_status_changed(self, old_status, new_status):
        if self.object_id:
            global_logger.info(
                f"状态变化: {old_status} -> {new_status}，对象ID: {self.object_id}"
            )
        else:
            global_logger.info(f"状态变化: {old_status} -> {new_status}")

    def connect(self):
        raise NotImplementedError("子类必须实现connect方法")

    def disconnect(self):
        raise NotImplementedError("子类必须实现disconnect方法")

    def _check_connect_cooldown(self):
        import time

        current_time = time.time()
        if current_time - self.last_connect_attempt < self.connect_cooldown:
            cooldown_left = self.connect_cooldown - (current_time - self.last_connect_attempt)
            global_logger.info(
                f"连接冷却中，跳过连接操作: {self.object_id}，剩余冷却时间: {cooldown_left:.1f}秒"
            )
            return False
        self.last_connect_attempt = current_time
        return True

    def update_config(self, config):
        self.config = config
        global_logger.info(f"更新连接管理器配置，对象ID: {self.object_id}")

    def get_connection_duration(self):
        return 0

    def cleanup(self):
        try:
            self.status_changed.disconnect()
        except TypeError:
            pass
        try:
            self.connected.disconnect()
        except TypeError:
            pass
        self.object_id = None
        self._status = None
        self.config = None
        self.is_manual_disconnect = False


class BaseFileHandler:
    """文件处理基类：按扩展名注册处理器。"""

    def __init__(self):
        self._handlers = {}

    def register_handler(self, file_extension, handler_class):
        self._handlers[file_extension.lower()] = handler_class

    def get_handler(self, file_path):
        import os

        ext = os.path.splitext(file_path)[1].lower()
        return self._handlers.get(ext)

    @staticmethod
    def read_file(file_path, **kwargs):
        raise NotImplementedError("子类必须实现read_file方法")

    @staticmethod
    def update_file(file_path, updated_data, **kwargs):
        raise NotImplementedError("子类必须实现update_file方法")

    @staticmethod
    def get_data(file_path, data_type):
        raise NotImplementedError("子类必须实现get_data方法")

    @staticmethod
    def create_file(file_path, **kwargs):
        raise NotImplementedError("子类必须实现create_file方法")

    @staticmethod
    def delete_file(file_path):
        try:
            import os

            if os.path.exists(file_path):
                os.remove(file_path)
                global_logger.info(f"文件已删除: {file_path}")
                return True
            global_logger.warning(f"文件不存在: {file_path}")
            return False
        except Exception as e:
            global_logger.error(f"删除文件失败: {file_path}, 错误: {e}")
            return False

    @staticmethod
    def ensure_directory(directory):
        try:
            import os

            if not os.path.exists(directory):
                os.makedirs(directory)
                global_logger.info(f"目录已创建: {directory}")
            return True
        except Exception as e:
            global_logger.error(f"确保目录存在失败: {directory}, 错误: {e}")
            return False


class BaseUtils:
    @staticmethod
    def validate_dev_key(dev_key):
        import re

        if not dev_key:
            return True, ""
        if len(dev_key) != 15:
            return False, f"devKey长度错误：请输入15位字符，当前{len(dev_key)}位"
        if not re.match(r'^[a-zA-Z0-9]{15}$', dev_key):
            return False, "devKey格式错误：只能包含字母和数字"
        return True, ""
