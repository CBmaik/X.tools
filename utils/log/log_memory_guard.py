"""日志 UI 内存守卫：隐藏容器 / 内存压力时释放多层缓存。"""

from __future__ import annotations

from utils.logger import global_logger as logger

_registered_log_pages: list = []


def register_log_page(page_data) -> None:
    """页签开启日志 UI 时注册，供内存压力回调回收。"""
    if not page_data or page_data in _registered_log_pages:
        return
    _registered_log_pages.append(page_data)


def unregister_log_page(page_data) -> None:
    if page_data in _registered_log_pages:
        _registered_log_pages.remove(page_data)


def trim_tab_log_ui_caches(page_data) -> None:
    """仅裁剪 UI 格式化缓存，保留 backing 与列表数据。"""
    if not page_data:
        return
    try:
        virtual_list = page_data.get("virtual_log_list")
        if virtual_list is not None and hasattr(virtual_list, "clear_all_caches"):
            virtual_list.clear_all_caches()
    except Exception as e:
        logger.debug(f"trim virtual_log_list caches 失败: {e}")
    page_data.pop("_log_filter_incremental_cache", None)


def release_tab_log_ui_memory(page_data, *, clear_backing: bool = True) -> None:
    """释放单 Tab 日志 UI 层内存；可选清空 TabLogsManager backing。"""
    if not page_data:
        return

    tab_title = page_data.get("title") or page_data.get("tab_title")
    if clear_backing and tab_title:
        try:
            from utils.mqtt.mqtt_message_handler import global_tab_logs_manager

            global_tab_logs_manager.clear_logs(tab_title)
        except Exception as e:
            logger.debug(f"clear_logs 失败: {e}")

    try:
        virtual_list = page_data.get("virtual_log_list")
        if virtual_list is not None:
            if hasattr(virtual_list, "clear_items"):
                virtual_list.clear_items()
            if hasattr(virtual_list, "clear_all_caches"):
                virtual_list.clear_all_caches()
    except Exception as e:
        logger.debug(f"清理 virtual_log_list 失败: {e}")

    page_data.pop("_log_filter_incremental_cache", None)
    page_data.pop("_log_append_backlog", None)
    page_data.pop("_vlog_filtered_char_total", None)
    page_data["_log_backlog_drain_scheduled"] = False
    page_data.pop("_log_force_resync", None)
    from utils.log.log_refresh_coordinator import reset_refresh_gate

    reset_refresh_gate(page_data)
    page_data["last_log_count"] = 0
    page_data["last_raw_log_count"] = 0
    page_data["last_log_version"] = 0


def trim_global_log_format_caches() -> None:
    """Plain 日志路径无全局格式化缓存，保留接口供内存守卫调用。"""
    try:
        from utils.mqtt.mqtt_message_handler import global_tab_logs_manager

        global_tab_logs_manager.compact_duplicate_tracker()
    except Exception as e:
        logger.debug(f"compact_duplicate_tracker 失败: {e}")


def on_memory_pressure(*_args, **_kwargs) -> None:
    """MemoryMonitor 回调：内存超阈值时裁剪日志相关缓存。"""
    import time

    now = time.time()
    if now - getattr(on_memory_pressure, "_last_run", 0.0) < 30.0:
        return
    on_memory_pressure._last_run = now
    trim_global_log_format_caches()
    for page_data in list(_registered_log_pages):
        if not page_data or not page_data.get("is_log_container_visible"):
            continue
        try:
            trim_tab_log_ui_caches(page_data)
        except Exception as e:
            logger.debug(f"内存压力回收页签日志 UI 失败: {e}")
    logger.info("已执行日志 UI 内存压力回收")


def register_log_memory_hooks() -> None:
    try:
        from utils.memory_monitor import global_memory_monitor

        if hasattr(global_memory_monitor, "on_cleanup"):
            global_memory_monitor.on_cleanup(on_memory_pressure)
        if hasattr(global_memory_monitor, "on_warning"):
            global_memory_monitor.on_warning(on_memory_pressure)
    except Exception as e:
        logger.debug(f"register_log_memory_hooks 失败: {e}")


if not getattr(register_log_memory_hooks, "_done", False):
    register_log_memory_hooks()
    register_log_memory_hooks._done = True
