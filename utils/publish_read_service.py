"""发布数据读门面：优先 Tab publish.db，遗留模式下回退 global mqtt_messages.db。"""

from __future__ import annotations

from typing import Callable, Optional

from utils.logger import global_logger
from utils.publish_scope import PublishScope, normalize_publish_data_type
from utils.runtime_tuning import publish_tab_db_only_enabled
from utils.async_utils import run_async


def _global_db():
    from utils.db_manager import global_db_manager

    return global_db_manager


def _global_read_enabled() -> bool:
    return not publish_tab_db_only_enabled()


def _allow_global_fallback(data_type: str | None) -> bool:
    """全局 mqtt_messages.db 无 data_type 隔离，仅测点可回退。

    事件/服务若回退会误读测点发布值，导致事件表「发布值」显示测点数据。
    """
    return normalize_publish_data_type(data_type) == "point"


def has_point_latest_data(scope: PublishScope) -> bool:
    if scope is None:
        return False
    data_type = getattr(scope, "data_type", "point") or "point"
    try:
        store = scope.publish_store()
        for fn in scope.file_name_candidates():
            if store.has_point_latest_data(fn, data_type=data_type):
                return True
    except Exception as e:
        global_logger.debug(f"[PublishRead] tab has_point_latest 失败: {e}")

    if not _global_read_enabled() or not _allow_global_fallback(data_type):
        return False

    try:
        gdb = _global_db()
        for fn in scope.file_name_candidates():
            if gdb.has_point_latest_data(scope.tab_title, fn):
                return True
    except Exception:
        pass
    return False


def has_point_latest_data_async(scope: PublishScope, callback: Optional[Callable[[bool], None]] = None) -> None:
    """异步检查是否有点最新数据"""
    run_async(has_point_latest_data, scope, callback=callback)


def get_point_latest_batch(scope: PublishScope, keys: list) -> dict:
    if scope is None or not keys:
        return {}

    data_type = getattr(scope, "data_type", "point") or "point"
    merged = {}
    try:
        store = scope.publish_store()
        for fn in scope.file_name_candidates():
            part = store.get_point_latest_batch(fn, keys, data_type=data_type)
            if part:
                for k, v in part.items():
                    if k not in merged or (
                        str(v.get("publish_val", "")).strip()
                        and not str(merged[k].get("publish_val", "")).strip()
                    ):
                        merged[k] = v
                    elif int(v.get("ts") or 0) > int(merged.get(k, {}).get("ts") or 0):
                        merged[k] = v
        if merged and all(
            str(merged.get(k, {}).get("publish_val", "")).strip() for k in keys if k
        ):
            return merged
        if merged and any(str(v.get("publish_val", "")).strip() for v in merged.values()):
            missing = [k for k in keys if k and not str(merged.get(k, {}).get("publish_val", "")).strip()]
            if not missing:
                return merged
    except Exception as e:
        global_logger.warning(f"[PublishRead] tab batch 读取失败，回退 global: {e}")
        merged = {}

    if not _global_read_enabled() or not _allow_global_fallback(data_type):
        return merged

    try:
        gdb = _global_db()
        for fn in scope.file_name_candidates():
            part = gdb.get_point_latest_batch(scope.tab_title, fn, keys)
            for k, v in (part or {}).items():
                if k not in merged or str(v.get("publish_val", "")).strip():
                    merged[k] = v
    except Exception as e:
        global_logger.warning(f"[PublishRead] global batch 读取失败: {e}")

    return merged


def get_point_latest_batch_async(scope: PublishScope, keys: list, callback: Optional[Callable[[dict], None]] = None) -> None:
    """异步批量获取点最新数据"""
    run_async(get_point_latest_batch, scope, keys, callback=callback)


def get_online_status_latest_for_tab(tab_title: str) -> dict:
    """一次读取 Tab 下全部设备 @online_status 最新快照。"""
    tab = str(tab_title or "").strip()
    if not tab:
        return {}
    try:
        from utils.tab_publish_store import TabPublishStore

        return TabPublishStore.for_tab(tab).get_online_status_latest_for_tab() or {}
    except Exception as e:
        global_logger.warning(f"[PublishRead] online_status 批量读取失败: {e}")
        return {}


def get_online_status_latest_for_tab_async(
    tab_title: str, callback: Optional[Callable] = None
) -> None:
    """异步读取 Tab 级 @online_status 最新快照。"""
    run_async(get_online_status_latest_for_tab, tab_title, callback=callback)


def get_point_latest_for_file(scope: PublishScope, limit: int = 10000) -> list:
    if scope is None:
        return []

    data_type = getattr(scope, "data_type", "point") or "point"
    rows = []
    try:
        store = scope.publish_store()
        for fn in scope.file_name_candidates():
            rows = store.get_point_latest_for_file(
                fn, limit=limit, data_type=data_type
            )
            if rows:
                return rows
    except Exception as e:
        global_logger.debug(f"[PublishRead] tab 全文件读失败: {e}")

    if not _global_read_enabled() or not _allow_global_fallback(data_type):
        return rows

    try:
        gdb = _global_db()
        for fn in scope.file_name_candidates():
            rows = gdb.get_point_latest_for_file(scope.tab_title, fn, limit=limit)
            if rows:
                return rows
    except Exception as e:
        global_logger.warning(f"[PublishRead] global 全文件读失败: {e}")
    return rows


def get_point_latest_for_file_async(scope: PublishScope, limit: int = 10000, callback: Optional[Callable[[list], None]] = None) -> None:
    """异步获取文件所有点最新数据"""
    run_async(get_point_latest_for_file, scope, limit, callback=callback)


def query_point_history_series(
    scope: PublishScope,
    point_key: str,
    search_text: str = "",
    start_time=None,
    end_time=None,
) -> Optional[list]:
    if scope is None or not point_key:
        return None

    data_type = getattr(scope, "data_type", "point") or "point"
    try:
        store = scope.publish_store()
        for fn in scope.file_name_candidates():
            rows = store.query_point_history_series(
                fn,
                point_key,
                search_text,
                start_time,
                end_time,
                data_type=data_type,
            )
            if rows is not None:
                return rows
    except Exception as e:
        global_logger.debug(f"[PublishRead] tab 历史查询失败: {e}")

    if not _global_read_enabled() or not _allow_global_fallback(data_type):
        return None

    try:
        gdb = _global_db()
        for fn in scope.file_name_candidates():
            rows = gdb._query_point_history_series(
                scope.tab_title,
                fn,
                point_key,
                search_text,
                start_time,
                end_time,
            )
            if rows is not None:
                return rows
    except Exception as e:
        global_logger.warning(f"[PublishRead] global 历史查询失败: {e}")
    return None


def query_point_history_series_async(
    scope: PublishScope,
    point_key: str,
    search_text: str = "",
    start_time=None,
    end_time=None,
    callback: Optional[Callable[[Optional[list]], None]] = None
) -> None:
    """异步查询点历史序列"""
    run_async(query_point_history_series, scope, point_key, search_text, start_time, end_time, callback=callback)


def collect_point_history_series(
    scope: PublishScope,
    point_key: str,
    search_text: str = "",
    start_time=None,
    end_time=None,
    dev_key=None,
    batch_size: int = 400,
) -> list:
    """优先 Tab publish.db，回退 global mqtt_messages 扫描。"""
    if scope is None or not point_key:
        return []

    data_type = getattr(scope, "data_type", "point") or "point"
    rows = query_point_history_series(
        scope, point_key, search_text, start_time, end_time
    )
    if rows is not None:
        return rows

    if not _global_read_enabled() or not _allow_global_fallback(data_type):
        return []

    try:
        gdb = _global_db()
        return gdb.collect_point_history_series(
            scope.tab_title,
            scope.file_name,
            point_key,
            search_text=search_text,
            start_time=start_time,
            end_time=end_time,
            dev_key=dev_key,
            batch_size=batch_size,
        )
    except Exception as e:
        global_logger.warning(f"[PublishRead] global 历史序列失败: {e}")
        return []


def collect_point_history_series_async(
    scope: PublishScope,
    point_key: str,
    search_text: str = "",
    start_time=None,
    end_time=None,
    dev_key=None,
    batch_size: int = 400,
    callback: Optional[Callable[[list], None]] = None
) -> None:
    """异步收集点历史序列"""
    run_async(collect_point_history_series, scope, point_key, search_text, start_time, end_time, dev_key, batch_size, callback=callback)
