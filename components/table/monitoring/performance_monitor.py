from typing import Dict, Any


class PerformanceMonitor:
    """性能监控器 - 收集和统计查询性能数据

    职责：
    1. 记录各级缓存的命中/未命中次数
    2. 计算命中率等衍生指标
    3. 提供性能统计信息供监控使用
    4. 日志采样控制（v4.1新增）
    5. ✅ v5.0新增：倒排索引性能统计

    v4.1 改进：
    - 添加日志采样机制，减少高频输出
    - 支持配置采样率

    v5.0 新增：
    - 倒排索引命中/未命中统计
    - 索引构建次数和耗时统计
    - 索引优化效果量化指标
    """

    def __init__(self, log_sample_rate: int = 10):
        """
        Args:
            log_sample_rate: 日志采样率（每N次记录1次，默认10）
        """
        self._stats = {
            'l1_hits': 0,
            'l1_misses': 0,
            'l2_hits': 0,
            'l2_misses': 0,
            'db_queries': 0,
            'total_queries': 0,
            'cache_upgrade_count': 0,

            # ✅ v5.0新增：倒排索引统计
            'index_hits': 0,
            'index_misses': 0,
            'index_build_count': 0,
            'index_build_time_ms': 0,
            'index_last_build_time_ms': 0
        }

        # ✅ v4.1: 日志采样控制
        self._log_sample_rate = log_sample_rate
        self._log_counter = 0

    def record_l1_hit(self):
        """记录L1缓存命中"""
        self._stats['l1_hits'] += 1

    def record_l1_miss(self):
        """记录L1缓存未命中"""
        self._stats['l1_misses'] += 1

    def record_db_query(self):
        """记录数据库查询"""
        self._stats['db_queries'] += 1

    def record_total_query(self):
        """记录总查询次数"""
        self._stats['total_queries'] += 1

    # ========== ✅ v5.0新增：倒排索引统计方法 ==========

    def record_index_hit(self):
        """✅ v5.0新增：记录倒排索引命中"""
        self._stats['index_hits'] += 1

    def record_index_miss(self):
        """✅ v5.0新增：记录倒排索引未命中"""
        self._stats['index_misses'] += 1

    def record_index_build(self, build_time_ms: float):
        """✅ v5.0新增：记录倒排索引构建事件

        Args:
            build_time_ms: 索引构建耗时（毫秒）
        """
        self._stats['index_build_count'] += 1
        self._stats['index_build_time_ms'] += build_time_ms
        self._stats['index_last_build_time_ms'] = build_time_ms

    def should_log(self) -> bool:
        """✅ v4.1: 判断是否应该输出日志（采样）

        Returns:
            bool: True表示本次应该记录日志
        """
        self._log_counter += 1
        return self._log_counter % self._log_sample_rate == 0

    def reset(self):
        """重置所有统计信息"""
        self._stats = {
            'l1_hits': 0,
            'l1_misses': 0,
            'l2_hits': 0,
            'l2_misses': 0,
            'db_queries': 0,
            'total_queries': 0,
            'cache_upgrade_count': 0,

            # ✅ v5.0新增：倒排索引统计
            'index_hits': 0,
            'index_misses': 0,
            'index_build_count': 0,
            'index_build_time_ms': 0,
            'index_last_build_time_ms': 0
        }
        # 重置日志计数器
        self._log_counter = 0
