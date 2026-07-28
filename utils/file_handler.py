import json
import os
import tempfile
import zipfile
from typing import Callable, Optional

from utils.base_classes import BaseFileHandler, BaseUtils
from utils.logger import global_logger
from utils.tab_device_paths import TAB_DEVICES_DB_FILENAME, get_tab_devices_db_path
from utils.tab_device_service import TabDeviceService
from utils.async_utils import run_async


class FileHandler(BaseFileHandler):
    """文件处理门面：设备 .db 操作统一走 TabDeviceService。"""

    def __init__(self):
        super().__init__()
        self._db_enabled = self._is_db_enabled()

    def _service(self):
        return TabDeviceService

    def _is_db_enabled(self):
        try:
            from utils.config_manager import global_config_manager

            config = global_config_manager.load_config("app_settings", default_config={})
            return config.get("db_file_enabled", True)
        except Exception as e:
            global_logger.warning(f"检查DB功能开关失败: {e}，默认启用")
            return True

    def _is_device_db_path(self, file_path: str) -> bool:
        if not self._db_enabled:
            return False
        return os.path.splitext(file_path)[1].lower() == ".db"

    def read_file(self, file_path, **kwargs):
        try:
            if self._is_device_db_path(file_path):
                return self._service().read_file(file_path, **kwargs)
            handler = self.get_handler(file_path)
            if handler and hasattr(handler, "read_json_file"):
                return handler.read_json_file(file_path)
            global_logger.error(f"无法读取文件类型: {file_path}")
            return None
        except Exception as e:
            global_logger.error(f"读取文件失败: {file_path}, 错误: {e}")
            return None

    def read_file_async(self, file_path, callback: Optional[Callable] = None, **kwargs) -> None:
        """异步读取文件；callback 接收 read_file 返回值（失败时为 None）。"""

        def _on_done(result) -> None:
            if callback is None:
                return
            if isinstance(result, dict) and "success" in result:
                callback(result.get("data") if result.get("success") else None)
            else:
                callback(result)

        run_async(self.read_file, file_path, callback=_on_done, **kwargs)

    def get_data(self, file_path, data_type):
        try:
            if self._is_device_db_path(file_path):
                if data_type == "points":
                    return self._service().get_points_data(file_path)
                if data_type == "events":
                    return self._service().get_events_data(file_path)
                if data_type == "services":
                    return self._service().get_services_data(file_path)
            handler = self.get_handler(file_path)
            if handler and data_type == "points" and hasattr(handler, "get_points_data"):
                return handler.get_points_data(file_path)
            if handler and data_type == "events" and hasattr(handler, "get_events_data"):
                return handler.get_events_data(file_path)
            if handler and data_type == "services" and hasattr(handler, "get_services_data"):
                return handler.get_services_data(file_path)
            global_logger.error(f"无法获取数据类型: {data_type}")
            return []
        except Exception as e:
            global_logger.error(f"获取文件数据失败: {file_path}, 错误: {e}")
            return []

    def get_data_async(self, file_path, data_type, callback: Optional[Callable] = None) -> None:
        """异步获取文件数据；callback 接收 get_data 返回值。"""

        def _on_done(result) -> None:
            if callback is None:
                return
            if isinstance(result, dict) and "success" in result:
                callback(result.get("data") if result.get("success") else [])
            else:
                callback(result)

        run_async(self.get_data, file_path, data_type, callback=_on_done)

    def update_file(self, file_path, updated_data, tab_title=None):
        _ = tab_title
        try:
            if self._is_device_db_path(file_path):
                return self._service().update_db_file_at_path(file_path, updated_data)
            global_logger.error(f"无法更新文件类型: {file_path}")
            return False
        except Exception as e:
            global_logger.error(f"更新文件失败: {file_path}, 错误: {e}")
            return False

    def update_file_async(self, file_path, updated_data, tab_title=None, callback: Optional[Callable[[dict], None]] = None) -> None:
        """异步更新文件
        
        Args:
            file_path: 文件路径
            updated_data: 更新数据
            tab_title: 页签标题
            callback: 回调函数，接收结果字典
        """
        run_async(self.update_file, file_path, updated_data, tab_title, callback=callback)

    def update_file_info(
        self,
        old_file_path,
        new_file_path,
        new_dev_key,
        new_dev_sn="",
        param_data=None,
        tab_title=None,
    ):
        try:
            valid, message = BaseUtils.validate_dev_key(new_dev_key)
            if not valid:
                global_logger.error(f"更新文件信息失败: {message}")
                return False
            if self._is_device_db_path(old_file_path):
                return self._service().update_db_file_info(
                    old_file_path,
                    new_file_path,
                    new_dev_key,
                    new_dev_sn,
                    param_data,
                    tab_title,
                )
            global_logger.error(f"无法更新文件信息: {old_file_path}")
            return False
        except Exception as e:
            global_logger.error(f"更新文件信息失败: {old_file_path}, 错误: {e}")
            return False

    def create_file(self, file_path, dev_key, dev_sn="", param_data=None, file_type="default"):
        _ = file_type
        try:
            valid, message = BaseUtils.validate_dev_key(dev_key)
            if not valid:
                global_logger.error(f"创建文件失败: {message}")
                return False
            if self._is_device_db_path(file_path):
                return self._service().create_new_db_file(file_path, dev_key, dev_sn, param_data)
            global_logger.error(f"不支持创建此文件类型: {file_path}")
            return False
        except Exception as e:
            global_logger.error(f"创建文件失败: {file_path}, 错误: {e}")
            return False

    def create_file_async(self, file_path, dev_key, dev_sn="", param_data=None, file_type="default", callback: Optional[Callable[[dict], None]] = None) -> None:
        """异步创建文件
        
        Args:
            file_path: 文件路径
            dev_key: 设备密钥
            dev_sn: 设备序列号
            param_data: 参数配置
            file_type: 文件类型
            callback: 回调函数，接收结果字典
        """
        run_async(self.create_file, file_path, dev_key, dev_sn, param_data, file_type, callback=callback)

    def copy_file(self, source_file_path):
        try:
            ctx = TabDeviceService.resolve_context(source_file_path)
            if ctx:
                tab_title, src_name = ctx
                new_path = TabDeviceService.clone_device(tab_title, src_name)
                return bool(new_path)
            from utils.generic_file_handler import GenericFileHandler

            return GenericFileHandler.copy_file(source_file_path)
        except Exception as e:
            global_logger.error(f"复制文件失败: {source_file_path}, 错误: {e}")
            return False

    def delete_file(self, file_path):
        try:
            if self._is_device_db_path(file_path):
                return self._service().delete_device_file(file_path)
            from utils.generic_file_handler import GenericFileHandler

            return GenericFileHandler.delete_file_static(file_path)
        except Exception as e:
            global_logger.error(f"删除文件失败: {file_path}, 错误: {e}")
            return False

    def delete_file_async(self, file_path, callback: Optional[Callable[[dict], None]] = None) -> None:
        """异步删除文件
        
        Args:
            file_path: 文件路径
            callback: 回调函数，接收结果字典
        """
        run_async(self.delete_file, file_path, callback=callback)

    def get_file_info(self, file_path):
        try:
            if self._is_device_db_path(file_path):
                return self._service().get_file_info_from_path(file_path)
            from utils.generic_file_handler import GenericFileHandler

            return GenericFileHandler.get_file_info(file_path)
        except Exception as e:
            global_logger.error(f"获取文件信息失败: {file_path}, 错误: {e}")
            return 0, 0, 0, "", "", 1

    def check_dev_key_unique(self, dev_key, exclude_file_path=None, file_type=None):
        try:
            if self._db_enabled:
                return self._service().check_dev_key_unique(
                    dev_key, exclude_file_path=exclude_file_path, file_type=file_type
                )
            from utils.generic_file_handler import GenericFileHandler

            return GenericFileHandler.check_dev_key_unique(dev_key, exclude_file_path, file_type)
        except Exception as e:
            global_logger.error(f"检查devKey唯一性失败: {dev_key}, 错误: {e}")
            return False

    def check_file_name_unique(self, file_name, directory_path, exclude_file_path=None):
        try:
            if self._db_enabled:
                return self._service().check_file_name_unique(
                    file_name, directory_path, exclude_file_path=exclude_file_path
                )
            from utils.generic_file_handler import GenericFileHandler

            return GenericFileHandler.check_file_name_unique(
                file_name, directory_path, exclude_file_path
            )
        except Exception as e:
            global_logger.error(f"检查文件名唯一性失败: {file_name}, 错误: {e}")
            return False

    def get_points_data(self, file_path):
        return self.get_data(file_path, "points")

    def get_events_data(self, file_path):
        return self.get_data(file_path, "events")

    def get_services_data(self, file_path):
        return self.get_data(file_path, "services")

    def update_points_data(self, file_path, updated_data, tab_title=None):
        _ = tab_title
        if self._db_enabled:
            return self._service().update_db_file_at_path(
                file_path, updated_data, table_name="points"
            )
        global_logger.error("DB文件处理器未启用或未初始化")
        return False

    def update_single_point(self, file_path, row_data, table_name=None):
        if self._db_enabled:
            return self._service().update_single_row_at_path(file_path, row_data, table_name)
        global_logger.error("DB文件处理器未启用或未初始化")
        return False

    def create_new_db_file(self, file_path, dev_key, dev_sn="", param_data=None):
        if self._db_enabled:
            return self._service().create_new_db_file(file_path, dev_key, dev_sn, param_data)
        global_logger.error("DB文件处理器未启用或未初始化")
        return False

    def update_db_file(self, file_path, updated_data, table_name=None):
        if self._db_enabled:
            return self._service().update_db_file_at_path(file_path, updated_data, table_name)
        global_logger.error("DB文件处理器未启用或未初始化")
        return False

    def export_files_to_zip(self, source_dir, zip_output_path, tab_title=None):
        """导出 Tab 级 devices.db 与可选 JSON 快照。"""
        try:
            tab_title = tab_title or os.path.basename(source_dir.rstrip(os.sep))
            TabDeviceService.ensure_tab_ready(tab_title)
            db_path = get_tab_devices_db_path(tab_title)
            if not os.path.isfile(db_path):
                global_logger.error(f"导出失败: Tab 设备库不存在 {db_path}")
                return False

            include_json = True
            try:
                from utils.config_manager import global_config_manager

                cfg = global_config_manager.load_config("app_settings", default_config={})
                include_json = cfg.get("device_export_include_json", True)
            except Exception:
                pass

            with zipfile.ZipFile(zip_output_path, "w", zipfile.ZIP_DEFLATED) as zipf:
                zipf.write(db_path, arcname=f"{tab_title}_{TAB_DEVICES_DB_FILENAME}")
                zipf.writestr(
                    "README.txt",
                    "X.tools Tab device export\n"
                    f"- {tab_title}_{TAB_DEVICES_DB_FILENAME}: SQLite devices database\n"
                    "- devices_snapshot.json (optional): JSON device snapshot array\n",
                )
                if include_json:
                    snapshot = TabDeviceService.export_tab_snapshot(tab_title)
                    zipf.writestr(
                        "devices_snapshot.json",
                        json.dumps(snapshot, ensure_ascii=False, indent=2),
                    )
            global_logger.info(f"Tab 设备导出成功: {zip_output_path}")
            return True
        except Exception as e:
            global_logger.error(f"导出文件失败: {e}")
            return False

    def import_device_db_file(self, tab_title: str, legacy_db_path: str) -> bool:
        """从 legacy 单设备 .db 导入到 Tab devices.db。"""
        from utils.legacy_device_db_reader import read_legacy_device_db
        from utils.tab_device_paths import normalize_device_file_name

        file_name = normalize_device_file_name(os.path.basename(legacy_db_path))
        TabDeviceService.ensure_tab_ready(tab_title)
        if TabDeviceService.device_exists(tab_title, file_name):
            global_logger.warning(f"导入跳过，设备已存在: {file_name}")
            return False
        file_data = read_legacy_device_db(legacy_db_path)
        if not file_data:
            return False
        device_id = TabDeviceService.import_device_from_dict(tab_title, file_name, file_data)
        return device_id is not None

    def import_tab_from_zip(self, tab_title: str, zip_path: str) -> bool:
        """从导出 ZIP 合并/导入 Tab 设备。"""
        from utils.tab_device_paths import normalize_device_file_name

        TabDeviceService.ensure_tab_ready(tab_title)
        imported = False
        with zipfile.ZipFile(zip_path, "r") as zipf:
            names = zipf.namelist()
            if "devices_snapshot.json" in names:
                payload = json.loads(zipf.read("devices_snapshot.json").decode("utf-8"))
                if isinstance(payload, list):
                    for item in payload:
                        data = dict(item)
                        file_name = normalize_device_file_name(
                            data.pop("_fileName", "") or data.get("fileName", "")
                        )
                        if not file_name or TabDeviceService.device_exists(tab_title, file_name):
                            continue
                        if TabDeviceService.import_device_from_dict(tab_title, file_name, data):
                            imported = True
            for name in names:
                from utils.tab_device_paths import is_legacy_device_file

                base = os.path.basename(name)
                if is_legacy_device_file(base):
                    with tempfile.TemporaryDirectory() as tmp:
                        legacy_path = zipf.extract(name, tmp)
                        if self.import_device_db_file(tab_title, legacy_path):
                            imported = True
        return imported


global_file_handler = FileHandler()
