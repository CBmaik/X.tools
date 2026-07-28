from utils.logger import debug_log, global_logger
from components.table.cache.cache_manager import CacheManager
from components.table.query.database_query_engine import DatabaseQueryEngine
from components.table.prefetch.prefetch_manager import PrefetchManager
from components.table.monitoring.performance_monitor import PerformanceMonitor
from utils.timestamp_cache import global_timestamp_cache
from utils.publish_scope import PublishScope
from utils import publish_read_service as publish_read


class PointsTableDataFetcher:
    """测点表格数据获取类（门面模式 - Facade Pattern）"""

    def __init__(self, table):
        """初始化数据获取类

        Args:
            table: 表对象（PointsTableCore实例）
        """
        self.table = table
        self._ts_cache = global_timestamp_cache
        self._cache_manager = CacheManager(self.table)
        self._performance_monitor = PerformanceMonitor()
        self._query_engine = DatabaseQueryEngine(
            self.table,
            self._cache_manager,
            self._performance_monitor
        )
        self._prefetch_manager = PrefetchManager(
            cache_manager=self._cache_manager,
            query_callback=self.batch_get_latest_point_data_optimized_v3,
        )
        debug_log("[DataFetcher] 组件初始化完成")

    def get_latest_point_data(self, key):
        """从数据库获取指定 key 的最新测点数据（带缓存优化）"""
        return self.get_latest_point_data_optimized(key)

    def get_latest_point_data_optimized(self, key):
        """优化版单点查询（三级缓存架构）"""
        now = self._ts_cache.get_now(force_refresh=True)
        cached_result = self._cache_manager.get(key, now)
        if cached_result:
            return cached_result

        self._prefetch_manager.record_query(key)
        self._prefetch_manager.try_prefetch(key)
        result = self.batch_get_latest_point_data_optimized_v3([key])
        return result.get(key, {'publish_val': '', 'ts': 0})

    def get_cached_latest_point_data(self, key):
        """仅查缓存，不触发 DB 查询（供实时合并等主线程热路径使用）。

        命中则返回 dict；未命中返回 None，由调用方决定是否异步预热。
        避免在 GUI 实时路径上承担 get_messages(limit~2000) + per-row json.loads 的阻塞。
        """
        if not key:
            return None
        try:
            now = self._ts_cache.get_now(force_refresh=True)
            return self._cache_manager.get(key, now)
        except Exception:
            return None

    def schedule_async_backfill(self, keys) -> None:
        """后台异步预热缓存：fire-and-forget，不阻塞主线程，不回调 UI。

        结果写入 query_engine 的 L1/L2 缓存，后续 get_cached_latest_point_data 即可命中。
        """
        if not keys:
            return
        try:
            from utils.async_utils import run_async

            def _do_backfill(_keys):
                try:
                    # 跑一次批量查询，结果会进入 cache_manager 的 short cache
                    self.batch_get_latest_point_data_optimized_v3(list(_keys))
                except Exception as exc:
                    debug_log(f"[DataFetcher] 异步回填预热失败: {exc}")

            run_async(_do_backfill, list(keys))
        except Exception as exc:
            debug_log(f"[DataFetcher] 调度异步回填失败: {exc}")

    def batch_get_latest_point_data_optimized_v3(self, keys):
        """三级缓存架构批量查询"""
        return self._query_engine.query_keys(keys)

    def _resolve_scope(self) -> PublishScope | None:
        return PublishScope.from_table(self.table)

    def fetch_publish_batch_direct(self, keys) -> dict:
        """发布列轻量批量读：优先 Tab publish.db（按 data_type 分区）。

        事件/服务分区为空时不得回退到测点 QueryEngine / 共享倒排索引，
        否则会把测点发布值串到事件表。
        """
        if not keys:
            return {}
        scope = self._resolve_scope()
        if scope is None:
            global_logger.warning("[DataFetcher] 发布列读取失败: 无法解析 PublishScope")
            return {}
        try:
            from components.table.publish_hydrator import global_publish_hydrator

            cached = global_publish_hydrator.get_batch_from_cache(
                scope.tab_title,
                scope.file_name,
                keys,
                data_type=scope.data_type,
            )
            if cached and len(cached) >= len({str(k) for k in keys if k}):
                return cached

            if not publish_read.has_point_latest_data(scope):
                if scope.data_type != "point":
                    return dict(cached) if cached else {}
                return self._fetch_publish_batch_fallback(keys)

            raw = publish_read.get_point_latest_batch(scope, keys)
            result = {
                str(k): {
                    "publish_val": v.get("publish_val", "") or "",
                    "ts": int(v.get("ts") or 0),
                }
                for k, v in (raw or {}).items()
                if k
            }
            if cached:
                for k, v in cached.items():
                    if k not in result or not str(result[k].get("publish_val", "")).strip():
                        result[k] = v
            return result
        except Exception as exc:
            global_logger.warning(f"[DataFetcher] 发布列批量读取失败: {exc}")
            if scope.data_type != "point":
                return {}
            return self._fetch_publish_batch_fallback(keys)

    def _fetch_publish_batch_fallback(self, keys) -> dict:
        """仅测点：point_latest 为空时降级到 QueryEngine（mqtt_messages 扫描）。"""
        try:
            raw = self.batch_get_latest_point_data_optimized_v3(keys)
            return {
                str(k): {
                    "publish_val": v.get("publish_val", "") or "",
                    "ts": int(v.get("ts") or 0),
                }
                for k, v in (raw or {}).items()
                if k
            }
        except Exception as exc:
            global_logger.warning(f"[DataFetcher] 发布列降级查询失败: {exc}")
            return {}

    def fetch_all_publish_snapshots_direct(self) -> dict:
        """全文件发布值读取（应急回滚 / hydration 使用）。"""
        scope = self._resolve_scope()
        if scope is None:
            return {}
        try:
            rows = publish_read.get_point_latest_for_file(scope)
            return {
                str(row["point_key"]): {
                    "publish_val": row.get("publish_val", "") or "",
                    "ts": int(row.get("ts") or 0),
                }
                for row in rows
                if row.get("point_key")
            }
        except Exception as exc:
            global_logger.warning(f"[DataFetcher] 全文件发布值读取失败: {exc}")
            return {}

    def clear_all_caches(self):
        """清理所有缓存（L1 + L2 + L3）"""
        self._cache_manager.clear_all()

    def cleanup(self):
        """清理所有资源（线程安全版）"""
        try:
            self._prefetch_manager.cleanup()
            self._cache_manager.cleanup()
            if hasattr(self, '_query_engine') and self._query_engine:
                self._query_engine.cleanup()
            debug_log("[DataFetcher] 资源清理完成")
        except Exception as e:
            global_logger.error(f"[DataFetcher] 资源清理失败: {e}")
