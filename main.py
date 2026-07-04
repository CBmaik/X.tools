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
from PyQt6.QtCore import QUrl
from PyQt6.QtGui import QDesktopServices, QFont

from utils.qt_font_utils import ensure_positive_point_size


def _read_app_version_from_resources(path_manager) -> str:
    try:
        version_path = path_manager.get_resource_path("version.txt")
        with open(version_path, "r", encoding="utf-8") as f:
            v = f.read().strip()
            return v if v else "1.0.0"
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

    message = f"应用程序启动失败: {exc}"
    if informative and informative.strip():
        message = f"{message}\n\n{informative.strip()}"
    else:
        message = f"{message}\n\n请检查日志文件获取详细信息。"

    ConfirmDialog.show_error_with_action(
        None,
        "启动失败",
        message,
        action_text="打开日志文件夹",
        on_action=_open_application_log_folder,
    )


def main():
    os.environ.setdefault("QT_LOGGING_RULES", "qt.qpa.screen=false")

    app = QApplication(sys.argv)
    from utils.qt_main_thread import ensure_main_thread_dispatcher

    ensure_main_thread_dispatcher(app)
    from utils.design_tokens import font_stack

    ui_font = QFont()
    ui_font.setFamilies([f.strip('"') for f in font_stack("ui").replace("'", "").split(", ")])
    ui_font.setPointSize(10)
    app.setFont(ensure_positive_point_size(ui_font, default_pt=10))

    app.setApplicationName("X.tools")
    app.setOrganizationName("X.tools")
    app.setOrganizationDomain("xtools.com")

    logger = importlib.import_module('utils.logger').global_logger
    path_manager = importlib.import_module('utils.path_manager').global_path_manager

    app_version = _read_app_version_from_resources(path_manager)
    app.setApplicationVersion(app_version)

    app_icon_shared = None
    try:
        QIcon = importlib.import_module('PyQt6.QtGui').QIcon
        app_icon_shared = QIcon(path_manager.get_resource_path("creatives/X.tools.png"))
    except Exception as e:
        logger.error(f"加载应用图标失败: {e}")

    if app_icon_shared is not None and not app_icon_shared.isNull():
        try:
            app.setWindowIcon(app_icon_shared)
            logger.debug("Application icon set from resources (shared QIcon)")
        except Exception as e:
            logger.error(f"设置应用图标失败: {e}")

    # ---- 异常钩子需尽早安装，保证 Phase 2 异步步骤的崩溃也能被捕获 ----
    def handle_exception(exc_type, exc_value, exc_traceback):
        if issubclass(exc_type, KeyboardInterrupt):
            sys.__excepthook__(exc_type, exc_value, exc_traceback)
            return

        error_msg = f"{exc_type.__name__}: {exc_value}"
        stack_trace = ''.join(traceback.format_exception(exc_type, exc_value, exc_traceback))
        logger.critical(f"未捕获的异常: {error_msg}\n{stack_trace}")

        try:
            from components.confirm_dialog import ConfirmDialog
            ConfirmDialog.show_error(
                None,
                "应用程序错误",
                f"应用程序发生未捕获的异常: {error_msg}\n\n请检查日志文件获取详细信息。",
            )
        except Exception:
            pass

    sys.excepthook = handle_exception

    from utils.main_thread_guard import install_threading_excepthook

    install_threading_excepthook()

    logger.info("=== 应用程序启动 ===")
    logger.info(f"Python版本: {sys.version}")
    logger.info(f"当前工作目录: {os.getcwd()}")
    from utils.qt_dpi_bootstrap import ui_scale_mode

    logger.info(f"UI 缩放模式: {ui_scale_mode()}（fixed100=保持100%设计密度，system=跟随系统缩放）")

    # ============ Phase 1：以 App Shell 模式立即显示窗口 ============
    # 仅构造窗口外壳 + 启动遮罩，重组件由 build_content() 在 Phase 2 完成后异步构造。
    from utils.startup_bootstrap import StartupSequencer

    MainWindow = importlib.import_module('main_window').MainWindow

    main_icon = app_icon_shared if (app_icon_shared is not None and not app_icon_shared.isNull()) else None

    sequencer: Optional["StartupSequencer"] = None
    try:
        window = MainWindow(app_icon=main_icon, shell_mode=True)

        sequencer = StartupSequencer(app, window, logger, parent=app)
        sequencer.content_ready.connect(window.build_content)

        window.show()
        # 强制首帧绘制，让用户立即看到 Logo + 脉冲指示器
        try:
            app.processEvents()
        except Exception:
            pass

        logger.info("App Shell 窗口已显示，开始异步加载后台组件")
    except Exception as e:
        error_msg = f"应用程序初始化失败: {e}\n\n请检查日志文件获取详细信息。"
        logger.critical(f"Unexpected error: {type(e).__name__}: {e}", exc_info=True)
        try:
            _show_startup_failure_dialog(app, e, informative=error_msg)
        except Exception:
            pass
        sys.exit(1)
        return

    # ============ Phase 2：分块异步初始化（事件循环驱动 + 后台线程） ============
    # 主线程轻量步骤：每步经 QTimer.singleShot(0) 让出事件循环，遮罩动画持续刷新。
    main_thread_tasks = []

    def _task_env_diagnostics():
        try:
            from utils.env_diagnostic import log_environment_diagnostics
            log_environment_diagnostics()
        except Exception as diag_exc:
            logger.warning(f"环境诊断执行失败（不影响主流程）: {diag_exc}")

    def _task_app_user_model_id():
        if sys.platform != 'win32':
            logger.debug(f"跳过设置应用ID（当前平台: {sys.platform}）")
            return
        try:
            import ctypes
            myappid = 'X.tools.application.1.0'
            ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID(myappid)
            logger.debug(f"已设置Windows应用ID: {myappid}")
        except Exception as e:
            logger.error(f"设置应用ID失败: {e}")

    def _task_install_tooltips():
        from utils.rounded_tooltip import install_app_hover_tooltips
        install_app_hover_tooltips(app)

    def _task_theme_init():
        from utils.app_theme_manager import global_app_theme_manager
        global_app_theme_manager.initialize()

    def _task_folder_memory_managers():
        importlib.import_module('utils.folder_manager')
        importlib.import_module('utils.memory_monitor')

    def _task_file_save_thread_mgr():
        app._is_shutting_down = False

        from utils.file_save_manager import global_file_save_manager as file_save_mgr
        from utils.thread_manager import global_thread_manager as thread_mgr
        from utils.memory_monitor import start_memory_monitor

        def safe_start_memory_monitor():
            if getattr(app, '_is_shutting_down', False):
                return
            try:
                start_memory_monitor()
            except Exception as e:
                logger.error(f"延迟启动内存监控失败: {e}")

        def safe_start_thread_monitoring():
            if getattr(app, '_is_shutting_down', False):
                return
            try:
                thread_mgr.start_monitoring()
            except Exception as e:
                logger.error(f"延迟启动线程监控失败: {e}")

        try:
            from PyQt6.QtCore import QTimer
            QTimer.singleShot(1000, safe_start_memory_monitor)
            file_save_mgr.start()
            QTimer.singleShot(2000, safe_start_thread_monitoring)
            logger.debug("内存监控和文件保存管理器将在1秒后启动")
        except Exception as e:
            logger.error(f"设置系统监控启动失败: {e}")

    main_thread_tasks.append(("env_diagnostics", _task_env_diagnostics))
    main_thread_tasks.append(("app_user_model_id", _task_app_user_model_id))
    main_thread_tasks.append(("install_tooltips", _task_install_tooltips))
    main_thread_tasks.append(("theme_init", _task_theme_init))
    main_thread_tasks.append(("folder_memory_managers", _task_folder_memory_managers))
    main_thread_tasks.append(("file_save_thread_mgr", _task_file_save_thread_mgr))

    # 阻塞 I/O 步骤：放到后台线程，避免卡住 UI 与遮罩动画。
    blocking_tasks = []

    def _task_device_storage_bootstrap():
        # 直接在 BootstrapWorker 自己的 QThread 上同步跑完迁移，
        # 确保 content_ready 在迁移真正结束后才触发（避免与 LoadFilesWorker 的
        # ensure_tab_ready/maybe_migrate_tab 并发写读 devices.db 的 SQLite 竞态）。
        from utils.tab_device_migrator import migrate_all_tabs
        migrate_all_tabs()

    blocking_tasks.append(("device_storage_bootstrap", _task_device_storage_bootstrap))

    def _task_db_manager_warmup():
        # 在后台线程预热全局 DBManager：触发 _init_db（DDL/连接池），
        # 避免首次交互路径（切页签/打开表格）在主线程承担初始化开销。
        from utils.db_manager import warmup_global_db_manager
        warmup_global_db_manager()

    blocking_tasks.append(("db_manager_warmup", _task_db_manager_warmup))

    sequencer.set_tasks(
        main_thread_tasks=main_thread_tasks,
        blocking_tasks=blocking_tasks,
    )
    sequencer.start()

    def cleanup_resources():
        app._is_shutting_down = True
        logger.info("=== 开始清理应用程序资源 ===")

        try:
            sequencer.shutdown()
        except Exception as e:
            logger.warning(f"启动编排器关闭失败: {e}")

        try:
            try:
                from utils.file_save_manager import global_file_save_manager as file_save_mgr
                file_save_mgr.flush()
                logger.info("文件保存队列已刷新")
            except Exception:
                pass

            try:
                from utils.memory_monitor import stop_memory_monitor
                stop_memory_monitor()
                logger.info("内存监控已停止")
            except Exception:
                pass

            try:
                from utils.thread_manager import global_thread_manager as thread_mgr
                thread_mgr.shutdown_monitoring()
                logger.info("线程池监控已停止")
            except Exception:
                pass

            try:
                from utils.file_save_manager import global_file_save_manager as file_save_mgr
                file_save_mgr.stop()
                logger.info("文件保存管理器已停止")
            except Exception:
                pass

            try:
                from components.table.shared.l2_refresh_service import global_l2_refresh_service
                global_l2_refresh_service.shutdown()
                logger.info("全局 L2 刷新服务已停止")
            except Exception:
                pass

            try:
                from utils.mqtt import global_mqtt_manager
                global_mqtt_manager.cleanup()
                logger.info("MQTT 客户端资源已清理")
            except Exception:
                pass

            try:
                from utils.db_manager import global_db_manager
                global_db_manager.cleanup()
                logger.info("数据库管理器资源已清理")
            except Exception:
                pass

            try:
                from utils.file_info_cache import global_file_info_cache
                global_file_info_cache.cleanup()
                logger.info("文件信息缓存已清理")
            except Exception:
                pass

            logger.info("=== 应用程序资源清理完成 ===")
        except Exception as e:
            logger.error(f"清理资源失败: {e}")

    try:
        sys.exit(app.exec())
    finally:
        cleanup_resources()
        logger.info("=== 应用程序退出 ===")


if __name__ == "__main__":
    main()
