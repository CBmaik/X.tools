import threading

from components.table.cache.l1_cache import L1Cache
from components.table.cache.l2_cache import L2Cache
from components.table.cache.l3_cache import L3Cache
from utils.timestamp_cache import global_timestamp_cache
from utils.logger import debug_log


class CacheManager:
    """统一缓存管理器 - 管理三级缓存架构（L1 + L2 + L3）

    职责：
    1. 统一L1/L2/L3缓存的读写接口
    2. 自动级联查询（L1→L2→L3）
    3. 统一写入所有层级
    4. 容量控制和清理
    5. 线程安全保护

    架构：
    Level 1: 进程内字典缓存（TTL=5s，容量10,000，O(1)查询）
    Level 2: SQLite内存表或降级为OrderedDict（TTL=30s，容量50,000）
    Level 3: 磁盘数据库缓存（TTL=30s，容量10,000，兼容旧逻辑）
    """

    def __init__(self, table):
        """
        Args:
            table: 表对象（用于生成缓存键）
        """
        self.table = table
        self._lock = threading.RLock()

        # ✅ v6.0新增：时间戳缓存器（减少系统调用开销）
        self._ts_cache = global_timestamp_cache

        # 初始化三级缓存
        self.l1 = L1Cache(ttl=5, max_size=10000)
        self.l2 = L2Cache(ttl=30, max_size=50000, table=table)
        self.l3 = L3Cache(ttl=30, max_size=10000)

    def get_cache_key(self, key):
        """生成统一的缓存键（包含文件路径以支持多表格）

        Args:
            key: 测点key

        Returns:
            str: 序列化后的缓存键字符串（格式：tab_title|file_name|key）
        """
        cache_key = (self.table.tab_title, self.table.file_name, key)
        return f"{cache_key[0]}|{cache_key[1]}|{cache_key[2]}"

    def get(self, key, now=None, force_refresh=False):
        """三级缓存统一查询接口（自动级联）

        查询路径：Level 1 → Level 2 → Level 3 → 返回None（需要查DB）

        v6.5修复：
        - ✅ 新增L3缓存查询（修复"只写不读"的设计缺陷）
        - L3作为L2的降级方案，当L2未命中时查询L3
        - 命中后自动升级到上层缓存（提升后续访问性能）
        - ✅ v6.5优化：支持force_refresh参数保证时间戳精度

        Args:
            key: 测点key
            now: 当前时间戳（可选）
            force_refresh: 是否强制刷新时间戳（默认False）
                         建议：仅在数据库查询前使用True，
                       其余场景使用False以获得最佳性能

        Returns:
            dict or None: 命中返回 {'publish_val': val, 'ts': ts}，未命中返回None
        """
        if now is None:
            now = self._ts_cache.get_now(force_refresh=force_refresh)

        # Level 1: 检查进程内字典缓存（最快 O(1)）
        l1_result = self.l1.get(key, now)
        if l1_result:
            return l1_result

        cache_key = self.get_cache_key(key)

        # Level 2: 检查SQLite内存表或降级方案
        l2_result = self.l2.get(cache_key, now)
        if l2_result:
            self._promote_and_sync(key, l2_result, now, cache_key=cache_key)
            return l2_result

        # Level 3: 检查磁盘降级缓存
        l3_result = self.l3.get(cache_key, now)
        if l3_result:
            self._promote_and_sync(key, l3_result, now, cache_key=cache_key, promote_to_l2=True)
            return l3_result

        # 未命中任何缓存（需查DB）
        return None

    def _promote_and_sync(self, key, result, now, promote_to_l2=False, cache_key=None):
        """将查询结果升级到上层缓存。"""
        if cache_key is None:
            cache_key = self.get_cache_key(key)

        self.l1.set(key, result['publish_val'], result['ts'], now)

        if promote_to_l2:
            self.l2.set(cache_key, result['publish_val'], result['ts'], now)

    def set(self, key, val, ts, now=None):
        """统一写入接口（一次性写入 L1 + L2 + L3）。"""
        if now is None:
            now = self._ts_cache.get_now()
        self._write_to_layers(key, val, ts, now)

    def set_short_cache(self, key, val, ts, now=None):
        """短缓存写入（用于空值，快速过期以便重试）

        Args:
            key: 测点key
            val: 发布值（通常为空字符串）
            ts: 时间戳（通常为0）
            now: 当前时间戳（可选）
        """
        if now is None:
            now = self._ts_cache.get_now()
        short_now = now - self.l1._ttl + 1
        self._write_to_layers(key, val, ts, short_now)

    def _write_to_layers(self, key, val, ts, now, cache_key=None):
        """内部方法：统一写入所有缓存层"""
        if cache_key is None:
            cache_key = self.get_cache_key(key)

        try:
            self.l1.set(key, val, ts, now)
            self.l2.set(cache_key, val, ts, now)
            self.l3.set(cache_key, val, ts, now)
        except Exception as e:
            debug_log(f"[CacheManager] ⚠️ 写入异常(可自愈): key={key}, {e}")
            raise

    def clear_all(self):
        """清理所有缓存（L1 + L2 + L3）"""
        with self._lock:
            self.l1.clear()
            self.l2.clear()
            self.l3.clear()

        debug_log("[CacheManager] 所有缓存已清理（L1+L2+L3）")

    def cleanup(self):
        """清理资源（关闭L2 SQLite连接等）"""
        self.l2.close()
        self.clear_all()
        self.table = None
