from utils.async_task import AsyncTask, AsyncTaskFinishedSignal
import os

from utils.logger import global_logger as logger


class AsyncPublishTask(AsyncTask):
    """单文件异步发布任务（委托共享 PublishContext）。"""

    def __init__(
        self,
        mqtt_client,
        file_path,
        tab_title,
        client_id,
        topic,
        signal: AsyncTaskFinishedSignal,
        publish_context,
        on_minute=False,
        increment_value=None,
        target_point_keys=None,
        period_group_ms=None,
    ):
        super().__init__(signal)
        self.mqtt_client = mqtt_client
        self.file_path = file_path
        self.tab_title = tab_title
        self.client_id = client_id
        self.topic = topic
        self.publish_context = publish_context
        self.on_minute = on_minute
        self.increment_value = increment_value
        self.target_point_keys = target_point_keys
        self.period_group_ms = period_group_ms

    def run(self) -> None:
        task_id = id(self)
        try:
            if self._is_cancelled:
                return

            if not self.mqtt_client:
                logger.warning(f"异步发布任务 {task_id} 缺少MQTT客户端: {self.client_id}")
                return

            if not self.publish_context:
                logger.warning(f"异步发布任务 {task_id} 缺少 PublishContext: {self.client_id}")
                return

            filename = os.path.basename(self.file_path)

            from utils.disabled_files_store import is_file_disabled

            if is_file_disabled(self.tab_title, filename):
                return

            if self._is_cancelled:
                return

            message = self.publish_context.build_message(
                self.file_path,
                on_minute=self.on_minute,
                increment_value=self.increment_value,
                target_point_keys=self.target_point_keys,
                period_group_ms=self.period_group_ms,
            )

            if self._is_cancelled or not message:
                if not message:
                    logger.warning(
                        f"获取消息失败，跳过发布: {self.client_id}, "
                        f"文件: {filename}"
                    )
                return

            if not self.mqtt_client.is_connected():
                logger.warning(f"MQTT客户端未连接，跳过发布: {self.client_id}")
                return

            success = self.publish_context.publish(
                self.mqtt_client, self.topic, message, self.file_path
            )
            if not success:
                logger.warning(
                    f"发布报文失败: {self.client_id}, 主题: {self.topic}, 文件: {filename}"
                )
        except Exception as e:
            logger.error(f"异步发布失败: {e}", exc_info=True)
        finally:
            self._cleanup()

    def _cleanup(self):
        try:
            self.mqtt_client = None
            self.publish_context = None
            self.file_path = None
            self.tab_title = None
            self.client_id = None
            self.topic = None
            self.on_minute = None
            self.increment_value = None
            self.target_point_keys = None
            self.period_group_ms = None
        except Exception as e:
            logger.error(f"清理异步发布任务资源失败: {e}")


class AsyncBatchPublishTask(AsyncTask):
    """批量异步发布：一轮 tick 一个任务，内部并行组装。"""

    def __init__(
        self,
        mqtt_client,
        topic,
        requests,
        signal: AsyncTaskFinishedSignal,
        outbound_pipeline,
        on_finished=None,
    ):
        super().__init__(signal)
        self.mqtt_client = mqtt_client
        self.topic = topic
        self.requests = requests
        self.outbound_pipeline = outbound_pipeline
        self._on_finished = on_finished

    def run(self) -> None:
        try:
            if self._is_cancelled:
                return
            if not self.mqtt_client or not self.outbound_pipeline:
                return

            self.outbound_pipeline.publish_files(
                self.mqtt_client,
                self.topic,
                self.requests,
                cancel_check=lambda: self._is_cancelled,
                connected_check=self._is_connected,
            )
        except Exception as e:
            logger.error(f"批量异步发布失败: {e}", exc_info=True)
        finally:
            self._cleanup()
            cb = self._on_finished
            self._on_finished = None
            if cb:
                try:
                    cb(self)
                except Exception as cb_e:
                    logger.error(f"批量发布完成回调失败: {cb_e}")

    def _is_connected(self):
        if not self.mqtt_client:
            return False
        return self.mqtt_client.is_connected()

    def _cleanup(self):
        try:
            self.mqtt_client = None
            self.outbound_pipeline = None
            self.requests = None
            self.topic = None
        except Exception as e:
            logger.error(f"清理批量发布任务资源失败: {e}")
