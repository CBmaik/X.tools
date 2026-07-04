"""Manual / interval / on-minute MQTT file publishing."""

import os
import time

from utils.logger import global_logger
from utils.mqtt.mqtt_publish_timing import (
    delay_ms_until_next_minute,
    delay_ms_until_next_minute_from_base,
    floor_minute_epoch,
    tab_stagger_ms,
)
from utils.mqtt_engine.outbound_pipeline import PublishFileRequest


class MqttManualPublishMixin:
    """Mixin for MqttPublishManager manual publish path."""

    def _publish_message(self):
        """
        发布单个报文
        """
        try:
            if not hasattr(self, 'client') or not self.client or not self.is_publishing:
                return
            
            # 更新上次发布时间戳
            self.last_publish_time = time.time()
            
            # 整分钟模式下，如果是第一次发布，设置基准时间
            if self.on_minute and self.minute_base_time is None:
                self.minute_base_time = floor_minute_epoch(self.last_publish_time)
            
            # 检查客户端是否已连接，如果未连接，延迟后重试
            if not self.client.is_connected():
                self._schedule_manual_cycle(1000)
                return
            
            # 再次检查发布状态，确保在执行发布操作前状态仍然有效
            if not self.is_publishing:
                return

            stats = self._get_publish_queue_stats()
            if stats:
                from utils.mqtt_engine.publish_backpressure import should_defer_outbound_publish

                if should_defer_outbound_publish(
                    stats,
                    connected=self._is_client_connected(),
                ):
                    global_logger.debug(
                        f"手动/间隔发布 defer: queue_depth={stats.get('queue_depth')}, "
                        f"pending={stats.get('pending')}, "
                        f"wire_hooks={stats.get('wire_hooks_pending')}, "
                        f"tab={self.tab_title}"
                    )
                else:
                    self._publish_message_body()
            else:
                self._publish_message_body()
        except Exception as e:
            global_logger.error(f"发布报文失败: {e}")
        
        # 发布完成后启动下一次循环（单一 QTimer，避免 pending_timers 无界增长）
        try:
            if not self.is_publishing:
                return

            if self.on_minute:
                now = time.time()
                if self.minute_base_time is not None:
                    delay_time = delay_ms_until_next_minute_from_base(self.minute_base_time, now)
                else:
                    delay_time = max(delay_ms_until_next_minute(now), 100)
                delay_time += tab_stagger_ms(getattr(self, "tab_title", None))
            else:
                delay_time = self.publish_interval

            self._schedule_manual_cycle(delay_time)
        except Exception as e:
            global_logger.error(f"设置下次发布定时器失败: {e}")

    def _publish_message_body(self):
        """执行实际发布（背压检查通过后调用）。"""
        if self.on_minute:
            try:
                tab_folder = os.path.join(self.messagebody_dir, self.tab_title)
                if os.path.exists(tab_folder):
                    global_logger.debug(f"整分钟模式发布: 目录={tab_folder}")
                    if not self.is_publishing:
                        global_logger.debug("整分钟模式发布已停止，跳过本次发布")
                        return
                    self._publish_all_files_async(tab_folder)
            except Exception as e:
                global_logger.error(f"整分钟模式发布失败: {e}")
        elif self.current_file:
            try:
                tab_folder = os.path.join(self.messagebody_dir, self.tab_title)
                file_path = os.path.join(tab_folder, self.current_file)
                self._publish_from_file(file_path)
            except Exception as e:
                global_logger.error(f"单文件发布失败: {e}")
        else:
            try:
                tab_folder = os.path.join(self.messagebody_dir, self.tab_title)
                if os.path.exists(tab_folder):
                    self._publish_all_files_async(tab_folder)
            except Exception as e:
                global_logger.error(f"默认模式发布失败: {e}")

    
    def _publish_all_files_async(self, tab_folder):
        """
        异步发布文件夹中的所有文件
        """
        # 检查发布状态，避免执行已停止的任务
        if not self.is_publishing:
            return
            
        # 检查客户端连接状态
        if not self.client or not self.client.is_connected():
            return
            
        # 确保目录存在
        if not os.path.exists(tab_folder):
            global_logger.warning(f"文件夹不存在: {tab_folder}")
            return
        
        # 计算本轮统一的增量值（仅在整分钟模式下）
        increment_value = None
        if self.on_minute:
            increment_value = self._compute_and_persist_incremental_value()
        
        # 获取所有设备文件（支持Excel和DB格式）
        from utils.tab_device_listing import list_tab_device_entries

        device_files = list_tab_device_entries(self.tab_title)
        
        if device_files:
            if not self.is_publishing:
                return

            topic = self.config.get('topic', f'test/{self.client_id.lower()}')
            requests = [
                PublishFileRequest(
                    file_path,
                    on_minute=self.on_minute,
                    increment_value=increment_value,
                )
                for _filename, file_path in device_files
            ]
            self._submit_batch_publish(topic, requests)
    
    def _publish_from_file(self, file_path):
        """
        从文件中发布报文（异步批量通道，主线程不阻塞）。

        走 _submit_batch_publish → AsyncBatchPublishTask（QThreadPool worker）：
        build_message + wire publish 都在 worker 线程，主线程不再同步 build /
        同步等待 wire（修复大量数据发布时 UI 冻结）。与 _publish_all_files_async
        同款异步路径，复用其背压检查与任务追踪。
        """
        try:
            # 检查发布状态
            if not self.is_publishing:
                return

            # 检查客户端连接状态
            if not self.client or not self.client.is_connected():
                global_logger.warning(f"客户端未连接，跳过发布文件: {file_path}")
                return

            # 检查文件是否存在
            from utils.tab_device_listing import device_path_exists

            if not device_path_exists(file_path):
                global_logger.warning(f"跳过不存在的文件: {file_path}")
                return

            topic = self.config.get('topic', f'test/{self.client_id.lower()}')
            # 整分钟模式下计算本轮统一增量值（轻量，与多文件路径一致）
            increment_value = (
                self._compute_and_persist_incremental_value()
                if self.on_minute
                else None
            )
            requests = [
                PublishFileRequest(
                    file_path,
                    on_minute=self.on_minute,
                    increment_value=increment_value,
                )
            ]
            self._submit_batch_publish(topic, requests)
        except Exception as e:
            global_logger.error(f"从文件发布报文失败: {file_path}, 错误: {e}", exc_info=True)
    
