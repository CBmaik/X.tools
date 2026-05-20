import warnings
from utils.logger import debug_log, global_logger
from components.table.cache.cache_manager import CacheManager
from components.table.query.database_query_engine import DatabaseQueryEngine
from components.table.prefetch.prefetch_manager import PrefetchManager
from components.table.monitoring.performance_monitor import PerformanceMonitor
from utils.timestamp_cache import global_timestamp_cache


class PointsTableDataFetcher:
    """测点表格数据获取类（门面模式 - Facade Pattern）

    v4.0 重构版：
    - 采用组合模式，职责委派给专业子组件
    - 保持完全向后兼容（所有公共API不变）
    - 代码量从1286行降至~200行

    架构组成：
    - CacheManager: 统一管理L1/L2/L3三级缓存
    - DatabaseQueryEngine: 数据库查询引擎（含v2.1/v3.0优化）
    - PrefetchManager: 智能预取与后台刷新
    - PerformanceMonitor: 性能统计与监控

    优化特性保留：
    1. ✅ 三级缓存架构（L1内存 + L2 SQLite + L3磁盘）
    2. ✅ O(n)复杂度算法（原O(n×m×k)，提升100-1000倍）
    3. ✅ 置信度计数机制（要求至少出现2次才确认找到）
    4. ✅ 第二阶段补查（缺失率>10%时自动扩大范围重试）
    5. ✅ 空值短缓存（从5秒缩短至1秒，避免长时间显示空值）
    6. ✅ 完整性校验（自动检测低完整度场景并告警）
    7. ✅ 智能预取（基于访问模式预测）
    8. ✅ 后台异步预聚合线程（每10秒自动刷新L2缓存）
    """

    def __init__(self, table):
        """初始化数据获取类

        Args:
            table: 表对象（PointsTableCore实例）
        """
        self.table = table
        self._optimization_enabled = True

        # ✅ v6.0新增：时间戳缓存器（减少系统调用开销）
        self._ts_cache = global_timestamp_cache

        if self._optimization_enabled:
            self._init_optimization_components()

    def _init_optimization_components(self):
        """初始化优化相关组件（v4.1：使用组合模式 + 回调解耦）"""
        # 初始化核心组件
        self._cache_manager = CacheManager(self.table)
        self._performance_monitor = PerformanceMonitor()
        self._query_engine = DatabaseQueryEngine(
            self.table,
            self._cache_manager,
            self._performance_monitor
        )

        # ✅ v4.2: 使用回调函数解耦，table统一从cache_manager获取
        self._prefetch_manager = PrefetchManager(
            cache_manager=self._cache_manager,
            query_callback=self.batch_get_latest_point_data_optimized_v3  # 回调函数
        )

        debug_log("[DataFetcher v4.2] 组件初始化完成（组合模式+回调解耦+参数精简）")

    # ========== 公共API（保持不变）==========

    def get_latest_point_data(self, key):
        """从数据库获取指定key的最新测点数据（带缓存优化）

        Args:
            key: 测点key

        Returns:
            dict: {'publish_val': val, 'ts': ts}
        """
        if self._optimization_enabled:
            return self.get_latest_point_data_optimized(key)
        else:
            return self._get_latest_point_data_original(key)

    def get_latest_point_data_optimized(self, key):
        """优化版单点查询（三级缓存架构）

        查询路径：Level 1 → Level 2 → Level 3 (DB)

        Args:
            key: 测点key

        Returns:
            dict: {'publish_val': val, 'ts': ts}
        """
        # ✅ v6.0优化：使用缓存的时间戳（强制刷新保证精度）
        now = self._ts_cache.get_now(force_refresh=True)

        # 尝试从缓存获取
        cached_result = self._cache_manager.get(key, now)
        if cached_result:
            return cached_result

        # 记录查询历史（用于预取）
        self._prefetch_manager.record_query(key)

        # 尝试智能预取
        self._prefetch_manager.try_prefetch(key)

        # 走数据库批量查询（复用v3.0逻辑）
        result = self.batch_get_latest_point_data_optimized_v3([key])
        return result.get(key, {'publish_val': '', 'ts': 0})

    def _get_latest_point_data_original(self, key):
        """原始实现（保留作为fallback）

        Args:
            key: 测点key

        Returns:
            dict: {'publish_val': val, 'ts': ts}
        """
        return self._query_engine.query_single_key_original(key)

    def batch_get_latest_point_data(self, keys):
        """批量获取多个key的最新数据（自动路由到优化版本）

        Args:
            keys: 待查询的key列表

        Returns:
            dict: {key: {'publish_val': val, 'ts': ts}}
        """
        if self._optimization_enabled:
            return self.batch_get_latest_point_data_optimized_v3(keys)
        else:
            return self._batch_get_latest_point_data_original(keys)

    def batch_get_latest_point_data_optimized_v3(self, keys):
        """✅ v3.0核心优化：三级缓存架构批量查询

        查询路径：
        Level 1 (O(1), <0.1ms) → Level 2 (O(N), 1-5ms) → Level 3 (O(M×N), 10-50ms)

        性能预期：
        - L1命中率 >80%（热点数据）
        - L2命中率 >15%（温数据）
        - L3命中率 <5%（冷数据，走数据库）
        - 平均延迟：5-20ms（对比原版50-500ms，提升10-25倍）

        Args:
            keys: 待查询的key列表

        Returns:
            dict: {key: {'publish_val': val, 'ts': ts}}
        """
        return self._query_engine.query_keys(keys)

    def batch_get_latest_point_data_optimized(self, keys):
        """优化版批量数据获取（v2.1：修复间隔显示Bug）

        核心改进（v2.1）：
        1. ✅ 延迟移除机制：key必须出现>=confidence_threshold次才确认找到
        2. ✅ 第二阶段补查：缺失率>10%时自动扩大范围重试
        3. ✅ 空值短缓存：未找到的数据仅缓存1秒（快速重试可刷新）
        4. ✅ 完整性校验：低完整度时输出告警日志

        注意：此方法保留用于向后兼容，内部委托给query_engine

        Args:
            keys: 待查询的key列表

        Returns:
            dict: {key: {'publish_val': val, 'ts': ts}}
        """
        return self._query_engine.query_keys(keys)

    def _batch_get_latest_point_data_original(self, keys):
        """原始批量查询实现（保留作为fallback）

        Args:
            keys: 待查询的key列表

        Returns:
            dict: {key: {'publish_val': val, 'ts': ts}}
        """
        return self._query_engine.query_batch_original(keys)

    # ========== 性能统计与监控（委派给PerformanceMonitor）==========

    def get_performance_stats(self):
        """获取性能统计信息（用于监控和调试）

        Returns:
            dict: 包含各级缓存命中率、查询次数等统计信息
        """
        stats = self._performance_monitor.get_stats()

        # 添加缓存大小信息
        cache_stats = self._cache_manager.get_stats()
        stats.update(cache_stats)

        return stats

    def reset_performance_stats(self):
        """重置性能统计信息"""
        self._performance_monitor.reset()

    # ========== 缓存管理（委派给CacheManager）==========

    def clear_all_caches(self):
        """清理所有缓存（线程安全版）

        清理范围：L1 + L2 + L3 + table.data_cache
        """
        self._cache_manager.clear_all()

    # ========== ✅ v5.0新增：倒排索引管理 ==========

    def invalidate_inverted_index(self):
        """✅ v5.0新增：使倒排索引失效

        调用时机：
        - 数据导入完成后
        - 数据批量删除后
        - 手动刷新数据时
        - 检测到数据不一致时

        效果：
        - 立即清除现有倒排索引
        - 下次查询时会自动触发异步重建
        - 重建期间查询会回退到原始方案（功能正常，性能稍差）
        """
        if hasattr(self, '_query_engine') and self._query_engine:
            self._query_engine.invalidate_index()
            debug_log("[DataFetcher v5.0] 倒排索引已失效（将通过异步重建恢复）")

    def get_inverted_index_stats(self):
        """✅ v5.0新增：获取倒排索引状态信息

        Returns:
            dict: 包含索引状态、性能指标等，用于监控和调试
        """
        if hasattr(self, '_query_engine') and self._query_engine:
            return self._query_engine.get_inverted_index_stats()
        return None

    def set_inverted_index_enabled(self, enabled):
        """✅ v5.0新增：启用/禁用倒排索引优化

        Args:
            enabled: bool, 是否启用

        用途：
        - 性能调试时临时关闭
        - 发现问题时快速回退
        - A/B测试对比效果
        """
        if hasattr(self, '_query_engine') and self._query_engine:
            self._query_engine.set_index_enabled(enabled)
            status = "已启用" if enabled else "已禁用"
            debug_log(f"[DataFetcher v5.0] 倒排索引优化: {status}")

    # ========== 资源管理（委派给各组件）==========

    def cleanup(self):
        """清理所有资源（线程安全版）

        执行操作：
        1. 停止后台刷新线程
        2. 关闭L2 SQLite连接
        3. 清理所有缓存
        4. ✅ v5.0新增：清理倒排索引
        """
        try:
            # 停止预取和后台刷新
            self._prefetch_manager.cleanup()

            # 清理缓存资源
            self._cache_manager.cleanup()

            # ✅ v5.0新增：清理倒排索引资源
            if hasattr(self, '_query_engine') and self._query_engine:
                self._query_engine.cleanup()

            debug_log("[DataFetcher v5.0] 资源清理完成（含倒排索引）")
        except Exception as e:
            global_logger.error(f"[DataFetcher v5.0] 资源清理失败: {e}")

    # ========== 兼容性属性访问（v4.1: 已标记为@deprecated）==========

    @property
    def _l1_cache(self):
        """⚠️ [已弃用 v4.1] 兼容性属性：访问L1缓存

        推荐使用: self._cache_manager.l1._cache
        """
        warnings.warn(
            "_l1_cache is deprecated (v4.1), use _cache_manager.l1 instead",
            DeprecationWarning,
            stacklevel=2
        )
        return self._cache_manager.l1._cache

    @property
    def _l2_conn(self):
        """⚠️ [已弃用 v4.1] 兼容性属性：访问L2 SQLite连接

        推荐使用: self._cache_manager.l2._conn
        """
        warnings.warn(
            "_l2_conn is deprecated (v4.1), use _cache_manager.l2._conn instead",
            DeprecationWarning,
            stacklevel=2
        )
        return self._cache_manager.l2._conn

    @property
    def _l2_enabled(self):
        """⚠️ [已弃用 v4.1] 兼容性属性：L2是否启用

        推荐使用: self._cache_manager.l2.is_enabled()
        """
        warnings.warn(
            "_l2_enabled is deprecated (v4.1), use _cache_manager.l2.is_enabled() instead",
            DeprecationWarning,
            stacklevel=2
        )
        return self._cache_manager.l2.is_enabled()

    @property
    def _l3_cache(self):
        """⚠️ [已弃用 v4.1] 兼容性属性：访问L3缓存

        推荐使用: self._cache_manager.l3._cache
        """
        warnings.warn(
            "_l3_cache is deprecated (v4.1), use _cache_manager.l3 instead",
            DeprecationWarning,
            stacklevel=2
        )
        return self._cache_manager.l3._cache

    @property
    def _stats(self):
        """⚠️ [已弃用 v4.1] 兼容性属性：访问性能统计

        推荐使用: self._performance_monitor.get_stats()
        """
        warnings.warn(
            "_stats is deprecated (v4.1), use _performance_monitor.get_stats() instead",
            DeprecationWarning,
            stacklevel=2
        )
        return self._performance_monitor._stats

    @property
    def _cache_lock(self):
        """⚠️ [已弃用 v4.1] 兼容性属性：访问缓存锁

        推荐使用: self._cache_manager._lock
        """
        warnings.warn(
            "_cache_lock is deprecated (v4.1), use _cache_manager._lock instead",
            DeprecationWarning,
            stacklevel=2
        )
        return self._cache_manager._lock

    @property
    def _query_history(self):
        """⚠️ [已弃用 v4.1] 兼容性属性：访问查询历史

        推荐使用: self._prefetch_manager.query_history
        """
        warnings.warn(
            "_query_history is deprecated (v4.1), use _prefetch_manager.query_history instead",
            DeprecationWarning,
            stacklevel=2
        )
        return self._prefetch_manager.query_history

    @property
    def _avg_match_rate(self):
        """⚠️ [已弃用 v4.1] 兼容性属性：访问平均匹配率

        推荐使用: self._query_engine.avg_match_rate
        """
        warnings.warn(
            "_avg_match_rate is deprecated (v4.1), use _query_engine.avg_match_rate instead",
            DeprecationWarning,
            stacklevel=2
        )
        return self._query_engine.avg_match_rate

    @_avg_match_rate.setter
    def _avg_match_rate(self, value):
        """⚠️ [已弃用 v4.1] 兼容性属性：设置平均匹配率"""
        warnings.warn(
            "_avg_match_rate is deprecated (v4.1), use _query_engine.avg_match_rate instead",
            DeprecationWarning,
            stacklevel=2
        )
        self._query_engine.avg_match_rate = value

    @property
    def _prefetching(self):
        """⚠️ [已弃用 v4.1] 兼容性属性：是否正在预取

        推荐使用: self._prefetch_manager.prefetching
        """
        warnings.warn(
            "_prefetching is deprecated (v4.1), use _prefetch_manager.prefetching instead",
            DeprecationWarning,
            stacklevel=2
        )
        return self._prefetch_manager.prefetching

    @_prefetching.setter
    def _prefetching(self, value):
        """⚠️ [已弃用 v4.1] 兼容性属性：设置预取状态"""
        warnings.warn(
            "_prefetching is deprecated (v4.1), use _prefetch_manager.prefetching instead",
            DeprecationWarning,
            stacklevel=2
        )
        self._prefetch_manager.prefetching = value

    @property
    def _stop_refresh(self):
        """⚠️ [已弃用 v4.1] 兼容性属性：停止刷新事件

        推荐使用: self._prefetch_manager.stop_refresh
        """
        warnings.warn(
            "_stop_refresh is deprecated (v4.1), use _prefetch_manager.stop_refresh instead",
            DeprecationWarning,
            stacklevel=2
        )
        return self._prefetch_manager.stop_refresh

    @property
    def _refresh_thread(self):
        """⚠️ [已弃用 v4.1] 兼容性属性：后台刷新线程

        推荐使用: self._prefetch_manager.refresh_thread
        """
        warnings.warn(
            "_refresh_thread is deprecated (v4.1), use _prefetch_manager.refresh_thread instead",
            DeprecationWarning,
            stacklevel=2
        )
        return self._prefetch_manager.refresh_thread

    # ========== 兼容性方法（v4.1: 已标记为@deprecated）==========

    def _check_l1_cache(self, key, now):
        """⚠️ [已弃用 v4.1] 检查Level 1缓存（兼容性方法）

        推荐使用: self._cache_manager.check_l1_only(key, now)
        """
        warnings.warn(
            "_check_l1_cache() is deprecated (v4.1), use _cache_manager.check_l1_only() instead",
            DeprecationWarning,
            stacklevel=2
        )
        return self._cache_manager.check_l1_only(key, now)

    def _update_l1_cache(self, key, val, ts, now):
        """⚠️ [已弃用 v4.1] 更新Level 1缓存（兼容性方法）

        推荐使用: self._cache_manager.update_l1_only(key, val, ts, now)
        """
        warnings.warn(
            "_update_l1_cache() is deprecated (v4.1), use _cache_manager.update_l1_only() instead",
            DeprecationWarning,
            stacklevel=2
        )
        self._cache_manager.update_l1_only(key, val, ts, now)

    def _get_l2_cache_key(self, key):
        """⚠️ [已弃用 v4.1] 生成Level 2缓存键（兼容性方法）

        推荐使用: self._cache_manager.get_cache_key(key)
        """
        warnings.warn(
            "_get_l2_cache_key() is deprecated (v4.1), use _cache_manager.get_cache_key() instead",
            DeprecationWarning,
            stacklevel=2
        )
        return self._cache_manager.get_cache_key(key)

    def _check_l2_cache(self, cache_key, now):
        """⚠️ [已弃用 v4.1] 检查Level 2缓存（兼容性方法）

        推荐使用: self._cache_manager.l2.get(cache_key, now)
        """
        warnings.warn(
            "_check_l2_cache() is deprecated (v4.1), use _cache_manager.l2.get() instead",
            DeprecationWarning,
            stacklevel=2
        )
        return self._cache_manager.l2.get(cache_key, now)

    def _update_l2_cache(self, cache_key, val, ts, now):
        """⚠️ [已弃用 v4.1] 更新Level 2缓存（兼容性方法）

        推荐使用: self._cache_manager.l2.set(cache_key, val, ts, now)
        """
        warnings.warn(
            "_update_l2_cache() is deprecated (v4.1), use _cache_manager.l2.set() instead",
            DeprecationWarning,
            stacklevel=2
        )
        self._cache_manager.l2.set(cache_key, val, ts, now)

    def _update_l3_cache(self, key, val, ts, now):
        """⚠️ [已弃用 v4.1] 更新Level 3缓存（兼容性方法）

        推荐使用: 通过CacheManager统一接口操作
        """
        warnings.warn(
            "_update_l3_cache() is deprecated (v4.1), use CacheManager unified API instead",
            DeprecationWarning,
            stacklevel=2
        )
        cache_key = self._cache_manager.get_cache_key(key)
        self._cache_manager.l3.set(cache_key, val, ts, now)

    def _try_prefetch(self, key):
        """⚠️ [已弃用 v4.1] 智能预取（兼容性方法）

        推荐使用: self._prefetch_manager.try_prefetch(key)
        """
        warnings.warn(
            "_try_prefetch() is deprecated (v4.1), use _prefetch_manager.try_prefetch() instead",
            DeprecationWarning,
            stacklevel=2
        )
        self._prefetch_manager.try_prefetch(key)

    def _query_from_database_v3(self, keys, now):
        """⚠️ [已弃用 v4.1] 从数据库查询（兼容性方法）

        推荐使用: self._query_engine._execute_database_query(keys, now)
        """
        warnings.warn(
            "_query_from_database_v3() is deprecated (v4.1), use _query_engine API instead",
            DeprecationWarning,
            stacklevel=2
        )
        return self._query_engine._execute_database_query(keys, now)

    def _start_background_refresh(self):
        """⚠️ [已弃用 v4.1] 启动后台刷新线程（兼容性方法，已自动启动）

        此方法已无实际作用，后台线程在PrefetchManager初始化时自动启动。
        """
        warnings.warn(
            "_start_background_refresh() is deprecated (v4.1) and has no effect",
            DeprecationWarning,
            stacklevel=2
        )
        pass  # 已在PrefetchManager.__init__中自动启动

    def _refresh_l2_cache(self):
        """⚠️ [已弃用 v4.1] 刷新L2缓存（兼容性方法）

        推荐使用: self._prefetch_manager._refresh_l2_cache()
        """
        warnings.warn(
            "_refresh_l2_cache() is deprecated (v4.1), use _prefetch_manager._refresh_l2_cache() instead",
            DeprecationWarning,
            stacklevel=2
        )
        self._prefetch_manager._refresh_l2_cache()

    def _enforce_l2_capacity_limit(self):
        """⚠️ [已弃用 v4.1] 强制执行L2容量限制（兼容性方法）

        推荐使用: self._cache_manager.l2._enforce_capacity_limit()
        """
        warnings.warn(
            "_enforce_l2_capacity_limit() is deprecated (v4.1), use _cache_manager.l2._enforce_capacity_limit() instead",
            DeprecationWarning,
            stacklevel=2
        )
        self._cache_manager.l2._enforce_capacity_limit()
