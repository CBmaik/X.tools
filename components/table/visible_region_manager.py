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
        # ✅ v11.0移除：last_visible_keys 属性（从未被外部读取，Grep全局搜索确认无调用方）
        self._cached_visible_rows = None

        # 反向映射表（key → 是否可见）+ 缓存刷新控制
        self._visible_key_set = set()  # 当前可见的key集合（快速查询用）
        self._last_cache_refresh_time = 0.0
        self._cache_refresh_interval = 0.05  # 缓存刷新间隔（50ms，平衡性能和准确性）

        # 时间戳缓存器
        self._ts_cache = global_timestamp_cache

    def update_and_backfill(self):
        """更新可视区域并触发回填（简化版）

        核心逻辑：
        1. 计算当前可视区域的key集合（纯计算）
        2. 触发脏行回填（如果有）
        """
        # Step 1: 更新缓存（纯计算，不触发回填）
        self._update_visible_keys_only()

        # Step 2: 触发回填（仅在这里触发一次，避免递归）
        if hasattr(self.table, 'realtime_updater') and self.table.realtime_updater:
            try:
                if self.table.realtime_updater.dirty_row_cache.has_dirty_rows():
                    result = self.table.realtime_updater.on_scroll_event(self.visible_keys)

                    if result.get('visible_backfilled', 0) > 0:
                        debug_log(
                            f"[VisibleRegionManager] 回填完成: "
                            f"成功={result['visible_backfilled']}, "
                            f"耗时={result.get('elapsed_ms', 0):.2f}ms"
                        )
            except Exception as e:
                global_logger.warning(f"[VisibleRegionManager] 回填失败: {e}")

    def _update_visible_keys_only(self):
        """仅更新可视key集合（内部方法，纯计算不触发回填）"""
        top_row = self.table.rowAt(self.table.viewport().rect().top())
        bottom_row = self.table.rowAt(self.table.viewport().rect().bottom())

        top_row = max(0, top_row) if top_row != -1 else 0
        bottom_row = min(len(self.table.points_data) - 1, bottom_row) if bottom_row != -1 else len(self.table.points_data) - 1

        current_visible_keys = set()
        for logical_row in range(top_row, min(bottom_row + 1, len(self.table.points_data))):
            key = self._get_key_from_logical_row(logical_row)
            if key:
                current_visible_keys.add(key)

        self.visible_keys = current_visible_keys
        self._cached_visible_rows = (top_row, bottom_row)
        self._visible_key_set = current_visible_keys

    def get_visible_rows(self):
        """获取当前可视区域的逻辑行号列表

        Returns:
            list: 可视区域的逻辑行号列表
        """
        if self._cached_visible_rows:
            top, bottom = self._cached_visible_rows
            return list(range(top, min(bottom + 1, len(self.table.points_data))))

        top = self.table.rowAt(self.table.viewport().rect().top())
        bottom = self.table.rowAt(self.table.viewport().rect().bottom())
        top = max(0, top) if top != -1 else 0
        bottom = min(len(self.table.points_data) - 1, bottom) if bottom != -1 else len(self.table.points_data) - 1

        return list(range(top, min(bottom + 1, len(self.table.points_data))))

    def get_visible_physical_rows(self):
        """获取当前可视区域的物理行号列表

        Returns:
            list: 可视区域的物理行号列表
        """
        visible_logical = self.get_visible_rows()
        return [self.table.logical_to_physical(row) for row in visible_logical
                if self.table.is_valid_physical(self.table.logical_to_physical(row))]

    def _get_key_from_logical_row(self, logical_row):
        """从逻辑行号获取对应的key（支持搜索模式）

        Args:
            logical_row: 逻辑行号

        Returns:
            str or None: 该行的key值
        """
        try:
            if not hasattr(self.table, 'points_data') or not self.table.points_data:
                return None

            if not isinstance(logical_row, int) or logical_row < 0:
                return None

            # 与 IndexMapper 一致：子集/全量布局下统一得到可索引 points_data 的下标
            if hasattr(self.table, 'utils') and self.table.utils:
                idx = self.table.utils._get_safe_data_index(logical_row)
                if 0 <= idx < len(self.table.points_data):
                    return self.table.points_data[idx].get('key', '')
                return None

            # 无 Utils 时降级
            if logical_row < len(self.table.points_data):
                return self.table.points_data[logical_row].get('key', '')
            return None

        except (IndexError, AttributeError, Exception) as e:
            debug_log(f"_get_key_from_logical_row 异常: logical_row={logical_row}, 错误={e}")
            return None

    def is_key_visible(self, key, force_refresh=False):
        """
        快速检查指定key是否在当前可视区域内（带缓存机制）

        用于RealtimeUpdater的高频路径过滤，避免每次都重新计算可视区域。
        使用500ms缓存间隔平衡准确性和性能。

        Args:
            key: 测点标识符
            force_refresh: 是否强制刷新缓存（用于高频更新场景）

        Returns:
            bool: True 如果可见，False 如果不可见
        """
        if not key:
            return False

        # 支持强制刷新（用于高频更新场景，确保判断准确）
        if force_refresh:
            now = self._ts_cache.get_now(force_refresh=True)
            self._refresh_visible_cache()
            self._last_cache_refresh_time = now
            return key in self._visible_key_set
        else:
            # 定期自动刷新（平衡性能和准确性）
            # 使用缓存的时间戳
            now = self._ts_cache.get_now()  # 获取当前时间
            if now - self._last_cache_refresh_time > self._cache_refresh_interval:
                self._refresh_visible_cache()
                self._last_cache_refresh_time = now  # 使用已获取的时间戳

        return key in self._visible_key_set

    def get_current_visible_keys(self):
        """获取当前可视区域的所有key集合

        用于页面重新可见时的全量脏行回填操作。
        返回当前可视区域内所有测点的key集合。

        Returns:
            set: 当前可视区域内的key集合（可能为空集）
        """
        # 确保缓存是最新的
        # 使用缓存的时间戳
        current_time = self._ts_cache.get_now()
        if (current_time - self._last_cache_refresh_time) > self._cache_refresh_interval:
            self._refresh_visible_cache()
            self._last_cache_refresh_time = current_time

        return set(self._visible_key_set)  # 返回副本，防止外部修改

    def _refresh_visible_cache(self):
        """刷新可视区域key集合缓存（纯计算，不触发回填）

        ✅ 优化1修复：改为调用 _update_visible_keys_only()
        避免递归调用 update_and_backfill() 导致的双重回填问题
        """
        try:
            self._update_visible_keys_only()
        except Exception as e:
            debug_log(f"刷新可视区域缓存失败: {e}")

    def clear_cache(self):
        """清除缓存，强制下次重新计算可视区域"""
        self._cached_visible_rows = None
        self.visible_keys.clear()
        # ✅ v11.0移除：last_visible_keys.clear()（属性已删除）
        # 清除快速查询缓存
        self._visible_key_set.clear()
        self._last_cache_refresh_time = 0.0
