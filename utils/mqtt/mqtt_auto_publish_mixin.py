"""Auto-mode periodic MQTT publish scheduling."""

import math
import os
import time

from PyQt6.QtCore import QRunnable, QThreadPool, QTimer

from utils.logger import global_logger
from utils.mqtt_engine.outbound_pipeline import PublishFileRequest
from utils.mqtt.mqtt_publish_timing import tab_stagger_ms
from utils.mqtt_engine.publish_scheduler import global_publish_scheduler


def scan_tab_point_periods(tab_title: str, messagebody_dir: str) -> dict:
    """扫描 Tab 下全部设备测点 loop 周期，返回 {period_ms: {filename: [keys]}}。"""
    from utils.file_handler import global_file_handler
    from utils.sync_config_helper import DEFAULT_SYNC_CONFIG, normalize_read_write
    from utils.tab_device_listing import list_tab_device_entries

    tab_folder = os.path.join(messagebody_dir, tab_title)
    if not os.path.exists(tab_folder):
        global_logger.warning(f"设备文件目录不存在: {tab_folder}")
        return {}

    period_groups: dict = {}
    for filename, file_path in list_tab_device_entries(tab_title):
        try:
            file_data = global_file_handler.read_file(file_path)
            if not file_data:
                continue

            points = file_data.get("points", [])
            if not points:
                continue

            for idx, point in enumerate(points):
                if normalize_read_write(point) == "w":
                    continue
                sync_configs = point.get("sync") or DEFAULT_SYNC_CONFIG

                for sync_item in sync_configs:
                    if isinstance(sync_item, dict) and sync_item.get("strategy") == "loop":
                        param = sync_item.get("param", 60000)
                        try:
                            period_ms = int(param)
                        except (ValueError, TypeError):
                            period_ms = 60000

                        if period_ms <= 0:
                            continue

                        period_groups.setdefault(period_ms, {})
                        period_groups[period_ms].setdefault(filename, [])
                        point_key = point.get("key", f"point_{idx}")
                        period_groups[period_ms][filename].append(point_key)
                        break

        except Exception as e:
            global_logger.warning(f"扫描文件测点周期失败: {filename}, 错误: {e}")

    global_logger.info(
        f"自动模式周期分组完成，共 {len(period_groups)} 个周期组: "
        f"{list(period_groups.keys())}ms"
    )
    return period_groups


class AsyncCollectPeriodsTask(QRunnable):
    """后台扫描测点 loop 周期，完成后回调主线程。"""

    def __init__(self, tab_title, messagebody_dir, on_complete):
        super().__init__()
        self.tab_title = tab_title
        self.messagebody_dir = messagebody_dir
        self._on_complete = on_complete
        self.setAutoDelete(True)

    def run(self) -> None:
        try:
            period_groups = scan_tab_point_periods(self.tab_title, self.messagebody_dir)
        except Exception as e:
            global_logger.error(f"异步扫描测点周期失败: {e}", exc_info=True)
            period_groups = {}

        cb = self._on_complete
        if not cb:
            return
        try:
            from utils.qt_main_thread import run_on_main_thread

            run_on_main_thread(lambda: cb(period_groups))
        except Exception as e:
            global_logger.error(f"投递周期扫描结果到主线程失败: {e}")


class MqttAutoPublishMixin:
    """Mixin for MqttPublishManager auto-mode scheduling."""

    def _get_corrected_interval(self, interval):
        """
        修正间隔值为60的倍数
        """
        interval_int = interval // 1000  # 转换为秒
        corrected = math.ceil(interval_int / 60) * 60
        return max(corrected, 60) * 1000  # 转换回毫秒

    def _is_whole_minute_period(self, period_ms):
        """
        判断某周期是否需要整分钟对齐（60s或60s的倍数）
        
        Args:
            period_ms: 周期（毫秒）
            
        Returns:
            bool: 是否为整分钟周期
        """
        period_sec = period_ms // 1000
        return period_sec > 0 and period_sec % 60 == 0

    def _collect_point_periods(self):
        """同步扫描（兼容调用）；热路径请用 _start_auto_publishing 异步扫描。"""
        period_groups = scan_tab_point_periods(self.tab_title, self.messagebody_dir)
        self.period_groups_cache = period_groups
        return period_groups

    def _apply_period_groups_and_schedule(self, period_groups: dict) -> None:
        if not period_groups:
            global_logger.warning("未找到任何测点周期配置，使用默认60s周期")
            period_groups = {60000: {}}

        self.period_groups_cache = dict(period_groups)
        for period_ms, file_point_map in period_groups.items():
            is_whole_minute = self._is_whole_minute_period(period_ms)
            self._schedule_period_group(period_ms, file_point_map, is_whole_minute)

    def _submit_async_period_collect(self, on_complete) -> None:
        task = AsyncCollectPeriodsTask(
            self.tab_title, self.messagebody_dir, on_complete
        )
        QThreadPool.globalInstance().start(task)

    def _start_auto_publishing(self):
        """
        自动模式入口：按测点周期分组发布（周期扫描在后台线程）。
        """
        global_logger.info(f"启动自动模式发布，页签: {self.tab_title}")

        self._cleanup_period_timers()

        self._period_collect_generation = (
            getattr(self, "_period_collect_generation", 0) + 1
        )
        generation = self._period_collect_generation

        def on_done(period_groups):
            if generation != getattr(self, "_period_collect_generation", 0):
                return
            if not self.is_publishing or self.publish_mode != "自动":
                return
            try:
                self._apply_period_groups_and_schedule(period_groups)
            except Exception as e:
                global_logger.error(f"应用周期分组失败: {e}", exc_info=True)

        self._submit_async_period_collect(on_done)

    def _schedule_period_group(self, period_ms, file_point_map, is_whole_minute):
        """
        为单个周期组注册 PublishScheduler 首次触发（替代 per-group QTimer）。
        """
        if period_ms not in self.period_timers:
            self.period_timers[period_ms] = []

        if is_whole_minute:
            now = time.time()
            current_minute = math.floor(now / 60) * 60

            period_sec = period_ms // 1000
            aligned_time = current_minute
            while aligned_time < now:
                aligned_time += period_sec

            delay_time = int((aligned_time - now) * 1000)
            if delay_time < 100:
                delay_time = 100

            stagger_ms = tab_stagger_ms(getattr(self, "tab_title", None))
            delay_time += stagger_ms

            if self.period_base_times is not None:
                self.period_base_times[period_ms] = (
                    aligned_time - period_sec + stagger_ms / 1000.0
                )
        else:
            delay_time = max(period_ms, 100)

        handle = global_publish_scheduler.schedule_once(
            self.tab_title,
            delay_time,
            lambda pm=period_ms: self._on_period_first_fire(pm),
        )
        global_logger.debug(
            f"已调度周期组: {period_ms}ms, 整分钟={is_whole_minute}, 首次延迟: {delay_time}ms"
        )

    def _on_period_first_fire(self, period_ms):
        try:
            if self._can_publish_period_group(period_ms):
                global_logger.debug(f"周期组定时器首次触发: {period_ms}ms")
                self._publish_period_group(period_ms)
                self._start_recurring_timer(period_ms)
            else:
                cache_exists = self.period_groups_cache is not None
                in_cache = period_ms in (self.period_groups_cache or {})
                global_logger.warning(
                    f"周期组({period_ms}ms)首次跳过执行: is_publishing={self.is_publishing}, "
                    f"cache_exists={cache_exists}, in_cache={in_cache}"
                )
        except RuntimeError:
            pass
        except Exception as e:
            global_logger.error(f"周期组定时器首次触发失败({period_ms}ms): {e}")

    def _start_recurring_timer(self, period_ms):
        """
        为周期组注册 PublishScheduler 循环触发。
        """
        if not self.is_publishing:
            return

        existing = self._recurring_scheduler_handles.get(period_ms)
        if existing:
            return

        handle = global_publish_scheduler.schedule_recurring(
            self.tab_title,
            str(period_ms),
            lambda pm=period_ms: self._on_recurring_fire(pm),
            lambda pm=period_ms: self._get_recurring_delay_ms(pm),
        )
        self._recurring_scheduler_handles[period_ms] = handle
        global_logger.debug(
            f"周期组 {period_ms}ms 已注册循环调度, 间隔: {self._get_recurring_delay_ms(period_ms)}ms"
        )

    def _on_recurring_fire(self, period_ms):
        try:
            if not self._can_publish_period_group(period_ms):
                if period_ms not in (self.period_groups_cache or {}):
                    handle = self._recurring_scheduler_handles.pop(period_ms, None)
                    if handle:
                        global_publish_scheduler.cancel(handle)
                    global_logger.warning(f"周期组({period_ms}ms)循环跳过: cache不存在")
                return
            self._publish_period_group(period_ms)
        except RuntimeError:
            pass
        except Exception as e:
            global_logger.error(f"周期组循环触发失败({period_ms}ms): {e}")

    def _get_recurring_delay_ms(self, period_ms):
        if self._is_whole_minute_period(period_ms) and self.period_base_times is not None:
            now = time.time()
            period_sec = period_ms // 1000
            base_time = self.period_base_times.get(period_ms)
            if base_time is None:
                base_time = math.floor(now / 60) * 60
                self.period_base_times[period_ms] = base_time

            elapsed = now - base_time
            current_round = math.floor(elapsed / period_sec)
            next_time = base_time + (current_round + 1) * period_sec
            if next_time - now < 1:
                next_time += period_sec
            return max(int((next_time - now) * 1000), 100)
        return max(period_ms, 100)

    def _can_publish_period_group(self, period_ms):
        """周期组发布前置检查（含清理/断连后的安全退出）。"""
        if getattr(self, "_cleaned_up", False):
            return False
        if not self.is_publishing:
            return False
        cache = getattr(self, "period_groups_cache", None)
        if not cache or period_ms not in cache:
            return False
        if hasattr(self, "_is_client_connected") and not self._is_client_connected():
            return False
        stats = self._get_publish_queue_stats()
        if stats:
            try:
                from utils.mqtt_engine.publish_backpressure import should_skip_periodic_publish

                if should_skip_periodic_publish(
                    stats,
                    connected=self._is_client_connected(),
                ):
                    global_logger.debug(
                        f"周期组({period_ms}ms)跳过: publish 队列积压 "
                        f"depth={stats.get('queue_depth')} "
                        f"pending={stats.get('pending')}, tab={self.tab_title}"
                    )
                    return False
            except Exception:
                pass
        return True

    def _publish_period_group(self, period_ms):
        """
        发布单个周期组的报文
        
        Args:
            period_ms: 周期毫秒数
        """
        try:
            if not self._can_publish_period_group(period_ms):
                return
            
            self.last_publish_time = time.time()
            
            if not self.client or not self.client.is_connected():
                period_timers = getattr(self, "period_timers", None)
                if period_timers is None:
                    return
                if period_ms not in period_timers:
                    period_timers[period_ms] = []

                timer = QTimer(self)
                timer.setSingleShot(True)
                
                def retry_period_group(timer_ref=timer, period_ms_ref=period_ms):
                    try:
                        if getattr(self, "_cleaned_up", False):
                            return
                        period_timers_ref = getattr(self, "period_timers", None)
                        if period_timers_ref and period_ms_ref in period_timers_ref:
                            try:
                                period_timers_ref[period_ms_ref].remove(timer_ref)
                            except ValueError:
                                pass
                        if self._can_publish_period_group(period_ms_ref):
                            self._publish_period_group(period_ms_ref)
                    except RuntimeError:
                        pass
                    except Exception as e:
                        global_logger.error(f"重试周期组发布失败({period_ms_ref}ms): {e}")
                
                timer.timeout.connect(retry_period_group)
                timer.start(1000)
                period_timers[period_ms].append(timer)
                return
            
            if not self._can_publish_period_group(period_ms):
                return
            
            file_point_map = self.period_groups_cache.get(period_ms, {})
            if not file_point_map:
                return
            
            is_whole_minute = self._is_whole_minute_period(period_ms)
            
            tab_folder = os.path.join(self.messagebody_dir, self.tab_title)
            topic = self.config.get('topic', f'test/{self.client_id.lower()}')
            
            increment_value = None
            if is_whole_minute:
                increment_value = self._compute_and_persist_incremental_value()

            from utils.tab_device_listing import device_path_exists

            requests = []
            for filename, point_keys in file_point_map.items():
                file_path = os.path.join(tab_folder, filename)
                if not device_path_exists(file_path):
                    continue
                requests.append(
                    PublishFileRequest(
                        file_path,
                        on_minute=is_whole_minute,
                        increment_value=increment_value,
                        target_point_keys=point_keys,
                        period_group_ms=period_ms,
                    )
                )

            if requests:
                self._submit_batch_publish(topic, requests)
            
            if self.is_publishing:
                pass  # 循环定时器自动处理后续调度
                
        except Exception as e:
            global_logger.error(f"发布周期组报文失败({period_ms}ms): {e}", exc_info=True)

    def _clear_disconnect_retry_timers(self) -> int:
        """清理断连期间创建的周期组重试 QTimer（保留 PublishScheduler 主调度）。"""
        cleared = 0
        period_timers = getattr(self, "period_timers", None)
        if not period_timers:
            return 0
        for period_ms, timers in list(period_timers.items()):
            for timer in list(timers):
                try:
                    if timer.isActive():
                        timer.stop()
                    try:
                        timer.timeout.disconnect()
                    except TypeError:
                        pass
                    cleared += 1
                except Exception:
                    pass
            period_timers[period_ms] = []
        return cleared

    def _cleanup_period_timers(self):
        """
        清理所有周期组 PublishScheduler 任务（及遗留 QTimer）。
        """
        try:
            global_publish_scheduler.cancel_owner(self.tab_title)
        except Exception as e:
            global_logger.debug(f"取消 PublishScheduler 任务失败: {e}")
        self._scheduler_handles.clear()
        self._recurring_scheduler_handles.clear()

        if hasattr(self, 'period_timers') and self.period_timers:
            for period_ms, timers in list(self.period_timers.items()):
                for timer in timers:
                    try:
                        if timer.isActive():
                            timer.stop()
                        try:
                            timer.timeout.disconnect()
                        except TypeError:
                            pass
                        try:
                            timer.deleteLater()
                        except Exception:
                            pass
                    except Exception:
                        pass
            self.period_timers.clear()
        
        # 清理循环定时器
        if hasattr(self, '_recurring_timers') and self._recurring_timers:
            for period_ms, timer in list(self._recurring_timers.items()):
                try:
                    if timer.isActive():
                        timer.stop()
                    try:
                        timer.timeout.disconnect()
                    except TypeError:
                        pass
                    try:
                        timer.deleteLater()
                    except Exception:
                        pass
                except Exception:
                    pass
            self._recurring_timers.clear()
        
        # 清理文件缓存（发布停止后允许重新读取最新数据）
        from utils.mqtt_processing.file_reader import FileReader
        FileReader.invalidate_cache()
        
        if self.period_base_times is not None:
            self.period_base_times.clear()
        self.period_groups_cache = None

    def schedule_auto_topology_refresh(self):
        """
        防抖：设备拓扑（文件列表、loop 测点等）变化后重建自动模式周期分组与定时器。
        仅在发布中且为自动模式时生效。
        """
        if self.publish_mode != "自动":
            return
        if not self.is_publishing:
            return
        if self._topology_refresh_timer is None:
            self._topology_refresh_timer = QTimer(self)
            self._topology_refresh_timer.setSingleShot(True)
            self._topology_refresh_timer.timeout.connect(self._execute_auto_topology_refresh)
        self._topology_refresh_timer.stop()
        self._topology_refresh_timer.start(400)

    def _execute_auto_topology_refresh(self):
        try:
            if not self.is_publishing or self.publish_mode != "自动":
                return
            global_logger.info(f"自动发布拓扑刷新（防抖）: tab={self.tab_title}")
            self._cleanup_period_timers()
            self._start_auto_publishing()
        except Exception as e:
            global_logger.error(f"自动发布拓扑刷新失败: {e}", exc_info=True)

