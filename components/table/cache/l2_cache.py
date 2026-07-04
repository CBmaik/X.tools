import sqlite3
import threading
import random
from collections import OrderedDict
from utils.logger import debug_log
from utils.timestamp_cache import global_timestamp_cache


class L2Cache:
    """Level 2 缓存 - SQLite内存表或降级为OrderedDict

    特性：
    - 主方案：SQLite内存表（支持SQL查询，容量50,000）
    - 降级方案：OrderedDict + LRU（SQLite初始化失败时自动降级）
    - TTL过期机制（默认30秒）
    - 概率触发清理和容量检查（每100次操作）
    - 线程安全

    v4.1 优化：
    - 提供内部无锁方法，避免锁嵌套
    - 统一在入口处加锁，内部调用无锁版本
    
    v6.2优化：集成TimestampCache，减少time.time()系统调用
    """

    def __init__(self, ttl=30, max_size=50000, table=None):
        """
        Args:
            ttl: 缓存过期时间（秒）
            max_size: 最大缓存条目
            table: 表对象（用于生成缓存键）
        """
        self._ttl = ttl
        self._max_size = max_size
        self._table = table
        self._lock = threading.RLock()
        
        # ✅ v6.2新增：时间戳缓存器
        self._ts_cache = global_timestamp_cache

        # 尝试初始化SQLite内存表
        try:
            self._conn = sqlite3.connect(':memory:', check_same_thread=False)
            self._conn.execute('''
                CREATE TABLE IF NOT EXISTS latest_points (
                    cache_key TEXT PRIMARY KEY,
                    val TEXT,
                    ts REAL,
                    update_time REAL
                )
            ''')
            self._conn.execute('CREATE INDEX IF NOT EXISTS idx_update_time ON latest_points(update_time)')
            self._conn.commit()
            self._enabled = True
            self._fallback_cache = None  # SQLite成功时不需要降级缓存
        except Exception as e:
            debug_log(f"[L2Cache] SQLite内存表初始化失败，降级到字典缓存: {e}")
            self._conn = None
            self._enabled = False
            self._fallback_cache = OrderedDict()  # 降级为OrderedDict

    def get(self, cache_key, now=None):
        """获取缓存值

        Args:
            cache_key: L2缓存键（已序列化的字符串）
            now: 当前时间戳（可选）

        Returns:
            dict or None: 命中返回数据字典，未命中返回None
        """
        if now is None:
            # ✅ v6.2优化：使用缓存的时间戳
            now = self._ts_cache.get_now()

        with self._lock:  # ✅ v4.1: 只在入口处加锁一次
            return self._get_unlocked(cache_key, now)

    def _get_unlocked(self, cache_key, now):
        """内部方法：不获取锁的get操作

        Args:
            cache_key: L2缓存键
            now: 当前时间戳

        Returns:
            dict or None
        """
        try:
            if self._enabled and self._conn:
                cursor = self._conn.execute(
                    'SELECT val, ts FROM latest_points WHERE cache_key = ? AND update_time > ?',
                    (cache_key, now - self._ttl)
                )
                row = cursor.fetchone()
                if row:
                    return {'publish_val': row[0], 'ts': row[1]}
            else:
                # 降级方案：使用OrderedDict
                if cache_key in self._fallback_cache:
                    val, ts, update_time = self._fallback_cache[cache_key]
                    if now - update_time < self._ttl:
                        self._fallback_cache.move_to_end(cache_key)
                        return {'publish_val': val, 'ts': ts}
                    else:
                        del self._fallback_cache[cache_key]
        except Exception as e:
            debug_log(f"[L2Cache] 缓存查询异常: {e}")

        return None

    def set(self, cache_key, val, ts, now=None):
        """设置缓存值

        Args:
            cache_key: L2缓存键
            val: 发布值
            ts: 时间戳
            now: 当前时间戳（可选）
        """
        if now is None:
            # ✅ v6.2优化：使用缓存的时间戳
            now = self._ts_cache.get_now()

        with self._lock:  # ✅ v4.1: 只在入口处加锁一次
            self._set_unlocked(cache_key, val, ts, now)

    def _set_unlocked(self, cache_key, val, ts, now):
        """内部方法：不获取锁的set操作"""
        try:
            if self._enabled and self._conn:
                self._conn.execute('''
                    INSERT OR REPLACE INTO latest_points (cache_key, val, ts, update_time)
                    VALUES (?, ?, ?, ?)
                ''', (cache_key, val, ts, now))
                self._conn.commit()

                # 概率触发过期数据清理（每100次写入）
                if random.randint(1, 100) == 1:
                    self._cleanup_expired_unlocked(now)

                # 概率触发容量限制检查（每100次写入）
                if random.randint(1, 100) == 1:
                    self._enforce_capacity_limit_unlocked()
            else:
                # 降级方案：使用OrderedDict
                if cache_key in self._fallback_cache:
                    del self._fallback_cache[cache_key]
                while len(self._fallback_cache) >= self._max_size:
                    self._fallback_cache.popitem(last=False)
                self._fallback_cache[cache_key] = (val, ts, now)
        except Exception as e:
            debug_log(f"[L2Cache] 缓存更新异常: {e}")

    def _enforce_capacity_limit(self):
        """强制执行容量限制（公开方法，带锁）"""
        with self._lock:
            self._enforce_capacity_limit_unlocked()

    def _enforce_capacity_limit_unlocked(self):
        """✅ v4.1: 内部方法：不获取锁的容量限制检查"""
        if not self._enabled or not self._conn:
            return

        try:
            cursor = self._conn.execute('SELECT COUNT(*) FROM latest_points')
            current_count = cursor.fetchone()[0]

            if current_count > self._max_size:
                excess = current_count - self._max_size
                self._conn.execute('''
                    DELETE FROM latest_points WHERE rowid IN (
                        SELECT rowid FROM latest_points ORDER BY update_time ASC LIMIT ?
                    )
                ''', (excess,))
                self._conn.commit()

                debug_log(
                    f"[L2Cache] 容量超限: 删除 {excess} 条记录 "
                    f"(当前={current_count}, 上限={self._max_size})"
                )
        except Exception as e:
            debug_log(f"[L2Cache] 容量限制检查异常: {e}")

    def batch_set(self, batch_data, now=None):
        """批量写入缓存（优化性能）

        Args:
            batch_data: list of tuples [(cache_key, val, ts), ...]
            now: 当前时间戳（可选）
        """
        if now is None:
            # ✅ v6.2优化：使用缓存的时间戳
            now = self._ts_cache.get_now()

        if not batch_data or not (self._enabled and self._conn):
            return

        with self._lock:  # ✅ v4.1: 只在入口处加锁一次
            self._batch_set_unlocked(batch_data, now)

    def _batch_set_unlocked(self, batch_data, now):
        """✅ v4.1: 内部方法：不获取锁的批量写入"""
        try:
            # 清理过期数据
            expiry_time = now - self._ttl
            self._conn.execute('DELETE FROM latest_points WHERE update_time < ?', (expiry_time,))

            # 批量插入
            processed_data = [(ck, v, t, now) for ck, v, t in batch_data]
            self._conn.executemany('''
                INSERT OR REPLACE INTO latest_points (cache_key, val, ts, update_time)
                VALUES (?, ?, ?, ?)
            ''', processed_data)

            self._conn.commit()

            # 执行容量限制检查（调用无锁版本，因为外层已有锁）
            self._enforce_capacity_limit_unlocked()
        except Exception as e:
            debug_log(f"[L2Cache] 批量写入异常: {e}")

    def _cleanup_expired_unlocked(self, now):
        """✅ v4.1: 内部方法：不获取锁的过期数据清理"""
        try:
            self._conn.execute(
                'DELETE FROM latest_points WHERE update_time < ?',
                (now - self._ttl,)
            )
            self._conn.commit()
        except Exception as e:
            debug_log(f"[L2Cache] 过期数据清理异常: {e}")

    def clear(self):
        """清空缓存"""
        with self._lock:
            if self._enabled and self._conn:
                try:
                    self._conn.execute('DELETE FROM latest_points')
                    self._conn.commit()
                except Exception as e:
                    debug_log(f"[L2Cache] 清理异常: {e}")
            elif self._fallback_cache is not None:
                self._fallback_cache.clear()

    def is_enabled(self):
        """是否启用SQLite内存表"""
        return self._enabled

    def size(self):
        """获取当前缓存大小"""
        with self._lock:
            if self._enabled and self._conn:
                cursor = self._conn.execute('SELECT COUNT(*) FROM latest_points')
                return cursor.fetchone()[0]
            elif self._fallback_cache is not None:
                return len(self._fallback_cache)
            return 0

    def close(self):
        """关闭SQLite连接"""
        if self._conn:
            try:
                self._conn.close()
            except Exception:
                pass
            self._conn = None
