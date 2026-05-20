import threading
from collections import OrderedDict
from utils.timestamp_cache import global_timestamp_cache


class L3Cache:
    """Level 3 缓存 - 磁盘数据库缓存（兼容旧逻辑的降级方案）

    特性：
    - 使用 OrderedDict + LRU淘汰
    - 作为L2缓存的降级方案
    - TTL过期机制（默认30秒）
    - 容量限制（默认10,000条）
    - 线程安全
    
    v6.2优化：集成TimestampCache，减少time.time()系统调用
    """

    def __init__(self, ttl=30, max_size=10000):
        """
        Args:
            ttl: 缓存过期时间（秒）
            max_size: 最大缓存条目
        """
        self._cache = OrderedDict()
        self._ttl = ttl
        self._max_size = max_size
        self._lock = threading.RLock()
        
        # ✅ v6.2新增：时间戳缓存器
        self._ts_cache = global_timestamp_cache

    def get(self, cache_key, now=None):
        """获取缓存值

        Args:
            cache_key: 缓存键（已序列化的字符串）
            now: 当前时间戳（可选）

        Returns:
            dict or None: 命中返回 {'publish_val': val, 'ts': ts}，未命中返回None
        """
        if now is None:
            # ✅ v6.2优化：使用缓存的时间戳
            now = self._ts_cache.get_now()

        with self._lock:
            if cache_key in self._cache:
                val, ts, update_time = self._cache[cache_key]
                if now - update_time < self._ttl:
                    self._cache.move_to_end(cache_key)  # 标记为最近使用
                    return {'publish_val': val, 'ts': ts}
                else:
                    del self._cache[cache_key]  # 过期删除
            return None

    def set(self, cache_key, val, ts, now=None):
        """设置缓存值

        Args:
            cache_key: 缓存键（已序列化的字符串）
            val: 发布值
            ts: 时间戳
            now: 当前时间戳（可选）
        """
        if now is None:
            # ✅ v6.2优化：使用缓存的时间戳
            now = self._ts_cache.get_now()

        with self._lock:
            if cache_key in self._cache:
                del self._cache[cache_key]  # 先删除旧位置

            while len(self._cache) >= self._max_size:
                self._cache.popitem(last=False)  # 淘汰最久未使用的

            self._cache[cache_key] = (val, ts, now)

    def clear(self):
        """清空缓存"""
        with self._lock:
            self._cache.clear()

    def size(self):
        """获取当前缓存大小"""
        with self._lock:
            return len(self._cache)
