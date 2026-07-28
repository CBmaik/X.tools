"""MQTT 发布背压：Broker 故障回退、自适应 wire gap、队列积压检测。"""

from __future__ import annotations

import os
import threading
import time

from .performance_config import publish_queue_max_depth, wire_publish_gap_ms

_TIER_LOCK = threading.Lock()
_PUBLISH_TIER = "default"
_BROKER_FAULT_UNTIL = 0.0
_MERGE_DISABLED_UNTIL = 0.0
_LAST_QUEUE_PRESSURE = 0.0
_BROKER_FAULT_COUNT = 0
_LAST_BROKER_FAULT_AT = 0.0
_DISCONNECTED_DEFER_COUNT = 0


def _int_env(name: str, default: int) -> int:
    raw = os.environ.get(name)
    if raw is None or str(raw).strip() == "":
        return default
    try:
        return int(raw)
    except (TypeError, ValueError):
        return default


def _bool_env(name: str, default: bool) -> bool:
    raw = os.environ.get(name)
    if raw is None or str(raw).strip() == "":
        return default
    return str(raw).strip().lower() in ("1", "true", "yes", "on")


def on_broker_fault(*, cooldown_sec: float = 3600.0) -> None:
    """Broker rc>=7 等异常后回退至保守档位（1 设备/包、更大 gap、关闭 merge）。"""
    global _PUBLISH_TIER, _BROKER_FAULT_UNTIL, _MERGE_DISABLED_UNTIL
    global _BROKER_FAULT_COUNT, _LAST_BROKER_FAULT_AT
    now = time.time()
    with _TIER_LOCK:
        _PUBLISH_TIER = "conservative"
        _BROKER_FAULT_UNTIL = now + max(60.0, cooldown_sec)
        _MERGE_DISABLED_UNTIL = _BROKER_FAULT_UNTIL
        if now - _LAST_BROKER_FAULT_AT < 60.0:
            _BROKER_FAULT_COUNT += 1
        else:
            _BROKER_FAULT_COUNT = 1
        _LAST_BROKER_FAULT_AT = now


def publish_tier() -> str:
    """当前发布档位：default | conservative。"""
    global _PUBLISH_TIER
    with _TIER_LOCK:
        if _PUBLISH_TIER == "conservative" and time.time() >= _BROKER_FAULT_UNTIL:
            _PUBLISH_TIER = "default"
        return _PUBLISH_TIER


def publish_merge_allowed(default: bool = False) -> bool:
    """受控 merge：保守档 / 故障冷却期内 / env 关闭时不合并。"""
    if publish_tier() == "conservative":
        return False
    if time.time() < _MERGE_DISABLED_UNTIL:
        return False
    return _bool_env("MQTT_PUBLISH_MERGE", default)


def defer_post_wire_on_async(default: bool = True) -> bool:
    """异步入队时 DB/计数延迟到 wire 成功。"""
    return _bool_env("MQTT_DEFER_POST_WIRE_ON_ASYNC", default)


def batch_wire_async_enabled(default: bool = True) -> bool:
    """分批 wire 是否异步入队（不阻塞 Worker）。"""
    return _bool_env("MQTT_BATCH_WIRE_ASYNC", default)


def max_devs_per_message(default: int = 2) -> int:
    """每 MQTT 消息最大设备数；Broker 故障期间强制为 1。"""
    if publish_tier() == "conservative":
        return 1
    configured = _int_env("MQTT_PUBLISH_MAX_DEVS_PER_MESSAGE", default)
    return max(1, configured)


def effective_point_batch_size(configured: int) -> int:
    """Broker conservative 档临时提高组包测点下限，减少 wire fan-out。"""
    configured = max(1, int(configured))
    if publish_tier() != "conservative":
        return configured
    floor = max(1, _int_env("MQTT_CONSERVATIVE_MIN_POINT_BATCH", 8))
    return max(configured, floor)


def wire_gap_min_ms(default: int = 5) -> int:
    return max(0, _int_env("MQTT_WIRE_PUBLISH_GAP_MIN_MS", default))


def effective_wire_gap_ms(*, queue_stats: dict | None = None) -> int:
    """综合 env、Broker 档位与队列压力的有效 wire 间隔（毫秒）。"""
    base = wire_publish_gap_ms()
    min_gap = wire_gap_min_ms()
    gap = max(base, min_gap)

    if publish_tier() == "conservative":
        gap = max(gap, 20)

    stats = queue_stats or {}
    max_depth = stats.get("max_depth") or publish_queue_max_depth()
    depth = int(stats.get("queue_depth") or 0)
    pending = int(stats.get("pending") or 0)
    if max_depth > 0 and (depth + pending) / max_depth >= 0.8:
        gap = max(gap, min_gap + 10)

    return gap


def effective_outbound_build_parallel(*, base: int, queue_stats: dict | None = None) -> int:
    """队列积压时缩小 assemble 并行度，减轻 async_rejected。"""
    if not _bool_env("MQTT_BUILD_PARALLEL_ADAPTIVE", True):
        return max(1, base)
    ratio = queue_backlog_ratio(queue_stats)
    if publish_tier() == "conservative":
        return max(1, base // 2)
    if ratio >= 0.8:
        return max(1, base // 4)
    if ratio >= 0.5:
        return max(1, base // 2)
    return max(1, base)


def queue_backlog_ratio(queue_stats: dict | None) -> float:
    if not queue_stats:
        return 0.0
    max_depth = int(queue_stats.get("max_depth") or 0)
    if max_depth <= 0:
        return 0.0
    depth = int(queue_stats.get("queue_depth") or 0)
    pending = int(queue_stats.get("pending") or 0)
    return min(1.0, (depth + pending) / max_depth)


def is_wire_backlogged(queue_stats: dict | None, *, threshold: float = 0.8) -> bool:
    return queue_backlog_ratio(queue_stats) >= threshold


def should_skip_periodic_publish(
    queue_stats: dict | None,
    *,
    connected: bool = True,
) -> bool:
    """上一周期 wire 未 drain 时跳过新周期，避免队列雪崩。"""
    return should_defer_outbound_publish(queue_stats, connected=connected)


def should_defer_outbound_publish(
    queue_stats: dict | None,
    *,
    connected: bool = True,
) -> bool:
    """队列积压或未连接时 defer 出站生产（自动/手动/批量共用）。"""
    global _DISCONNECTED_DEFER_COUNT
    if not connected:
        _DISCONNECTED_DEFER_COUNT += 1
        return True
    if not _bool_env("MQTT_PUBLISH_SKIP_ON_BACKLOG", True):
        return False
    return is_wire_backlogged(queue_stats)


def disconnected_defer_count() -> int:
    """因客户端未连接而 defer 的累计次数（观测用）。"""
    return _DISCONNECTED_DEFER_COUNT


def note_queue_pressure(ratio: float) -> None:
    global _LAST_QUEUE_PRESSURE
    _LAST_QUEUE_PRESSURE = max(0.0, min(1.0, ratio))


def publish_wire_health_snapshot(*, queue_stats: dict | None = None) -> dict:
    """24h 监控用：档位、gap、积压、Broker 故障计数。"""
    stats = queue_stats or {}
    return {
        "publish_tier": publish_tier(),
        "effective_wire_gap_ms": effective_wire_gap_ms(queue_stats=stats),
        "configured_wire_gap_ms": wire_publish_gap_ms(),
        "max_devs_per_message": max_devs_per_message(),
        "merge_allowed": publish_merge_allowed(),
        "defer_post_wire_on_async": defer_post_wire_on_async(),
        "queue_backlog_ratio": round(queue_backlog_ratio(stats), 4),
        "wire_hooks_pending": int(stats.get("wire_hooks_pending") or 0),
        "async_rejected": int(stats.get("async_rejected") or 0),
        "last_queue_pressure": round(_LAST_QUEUE_PRESSURE, 4),
        "broker_fault_count_60s": _BROKER_FAULT_COUNT,
        "broker_fault_until": _BROKER_FAULT_UNTIL if time.time() < _BROKER_FAULT_UNTIL else 0,
        "merge_disabled_until": _MERGE_DISABLED_UNTIL if time.time() < _MERGE_DISABLED_UNTIL else 0,
        "disconnected_defer_count": _DISCONNECTED_DEFER_COUNT,
    }
