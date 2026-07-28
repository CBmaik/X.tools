"""实时更新编排器：事件驱动 + 数据层/ UI 层双门面。"""

from __future__ import annotations

import os
import time

from PyQt6.QtCore import QObject, Qt, QThreadPool, QTimer

from components.common.data_formatter import DataFormatter
from components.realtime_data_layer import RealtimeDataLayer
from components.realtime_ui_layer import (
    BATCH_THRESHOLD_LARGE,
    BATCH_THRESHOLD_SMALL,
    RealtimeUILayer,
)
from utils.data_change_notifier import global_data_change_notifier
from utils.logger import debug_log, global_logger

# 向后兼容：外部模块可继续从此处读取批量阈值
__all__ = [
    'RealtimeUpdater',
    'BATCH_THRESHOLD_SMALL',
    'BATCH_THRESHOLD_LARGE',
]


class RealtimeUpdater(QObject):
    """事件驱动实时更新：数据层 (_data) + UI 层 (_ui)。"""

    def __init__(self, table, config=None):
        super().__init__()
        self.table = table
        self.config = config or {}
        self.data_formatter = DataFormatter()

        self.thread_pool = QThreadPool.globalInstance()
        self.is_running = False
        self._event_mode_enabled = False
        self._signal_connected = False

        self._data = RealtimeDataLayer(table, self.data_formatter)
        self._ui = RealtimeUILayer(self)

        self._cached_file_path = None
        self._cached_norm_path = None
        self._cleaned = False
        self._destroy_detected = False
        self._cleanup_scheduled = False
        self._data_change_notifier = global_data_change_notifier
        self._is_active = True

    # ---------- 向后兼容属性 ----------

    @property
    def key_index_manager(self):
        return self._data.index if self._data else None

    @property
    def dirty_row_cache(self):
        return self._data.dirty_rows if self._data else None

    @property
    def dirty_row_manager(self):
        return self.dirty_row_cache

    @property
    def data_merge_manager(self):
        return self._data.merge if self._data else None

    @property
    def data_sync_manager(self):
        return self._data.sync if self._data else None

    @property
    def cache_mgr(self):
        return self._data.cache if self._data else None

    @property
    def batcher(self):
        return self._ui.batcher if self._ui else None

    @property
    def retry_handler(self):
        return self._ui.retry if self._ui else None

    @property
    def perf_monitor(self):
        return self._ui.perf if self._ui else None

    # ---------- 生命周期 ----------

    def start_event_driven_update(self):
        if self.is_running:
            file_name = getattr(self.table, 'file_name', 'unknown')
            global_logger.warning(
                f"⚠️ [RealtimeUpdater] 检测到重复启动（已忽略） - "
                f"表格: {file_name}, is_running={self.is_running}, "
                f"event_mode={self._event_mode_enabled}"
            )
            return

        try:
            from PyQt6.QtCore import QElapsedTimer
            from utils.table_perf import is_table_perf_enabled, log_elapsed

            t_bi = QElapsedTimer()
            if is_table_perf_enabled():
                t_bi.start()
            self._data.build_index()
            if is_table_perf_enabled():
                log_elapsed(
                    t_bi,
                    "RealtimeUpdater.build_index",
                    file_name=getattr(self.table, "file_name", ""),
                )

            if self._is_active:
                self._register_signal_connections()
            self.is_running = True
            self._event_mode_enabled = True

            debug_log(
                f"实时更新已启动（事件驱动模式） - "
                f"表格: {getattr(self.table, 'file_name', 'unknown')}, "
                f"测点数: {self._data.index_size()}"
            )
        except Exception as e:
            global_logger.error(f"启动事件驱动更新失败: {e}")
            global_logger.warning("事件驱动模式不可用，实时更新已禁用（轮询模式已移除）")

    def set_active(self, active):
        if active == self._is_active:
            if active and self.is_running and not self._signal_connected:
                self._register_signal_connections()
                QTimer.singleShot(50, self._delayed_backfill_on_activate)
            return

        self._is_active = active
        if active:
            if self.is_running and not self._signal_connected:
                self._register_signal_connections()
            if self._ui is not None:
                self._ui.resume_batcher()
            debug_log("[RealtimeUpdater] 页面已激活，恢复信号监听与 UI 更新")
            QTimer.singleShot(50, self._delayed_backfill_on_activate)
        else:
            self._disconnect_signal_connections()
            if self._ui is not None:
                self._ui.pause_batcher()
            debug_log("⏸️ [RealtimeUpdater] 页面已停用，已断开数据变更信号监听")

    def is_active(self):
        return self._is_active

    def stop_real_time_update(self):
        self._disconnect_signal_connections()
        self.is_running = False
        self._event_mode_enabled = False

    def _disconnect_signal_connections(self):
        if not self._signal_connected:
            return
        try:
            try:
                global_data_change_notifier.data_changed.disconnect(self._on_data_changed)
            except TypeError:
                pass
            try:
                global_data_change_notifier.batch_data_changed.disconnect(self._on_batch_changed)
            except TypeError:
                pass
        except ImportError:
            pass
        finally:
            self._signal_connected = False

    def _register_signal_connections(self):
        if self._signal_connected:
            return
        try:
            global_data_change_notifier.data_changed.connect(
                self._on_data_changed,
                Qt.ConnectionType.QueuedConnection,
            )
            global_data_change_notifier.batch_data_changed.connect(
                self._on_batch_changed,
                Qt.ConnectionType.QueuedConnection,
            )
            self._signal_connected = True
            debug_log("数据变更信号监听已注册")
        except ImportError as e:
            global_logger.warning(f"无法连接数据变更通知模块: {e}")
        except Exception as e:
            global_logger.error(f"注册信号监听失败: {e}")

    # ---------- 数据变更 ----------

    def _update_path_cache(self):
        table_file_path = getattr(self.table, 'file_path', None)
        if not table_file_path:
            self._cached_file_path = None
            self._cached_norm_path = None
            return
        norm = os.path.normpath(table_file_path).lower()
        if self._cached_norm_path != norm:
            self._cached_file_path = table_file_path
            self._cached_norm_path = norm

    def _is_file_path_matched(self, file_path):
        self._update_path_cache()
        if not self._cached_norm_path or not file_path:
            return False
        return os.path.normpath(file_path).lower() == self._cached_norm_path

    def _on_data_changed(self, file_path, key, changed_data):
        try:
            if not self._is_active or not self._signal_connected:
                return
            self._ui.perf.record_single_notification()
            if not self._is_table_valid() or not self._is_file_path_matched(file_path):
                return
            self._process_single_key_update(key, changed_data)
        except Exception as e:
            global_logger.error(f"处理数据变更事件失败: key={key}, 错误: {e}")

    def _process_single_key_update(self, key, data):
        data = data or {}
        publish_only = set(data.keys()) <= {"publish_val", "ts"} and bool(data)
        unified_data = self._data.ingest(key, data)
        if unified_data is None:
            return False, 'skipped'

        ui_data = {
            k: v for k, v in (unified_data or {}).items()
            if k not in ("publish_val", "ts")
        }
        if publish_only or not ui_data:
            return True, 'publish_delegated'

        if not self._is_active:
            self._data.mark_dirty(key, unified_data)
            return True, 'dirty_mark'

        if self.table.visible_region_mgr:
            if not self.table.visible_region_mgr.is_key_visible(key):
                self._data.mark_dirty(key, unified_data)
                return True, 'dirty_mark'

        row = self._data.find_row(key)
        if row == -1:
            self._data.mark_dirty(key, unified_data)
            debug_log(f"批量更新: 行号暂不可用,已标记脏行: {key}")
            return True, 'dirty_mark_fallback'

        self._ui.schedule_update(key, row, ui_data)
        return True, 'ui_update'

    def _on_batch_changed(self, file_path, keys):
        if not self._is_active or not self._signal_connected:
            return
        if not self._is_table_valid() or not self._is_file_path_matched(file_path) or not keys:
            return

        try:
            self._ui.perf.record_batch_notification(len(keys))
            batch_data = self._data_change_notifier.get_last_batch_data(file_path)
            update_count = 0
            skipped_invisible = 0

            for key in keys:
                if not key:
                    continue
                data = batch_data.get(key) if batch_data else {}
                success, action = self._process_single_key_update(key, data)
                if success and action == 'ui_update':
                    update_count += 1
                elif success and action == 'dirty_mark':
                    skipped_invisible += 1

            if update_count > 10 or skipped_invisible > 0:
                debug_log(
                    f"[RealtimeUpdater] 批量处理完成: "
                    f"UI更新={update_count}个, 脏行延迟={skipped_invisible}个, "
                    f"总接收={len(keys)}个"
                )
        except ImportError:
            for key in keys:
                if key:
                    self._data.sync.sync_points_data_silent(key, {})
        except Exception as e:
            global_logger.error(f"批量数据处理失败: {e}", exc_info=True)

    # ---------- 滚动回填 ----------

    def on_scroll_event(self, visible_keys, skip_debounce=False):
        if not skip_debounce:
            current_time = time.time()
            last_scroll_time = getattr(self, '_last_scroll_backfill_time', 0)
            if (current_time - last_scroll_time) * 1000 < 16:
                return {'visible_backfilled': 0, 'elapsed_ms': 0}
            self._last_scroll_backfill_time = current_time

        if self._cleaned or self._data is None or not self._is_table_valid():
            return {'visible_backfilled': 0, 'elapsed_ms': 0}

        dirty = self._data.dirty_rows
        if not dirty.has_dirty_rows() or not visible_keys:
            return {'visible_backfilled': 0, 'elapsed_ms': 0}

        start_time = time.perf_counter()
        visible_dirty = dirty.get_visible_dirty_keys(visible_keys)
        if not visible_dirty:
            return {'visible_backfilled': 0, 'elapsed_ms': 0}

        from utils.runtime_tuning import realtime_batch_threshold_small

        success_count = 0
        failed_keys = []
        threshold = realtime_batch_threshold_small()
        if len(visible_dirty) >= threshold:
            self.table.setUpdatesEnabled(False)

        try:
            batch_data = dirty.get_and_unmark_dirty_batch(visible_dirty)
            for key, cached_data in batch_data.items():
                try:
                    row = self._data.find_row(key)
                    if row == -1:
                        dirty.mark_dirty(key, cached_data)
                        failed_keys.append(key)
                        continue
                    if not (0 <= row < self.table.rowCount()):
                        dirty.mark_dirty(key, cached_data)
                        failed_keys.append(key)
                        continue
                    self._execute_single_update(key, {
                        'row': row,
                        'data': cached_data,
                        'sync_data_source': True,
                    })
                    success_count += 1
                except Exception as e:
                    dirty.mark_dirty(key, cached_data)
                    failed_keys.append(key)
                    debug_log(f"[RealtimeUpdater] 回填失败,已重标记脏行: key={key}, 错误={e}")
        finally:
            if len(visible_dirty) >= threshold:
                self.table.setUpdatesEnabled(True)

        elapsed_ms = (time.perf_counter() - start_time) * 1000
        if success_count > 0 or failed_keys:
            debug_log(
                f"[RealtimeUpdater] 回填完成: "
                f"成功={success_count}, 失败={len(failed_keys)}, "
                f"总计={len(visible_dirty)}, 耗时={elapsed_ms:.2f}ms"
            )
        return {'visible_backfilled': success_count, 'elapsed_ms': elapsed_ms}

    def _delayed_backfill_on_activate(self):
        if self._cleaned or self._data is None or not self._is_table_valid():
            return
        if not self._is_active:
            return
        try:
            self._catch_up_after_sleep()
            if self._data.dirty_rows.has_dirty_rows():
                self.backfill_all_dirty_rows()
                debug_log("[RealtimeUpdater] 页面激活后延迟回填完成")
        except Exception as e:
            global_logger.warning(f"[RealtimeUpdater] 延迟回填失败: {e}")

    def _catch_up_after_sleep(self):
        """信号断开期间错过的变更：重建索引并回放最近一批发布通知。"""
        if self._data is None:
            return
        self._data.rebuild_index()
        self._update_path_cache()
        file_path = self._cached_file_path
        if not file_path:
            return
        try:
            from utils.publish_scope import PublishScope

            scope = PublishScope.from_table(self.table)
            dtype = scope.data_type if scope is not None else "point"
            batch = self._data_change_notifier.get_last_publish_batch(
                file_path, data_type=dtype
            )
        except Exception:
            batch = {}
            dtype = "point"
        if batch and getattr(self.table, "publish_display_bridge", None) is not None:
            try:
                self.table.publish_display_bridge._on_publish_batch(
                    file_path, batch, dtype
                )
            except Exception:
                pass

    def backfill_all_dirty_rows(self):
        self._safe_backfill('backfill_all_dirty_rows', skip_debounce=True)

    def force_backfill_now(self):
        result = self._safe_backfill('force_backfill_now', skip_debounce=True)
        return result.get('visible_backfilled', 0) if result else 0

    def _safe_backfill(self, caller_name, skip_debounce=False):
        if self._data is None or not self._data.dirty_rows.has_dirty_rows():
            return None
        try:
            if not self.table.visible_region_mgr:
                return None
            visible_keys = self.table.visible_region_mgr.get_current_visible_keys()
            if not visible_keys:
                return None
            return self.on_scroll_event(visible_keys, skip_debounce=skip_debounce)
        except Exception as e:
            global_logger.error(f"❌ [RealtimeUpdater] {caller_name}失败: {e}", exc_info=True)
            return None

    # ---------- UI 更新（委托 UI 层）----------

    def _execute_single_update(self, key, update_info):
        if self._ui is not None:
            self._ui.execute_single_update(key, update_info)

    def apply_dimmed_logic(self, row, latest_val_item, time_item, latest_data):
        RealtimeUILayer.apply_dimmed_logic(latest_val_item, time_item)

    def invalidate_format_cache(self):
        if self._data is not None:
            self._data.invalidate_format_cache()

    def invalidate_column_mapping_cache(self):
        if self._data is not None:
            self._data.invalidate_column_mapping_cache()
        if self._ui is not None:
            self._ui.invalidate_column_mapping_cache()

    def rebuild_index(self):
        if self._data is not None:
            self._data.rebuild_index()

    # ---------- 表格有效性 ----------

    def _is_table_valid(self):
        if self._cleaned or self.table is None:
            return False
        try:
            _ = self.table.isEnabled()
            return True
        except RuntimeError as e:
            error_str = str(e)
            if "has been deleted" in error_str or "C/C++ object" in error_str:
                if self.table is not None:
                    destroyed_table = self.table
                    self.table = None
                    if not self._destroy_detected:
                        self._destroy_detected = True
                        file_name = getattr(destroyed_table, 'file_name', '未知')
                        debug_log(
                            f"[RealtimeUpdater] 检测到表格已销毁（自动清理模式），"
                            f"文件={file_name}"
                        )
                    if not self._cleanup_scheduled:
                        self._cleanup_scheduled = True
                        from utils.qt_main_thread import run_on_main_thread
                        run_on_main_thread(self._safe_cleanup)
                return False
            raise

    def _safe_cleanup(self):
        try:
            self.cleanup()
        except Exception as e:
            global_logger.error(f"❌ [RealtimeUpdater] 自动清理失败: {e}")
        finally:
            self._cleanup_scheduled = False

    def cleanup(self):
        if self._cleaned:
            debug_log("[RealtimeUpdater] 已清理，跳过重复调用")
            return

        self._cleanup_timestamp = time.time()
        file_name = getattr(self.table, 'file_name', 'unknown') if self.table else 'table_is_None'

        try:
            debug_log(
                f"🧹 [RealtimeUpdater] 开始清理资源 - "
                f"file={file_name}, was_running={self.is_running}, "
                f"event_mode={self._event_mode_enabled}"
            )

            if self.is_running:
                self.stop_real_time_update()

            if self._ui is not None:
                self._ui.cleanup()
                self._ui = None

            self.data_formatter = None

            if self._data is not None:
                self._data.cleanup()
                self._data = None

            self._cached_file_path = None
            self._cached_norm_path = None
            self.table = None
            self.config = None
            self._cleaned = True
            debug_log("[RealtimeUpdater] 资源清理完成（含缓存清理）")
        except Exception as e:
            global_logger.error(f"[RealtimeUpdater] 清理失败: {e}")
            self._cleaned = True
