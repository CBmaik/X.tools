"""实时更新数据层：索引、合并、同步、缓存、脏行。"""

from __future__ import annotations

from components.cache_manager import CacheManager
from components.common.data_formatter import DataFormatter
from components.data_merge_manager import DataMergeManager
from components.dirty_row_cache import DirtyRowCache
from components.key_index_manager import KeyIndexManager
from components.table_data_sync_manager import TableDataSyncManager


class RealtimeDataLayer:
    """数据层：校验/合并/同步/缓存/索引/脏行（单一入口）。"""

    def __init__(self, table, data_formatter: DataFormatter | None = None):
        from utils.runtime_tuning import dirty_row_cache_max_size

        self.table = table
        formatter = data_formatter or DataFormatter()

        self.index = KeyIndexManager(table)
        self.merge = DataMergeManager(table)
        self.dirty_rows = DirtyRowCache(max_size=dirty_row_cache_max_size())
        self.cache = CacheManager(data_merge_manager=None, data_formatter=formatter)
        self.cache.data_merge = self.merge
        self.sync = TableDataSyncManager(table, self.index)

    def build_index(self) -> None:
        self.index.build_index()

    def rebuild_index(self) -> None:
        self.index.rebuild_index()

    def index_size(self) -> int:
        return self.index.get_index_size()

    def find_row(self, key: str) -> int:
        return self.index.find_row_by_key(key)

    def ingest(self, key: str, data: dict) -> dict | None:
        """校验 → 合并 → 静默同步 → 更新数据缓存。"""
        if not key or not self.merge.validate(data):
            return None
        unified = self.merge.merge(key, data)
        self.sync.sync_points_data_silent(key, unified)
        self.cache.update_data_cache(key, unified)
        return unified

    def sync_row(self, row: int, key: str, data: dict) -> None:
        self.sync.sync_points_data(row, key, data)

    def mark_dirty(self, key: str, data: dict) -> None:
        self.dirty_rows.mark_dirty(key, data)

    def format_timestamp(self, ts_value) -> str:
        return self.cache.format_timestamp_cached(ts_value)

    def format_value(self, raw_value, *, unit=None, is_event=False, is_service=False) -> str:
        table_type = 'event' if is_event else ('service' if is_service else 'normal')
        return self.cache.format_value_cached(
            value=raw_value,
            field_name=unit or '',
            table_type=table_type,
        )

    def invalidate_format_cache(self) -> None:
        self.cache.invalidate_format_cache()

    def invalidate_column_mapping_cache(self) -> None:
        self.cache.invalidate_column_mapping_cache()

    def cleanup(self) -> None:
        if self.index is not None:
            self.index.cleanup()
            self.index = None
        if self.dirty_rows is not None:
            self.dirty_rows.cleanup()
            self.dirty_rows = None
        if self.cache is not None:
            self.cache.clear_all_caches()
            self.cache = None
        if self.merge is not None:
            self.merge.cleanup()
            self.merge = None
        if self.sync is not None:
            self.sync.cleanup()
            self.sync = None
        self.table = None
