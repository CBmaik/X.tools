"""Apply runtime performance overrides from environment variables."""

from __future__ import annotations

import os
from typing import Callable


def _int_env(name: str) -> int | None:
    raw = os.environ.get(name)
    if raw is None or str(raw).strip() == "":
        return None
    try:
        return int(raw)
    except (TypeError, ValueError):
        return None


def _float_env(name: str) -> float | None:
    raw = os.environ.get(name)
    if raw is None or str(raw).strip() == "":
        return None
    try:
        return float(raw)
    except (TypeError, ValueError):
        return None


def _apply_attrs(target, mapping: dict[str, Callable[[str], object]]) -> int:
    applied = 0
    for attr, caster in mapping.items():
        raw = os.environ.get(attr)
        if raw is None or str(raw).strip() == "":
            continue
        try:
            setattr(target, attr, caster(raw))
            applied += 1
        except (TypeError, ValueError):
            continue
    return applied


def _current_throttle_level() -> int:
    """读取 SystemMetrics 背压档位；失败或启动宽限期内为 0。"""
    try:
        from utils.system_metrics import global_system_metrics

        return global_system_metrics.throttle_level()
    except Exception:
        return 0


def _adaptive_ms(
    base: int,
    *,
    level1: int | None = None,
    level2: int | None = None,
    min_value: int = 1,
) -> int:
    """高负载时放大间隔（更保守的 UI 节流）。"""
    level = _current_throttle_level()
    if level >= 2 and level2 is not None:
        return max(min_value, level2)
    if level >= 1 and level1 is not None:
        return max(min_value, level1)
    return max(min_value, base)


def _adaptive_budget(
    base: int,
    *,
    level1: int | None = None,
    level2: int | None = None,
    min_value: int = 1,
) -> int:
    """高负载时缩小每批处理量（主题刷新预算、预取批量等）。"""
    level = _current_throttle_level()
    if level >= 2 and level2 is not None:
        return max(min_value, level2)
    if level >= 1 and level1 is not None:
        return max(min_value, level1)
    return max(min_value, base)


def apply_log_config_overrides() -> int:
    from utils.log.config import LogConfig

    int_attrs = (
        "LOG_BURST_COALESCE_MS",
        "LOG_BURST_APPEND_MAX_PER_TICK",
        "LOG_BURST_INGEST_DELTA_THRESHOLD",
        "LOG_UI_MAX_APPEND_PER_TICK",
        "LOG_REFRESH_COALESCE_MS",
        "VLOG_VISIBLE_REFRESH_COALESCE_MS",
        "VLOG_MAX_WIDGETS_PER_VISIBLE_PASS",
        "VLOG_MAX_WIDGETS_PER_VISIBLE_PASS_SCROLLING",
        "VLOG_MATERIALIZE_FRAME_BUDGET_MS",
        "VLOG_MATERIALIZE_ROWS_PER_SLICE",
        "LOG_JSON_SYNTAX_COLOR_MAX_CHARS",
        "VLOG_SCROLL_FAST_MAX_CHARS",
        "LOG_RATE_EXTREME_INTERVAL",
        "MAX_LOGS_PER_TAB",
        "MAX_TOTAL_LOGS",
        "LOG_STORE_MAX_MESSAGE_CHARS",
        "VLOG_VIEWPORT_RESIZE_DEBOUNCE_MS",
        "VLOG_SCROLL_COALESCE_MS_SCROLLING",
        "SEARCH_DEBOUNCE_MS",
        "HIGHLIGHT_DEBOUNCE_MS",
        "HIGHLIGHT_INCREMENTAL_DEBOUNCE_MS",
        "HIGHLIGHT_TIME_SLICE_MS",
        "VLOG_SCROLL_IDLE_MS",
        "VLOG_SCROLL_COALESCE_MS",
        "LOG_FORMATTED_CACHE_MAX",
        "CACHE_MAX_SIZE",
        "LOG_WATCHDOG_INTERVAL_MS",
    )
    mapping = {name: int for name in int_attrs}
    mapping["VLOG_SCROLL_FORMAT_DOWNGRADE_ENABLED"] = lambda v: str(v).strip().lower() in (
        "1",
        "true",
        "yes",
        "on",
    )
    return _apply_attrs(LogConfig, mapping)


def apply_runtime_tuning() -> dict[str, int]:
    return {
        "log_config": apply_log_config_overrides(),
    }


def table_scroll_throttle_ms(default: int = 88) -> int:
    value = _int_env("TABLE_SCROLL_THROTTLE_MS")
    if value is not None:
        return max(16, value)
    return _adaptive_ms(default, level1=96, level2=104, min_value=16)


def publish_store_only_enabled(default: bool = True) -> bool:
    """发布列 UI 只读 PublishSnapshotStore（固定开启）。"""
    del default
    return True


def publish_tab_db_only_enabled(default: bool = True) -> bool:
    """True：MQTT 仅写 MessageBody/publish.db，不再使用 data/mqtt_messages.db。"""
    raw = os.environ.get("PUBLISH_TAB_DB_ONLY")
    if raw is None or str(raw).strip() == "":
        return default
    return str(raw).strip().lower() not in ("0", "false", "no", "off")


def realtime_merge_window_ms(default: int = 78) -> int:
    value = _int_env("REALTIME_MERGE_WINDOW_MS")
    if value is not None:
        return max(16, value)
    return _adaptive_ms(default, level1=88, level2=96, min_value=16)


def main_window_resize_throttle_ms(default: int = 88) -> int:
    value = _int_env("MAIN_WINDOW_RESIZE_THROTTLE_MS")
    if value is not None:
        return max(16, value)
    return _adaptive_ms(default, level1=96, level2=104, min_value=16)


def left_container_mqtt_file_load_debounce_ms(default: int = 110) -> int:
    value = _int_env("LEFT_CONTAINER_MQTT_FILE_LOAD_DEBOUNCE_MS")
    if value is not None:
        return max(20, value)
    return _adaptive_ms(default, level1=130, level2=150, min_value=20)


def table_rebuild_index_debounce_ms(default: int = 88) -> int:
    value = _int_env("TABLE_REBUILD_INDEX_DEBOUNCE_MS")
    if value is not None:
        return max(20, value)
    return _adaptive_ms(default, level1=96, level2=104, min_value=20)


def card_label_sync_debounce_ms(default: int = 200) -> int:
    value = _int_env("CARD_LABEL_SYNC_DEBOUNCE_MS")
    if value is not None:
        return max(40, value)
    return _adaptive_ms(default, level1=220, level2=240, min_value=40)


def mqtt_config_writer_delay_ms(default: int = 3000) -> int:
    value = _int_env("MQTT_CONFIG_WRITER_DELAY_MS")
    return max(500, value) if value is not None else default


def mqtt_publish_point_batch_size(default: int = 64) -> int:
    value = _int_env("MQTT_PUBLISH_POINT_BATCH_SIZE")
    return max(10, value) if value is not None else default


def mqtt_publish_max_devs_per_message(default: int = 2) -> int:
    value = _int_env("MQTT_PUBLISH_MAX_DEVS_PER_MESSAGE")
    if value is not None:
        return max(1, value)
    try:
        from utils.mqtt_engine.publish_backpressure import max_devs_per_message

        return max_devs_per_message(default)
    except Exception:
        return default


def file_list_load_batch_size(default: int = 36) -> int:
    value = _int_env("FILE_LIST_LOAD_BATCH_SIZE")
    return max(5, value) if value is not None else default


def opt8_device_create_interval_ms(default: int = 80) -> int:
    """opt=8 EdgeSync 逐台创建设备之间的间隔（毫秒），给 UI 线程留出刷新时间。"""
    value = _int_env("OPT8_DEVICE_CREATE_INTERVAL_MS")
    if value is not None:
        return max(0, value)
    return _adaptive_ms(default, level1=100, level2=120, min_value=0)


def opt8_progress_refresh_interval_ms(device_count: int = 0, default: int = 1500) -> int:
    """opt=8 设备批量创建时，UI 渐进刷新的最小间隔（毫秒）。

    每 progress_refresh 间隔至多发射一次 file_list_updated，避免每台设备
    都引发一次主线程 widget 重建。0 = 仅在全部设备处理完后刷新一次。
    大批量时按设备数自适应拉长间隔。
    """
    value = _int_env("OPT8_PROGRESS_REFRESH_INTERVAL_MS")
    if value is not None:
        return max(0, value)
    if device_count >= 100:
        return max(default, min(device_count * 10, 5000))
    if device_count >= 30:
        return max(default, 2000)
    return default


def opt8_create_batch_size(default: int = 16) -> int:
    """opt=8 A1 每批向 UI 发射 devices_created 的设备数。"""
    value = _int_env("OPT8_CREATE_BATCH_SIZE")
    return max(1, value) if value is not None else default


def opt8_ui_append_per_frame(default: int = 8) -> int:
    """opt=8 主线程每 16ms 最多追加的设备卡片数。"""
    value = _int_env("OPT8_UI_APPEND_PER_FRAME")
    return max(1, value) if value is not None else default


def opt8_filepath_concurrency(default: int = 1) -> int:
    """opt=8 A2 filePath 灌模型并发数（上限 2）。"""
    value = _int_env("OPT8_FILEPATH_CONCURRENCY")
    if value is not None:
        return max(1, min(2, value))
    return max(1, min(2, default))


def publish_display_flush_interval_ms(default: int = 120) -> int:
    """发布列 UI 刷新防抖间隔（毫秒）。

    burst 发布时合并多次 publish_batch_changed 为一次行扫描 + dataChanged，
    避免每条发布批次都引发一次主线程 O(显示行×变更keys) 重算。
    0 = 每条信号立即刷新（退化为旧行为，应急旋钮）。
    """
    value = _int_env("PUBLISH_DISPLAY_FLUSH_INTERVAL_MS")
    return max(0, value) if value is not None else default


def publish_display_max_keys_per_frame(default: int = 80) -> int:
    """发布列每帧最多刷新的 publish key 数量（16ms tick）。

    0 = 单帧处理全部 pending keys（退化为旧行为）。
    """
    value = _int_env("PUBLISH_DISPLAY_MAX_KEYS_PER_FRAME")
    return max(0, value) if value is not None else default


def scroll_backfill_debounce_ms(default: int = 12) -> int:
    value = _int_env("TABLE_SCROLL_BACKFILL_DEBOUNCE_MS")
    if value is not None:
        return max(0, value)
    return _adaptive_ms(default, level1=16, level2=20, min_value=0)


def scroll_idle_backfill_ms(default: int = 120) -> int:
    value = _int_env("TABLE_SCROLL_IDLE_BACKFILL_MS")
    if value is not None:
        return max(32, value)
    return _adaptive_ms(default, level1=140, level2=160, min_value=32)


def viewport_backfill_buffer(default: int = 18) -> int:
    value = _int_env("TABLE_VIEWPORT_BACKFILL_BUFFER")
    return max(0, value) if value is not None else default


def dirty_row_cache_max_size(default: int = 512) -> int:
    value = _int_env("DIRTY_ROW_CACHE_MAX_SIZE")
    return max(64, value) if value is not None else default


def lazy_load_max_concurrent(default: int = 3) -> int:
    value = _int_env("LAZY_LOAD_MAX_CONCURRENT")
    return max(1, value) if value is not None else default


def mqtt_receive_log_throttle_sec(default: float = 6.0) -> float:
    value = _float_env("MQTT_RECEIVE_LOG_THROTTLE_SEC")
    return max(1.0, value) if value is not None else default


def notification_throttle_sec(default: float = 1.5) -> float:
    value = _float_env("MQTT_NOTIFICATION_THROTTLE_SEC")
    return max(0.2, value) if value is not None else default


def realtime_batch_threshold_small(default: int = 6) -> int:
    value = _int_env("REALTIME_BATCH_THRESHOLD_SMALL")
    return max(1, value) if value is not None else default


def realtime_batch_threshold_large(default: int = 55) -> int:
    value = _int_env("REALTIME_BATCH_THRESHOLD_LARGE")
    return max(5, value) if value is not None else default


def table_sort_click_throttle_ms(default: int = 350) -> int:
    value = _int_env("TABLE_SORT_CLICK_THROTTLE_MS")
    return max(100, value) if value is not None else default


def db_pool_max_connections(default: int = 4) -> int:
    value = _int_env("DB_POOL_MAX_CONNECTIONS")
    return max(2, value) if value is not None else default


def memory_monitor_sampling_interval_sec(default: int = 20) -> int:
    value = _int_env("MEMORY_MONITOR_SAMPLING_INTERVAL_SEC")
    return max(10, value) if value is not None else default


def mqtt_inbound_max_payload_bytes(default: int = 768 * 1024) -> int:
    value = _int_env("MQTT_INBOUND_MAX_PAYLOAD_KB")
    if value is not None:
        return max(64, value) * 1024
    return default


def theme_refresh_widget_budget(default: int = 96) -> int:
    """单次主题刷新 findChildren 处理上限；-1 表示不限。"""
    value = _int_env("THEME_REFRESH_WIDGET_BUDGET")
    if value is not None:
        return value
    return _adaptive_budget(default, level1=72, level2=48, min_value=8)

