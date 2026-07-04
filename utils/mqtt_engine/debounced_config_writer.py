"""延迟合并写盘：热路径只更新内存缓存，磁盘写入合并后批量 flush。"""

import threading

from PyQt6.QtCore import QObject, QTimer

from utils.logger import global_logger


class DebouncedConfigWriter(QObject):
    """按 tab 合并 publish_control 等 patch，延迟写 YAML。"""

    _instance = None

    def __init__(self, delay_ms=2000):
        super().__init__()
        self._delay_ms = delay_ms
        self._lock = threading.Lock()
        self._pending_configs = {}
        self._timers = {}

    @classmethod
    def get_instance(cls):
        if cls._instance is None:
            from utils.runtime_tuning import mqtt_config_writer_delay_ms

            cls._instance = DebouncedConfigWriter(delay_ms=mqtt_config_writer_delay_ms())
        return cls._instance

    def schedule_publish_control_patch(self, tab_title, patch):
        """合并 publish_control 字段并刷新内存缓存；磁盘写入延迟执行。"""
        if not tab_title or not patch:
            return

        from utils.config_manager import global_config_manager

        with self._lock:
            if tab_title in self._pending_configs:
                config = self._pending_configs[tab_title]
            else:
                config = global_config_manager.load_config(tab_title, {})

            publish_control = config.setdefault("publish_control", {})
            publish_control.update(patch)
            self._pending_configs[tab_title] = config
            global_config_manager.update_cache(tab_title, config)

        self._arm_timer(tab_title)

    def flush(self, tab_title):
        """立即写盘指定 tab 的 pending 配置。"""
        timer = self._timers.get(tab_title)
        if timer is not None and timer.isActive():
            timer.stop()
        self._flush_tab(tab_title)

    def flush_all(self):
        with self._lock:
            tabs = list(self._pending_configs.keys())
        for tab_title in tabs:
            self.flush(tab_title)

    def _arm_timer(self, tab_title):
        timer = self._timers.get(tab_title)
        if timer is None:
            timer = QTimer(self)
            timer.setSingleShot(True)
            timer.timeout.connect(lambda tt=tab_title: self._flush_tab(tt))
            self._timers[tab_title] = timer
        timer.start(self._delay_ms)

    def _flush_tab(self, tab_title):
        with self._lock:
            config = self._pending_configs.pop(tab_title, None)

        if not config:
            return

        try:
            from utils.config_manager import global_config_manager

            global_config_manager.save_config(tab_title, config)
        except Exception as e:
            global_logger.error(f"延迟写入配置失败: tab={tab_title}, {e}", exc_info=True)


global_debounced_config_writer = DebouncedConfigWriter.get_instance()
