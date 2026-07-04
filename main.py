import os
import sys

from PyQt6.QtGui import QIcon
from PyQt6.QtWidgets import QApplication, QMessageBox

from main_window import MainWindow
from utils.path_manager import global_path_manager
from utils.logger import global_logger, get_log_file_path
from utils.qt_font_utils import ensure_positive_point_size, install_font_point_size_guard
from utils.scrollbar_helper import install_global_scrollbars
from utils.system_tray_manager import SystemTrayManager
from utils.theme_manager import global_theme_manager
from utils.pointed_tooltip import install_pointed_tooltip_filter
from utils.xiaotai_pointed_tooltip import install_xiaotai_pointed_tooltip_filter


def _ensure_playwright_browsers_path() -> None:
    if not getattr(sys, "frozen", False):
        return
    browser_root = os.path.join(os.path.dirname(sys.executable), "ms-playwright")
    if os.path.isdir(browser_root):
        os.environ.setdefault("PLAYWRIGHT_BROWSERS_PATH", browser_root)


def main() -> int:
    _ensure_playwright_browsers_path()
    os.environ.setdefault("QT_LOGGING_RULES", "qt.qpa.screen=false")
    app = QApplication(sys.argv)
    install_font_point_size_guard(app)
    global_theme_manager.install_app_listeners(app)
    install_global_scrollbars(app)
    install_pointed_tooltip_filter(app)
    install_xiaotai_pointed_tooltip_filter(app)
    app.setApplicationName("ST Frontend Preview")
    app.setOrganizationName("ST")
    app.setFont(ensure_positive_point_size(app.font(), default_pt=10))
    global_logger.info("ST Frontend Preview starting")
    global_logger.info(f"Log file path: {get_log_file_path()}")

    icon = QIcon(global_path_manager.get_resource_path("creatives/st_icon.png"))
    if not icon.isNull():
        app.setWindowIcon(icon)

    try:
        window = MainWindow(app_icon=icon)
        tray_manager = SystemTrayManager(app, window, icon)
        window.set_tray_manager(tray_manager)
        if tray_manager.is_available:
            app.setQuitOnLastWindowClosed(False)
            tray_manager.install()
        else:
            app.setQuitOnLastWindowClosed(True)

        global_logger.info("Main window ready")
        window.show()
        return app.exec()
    except Exception as exc:
        QMessageBox.critical(None, "Startup failed", str(exc))
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
