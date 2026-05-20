import time
import threading
from collections import deque, Counter
from utils.db_manager import global_db_manager
from utils.logger import debug_log, global_logger
from utils.timestamp_cache import global_timestamp_cache
from components.table.cache.cache_manager import CacheManager
from typing import Callable, Optional, List, Dict, Any


class PrefetchManager:
    """预取与后台刷新管理器

    职责：
    1. 基于访问模式的智能预取
    2. 后台线程定期刷新L2缓存
    3. 初始预热机制
    4. 资源生命周期管理

    特性：
    - 分析查询历史，预测可能需要的key
    - 使用PyQt6 QThreadPool执行异步预取
    - 每10秒自动刷新L2缓存，提前预热热点数据
    - 系统启动5秒后执行首次全量预热

    设计改进（v4.1）：
    - 使用回调函数解耦与DataFetcher的依赖
    - 支持依赖注入，便于单元测试
    """

    def __init__(
        self,
        cache_manager: CacheManager,
        query_callback: Optional[Callable[[List], Dict[str, Any]]] = None
    ):
        """
        Args:
            cache_manager: CacheManager实例（用于刷新L2缓存和获取table对象）
            query_callback: 查询回调函数（用于异步预取，签名: func(keys) -> dict）

        设计说明（v4.2）：
        - table对象统一从cache_manager获取，避免参数传递不一致
        - 使用回调函数解耦与DataFetcher的依赖，便于单元测试
        """
        self.cache_manager = cache_manager
        self._query_callback = query_callback  # ✅ v4.1: 使用回调函数替代直接依赖

        # ✅ v4.2: 统一从cache_manager获取table对象，避免参数不一致
        self._table = getattr(cache_manager, 'table', None)

        # 查询历史和预取配置
        self.query_history = deque(maxlen=1000)
        self.prefetch_threshold = 3  # 最少历史记录数才触发预取
        self.prefetching = False  # 防止并发预取

        # 后台刷新线程控制
        self.refresh_thread = None
        self.stop_refresh = threading.Event()
        self.refresh_interval = 10  # 刷新间隔（秒）

        # ✅ v6.2新增：时间戳缓存器（后台线程可使用普通模式）
        self._ts_cache = global_timestamp_cache

        # 启动后台刷新线程
        self._start_background_refresh()

    def try_prefetch(self, key):
        """智能预取（基于访问模式预测）

        分析最近的查询历史，找出与当前key经常一起访问的其他key，
        并异步预加载这些key的数据到缓存中。

        Args:
            key: 当前查询的key
        """
        # 检查是否有足够的历史记录
        if len(self.query_history) < self.prefetch_threshold:
            return

        # 防止并发预取
        if self.prefetching:
            return

        # 检查是否有查询回调
        if not self._query_callback:
            return  # 无回调则跳过预取

        # 获取最近10次查询
        recent_queries = [k for k, t in list(self.query_history)[-10:]]

        # 统计共现频率
        co_occurrence = Counter()
        for i, qk in enumerate(recent_queries[:-1]):
            if recent_queries[i+1] == key or qk == key:
                co_occurrence[recent_queries[i]] += 1
                if i+1 < len(recent_queries):
                    co_occurrence[recent_queries[i+1]] += 1

        # 选择top 3候选key（排除当前key）
        prefetch_candidates = [k for k, _ in co_occurrence.most_common(3)]
        prefetch_candidates = [k for k in prefetch_candidates if k != key]

        # 异步执行预取
        if prefetch_candidates:
            self.prefetching = True

            # 使用闭包捕获回调函数和候选keys
            candidates_to_fetch = prefetch_candidates[:]
            callback = self._query_callback

            def do_prefetch():
                try:
                    callback(candidates_to_fetch)  # ✅ v4.1: 通过回调执行查询
                finally:
                    self.prefetching = False

            # 使用PyQt6线程池（优雅降级）
            try:
                from PyQt6.QtCore import QRunnable, QThreadPool
            except ImportError:
                debug_log("[PrefetchManager] PyQt6不可用，跳过预取功能")
                self.prefetching = False
                return

            class PrefetchTask(QRunnable):
                def __init__(self, func):
                    super().__init__()
                    self.func = func

                def run(self):
                    self.func()

            QThreadPool.globalInstance().start(PrefetchTask(do_prefetch))

    def record_query(self, key):
        """记录查询历史

        Args:
            key: 查询的key
        """
        self.query_history.append((key, self._ts_cache.get_now()))

    def _start_background_refresh(self):
        """启动后台预聚合线程（定期刷新L2缓存）

        每 refresh_interval 秒从数据库预聚合最新数据写入L2缓存，
        提前预热缓存以提升查询命中率。
        """
        def refresh_task():
            while not self.stop_refresh.is_set():
                try:
                    time.sleep(self.refresh_interval)
                    if not self.stop_refresh.is_set():
                        self._refresh_l2_cache()
                except Exception as e:
                    global_logger.error(f"L2缓存刷新线程异常: {e}")
                    time.sleep(5)  # 异常后等待5秒再重试

        self.refresh_thread = threading.Thread(
            target=refresh_task,
            daemon=True,
            name='L2CacheRefresh'
        )
        self.refresh_thread.start()
        debug_log("[PrefetchManager] 后台L2缓存刷新线程已启动")

        # 启动初始预热机制（延迟5秒执行首次全量刷新，避免影响系统启动速度）
        def initial_warmup():
            try:
                time.sleep(5)  # 等待系统稳定
                if not self.stop_refresh.is_set():
                    debug_log("[PrefetchManager] 开始初始缓存预热...")
                    self._refresh_l2_cache()
                    debug_log("[PrefetchManager] 初始缓存预热完成")
            except Exception as e:
                global_logger.error(f"[PrefetchManager] 初始预热失败: {e}")

        warmup_thread = threading.Thread(
            target=initial_warmup,
            daemon=True,
            name='CacheWarmup'
        )
        warmup_thread.start()

    def _refresh_l2_cache(self):
        """后台刷新L2缓存

        工作流程：
        1. 从数据库获取最近100条消息（无需锁）
        2. 聚合每个key的最新值（无需锁，纯CPU操作）
        3. 加锁写入L2缓存（需要锁保证线程安全）
        4. 执行容量限制检查
        """
        try:
            # 检查L2是否可用
            if not self.cache_manager.l2.is_enabled() or not self.cache_manager.l2._conn:
                return

            # ✅ v6.2优化：后台线程使用普通缓存模式
            now = self._ts_cache.get_now()

            # 获取table对象
            table = self._table
            if not table:
                return

            # 阶段1：从数据库获取消息（无需加锁，DB查询本身有连接池保护）
            messages = global_db_manager.get_messages(
                table.tab_title,
                table.file_name,
                limit=100
            )

            if not messages:
                return

            # 阶段2：聚合最新值（无需加锁，纯CPU操作）
            latest_values = {}
            for msg in reversed(messages):  # 已按时间倒序
                try:
                    message_data = msg.get('message', {})
                    if 'data' not in message_data or 'devs' not in message_data['data']:
                        continue

                    for dev in message_data['data']['devs']:
                        for point in dev.get('points', []):
                            key = point.get('key', '')
                            if key and key not in latest_values:
                                latest_values[key] = {
                                    'val': point.get('val', ''),
                                    'ts': point.get('ts', 0)
                                }
                except Exception:
                    continue

            # 阶段3-4：批量写入L2缓存（需要锁保护）
            if latest_values:
                batch_data = []
                for key, data in latest_values.items():
                    cache_key = self.cache_manager.get_cache_key(key)
                    batch_data.append((cache_key, data['val'], data['ts']))

                # 调用L2的批量写入方法（内部会处理锁和容量限制）
                self.cache_manager.l2.batch_set(batch_data, now)

                debug_log(
                    f"[PrefetchManager] L2缓存后台刷新完成: "
                    f"新增/更新 {len(latest_values)} 个key"
                )

        except Exception as e:
            global_logger.error(f"[PrefetchManager] L2缓存刷新失败: {e}")

    def cleanup(self):
        """清理资源（停止后台线程等）"""
        try:
            # 停止后台刷新线程
            if hasattr(self, 'stop_refresh'):
                self.stop_refresh.set()

            if hasattr(self, 'refresh_thread') and self.refresh_thread:
                self.refresh_thread.join(timeout=2)
                self.refresh_thread = None

            debug_log("[PrefetchManager] 资源清理完成（后台线程已停止）")
        except Exception as e:
            global_logger.error(f"[PrefetchManager] 资源清理失败: {e}")
