#!/usr/bin/env python3
"""MQTT publish 队列压测：模拟自动周期批量异步入队与 wire drain 耗时。"""

from __future__ import annotations

import argparse
import json
import math
import statistics
import sys
import time
from pathlib import Path
from types import SimpleNamespace

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from utils.performance_env import load_performance_env


class _MockMqttClient:
    """模拟 Paho client.publish（QoS0 即时成功）。"""

    def __init__(self):
        self._connected = True

    def is_connected(self) -> bool:
        return self._connected

    def publish(self, topic, payload, qos=0, retain=False):
        del topic, payload, retain
        if qos > 0:
            info = SimpleNamespace(rc=0)
            info.wait_for_publish = lambda timeout=None: True
            return info
        return SimpleNamespace(rc=0)


def _wait_idle(publish_queue, *, timeout_sec: float) -> bool:
    deadline = time.monotonic() + timeout_sec
    while time.monotonic() < deadline:
        if publish_queue.is_idle:
            return True
        time.sleep(0.005)
    return publish_queue.is_idle


def _wire_message_count(device_count: int, max_devs: int) -> int:
    return max(1, math.ceil(device_count / max(1, max_devs)))


def _run_scenario(
    *,
    device_count: int,
    gap_ms: int,
    queue_max: int,
    max_devs: int,
) -> dict:
    import os

    os.environ["MQTT_WIRE_PUBLISH_GAP_MS"] = str(gap_ms)
    os.environ["MQTT_PUBLISH_QUEUE_MAX"] = str(queue_max)
    os.environ["MQTT_BATCH_WIRE_ASYNC"] = "1"
    os.environ["MQTT_PUBLISH_MAX_DEVS_PER_MESSAGE"] = str(max_devs)

    from utils.mqtt_engine.publish_queue import MqttPublishQueue

    client = _MockMqttClient()
    queue = MqttPublishQueue(client_id="benchmark")
    queue.set_client(client)

    wire_count = _wire_message_count(device_count, max_devs)
    payload = '{"msgId":"x","ts":1,"opt":1,"ver":"1","data":{"devs":[{"devKey":"d","points":[]}]}}'
    items = [
        (f"test/report/{i}", payload, 0, False, False, None)
        for i in range(wire_count)
    ]

    t0 = time.perf_counter()
    enqueued, rejected = queue.publish_many_async(items)
    enqueue_ms = (time.perf_counter() - t0) * 1000.0

    drain_ok = _wait_idle(
        queue,
        timeout_sec=max(30.0, wire_count * (gap_ms + 5) / 1000.0),
    )
    drain_ms = (time.perf_counter() - t0) * 1000.0
    stats = queue.get_stats()
    queue.close()

    return {
        "device_count": device_count,
        "max_devs_per_message": max_devs,
        "wire_message_count": wire_count,
        "gap_ms": gap_ms,
        "queue_max": queue_max,
        "enqueued": enqueued,
        "rejected": rejected,
        "enqueue_ms": round(enqueue_ms, 2),
        "drain_ms": round(drain_ms, 2),
        "drain_ok": drain_ok,
        "wire_msgs_per_sec": stats.get("wire_msgs_per_sec"),
        "avg_wire_latency_ms": stats.get("avg_wire_latency_ms"),
        "async_rejected": stats.get("async_rejected"),
        "wire_hooks_pending": stats.get("wire_hooks_pending"),
    }


def _run_hook_orphan_regression(*, queue_max: int = 4) -> dict:
    """队列满时 rejected 条目的 hook 必须被 cancel，不可残留。"""
    import os

    os.environ["MQTT_PUBLISH_QUEUE_MAX"] = str(queue_max)
    os.environ["MQTT_PUBLISH_ASYNC_PUT_TIMEOUT"] = "0.01"

    from utils.mqtt_engine.publish_queue import MqttPublishQueue

    queue = MqttPublishQueue(client_id="hook-regression")
    queue.set_client(_MockMqttClient())

    payload = "x" * 2048
    enqueued = 0
    rejected = 0
    attempt_count = queue_max + 12
    for i in range(attempt_count):
        hook_id = queue.register_wire_hook(
            lambda ok, blob=payload: None
        )
        ok = queue.publish_one_async(
            f"test/report/{i}",
            payload,
            hook_id=hook_id,
        )
        if ok:
            enqueued += 1
        else:
            rejected += 1

    stats_before_close = queue.get_stats()
    hooks_before_close = stats_before_close.get("wire_hooks_pending", 0)
    queue.close()
    hooks_after_close = queue.wire_hooks_pending()

    passed = hooks_before_close <= enqueued and hooks_after_close == 0
    return {
        "test": "hook_orphan_regression",
        "queue_max": queue_max,
        "attempt_count": attempt_count,
        "enqueued": enqueued,
        "rejected": rejected,
        "wire_hooks_pending_before_close": hooks_before_close,
        "wire_hooks_pending_after_close": hooks_after_close,
        "orphan_hooks_cleared": stats_before_close.get("orphan_hooks_cleared"),
        "passed": passed,
    }


def _run_reconnect_cooldown_regression(*, cooldown_sec: float = 15.0) -> dict:
    """Broker fault 冷却期内：应允许调度重连 timer，但不应立即 connect。"""
    import sys
    import time

    from PyQt6.QtWidgets import QApplication

    app = QApplication.instance()
    if app is None:
        app = QApplication(sys.argv)

    from utils.mqtt.mqtt_connection_manager import MqttConnectionManager

    mgr = MqttConnectionManager(
        "reconnect-regression",
        {"server": "127.0.0.1", "port": 1883, "client_id": "reconnect-regression"},
    )
    mgr.user_wants_session = True
    mgr.is_manual_disconnect = False
    mgr._broker_fault_until = time.time() + cooldown_sec

    session_wants = mgr._session_wants_reconnect()
    should_now = mgr._should_reconnect()
    remaining = mgr._cooldown_remaining_sec()
    delay_ms = int(max(mgr.reconnect_interval * 1000, remaining * 1000))

    passed = (
        session_wants
        and not should_now
        and remaining > 0
        and delay_ms >= int(cooldown_sec * 1000) - 500
    )
    return {
        "test": "reconnect_cooldown_regression",
        "cooldown_sec": cooldown_sec,
        "session_wants_reconnect": session_wants,
        "should_reconnect_now": should_now,
        "cooldown_remaining_sec": round(remaining, 2),
        "scheduled_delay_ms": delay_ms,
        "passed": passed,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description="Benchmark MQTT publish queue throughput")
    parser.add_argument(
        "--devices",
        type=int,
        nargs="+",
        default=[50, 100, 200],
        help="Simulated device counts per run",
    )
    parser.add_argument("--gap-ms", type=int, default=5, help="MQTT_WIRE_PUBLISH_GAP_MS")
    parser.add_argument(
        "--gap-sweep",
        type=int,
        nargs="*",
        default=None,
        help="Optional gap values to sweep (e.g. 10 5 0)",
    )
    parser.add_argument("--max-devs", type=int, default=4, help="MQTT_PUBLISH_MAX_DEVS_PER_MESSAGE")
    parser.add_argument("--queue-max", type=int, default=1024, help="MQTT_PUBLISH_QUEUE_MAX")
    parser.add_argument("--json-out", type=Path, default=None, help="Write results JSON")
    parser.add_argument(
        "--hook-regression",
        action="store_true",
        help="Run hook orphan regression (queue full must not leak hooks)",
    )
    parser.add_argument(
        "--reconnect-regression",
        action="store_true",
        help="Run reconnect cooldown regression (schedule during cooldown, no immediate connect)",
    )
    args = parser.parse_args()

    load_performance_env()

    if args.hook_regression:
        hook_result = _run_hook_orphan_regression(queue_max=min(4, args.queue_max))
        print(json.dumps(hook_result, ensure_ascii=False, indent=2))
        return 0 if hook_result.get("passed") else 1

    if args.reconnect_regression:
        reconnect_result = _run_reconnect_cooldown_regression()
        print(json.dumps(reconnect_result, ensure_ascii=False, indent=2))
        return 0 if reconnect_result.get("passed") else 1

    gap_values = args.gap_sweep if args.gap_sweep is not None else [args.gap_ms]
    results = []
    for gap in gap_values:
        for count in args.devices:
            result = _run_scenario(
                device_count=count,
                gap_ms=gap,
                queue_max=args.queue_max,
                max_devs=args.max_devs,
            )
            results.append(result)
            print(
                f"gap={gap} devices={count} wire={result['wire_message_count']} "
                f"enqueue={result['enqueue_ms']:.1f}ms "
                f"drain={result['drain_ms']:.1f}ms "
                f"wire_mps={result['wire_msgs_per_sec']} "
                f"rejected={result['rejected']}"
            )

    drain_times = [r["drain_ms"] for r in results if r["drain_ok"]]
    summary = {
        "schema": "xtools.mqtt_publish_benchmark.v1",
        "recorded_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        "gap_ms": args.gap_ms,
        "gap_sweep": gap_values,
        "max_devs_per_message": args.max_devs,
        "queue_max": args.queue_max,
        "runs": results,
        "p50_drain_ms": round(statistics.median(drain_times), 2) if drain_times else None,
        "p95_drain_ms": (
            round(sorted(drain_times)[max(0, int(len(drain_times) * 0.95) - 1)], 2)
            if drain_times
            else None
        ),
    }

    if args.json_out:
        args.json_out.parent.mkdir(parents=True, exist_ok=True)
        args.json_out.write_text(
            json.dumps(summary, ensure_ascii=False, indent=2),
            encoding="utf-8",
        )
        print(f"Wrote {args.json_out}")

    failed = sum(1 for r in results if not r["drain_ok"] or r["rejected"])
    return 1 if failed else 0


if __name__ == "__main__":
    raise SystemExit(main())
