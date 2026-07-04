from PyQt6.QtCore import QTimer
from PyQt6 import sip
import time
from utils.log.config import config


class LogUpdateManager:
    """日志更新管理器，负责日志更新和频率调整（使用EWMA平滑算法）"""

    def __init__(self, display_manager):
        """
        初始化更新管理器

        Args:
            display_manager: 日志显示管理器
        """
        self.display_manager = display_manager
        self._smoothed_log_rate = 0.0  # EWMA平滑后的速率（跨页签共享平滑状态，可接受）

    @staticmethod
    def _timer_for_page(page_data):
        return page_data.get('log_update_timer') if page_data else None

    def _is_timer_valid(self, page_data):
        """检查该页签的 QTimer 是否仍可用（未被 C++ 层删除）。"""
        timer = self._timer_for_page(page_data)
        if timer is None:
            return False
        try:
            if sip.isdeleted(timer):
                return False
            return True
        except (RuntimeError, Exception):
            return False

    def start_update_timer(self, log_container, page_data):
        """
        启动日志更新定时器

        Args:
            log_container: 日志容器
            page_data: 页签数据字典
        """
        # 初始化日志相关变量（使用config配置）
        page_data['is_logging_paused'] = False
        page_data['last_log_count'] = 0
        page_data['is_user_scrolled'] = False
        page_data['is_log_focused'] = False
        if getattr(config, 'LOG_REFRESH_SIGNAL_ENABLED', False):
            wd = int(getattr(config, 'LOG_WATCHDOG_INTERVAL_MS', 2500) or 2500)
            page_data['log_update_interval'] = max(config.UPDATE_INTERVAL_MIN, wd)
        else:
            page_data['log_update_interval'] = config.UPDATE_INTERVAL_DEFAULT
        page_data['last_log_time'] = 0
        page_data['log_rate'] = 0
        page_data['previous_log_count'] = 0

        log_update_timer = QTimer(log_container)
        log_update_timer.setInterval(page_data['log_update_interval'])

        def update_log_display_safe():
            try:
                if 'title' not in page_data:
                    return
                if not page_data.get('is_log_container_visible', False):
                    return
                ran = self.display_manager.update_log_display(page_data)
                if ran:
                    self.adjust_update_frequency(page_data)
            except Exception as e:
                from utils.logger import global_logger
                global_logger.error(f"安全更新日志显示失败: {e}")
                self._safe_stop_timer(page_data)

        log_update_timer.timeout.connect(update_log_display_safe)
        page_data['log_update_timer'] = log_update_timer
        return log_update_timer

    @staticmethod
    def sync_tab_log_timers(
        tab_pages,
        active_index: int,
        *,
        workspace_visible: bool = True,
        app_active: bool = True,
    ) -> None:
        """仅活动 MQTT 页签、日志区可见且应用前台时运行定时器，其余暂停以降 CPU。"""
        if not tab_pages:
            return
        allow_timer = workspace_visible and app_active
        for idx, page_data in enumerate(tab_pages):
            if not isinstance(page_data, dict):
                continue
            timer = page_data.get("log_update_timer")
            if timer is None:
                continue
            should_run = (
                allow_timer
                and idx == active_index
                and page_data.get("is_log_container_visible", False)
            )
            try:
                if should_run:
                    if not timer.isActive():
                        timer.start()
                else:
                    timer.stop()
            except RuntimeError:
                pass

    @staticmethod
    def sync_from_main_window(main_window) -> None:
        """根据主窗口可见性、工作区与活动页签同步 MQTT 日志定时器。"""
        if main_window is None:
            return
        mqtt_tm = getattr(main_window, "mqtt_tab_manager", None)
        if mqtt_tm is None:
            return
        app_active = (
            getattr(main_window, "_is_alive", True)
            and main_window.isVisible()
            and not main_window.isMinimized()
        )
        workspace_visible = app_active
        LogUpdateManager.sync_tab_log_timers(
            getattr(mqtt_tm, "tab_pages", None),
            getattr(mqtt_tm, "active_tab_index", 0),
            workspace_visible=workspace_visible,
            app_active=app_active,
        )

    def adjust_update_frequency(self, page_data):
        """
        使用EWMA（指数加权移动平均）智能调整日志更新频率

        相比原来的阶梯式阈值判断，EWMA能提供更平滑的频率过渡，
        避免在阈值附近频繁跳变。

        Args:
            page_data: 页签数据字典
        """
        if getattr(config, 'LOG_REFRESH_SIGNAL_ENABLED', False):
            wd = int(getattr(config, 'LOG_WATCHDOG_INTERVAL_MS', 2500) or 2500)
            wd = max(config.UPDATE_INTERVAL_MIN, wd)
            try:
                from utils.system_metrics import global_system_metrics

                wd = int(min(
                    config.UPDATE_INTERVAL_MAX,
                    wd * global_system_metrics.ui_timer_interval_multiplier(),
                ))
            except Exception:
                pass
            page_data['log_update_interval'] = wd
            page_data['previous_log_count'] = page_data.get('last_log_count', 0)
            page_data['last_log_time'] = time.time()
            timer = self._timer_for_page(page_data)
            if timer is not None and self._is_timer_valid(page_data):
                try:
                    timer.setInterval(wd)
                except (RuntimeError, Exception):
                    pass
            return

        current_time = time.time()
        current_log_count = page_data.get('last_log_count', 0)
        last_log_count = page_data.get('previous_log_count', 0)
        last_log_time = page_data.get('last_log_time', current_time)

        time_diff = current_time - last_log_time
        if time_diff > 0:
            instant_rate = (current_log_count - last_log_count) / time_diff
            page_data['log_rate'] = instant_rate

            old_weight = config.FREQUENCY_SMOOTH_FACTOR_OLD
            new_weight = config.FREQUENCY_SMOOTH_FACTOR_NEW
            self._smoothed_log_rate = (
                old_weight * self._smoothed_log_rate +
                new_weight * instant_rate
            )

            smoothed_rate = self._smoothed_log_rate

            if smoothed_rate > config.LOG_RATE_EXTREME_THRESHOLD:
                target_interval = config.LOG_RATE_EXTREME_INTERVAL
            elif smoothed_rate > config.LOG_RATE_HIGH_THRESHOLD:
                target_interval = config.LOG_RATE_HIGH_INTERVAL
            elif smoothed_rate > config.LOG_RATE_MEDIUM_THRESHOLD:
                target_interval = config.LOG_RATE_MEDIUM_INTERVAL
            elif smoothed_rate > config.LOG_RATE_LOW_THRESHOLD:
                target_interval = config.LOG_RATE_LOW_INTERVAL
            else:
                target_interval = config.LOG_RATE_DEFAULT_INTERVAL

            target_interval = max(
                config.UPDATE_INTERVAL_MIN,
                min(config.UPDATE_INTERVAL_MAX, target_interval)
            )

            try:
                from utils.system_metrics import global_system_metrics

                mult = global_system_metrics.ui_timer_interval_multiplier()
                target_interval = int(
                    min(
                        config.UPDATE_INTERVAL_MAX,
                        target_interval * mult,
                    )
                )
            except Exception:
                pass

            current_interval = page_data.get('log_update_interval', config.UPDATE_INTERVAL_DEFAULT)
            if abs(target_interval - current_interval) >= config.FREQUENCY_ADJUSTMENT_THRESHOLD:
                page_data['log_update_interval'] = target_interval
                timer = self._timer_for_page(page_data)
                if timer is not None and self._is_timer_valid(page_data):
                    try:
                        timer.setInterval(target_interval)
                    except (RuntimeError, Exception):
                        pass

        page_data['previous_log_count'] = current_log_count
        page_data['last_log_time'] = current_time

    def _safe_stop_timer(self, page_data):
        """安全停止该页签的更新定时器。"""
        timer = self._timer_for_page(page_data)
        if timer is None or not self._is_timer_valid(page_data):
            return
        try:
            timer.stop()
        except (RuntimeError, Exception):
            pass

    def stop_update_timer(self, page_data):
        """
        停止日志更新定时器（增强版，防止内存泄漏）

        Args:
            page_data: 页签数据字典
        """
        from utils.logger import global_logger

        if page_data.get('log_update_timer') is not None:
            try:
                timer = page_data['log_update_timer']
                timer.stop()
                try:
                    timer.timeout.disconnect()
                except (TypeError, RuntimeError):
                    pass
                try:
                    timer.deleteLater()
                except (RuntimeError, Exception) as e:
                    global_logger.warning(f"删除更新定时器失败: {e}")
            except (RuntimeError, Exception) as e:
                global_logger.warning(f"停止日志更新定时器失败: {e}")
            finally:
                page_data['log_update_timer'] = None
