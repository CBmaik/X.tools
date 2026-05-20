from PyQt6.QtCore import QObject, pyqtSignal, QMutex, QMutexLocker, QThreadPool, QTimer, QRunnable
from components.file_handling_abstract import FileHandlingAbstract
from utils.file_info_cache import global_file_info_cache
from utils.file_handler import global_file_handler
from utils.logger import global_logger, debug_log
from utils.config_manager import global_config_manager
from utils.path_manager import global_path_manager
import os
import time
import uuid
import multiprocessing


class WorkerSignals(QObject):
    """信号类，用于传递异步任务的结果"""
    finished = pyqtSignal(list, object)


class LoadFilesWorker(QRunnable):
    """异步加载文件列表的工作线程 - 优化版V2：scandir+自适应延迟+工作线程排序"""

    BATCH_SIZE = 50
    BASE_BATCH_DELAY = 0.01

    def __init__(self, tab_title, request_id):
        super().__init__()
        self.setAutoDelete(True)  # 线程池自动清理
        self.tab_title = tab_title
        self.request_id = request_id
        self.signals = WorkerSignals()
        self._is_cancelled = False

    def cancel(self):
        """取消此工作线程"""
        self._is_cancelled = True

    def run(self):
        """执行文件加载任务（优化版：批量模式减少I/O）"""
        if self._is_cancelled:
            return

        file_items = []

        messagebody_dir = global_path_manager.get_messagebody_path()
        tab_folder = os.path.join(messagebody_dir, self.tab_title)

        if not os.path.exists(tab_folder):
            self.signals.finished.emit(file_items, self.request_id)
            return

        from utils.disabled_files_store import load_disabled_files

        tab_disabled_files = load_disabled_files(self.tab_title)

        try:
            global_file_info_cache.enter_bulk_mode()  # 进入批量模式
            all_files_metadata = self._collect_metadata_fast(tab_folder, tab_disabled_files)
        except Exception as e:
            global_logger.error(f"收集文件列表失败: {e}")
            global_file_info_cache.exit_bulk_mode()
            self.signals.finished.emit(file_items, self.request_id)
            return

        if self._is_cancelled:
            global_file_info_cache.exit_bulk_mode()
            return

        total_files = len(all_files_metadata)
        debug_log(f"开始加载文件列表: {total_files}个文件（使用scandir优化 + 批量缓存模式）")

        try:
            from utils.resource_manager import global_resource_manager

            batch_size = max(5, global_resource_manager.get_adaptive_batch_size(self.BATCH_SIZE))
            lightweight = global_resource_manager.should_use_lightweight_mode()
            file_items = self._process_in_batches(
                all_files_metadata,
                batch_size=batch_size,
                lightweight=lightweight,
            )
        finally:
            global_file_info_cache.exit_bulk_mode()

        if self._is_cancelled or not file_items:
            if not self._is_cancelled:
                self.signals.finished.emit(file_items, self.request_id)
            return

        file_items = self._sort_in_worker_thread(file_items)

        if not self._is_cancelled:
            debug_log(f"文件列表加载完成: {len(file_items)}个文件")
            self.signals.finished.emit(file_items, self.request_id)

    def _collect_metadata_fast(self, tab_folder, tab_disabled_files):
        """使用 scandir() 快速收集文件元数据"""
        all_files_metadata = []

        with os.scandir(tab_folder) as entries:
            for entry in entries:
                if self._is_cancelled:
                    return []

                if entry.name.startswith('~$'):
                    continue

                ext = os.path.splitext(entry.name)[1].lower()
                if ext not in FileHandlingAbstract.SUPPORTED_FILE_EXTENSIONS:
                    continue

                is_disabled = tab_disabled_files.get(entry.name, False)

                try:
                    stat = entry.stat()
                    ctime = stat.st_ctime
                    file_size = stat.st_size
                except OSError:
                    ctime = 0
                    file_size = 0

                all_files_metadata.append((entry.name, entry.path, ext, is_disabled, ctime, file_size))

        return all_files_metadata

    def _process_in_batches(self, all_files_metadata, batch_size=None, lightweight=False):
        """分批处理文件信息（批大小随资源自适应；轻量模式下批次间短暂让步 CPU）"""
        file_items = []
        total_files = len(all_files_metadata)
        bs = batch_size if batch_size else self.BATCH_SIZE

        for batch_start in range(0, total_files, bs):
            if self._is_cancelled:
                return []

            batch_end = min(batch_start + bs, total_files)
            current_batch = all_files_metadata[batch_start:batch_end]

            for file_name, file_path, ext, is_disabled, ctime, file_size in current_batch:
                if self._is_cancelled:
                    return []

                try:
                    cached_info = global_file_info_cache.get_file_info(self.tab_title, file_path)

                    if cached_info and cached_info[0] > 0:
                        points_count, events_count, services_count, dev_key, dev_sn, _, opt = cached_info
                        file_items.append((file_name, points_count, events_count, services_count,
                                          dev_key, dev_sn, is_disabled, opt, ctime))
                    else:
                        # 读取文件获取完整的设备信息（包括devKey/devSn）
                        points_count, events_count, services_count, dev_key, dev_sn, opt = \
                            global_file_handler.get_file_info(file_path)

                        file_items.append((file_name, points_count, events_count, services_count,
                                          dev_key, dev_sn, is_disabled, opt, ctime))

                        # 更新缓存（包含完整的devKey/devSn信息）
                        global_file_info_cache.set_file_info(
                            self.tab_title, file_path,
                            (points_count, events_count, services_count, dev_key, dev_sn, is_disabled, opt)
                        )
                except Exception as e:
                    global_logger.warning(f"处理文件失败: {file_name}, 错误: {e}")
                    continue

            if lightweight and batch_end < total_files:
                time.sleep(0.002)

        file_items = [(item[0], item[1], item[2], item[3], item[4], item[5], item[6], item[7]) for item in file_items]
        return file_items

    def _sort_in_worker_thread(self, file_items):
        """在工作线程中完成排序"""
        if not file_items:
            return file_items

        try:
            file_names = [item[0] for item in file_items]
            file_handling = FileHandlingAbstract(self.tab_title)
            sorted_file_names = file_handling.sort_files(file_names)

            file_name_to_item = {item[0]: item for item in file_items}
            sorted_file_items = [file_name_to_item[name] for name in sorted_file_names if name in file_name_to_item]

            for name, item in file_name_to_item.items():
                if name not in sorted_file_names:
                    sorted_file_items.append(item)

            return sorted_file_items
        except Exception as e:
            global_logger.error(f"文件排序失败: {e}，使用原始顺序")
            return file_items


class DataManager(QObject):
    """文件数据管理器 - 负责所有数据CRUD操作和线程管理"""

    data_changed = pyqtSignal(list)  # 数据变化信号
    files_updated = pyqtSignal()  # 文件更新信号（兼容原有信号）
    recalibrate_requested = pyqtSignal()  # 校准请求信号

    def __init__(self, tab_title=None, parent=None):
        super().__init__(parent)
        self.tab_title = tab_title
        self.items = []
        self.all_items = []
        self.current_update_tab = tab_title

        self._data_mutex = QMutex()
        self._current_request_id = None
        self._pending_workers = []

        self.file_handling = FileHandlingAbstract(tab_title) if tab_title else None

        self.thread_pool = QThreadPool()
        cpu_count = multiprocessing.cpu_count()

        if cpu_count >= 10:
            thread_count = 4
        elif cpu_count >= 6:
            thread_count = min(cpu_count // 2, 6)
        else:
            thread_count = max(2, cpu_count)

        self.thread_pool.setMaxThreadCount(thread_count)
        global_logger.info(f"DataManager线程池初始化完成，最大线程数: {thread_count} (CPU核心数: {cpu_count})")

        self._file_to_index_map = {}

        self._last_filter_text = ""

        self._disabled_cache = {}
        self._disabled_cache_time = 0
        self._disabled_cache_ttl = 5
        self._cached_tab_title_for_disabled = None

    def _get_is_disabled(self, file_name):
        """获取禁用状态（带TTL缓存+页签切换检测，减少配置文件I/O）"""
        if self._cached_tab_title_for_disabled != self.tab_title:
            self._disabled_cache.clear()
            self._disabled_cache_time = 0
            self._cached_tab_title_for_disabled = self.tab_title

        current_time = time.time()
        if (current_time - self._disabled_cache_time) > self._disabled_cache_ttl:
            from utils.disabled_files_store import load_disabled_files

            self._disabled_cache = load_disabled_files(self.tab_title)
            self._disabled_cache_time = current_time

        return self._disabled_cache.get(file_name, False)

    def invalidate_disabled_cache(self) -> None:
        """禁用配置变更后清空 TTL 缓存，确保后续读取为最新状态。"""
        self._disabled_cache.clear()
        self._disabled_cache_time = 0
        self._cached_tab_title_for_disabled = self.tab_title

    def apply_file_disabled_state(self, file_name: str, is_disabled: bool) -> bool:
        """将单个文件的禁用状态同步到 all_items / items（列表与配置一致）。"""
        if not file_name:
            return False

        def _patch(items):
            changed = False
            for i, item in enumerate(items):
                if item[0] != file_name:
                    continue
                items[i] = (
                    item[0],
                    item[1],
                    item[2],
                    item[3],
                    item[4],
                    item[5],
                    is_disabled,
                    item[7],
                )
                changed = True
            return changed

        with QMutexLocker(self._data_mutex):
            changed = _patch(self.all_items)
            changed = _patch(self.items) or changed
            if changed:
                self._build_file_index_map()
                if self._cached_tab_title_for_disabled == self.tab_title:
                    if is_disabled:
                        self._disabled_cache[file_name] = True
                    else:
                        self._disabled_cache.pop(file_name, None)
                    self._disabled_cache_time = time.time()
                else:
                    self.invalidate_disabled_cache()
            return changed

    def _build_file_index_map(self):
        """O(n) 构建文件名→索引的哈希映射（仅在数据变更时调用一次）"""
        self._file_to_index_map = {item[0]: idx for idx, item in enumerate(self.items)}

    def _find_item_index_fast(self, file_name):
        """O(1) 哈希查找文件索引"""
        return self._file_to_index_map.get(file_name, -1)

    def build_path(self, file_name):
        """构建完整的文件路径"""
        messagebody_dir = global_path_manager.get_messagebody_path()
        return os.path.join(messagebody_dir, self.tab_title, file_name)

    def load_files(self, tab_title):
        """
        更新文件列表（带资源自适应）- 全量重建

        Args:
            tab_title: 页签标题
        """
        self.tab_title = tab_title

        if not self.file_handling:
            self.file_handling = FileHandlingAbstract(tab_title)
        else:
            self.file_handling.tab_title = tab_title

        self.current_update_tab = tab_title

        self.cancel_pending_tasks()

        try:
            from utils.resource_manager import global_resource_manager

            safe_thread_count = global_resource_manager.get_safe_thread_count()
            if hasattr(self, 'thread_pool') and self.thread_pool:
                current_max = self.thread_pool.maxThreadCount()
                if current_max != safe_thread_count:
                    self.thread_pool.setMaxThreadCount(safe_thread_count)
                    global_logger.debug(f"动态调整线程池大小: {current_max} -> {safe_thread_count}")

            if global_resource_manager.should_use_lightweight_mode():
                global_logger.warning("系统资源紧张，启用轻量加载模式")

            global_resource_manager.log_resource_warning_if_needed("文件列表加载")

        except Exception as e:
            global_logger.warning(f"资源管理器集成失败（使用默认配置）: {e}")

        new_request_id = str(uuid.uuid4())
        self._current_request_id = new_request_id

        worker = LoadFilesWorker(tab_title, new_request_id)
        worker.signals.finished.connect(lambda file_items, req_id: self.on_load_complete(file_items, tab_title, req_id))

        self._pending_workers.append(worker)
        self.thread_pool.start(worker)

    def on_load_complete(self, file_items, tab_title, request_id):
        """
        文件加载完成后的回调函数

        Args:
            file_items: 加载的文件列表（已排序）
            tab_title: 加载文件时的页签标题
            request_id: 请求ID，用于验证是否是当前有效的请求
        """
        if request_id != self._current_request_id:
            global_logger.debug(f"忽略过期的加载结果: request_id={request_id}, current={self._current_request_id}")
            return

        if hasattr(self, 'current_update_tab') and self.current_update_tab != tab_title:
            return

        self._cleanup_completed_workers()

        with QMutexLocker(self._data_mutex):
            self.all_items = file_items
            self.items = file_items
            self._build_file_index_map()

        if getattr(self, "_last_filter_text", ""):
            self.filter_items(self._last_filter_text)
        else:
            self.data_changed.emit(self.items)
        self.files_updated.emit()

        has_uncalibrated = any(
            not item or item[1] <= 0 for item in file_items
        )
        if has_uncalibrated:
            QTimer.singleShot(500, lambda: self.recalibrate_all())
            global_logger.debug("检测到未校准文件，安排增量校准")
        else:
            global_logger.debug("所有文件已校准，跳过校准（性能优化）")

    def _cleanup_completed_workers(self):
        """清理已完成的worker对象，防止内存泄漏"""
        try:
            active_workers = []
            for worker in self._pending_workers:
                if hasattr(worker, '_is_cancelled') and worker._is_cancelled:
                    continue
                if hasattr(worker, '_is_finished') and worker._is_finished:
                    continue
                active_workers.append(worker)
            self._pending_workers = active_workers
        except Exception as e:
            global_logger.debug(f"清理已完成的worker失败: {e}")

    def update_single(self, full_file_name):
        """
        增量更新单个文件信息 - 优化版：锁外执行I/O

        Args:
            full_file_name: 完整文件名（包含扩展名）

        Returns:
            bool: 更新是否成功
        """
        try:
            if not self.tab_title or not full_file_name:
                return False

            file_path = self.build_path(full_file_name)

            if not os.path.exists(file_path):
                global_logger.warning(f"增量更新失败：文件不存在 {file_path}")
                return False

            new_info = self.fetch_file_info(file_path, full_file_name)
            if not new_info:
                global_logger.warning(f"获取文件信息失败: {full_file_name}")
                return False

            with QMutexLocker(self._data_mutex):
                index = self._find_item_index_fast(full_file_name)
                if index >= 0:
                    self.items[index] = new_info
                    self.all_items = list(self.items)
                    self._build_file_index_map()
                else:
                    global_logger.warning(f"未找到文件: {full_file_name}")
                    return False

            global_logger.debug(f"增量更新成功: {full_file_name}")
            self.data_changed.emit(self.items)
            return True

        except Exception as e:
            global_logger.error(f"增量更新异常: {full_file_name}, 错误: {e}")
            return False

    def fetch_file_info(self, file_path, file_name):
        """
        获取单个文件的最新信息

        Args:
            file_path: 文件完整路径
            file_name: 文件名（包含扩展名）

        Returns:
            tuple: 文件信息元组
        """
        try:
            cached_info = global_file_info_cache.get_file_info(self.tab_title, file_path)

            if cached_info and cached_info[0] > 0:
                points_count, events_count, services_count, dev_key, dev_sn, is_disabled, opt = cached_info[:7]
            else:
                points_count, events_count, services_count, dev_key, dev_sn, opt = 0, 0, 0, "", "", 1

                file_data = global_file_handler.read_file(file_path)
                if file_data:
                    points_count = len(file_data.get('points', []))
                    events_count = len(file_data.get('events', []))
                    services_count = len(file_data.get('services', []))
                    dev_key = file_data.get('devKey', "")
                    dev_sn = file_data.get("devSn", "")

                global_file_info_cache.set_file_info(
                    self.tab_title, file_path,
                    (points_count, events_count, services_count, dev_key, dev_sn, False, opt)
                )

            is_disabled = self._get_is_disabled(file_name)

            return (file_name, points_count, events_count, services_count, dev_key, dev_sn, is_disabled, opt)

        except Exception as e:
            global_logger.error(f"获取文件信息失败: {file_path}, 错误: {e}")
            return None

    def remove_single(self, full_file_name):
        """
        从列表中移除单个文件

        Args:
            full_file_name: 完整文件名（包含扩展名）

        Returns:
            bool: 移除是否成功
        """
        try:
            removed = False
            with QMutexLocker(self._data_mutex):
                index = self._find_item_index_fast(full_file_name)
                if index >= 0:
                    self.items.pop(index)
                    self.all_items = list(self.items)
                    self._build_file_index_map()
                    global_logger.debug(f"增量删除成功: {full_file_name}")
                    removed = True
                else:
                    global_logger.warning(f"未找到要删除的文件: {full_file_name}")

            # 必须在释放锁之后再发信号：槽函数（如 VirtualFileCardList 空状态）
            # 会再次获取 _data_mutex，持锁 emit 会导致死锁、界面冻结。
            if removed:
                self.data_changed.emit(self.items)
                self.files_updated.emit()
                return True
            return False

        except Exception as e:
            global_logger.error(f"增量删除异常: {full_file_name}, 错误: {e}")
            return False

    def get_last_filter_text(self):
        """上次用于过滤的原始文本（strip 后），供拖拽合并后重新应用过滤。"""
        return getattr(self, "_last_filter_text", "") or ""

    def filter_items(self, search_text):
        """
        根据搜索文本过滤文件

        Args:
            search_text: 搜索文本
        """
        self._last_filter_text = (search_text or "").strip()
        search_text = self._last_filter_text.lower()

        if not search_text:
            self.items = self.all_items
            self._build_file_index_map()
        else:
            filtered_items = []
            for item in self.all_items:
                file_name, _, _, _, dev_key, _, _, _ = item
                file_name_without_ext = os.path.splitext(file_name)[0]

                if (search_text in file_name.lower() or
                    search_text in file_name_without_ext.lower() or
                    search_text in dev_key.lower()):
                    filtered_items.append(item)

            self.items = filtered_items
            self._build_file_index_map()

        self.data_changed.emit(self.items)

    def clear(self):
        """清空文件列表"""
        self.items = []
        self.all_items = []
        self._last_filter_text = ""
        self._file_to_index_map.clear()
        self.data_changed.emit(self.items)
        self.files_updated.emit()

    def get_items(self):
        """获取当前项目列表"""
        return self.items

    def get_file_count(self):
        """获取当前文件数量"""
        return len(self.items)

    def cancel_pending_tasks(self):
        """取消所有待处理的任务"""
        try:
            for worker in self._pending_workers:
                if hasattr(worker, 'cancel'):
                    worker.cancel()

            self._pending_workers.clear()
            global_logger.debug("已取消所有待处理的文件加载任务")
        except Exception as e:
            global_logger.error(f"取消任务失败: {e}")

    def recalibrate_all(self):
        """触发全量校准（通过信号通知CardLabelSyncManager）"""
        self.recalibrate_requested.emit()
        global_logger.debug("已发送校准请求信号")

    @property
    def data_mutex(self):
        """获取数据互斥锁（供协作组件使用）"""
        return self._data_mutex

    def cleanup(self):
        """清理资源"""
        try:
            self.cancel_pending_tasks()

            if hasattr(self, 'thread_pool') and self.thread_pool:
                self.thread_pool.clear()
                self.thread_pool.waitForDone(2000)

            self.clear()

            if hasattr(self, '_data_mutex'):
                self._data_mutex = None

            global_logger.info("DataManager资源清理完成")
        except Exception as e:
            global_logger.error(f"DataManager资源清理失败: {e}")
