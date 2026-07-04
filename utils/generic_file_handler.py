import os
from typing import Optional
from utils.path_manager import global_path_manager
from utils.logger import global_logger
from utils.base_classes import BaseFileHandler


class AsyncGenericFileHandler:
    """通用文件处理工具类 - 异步版本"""
    
    @staticmethod
    async def check_dev_key_unique_async(dev_key, exclude_file_path=None, file_type=None):
        from utils.tab_device_service import TabDeviceService

        return TabDeviceService.check_dev_key_unique(
            dev_key, exclude_file_path=exclude_file_path, file_type=file_type
        )
    
    @staticmethod
    async def check_file_name_unique_async(file_name, directory_path, exclude_file_path=None):
        """异步检查文件名是否唯一"""
        from utils.async_file_utils import async_listdir, async_exists
        
        normalized_file_name = file_name.lower().strip() if file_name else ""
        normalized_exclude_path = os.path.normpath(exclude_file_path) if exclude_file_path else None
        
        if not await async_exists(directory_path):
            return True
        
        file_names = await async_listdir(directory_path)
        
        for existing_file_name in file_names:
            existing_base_name, _ = os.path.splitext(existing_file_name)
            
            if existing_base_name.lower().strip() == normalized_file_name:
                existing_file_path = os.path.join(directory_path, existing_file_name)
                normalized_existing_path = os.path.normpath(existing_file_path)
                
                if not normalized_exclude_path or normalized_existing_path != normalized_exclude_path:
                    global_logger.debug(f"发现重复文件名: '{file_name}' 与现有文件 '{existing_file_name}'")
                    return False
        
        return True
    
    @staticmethod
    async def delete_file_async(file_path):
        """异步删除文件（带重试机制）"""
        from utils.async_file_utils import async_remove, async_exists
        
        if not await async_exists(file_path):
            global_logger.warning(f"文件不存在: {file_path}")
            return False
        
        return await async_remove(file_path)


async def async_exists(path: str) -> bool:
    """异步检查路径是否存在"""
    from utils.async_file_utils import async_exists as _async_exists
    return await _async_exists(path)

class GenericFileHandler(BaseFileHandler):
    """通用文件处理工具类，负责文件的基本操作，如复制、删除、检查等"""
    
    @staticmethod
    def copy_file_impl(source_file_path):
        """复制文件并生成新文件名（阻塞 I/O，应在后台线程调用）。

        Returns:
            tuple[bool, str]: (是否成功, 新文件路径)
        """
        from utils.main_thread_guard import assert_not_main_thread

        assert_not_main_thread("copy_file_impl")
        ext = os.path.splitext(source_file_path)[1].lower()
        if ext != ".db":
            global_logger.error(f"不支持复制此文件类型: {source_file_path}")
            return False, ""

        from utils.tab_device_service import TabDeviceService

        ctx = TabDeviceService.resolve_context(source_file_path)
        if not ctx:
            global_logger.error(f"无法解析设备路径: {source_file_path}")
            return False, ""
        tab_title, src_name = ctx
        new_file_path = TabDeviceService.clone_device(tab_title, src_name)
        if not new_file_path:
            return False, ""

        try:
            from utils.file_handler import global_file_handler
            from utils.sync_config_helper import ensure_sync_config
            from utils.mqtt import global_mqtt_manager

            file_data = global_file_handler.read_file(new_file_path)
            points = file_data.get("points", []) if file_data else []
            updated_points, has_changes, _ = ensure_sync_config(points)
            if has_changes:
                global_file_handler.update_points_data(new_file_path, updated_points)
            global_mqtt_manager.notify_device_source_changed(tab_title, new_file_path, True)
        except Exception as sync_e:
            global_logger.debug(f"副本测点策略补全/MQTT通知: {sync_e}")

        return True, new_file_path

    @staticmethod
    def copy_file(source_file_path):
        """复制文件并生成新文件名"""
        success, _ = GenericFileHandler.copy_file_impl(source_file_path)
        return success

    def delete_file(self, file_path):
        """删除设备（逻辑删除）。"""
        try:
            from utils.tab_device_listing import device_path_exists
            from utils.tab_device_service import TabDeviceService

            if device_path_exists(file_path):
                return TabDeviceService.delete_device_file(file_path)

            if os.path.exists(file_path):
                # 从文件路径中提取页签标题和文件名
                messagebody_path = global_path_manager.get_messagebody_path()
                if messagebody_path in file_path:
                    # 分割路径，获取页签标题和文件名
                    parts = file_path.split(os.sep)
                    # 找到MessageBody的索引
                    messagebody_dir = os.path.basename(messagebody_path)
                    if messagebody_dir in parts:
                        msg_body_index = parts.index(messagebody_dir)
                        # 如果MessageBody后面至少有两个部分，分别是页签标题和文件名
                        if len(parts) > msg_body_index + 2:
                            tab_title = parts[msg_body_index + 1]
                            file_name = parts[msg_body_index + 2]
                            from utils.runtime_tuning import publish_tab_db_only_enabled
                            if not publish_tab_db_only_enabled():
                                from utils.db_manager import global_db_manager
                                global_db_manager.delete_by_file_name(tab_title, file_name)
                            else:
                                from utils.tab_publish_store import TabPublishStore
                                TabPublishStore.for_tab(tab_title).delete_by_file_name(file_name)
                
                # 尝试删除文件，添加重试机制
                import time
                max_retries = 3
                retry_delay = 0.5
                
                for attempt in range(max_retries):
                    try:
                        os.remove(file_path)
                        global_logger.info(f"文件已删除: {file_path}")
                        return True
                    except OSError as e:
                        # 如果是文件被占用的错误，尝试重试
                        if e.winerror == 32:  # [WinError 32] 另一个程序正在使用此文件
                            if attempt < max_retries - 1:
                                time.sleep(retry_delay)
                                continue
                            else:
                                global_logger.error(f"删除文件失败: {file_path}, 错误: {e}，文件可能被其他程序占用")
                                return False
                        else:
                            # 其他错误，直接返回失败
                            global_logger.error(f"删除文件失败: {file_path}, 错误: {e}")
                            return False
            else:
                global_logger.warning(f"文件不存在: {file_path}")
                return False
        except Exception as e:
            global_logger.error(f"删除文件失败: {file_path}, 错误: {e}")
            return False

    @staticmethod
    def delete_file_static(file_path):
        """静态方法接口，保持向后兼容"""
        # 创建临时实例来调用实例方法
        instance = GenericFileHandler()
        return instance.delete_file(file_path)

    @staticmethod
    def get_file_info(file_path):
        """获取文件中的points数量、events数量、services数量、devKey和devSn"""
        points_count = 0
        events_count = 0
        services_count = 0
        dev_key = ""
        dev_sn = ""
        opt = 1  # 默认值为1（测点）
        
        # 检查是否为临时文件
        file_name = os.path.basename(file_path)
        if file_name.startswith('~$'):
            return points_count, events_count, services_count, dev_key, dev_sn, opt
        
        # 检查文件扩展名
        ext = os.path.splitext(file_path)[1].lower()

        if ext == '.db':
            # DB文件，使用统一的read_file方法读取
            from utils.file_handler import global_file_handler
            file_data = global_file_handler.read_file(file_path)
            if file_data:
                points_count = len(file_data.get('points', []))
                events_count = len(file_data.get('events', []))
                services_count = len(file_data.get('services', []))
                # 读取设备信息中的devKey和devSn
                dev_key = file_data.get('devKey', '')
                dev_sn = file_data.get('devSn', '')
        
        return points_count, events_count, services_count, dev_key, dev_sn, opt

    @staticmethod
    def check_dev_key_unique(dev_key, exclude_file_path=None, file_type=None):
        """检查devKey是否在所有文件中唯一
        
        参数:
            dev_key: 要检查的devKey值
            exclude_file_path: 可选，要排除的文件路径（用于编辑时允许使用原devKey）
            file_type: 可选，文件类型（1=测点，2=事件，3=属性），如果指定则只检查相同类型的文件
            
        返回值:
            bool: True表示唯一，False表示已存在
        """
        from utils.tab_device_service import TabDeviceService

        return TabDeviceService.check_dev_key_unique(
            dev_key, exclude_file_path=exclude_file_path, file_type=file_type
        )

    @staticmethod
    def check_file_name_unique(file_name, directory_path, exclude_file_path=None):
        """检查文件名是否唯一
        
        参数:
            file_name: 要检查的文件名（不包含扩展名）
            directory_path: 要检查的目录路径
            exclude_file_path: 可选，要排除的文件路径（用于编辑时允许使用原文件名）
            
        返回值:
            bool: True表示唯一，False表示已存在
        """
        from utils.tab_device_service import TabDeviceService

        return TabDeviceService.check_file_name_unique(
            file_name, directory_path, exclude_file_path=exclude_file_path
        )

# 为了保持向后兼容性，提供静态方法接口
GenericFileHandler.delete_file = GenericFileHandler.delete_file_static