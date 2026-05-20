from PyQt6.QtCore import QObject, pyqtSignal, QRunnable
from utils.file_info_cache import global_file_info_cache
from utils.file_handler import global_file_handler
from utils.logger import global_logger
from utils.path_manager import global_path_manager
import os


class LoadFileInfoWorker(QRunnable):
    """异步加载单个文件详细信息的工作线程"""

    def __init__(self, tab_title, file_path, file_name, ext, callback, load_complete_callback):
        super().__init__()
        self.tab_title = tab_title
        self.file_path = file_path
        self.file_name = file_name
        self.ext = ext
        self.callback = callback
        self.load_complete_callback = load_complete_callback

    def run(self):
        try:
            if self.ext == '.db':
                file_data = global_file_handler.read_file(self.file_path)
                if not file_data:
                    global_logger.error(f"读取文件失败: {self.file_path}")
                    if self.load_complete_callback:
                        self.load_complete_callback(self.file_name, success=False)
                    return
                points_count = len(file_data.get('points', []))
                events_count = len(file_data.get('events', []))
                services_count = len(file_data.get('services', []))
                dev_key = file_data.get('devKey', "")
                dev_sn = file_data.get('devSn', "")
                is_disabled = False
                opt = 1
            else:
                points_count, events_count, services_count, dev_key, dev_sn, opt = global_file_handler.get_file_info(self.file_path)
                is_disabled = False

            global_file_info_cache.set_file_info(self.tab_title, self.file_path,
                (points_count, events_count, services_count, dev_key, dev_sn, is_disabled, opt))

            # 传递完整的6个参数（包含devKey/devSn）
            if self.callback:
                self.callback(self.file_name, points_count, events_count, services_count, dev_key, dev_sn)

            if self.load_complete_callback:
                self.load_complete_callback(self.file_name, success=True)

        except Exception as e:
            global_logger.error(f"懒加载文件信息失败: {self.file_name}, 错误: {e}")
            if self.load_complete_callback:
                self.load_complete_callback(self.file_name, success=False)


class LazyLoadManager(QObject):
    """懒加载管理器 - 负责文件信息的异步按需加载"""

    ui_update_requested = pyqtSignal(str, int, int, int, str, str)  # 更新卡片UI信号
    load_completed = pyqtSignal(str, bool)  # 加载完成信号

    def __init__(self, tab_title=None, thread_pool=None, parent=None):
        super().__init__(parent)
        self.tab_title = tab_title
        self.thread_pool = thread_pool
        self._loading_indices = set()
        self._max_concurrent_loads = 4

    def build_path(self, file_name):
        """构建完整的文件路径"""
        messagebody_dir = global_path_manager.get_messagebody_path()
        return os.path.join(messagebody_dir, self.tab_title, file_name)

    def schedule_load(self, index, items):
        """
        调度单个文件的懒加载

        Args:
            index: 项目索引
            items: 当前项目列表
        """
        try:
            if 0 <= index < len(items) and self.tab_title:
                item = items[index]
                file_name = item[0]
                ext = os.path.splitext(file_name)[1].lower()

                file_path = self.build_path(file_name)

                if not os.path.exists(file_path):
                    global_logger.debug(f"懒加载时文件不存在: {file_path}")
                    return

                cached_info = global_file_info_cache.get_file_info(self.tab_title, file_path)
                if cached_info and cached_info[0] > 0:
                    return

                if index in self._loading_indices:
                    return
                self._loading_indices.add(index)

                def update_card_info(file_name, points_count, events_count, services_count, dev_key, dev_sn):
                    """工作线程回调：通过信号发送UI更新请求到主线程（接收完整参数）"""
                    try:
                        self.ui_update_requested.emit(file_name, points_count, events_count, services_count, dev_key, dev_sn)
                    except Exception as e:
                        global_logger.error(f"发射更新卡片UI信号失败: {file_name}, 错误: {e}")

                def on_load_complete_safe(file_name, success=True):
                    """工作线程回调：清理索引并通知主线程加载完成"""
                    try:
                        self._loading_indices.discard(index)
                        self.load_completed.emit(file_name, success)
                    except Exception as e:
                        global_logger.error(f"发射懒加载完成信号失败: {file_name}, 错误: {e}")

                worker = LoadFileInfoWorker(self.tab_title, file_path, file_name, ext, update_card_info, on_load_complete_safe)
                self.thread_pool.start(worker)
        except Exception as e:
            self._loading_indices.discard(index)
            global_logger.error(f"懒加载过程出错: {e}")

    def is_loading(self, index):
        """检查指定索引的文件是否正在加载中"""
        return index in self._loading_indices

    def needs_loading(self, index, items):
        """检查指定索引的文件是否需要加载详细信息"""
        try:
            if 0 <= index < len(items):
                item = items[index]
                return item[1] == 0
        except Exception:
            pass
        return False

    def schedule_visible(self, visible_items, items):
        """
        调度可见项的懒加载（优化版：可视区域中心优先 + 固定并发数）

        Args:
            visible_items: 可见项目索引列表
            items: 所有项目列表
        """
        if not visible_items or len(visible_items) == 0:
            return

        # ✅ 按距离可视中心排序（中心优先，边缘延后）
        viewport_center = len(visible_items) // 2
        sorted_visible = sorted(visible_items, key=lambda idx: abs(idx - viewport_center))

        scheduled = 0
        max_concurrent = self._get_adaptive_concurrent_count()

        for index in sorted_visible:
            if scheduled >= max_concurrent:
                break
            if not self.is_loading(index) and self.needs_loading(index, items):
                self.schedule_load(index, items)
                scheduled += 1

    def _get_adaptive_concurrent_count(self):
        """根据系统资源动态调整并发数"""
        try:
            from utils.resource_manager import global_resource_manager
            status = global_resource_manager.get_resource_status()

            if status['is_critical']:
                return 1  # 资源紧张时降至1
            elif status['is_cpu_high'] or status['is_mem_high']:
                return 2  # 中等负载时降至2
            else:
                return self._max_concurrent_loads  # 正常情况
        except Exception:
            return self._max_concurrent_loads

    def schedule_next(self, visible_items, items):
        """
        调度下一个待懒加载的文件（优化版：统一使用中心优先调度）

        Args:
            visible_items: 可见项目索引列表
            items: 所有项目列表
        """
        try:
            available_slots = self._max_concurrent_loads - len(self._loading_indices)
            if available_slots <= 0:
                return

            # ✅ 与 schedule_visible() 统一使用中心优先调度
            if not visible_items or len(visible_items) == 0:
                return

            viewport_center = len(visible_items) // 2
            sorted_visible = sorted(visible_items, key=lambda idx: abs(idx - viewport_center))

            scheduled = 0
            max_concurrent = min(available_slots, self._get_adaptive_concurrent_count())

            for index in sorted_visible:
                if scheduled >= max_concurrent:
                    break
                if not self.is_loading(index) and self.needs_loading(index, items):
                    self.schedule_load(index, items)
                    scheduled += 1
        except Exception as e:
            global_logger.error(f"调度下一个懒加载任务失败: {e}")

    def cancel_all(self):
        """取消所有正在进行的懒加载任务"""
        self._loading_indices.clear()

    @property
    def loading_count(self):
        """获取正在加载的任务数量"""
        return len(self._loading_indices)

    @property
    def max_concurrent_loads(self):
        """获取最大并发数"""
        return self._max_concurrent_loads

    def mark_loading_complete(self, index):
        """标记指定索引的文件加载完成"""
        self._loading_indices.discard(index)

    def cleanup(self):
        """清理资源"""
        self.cancel_all()
        global_logger.info("LazyLoadManager资源清理完成")
