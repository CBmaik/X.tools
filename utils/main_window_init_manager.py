from PyQt6.QtWidgets import QApplication
from PyQt6.QtCore import Qt


class MainWindowInitManager:
    """主窗口初始化：窗口属性与初始尺寸。"""

    def __init__(self, main_window):
        self.main_window = main_window

    def setup_window_properties(self):
        self.main_window.setWindowFlags(
            Qt.WindowType.FramelessWindowHint |
            Qt.WindowType.WindowSystemMenuHint |
            Qt.WindowType.WindowMinimizeButtonHint |
            Qt.WindowType.WindowMaximizeButtonHint |
            Qt.WindowType.WindowCloseButtonHint
        )
        self.main_window.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        self.main_window.update_window_corner_chrome()

    def setup_initial_size(self):
        try:
            screen_geometry = QApplication.primaryScreen().geometry()
            window_width = int(screen_geometry.width() * 0.75)
            window_height = int(screen_geometry.height() * 0.75)
            self.main_window.resize(window_width, window_height)
            from utils.logger import global_logger
            global_logger.info(
                f"Window size set to {window_width}x{window_height} based on screen geometry"
            )
        except Exception as e:
            default_width = 1200
            default_height = 800
            self.main_window.resize(default_width, default_height)
            from utils.logger import global_logger
            global_logger.warning(
                f"Failed to get screen geometry: {e}, using default size "
                f"{default_width}x{default_height}"
            )
