"""MQTT 性能相关配置：环境变量 + 系统负载自适应。"""

from __future__ import annotations

import os


def _int_env(name: str, default: int) -> int:
    raw = os.environ.get(name)
    if raw is None or str(raw).strip() == "":
        return default
    try:
        return int(raw)
    except (TypeError, ValueError):
        return default


def inbound_max_queue(default: int = 500) -> int:
    return max(64, _int_env("MQTT_INBOUND_MAX_QUEUE", default))


def inbound_batch_size_base(default: int = 32) -> int:
    return max(1, _int_env("MQTT_INBOUND_BATCH_SIZE", default))


def inbound_batch_size(default: int = 32) -> int:
    """入站 drain 批量大小；高负载时由 SystemMetrics 自动缩小。"""
    base = inbound_batch_size_base(default)
    try:
        from utils.system_metrics import global_system_metrics

        return max(1, global_system_metrics.adaptive_batch_size(base))
    except Exception:
        return base


def worker_max_threads(default: int = 0) -> int:
    """0 表示使用 GlobalMqttWorkerPool 内置公式 min(32, cpu*2)。"""
    return max(0, _int_env("MQTT_WORKER_MAX", default))


def publish_inflight(default: int = 20) -> int:
    return max(1, _int_env("MQTT_PUBLISH_INFLIGHT", default))


def publish_max_queued(default: int = 1000) -> int:
    return max(0, _int_env("MQTT_PUBLISH_MAX_QUEUED", default))


def publish_queue_timeout(default: float = 30.0) -> float:
    raw = os.environ.get("MQTT_PUBLISH_QUEUE_TIMEOUT")
    if raw is None or str(raw).strip() == "":
        return default
    try:
        return max(1.0, float(raw))
    except (TypeError, ValueError):
        return default


def io_worker_max_threads(default: int = 0) -> int:
    """0 表示使用 SystemMetrics.suggested_io_worker_threads()。"""
    configured = _int_env("MQTT_IO_WORKER_MAX", default)
    if configured > 0:
        return max(1, configured)
    try:
        from utils.system_metrics import global_system_metrics

        return max(1, global_system_metrics.suggested_io_worker_threads())
    except Exception:
        return 4


def inbound_low_queue_max(total_max: int, ratio: float = 0.2) -> int:
    """LOW 优先级队列上限（可丢弃）。"""
    override = _int_env("MQTT_INBOUND_LOW_MAX", 0)
    if override > 0:
        return max(16, override)
    return max(16, int(total_max * ratio))


def file_reader_cache_max(default: int = 128) -> int:
    """FileReader 类级 LRU 缓存条目上限。"""
    return max(8, _int_env("MQTT_FILE_READER_CACHE_MAX", default))


def publish_task_retention_max(default: int = 8) -> int:
    """PublishManager 保留的已完成任务引用上限（防误删运行中任务）。"""
    return max(0, _int_env("MQTT_PUBLISH_TASK_RETENTION", default))


def scheduler_purge_interval_ticks(default: int = 64) -> int:
    """PublishScheduler 每隔多少 tick（16ms）扫描一次失效条目。"""
    return max(8, _int_env("MQTT_SCHEDULER_PURGE_TICKS", default))


def outbound_worker_max_threads(default: int = 0) -> int:
    """出站 build 专用池；0 表示 min(16, max(2, cpu))。"""
    return max(0, _int_env("MQTT_OUTBOUND_WORKER_MAX", default))


def outbound_build_parallel_max(default: int = 8) -> int:
    """单轮 publish_files 最大并行 assemble 数。"""
    return max(1, _int_env("MQTT_OUTBOUND_BUILD_PARALLEL", default))


def publish_queue_max_depth(default: int = 256) -> int:
    """每 Tab publish 队列深度上限；0 表示无界（不推荐）。"""
    return max(0, _int_env("MQTT_PUBLISH_QUEUE_MAX", default))


def log_global_limit_check_interval_sec(default: float = 2.0) -> float:
    """TabLogsManager 全局限额扫描最小间隔（秒）。"""
    raw = os.environ.get("MQTT_LOG_GLOBAL_CHECK_INTERVAL")
    if raw is None or str(raw).strip() == "":
        return max(0.5, default)
    try:
        return max(0.5, float(raw))
    except (TypeError, ValueError):
        return max(0.5, default)


def opt3_file_log_interval_sec(default: float = 15.0) -> float:
    """opt=3 单设备文件写回摘要日志节流间隔。"""
    raw = os.environ.get("MQTT_OPT3_LOG_INTERVAL")
    if raw is None or str(raw).strip() == "":
        return max(1.0, default)
    try:
        return max(1.0, float(raw))
    except (TypeError, ValueError):
        return max(1.0, default)


def publish_async_worker_enabled(default: int = 1) -> bool:
    """Worker 线程上 publish 异步入队（P3，默认开启）。"""
    return _int_env("MQTT_PUBLISH_ASYNC_WORKER", default) != 0


def publish_async_put_timeout_sec(default: float = 0.05) -> float:
    """异步入队 put 超时（秒）；队列满时快速失败。"""
    raw = os.environ.get("MQTT_PUBLISH_ASYNC_PUT_TIMEOUT")
    if raw is None or str(raw).strip() == "":
        return max(0.01, default)
    try:
        return max(0.01, float(raw))
    except (TypeError, ValueError):
        return max(0.01, default)


def publish_wait_for_ack_enabled(default: int = 1) -> bool:
    """Whether QoS>0 publish waits for Paho wait_for_publish before next wire send."""
    return _int_env("MQTT_PUBLISH_WAIT_FOR_ACK", default) != 0


def publish_wait_timeout_sec(default: float = 5.0) -> float:
    """Max seconds to wait for one QoS>0 publish acknowledgement."""
    raw = os.environ.get("MQTT_PUBLISH_WAIT_TIMEOUT")
    if raw is None or str(raw).strip() == "":
        return max(0.2, default)
    try:
        return max(0.2, float(raw))
    except (TypeError, ValueError):
        return max(0.2, default)


def wire_publish_gap_ms(default: int = 20) -> int:
    """Small delay between MQTT wire publishes to reduce broker-side burst disconnects."""
    return max(0, _int_env("MQTT_WIRE_PUBLISH_GAP_MS", default))


def wire_publish_gap_min_ms(default: int = 5) -> int:
    """Queue 层 gap 下限（毫秒）；0 表示仅使用 MQTT_WIRE_PUBLISH_GAP_MS。"""
    return max(0, _int_env("MQTT_WIRE_PUBLISH_GAP_MIN_MS", default))


def publish_max_devs_per_message(default: int = 2) -> int:
    """每 MQTT 消息最大设备数（默认 2；Broker fault 时强制回退 1）。"""
    from .publish_backpressure import max_devs_per_message

    return max_devs_per_message(default)


def outbound_max_payload_kb(default: int = 768) -> int:
    """Outbound MQTT payload safety cap in KiB; 0 disables the cap."""
    return max(0, _int_env("MQTT_OUTBOUND_MAX_PAYLOAD_KB", default))


def mqtt_keepalive_sec(default: int = 120) -> int:
    """Paho connect_async keepalive（秒）；默认 120，降低高吞吐下 60s 误杀风险。"""
    return max(10, _int_env("MQTT_KEEPALIVE_SEC", default))
