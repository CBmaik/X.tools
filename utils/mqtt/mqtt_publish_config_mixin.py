"""Publish manager construction, settings, and incremental value persistence."""

import threading

from utils.mqtt_engine.debounced_config_writer import global_debounced_config_writer
from utils.mqtt_engine.outbound_pipeline import MqttOutboundPipeline
from utils.mqtt_engine.publish_context import PublishContext
from utils.path_manager import global_path_manager
from utils.logger import global_logger


class MqttPublishConfigMixin:
    """Mixin for MqttPublishManager state init and publish settings."""

    def __init__(self, client_id, tab_title):
        super().__init__()
        self.client_id = client_id
        self.tab_title = tab_title
        self.publish_context = PublishContext(tab_title)
        self.outbound_pipeline = MqttOutboundPipeline(self.publish_context)
        
        # 发布相关
        self.is_publishing = False
        self.publish_mode = "自动"  # 自动模式
        self.publish_interval = 2000  # 发布间隔，默认2秒，减少CPU唤醒频率
        self.on_minute = False  # 整分钟发布模式
        self.publish_timer = None
        self._manual_cycle_timer = None  # 手动模式单一循环定时器（避免 QTimer 泄漏）
        
        # 延迟任务管理，用于跟踪所有未执行的延迟发布任务
        self.pending_timers = []
        
        # 发布状态监控
        self.last_publish_time = 0  # 上次发布时间戳
        self.publish_monitor_timer = None
        
        # 整分钟模式基准时间，用于确保发布时间对齐
        self.minute_base_time = None  # 第一次整分钟发布的基准时间
        
        # 异步任务管理，用于跟踪自己提交的异步发布任务
        self._published_tasks = []
        self._tasks_lock = threading.Lock()
        self._cleaned_up = False
        self._deferred_cleanup_timer = None
        
        # 发布相关配置
        # 发布将持续进行直到手动停止或连接断开
        
        # 报文文件路径
        self.messagebody_dir = global_path_manager.get_messagebody_path()
        self.current_file = None
        
        # MQTT客户端引用
        self.client = None
        
        # MQTT配置
        self.config = None
        
        # 自动模式：按测点周期分组发布相关
        self.period_timers = {}       # 兼容旧检查；自动模式已改用 PublishScheduler
        self.period_groups_cache = None  # 缓存周期分组结果 {period_ms: {filename: [point_keys]}}
        self.period_base_times = {}   # {period_ms: base_time} 整分钟周期组的基准时间
        self._recurring_timers = {}   # 兼容旧检查
        self._scheduler_handles = []  # schedule_once 句柄
        self._recurring_scheduler_handles = {}  # {period_ms: handle}
        self._topology_refresh_timer = None  # 自动模式拓扑重建防抖定时器
    
    def _compute_and_persist_incremental_value(self):
        """整分钟轮次：推进 incremental_value，立即更新缓存/UI，磁盘写入延迟合并。"""
        from utils.config_manager import global_config_manager

        tab_config = global_config_manager.load_config(self.tab_title)
        publish_control = tab_config.setdefault('publish_control', {})

        current_value = publish_control.get('incremental_value')
        if current_value is None:
            current_value = 0.0
        current_value = float(current_value)

        step = publish_control.get('step_size')
        if step is None:
            step = 0.1
        step = float(step)

        decimal_place = publish_control.get('decimal_place', '2')
        try:
            decimal_place = int(decimal_place)
        except (ValueError, TypeError):
            decimal_place = 2

        formatted_increment_value = round(current_value + step, decimal_place)
        publish_control['incremental_value'] = formatted_increment_value
        self.publish_config_changed.emit(self.tab_title, dict(publish_control))
        global_debounced_config_writer.schedule_publish_control_patch(
            self.tab_title,
            {'incremental_value': formatted_increment_value},
        )
        return formatted_increment_value

    def set_client(self, client):
        """
        设置MQTT客户端引用
        """
        self.client = client
    
    def set_config(self, config):
        """
        设置MQTT配置
        """
        self.config = config
        if self.publish_context:
            self.publish_context.update_config(config)
    
    def get_published_count(self):
        """
        获取已发布消息计数
        """
        from .mqtt_counter_manager import global_counter_manager
        return global_counter_manager.get_publish_count(self.tab_title)
    
    def reset_published_count(self):
        """
        重置已发布消息计数
        """
        from .mqtt_counter_manager import global_counter_manager
        global_counter_manager.reset_publish_count(self.tab_title)
    
    def set_publish_mode(self, publish_mode):
        """
        设置发布模式
        """
        if publish_mode == getattr(self, "publish_mode", None):
            return

        previous_mode = getattr(self, "publish_mode", None)
        self.publish_mode = publish_mode

        if not self.is_publishing:
            return

        try:
            if previous_mode == "自动" and publish_mode == "手动":
                self._cleanup_period_timers()
                self._stop_manual_cycle_timer()
                self._publish_message()
            elif previous_mode == "手动" and publish_mode == "自动":
                self._stop_manual_cycle_timer()
                self._start_auto_publishing()
        except Exception as e:
            global_logger.error(
                f"切换发布模式后重启调度失败: {previous_mode} -> {publish_mode}, {e}",
                exc_info=True,
            )
    
    def set_publish_interval(self, publish_interval):
        """
        设置发布间隔
        """
        # 整分钟模式下，修正间隔值为60的倍数
        if self.on_minute:
            self.publish_interval = self._get_corrected_interval(publish_interval)
        else:
            self.publish_interval = publish_interval

        if (
            self.is_publishing
            and self.publish_mode == "手动"
            and not self.on_minute
        ):
            self._schedule_manual_cycle(self.publish_interval)
    
    def set_current_file(self, current_file):
        """
        设置当前发布的文件
        """
        self.current_file = current_file
    
