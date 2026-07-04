from PyQt6.QtCore import QObject, QTimer, pyqtSlot, QMutex, QMutexLocker
from collections import defaultdict
from utils.file_info_cache import global_file_info_cache
from utils.file_handler import global_file_handler
from utils.logger import global_logger
import os
import time


class CardLabelSyncManager(QObject):
    """卡片标签同步管理器（防抖 + 批量合并 + 校准 + 线程安全）

    特性：
    1. 防抖机制：短时间内多次变更只触发一次UI更新
    2. 批量合并：同一文件的多个delta累加后一次性应用
    3. 性能优先：使用QTimer延迟执行，不阻塞主线程
    4. 队列保护：限制最大待处理文件数，防止内存无限增长
    5. 全量校准：定期或按需校准标签数据一致性
    6. 线程安全：使用QMutex保护共享数据访问
    """

    MAX_PENDING_FILES = 100

    def __init__(self, parent=None, debounce_ms=150):
        super().__init__(parent)
        self.debounce_ms = debounce_ms

        self._mutex = QMutex()
        self._pending_changes = defaultdict(lambda: {'point': (0, 0, 0), 'event': (0, 0, 0), 'service': (0, 0, 0)})

        self._debounce_timer = QTimer(self)
        self._debounce_timer.setSingleShot(True)
        self._debounce_timer.timeout.connect(self._flush_pending_changes)

        self._update_callback = None
        self._tab_title = None
        self._items = None
        self._item_widgets = None
        self._build_path_func = None

    def set_update_callback(self, callback):
        """设置UI更新回调函数"""
        self._update_callback = callback

    def set_context(self, tab_title, items, item_widgets, build_path_func):
        """设置上下文信息（用于校准功能）"""
        self._tab_title = tab_title
        self._items = items
        self._item_widgets = item_widgets
        self._build_path_func = build_path_func

    @pyqtSlot(str, str, int, int, int)
    def on_stats_changed(self, file_path, data_type, delta_points, delta_events, delta_services):
        """接收变更通知（槽函数）- 线程安全版本"""
        try:
            with QMutexLocker(self._mutex):
                if len(self._pending_changes) >= self.MAX_PENDING_FILES:
                    global_logger.warning(
                        f"卡片标签同步队列已满({self.MAX_PENDING_FILES}个文件)，强制刷新"
                    )
                    self.force_flush()

                current = self._pending_changes[file_path][data_type]
                new_delta = (
                    current[0] + delta_points,
                    current[1] + delta_events,
                    current[2] + delta_services
                )
                self._pending_changes[file_path][data_type] = new_delta

            if not self._debounce_timer.isActive():
                self._debounce_timer.start(self.debounce_ms)
            else:
                self._debounce_timer.start(self.debounce_ms)

        except Exception as e:
            global_logger.error(f"处理卡片标签变更失败: {e}")

    def _flush_pending_changes(self):
        """刷新所有待处理的变更（防抖定时器回调）- 线程安全版本"""
        changes_snapshot = None
        with QMutexLocker(self._mutex):
            if not self._pending_changes or not self._update_callback:
                return

            changes_snapshot = dict(self._pending_changes)
            self._pending_changes.clear()

        if not changes_snapshot:
            return

        try:
            for file_path, deltas in changes_snapshot.items():
                total_delta = (
                    deltas['point'][0] + deltas['event'][0] + deltas['service'][0],
                    deltas['point'][1] + deltas['event'][1] + deltas['service'][1],
                    deltas['point'][2] + deltas['event'][2] + deltas['service'][2]
                )

                if any(total_delta):
                    self._update_callback(file_path, total_delta[0], total_delta[1], total_delta[2])

        except Exception as e:
            global_logger.error(f"刷新卡片标签变更失败: {e}")

    def force_flush(self):
        """强制刷新（用于紧急情况，如窗口关闭前）"""
        if self._debounce_timer.isActive():
            self._debounce_timer.stop()
        self._flush_pending_changes()

    def sync_cache(self, file_path, points_count, events_count, services_count):
        """同步更新文件信息缓存

        确保 global_file_info_cache 与实际数据保持一致
        """
        try:
            if not self._tab_title:
                return

            cached_info = global_file_info_cache.get_file_info(self._tab_title, file_path)
            if cached_info:
                dev_key = cached_info[3] if len(cached_info) > 3 else ""
                dev_sn = cached_info[4] if len(cached_info) > 4 else ""
                is_disabled = cached_info[5] if len(cached_info) > 5 else False
                opt = cached_info[6] if len(cached_info) > 6 else 1

                global_file_info_cache.set_file_info(
                    self._tab_title,
                    file_path,
                    (points_count, events_count, services_count, dev_key, dev_sn, is_disabled, opt)
                )

        except Exception as e:
            global_logger.debug(f"同步文件信息缓存失败: {e}")

    def fetch_actual_counts(self, file_path):
        """从数据库读取文件的实际数据数量

        Args:
            file_path: 文件完整路径

        Returns:
            tuple: (points_count, events_count, services_count)
        """
        try:
            from utils.tab_device_listing import device_path_exists
            if not file_path or not device_path_exists(file_path):
                return 0, 0, 0

            points_count, events_count, services_count, _, _, _ = \
                global_file_handler.get_file_info(file_path)

            return points_count, events_count, services_count

        except Exception as e:
            global_logger.warning(f"获取文件实际数据量失败: {file_path}, 错误: {e}")
            return 0, 0, 0

    def recalibrate(self, file_path=None, data_mutex=None):
        """全量校准卡片标签（定期或按需调用）

        用于修正因增量丢失或累积误差导致的标签数量不一致问题。

        Args:
            file_path: 校准指定文件的完整路径，None 则校准所有已加载的文件
            data_mutex: 数据互斥锁（可选）

        Returns:
            int: 校准的文件数量（0 表示无需校准）
        """
        if data_mutex:
            with QMutexLocker(data_mutex):
                return self._do_recalibrate(file_path)
        else:
            return self._do_recalibrate(file_path)

    def _do_recalibrate(self, file_path=None):
        try:
            if not self._items or not self._build_path_func or not self._tab_title:
                return 0

            calibrated_count = 0

            if file_path:
                target_file_name = os.path.basename(file_path)
                items_to_check = [
                    (idx, item) for idx, item in enumerate(self._items)
                    if item[0] == target_file_name
                ]
            else:
                items_to_check = [(idx, item) for idx, item in enumerate(self._items)]

            for index, item in items_to_check:
                full_path = self._build_path_func(item[0])

                current_p, current_e, current_s = item[1], item[2], item[3]

                # ✅ 快速路径：如果标签为0且最近未变更，跳过校准（假设新建文件）
                if current_p == 0 and current_e == 0 and current_s == 0:
                    try:
                        cached_mtime = global_file_info_cache._mtime_cache.get(full_path)
                        if cached_mtime and (time.time() - cached_mtime[1]) < 300:  # 5分钟内新建
                            continue  # 跳过大概率无数据的文件
                    except Exception:
                        pass

                actual_points, actual_events, actual_services = \
                    self.fetch_actual_counts(full_path)

                has_deviation = (
                    current_p != actual_points or
                    current_e != actual_events or
                    current_s != actual_services
                )

                if has_deviation:
                    self._items[index] = (
                        item[0],
                        actual_points,
                        actual_events,
                        actual_services,
                        item[4],
                        item[5],
                        item[6],
                        item[7],
                        *item[8:],
                    )

                    if self._item_widgets and index in self._item_widgets:
                        file_card = self._item_widgets[index]
                        if hasattr(file_card, 'set_tag'):
                            file_card.set_tag(actual_points, actual_events, actual_services)

                    self.sync_cache(
                        full_path, actual_points, actual_events, actual_services
                    )

                    calibrated_count += 1

                    global_logger.info(
                        f"[标签校准] {item[0]}: "
                        f"测点{current_p}→{actual_points}, "
                        f"事件{current_e}→{actual_events}, "
                        f"服务{current_s}→{actual_services}"
                    )

            if calibrated_count > 0:
                global_logger.info(f"[标签校准] 完成，共校准 {calibrated_count} 个文件")

            return calibrated_count

        except Exception as e:
            global_logger.error(f"校准卡片标签失败: {e}")
            return 0

    def on_data_imported(self, file_path=None):
        """数据导入完成后调用的刷新方法（由外部调用）

        用于在批量导入数据后触发卡片标签的全量校准，
        确保导入的数据量变化能及时反映在卡片标签上。

        Args:
            file_path: 导入的文件完整路径，None 则校准所有已加载文件
        """
        try:
            from PyQt6.QtCore import QTimer

            QTimer.singleShot(300, lambda: self.recalibrate(file_path))

            if file_path:
                global_logger.debug(
                    f"[导入刷新] 已安排校准任务: {os.path.basename(file_path)}"
                )
            else:
                global_logger.debug("[导入刷新] 已安排全量校准任务")

        except Exception as e:
            global_logger.error(f"安排导入后刷新任务失败: {e}")

    def cleanup(self):
        """清理资源"""
        try:
            if self._debounce_timer.isActive():
                self._debounce_timer.stop()
            self._pending_changes.clear()
            self._update_callback = None
            self._tab_title = None
            self._items = None
            self._item_widgets = None
            self._build_path_func = None
        except Exception:
            pass
