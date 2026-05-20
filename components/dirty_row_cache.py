"""轻量级脏行缓存（✅ v10.0精简版：统一脏行管理）

设计原则：
1. 只缓存最新数据（覆盖写，不累积历史版本）
2. 简单的FIFO淘汰策略（达到上限时丢弃最旧的）
3. 线程安全（使用threading.Lock）
4. 低内存占用（200条上限）

v10.0变更：
- 移除未使用的幂等性保护机制（_pending_backfill_keys）
- 简化 get_visible_dirty_keys() 为纯交集运算
- 减少约30行死代码

v9.0变更：
- 统一为唯一的脏行管理系统（替代DirtyRowManager + DirtyRowCache双系统）
"""
import threading
from collections import deque


class DirtyRowCache:
    """轻量级脏行缓存（✅ v9.0统一版）

    职责：
    1. 标记不可见行的数据更新（脏行）
    2. 缓存脏行的最新数据
    3. 提供可视区域脏行查询接口
    4. ✅ v9.0新增：防止重复回填（幂等保护）

    线程安全保证：所有公开方法均使用threading.Lock保护
    """

    def __init__(self, max_size=200):
        self._cache = {}           # {key: latest_data}
        self._insert_order = deque()  # 插入顺序（用于FIFO淘汰）
        self._lock = threading.Lock()
        self._max_size = max_size
        # ✅ v10.0移除：_pending_backfill_keys 集合（已无用，优化2后无调用方）

    def mark_dirty(self, key, data):
        """标记key为脏行（覆盖写，自动去重）

        当测点数据更新但该行不在可视区域时调用。
        标记后，当用户滚动到该行时会自动触发回填。

        Args:
            key: 测点标识符
            data: 最新的变更数据
        """
        with self._lock:
            if key in self._cache:
                self._cache[key] = data  # 覆盖写：只更新数据，不改变顺序
            else:
                if len(self._cache) >= self._max_size:
                    oldest_key = self._insert_order.popleft()  # FIFO淘汰
                    del self._cache[oldest_key]

                self._cache[key] = data
                self._insert_order.append(key)

    def unmark_dirty(self, key):
        """取消脏行标记（已回填完成）

        Args:
            key: 测点标识符
        """
        with self._lock:
            if key in self._cache:
                del self._cache[key]
                try:
                    self._insert_order.remove(key)
                except ValueError:
                    pass

    def get_visible_dirty_keys(self, visible_keys):
        """获取进入可视区域的脏行

        ✅ v10.0简化：移除无效的幂等保护过滤
        原因：_pending_backfill_keys 集合永远为空（优化2后不再有调用方）

        Args:
            visible_keys: 当前可视区域的key集合

        Returns:
            set: 进入可视区域的脏行key集合
        """
        with self._lock:
            if not self._cache or not visible_keys:
                return set()
            # 直接取交集（无需排除 _pending_backfill_keys）
            return set(self._cache.keys()) & visible_keys

    def get_cached_data(self, key):
        """获取缓存的脏行数据

        Args:
            key: 测点标识符

        Returns:
            dict or None: 缓存的最新数据，如果不存在则返回None
        """
        with self._lock:
            return self._cache.get(key)

    def get_and_unmark_dirty_batch(self, keys):
        """批量获取并取消标记脏行（原子操作）

        性能优化：单次锁获取 vs 原方案的2N次锁获取（N=keys数量）
        用于 RealtimeUpdater.on_scroll_event() 的高频回填场景。

        Args:
            keys: 需要获取的key列表（list或set）

        Returns:
            dict: {key: cached_data} 成功获取的数据字典
                  （仅包含存在于缓存中的key）
        """
        if not keys:
            return {}

        result = {}
        with self._lock:
            for key in keys:
                if key in self._cache:
                    result[key] = self._cache[key]
                    # 取消标记（已回填）
                    del self._cache[key]
                    try:
                        self._insert_order.remove(key)
                    except ValueError:
                        pass

        return result

    def has_dirty_rows(self):
        """是否存在脏行

        Returns:
            bool: True如果有脏行，False否则
        """
        with self._lock:
            return bool(self._cache)

    def get_all_dirty_keys(self):
        """获取所有脏行key的副本

        用于页面重新可见时（showEvent）的全量回填操作。

        Returns:
            set: 所有脏行key的集合（副本，防止外部修改）
        """
        with self._lock:
            return set(self._cache.keys())

    def get_dirty_count(self):
        """获取脏行数量

        Returns:
            int: 当前脏行数量
        """
        with self._lock:
            return len(self._cache)

    def cleanup(self):
        """清理所有资源（✅ v10.0精简版：移除无效的幂等保护集合）"""
        with self._lock:
            self._cache.clear()
            self._insert_order.clear()
            # ✅ v10.0移除：_pending_backfill_keys.clear()（已无用）

    # ========== ✅ v10.0完成：死代码清理 ==========
    # 已移除的未使用方法（优化2后无调用方）：
    # - mark_pending_backfill(key)
    # - unmark_pending_backfill(key)
    # 原因：get_and_unmark_dirty_batch() 的原子性已足够保证幂等性
    # 详细说明见优化计划文档 data-backfill-optimization-phase2.md
