"""每 Tab 单线程 MQTT publish 队列，保证 Paho client.publish 串行调用。"""

from __future__ import annotations

import queue
import threading
import time
from types import SimpleNamespace

from utils.logger import global_logger as logger

from .performance_config import (
    publish_queue_timeout,
    publish_queue_max_depth,
    publish_async_put_timeout_sec,
    publish_wait_for_ack_enabled,
    publish_wait_timeout_sec,
)


class MqttPublishQueue:
    """Dedicated publish thread per MQTT session."""

    _SENTINEL = object()

    def __init__(self, client_id: str = ""):
        self._client_id = client_id or "mqtt"
        max_depth = publish_queue_max_depth()
        self._max_depth = max_depth
        self._queue: queue.Queue = (
            queue.Queue(maxsize=max_depth) if max_depth > 0 else queue.Queue()
        )
        self._client = None
        self._client_detached = False
        self._client_lock = threading.Lock()
        self._closed = False
        self._pending = 0
        self._pending_lock = threading.Lock()
        self._async_enqueued = 0
        self._async_rejected = 0
        self._sync_timeouts = 0
        self._publish_errors = 0
        self._wire_success_count = 0
        self._wire_window_start = time.monotonic()
        self._wire_window_count = 0
        self._wire_latency_total_ms = 0.0
        self._wire_latency_count = 0
        self._wire_hooks: dict[int, callable] = {}
        self._hook_seq = 0
        self._hook_lock = threading.Lock()
        self._orphan_hooks_cleared = 0
        self._last_publish_info = {}
        self._stats_lock = threading.Lock()
        self._last_window_mps = 0.0
        self._created_at = time.monotonic()
        # 发布速率控制
        self._last_publish_time = 0
        self._min_interval_ms = 20  # 最小发布间隔（毫秒）
        self._thread = threading.Thread(
            target=self._run,
            name=f"MQTT-Publish-{self._client_id}",
            daemon=True,
        )
        self._thread.start()
    
    def _apply_rate_limit(self):
        """应用发布速率限制"""
        from .publish_backpressure import effective_wire_gap_ms

        stats = self.get_stats()
        min_gap = effective_wire_gap_ms(queue_stats=stats)
        if min_gap <= 0:
            self._last_publish_time = time.time() * 1000
            return
        now = time.time() * 1000
        elapsed = now - self._last_publish_time

        if elapsed < min_gap:
            delay = (min_gap - elapsed) / 1000.0
            time.sleep(delay)

        self._last_publish_time = time.time() * 1000

    @property
    def queue_depth(self) -> int:
        return self._queue.qsize()

    @property
    def pending_count(self) -> int:
        with self._pending_lock:
            return self._pending

    def register_wire_hook(self, callback) -> int:
        """注册 wire 成功回调（仅 async 路径）；返回 hook_id。"""
        with self._hook_lock:
            self._hook_seq += 1
            hook_id = self._hook_seq
            self._wire_hooks[hook_id] = callback
            return hook_id

    def cancel_wire_hook(self, hook_id: int | None) -> bool:
        """丢弃未入队/已取消条目的 hook，释放闭包引用。"""
        if not hook_id:
            return False
        with self._hook_lock:
            removed = self._wire_hooks.pop(hook_id, None)
        return removed is not None

    def _clear_orphan_hooks(self) -> int:
        """清空尚未被 wire 线程 pop 的 hook（disconnect / clear_pending）。"""
        with self._hook_lock:
            count = len(self._wire_hooks)
            if count:
                self._wire_hooks.clear()
        if count:
            with self._stats_lock:
                self._orphan_hooks_cleared += count
        return count

    def wire_hooks_pending(self) -> int:
        with self._hook_lock:
            return len(self._wire_hooks)

    def _pop_wire_hook(self, hook_id: int | None):
        if not hook_id:
            return None
        with self._hook_lock:
            return self._wire_hooks.pop(hook_id, None)

    def _make_queue_item(
        self,
        topic,
        payload,
        qos,
        retain,
        result_holder,
        done,
        force_wait,
        wire_gap_ms,
        hook_id=None,
    ):
        return (
            topic,
            payload,
            qos,
            retain,
            result_holder,
            done,
            force_wait,
            wire_gap_ms,
            hook_id,
        )

    def _parse_queue_item(self, item):
        hook_id = None
        if len(item) == 6:
            topic, payload, qos, retain, result_holder, done = item
            force_wait = False
            wire_gap = None
        elif len(item) == 8:
            topic, payload, qos, retain, result_holder, done, force_wait, wire_gap = item
        else:
            (
                topic,
                payload,
                qos,
                retain,
                result_holder,
                done,
                force_wait,
                wire_gap,
                hook_id,
            ) = item
        return topic, payload, qos, retain, result_holder, done, force_wait, wire_gap, hook_id

    def set_client(self, client) -> None:
        with self._client_lock:
            self._client = client
            self._client_detached = client is None
            if client is not None:
                client._x_publish_queue = self
                client._x_last_publish_info = {}

    def publish_async(
        self,
        topic: str,
        payload,
        *,
        qos: int = 0,
        retain: bool = False,
        put_timeout: float | None = None,
        force_wait: bool = False,
        wire_gap_ms: int | None = None,
    ) -> bool:
        """异步入队，Worker 线程立即返回；wire 结果由 publish 线程处理。"""
        if self._closed or not topic:
            return False
        if put_timeout is None:
            put_timeout = publish_async_put_timeout_sec()
        try:
            self._queue.put(
                (topic, payload, qos, retain, None, None, force_wait, wire_gap_ms),
                timeout=put_timeout,
            )
        except queue.Full:
            with self._stats_lock:
                self._async_rejected += 1
            logger.warning(
                f"MQTT publish 异步队列已满(depth>={self._max_depth}): "
                f"topic={topic}, client_id={self._client_id}"
            )
            return False
        with self._stats_lock:
            self._async_enqueued += 1
        return True

    def publish_one_async(
        self,
        topic: str,
        payload,
        *,
        qos: int = 0,
        retain: bool = False,
        put_timeout: float | None = None,
        force_wait: bool = False,
        wire_gap_ms: int | None = None,
        hook_id: int | None = None,
    ) -> bool:
        """单条异步入队；失败时自动 cancel_wire_hook。"""
        if self._closed or not topic:
            if hook_id:
                self.cancel_wire_hook(hook_id)
            return False
        if put_timeout is None:
            put_timeout = publish_async_put_timeout_sec()
        try:
            self._queue.put(
                self._make_queue_item(
                    topic,
                    payload,
                    qos,
                    retain,
                    None,
                    None,
                    force_wait,
                    wire_gap_ms,
                    hook_id,
                ),
                timeout=put_timeout,
            )
        except queue.Full:
            if hook_id:
                self.cancel_wire_hook(hook_id)
            with self._stats_lock:
                self._async_rejected += 1
            return False
        with self._stats_lock:
            self._async_enqueued += 1
        return True

    def publish_many_async(
        self,
        items: list[tuple],
        *,
        put_timeout: float | None = None,
    ) -> tuple[int, int]:
        """
        批量异步入队。

        items: [(topic, payload, qos, retain, force_wait, wire_gap_ms), ...]
        Returns: (enqueued, rejected)
        """
        if self._closed or not items:
            return 0, len(items) if items else 0
        if put_timeout is None:
            put_timeout = publish_async_put_timeout_sec()
        enqueued = 0
        rejected = 0
        for item in items:
            hook_id = None
            if len(item) == 4:
                topic, payload, qos, retain = item
                force_wait = False
                wire_gap_ms = None
            elif len(item) == 5:
                topic, payload, qos, retain, force_wait = item
                wire_gap_ms = None
            elif len(item) == 6:
                topic, payload, qos, retain, force_wait, wire_gap_ms = item
            else:
                topic, payload, qos, retain, force_wait, wire_gap_ms, hook_id = item
            if not topic:
                rejected += 1
                continue
            try:
                self._queue.put(
                    self._make_queue_item(
                        topic,
                        payload,
                        qos,
                        retain,
                        None,
                        None,
                        force_wait,
                        wire_gap_ms,
                        hook_id,
                    ),
                    timeout=put_timeout,
                )
                enqueued += 1
            except queue.Full:
                if hook_id:
                    self.cancel_wire_hook(hook_id)
                rejected += 1
        if rejected:
            with self._stats_lock:
                self._async_rejected += rejected
            logger.warning(
                f"MQTT publish 批量异步入队部分失败: enqueued={enqueued}, "
                f"rejected={rejected}, client_id={self._client_id}"
            )
        if enqueued:
            with self._stats_lock:
                self._async_enqueued += enqueued
        return enqueued, rejected

    @property
    def is_idle(self) -> bool:
        """队列与 wire 线程均无待处理条目。"""
        return self.queue_depth == 0 and self.pending_count == 0

    def publish(
        self,
        topic: str,
        payload,
        *,
        qos: int = 0,
        retain: bool = False,
        timeout: float | None = None,
        force_wait: bool = False,
        wire_gap_ms: int | None = None,
    ) -> bool:
        """入队并在 publish 线程执行；阻塞直到 wire 完成或超时。"""
        if self._closed or not topic:
            return False
        if timeout is None:
            timeout = publish_queue_timeout()
        done = threading.Event()
        result_holder: dict = {"rc": 1}
        try:
            self._queue.put(
                (topic, payload, qos, retain, result_holder, done, force_wait, wire_gap_ms),
                timeout=min(timeout, 5.0),
            )
        except queue.Full:
            logger.warning(
                f"MQTT publish 队列已满(depth>={self._max_depth}): "
                f"topic={topic}, client_id={self._client_id}"
            )
            return False
        if not done.wait(timeout):
            with self._stats_lock:
                self._sync_timeouts += 1
            logger.warning(
                f"MQTT publish 队列超时: topic={topic}, client_id={self._client_id}"
            )
            return False
        return result_holder.get("rc", 1) == 0

    def clear_pending(self) -> int:
        """丢弃队列中尚未 wire 发布的条目，并唤醒同步等待方（返回 rc=1）。"""
        cleared = 0
        sentinel = None
        while True:
            try:
                item = self._queue.get_nowait()
            except queue.Empty:
                break
            if item is self._SENTINEL:
                sentinel = item
                continue
            cleared += 1
            parsed = self._parse_queue_item(item)
            result_holder = parsed[4]
            done = parsed[5]
            hook_id = parsed[8]
            hook = self._pop_wire_hook(hook_id)
            if hook is not None:
                try:
                    hook(False)
                except Exception:
                    pass
            if result_holder is not None:
                result_holder["rc"] = 1
            if done is not None:
                done.set()
        if sentinel is not None:
            self._queue.put(sentinel)
        orphans = self._clear_orphan_hooks()
        if orphans:
            logger.debug(
                f"MQTT publish clear_pending 清理 orphan hooks={orphans}, "
                f"client_id={self._client_id}"
            )
        return cleared

    def close(self, *, drain_timeout: float = 2.0) -> None:
        if self._closed:
            return
        self._closed = True
        self._queue.put(self._SENTINEL)
        if self._thread.is_alive():
            self._thread.join(timeout=drain_timeout)
        with self._client_lock:
            client = self._client
            self._client = None
        if client is not None:
            try:
                del client._x_publish_queue
            except AttributeError:
                pass
        orphans = self._clear_orphan_hooks()
        if orphans:
            logger.debug(
                f"MQTT publish close 清理 orphan hooks={orphans}, "
                f"client_id={self._client_id}"
            )

    def get_stats(self) -> dict:
        with self._stats_lock:
            async_enqueued = self._async_enqueued
            async_rejected = self._async_rejected
            sync_timeouts = self._sync_timeouts
            publish_errors = self._publish_errors
            wire_success = self._wire_success_count
            window_start = self._wire_window_start
            window_count = self._wire_window_count
            wire_latency_count = self._wire_latency_count
            wire_latency_total = self._wire_latency_total_ms
            orphan_hooks_cleared = self._orphan_hooks_cleared
            last_window_mps = self._last_window_mps
            created_at = self._created_at
        wire_hooks_pending = self.wire_hooks_pending()
        elapsed = max(time.monotonic() - window_start, 0.001)
        if window_count:
            wire_msgs_per_sec = window_count / elapsed
        else:
            # 窗口刚在 100 条边界复位时，回退到上一完整窗口速率
            wire_msgs_per_sec = last_window_mps
        lifetime_elapsed = max(time.monotonic() - created_at, 0.001)
        wire_lifetime_mps = wire_success / lifetime_elapsed if wire_success else 0.0
        avg_wire_latency_ms = (
            round(wire_latency_total / wire_latency_count, 2)
            if wire_latency_count
            else 0.0
        )
        depth = self.queue_depth
        pending = self.pending_count
        max_depth = self._max_depth
        ratio = (depth + pending) / max_depth if max_depth > 0 else 0.0
        try:
            from .publish_backpressure import note_queue_pressure

            note_queue_pressure(ratio)
        except Exception:
            pass
        return {
            "queue_depth": depth,
            "pending": pending,
            "closed": self._closed,
            "max_depth": max_depth,
            "async_enqueued": async_enqueued,
            "async_rejected": async_rejected,
            "sync_timeouts": sync_timeouts,
            "publish_errors": publish_errors,
            "wire_success_count": wire_success,
            "wire_msgs_per_sec": round(wire_msgs_per_sec, 2),
            "wire_lifetime_mps": round(wire_lifetime_mps, 2),
            "avg_wire_latency_ms": avg_wire_latency_ms,
            "wire_hooks_pending": wire_hooks_pending,
            "orphan_hooks_cleared": orphan_hooks_cleared,
            "is_idle": depth == 0 and pending == 0,
            "backlog_ratio": round(ratio, 4),
            "last_publish": dict(self._last_publish_info),
        }

    def last_publish_info(self) -> dict:
        with self._stats_lock:
            return dict(self._last_publish_info)

    def _payload_size(self, payload) -> int:
        try:
            if isinstance(payload, str):
                return len(payload.encode("utf-8"))
            if isinstance(payload, (bytes, bytearray, memoryview)):
                return len(payload)
            return len(str(payload).encode("utf-8"))
        except Exception:
            return 0

    def _record_last_publish(self, topic, payload, qos, rc, queued=False) -> None:
        info = {
            "topic": topic,
            "payload_bytes": self._payload_size(payload),
            "qos": qos,
            "rc": rc,
            "queued": queued,
            "queue_depth": self.queue_depth,
            "pending": self.pending_count,
            "ts": time.time(),
        }
        with self._stats_lock:
            self._last_publish_info = info
        with self._client_lock:
            client = self._client
        if client is not None:
            try:
                client._x_last_publish_info = dict(info)
            except Exception:
                pass

    def _wait_for_publish_if_needed(self, info, qos: int, force_wait: bool) -> int:
        rc = getattr(info, "rc", 1)
        if rc != 0:
            return rc
        should_wait = force_wait or (qos > 0 and publish_wait_for_ack_enabled())
        if not should_wait or not hasattr(info, "wait_for_publish"):
            return rc
        try:
            ok = info.wait_for_publish(timeout=publish_wait_timeout_sec())
            if ok is False:
                return 1
            return getattr(info, "rc", rc)
        except Exception as e:
            logger.warning(f"MQTT publish wait_for_publish 失败: {e}, client_id={self._client_id}")
            return 1

    def _apply_wire_gap(self, gap_ms: int | None) -> None:
        gap = 0 if gap_ms is None else max(0, int(gap_ms))
        if gap > 0:
            time.sleep(gap / 1000.0)

    def _run(self) -> None:
        while True:
            try:
                item = self._queue.get(timeout=0.5)
            except queue.Empty:
                if self._closed:
                    break
                continue
            if item is self._SENTINEL:
                break
            (
                topic,
                payload,
                qos,
                retain,
                result_holder,
                done,
                force_wait,
                wire_gap,
                hook_id,
            ) = self._parse_queue_item(item)
            wire_started = time.perf_counter()
            with self._pending_lock:
                self._pending += 1
            rc = 1
            try:
                with self._client_lock:
                    client = self._client
                if client is None or not client.is_connected():
                    rc = 1
                    if client is None and getattr(self, "_client_detached", False):
                        logger.warning(
                            f"MQTT publish queue detached，wire 发布跳过: "
                            f"topic={topic}, client_id={self._client_id}"
                        )
                else:
                    # 应用速率限制
                    self._apply_rate_limit()
                    info = client.publish(topic, payload, qos=qos, retain=retain)
                    rc = self._wait_for_publish_if_needed(info, qos, force_wait)
                    if rc == 0 and hasattr(client, "is_connected") and not client.is_connected():
                        rc = 1
                    self._apply_wire_gap(wire_gap)
            except Exception as e:
                with self._stats_lock:
                    self._publish_errors += 1
                logger.error(
                    f"MQTT publish 队列执行失败: {e}, topic={topic}, "
                    f"client_id={self._client_id}",
                    exc_info=True,
                )
                rc = 1
            finally:
                wire_elapsed_ms = (time.perf_counter() - wire_started) * 1000.0
                if rc == 0:
                    with self._stats_lock:
                        self._wire_success_count += 1
                        self._wire_window_count += 1
                        self._wire_latency_total_ms += wire_elapsed_ms
                        self._wire_latency_count += 1
                        if self._wire_window_count >= 100:
                            window_elapsed = max(
                                time.monotonic() - self._wire_window_start, 0.001
                            )
                            self._last_window_mps = (
                                self._wire_window_count / window_elapsed
                            )
                            self._wire_window_start = time.monotonic()
                            self._wire_window_count = 0
                self._record_last_publish(topic, payload, qos, rc, queued=done is None)
                if result_holder is not None:
                    result_holder["rc"] = rc
                with self._pending_lock:
                    self._pending -= 1
                if done is not None:
                    done.set()
                elif rc == 0 and hook_id:
                    hook = self._pop_wire_hook(hook_id)
                    if hook is not None:
                        try:
                            hook(True)
                        except Exception as hook_err:
                            logger.debug(
                                f"MQTT wire hook 失败: {hook_err}, client_id={self._client_id}"
                            )
                elif hook_id:
                    hook = self._pop_wire_hook(hook_id)
                    if hook is not None:
                        try:
                            hook(False)
                        except Exception:
                            pass
                elif rc != 0:
                    logger.debug(
                        f"MQTT 异步 publish wire 失败 rc={rc}: topic={topic}, "
                        f"client_id={self._client_id}"
                    )


def mqtt_client_publish(
    client,
    topic: str,
    payload,
    *,
    qos: int = 0,
    retain: bool = False,
    timeout: float | None = None,
    wait: bool | None = None,
    force_wait: bool = False,
    wire_gap_ms: int | None = None,
):
    """
    统一 publish 入口：优先走 Tab 级 PublishQueue，否则直连 Paho。

    wait=None 时 Worker 默认异步入队；主线程/GUI 强制异步入队（不阻塞 UI）。
    """
    if client is None:
        return SimpleNamespace(rc=1, queued=False)
    from .publish_async_policy import should_publish_async

    publish_queue = getattr(client, "_x_publish_queue", None)
    if publish_queue is not None and not getattr(publish_queue, "_closed", False):
        if should_publish_async(wait):
            ok = publish_queue.publish_async(
                topic,
                payload,
                qos=qos,
                retain=retain,
                force_wait=force_wait,
                wire_gap_ms=wire_gap_ms,
            )
            return SimpleNamespace(rc=0 if ok else 1, queued=ok)
        ok = publish_queue.publish(
            topic,
            payload,
            qos=qos,
            retain=retain,
            timeout=timeout,
            force_wait=force_wait,
            wire_gap_ms=wire_gap_ms,
        )
        return SimpleNamespace(rc=0 if ok else 1, queued=False)
    info = client.publish(topic, payload, qos=qos, retain=retain)
    if force_wait or (qos > 0 and publish_wait_for_ack_enabled()):
        try:
            if hasattr(info, "wait_for_publish"):
                ok = info.wait_for_publish(timeout=publish_wait_timeout_sec())
                if ok is False:
                    return SimpleNamespace(rc=1, queued=False)
        except Exception:
            return SimpleNamespace(rc=1, queued=False)
    return info
