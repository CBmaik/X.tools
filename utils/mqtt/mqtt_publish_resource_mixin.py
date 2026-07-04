"""Publish manager resource teardown and thread-pool idle checks."""

from utils.logger import global_logger
from utils.mqtt_engine.debounced_config_writer import global_debounced_config_writer
from utils.mqtt_engine.publish_scheduler import global_publish_scheduler


class MqttPublishResourceMixin:
    """Mixin for MqttPublishManager cleanup and destroy checks."""

    def _cancel_deferred_task_cleanup(self) -> None:
        timer = getattr(self, "_deferred_cleanup_timer", None)
        if timer is None:
            return
        try:
            timer.stop()
            try:
                timer.timeout.disconnect(self._deferred_publish_task_cleanup)
            except (TypeError, RuntimeError):
                pass
        except RuntimeError:
            pass
        self._deferred_cleanup_timer = None

    def _schedule_deferred_task_cleanup(self, delay_ms: int = 300) -> None:
        """非阻塞延迟二次清理（替代 time.sleep）。"""
        if getattr(self, "_cleaned_up", False):
            return
        from PyQt6.QtCore import QTimer

        self._cancel_deferred_task_cleanup()
        timer = QTimer(self)
        timer.setSingleShot(True)
        timer.timeout.connect(self._deferred_publish_task_cleanup)
        timer.start(max(0, int(delay_ms)))
        self._deferred_cleanup_timer = timer

    def _deferred_publish_task_cleanup(self):
        """延迟清理已取消的异步发布任务（非阻塞，替代 time.sleep）。"""
        if getattr(self, "_cleaned_up", False):
            return
        lock = getattr(self, "_tasks_lock", None)
        if lock is None:
            return
        try:
            with lock:
                tasks = getattr(self, "_published_tasks", None) or []
                if tasks:
                    for task in tasks:
                        task.cancel()
                    tasks.clear()
            from utils.async_task import global_task_manager
            global_task_manager._cleanup_finished_tasks()
        except Exception as e:
            global_logger.error(f"延迟清理发布任务失败: {e}", exc_info=True)
        finally:
            self._deferred_cleanup_timer = None
    
    def is_thread_destroyed(self):
        """
        检查线程是否已完全销毁
        """
        # 检查发布状态
        if self.is_publishing:
            return False
        
        # 检查定时器状态
        if self.publish_timer and self.publish_timer.isActive():
            return False
        
        # 检查待处理定时器
        try:
            if self.pending_timers:
                for timer in self.pending_timers:
                    if timer and timer.isActive():
                        return False
        except Exception:
            pass
        
        # 检查自动模式周期组调度（PublishScheduler）
        try:
            if global_publish_scheduler.has_active_owner(self.tab_title):
                return False
        except Exception:
            pass
        
        # 兼容：旧 QTimer 路径若仍存在
        try:
            if self.period_timers:
                for timers in self.period_timers.values():
                    for timer in timers:
                        if timer and timer.isActive():
                            return False
            # 检查循环定时器
            if self._recurring_timers:
                for timer in self._recurring_timers.values():
                    if timer and timer.isActive():
                        return False
        except Exception:
            pass
        
        # 检查异步任务
        try:
            lock = getattr(self, "_tasks_lock", None)
            if lock is not None:
                with lock:
                    if len(self._published_tasks) > 0:
                        return False
        except Exception:
            pass
        
        # 检查全局任务管理器的线程池状态
        try:
            from utils.async_task import global_task_manager
            if global_task_manager.thread_pool.activeThreadCount() > 0:
                # 允许有少量活跃线程（例如1-2个），因为线程池可能会保留一些空闲线程
                if global_task_manager.thread_pool.activeThreadCount() > 2:
                    return False
        except (RuntimeError, AttributeError):
            # 如果线程池已被销毁，认为线程已销毁
            pass
        
        return True
    
    def cleanup(self):
        """
        清理所有资源
        """
        try:
            self._cleaned_up = True
            self._cancel_deferred_task_cleanup()

            client_id = getattr(self, 'client_id', 'unknown')
            global_logger.info(f"开始清理MQTT发布管理器资源，客户端ID: {client_id}")
            
            # 停止发布与手动模式循环定时器
            try:
                self._stop_manual_cycle_timer()
                manual_timer = getattr(self, "_manual_cycle_timer", None)
                if manual_timer is not None:
                    try:
                        manual_timer.timeout.disconnect()
                    except (TypeError, RuntimeError):
                        pass
                    try:
                        manual_timer.deleteLater()
                    except RuntimeError:
                        pass
                    self._manual_cycle_timer = None
            except Exception as manual_e:
                global_logger.error(f"清理手动模式循环定时器失败: {manual_e}")

            try:
                if self.is_publishing:
                    self.stop_publishing()
            except Exception as stop_e:
                global_logger.error(f"停止发布失败: {stop_e}")

            try:
                global_debounced_config_writer.flush(self.tab_title)
            except Exception as flush_e:
                global_logger.error(f"cleanup flush 延迟配置失败: {flush_e}")
            
            # 清理发布定时器
            try:
                if self.publish_timer is not None:
                    try:
                        self.publish_timer.stop()
                    except RuntimeError:
                        pass
                    try:
                        self.publish_timer.timeout.disconnect()
                    except (TypeError, RuntimeError):
                        pass
                    try:
                        self.publish_timer.deleteLater()
                    except RuntimeError:
                        pass
                    self.publish_timer = None
            except Exception as timer_e:
                global_logger.error(f"清理发布定时器失败: {timer_e}")
            
            # 清理发布状态监控定时器
            try:
                if self.publish_monitor_timer is not None:
                    try:
                        self.publish_monitor_timer.stop()
                    except RuntimeError:
                        pass
                    try:
                        self.publish_monitor_timer.timeout.disconnect()
                    except (TypeError, RuntimeError):
                        pass
                    try:
                        self.publish_monitor_timer.deleteLater()
                    except RuntimeError:
                        pass
                    self.publish_monitor_timer = None
            except Exception as monitor_e:
                global_logger.error(f"清理发布状态监控定时器失败: {monitor_e}")
            
            try:
                if getattr(self, '_topology_refresh_timer', None) is not None:
                    try:
                        self._topology_refresh_timer.stop()
                    except Exception:
                        pass
                    try:
                        self._topology_refresh_timer.timeout.disconnect()
                    except (TypeError, RuntimeError):
                        pass
                    try:
                        self._topology_refresh_timer.deleteLater()
                    except Exception:
                        pass
                    self._topology_refresh_timer = None
            except Exception as topo_e:
                global_logger.error(f"清理拓扑刷新定时器失败: {topo_e}")
            
            # 清理待处理定时器
            try:
                if self.pending_timers:
                    for timer in self.pending_timers:
                        try:
                            if timer:
                                try:
                                    timer.stop()
                                except RuntimeError:
                                    pass
                                try:
                                    timer.timeout.disconnect()
                                except (TypeError, RuntimeError):
                                    pass
                                try:
                                    timer.deleteLater()
                                except RuntimeError:
                                    pass
                        except Exception as pending_e:
                            global_logger.error(f"清理待处理定时器失败: {pending_e}")
                    try:
                        self.pending_timers.clear()
                    except Exception:
                        pass
                    self.pending_timers = None
            except Exception as pending_all_e:
                global_logger.error(f"清理所有待处理定时器失败: {pending_all_e}")
            
            # 清理发布上下文
            try:
                if self.publish_context:
                    try:
                        self.publish_context.cleanup()
                    except Exception as ctx_e:
                        global_logger.error(f"清理 PublishContext 失败: {ctx_e}")
                    finally:
                        self.publish_context = None
                        self.outbound_pipeline = None
            except Exception as msg_all_e:
                global_logger.error(f"清理发布上下文失败: {msg_all_e}")
            
            # 清理异步任务
            try:
                if self._published_tasks:
                    with self._tasks_lock:
                        for task in self._published_tasks:
                            try:
                                cancel = getattr(task, "cancel", None)
                                if cancel is not None:
                                    cancel()
                            except Exception:
                                pass
                        try:
                            self._published_tasks.clear()
                        except Exception:
                            pass
                        self._published_tasks = None
            except Exception as task_e:
                global_logger.error(f"清理异步任务失败: {task_e}")
            
            # 清理引用
            try:
                self.client = None
                self.config = None
                self.current_file = None
                self.client_id = None
                self.tab_title = None
                self._tasks_lock = None
                self.messagebody_dir = None
                self.publish_mode = None
                self.publish_interval = None
                self.on_minute = None
                # 清理自动模式周期组相关资源
                if self.period_timers:
                    for timers in self.period_timers.values():
                        for timer in timers:
                            try:
                                if timer:
                                    timer.deleteLater()
                            except Exception:
                                pass
                    self.period_timers = None
                self.period_groups_cache = None
                self.period_base_times = None
                self._recurring_timers = None
            except Exception as ref_e:
                global_logger.error(f"清理引用失败: {ref_e}")
            
            global_logger.info(f"MQTT发布管理器资源清理完成，客户端ID: {client_id}")
        except Exception as e:
            global_logger.error(f"清理MQTT发布管理器资源失败: {e}", exc_info=True)
