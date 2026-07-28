"""Manual cycle QTimer and async batch publish task submission."""

from PyQt6.QtCore import QTimer

from utils.async_task import global_task_manager
from utils.logger import global_logger
from utils.mqtt.mqtt_async import AsyncBatchPublishTask


class MqttPublishTimerMixin:
    """Mixin for MqttPublishManager timer and batch publish helpers."""

    def _get_publish_queue_stats(self):
        client = getattr(self, "client", None)
        if client is None:
            return None
        publish_queue = getattr(client, "_x_publish_queue", None)
        if publish_queue is None:
            conn = getattr(client, "connection_manager", None)
            publish_queue = getattr(conn, "publish_queue", None) if conn else None
        if publish_queue is None:
            return None
        try:
            return publish_queue.get_stats()
        except Exception:
            return None

    def _is_client_connected(self) -> bool:
        client = getattr(self, "client", None)
        if client is None:
            return False
        is_connected = getattr(client, "is_connected", None)
        if callable(is_connected):
            return bool(is_connected())
        return False

    def _on_batch_publish_finished(self, task):
        stats = self._get_publish_queue_stats()
        wire_enqueued = getattr(task, "_wire_enqueued", None)
        with self._tasks_lock:
            try:
                self._published_tasks.remove(task)
            except ValueError:
                pass
        if stats is None:
            return
        if not stats.get("is_idle", True):
            global_logger.debug(
                f"批量发布任务已结束，wire 仍在 drain: "
                f"queue_depth={stats.get('queue_depth')}, "
                f"pending={stats.get('pending')}, "
                f"tab={getattr(self, 'tab_title', '')}"
                + (
                    f", enqueued={wire_enqueued}"
                    if wire_enqueued is not None
                    else ""
                )
            )
        elif wire_enqueued:
            global_logger.debug(
                f"批量发布 wire drain 完成: enqueued={wire_enqueued}, "
                f"tab={getattr(self, 'tab_title', '')}"
            )

    def _prune_finished_publish_tasks(self) -> int:
        with self._tasks_lock:
            before = len(self._published_tasks)
            self._published_tasks = [
                t for t in self._published_tasks if getattr(t, "is_running", False)
            ]
            return before - len(self._published_tasks)

    def _ensure_manual_cycle_timer(self):
        if self._manual_cycle_timer is None:
            self._manual_cycle_timer = QTimer(self)
            self._manual_cycle_timer.setSingleShot(True)
            self._manual_cycle_timer.timeout.connect(self._on_manual_cycle_timeout)

    def _on_manual_cycle_timeout(self):
        try:
            if self.is_publishing:
                self._publish_message()
        except Exception as e:
            global_logger.error(f"手动模式周期发布失败: {e}")

    def _schedule_manual_cycle(self, delay_ms):
        if not self.is_publishing:
            return
        self._ensure_manual_cycle_timer()
        try:
            if self._manual_cycle_timer.isActive():
                self._manual_cycle_timer.stop()
        except RuntimeError:
            pass
        self._manual_cycle_timer.start(max(int(delay_ms), 100))

    def _stop_manual_cycle_timer(self):
        timer = getattr(self, "_manual_cycle_timer", None)
        if timer is None:
            return
        try:
            if timer.isActive():
                timer.stop()
        except RuntimeError:
            pass
        try:
            timer.timeout.disconnect()
        except (TypeError, RuntimeError):
            pass

    def _submit_batch_publish(self, topic, requests):
        """提交一轮批量异步发布（单 QRunnable + 内部并行 build）。"""
        if not requests:
            return
        stats = self._get_publish_queue_stats()
        if stats:
            from utils.mqtt_engine.publish_backpressure import should_defer_outbound_publish

            if should_defer_outbound_publish(
                stats,
                connected=self._is_client_connected(),
            ):
                if getattr(self, "is_publishing", False) and self._is_client_connected():
                    global_logger.warning(
                        f"批量发布 defer: queue_depth={stats.get('queue_depth')}, "
                        f"pending={stats.get('pending')}, "
                        f"wire_hooks={stats.get('wire_hooks_pending')}, "
                        f"tab={getattr(self, 'tab_title', '')}"
                    )
                else:
                    global_logger.debug(
                        f"批量发布 defer: queue_depth={stats.get('queue_depth')}, "
                        f"pending={stats.get('pending')}, "
                        f"wire_hooks={stats.get('wire_hooks_pending')}, "
                        f"tab={getattr(self, 'tab_title', '')}"
                    )
                return
        task = AsyncBatchPublishTask(
            self.client,
            topic,
            requests,
            global_task_manager.get_signal(),
            self.outbound_pipeline,
            on_finished=self._on_batch_publish_finished,
        )
        with self._tasks_lock:
            self._published_tasks.append(task)
        global_task_manager.submit_task(task)
        self._prune_finished_publish_tasks()

