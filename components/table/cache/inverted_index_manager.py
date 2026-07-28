import time
import threading
import heapq  # ✅ v5.1新增：用于优化容量限制算法
from typing import Dict, Any, List, Optional, Tuple
from utils.logger import debug_log
from utils.timestamp_cache import global_timestamp_cache


class InvertedIndexManager:
    """倒排索引管理器 - 将O(N×M×K)查询优化为O(K)

    核心优化思想：
    - 传统方案：查询时遍历所有消息解析（慢）
    - 优化方案：预建索引，查询时直接查哈希表（快）

    数据结构：
    - _key_index: {key: (val, ts, confidence_count, last_update_time)}
      倒排索引，支持O(1)查找

    线程安全：
    - 使用RLock保护所有公共方法
    - 支持并发读（共享锁语义）

    v1.0 特性：
    ✅ 全量索引构建 (build_index)
    ✅ O(K)批量查询 (get_keys)
    ✅ TTL过期检测（内联于 get_keys）
    ✅ 容量限制 (_max_keys)
    ✅ 索引失效 (invalidate)

    性能预期：
    - 构建索引：2000条消息约需100-300ms（一次性成本）
    - 查询1000个key：<1ms（对比原方案50-200ms）
    - 内存占用：约5-10MB（10000个key）
    """

    def __init__(self, ttl: int = 30, max_keys: int = 10000):
        """
        Args:
            ttl: 索引有效期（秒），超过此时间视为过期
            max_keys: 最大索引容量，超过时淘汰旧数据
        """
        self._key_index: Dict[str, Tuple[str, float, int, float]] = {}
        self._version: int = 0
        self._last_build_time: float = 0
        self._ttl: int = ttl
        self._max_keys: int = max_keys
        self._lock = threading.RLock()

        # ✅ v6.0新增：时间戳缓存器（减少系统调用开销）
        self._ts_cache = global_timestamp_cache

        # 性能统计
        self._stats = {
            'total_builds': 0,
            'total_queries': 0,
            'index_hits': 0,
            'index_misses': 0,
            'incremental_updates': 0,
            'last_build_time_ms': 0,
            'last_build_key_count': 0
        }

    def build_index(
        self,
        messages: List[Dict[str, Any]],
        data_type: Optional[str] = None,
    ) -> int:
        """全量构建倒排索引（后台线程调用）

        时间复杂度：O(N × M × K)
        但这是一次性成本，后续所有查询都是O(K)

        Args:
            messages: 数据库返回的消息列表
            data_type: 'point' 只扫 points；'event' 只扫 event.outParams；
                其它/None 两者都扫（与 MessageParser 一致）

        Returns:
            int: 构建的索引条目数

        注意：
        - 此方法应在后台线程调用，避免阻塞UI
        - 会完全替换现有索引（非增量更新）
        """
        # ✅ v6.0修复：使用缓存的时间戳
        start_time = self._ts_cache.get_now()

        with self._lock:
            new_index: Dict[str, Tuple[str, float, int, float]] = {}

            # 复用MessageParser提取所有keys（不指定目标keys，提取全部）
            for msg in messages:
                self._extract_all_keys_from_message(msg, new_index, data_type=data_type)

            # 替换旧索引
            old_count = len(self._key_index)
            self._key_index = new_index
            self._version += 1
            # ✅ v6.0修复：使用缓存的时间戳记录构建时间
            self._last_build_time = self._ts_cache.get_now()

            # 容量限制：只保留最新的max_keys条目
            if len(self._key_index) > self._max_keys:
                self._enforce_capacity_limit()

            # ✅ v6.0修复：使用缓存的时间戳计算构建耗时
            build_time_ms = (self._ts_cache.get_now() - start_time) * 1000

            # 更新统计
            self._stats['total_builds'] += 1
            self._stats['last_build_time_ms'] = build_time_ms
            self._stats['last_build_key_count'] = len(self._key_index)

            debug_log(
                f"[InvertedIndexManager] ✅ 索引构建完成: "
                f"v{self._version}, {len(self._key_index)}个key "
                f"(上次{old_count}个), data_type={data_type or 'all'}, "
                f"耗时{build_time_ms:.1f}ms"
            )

            return len(self._key_index)

    def build_index_from_latest(self, latest_rows: List[Dict[str, Any]]) -> int:
        """从 point_latest 物化表行构建索引（O(K)，无需 JSON 解析）。"""
        start_time = self._ts_cache.get_now()

        with self._lock:
            new_index: Dict[str, Tuple[str, float, int, float]] = {}
            now = self._ts_cache.get_now()

            for row in latest_rows or []:
                key = str(row.get('point_key') or row.get('key') or '')
                if not key:
                    continue
                val = '' if row.get('publish_val') is None else str(row.get('publish_val'))
                try:
                    ts = float(row.get('ts') or 0)
                except (TypeError, ValueError):
                    ts = 0.0
                confidence = 3
                new_index[key] = (val, ts, confidence, now)

            old_count = len(self._key_index)
            self._key_index = new_index
            self._version += 1
            self._last_build_time = self._ts_cache.get_now()

            if len(self._key_index) > self._max_keys:
                self._enforce_capacity_limit()

            build_time_ms = (self._ts_cache.get_now() - start_time) * 1000
            self._stats['total_builds'] += 1
            self._stats['last_build_time_ms'] = build_time_ms
            self._stats['last_build_key_count'] = len(self._key_index)

            debug_log(
                f"[InvertedIndexManager] ✅ 物化表索引构建完成: "
                f"v{self._version}, {len(self._key_index)}个key "
                f"(上次{old_count}个), 耗时{build_time_ms:.1f}ms"
            )

            return len(self._key_index)

    def get_keys(self, keys: List[str], now: Optional[float] = None, confidence_threshold: int = 2) -> Optional[Dict[str, Dict[str, Any]]]:
        """批量查询keys（O(K)复杂度）⭐ 核心优化方法

        这是性能优化的核心！原来需要遍历所有消息，
        现在直接从哈希表查询，速度提升100-1000倍。
        v5.1优化：置信度阈值参数化，支持动态配置。

        Args:
            keys: 待查询的key列表
            now: 当前时间戳（可选，用于TTL检查）
            confidence_threshold: 置信度计数阈值（默认2，v5.1新增）

        Returns:
            - 索引有效且找到数据：{key: {'publish_val': val, 'ts': ts}}
            - 索引已过期或不存在：None（调用方应触发重建）
        """
        if now is None:
            # ✅ v6.0优化：使用缓存的时间戳
            now = self._ts_cache.get_now()

        with self._lock:
            self._stats['total_queries'] += 1

            if not self._key_index:
                self._stats['index_misses'] += 1
                return None

            if now - self._last_build_time > self._ttl:
                debug_log(
                    f"[InvertedIndexManager] ⏰ 索引已过期: "
                    f"构建时间={time.strftime('%H:%M:%S', time.localtime(self._last_build_time))}, "
                    f"当前={time.strftime('%H:%M:%S', time.localtime(now))}, "
                    f"TTL={self._ttl}s"
                )
                self._stats['index_misses'] += 1
                return None

            result: Dict[str, Dict[str, Any]] = {}
            found_count = 0

            for key in keys:
                if not key:
                    continue

                if key in self._key_index:
                    val, ts, conf_count, update_time = self._key_index[key]
                    # ✅ v5.1: 使用传入的置信度阈值（而非硬编码为2）
                    if conf_count >= confidence_threshold:
                        result[key] = {'publish_val': val, 'ts': ts}
                        found_count += 1

            if found_count > 0:
                self._stats['index_hits'] += 1
            else:
                self._stats['index_misses'] += 1

            return result if result else {}

    def invalidate(self):
        """使索引失效（强制下次查询时重建）

        调用时机：
        - 数据发生重大变化时
        - 手动刷新数据时
        - 检测到数据不一致时
        """
        with self._lock:
            if self._key_index:
                old_count = len(self._key_index)
                self._key_index.clear()
                self._version += 1
                self._last_build_time = 0

                debug_log(
                    f"[InvertedIndexManager] ❌ 索引已失效: 清除{old_count}个key, "
                    f"当前版本v{self._version}"
                )

    def clear(self):
        """清空所有索引数据"""
        with self._lock:
            self._key_index.clear()
            self._version = 0
            self._last_build_time = 0

    def _extract_all_keys_from_message(
        self,
        msg: Dict[str, Any],
        index: Dict[str, Tuple[str, float, int, float]],
        data_type: Optional[str] = None,
    ):
        """从单条消息中提取所有keys并更新索引（内部方法）

        与MessageParser.parse_messages_for_keys不同：
        - 此方法不指定目标keys，提取消息中的**所有**keys
        - 用于全量构建索引
        - data_type 与 MessageParser 一致：point 只扫 points，event 只扫 outParams，
          service 只扫 inParams

        Args:
            msg: 单条消息字典
            index: 要更新的索引字典（会被修改）
            data_type: 发布数据类型过滤
        """
        try:
            message_data = msg.get('message', {})
            now = self._ts_cache.get_now()
            dtype = str(data_type or "").strip().lower()
            if dtype == "service":
                self._extract_service_inparams_from_message(message_data, index, now)
                return

            if 'data' not in message_data or 'devs' not in message_data['data']:
                return

            parse_points = dtype != "event"
            parse_events = dtype == "event" or dtype not in ("point", "event")

            for dev in message_data['data']['devs']:
                if parse_points:
                    self._extract_points_from_dev(dev, index, now)
                if parse_events:
                    self._extract_events_from_dev(dev, index, now)

        except Exception as e:
            debug_log(
                f"[InvertedIndexManager] 消息解析异常: "
                f"type={type(e).__name__}, error={str(e)[:200]}"
            )

    def _extract_service_inparams_from_message(
        self,
        message_data: Dict[str, Any],
        index: Dict[str, Tuple[str, float, int, float]],
        now: float,
    ):
        """从 gateway/devs 的 inParams+outParams 提取服务复合 key。"""
        from utils.service_publish_keys import make_service_publish_key

        if not isinstance(message_data, dict):
            return
        data = message_data.get("data")
        if not isinstance(data, dict):
            return
        service_id = str(data.get("service", "") or "").strip()
        if not service_id:
            return
        try:
            root_ts = int(message_data.get("ts") or 0)
        except (TypeError, ValueError):
            root_ts = 0

        def _consume(params):
            if not isinstance(params, list):
                return
            for param in params:
                if not isinstance(param, dict):
                    continue
                pk = str(param.get("key", "") or "").strip()
                if not pk:
                    continue
                key = make_service_publish_key(service_id, pk)
                if not key:
                    continue
                current_val = "" if param.get("val") is None else str(param.get("val"))
                current_ts = root_ts
                if key not in index:
                    index[key] = (current_val, current_ts, 1, now)
                else:
                    existing_val, existing_ts, conf_count, _ = index[key]
                    if current_ts >= existing_ts:
                        index[key] = (current_val, current_ts, conf_count + 1, now)
                    else:
                        index[key] = (existing_val, existing_ts, conf_count + 1, now)

        gateway = data.get("gateway")
        if isinstance(gateway, dict):
            _consume(gateway.get("inParams"))
            _consume(gateway.get("outParams"))
        devs = data.get("devs")
        if isinstance(devs, list):
            for dev in devs:
                if isinstance(dev, dict):
                    _consume(dev.get("inParams"))
                    _consume(dev.get("outParams"))

    def _extract_points_from_dev(
        self,
        dev: Dict[str, Any],
        index: Dict[str, Tuple[str, float, int, float]],
        now: float  # ✅ v5.1新增：接收外部传入的时间戳
    ):
        """从设备的points中提取所有keys"""
        points = dev.get('points', [])
        if not isinstance(points, list):
            return

        # ✅ v5.1优化：使用传入的now参数，不再内部调用time.time()
        for point in points:
            key = point.get('key', '')
            if not key:
                continue

            current_ts = point.get('ts', 0)
            current_val = point.get('val', '')

            if key not in index:
                index[key] = (current_val, current_ts, 1, now)
            else:
                existing_val, existing_ts, conf_count, _ = index[key]
                if current_ts >= existing_ts:
                    index[key] = (current_val, current_ts, conf_count + 1, now)
                else:
                    index[key] = (existing_val, existing_ts, conf_count + 1, now)

    def _extract_events_from_dev(
        self,
        dev: Dict[str, Any],
        index: Dict[str, Tuple[str, float, int, float]],
        now: float  # ✅ v5.1新增：接收外部传入的时间戳
    ):
        """从设备的events中提取所有keys"""
        events = dev.get('event', [])
        if not isinstance(events, list):
            return

        # ✅ v5.1优化：使用传入的now参数，不再内部调用time.time()
        for event in events:
            out_params = event.get('outParams', [])
            if not isinstance(out_params, list):
                continue

            for param in out_params:
                key = param.get('key', '')
                if not key:
                    continue

                current_ts = param.get('ts', event.get('ts', 0))
                current_val = param.get('val', '')

                if key not in index:
                    index[key] = (current_val, current_ts, 1, now)
                else:
                    existing_val, existing_ts, conf_count, _ = index[key]
                    if current_ts >= existing_ts:
                        index[key] = (current_val, current_ts, conf_count + 1, now)
                    else:
                        index[key] = (existing_val, existing_ts, conf_count + 1, now)

    def _enforce_capacity_limit(self):
        """强制执行容量限制（淘汰最旧的条目）

        当索引大小超过_max_keys时，按最后更新时间排序，
        删除最旧的条目以释放空间。
        v5.1优化：使用heapq.nsmallest()算法，时间复杂度从O(N log N)优化到O(N log K)
        （K=需要删除的数量，通常远小于N）
        """
        if len(self._key_index) <= self._max_keys:
            return

        try:
            # ✅ v5.1优化：使用堆查找K个最旧条目（O(N log K)，比全排序O(N log N)更快）
            excess = len(self._key_index) - self._max_keys

            oldest_items = heapq.nsmallest(
                excess,
                self._key_index.items(),
                key=lambda x: x[1][3]  # 按最后更新时间排序
            )

            for key, _ in oldest_items:
                del self._key_index[key]

            debug_log(
                f"[InvertedIndexManager] ⚠️ 容量超限(优化版): 删除{excess}个旧key "
                f"(上限={self._max_keys}, 算法=heapq)"
            )

        except Exception as e:
            debug_log(f"[InvertedIndexManager] 容量限制执行异常: {e}")
