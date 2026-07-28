"""Start/stop publishing and publish health monitoring."""

import time


from utils.logger import global_logger
from utils.mqtt.mqtt_publish_timing import delay_ms_until_next_minute
from utils.mqtt_engine.debounced_config_writer import global_debounced_config_writer
from utils.mqtt_engine.resource_lifecycle import sweep_tab_publish_resources


class MqttPublishLifecycleMixin:
    """Mixin for MqttPublishManager start/stop and monitor timers."""

    def start_publishing(self, publish_mode="自动", publish_interval=1000, current_file=None, on_minute=False, publish_config=None):
        """
        开始发布报文
        发布将持续进行直到手动停止或连接断开
        """
        if not self.client:
            return False
        
        # 检查是否已经在发布中，避免重复启动
        if self.is_publishing:
            return True
        
        self.is_publishing = True
        self.publish_mode = publish_mode
        self.on_minute = on_minute

        if on_minute:
            self.publish_interval = 60000

        self.current_file = current_file
        
        # 重置发布计数器，确保本次发布的计数准确
        from .mqtt_counter_manager import global_counter_manager
        global_counter_manager.reset_publish_count(self.tab_title)
        
        # 保存完整的发布控制配置到配置文件（延迟写盘，不阻塞主线程）
        if publish_config:
            try:
                from utils.mqtt_engine.debounced_config_writer import global_debounced_config_writer

                global_debounced_config_writer.schedule_publish_control_patch(
                    self.tab_title, publish_config
                )
            except Exception as e:
                global_logger.error(f"保存发布控制配置失败: {e}")
        
        # 根据发布模式选择不同的发布流程
        if publish_mode == "自动":
            self._start_auto_publishing()
        else:
            # 手动模式：使用原有逻辑
            if on_minute:
                self.publish_interval = self._get_corrected_interval(publish_interval)
            else:
                self.publish_interval = publish_interval
            
            if on_minute:
                time_until_next_minute = delay_ms_until_next_minute()
                
                if time_until_next_minute < 1000:
                    self._publish_message()
                else:
                    self._schedule_manual_cycle(time_until_next_minute)
            else:
                self._publish_message()
        
        # 启动发布状态监控定时器
        from PyQt6.QtCore import QTimer
        def create_and_start_monitor_timer():
            if not self.publish_monitor_timer:
                self.publish_monitor_timer = QTimer(self)
                self.publish_monitor_timer.timeout.connect(self._check_publish_status)
                monitor_interval = max(self._get_effective_publish_interval() * 2, 30000)
                self.publish_monitor_timer.start(monitor_interval)
        QTimer.singleShot(0, create_and_start_monitor_timer)
        
        return True
    

    
    def _get_effective_publish_interval(self):
        """
        获取有效的发布间隔（考虑发布模式）

        Returns:
            int: 有效的发布间隔（毫秒）
        """
        if self.on_minute:
            return 60000
        elif self.publish_mode == "自动":
            if self.period_groups_cache:
                max_period = max(self.period_groups_cache.keys())
                return max_period
            return 60000
        else:
            return self.publish_interval

    def _check_publish_status(self):
        """
        检查发布状态，确保发布正常进行
        """
        try:
            if not self.is_publishing:
                return

            current_time = time.time()
            effective_interval_ms = self._get_effective_publish_interval()
            expected_interval = effective_interval_ms / 1000
            max_allowed_interval = expected_interval * 2.5

            if current_time - self.last_publish_time > max_allowed_interval:
                global_logger.warning(f"发布可能已停止，上次发布时间: {self.last_publish_time}, 当前时间: {current_time}, 发布模式: {'整分钟' if self.on_minute else self.publish_mode}, 预期间隔: {expected_interval}秒")
                
                # 检查待处理定时器状态（手动模式使用单一 _manual_cycle_timer）
                manual_timer = getattr(self, "_manual_cycle_timer", None)
                manual_active = (
                    manual_timer is not None
                    and manual_timer.isActive()
                )
                if self.pending_timers:
                    active_timers = [timer for timer in self.pending_timers if timer.isActive()]
                    if not active_timers and not manual_active:
                        global_logger.warning("无活跃定时器，尝试重新安排发布")
                        try:
                            self._publish_message()
                        except Exception as e:
                            global_logger.error(f"重新安排发布失败: {e}")
                elif self.publish_mode == "自动":
                    global_logger.warning("自动模式发布停滞，尝试重连后恢复")
                    try:
                        self.resume_after_reconnect()
                    except Exception as e:
                        global_logger.error(f"自动模式重连后恢复发布失败: {e}")
                elif self.publish_mode != "自动" and not manual_active:
                    global_logger.warning("手动模式无活跃周期定时器，尝试重新安排发布")
                    try:
                        self._publish_message()
                    except Exception as e:
                        global_logger.error(f"重新安排发布失败: {e}")
                
                # 检查客户端连接状态
                if self.client and hasattr(self.client, 'is_connected') and not self.client.is_connected():
                    global_logger.warning("MQTT客户端未连接，发布可能已停止")

            sweep_tab_publish_resources(self)
        except Exception as e:
            global_logger.error(f"检查发布状态失败: {e}")
    
    def _cancel_inflight_publish_tasks(self) -> int:
        """取消在途异步发布任务（不断开 is_publishing）。"""
        cancelled_count = 0
        lock = getattr(self, "_tasks_lock", None)
        if lock is None:
            return 0
        with lock:
            for task in self._published_tasks:
                if task.cancel():
                    cancelled_count += 1
            self._published_tasks.clear()
        return cancelled_count

    def on_broker_disconnect(self):
        """Broker 异常断线协作：取消在途任务并清理断连重试定时器。"""
        try:
            cancelled = self._cancel_inflight_publish_tasks()
            cleared_timers = 0
            if hasattr(self, "_clear_disconnect_retry_timers"):
                cleared_timers = self._clear_disconnect_retry_timers()
            if cancelled or cleared_timers:
                global_logger.debug(
                    f"Broker 断线协作: 取消任务={cancelled}, "
                    f"清理重试定时器={cleared_timers}, tab={self.tab_title}"
                )
        except Exception as e:
            global_logger.error(f"Broker 断线发布协作失败: {e}", exc_info=True)

    def _reattach_publish_queue(self) -> bool:
        """重连后将 PublishQueue 重新绑定到当前 MQTT client。"""
        client = getattr(self, "client", None)
        if client is None:
            return False
        publish_queue = getattr(client, "_x_publish_queue", None)
        if publish_queue is None:
            conn = getattr(client, "connection_manager", None)
            publish_queue = getattr(conn, "publish_queue", None) if conn else None
        if publish_queue is None:
            return False
        try:
            publish_queue.set_client(client)
            return True
        except Exception as e:
            global_logger.warning(
                f"重连后恢复 publish 队列绑定失败: {e}, tab={self.tab_title}"
            )
            return False

    def record_wire_publish_success(self) -> None:
        """wire 成功后更新发布时间戳，供健康监控使用。"""
        self.last_publish_time = time.time()

    def resume_after_reconnect(self) -> bool:
        """Broker 异常断线重连后恢复发布链路（保持 is_publishing 不变）。"""
        if not self.is_publishing:
            return False
        if not self._is_client_connected():
            return False

        self._reattach_publish_queue()

        if self.publish_mode == "自动":
            from utils.mqtt_engine.publish_scheduler import global_publish_scheduler

            cache_ok = bool(getattr(self, "period_groups_cache", None))
            scheduler_ok = global_publish_scheduler.has_active_owner(self.tab_title)
            if not cache_ok or not scheduler_ok:
                self._start_auto_publishing()
        else:
            manual_timer = getattr(self, "_manual_cycle_timer", None)
            manual_active = (
                manual_timer is not None and manual_timer.isActive()
            )
            if not manual_active:
                self._publish_message()

        global_logger.info(
            f"重连后恢复发布，tab={self.tab_title}, mode={self.publish_mode}"
        )
        return True

    def stop_publishing(self):
        """
        停止发布报文
        确保所有线程和任务都被完全销毁
        """
        try:
            self.is_publishing = False

            if getattr(self, '_topology_refresh_timer', None) is not None:
                try:
                    self._topology_refresh_timer.stop()
                except Exception:
                    pass
            
            # 停止主定时器
            if self.publish_timer is not None:
                try:
                    if self.publish_timer.isActive():
                        self.publish_timer.stop()
                except RuntimeError:
                    pass

            self._stop_manual_cycle_timer()
            
            # 停止发布状态监控定时器
            if hasattr(self, 'publish_monitor_timer') and self.publish_monitor_timer is not None:
                try:
                    if self.publish_monitor_timer.isActive():
                        self.publish_monitor_timer.stop()
                except RuntimeError:
                    pass
            
            # 清理待处理定时器
            for timer in self.pending_timers:
                try:
                    if timer.isActive():
                        timer.stop()
                    try:
                        timer.timeout.disconnect()
                    except TypeError:
                        pass
                except RuntimeError:
                    pass
            self.pending_timers.clear()
            
            # 清理自动模式周期组定时器
            self._cleanup_period_timers()
            
            # 取消异步任务
            cancelled_count = 0
            lock = getattr(self, "_tasks_lock", None)
            if lock is not None:
                with lock:
                    for task in self._published_tasks:
                        if task.cancel():
                            cancelled_count += 1
                    self._published_tasks.clear()
            
            # 重置整分钟模式基准时间
            self.minute_base_time = None

            try:
                global_debounced_config_writer.flush(self.tab_title)
            except Exception as e:
                global_logger.error(f"flush 延迟配置失败: {e}", exc_info=True)

            try:
                from utils.mqtt_processing.file_reader import FileReader
                from utils.tab_device_listing import list_tab_device_entries

                for _name, file_path in list_tab_device_entries(self.tab_title):
                    FileReader.invalidate_cache(file_path, tab_title=self.tab_title)
            except Exception as cache_e:
                global_logger.debug(f"停止发布时清理文件缓存失败: {cache_e}")

            sweep_tab_publish_resources(self)
            
            # 非阻塞延迟二次清理（替代 time.sleep(0.3)）
            self._schedule_deferred_task_cleanup(300)
            
            return True
        except Exception as e:
            global_logger.error(f"停止发布失败: {e}", exc_info=True)
            return False
    
