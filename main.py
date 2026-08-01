import sys
import traceback
import importlib
import os
from typing import Optional

from utils.performance_env import bootstrap_runtime_tuning

bootstrap_runtime_tuning()

from utils.qt_dpi_bootstrap import bootstrap_qt_dpi_environment

bootstrap_qt_dpi_environment()

from PyQt6.QtWidgets import QApplication
from PyQt6.QtCore import QTimer, QUrl
from PyQt6.QtGui import QDesktopServices


def _read_app_version_from_resources(path_manager) -> str:
    try:
        version_path = path_manager.get_resource_path("version.txt")
        with open(version_path, "r", encoding="utf-8") as f:
            version = f.read().strip()
            return version if version else "1.0.0"
    except Exception:
        return "1.0.0"


def _open_application_log_folder() -> None:
    try:
        from utils.path_manager import global_path_manager

        log_dir = global_path_manager.get_log_path()
    except Exception:
        return
    try:
        QDesktopServices.openUrl(QUrl.fromLocalFile(log_dir))
        return
    except Exception:
        pass
    if sys.platform == "win32":
        try:
            os.startfile(log_dir)  # type: ignore[attr-defined]
        except Exception:
            pass


def _show_startup_failure_dialog(_app, exc: BaseException, informative: Optional[str] = None) -> None:
    from components.confirm_dialog import ConfirmDialog

    message = f"Application startup failed: {exc}"
    if informative and informative.strip():
        message = f"{message}\n\n{informative.strip()}"
    else:
        message = f"{message}\n\nCheck the log files for details."

    ConfirmDialog.show_error_with_action(
        None,
        "Startup failed",
        message,
        action_text="Open log folder",
        on_action=_open_application_log_folder,
    )


def main():
    os.environ.setdefault("QT_LOGGING_RULES", "qt.qpa.screen=false")

    # WebEngine 仅测试管理内嵌浏览器需要；打包默认关闭测试管理时不拉入 ~150MB+ 引擎。
    try:
        from components.common.feature_code_store import is_test_mgmt_enabled

        _need_webengine = bool(is_test_mgmt_enabled())
    except Exception:
        _need_webengine = not getattr(sys, "frozen", False)

    if _need_webengine:
        # 降低嵌入式 Chromium 对 TLS/握手失败的 stderr 刷屏（不影响页面功能）
        os.environ.setdefault(
            "QTWEBENGINE_CHROMIUM_FLAGS",
            "--disable-logging --log-level=3",
        )
        # WebEngine 要求在 QApplication 创建前共享 OpenGL 上下文（或先 import）。
        from PyQt6.QtCore import QCoreApplication, Qt as _Qt

        QCoreApplication.setAttribute(
            _Qt.ApplicationAttribute.AA_ShareOpenGLContexts, True
        )
        try:
            import PyQt6.QtWebEngineWidgets  # noqa: F401
        except Exception:
            pass

    app = QApplication(sys.argv)
    try:
        from components.scrollbar_helper import install_global_scrollbars

        install_global_scrollbars(app)
    except Exception:
        pass
    try:
        from utils.xiaotai_pointed_tooltip import install_xiaotai_pointed_tooltip_filter
        install_xiaotai_pointed_tooltip_filter(app)
    except Exception:
        pass
    app._is_shutting_down = False
    from utils.qt_main_thread import ensure_main_thread_dispatcher

    ensure_main_thread_dispatcher(app)
    from utils.design_tokens import CHAT_APP_PT
    from utils.qt_font_utils import make_ui_font

    app.setFont(make_ui_font(point_size=CHAT_APP_PT))

    app.setApplicationName("X.tools")
    app.setOrganizationName("X.tools")
    app.setOrganizationDomain("xtools.com")

    logger = importlib.import_module("utils.logger").global_logger
    path_manager = importlib.import_module("utils.path_manager").global_path_manager

    app_version = _read_app_version_from_resources(path_manager)
    app.setApplicationVersion(app_version)

    app_icon_shared = None
    try:
        load_app_icon = importlib.import_module("utils.app_icon").load_app_icon
        app_icon_shared = load_app_icon()
    except Exception as exc:
        logger.error(f"Failed to load application icon: {exc}")

    if app_icon_shared is not None and not app_icon_shared.isNull():
        try:
            app.setWindowIcon(app_icon_shared)
            logger.debug("Application icon set from resources (shared QIcon)")
        except Exception as exc:
            logger.error(f"Failed to set application icon: {exc}")

    def handle_exception(exc_type, exc_value, exc_traceback):
        if issubclass(exc_type, KeyboardInterrupt):
            sys.__excepthook__(exc_type, exc_value, exc_traceback)
            return

        # 防止 format_exception 自身再炸（如 RecursionError / 循环异常链）时无限套娃
        try:
            error_msg = f"{getattr(exc_type, '__name__', type(exc_value).__name__)}: {exc_value}"
        except Exception:
            error_msg = "Unhandled exception (failed to stringify)"
        try:
            stack_trace = "".join(
                traceback.format_exception(exc_type, exc_value, exc_traceback)
            )
        except RecursionError:
            stack_trace = (
                f"{error_msg}\n"
                "(traceback formatting hit RecursionError; "
                "likely StyleChange/setStyleSheet re-entrancy)"
            )
        except Exception as fmt_exc:
            stack_trace = f"{error_msg}\n(traceback formatting failed: {fmt_exc!r})"

        try:
            logger.critical(f"Unhandled exception: {error_msg}\n{stack_trace}")
        except Exception:
            try:
                sys.__stderr__.write(f"CRITICAL: {error_msg}\n{stack_trace}\n")
            except Exception:
                pass

        try:
            from components.confirm_dialog import ConfirmDialog

            ConfirmDialog.show_error(
                None,
                "Application error",
                f"Unhandled application error: {error_msg}\n\nCheck the log files for details.",
            )
        except Exception:
            pass

    sys.excepthook = handle_exception

    from utils.main_thread_guard import install_threading_excepthook

    install_threading_excepthook()

    logger.info("=== Application startup ===")
    logger.info(f"Python version: {sys.version}")
    logger.info(f"Current working directory: {os.getcwd()}")
    from utils.qt_dpi_bootstrap import ui_scale_mode

    logger.info(f"UI scale mode: {ui_scale_mode()} (fixed100=100% design density, system=follow system scaling)")

    from utils.startup_bootstrap import StartupSequencer

    MainWindow = importlib.import_module("main_window").MainWindow
    main_icon = app_icon_shared if (app_icon_shared is not None and not app_icon_shared.isNull()) else None

    # 创建主窗前解析主题，避免启动页硬编码深色与主界面色跳
    try:
        from utils.app_theme_manager import global_app_theme_manager

        global_app_theme_manager.resolve_preference_early()
    except Exception as theme_exc:
        logger.warning(f"Early theme resolve failed, using defaults: {theme_exc}")

    sequencer: Optional["StartupSequencer"] = None
    try:
        window = MainWindow(app_icon=main_icon, shell_mode=True)

        from PyQt6.QtGui import QIcon
        from utils.system_tray_manager import SystemTrayManager

        tray_icon = main_icon if main_icon is not None else QIcon()
        tray_manager = SystemTrayManager(app, window, tray_icon)
        window.set_tray_manager(tray_manager)
        if tray_manager.is_available:
            app.setQuitOnLastWindowClosed(False)
            tray_manager.install()
            logger.info("System tray installed (close-to-tray enabled by preference)")
        else:
            app.setQuitOnLastWindowClosed(True)
            logger.warning("System tray unavailable; close will quit the application")

        sequencer = StartupSequencer(app, window, logger, parent=app)
        sequencer.content_ready.connect(window.build_content)

        window.show()

        logger.info("App shell window is visible; loading background startup components")
    except Exception as exc:
        error_msg = f"Application initialization failed: {exc}\n\nCheck the log files for details."
        logger.critical(f"Unexpected error: {type(exc).__name__}: {exc}", exc_info=True)
        try:
            _show_startup_failure_dialog(app, exc, informative=error_msg)
        except Exception:
            pass
        sys.exit(1)
        return

    main_thread_tasks = []
    post_startup_tasks = []

    def _task_env_diagnostics():
        try:
            from utils.env_diagnostic import log_environment_diagnostics

            log_environment_diagnostics()
        except Exception as diag_exc:
            logger.warning(f"Environment diagnostics failed and were skipped: {diag_exc}")

    def _task_app_user_model_id():
        if sys.platform != "win32":
            logger.debug(f"Skipping application ID setup on platform: {sys.platform}")
            return
        try:
            import ctypes

            myappid = "X.tools.application.1.0"
            ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID(myappid)
            logger.debug(f"Windows application ID set: {myappid}")
        except Exception as exc:
            logger.error(f"Failed to set application ID: {exc}")

    def _task_install_tooltips():
        from utils.rounded_tooltip import install_app_hover_tooltips

        install_app_hover_tooltips(app)

    def _task_theme_init():
        from utils.app_theme_manager import global_app_theme_manager

        global_app_theme_manager.initialize()
        splash = getattr(window, "_splash", None)
        if splash is not None and hasattr(splash, "set_dark"):
            splash.set_dark(global_app_theme_manager.is_dark)

    def _task_folder_memory_managers():
        importlib.import_module("utils.folder_manager")
        importlib.import_module("utils.memory_monitor")

    def _task_file_save_thread_mgr():
        from utils.file_save_manager import global_file_save_manager as file_save_mgr
        from utils.memory_monitor import start_memory_monitor
        from utils.thread_manager import global_thread_manager as thread_mgr

        def safe_start_memory_monitor():
            if getattr(app, "_is_shutting_down", False):
                return
            try:
                start_memory_monitor()
            except Exception as exc:
                logger.error(f"Delayed memory monitor startup failed: {exc}")

        def safe_start_thread_monitoring():
            if getattr(app, "_is_shutting_down", False):
                return
            try:
                thread_mgr.start_monitoring()
            except Exception as exc:
                logger.error(f"Delayed thread monitor startup failed: {exc}")

        try:
            QTimer.singleShot(1000, safe_start_memory_monitor)
            file_save_mgr.start()
            QTimer.singleShot(2000, safe_start_thread_monitoring)
            logger.debug("Memory monitor and file save manager scheduled")
        except Exception as exc:
            logger.error(f"Failed to schedule system monitor startup: {exc}")

    main_thread_tasks.append(("app_user_model_id", _task_app_user_model_id))
    main_thread_tasks.append(("install_tooltips", _task_install_tooltips))
    main_thread_tasks.append(("theme_init", _task_theme_init))
    post_startup_tasks.append(("env_diagnostics", _task_env_diagnostics))
    post_startup_tasks.append(("folder_memory_managers", _task_folder_memory_managers))
    post_startup_tasks.append(("file_save_thread_mgr", _task_file_save_thread_mgr))

    blocking_tasks = []

    def _task_device_storage_bootstrap():
        from utils.tab_device_migrator import migrate_all_tabs

        migrate_all_tabs()

    blocking_tasks.append(("device_storage_bootstrap", _task_device_storage_bootstrap))

    def _task_db_manager_warmup():
        from utils.db_manager import warmup_global_db_manager

        warmup_global_db_manager()

    post_startup_tasks.append(("db_manager_warmup", _task_db_manager_warmup))

    sequencer.set_tasks(
        main_thread_tasks=main_thread_tasks,
        blocking_tasks=blocking_tasks,
        post_startup_tasks=post_startup_tasks,
    )
    QTimer.singleShot(0, sequencer.start)

    def cleanup_resources():
        app._is_shutting_down = True
        logger.info("=== Starting application resource cleanup ===")

        try:
            sequencer.shutdown()
        except Exception as exc:
            logger.warning(f"Startup sequencer shutdown failed: {exc}")

        try:
            from utils.file_save_manager import global_file_save_manager as file_save_mgr

            file_save_mgr.flush()
            file_save_mgr.stop()
            logger.info("File save manager stopped")
        except Exception:
            pass

        try:
            from utils.memory_monitor import stop_memory_monitor

            stop_memory_monitor()
            logger.info("Memory monitor stopped")
        except Exception:
            pass

        try:
            from utils.thread_manager import global_thread_manager as thread_mgr

            thread_mgr.shutdown_monitoring()
            logger.info("Thread monitor stopped")
        except Exception:
            pass

        try:
            from components.table.shared.l2_refresh_service import global_l2_refresh_service

            global_l2_refresh_service.shutdown()
            logger.info("Global L2 refresh service stopped")
        except Exception:
            pass

        try:
            from utils.mqtt import global_mqtt_manager

            global_mqtt_manager.cleanup()
            logger.info("MQTT client resources cleaned")
        except Exception:
            pass

        try:
            from utils.db_manager import global_db_manager

            global_db_manager.cleanup()
            logger.info("Database manager resources cleaned")
        except Exception:
            pass

        try:
            from utils.file_info_cache import global_file_info_cache

            global_file_info_cache.cleanup()
            logger.info("File info cache cleaned")
        except Exception:
            pass

        logger.info("=== Application resource cleanup complete ===")

    try:
        sys.exit(app.exec())
    finally:
        cleanup_resources()
        logger.info("=== Application exit ===")


if __name__ == "__main__":
    main()