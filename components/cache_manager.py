"""缓存管理器（从 RealtimeUpdater 中提取）

职责：
1. 统一管理各种LRU缓存（数据缓存、格式化缓存、列映射缓存）
2. 提供带大小限制的缓存访问接口
3. 实现缓存失效策略

设计原则：
- 单一职责：只负责缓存管理
- 通用性：提供可复用的LRU基类
- 性能优先：所有操作O(1)时间复杂度
"""
from collections import OrderedDict


class LRUCache:
    """通用LRU缓存实现（最近最少使用淘汰策略）

    特性：
    - O(1) 时间复杂度的 get/set 操作
    - 自动淘汰最久未使用的条目
    - 支持自定义最大容量
    - 线程安全（单线程环境）

    使用示例：
        cache = LRUCache(max_size=1000)
        cache.set('key1', 'value1')
        value = cache.get('key1')  # 返回 'value1'，并将key1移到末尾
        cache.clear()  # 清空所有缓存
    """

    def __init__(self, max_size=1000):
        """
        初始化LRU缓存

        Args:
            max_size: int, 缓存最大容量（超过时自动淘汰最旧条目）
        """
        self._cache = OrderedDict()
        self._max_size = max_size

    def get(self, key):
        """获取缓存值（如果存在则标记为最近使用）

        Args:
            key: 缓存键

        Returns:
            缓存值，如果不存在则返回 None
        """
        if key in self._cache:
            self._cache.move_to_end(key)  # 移动到末尾（标记为最近使用）
            return self._cache[key]
        return None

    def set(self, key, value):
        """设置缓存值（自动处理淘汰）

        如果键已存在：更新值并移动到末尾
        如果键不存在：新增条目，必要时淘汰最旧的条目

        Args:
            key: 缓存键
            value: 缓存值
        """
        if key in self._cache:
            self._cache.move_to_end(key)
        else:
            if len(self._cache) >= self._max_size:
                self._cache.popitem(last=False)  # 淘汰第一个元素（最旧）
        self._cache[key] = value

    def contains(self, key):
        """检查键是否存在（不影响访问顺序）

        Args:
            key: 缓存键

        Returns:
            bool: True 如果存在
        """
        return key in self._cache

    def clear(self):
        """清空所有缓存"""
        self._cache.clear()

    @property
    def size(self):
        """当前缓存条目数"""
        return len(self._cache)

    @property
    def max_size(self):
        """最大容量"""
        return self._max_size


class CacheManager:
    """统一缓存管理器（✅ 从 RealtimeUpdater 提取的独立职责）

    管理的缓存类型：
    1. 数据缓存 (last_update_data) - 最近更新的测点数据
    2. 格式化缓存 (format_cache) - 时间戳/值的格式化结果
    3. 列映射缓存 (column_mapping_cache) - 表格列名到字段的映射

    设计优势：
    - 统一管理所有缓存，便于监控和调试
    - 集中控制缓存策略和大小限制
    - 提供批量清理接口
    """

    def __init__(self, data_merge_manager, data_formatter):
        """
        初始化缓存管理器

        Args:
            data_merge_manager: DataMergeManager 数据合并器实例
            data_formatter: DataFormatter 数据格式化器实例
        """
        self.data_merge = data_merge_manager
        self.formatter = data_formatter

        # 各种专用缓存实例
        self._data_cache = LRUCache(max_size=2000)       # 数据缓存（测点最新数据）
        self._format_cache = LRUCache(max_size=2000)     # 格式化缓存（格式化结果）
        self._column_mapping_cache = None                 # 列映射缓存（None表示未初始化）
        self._cached_table_type = None                    # 表格类型缓存

    # ========== 数据缓存 API ==========

    def update_data_cache(self, key, data):
        """更新数据缓存（LRU策略）

        Args:
            key: 测点标识符
            data: 最新的变更数据
        """
        self._data_cache.set(key, data)

    def get_data_from_cache(self, key):
        """从数据缓存获取值

        Args:
            key: 测点标识符

        Returns:
            缓存的数据，如果不存在则返回 None
        """
        return self._data_cache.get(key)

    @property
    def data_cache_size(self):
        """数据缓存的当前条目数"""
        return self._data_cache.size

    # ========== 格式化缓存 API ==========

    def format_timestamp_cached(self, timestamp_value, format_str=None):
        """时间戳格式化（带缓存优化）

        Args:
            timestamp_value: 时间戳值（可以是datetime、float或字符串）
            format_str: 可选的格式字符串

        Returns:
            str: 格式化后的时间戳字符串
        """
        if not timestamp_value or str(timestamp_value).strip() == '':
            return '--'

        cache_key = f"ts_{timestamp_value}_{format_str}"
        cached_result = self._format_cache.get(cache_key)
        if cached_result is not None:
            return cached_result

        try:
            # ✅ 修复：format_timestamp() 只接受1个参数（timestamp），不支持format_str
            result = self.formatter.format_timestamp(timestamp_value)
            self._format_cache.set(cache_key, result)
            return result
        except Exception as e:
            # ✅ 新增：输出详细错误信息（便于定位根因）
            debug_log(
                f"⚠️ [CacheManager] 时间戳格式化异常: "
                f"输入={timestamp_value} (类型={type(timestamp_value).__name__}), "
                f"错误={e}"
            )
            return str(timestamp_value) if timestamp_value else '--'

    def format_value_cached(self, value, field_name='', table_type='normal'):
        """值格式化（带缓存优化）

        Args:
            value: 要格式化的值
            field_name: 字段名称（用于确定格式化规则）
            table_type: 表格类型（影响显示格式）

        Returns:
            格式化后的字符串
        """
        if value is None:
            return '--'

        cache_key = f"val_{value}_{field_name}_{table_type}"
        cached_result = self._format_cache.get(cache_key)
        if cached_result is not None:
            return cached_result

        try:
            result = self.formatter.format_display_value(value, field_name, table_type)
            self._format_cache.set(cache_key, result)
            return result
        except Exception:
            return str(value) if value is not None else '--'

    def invalidate_format_cache(self):
        """清除格式化缓存（当显示配置改变时调用）"""
        self._format_cache.clear()
        from utils.logger import debug_log
        debug_log("[CacheManager] 格式化缓存已清除")

    # ========== 列映射缓存 API ==========

    def get_column_mapping(self):
        """获取列名→字段名的映射（带缓存）

        Returns:
            dict: {列索引: 字段名} 或 {列标题: 字段名}
        """
        if self._column_mapping_cache is not None and self._cached_table_type == getattr(
            self.formatter, '_current_table_type', None
        ):
            return self._column_mapping_cache

        try:
            mapping = self.formatter.get_column_mapping()
            self._column_mapping_cache = mapping
            self._cached_table_type = getattr(self.formatter, '_current_table_type', None)
            return mapping
        except Exception as e:
            from utils.logger import debug_log
            debug_log(f"[CacheManager] 获取列映射失败: {e}")
            return {}

    def invalidate_column_mapping_cache(self):
        """清除列映射缓存（当表格结构变化时调用）"""
        self._column_mapping_cache = None
        self._cached_table_type = None
        from utils.logger import debug_log
        debug_log("[CacheManager] 列映射缓存已清除")

    # ========== 批量操作 ==========

    def clear_all_caches(self):
        """清除所有缓存（用于重置或测试）"""
        self._data_cache.clear()
        self._format_cache.clear()
        self.invalidate_column_mapping_cache()

        from utils.logger import debug_log
        debug_log("[CacheManager] ✅ 所有缓存已清除")

    def get_cache_stats(self):
        """获取缓存统计信息（用于调试和监控）

        Returns:
            dict: 包含各缓存大小的统计信息
        """
        return {
            'data_cache': {
                'size': self._data_cache.size,
                'max_size': self._data_cache.max_size,
                'usage_percent': round(self._data_cache.size / self._data_cache.max_size * 100, 1)
            },
            'format_cache': {
                'size': self._format_cache.size,
                'max_size': self._format_cache.max_size,
                'usage_percent': round(self._format_cache.size / self._format_cache.max_size * 100, 1)
            },
            'column_mapping_cache': 'initialized' if self._column_mapping_cache else 'not_initialized'
        }
