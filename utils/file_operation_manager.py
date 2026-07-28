import os
from utils.file_handler import global_file_handler
from utils.path_manager import global_path_manager
from utils.logger import global_logger
from components.confirm_dialog import ConfirmDialog

class FileOperationManager:
    """
    设备操作管理器，负责处理设备的创建、编辑、删除等操作
    - 确保目录存在
    - 创建新设备
    - 检查devKey唯一性
    - 处理文件路径构建
    """
    
    def __init__(self, main_window, tooltip, tab_manager):
        self.main_window = main_window
        self.tooltip = tooltip
        self.tab_manager = tab_manager
        self._create_busy = False
    
    def ensure_directory(self, directory):
        """
        确保目录存在
        """
        return global_file_handler.ensure_directory(directory)
    
    def check_dev_key_unique(self, dev_key, file_type=None):
        """
        检查devKey是否唯一
        
        参数:
            dev_key: 要检查的devKey值
            file_type: 可选，文件类型（1=测点，2=事件，3=属性），如果指定则只检查相同类型的文件
        """
        return global_file_handler.check_dev_key_unique(dev_key, file_type=file_type)
    
    def check_point_key_unique(self, point_key, exclude_file_path=None):
        """
        检查测点标签是否唯一
        
        参数:
            point_key: 要检查的测点标签值
            exclude_file_path: 可选，要排除的文件路径（用于编辑时允许使用原标签）
        """
        return global_file_handler.check_point_key_unique(point_key, exclude_file_path=exclude_file_path)
    
    def check_file_name_unique(self, file_name, directory_path, exclude_file_path=None):
        """
        检查文件名是否唯一
        
        参数:
            file_name: 要检查的文件名（不包含扩展名）
            directory_path: 要检查的目录路径
            exclude_file_path: 可选，要排除的文件路径（用于编辑时允许使用原文件名）
        """
        return global_file_handler.check_file_name_unique(file_name, directory_path, exclude_file_path=exclude_file_path)
    
    def get_points_data(self, file_path):
        """
        获取设备中的points数据
        """
        return global_file_handler.get_points_data(file_path)
    
    def get_events_data(self, file_path):
        """
        获取设备中的events数据
        """
        return global_file_handler.get_events_data(file_path)
    
    def get_file_path(self, tab_title, file_name):
        """
        构建文件路径
        """
        messagebody_dir = global_path_manager.get_messagebody_path()
        tab_folder = os.path.join(messagebody_dir, tab_title)
        return os.path.join(tab_folder, file_name)

    def _set_create_busy(self, busy: bool) -> None:
        self._create_busy = busy
        mw = self.main_window
        lcm = getattr(mw, "left_container_manager", None) if mw else None
        flc = getattr(lcm, "file_list_container", None) if lcm else None
        if flc is not None and hasattr(flc, "add_file_btn"):
            try:
                flc.add_file_btn.setEnabled(not busy)
            except RuntimeError:
                pass
    
    def handle_add_excel_device(self, on_done=None):
        """
        处理新增设备逻辑 - 使用DB格式。

        跨 Tab 唯一性检查与写库在后台线程执行，避免主线程卡顿。
        on_done(success: bool, tab_title: str | None) 在主线程回调。
        无 on_done 时仍返回 (False, None) 表示已异步启动或取消。
        """
        from components.edit_file_dialog import EditFileDialog
        from utils.async_utils import run_async
        
        if self._create_busy:
            return False, None

        confirmed, new_name, new_dev_key, new_dev_sn, param_data = EditFileDialog.show_edit_dialog(
            self.main_window, 
            current_name="", 
            current_dev_key="",
            title="新建设备"
        )
        
        if not confirmed:
            return False, None

        current_tab_index = self.tab_manager.active_tab_index
        from utils.tab_helper import get_tab_title

        current_tab_title = get_tab_title(self.tab_manager, current_tab_index)
        if not current_tab_title:
            return False, None
        
        messagebody_dir = global_path_manager.get_messagebody_path()
        tab_folder = os.path.join(messagebody_dir, current_tab_title)
        
        from utils.tab_device_paths import normalize_device_file_name

        db_file_name = normalize_device_file_name(new_name)
        file_path = os.path.join(tab_folder, db_file_name)

        # 当前 Tab 内文件名快检（不触发跨 Tab 迁移）
        from utils.tab_device_service import TabDeviceService

        if not TabDeviceService.check_file_name_unique_in_tab(
            current_tab_title, db_file_name
        ):
            ConfirmDialog.show_error(
                self.main_window,
                "错误",
                "设备名称已存在，请使用其他名称",
            )
            return False, current_tab_title

        self._set_create_busy(True)

        def _create_worker():
            self.ensure_directory(tab_folder)
            # 完整唯一性（可含 ensure_tab_ready / 跨 Tab 扫描）
            if not TabDeviceService.check_file_name_unique_in_tab(
                current_tab_title, db_file_name
            ):
                return {"ok": False, "error": "name"}
            if new_dev_key and not global_file_handler.check_dev_key_unique(new_dev_key):
                return {"ok": False, "error": "dev_key"}
            success = global_file_handler.create_new_db_file(
                file_path, new_dev_key, new_dev_sn, param_data
            )
            if not success:
                return {"ok": False, "error": "create"}
            return {"ok": True, "file_path": file_path, "name": new_name}

        def _on_create_done(result) -> None:
            self._set_create_busy(False)
            payload = None
            if isinstance(result, dict) and result.get("success"):
                payload = result.get("data")
            if not isinstance(payload, dict) or not payload.get("ok"):
                err = (payload or {}).get("error") if isinstance(payload, dict) else None
                if err == "name":
                    msg = "设备名称已存在，请使用其他名称"
                elif err == "dev_key":
                    msg = "devKey已存在，请使用其他值"
                else:
                    msg = "创建设备失败，设备名称或 devKey 可能已存在"
                    if isinstance(result, dict) and result.get("error"):
                        global_logger.error("异步创建设备失败: %s", result.get("error"))
                ConfirmDialog.show_error(self.main_window, "错误", msg)
                if callable(on_done):
                    on_done(False, current_tab_title)
                return

            global_logger.info(f"成功创建DB格式设备: {payload.get('name')}.db")
            try:
                from utils.mqtt import global_mqtt_manager
                global_mqtt_manager.notify_device_source_changed(
                    current_tab_title, payload.get("file_path"), True
                )
            except Exception:
                pass
            if callable(on_done):
                on_done(True, current_tab_title)

        run_async(_create_worker, callback=_on_create_done)
        return False, None
    
    def cleanup(self):
        """
        清理资源
        """
        try:
            from utils.logger import global_logger
            
            # 清理引用
            self.main_window = None
            self.tooltip = None
            self.tab_manager = None
            
            global_logger.info("FileOperationManager资源清理完成")
        except Exception as e:
            from utils.logger import global_logger
            global_logger.error(f"清理FileOperationManager资源失败: {e}")
