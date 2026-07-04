"""Qt 信号桥：Worker 线程中的 UI 副作用经 QueuedConnection 回到 MqttClient 所在线程。"""

from PyQt6.QtCore import QObject, pyqtSignal


class MqttEventBridge(QObject):
    """每 Tab 挂载于 MqttClient（主线程）；扩展 UI 回调时使用。"""

    queue_overflow = pyqtSignal(str, str)  # tab_title, topic

    def __init__(self, tab_title, parent=None):
        super().__init__(parent)
        self.tab_title = tab_title

    def notify_queue_overflow(self, topic):
        """可从任意线程调用；信号自动 Queued 到主线程。"""
        self.queue_overflow.emit(self.tab_title, topic or "")
