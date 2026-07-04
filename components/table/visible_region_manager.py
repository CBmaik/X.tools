"""可视区域管理器 - 用于Worker线程优化的核心组件"""
from PyQt6.QtWidgets import QTableWidget
from utils.logger import global_logger, debug_log
from utils.timestamp_cache import global_timestamp_cache


class VisibleRegionManager:
    """管理表格可视区域数据（性能优化：只处理可见行）

    功能：
    1. 可视区域key集合缓存（用于快速查询）
    2. 定期刷新机制（平衡准确性和性能）

    集成TimestampCache，减少time.time()系统调用
    """

    def __init__(self, table: QTableWidget):
        self.table = table
        self.visible_keys = set()
        self._cached_visible_rows = None

        # 反向映射表（key → 是否可见）+ 缓存刷新控制
        self._visible_key_set = set()
        self._last_cache_refresh_time = 0.0
        self._cache_refresh_interval = 0.05

        self._ts_cache = global_timestamp_cache

    def _resolve_row_range(self, buffer: int = 0):
        try:
            return self.table.viewport_row_range(buffer=buffer)
        except Exception:
            pass

        top_row = self.table.rowAt(self.table.viewport().rect().top())
        bottom_row = self.table.rowAt(self.table.viewport().rect().bottom())

        top_row = max(0, top_row - buffer) if top_row != -1 else 0
        row_cap = self.table.get_display_row_count()
        if bottom_row == -1:
            bottom_row = row_cap - 1
        else:
            bottom_row = min(row_cap - 1, bottom_row + buffer)
        return top_row, bottom_row

    def update_and_backfill(self, *, buffer: int = 0, skip_debounce: bool = False):
        """更新可视区域并触发回填（简化版）"""
        self._update_visible_keys_only(buffer=buffer)

        if self.table.realtime_updater:
            try:
                if self.table.realtime_updater.dirty_row_cache.has_dirty_rows():
                    result = self.table.realtime_updater.on_scroll_event(
                        self.visible_keys,
                        skip_debounce=skip_debounce,
                    )

                    if result.get('visible_backfilled', 0) > 0:
                        debug_log(
                            f"[VisibleRegionManager] 回填完成: "
                            f"成功={result['visible_backfilled']}, "
                            f"耗时={result.get('elapsed_ms', 0):.2f}ms"
                        )
            except Exception as e:
                global_logger.warning(f"[VisibleRegionManager] 回填失败: {e}")

    def _update_visible_keys_only(self, *, buffer: int = 0):
        """仅更新可视key集合（内部方法，纯计算不触发回填）"""
        top_row, bottom_row = self._resolve_row_range(buffer=buffer)

        row_cap = self.table.get_display_row_count()

        if bottom_row < top_row:
            self.visible_keys = set()
            self._cached_visible_rows = (top_row, bottom_row)
            self._visible_key_set = set()
            return

        current_visible_keys = set()
        for logical_row in range(top_row, min(bottom_row + 1, row_cap)):
            key = self._get_key_from_logical_row(logical_row)
            if key:
                current_visible_keys.add(key)

        self.visible_keys = current_visible_keys
        self._cached_visible_rows = (top_row, bottom_row)
        self._visible_key_set = current_visible_keys

    def _get_key_from_logical_row(self, logical_row):
        """从逻辑行号获取对应的key（支持搜索模式）"""
        try:
            if not self.table.points_data:
                return None

            if not isinstance(logical_row, int) or logical_row < 0:
                return None

            idx = self.table.utils._get_safe_data_index(logical_row)
            if 0 <= idx < len(self.table.points_data):
                point = self.table.points_data[idx]
                return self.table.extract_publish_key_from_point(point)
            return None

        except (IndexError, AttributeError, Exception) as e:
            debug_log(f"_get_key_from_logical_row 异常: logical_row={logical_row}, 错误={e}")
            return None

    def is_key_visible(self, key, force_refresh=False):
        if not key:
            return False

        if force_refresh:
            now = self._ts_cache.get_now(force_refresh=True)
            self._refresh_visible_cache()
            self._last_cache_refresh_time = now
            return key in self._visible_key_set

        now = self._ts_cache.get_now()
        if now - self._last_cache_refresh_time > self._cache_refresh_interval:
            self._refresh_visible_cache()
            self._last_cache_refresh_time = now

        return key in self._visible_key_set

    def get_current_visible_keys(self):
        current_time = self._ts_cache.get_now()
        if (current_time - self._last_cache_refresh_time) > self._cache_refresh_interval:
            self._refresh_visible_cache()
            self._last_cache_refresh_time = current_time

        return set(self._visible_key_set)

    def _refresh_visible_cache(self):
        try:
            from utils.runtime_tuning import viewport_backfill_buffer

            self._update_visible_keys_only(buffer=viewport_backfill_buffer())
        except Exception as e:
            debug_log(f"刷新可视区域缓存失败: {e}")

    def clear_cache(self):
        self._cached_visible_rows = None
        self.visible_keys.clear()
        self._visible_key_set.clear()
        self._last_cache_refresh_time = 0.0
