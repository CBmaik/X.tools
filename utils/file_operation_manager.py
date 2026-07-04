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
    
    def handle_add_excel_device(self):
        """
        处理新增设备逻辑 - 使用DB格式
        """
        from components.edit_file_dialog import EditFileDialog
        
        # 显示编辑弹窗，用于输入设备名称和devKey
        confirmed, new_name, new_dev_key, new_dev_sn, param_data = EditFileDialog.show_edit_dialog(
            self.main_window, 
            current_name="", 
            current_dev_key="",
            title="新建设备"
        )
        
        if confirmed:
            # 获取当前活动页签
            current_tab_index = self.tab_manager.active_tab_index
            current_tab_title = self.tab_manager.tab_labels[current_tab_index].text()
            
            # 构建文件路径（根据配置选择格式）
            messagebody_dir = global_path_manager.get_messagebody_path()
            tab_folder = os.path.join(messagebody_dir, current_tab_title)
            
            # 使用DB格式创建设备
            from utils.tab_device_paths import normalize_device_file_name

            db_file_name = normalize_device_file_name(new_name)
            file_path = os.path.join(tab_folder, db_file_name)
            create_method = global_file_handler.create_new_db_file
            
            # 确保目录存在
            self.ensure_directory(tab_folder)
            
            # 检查设备名称唯一性（逻辑文件名含 .db）
            if not self.check_file_name_unique(db_file_name, tab_folder):
                # 显示错误提示
                ConfirmDialog.show_error(
                    self.main_window,
                    "错误",
                    "设备名称已存在，请使用其他名称",
                )
                return False, current_tab_title
            
            # 检查devKey唯一性（如果填写了devKey）
            if new_dev_key and not self.check_dev_key_unique(new_dev_key):
                # 显示错误提示
                ConfirmDialog.show_error(
                    self.main_window,
                    "错误",
                    "devKey已存在，请使用其他值",
                )
                return False, current_tab_title
            
            # 创建设备文件
            success = create_method(file_path, new_dev_key, new_dev_sn, param_data)
            
            if success:
                global_logger.info(f"成功创建DB格式设备: {new_name}.db")
                try:
                    from utils.mqtt import global_mqtt_manager
                    global_mqtt_manager.notify_device_source_changed(current_tab_title, file_path, True)
                except Exception:
                    pass
                return True, current_tab_title
            else:
                ConfirmDialog.show_error(
                    self.main_window,
                    "错误",
                    "创建设备失败，设备名称或 devKey 可能已存在",
                )
                return False, current_tab_title
        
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

