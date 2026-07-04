import os
from components.dialogs.file_picker_dialog import FilePickerDialog
from utils.file_handler import global_file_handler
from utils.logger import global_logger


class ImportExportManager:
    """导入导出管理器：Tab 级 devices.db + JSON 快照。"""

    def __init__(self, container_manager, main_window, tab_manager):
        self.container_manager = container_manager
        self.main_window = main_window
        self.tab_manager = tab_manager

    def handle_export_file(self):
        try:
            current_tab_index = self.tab_manager.active_tab_index
            if 0 <= current_tab_index < len(self.tab_manager.tab_labels):
                current_tab_title = self.tab_manager.tab_labels[current_tab_index].text()

                from utils.path_manager import global_path_manager

                messagebody_dir = global_path_manager.get_messagebody_path()
                tab_folder = os.path.join(messagebody_dir, current_tab_title)

                downloads_path = os.path.join(os.path.expanduser("~"), "Downloads")
                zip_output_path, _ = FilePickerDialog.get_save_file_name(
                    self.main_window,
                    "导出设备库",
                    os.path.join(downloads_path, f"{current_tab_title}_devices.zip"),
                    "ZIP Files (*.zip)",
                )
                if not zip_output_path:
                    return

                success = global_file_handler.export_files_to_zip(
                    tab_folder, zip_output_path, tab_title=current_tab_title
                )
                if success:
                    print(f"设备库导出成功: {zip_output_path}")
                else:
                    print("设备库导出失败")
        except Exception as e:
            print(f"处理导出文件事件失败: {e}")

    def handle_import_file(self):
        try:
            current_tab_index = self.tab_manager.active_tab_index
            if 0 <= current_tab_index < len(self.tab_manager.tab_labels):
                current_tab_title = self.tab_manager.tab_labels[current_tab_index].text()

                from utils.path_manager import global_path_manager

                messagebody_dir = global_path_manager.get_messagebody_path()
                tab_folder = os.path.join(messagebody_dir, current_tab_title)
                os.makedirs(tab_folder, exist_ok=True)

                downloads_path = os.path.join(os.path.expanduser("~"), "Downloads")
                file_paths, _ = FilePickerDialog.get_open_file_names(
                    self.main_window,
                    "导入设备",
                    downloads_path,
                    "设备文件 (*.db *.zip)",
                )
                if not file_paths:
                    return

                for file_path in file_paths:
                    ext = os.path.splitext(file_path)[1].lower()
                    if ext == ".zip":
                        global_file_handler.import_tab_from_zip(current_tab_title, file_path)
                    elif ext == ".db":
                        global_file_handler.import_device_db_file(current_tab_title, file_path)

                self.container_manager.file_list_manager.update_files(current_tab_title)
                self.container_manager.update_file_count_indicator()
        except Exception as e:
            print(f"处理导入文件事件失败: {e}")

    def cleanup(self):
        try:
            self.container_manager = None
            self.main_window = None
            self.tab_manager = None
            global_logger.debug("ImportExportManager 资源已清理")
        except Exception as e:
            global_logger.warning(f"ImportExportManager cleanup 失败: {e}")
