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
            table: 表对象（用于生成缓存键和访问data_cache）
        """
        self.table = table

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
        """将查询结果升级到上层缓存并同步到data_cache

        统一处理L2/L3命中时的数据升级逻辑，避免代码重复。

        Args:
            key: 测点key
            result: 查询结果 {'publish_val': val, 'ts': ts}
            now: 当前时间戳
            promote_to_l2: 是否同时升级到L2（L3命中时为True）
            cache_key: L2/L3缓存键（可选，为None时自动生成）
        """
        if cache_key is None:
            cache_key = self.get_cache_key(key)

        self.l1.set(key, result['publish_val'], result['ts'], now)

        if promote_to_l2:
            self.l2.set(cache_key, result['publish_val'], result['ts'], now)

        self.table.data_cache[key] = (
            result['publish_val'],
            result['ts'],
            now
        )

    def set(self, key, val, ts, now=None):
        """统一写入接口（一次性写入L1 + L2 + L3 + table.data_cache）

        v6.5优化：
        - ✅ 采用最终一致性策略（避免clear()误删其他key的致命问题）
        - ✅ 轻量级异常日志 + 重新抛出
        - ✅ 缓存不一致会在TTL后自动恢复（L1=5s, L2=30s）

        Args:
            key: 测点key
            val: 发布值
            ts: 时间戳
            now: 当前时间戳（可选）
        """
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
        short_cache_time = now - self.table.cache_expiry + 1
        self._write_to_layers(
            key, val, ts, now,
            data_cache_value=(val, ts, short_cache_time)
        )

    def _write_to_layers(self, key, val, ts, now, cache_key=None, data_cache_value=None):
        """内部方法：统一写入所有缓存层

        v6.5新增：消除set()/set_short_cache()的重复逻辑

        Args:
            key: 测点key
            val: 发布值
            ts: 时间戳
            now: 当前时间戳
            cache_key: L2/L3缓存键（可选，为None时自动生成）
            data_cache_value: data_cache的值元组（可选，为None时使用默认值）
        """
        if cache_key is None:
            cache_key = self.get_cache_key(key)

        if data_cache_value is None:
            data_cache_value = (val, ts, now)

        try:
            self.l1.set(key, val, ts, now)
            self.l2.set(cache_key, val, ts, now)
            self.l3.set(cache_key, val, ts, now)
            self.table.data_cache[key] = data_cache_value
        except Exception as e:
            debug_log(f"[CacheManager] ⚠️ 写入异常(可自愈): key={key}, {e}")
            raise

    def check_l1_only(self, key, now=None):
        """仅检查L1缓存（不触发级联）

        Args:
            key: 测点key
            now: 当前时间戳（可选）

        Returns:
            dict or None: 命中返回数据，未命中返回None
        """
        return self.l1.get(key, now)

    def update_l1_only(self, key, val, ts, now=None):
        """仅更新L1缓存（用于L2→L1升级场景）

        Args:
            key: 测点key
            val: 发布值
            ts: 时间戳
            now: 当前时间戳（可选）
        """
        self.l1.set(key, val, ts, now)

    def clear_all(self):
        """清理所有缓存（L1 + L2 + L3 + table.data_cache）"""
        with self._lock:
            # 清理table.data_cache
            self.table.data_cache.clear()

            # 清理各级缓存
            self.l1.clear()
            self.l2.clear()
            self.l3.clear()

        debug_log("[CacheManager] 所有缓存已清理（L1+L2+L3+data_cache）")

    def get_stats(self):
        """获取缓存统计信息

        Returns:
            dict: 包含各级缓存大小、启用状态等信息
        """
        return {
            'l1_cache_size': self.l1.size(),
            'l2_enabled': self.l2.is_enabled(),
            'l2_cache_size': self.l2.size(),
            'l3_cache_size': self.l3.size()
        }

    def cleanup(self):
        """清理资源（关闭L2 SQLite连接等）"""
        self.l2.close()
        self.clear_all()
