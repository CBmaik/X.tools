"""出站 Pipeline：并行组装报文、顺序 publish。"""

import os
import time
from concurrent.futures import wait, FIRST_COMPLETED

from utils.logger import global_logger as logger

from .outbound_worker_pool import global_outbound_build_pool
from .performance_config import outbound_build_parallel_max


class PublishFileRequest:
    """单文件发布请求参数。"""

    __slots__ = (
        "file_path",
        "on_minute",
        "increment_value",
        "target_point_keys",
        "period_group_ms",
    )

    def __init__(
        self,
        file_path,
        *,
        on_minute=False,
        increment_value=None,
        target_point_keys=None,
        period_group_ms=None,
    ):
        self.file_path = file_path
        self.on_minute = on_minute
        self.increment_value = increment_value
        self.target_point_keys = target_point_keys
        self.period_group_ms = period_group_ms


class MqttOutboundPipeline:
    """复用 PublishContext，在 GlobalOutboundBuildPool 中并行 build（与入站 L1 隔离）。"""

    def __init__(self, publish_context, worker_pool=None):
        self._ctx = publish_context
        self._pool = worker_pool or global_outbound_build_pool
        self._disabled_log_times = {}

    def publish_files(
        self,
        mqtt_client,
        topic,
        requests,
        *,
        cancel_check=None,
        connected_check=None,
    ):
        """
        并行组装、顺序发布。

        Returns:
            int: 成功发布条数
        """
        if not mqtt_client or not topic or not requests:
            return 0
        if cancel_check and cancel_check():
            return 0
        if connected_check and not connected_check():
            return 0

        publish_queue = getattr(mqtt_client, "_x_publish_queue", None)
        queue_stats = publish_queue.get_stats() if publish_queue else None
        from utils.mqtt_engine.publish_backpressure import should_defer_outbound_publish

        connected = True
        if connected_check:
            connected = bool(connected_check())
        else:
            is_connected = getattr(mqtt_client, "is_connected", None)
            if callable(is_connected):
                connected = bool(is_connected())

        if should_defer_outbound_publish(queue_stats, connected=connected):
            logger.debug(
                f"出站 publish defer: queue_depth={queue_stats.get('queue_depth') if queue_stats else 0}, "
                f"tab={self._ctx.tab_title}"
            )
            return 0

        from utils.disabled_files_store import is_file_disabled

        from utils.tab_device_listing import device_path_exists

        tab_title = self._ctx.tab_title
        valid = []
        for req in requests:
            if cancel_check and cancel_check():
                break
            filename = os.path.basename(req.file_path)
            if is_file_disabled(tab_title, filename):
                self._log_disabled_skip(tab_title, filename)
                continue
            if not device_path_exists(req.file_path):
                continue
            valid.append(req)

        if not valid:
            return 0

        built = self._build_parallel(
            valid, cancel_check, connected_check, mqtt_client=mqtt_client
        )
        if not built:
            return 0

        # 组装期间队列可能已积压：仍尽量发出已组装报文，但若已断连则直接放弃
        if connected_check and not connected_check():
            return 0
        if publish_queue is not None:
            queue_stats = publish_queue.get_stats()
            if should_defer_outbound_publish(queue_stats, connected=True):
                logger.debug(
                    f"出站 publish 组装后积压，限速发送已组装报文: "
                    f"built={len(built)}, depth={queue_stats.get('queue_depth')}, "
                    f"tab={self._ctx.tab_title}"
                )

        from utils.mqtt_engine.publish_backpressure import publish_merge_allowed

        if publish_merge_allowed() and len(built) > 1:
            messages = [msg for _, msg in built]
            file_paths = [req.file_path for req, _ in built]
            return self._ctx.publish_batch(
                mqtt_client, topic, messages, file_paths
            )

        published = 0
        for req, message in built:
            if cancel_check and cancel_check():
                break
            if connected_check and not connected_check():
                break
            if self._ctx.publish(mqtt_client, topic, message, req.file_path):
                published += 1
            else:
                logger.warning(
                    f"发布报文失败: 主题: {topic}, 文件: {os.path.basename(req.file_path)}"
                )

        return published

    def _build_parallel(self, valid, cancel_check, connected_check, mqtt_client=None):
        """限流并行 submit，避免单轮占满全局线程池；积压时停止提交新组装。"""
        base_parallel = outbound_build_parallel_max()
        publish_queue = getattr(mqtt_client, "_x_publish_queue", None) if mqtt_client else None
        from .publish_backpressure import (
            effective_outbound_build_parallel,
            should_defer_outbound_publish,
        )

        def _queue_stats():
            return publish_queue.get_stats() if publish_queue else None

        def _connected():
            if connected_check:
                return bool(connected_check())
            return True

        max_parallel = effective_outbound_build_parallel(
            base=base_parallel,
            queue_stats=_queue_stats(),
        )
        pending = {}
        built = []
        req_iter = iter(valid)
        stop_submit = False

        def _drain_done(done_futs):
            for fut in done_futs:
                req = pending.pop(fut, None)
                if req is None:
                    continue
                try:
                    message = fut.result()
                except Exception as e:
                    logger.error(
                        f"并行组装报文失败: {req.file_path}, {e}",
                        exc_info=True,
                    )
                    continue
                if message:
                    built.append((req, message))
                else:
                    logger.warning(f"获取消息失败，跳过发布: {req.file_path}")

        while True:
            if not stop_submit:
                stats = _queue_stats()
                max_parallel = effective_outbound_build_parallel(
                    base=base_parallel,
                    queue_stats=stats,
                )
                if should_defer_outbound_publish(stats, connected=_connected()):
                    stop_submit = True
                    logger.debug(
                        f"出站 assemble 中止新提交: backlog, built={len(built)}, "
                        f"pending={len(pending)}, tab={self._ctx.tab_title}"
                    )

            while not stop_submit and len(pending) < max_parallel:
                if cancel_check and cancel_check():
                    stop_submit = True
                    break
                if not _connected():
                    stop_submit = True
                    break
                try:
                    req = next(req_iter)
                except StopIteration:
                    break
                fut = self._pool.submit(self._build_one, req)
                pending[fut] = req

            if not pending:
                break

            done, _ = wait(set(pending.keys()), return_when=FIRST_COMPLETED)
            _drain_done(done)

            if cancel_check and cancel_check():
                break
            if not _connected():
                break

        if pending:
            done, _ = wait(set(pending.keys()))
            _drain_done(done)

        return built

    def _build_one(self, req):
        return self._ctx.build_message(
            req.file_path,
            on_minute=req.on_minute,
            increment_value=req.increment_value,
            target_point_keys=req.target_point_keys,
            period_group_ms=req.period_group_ms,
        )

    def _log_disabled_skip(self, tab_title, filename):
        key = f"disabled_log_{tab_title}_{filename}"
        now = time.time()
        if now - self._disabled_log_times.get(key, 0) > 60:
            logger.info(f"文件已禁用，跳过发送: {filename}")
            self._disabled_log_times[key] = now
