from PyQt6.QtCore import QObject, pyqtSignal, QMutex, QMutexLocker, QThreadPool, QRunnable, QThread, QTimer
from components.file_handling_abstract import FileHandlingAbstract
from utils.file_info_cache import global_file_info_cache
from utils.file_handler import global_file_handler
from utils.logger import global_logger, debug_log
from utils.path_manager import global_path_manager
import os
import time
import uuid
import multiprocessing


class WorkerSignals(QObject):
    """信号类，用于传递异步任务的结果"""
    finished = pyqtSignal(list, object)
    error_occurred = pyqtSignal(str, object)


class LoadFilesWorker(QRunnable):
    """异步加载文件列表的工作线程 - 优化版V2：scandir+自适应延迟+工作线程排序"""

    BATCH_SIZE = 50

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
        """执行文件加载任务（单 DB：一次 SQL 查询）。"""
        if self._is_cancelled:
            return

        file_items = []
        from utils.disabled_files_store import load_disabled_files
        from utils.tab_device_service import TabDeviceService

        tab_disabled_files = load_disabled_files(self.tab_title)
        try:
            TabDeviceService.ensure_tab_ready(self.tab_title)
            per_tab_items = TabDeviceService.list_devices_for_tab(
                self.tab_title, tab_disabled_files
            )
            if per_tab_items:
                file_handling = FileHandlingAbstract(self.tab_title)
                sorted_names = file_handling.sort_files([item[0] for item in per_tab_items])
                item_map = {item[0]: item for item in per_tab_items}
                file_items = [item_map[name] for name in sorted_names if name in item_map]
                for name, item in item_map.items():
                    if name not in sorted_names:
                        file_items.append(item)
            if not self._is_cancelled:
                debug_log(f"Tab 设备列表加载完成: {len(file_items)} 台")
                self.signals.finished.emit(file_items, self.request_id)
        except Exception as e:
            global_logger.error(f"设备列表加载失败 [{self.tab_title}]: {e}")
            if not self._is_cancelled:
                self.signals.error_occurred.emit(str(e), self.request_id)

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
                if entry.name == "devices.db":
                    continue
                from utils.tab_device_paths import is_reserved_tab_db_filename

                if is_reserved_tab_db_filename(entry.name):
                    continue

                is_disabled = tab_disabled_files.get(entry.name, False)

                try:
                    stat = entry.stat()
                    ctime = stat.st_ctime
                    mtime = stat.st_mtime
                    file_size = stat.st_size
                except OSError:
                    ctime = 0
                    mtime = 0
                    file_size = 0

                all_files_metadata.append((entry.name, entry.path, ext, is_disabled, ctime, file_size, mtime))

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

            for file_name, file_path, ext, is_disabled, ctime, file_size, mtime in current_batch:
                if self._is_cancelled:
                    return []

                try:
                    cached_info = global_file_info_cache.get_file_info(
                        self.tab_title, file_path, known_mtime=mtime
                    )

                    if cached_info:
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
                QThread.msleep(2)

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
    items_appended = pyqtSignal(list)  # 尾部增量追加（opt=8 批量同步）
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
        self._incremental_load = False
        self._pending_chunk_append: list = []
        self._append_chunk_timer: QTimer | None = None
        self._append_frame_count = 0

    @staticmethod
    def _can_tail_append(old_items, new_items) -> bool:
        if not old_items or len(new_items) <= len(old_items):
            return False
        for i, old in enumerate(old_items):
            if old[0] != new_items[i][0]:
                return False
        return True

    @staticmethod
    def normalize_item(item):
        """Return the 8-field card tuple used by the virtual card list."""
        values = tuple(item or ())
        defaults = ("", 0, 0, 0, "", "", False, 1)
        if len(values) < 8:
            values = values + defaults[len(values):]
        return values[:8]

    @classmethod
    def normalize_items(cls, items):
        normalized = []
        for item in (items or []):
            normalized_item = cls.normalize_item(item)
            if not str(normalized_item[0] or "").strip():
                continue
            normalized.append(normalized_item)
        return normalized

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
                    *item[8:],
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

    def _resolve_active_mqtt_tab_title(self) -> str | None:
        """当前 MQTT 活动页签标题。"""
        host = self.parent()
        if host is None:
            return None
        main_window = getattr(host, "main_window", None)
        if main_window is None:
            return None
        from utils.tab_helper import get_active_tab_title
        tab_manager = getattr(main_window, "mqtt_tab_manager", None)
        return get_active_tab_title(tab_manager)

    def _schedule_active_tab_reload(self, *, immediate: bool = True) -> None:
        active = self._resolve_active_mqtt_tab_title()
        if not active:
            return
        host = self.parent()
        main_window = getattr(host, "main_window", None) if host is not None else None
        lcm = getattr(main_window, "left_container_manager", None) if main_window else None
        if lcm is not None:
            lcm._displayed_mqtt_tab = None
            lcm.schedule_mqtt_file_load(active, immediate=immediate)

    def load_files(self, tab_title, incremental: bool = False):
        """
        更新文件列表（带资源自适应）

        Args:
            tab_title: 页签标题
            incremental: True 时尝试 tail-append，避免全量重建卡片
        """
        self.tab_title = tab_title
        self._incremental_load = incremental

        if not self.file_handling:
            self.file_handling = FileHandlingAbstract(tab_title)
        else:
            self.file_handling.tab_title = tab_title

        self.current_update_tab = tab_title

        self.cancel_pending_tasks()

        try:
            from utils.resource_manager import global_resource_manager

            safe_thread_count = global_resource_manager.get_safe_thread_count()
            current_max = self.thread_pool.maxThreadCount()
            if current_max != safe_thread_count:
                self.thread_pool.setMaxThreadCount(safe_thread_count)
                global_logger.debug(f"动态调整线程池大小: {current_max} -> {safe_thread_count}")

        except Exception as e:
            global_logger.warning(f"资源管理器集成失败（使用默认配置）: {e}")

        new_request_id = str(uuid.uuid4())
        self._current_request_id = new_request_id

        worker = LoadFilesWorker(tab_title, new_request_id)
        worker.signals.finished.connect(
            lambda file_items, req_id: self.on_load_complete(file_items, tab_title, req_id)
        )
        worker.signals.error_occurred.connect(
            lambda message, req_id: self.on_load_error(message, tab_title, req_id)
        )

        self._pending_workers.append(worker)
        self.thread_pool.start(worker)

    def append_items_chunked(self, new_items) -> None:
        """opt=8：将新设备卡片分帧追加到列表（主线程调用，每帧上限 N）。"""
        normalized = self.normalize_items(new_items)
        if not normalized:
            return

        with QMutexLocker(self._data_mutex):
            existing = {item[0] for item in self.all_items}
            to_add = [item for item in normalized if item[0] not in existing]
            if not to_add:
                return
            # 去重待追加队列
            pending_names = {item[0] for item in self._pending_chunk_append}
            for item in to_add:
                if item[0] not in pending_names:
                    self._pending_chunk_append.append(item)
                    pending_names.add(item[0])

        if self._append_chunk_timer is None:
            self._append_chunk_timer = QTimer(self)
            self._append_chunk_timer.setInterval(16)
            self._append_chunk_timer.timeout.connect(self._flush_append_chunk)
        if not self._append_chunk_timer.isActive():
            self._append_chunk_timer.start()
            # 立即冲一帧，降低首批可见延迟
            self._flush_append_chunk()

    def _flush_append_chunk(self) -> None:
        from utils.runtime_tuning import opt8_ui_append_per_frame

        n = opt8_ui_append_per_frame()
        emit_chunk: list = []
        with QMutexLocker(self._data_mutex):
            if self._pending_chunk_append:
                chunk = self._pending_chunk_append[:n]
                del self._pending_chunk_append[:n]
                existing = {item[0] for item in self.all_items}
                chunk = [item for item in chunk if item[0] not in existing]
                if chunk:
                    self.all_items.extend(chunk)
                    filter_text = getattr(self, "_last_filter_text", "") or ""
                    if filter_text:
                        lowered = filter_text.lower()
                        matched = [
                            item
                            for item in chunk
                            if lowered in str(item[0]).lower()
                            or lowered in str(item[4]).lower()
                            or lowered in str(item[5]).lower()
                        ]
                        if matched:
                            self.items.extend(matched)
                            self._build_file_index_map()
                            emit_chunk = matched
                    else:
                        # items 可能与 all_items 曾共享同一 list；勿再 extend 一次
                        if self.items is not self.all_items:
                            self.items.extend(chunk)
                        self._build_file_index_map()
                        emit_chunk = chunk
            remaining = len(self._pending_chunk_append)

        if emit_chunk:
            self._append_frame_count += 1
            self.items_appended.emit(emit_chunk)
            self.files_updated.emit()

        if remaining <= 0 and self._append_chunk_timer is not None:
            self._append_chunk_timer.stop()
            if self._append_frame_count:
                global_logger.debug(
                    f"opt8_ui_append_frames={self._append_frame_count} tab={self.tab_title}"
                )
                self._append_frame_count = 0

    def on_load_error(self, message, tab_title, request_id):
        """文件加载失败回调"""
        if request_id != self._current_request_id:
            return
        active = self._resolve_active_mqtt_tab_title()
        if active and active != tab_title:
            self._schedule_active_tab_reload(immediate=True)
            return
        if self.current_update_tab != tab_title:
            return
        self._cleanup_completed_workers()
        global_logger.error(f"文件列表加载失败 [{tab_title}]: {message}")
        with QMutexLocker(self._data_mutex):
            self.all_items = []
            self.items = []
            self._file_index_map = {}
        self.data_changed.emit(self.items)
        self.files_updated.emit()
        try:
            from utils.app_tooltip import notify_error
            notify_error(f"加载文件列表失败: {message}")
        except Exception:
            pass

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

        active = self._resolve_active_mqtt_tab_title()
        if active and active != tab_title:
            global_logger.debug(
                f"忽略非活动页签的文件列表: loaded={tab_title}, active={active}"
            )
            self._schedule_active_tab_reload(immediate=True)
            return

        if self.current_update_tab != tab_title:
            return

        self._sync_displayed_tab_title(tab_title)

        self._cleanup_completed_workers()

        incremental_append = None
        with QMutexLocker(self._data_mutex):
            file_items = self.normalize_items(file_items)
            # 非 incremental 请求也优先尾部追加，避免千级设备全量 set_items
            if self._can_tail_append(self.all_items, file_items):
                incremental_append = file_items[len(self.all_items) :]
            self.all_items = file_items
            self.items = list(file_items)
            self._build_file_index_map()
        self._incremental_load = False

        if getattr(self, "_last_filter_text", ""):
            self.filter_items(self._last_filter_text)
        elif incremental_append:
            self.items_appended.emit(incremental_append)
        else:
            self.data_changed.emit(self.items)
        self.files_updated.emit()

    def _sync_displayed_tab_title(self, tab_title: str) -> None:
        host = self.parent()
        main_window = getattr(host, "main_window", None) if host is not None else None
        lcm = getattr(main_window, "left_container_manager", None) if main_window else None
        if lcm is not None:
            lcm._displayed_mqtt_tab = tab_title

    def _cleanup_completed_workers(self):
        """清理已完成的worker对象，防止内存泄漏"""
        try:
            active_workers = []
            for worker in self._pending_workers:
                if worker._is_cancelled:
                    continue
                active_workers.append(worker)
            self._pending_workers = active_workers
        except Exception as e:
            global_logger.debug(f"清理已完成的worker失败: {e}")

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
            self.items = list(self.all_items)
            self._build_file_index_map()
        else:
            filtered_items = []
            for item in self.all_items:
                file_name, _, _, _, dev_key, _, _, *_ = item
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

    def get_file_count(self):
        """获取当前文件数量"""
        return len(self.items)

    def cancel_pending_tasks(self):
        """取消所有待处理的任务"""
        try:
            for worker in self._pending_workers:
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

            self.thread_pool.clear()
            self.thread_pool.waitForDone(2000)

            self.clear()

            self._data_mutex = None

            global_logger.info("DataManager资源清理完成")
        except Exception as e:
            global_logger.error(f"DataManager资源清理失败: {e}")
