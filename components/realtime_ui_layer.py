"""实时更新 UI 层：批处理、重试、性能监控、单元格渲染。"""

from __future__ import annotations

import time
from collections import deque

from PyQt6.QtCore import QObject, QTimer, Qt
from PyQt6.QtGui import QColor

from utils.logger import debug_log, global_logger
from utils.qt_main_thread import run_on_main_thread
from utils.runtime_tuning import realtime_batch_threshold_large

BATCH_THRESHOLD_SMALL = 5
BATCH_THRESHOLD_LARGE = 50


def _normal_text_color() -> QColor:
    from utils.theme_palette import is_app_dark

    return QColor(232, 232, 232) if is_app_dark() else QColor(38, 38, 38)


def _hyperlink_text_color() -> QColor:
    from utils.theme_palette import is_app_dark

    return QColor(13, 148, 136) if is_app_dark() else QColor(0, 90, 158)


def _publish_time_text_color() -> QColor:
    from utils.theme_palette import is_app_dark

    return QColor(199, 199, 199) if is_app_dark() else QColor(82, 82, 82)


class UpdateBatcher:
    """高频变更合并器（50ms 窗口）。"""

    def __init__(self, merge_window_ms=50, parent: QObject | None = None):
        self.pending_updates = {}
        self.merge_window = merge_window_ms / 1000
        self._timer = None
        self._timer_parent = parent
        self.updater_ref = None

    def _get_timer(self):
        if self._timer is None:
            self._timer = QTimer(self._timer_parent)
            self._timer.setSingleShot(True)
            self._timer.timeout.connect(self._flush_updates)
        return self._timer

    def set_updater(self, updater):
        self.updater_ref = updater

    def _stop_timer_only(self):
        if self._timer is not None:
            try:
                self._timer.stop()
            except Exception:
                pass

    def pause(self) -> None:
        """页面停用时暂停合并定时器并丢弃待合并项。"""
        self._stop_timer_only()
        self.pending_updates.clear()

    def resume(self) -> None:
        """页面激活时恢复（下次 add_update 会重新启动定时器）。"""
        pass

    def add_update(self, key, data):
        self.pending_updates[key] = data

        def _arm_timer() -> None:
            updater = self.updater_ref
            if updater is not None and getattr(updater, '_cleaned', False):
                self.pending_updates.clear()
                return
            timer = self._get_timer()
            if timer.isActive():
                return
            try:
                from utils.system_metrics import global_system_metrics

                interval_ms = global_system_metrics.ui_merge_window_ms(
                    int(self.merge_window * 1000)
                )
            except Exception:
                interval_ms = int(self.merge_window * 1000)
            timer.start(max(1, interval_ms))

        run_on_main_thread(_arm_timer)

    def _flush_updates(self):
        if not self.pending_updates or not self.updater_ref:
            return

        updater = self.updater_ref
        if not updater._is_table_valid():
            self.pending_updates.clear()
            self._stop_timer_only()
            return

        snapshot = dict(self.pending_updates)
        self.pending_updates.clear()

        try:
            table = updater.table
            if table is None:
                return
            updates_enabled = table.updatesEnabled()
            should_batch_disable = len(snapshot) > realtime_batch_threshold_large()

            if should_batch_disable:
                table.setUpdatesEnabled(False)

            try:
                for key, data in snapshot.items():
                    try:
                        updater._execute_single_update(key, data)
                    except Exception as e:
                        global_logger.warning(f"批量更新执行失败: key={key}, 错误: {e}")
            finally:
                if should_batch_disable and updates_enabled:
                    try:
                        table.setUpdatesEnabled(True)
                    except RuntimeError:
                        pass

        except RuntimeError as e:
            err = str(e)
            if 'has been deleted' in err or 'C/C++ object' in err:
                self.pending_updates.clear()
                self._stop_timer_only()
                try:
                    updater._is_table_valid()
                except Exception:
                    pass
                return
            raise

    def cleanup(self):
        if self._timer is not None:
            try:
                self._timer.timeout.disconnect(self._flush_updates)
            except TypeError:
                pass
            try:
                self._timer.stop()
            except Exception:
                pass
        self.pending_updates.clear()
        self.updater_ref = None


class RetryHandler:
    IRRECOVERABLE_ERRORS = ['has been deleted', 'C/C++ object']

    def __init__(self, max_retries=3, base_delay=100):
        self.max_retries = max_retries
        self.base_delay = base_delay
        self.failed_updates = {}

    def should_retry(self, key, error):
        error_str = str(error)
        for keyword in self.IRRECOVERABLE_ERRORS:
            if keyword in error_str:
                if key in self.failed_updates:
                    del self.failed_updates[key]
                return False

        if key not in self.failed_updates:
            self.failed_updates[key] = {'attempts': 0, 'last_error': error}
        info = self.failed_updates[key]
        info['attempts'] += 1
        info['last_error'] = error_str
        return info['attempts'] < self.max_retries

    def get_delay(self, key):
        attempts = self.failed_updates.get(key, {}).get('attempts', 0)
        return self.base_delay * (2 ** attempts)

    def clear_success(self, key):
        self.failed_updates.pop(key, None)

    def cleanup(self):
        self.failed_updates.clear()


class PerformanceMonitor:
    def __init__(self, max_latency=500):
        self.max_latency = max_latency
        self._total_updates = 0
        self._total_latency = 0
        self._max_latency_seen = 0
        self._max_recent = 20
        self._recent_latencies = deque(maxlen=self._max_recent)
        self._last_warning_time = 0
        self._warning_interval = 5
        self._batch_stats = {
            'total_points_received': 0,
            'total_batch_notifications': 0,
            'total_single_notifications': 0,
            'max_batch_size_seen': 0,
            'last_batch_size': 0,
        }

    def record_update(self, start_time, _row_count):
        latency = (time.time() - start_time) * 1000
        self._total_updates += 1
        self._total_latency += latency
        if latency > self._max_latency_seen:
            self._max_latency_seen = latency
        self._recent_latencies.append(latency)
        if latency > self.max_latency:
            now = time.time()
            if now - self._last_warning_time >= self._warning_interval:
                self._last_warning_time = now
                global_logger.warning(f"更新延迟超标: {latency:.2f}ms > {self.max_latency}ms")

    def record_batch_notification(self, points_count):
        self._batch_stats['total_points_received'] += points_count
        self._batch_stats['total_batch_notifications'] += 1
        self._batch_stats['last_batch_size'] = points_count
        if points_count > self._batch_stats['max_batch_size_seen']:
            self._batch_stats['max_batch_size_seen'] = points_count

    def record_single_notification(self):
        self._batch_stats['total_single_notifications'] += 1

    def cleanup(self):
        self._recent_latencies.clear()
        self._total_updates = 0
        self._total_latency = 0
        self._max_latency_seen = 0
        self._batch_stats = {
            'total_points_received': 0,
            'total_batch_notifications': 0,
            'total_single_notifications': 0,
            'max_batch_size_seen': 0,
            'last_batch_size': 0,
        }


class RealtimeUILayer:
    """UI 层：批处理调度、重试、性能统计、列更新。"""

    def __init__(self, host):
        from utils.runtime_tuning import realtime_merge_window_ms

        self.host = host
        self.batcher = UpdateBatcher(
            merge_window_ms=realtime_merge_window_ms(),
            parent=host,
        )
        self.batcher.set_updater(host)
        self.retry = RetryHandler(max_retries=3, base_delay=100)
        self.perf = PerformanceMonitor(max_latency=500)
        self._cached_column_mapping = None
        self._cached_table_type = None

    def schedule_update(self, key: str, row: int, data: dict) -> None:
        self.batcher.add_update(key, {'row': row, 'data': data})

    def pause_batcher(self) -> None:
        self.batcher.pause()

    def resume_batcher(self) -> None:
        self.batcher.resume()

    def execute_single_update(self, key, update_info):
        host = self.host
        try:
            if not host._is_table_valid():
                debug_log(f"[RealtimeUpdater] 执行更新前发现表格已失效: key={key}")
                return

            row = update_info['row']
            data = update_info['data']
            start_time = time.time()

            self.update_all_columns(row, key, data)

            self.perf.record_update(start_time, 1)
            self.retry.clear_success(key)

            if update_info.get('sync_data_source', False) and host._data is not None:
                try:
                    host._data.sync_row(row, key, data)
                except Exception as sync_err:
                    global_logger.warning(
                        f"[RealtimeUpdater] 回填后同步 points_data 失败: "
                        f"key={key}, 错误={sync_err}"
                    )

        except Exception as e:
            error_str = str(e)
            debug_log(
                f"[数据变更监控] [UI_UPDATE] key={key}, 状态=失败, 错误={error_str}"
            )

            if "has been deleted" in error_str or "C/C++ object" in error_str:
                global_logger.error(
                    f"❌ [RealtimeUpdater] 表格对象已销毁，放弃更新: key={key}"
                )
                self.retry.failed_updates.pop(key, None)
                return

            if self.retry.should_retry(key, e):
                delay = self.retry.get_delay(key)
                global_logger.warning(
                    f"更新失败，将在{delay}ms后重试: key={key}, "
                    f"第{self.retry.failed_updates[key]['attempts']}次"
                )

                def _retry() -> None:
                    QTimer.singleShot(
                        delay,
                        lambda: host._execute_single_update(key, update_info),
                    )

                run_on_main_thread(_retry)
            else:
                global_logger.error(f"更新最终失败（已达最大重试次数）: key={key}, 错误: {e}")

    def get_column_mapping(self, table):
        if table is None:
            return {'_name': 2, 'key': 3, 'val': 4, 'publish_val': 5, 'ts': 6, 'sync': 7}

        is_event_data = getattr(table, 'is_event_data', False)
        is_service_data = getattr(table, 'is_service_data', False)
        table_type = 'event' if is_event_data else 'service' if is_service_data else 'normal'

        if self._cached_table_type == table_type and self._cached_column_mapping:
            return self._cached_column_mapping

        if is_event_data:
            mapping = {
                '_name': 2, 'type': 3, 'code': 4,
                'publish_val': 7, 'ts': 8,
            }
        elif is_service_data:
            mapping = {
                'ServiceName': 2, '_name': 2, 'identifier': 3, 'key': 4,
                'input_val': 5, 'input_ts': 6, 'val': 7,
                'output_val': 8, 'output_ts': 9,
                'publish_val': 10, 'ts': 11,
            }
        else:
            mapping = {
                '_name': 2, 'key': 3, 'val': 4,
                'publish_val': 5, 'ts': 6, 'sync': 7,
            }

        self._cached_column_mapping = mapping
        self._cached_table_type = table_type
        return mapping

    def invalidate_column_mapping_cache(self) -> None:
        self._cached_column_mapping = None
        self._cached_table_type = None

    def update_all_columns(self, row, key, latest_data):
        host = self.host
        if getattr(host, '_cleaned', False) or host.table is None:
            return

        cached_type = self._cached_table_type
        column_mapping = self.get_column_mapping(host.table)
        pending_updates = {}

        is_event_data = cached_type == 'event' if cached_type is not None else False
        is_service_data = cached_type == 'service' if cached_type is not None else False
        model = getattr(host.table, 'points_model', None)
        data = host._data

        for field, col_idx in column_mapping.items():
            if col_idx is None or field not in latest_data:
                continue
            if field in ("publish_val", "ts"):
                continue

            if field == 'val':
                unit = latest_data.get('unit', '')
                new_value = data.format_value(
                    latest_data[field],
                    unit=unit,
                    is_event=is_event_data,
                    is_service=is_service_data,
                )
            else:
                new_value = str(latest_data[field]) if latest_data[field] is not None else ''

            if model is not None:
                current_value = model.get_field_display_text(row, field)
            else:
                item = host.table.item(row, col_idx)
                current_value = item.text() if item else ''

            if new_value != current_value:
                pending_updates[field] = new_value

        if not pending_updates:
            return

        should_batch_disable = len(pending_updates) > 3
        if should_batch_disable:
            host.table.setUpdatesEnabled(False)
        try:
            if model is not None:
                model.apply_realtime_updates(row, pending_updates)
            else:
                for field, new_value in pending_updates.items():
                    col_idx = column_mapping.get(field)
                    if col_idx is not None:
                        self._update_single_cell(host.table, row, col_idx, field, new_value)
        finally:
            if should_batch_disable:
                host.table.setUpdatesEnabled(True)

        data.cache.update_data_cache(key, latest_data)

    def _update_single_cell(self, table, row, col_idx, field, new_value):
        try:
            model = getattr(table, 'points_model', None)
            if model is None:
                return
            model.apply_realtime_updates(row, {field: new_value})
        except Exception as e:
            global_logger.warning(f"更新单元格失败: row={row}, col={col_idx}, 错误: {e}")

    @staticmethod
    def apply_dimmed_logic(latest_val_item, time_item):
        try:
            if latest_val_item is not None:
                is_hyperlink = False
                try:
                    is_hyperlink = latest_val_item.data(Qt.ItemDataRole.UserRole) == "hyperlink"
                except Exception:
                    pass
                latest_val_item.setForeground(
                    _hyperlink_text_color() if is_hyperlink else _normal_text_color()
                )
            if time_item is not None:
                time_item.setForeground(_publish_time_text_color())
        except Exception:
            pass

    def cleanup(self):
        for attr in ('batcher', 'retry', 'perf'):
            obj = getattr(self, attr, None)
            if obj is not None:
                obj.cleanup()
            setattr(self, attr, None)
        self.invalidate_column_mapping_cache()
        self.host = None
