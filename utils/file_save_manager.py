import os
import threading
import time
from utils.logger import global_logger
from utils.file_handler import global_file_handler

class FileSaveManager:
    """文件保存管理器，实现批量保存机制，减少文件I/O操作"""
    
    def __init__(self):
        """初始化文件保存管理器"""
        # 保存队列，格式: [(file_path, data), ...]
        self._save_queue = []
        self._queue_lock = threading.Lock()
        self._is_running = False
        self._save_thread = None
        self._save_interval = 2.0  # 保存间隔（秒）
        
    def start(self):
        """启动文件保存管理器"""
        if not self._is_running:
            self._is_running = True
            self._save_thread = threading.Thread(target=self._save_loop, daemon=True)
            self._save_thread.start()
            global_logger.info("文件保存管理器已启动")
    
    def stop(self):
        """停止文件保存管理器"""
        if self._is_running:
            self._is_running = False
            if self._save_thread:
                self._save_thread.join(timeout=5)
            global_logger.info("文件保存管理器已停止")
    
    def queue_save(self, file_path, data):
        """
        将文件保存操作加入队列（批量保存整个列表）
        
        Args:
            file_path: 文件路径
            data: 要保存的数据列表
        """
        with self._queue_lock:
            # 检查是否已经在队列中，如果是则更新数据
            for i, (existing_path, existing_data, is_single) in enumerate(self._save_queue):
                if existing_path == file_path:
                    # 如果队列中已经有单行更新任务，且新任务是批量更新，则替换
                    if not is_single:
                        self._save_queue[i] = (file_path, data, False)
                    return
            # 如果不在队列中，添加新的保存任务
            self._save_queue.append((file_path, data, False))
    
    def clear_pending_for_file(self, file_path):
        """移除指定文件的待保存队列，避免外部批量写入后被旧表格数据覆盖。"""
        if not file_path:
            return
        with self._queue_lock:
            self._save_queue = [
                item for item in self._save_queue if item[0] != file_path
            ]

    def queue_single_save(self, file_path, row_data):
        """
        将单行保存操作加入队列
        
        Args:
            file_path: 文件路径
            row_data: 单行数据（字典格式）
        
        Returns:
            bool: 是否成功加入队列
        """
        with self._queue_lock:
            # 检查是否已经在队列中，如果是则更新数据
            for i, (existing_path, existing_data, is_single) in enumerate(self._save_queue):
                if existing_path == file_path:
                    # 如果队列中已经有批量更新任务，保持批量更新优先
                    if not is_single:
                        return True
                    # 如果队列中是单行更新任务，更新为新的单行数据
                    self._save_queue[i] = (file_path, row_data, True)
                    return True
            # 如果不在队列中，添加新的单行保存任务
            self._save_queue.append((file_path, row_data, True))
            return True
    
    def _save_loop(self):
        """保存循环，定期处理保存队列"""
        while self._is_running:
            time.sleep(self._save_interval)
            self._process_queue()
    
    def _process_queue(self):
        """处理保存队列"""
        if not self._save_queue:
            return
        
        # 复制队列并清空，避免在保存过程中被修改
        with self._queue_lock:
            save_tasks = self._save_queue.copy()
            self._save_queue.clear()
        
        # 批量处理保存任务
        for file_path, data, is_single in save_tasks:
            try:
                # 确保目录存在
                os.makedirs(os.path.dirname(file_path), exist_ok=True)
                
                # 根据 is_single 标志选择单行更新或批量更新
                if is_single:
                    success = global_file_handler.update_single_point(file_path, data)
                    if success:
                        global_logger.debug(f"单行更新文件成功: {file_path}")
                    else:
                        global_logger.error(f"单行更新文件失败: {file_path}")
                else:
                    success = global_file_handler.update_points_data(file_path, data)
                    if success:
                        global_logger.debug(f"批量保存文件成功: {file_path}")
                    else:
                        global_logger.error(f"批量保存文件失败: {file_path}")
                
                if success:
                    try:
                        from utils.mqtt.device_source_sync import resolve_tab_title_from_device_path
                        from utils.mqtt import global_mqtt_manager
                        tab_title = resolve_tab_title_from_device_path(file_path)
                        topology_changed = not is_single
                        if tab_title:
                            global_mqtt_manager.notify_device_source_changed(
                                tab_title, file_path, topology_changed
                            )
                    except Exception as notify_e:
                        global_logger.debug(f"通知MQTT设备源变更失败: {notify_e}")
            except Exception as e:
                global_logger.error(f"批量保存文件时发生异常: {file_path}, 错误: {e}")
    
    def flush(self):
        """立即处理保存队列"""
        self._process_queue()

# 全局文件保存管理器实例（添加容错处理 - 问题12修复）
try:
    global_file_save_manager = FileSaveManager()
except Exception as e:
    print(f"[ERROR] Failed to initialize FileSaveManager: {e}")
    # 提供一个最小化的备用文件保存管理器
    class FallbackFileSaveManager:
        def __init__(self): pass
        def start(self): pass
        def stop(self): pass
        def queue_save(self, *args, **kwargs): pass
        def queue_single_save(self, *args, **kwargs): return False
        def clear_pending_for_file(self, *args, **kwargs): pass
        def flush(self): pass
    global_file_save_manager = FallbackFileSaveManager()
