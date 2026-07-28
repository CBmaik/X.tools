from utils.file_handler import global_file_handler
from utils.path_manager import global_path_manager
from utils.logger import global_logger
import os

class FileHandlingAbstract:
    """文件处理抽象基类，封装核心逻辑"""
    
    # 统一支持的文件扩展名常量（仅支持DB格式）
    SUPPORTED_FILE_EXTENSIONS = ['.db']
    GATEWAY_DB_FILENAME = "网关.db"
    
    def __init__(self, tab_title=None, tooltip=None):
        self.tab_title = tab_title
        self.tooltip = tooltip
        self._copy_signal = None
    
    def get_tab_folder(self):
        """获取页签文件夹路径"""
        messagebody_dir = global_path_manager.get_messagebody_path()
        tab_folder = os.path.join(messagebody_dir, self.tab_title)
        return tab_folder
    
    def load_disabled_files(self):
        """加载禁用文件配置"""
        from utils.disabled_files_store import load_disabled_files

        return load_disabled_files(self.tab_title)
    
    def save_disabled_files(self, disabled_files):
        """保存禁用文件配置"""
        from utils.disabled_files_store import save_disabled_files

        save_disabled_files(self.tab_title, disabled_files)
    
    def load_card_order(self):
        """加载卡片排序顺序"""
        from utils.card_order_store import load_card_order

        return load_card_order(self.tab_title)
    
    def save_card_order(self, card_order):
        """保存卡片排序顺序"""
        from utils.card_order_store import save_card_order

        save_card_order(self.tab_title, card_order)

    @staticmethod
    def _pin_gateway_first(file_names, gateway_file=None):
        """将网关设备文件固定为列表第一项，其余文件相对顺序不变。"""
        gw = gateway_file or FileHandlingAbstract.GATEWAY_DB_FILENAME
        if gw not in file_names:
            return file_names
        return [gw] + [f for f in file_names if f != gw]

    def promote_gateway_to_first(self):
        """将网关设备文件置顶并持久化到 card_order。"""
        if not self.tab_title:
            return
        from utils.gateway_edgesync_format import resolve_gateway_filename_for_tab

        files_in_folder = self.get_files_in_folder()
        gateway_file = resolve_gateway_filename_for_tab(self.tab_title, files_in_folder)
        if not gateway_file or gateway_file not in files_in_folder:
            return
        saved_order = self.load_card_order()
        if saved_order:
            ordered = [f for f in saved_order if f in files_in_folder]
            for f in files_in_folder:
                if f not in ordered:
                    ordered.append(f)
        else:
            ordered = list(files_in_folder)
        self.save_card_order(self._pin_gateway_first(ordered, gateway_file))
    
    def get_files_in_folder(self):
        """获取 Tab 内所有逻辑设备文件名。"""
        from utils.tab_device_listing import list_tab_device_file_names

        try:
            return list_tab_device_file_names(self.tab_title)
        except Exception as e:
            global_logger.error(f"读取设备列表失败: {e}")
            return []
    
    def sort_files(self, files):
        """按 devices.ctime 排序文件。"""
        from utils.tab_device_service import TabDeviceService

        sorted_files = files.copy()
        file_times: dict[str, float] = {}
        for f in sorted_files:
            try:
                mtime = TabDeviceService.get_device_mtime(self.tab_title, f)
                file_times[f] = mtime if mtime is not None else 0
            except Exception:
                file_times[f] = 0
        try:
            sorted_files.sort(key=lambda f: file_times.get(f, 0), reverse=True)
        except Exception as e:
            global_logger.error(f"排序文件失败: {e}")
        
        # 应用保存的排序顺序
        saved_order = self.load_card_order()
        if saved_order:
            try:
                # 分离新文件和已保存顺序的文件
                saved_files = set(sorted_files) & set(saved_order)
                new_files = [f for f in sorted_files if f not in saved_order]
                
                # 按保存顺序排序已保存的文件
                ordered_saved_files = [f for f in saved_order if f in saved_files]
                
                # 合并文件列表：新文件在前，保存顺序的文件在后
                sorted_files = new_files + ordered_saved_files
            except Exception as e:
                # 记录错误并使用时间排序的文件列表
                from utils.logger import global_logger
                global_logger.error(f"应用保存的排序顺序失败: {e}")
        
        from utils.gateway_edgesync_format import resolve_gateway_filename_for_tab

        gateway_file = resolve_gateway_filename_for_tab(self.tab_title, sorted_files)
        return self._pin_gateway_first(sorted_files, gateway_file)
    
    def get_file_info(self, file_name):
        """获取文件信息"""
        try:
            tab_folder = self.get_tab_folder()
            file_path = os.path.join(tab_folder, file_name)
            return global_file_handler.get_file_info(file_path)
        except Exception as e:
            from utils.logger import global_logger
            global_logger.error(f"获取文件信息失败: {file_name}, 错误: {e}")
            return 0, 0, 0, "", "", 1
    
    def copy_file(self, file_name, on_complete=None):
        """复制文件；GUI 线程走异步复制。

        on_complete(success, source_file_name, new_path)
        """
        try:
            tab_folder = self.get_tab_folder()
            source_file_path = os.path.join(tab_folder, file_name)

            from utils.qt_main_thread import is_main_thread
            if is_main_thread():
                return self._copy_file_async(source_file_path, file_name, on_complete)

            from utils.generic_file_handler import GenericFileHandler

            success, new_path = GenericFileHandler.copy_file_impl(source_file_path)
            if success:
                self._after_copy_success(source_file_path, file_name)
            if on_complete:
                on_complete(success, file_name, new_path or "")
            return success
        except Exception as e:
            global_logger.error(f"复制文件失败: {file_name}, 错误: {e}")
            if on_complete:
                on_complete(False, file_name, "")
            return False

    def _copy_file_async(self, source_file_path, file_name, on_complete=None):
        from utils.stability_tasks import FileCopySignal, FileCopyTask
        from utils.async_task import global_task_manager

        if not hasattr(self, '_copy_signal') or self._copy_signal is None:
            self._copy_signal = FileCopySignal()
            self._copy_signal.copy_completed.connect(self._on_copy_signal)

        self._pending_copy = {
            "source_file_path": source_file_path,
            "file_name": file_name,
            "on_complete": on_complete,
        }
        global_task_manager.submit_task(FileCopyTask(self._copy_signal, source_file_path))
        return True

    def _on_copy_signal(self, success, new_path, message):
        pending = getattr(self, "_pending_copy", None) or {}
        self._pending_copy = None
        self._on_copy_completed(
            success,
            new_path,
            message,
            pending.get("source_file_path", ""),
            pending.get("file_name", ""),
            pending.get("on_complete"),
        )

    def _on_copy_completed(self, success, new_path, message, source_file_path, file_name, on_complete):
        if success:
            self._after_copy_success(source_file_path, file_name)
        elif self.tooltip:
            self.tooltip.show_tooltip(
                f"复制失败: {message or file_name}", status="error", duration=3000
            )
        if on_complete:
            on_complete(success, file_name, new_path or "")

    def _after_copy_success(self, source_file_path, file_name):
        from utils.file_info_cache import global_file_info_cache
        global_file_info_cache.invalidate_cache(self.tab_title, source_file_path)
        try:
            from utils.mqtt import global_mqtt_manager
            global_mqtt_manager.notify_device_source_changed(
                self.tab_title, source_file_path, True
            )
        except Exception:
            pass
        global_logger.info(f"文件复制成功: {file_name}")

    def delete_file(self, file_name):
        """删除文件"""
        try:
            tab_folder = self.get_tab_folder()
            file_path = os.path.join(tab_folder, file_name)
            
            # 删除前先使缓存失效
            from utils.file_info_cache import global_file_info_cache
            global_file_info_cache.invalidate_cache(self.tab_title, file_path)
            try:
                from utils.mqtt import global_mqtt_manager
                global_mqtt_manager.notify_device_source_changed(self.tab_title, file_path, True)
            except Exception:
                pass
            
            # 执行删除操作
            success = global_file_handler.delete_file(file_path)
            
            if success:
                from utils.gateway_edgesync_format import (
                    clear_gateway_device_file,
                    is_gateway_device_file,
                )

                if is_gateway_device_file(self.tab_title, file_name):
                    clear_gateway_device_file(self.tab_title)
                try:
                    from utils.card_avatar_store import remove_card_avatar

                    remove_card_avatar(self.tab_title, file_name)
                except Exception:
                    pass
                global_logger.info(f"文件删除成功: {file_name}")

            return success
        except Exception as e:
            global_logger.error(f"删除文件失败: {file_name}, 错误: {e}")
            return False

    def toggle_file_disable(self, file_name, disable):
        """切换文件禁用状态（增强版：返回成功/失败状态）"""
        try:
            disabled_files = self.load_disabled_files()
            if disable:
                disabled_files[file_name] = True
            else:
                if file_name in disabled_files:
                    del disabled_files[file_name]
            self.save_disabled_files(disabled_files)
            return True
        except Exception as e:
            from utils.logger import global_logger
            global_logger.error(f"切换文件禁用状态失败: {file_name}, 错误: {e}")
            return False
    
    def update_file_info(self, old_file_name, new_file_name, new_dev_key, new_dev_sn="", param_data=None):
        """更新文件信息"""
        tab_folder = self.get_tab_folder()
        old_file_path = os.path.join(tab_folder, old_file_name)
        
        # 获取当前文件信息
        _, _, _, current_dev_key, _, file_type = global_file_handler.get_file_info(old_file_path)
        
        # 检查新devKey是否唯一
        if new_dev_key != current_dev_key:
            if not global_file_handler.check_dev_key_unique(new_dev_key, old_file_path, file_type=file_type):
                return False, "devKey已存在"
        
        # 构建新文件路径
        if new_file_name != os.path.splitext(old_file_name)[0]:
            # 检查文件名唯一性
            if not global_file_handler.check_file_name_unique(new_file_name, tab_folder, old_file_path):
                return False, "文件名已存在"
            
            # 获取文件扩展名
            ext = os.path.splitext(old_file_name)[1]
            # 创建新文件路径
            new_file_path = os.path.join(tab_folder, f"{new_file_name}{ext}")
        else:
            new_file_path = old_file_path
        
        # 更新文件内容
        success = global_file_handler.update_file_info(old_file_path, new_file_path, new_dev_key, new_dev_sn, param_data)
        
        if success:
            # 使旧文件和新文件的缓存都失效
            from utils.file_info_cache import global_file_info_cache
            global_file_info_cache.invalidate_cache(self.tab_title, old_file_path)
            if new_file_path != old_file_path:
                global_file_info_cache.invalidate_cache(self.tab_title, new_file_path)
            try:
                from utils.mqtt import global_mqtt_manager
                global_mqtt_manager.notify_device_source_changed(self.tab_title, old_file_path, True)
                if new_file_path != old_file_path:
                    global_mqtt_manager.notify_device_source_changed(self.tab_title, new_file_path, True)
            except Exception:
                pass
            
            # 如果文件名发生变化，更新排序配置
            if new_file_path != old_file_path:
                from utils.gateway_edgesync_format import rename_gateway_device_file

                rename_gateway_device_file(
                    self.tab_title,
                    old_file_name,
                    os.path.basename(new_file_path),
                )
                # 加载当前的排序配置
                saved_order = self.load_card_order()
                if saved_order:
                    # 替换旧文件名为新文件名
                    updated_order = []
                    for file_name in saved_order:
                        if file_name == old_file_name:
                            # 保持原位置，替换为新文件名
                            updated_order.append(os.path.basename(new_file_path))
                        else:
                            updated_order.append(file_name)
                    # 保存更新后的排序配置
                    self.save_card_order(updated_order)

                from utils.disabled_files_store import rename_disabled_file

                rename_disabled_file(
                    self.tab_title,
                    old_file_name,
                    os.path.basename(new_file_path),
                )

                from utils.card_avatar_store import rename_card_avatar

                rename_card_avatar(
                    self.tab_title,
                    old_file_name,
                    os.path.basename(new_file_path),
                )
            
            global_logger.info(f"文件信息更新成功: {old_file_name} -> {new_file_name}")
        
        return success, ""