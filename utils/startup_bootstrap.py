"""Startup sequencing for App Shell mode.

The shell window is shown first with its internal splash overlay. Follow-up
initialization is split into small main-thread chunks and required background I/O.
Widget construction always stays on the main thread.
"""

from __future__ import annotations

from typing import Callable, List, Optional, Tuple

from PyQt6.QtCore import QEventLoop, QObject, QThread, QTimer, pyqtSignal
from PyQt6.QtWidgets import QApplication, QWidget


class BootstrapWorker(QThread):
    """Run blocking startup tasks such as DB migration and warmup off the UI thread."""

    progress = pyqtSignal(str)
    finished_ok = pyqtSignal()
    failed = pyqtSignal(str)

    def __init__(self, tasks: List[Tuple[str, Callable[[], None]]], parent: Optional[QObject] = None) -> None:
        super().__init__(parent)
        self._tasks = tasks
        self._cancelled = False

    def run(self) -> None:  # noqa: D401 - QThread entry point
        for name, task in self._tasks:
            if self._cancelled:
                return
            try:
                self.progress.emit(name)
                task()
            except Exception as exc:  # noqa: BLE001 - startup should continue when possible
                self.failed.emit(f"{name}: {exc}")
        if not self._cancelled:
            self.finished_ok.emit()

    def cancel(self) -> None:
        self._cancelled = True


class StartupSequencer(QObject):
    """Run required startup steps, then emit content_ready."""

    content_ready = pyqtSignal()
    step_failed = pyqtSignal(str)
    bootstrap_progress = pyqtSignal(str)

    def __init__(
        self,
        app,
        window,
        logger,
        *,
        blocking_tasks: Optional[List[Tuple[str, Callable[[], None]]]] = None,
        main_thread_tasks: Optional[List[Tuple[str, Callable[[], None]]]] = None,
        post_startup_tasks: Optional[List[Tuple[str, Callable[[], None]]]] = None,
        parent: Optional[QObject] = None,
    ) -> None:
        super().__init__(parent)
        self._app = app
        self._window = window
        self._logger = logger
        self._blocking_tasks = blocking_tasks or []
        self._main_thread_tasks = main_thread_tasks or []
        self._post_startup_tasks = post_startup_tasks or []
        self._worker: Optional[BootstrapWorker] = None
        self._started = False
        self._set_state("splash_visible")

    def set_tasks(
        self,
        *,
        main_thread_tasks: Optional[List[Tuple[str, Callable[[], None]]]] = None,
        blocking_tasks: Optional[List[Tuple[str, Callable[[], None]]]] = None,
        post_startup_tasks: Optional[List[Tuple[str, Callable[[], None]]]] = None,
    ) -> None:
        """Inject startup task lists before start()."""
        if self._started:
            raise RuntimeError("StartupSequencer already started; tasks cannot be changed")
        if main_thread_tasks is not None:
            self._main_thread_tasks = main_thread_tasks
        if blocking_tasks is not None:
            self._blocking_tasks = blocking_tasks
        if post_startup_tasks is not None:
            self._post_startup_tasks = post_startup_tasks

    def start(self) -> None:
        if self._started:
            return
        self._started = True
        self._set_state("bootstrap_loading")
        self._schedule_next_main_thread_step(0)

    def _schedule_next_main_thread_step(self, index: int) -> None:
        if not self._is_window_alive():
            return
        if index >= len(self._main_thread_tasks):
            self._start_blocking_phase()
            return
        name, task = self._main_thread_tasks[index]

        def _step() -> None:
            if not self._is_window_alive():
                return
            _pump_startup_events(self._window)
            try:
                task()
            except Exception as exc:  # noqa: BLE001
                self._logger.warning(f"Startup step [{name}] failed and was skipped: {exc}", exc_info=True)
                self.step_failed.emit(f"{name}: {exc}")
            _pump_startup_events(self._window)
            self._schedule_next_main_thread_step(index + 1)

        QTimer.singleShot(16 if index else 0, _step)

    def _start_blocking_phase(self) -> None:
        if not self._is_window_alive():
            return
        if not self._blocking_tasks:
            self._finalize()
            return

        self._worker = BootstrapWorker(self._blocking_tasks, parent=self)
        self._worker.progress.connect(self._on_bootstrap_progress)
        self._worker.failed.connect(self._on_bootstrap_failed)
        self._worker.finished_ok.connect(self._on_bootstrap_finished)
        self._worker.start()

    def _on_bootstrap_progress(self, name: str) -> None:
        self._logger.debug(f"Background startup task running: {name}")
        _pump_startup_events(self._window)
        self.bootstrap_progress.emit(name)

    def _on_bootstrap_failed(self, message: str) -> None:
        self._logger.warning(f"Background startup task failed and was skipped: {message}")
        self.step_failed.emit(message)

    def _on_bootstrap_finished(self) -> None:
        self._worker = None
        if not self._is_window_alive():
            return
        self._finalize()

    def _finalize(self) -> None:
        if not self._is_window_alive():
            return
        self._set_state("content_building")
        setattr(self._window, "_post_startup_tasks", list(self._post_startup_tasks))
        self._logger.info("Required startup steps complete; building main content")
        self.content_ready.emit()

    def _is_window_alive(self) -> bool:
        window = self._window
        if window is None:
            return False
        return bool(getattr(window, "_is_alive", False))

    def _set_state(self, state: str) -> None:
        window = self._window
        if window is not None:
            try:
                setattr(window, "_startup_state", state)
            except Exception:
                pass
        self._logger.info(f"Startup state: {state}")

    def shutdown(self) -> None:
        """Cancel and wait briefly for the background worker during app shutdown."""
        worker = self._worker
        if worker is None:
            return
        try:
            worker.cancel()
            worker.quit()
            worker.wait(2000)
        except Exception:
            pass
        finally:
            self._worker = None


def _pulse_splash(window) -> None:
    """强制按墙钟刷新启动页 spinner（不依赖积压的 timer 事件）。"""
    splash = getattr(window, "_splash", None) if window is not None else None
    pulse = getattr(splash, "pulse", None) if splash is not None else None
    if callable(pulse):
        try:
            pulse()
        except Exception:
            pass


def _pump_startup_events(window=None) -> None:
    """Yield between startup chunks so the shell splash can repaint smoothly."""
    app = QApplication.instance()
    if app is None:
        return
    _pulse_splash(window)
    # 多泵几次，让 PreciseTimer / 强制 repaint 真正上屏
    for _ in range(4):
        app.processEvents(
            QEventLoop.ProcessEventsFlag.ExcludeUserInputEvents
            | QEventLoop.ProcessEventsFlag.ExcludeSocketNotifiers
        )
        _pulse_splash(window)


class ContentBuildSequencer(QObject):
    """Build MainWindow core UI in chunks and enter the main content only when ready."""

    _STEP_COUNT = 8
    # 步骤之间让出约两帧，避免重活连跑导致启动页 loading 掉帧
    _STEP_YIELD_MS = 32

    def __init__(self, window, parent: Optional[QObject] = None) -> None:
        super().__init__(parent)
        self._window = window
        self._started = False

    def start(self) -> None:
        if self._started:
            return
        self._started = True
        self._schedule_step(0)

    def run_to_completion(self) -> None:
        """Synchronous fallback for non-shell mode."""
        if self._started:
            return
        self._started = True
        for index in range(self._STEP_COUNT):
            self._run_step(index, schedule_next=False)

    def _schedule_step(self, index: int) -> None:
        delay = 0 if index == 0 else self._STEP_YIELD_MS
        QTimer.singleShot(delay, lambda idx=index: self._run_step(idx))

    def _run_step(self, index: int, *, schedule_next: bool = True) -> None:
        window = self._window
        if window is None or not getattr(window, "_is_alive", False):
            return
        _pump_startup_events(window)
        try:
            if index == 0:
                self._step_watchdog()
            elif index == 1:
                self._step_sidebar_shell()
            elif index == 2:
                self._step_mqtt_tab_manager()
            elif index == 3:
                self._step_left_container()
            elif index == 4:
                self._step_setup_layout()
            elif index == 5:
                self._step_apply_theme()
            elif index == 6:
                self._step_finalize()
            elif index == 7:
                self._step_enter_main_window()
            else:
                return
        except Exception as exc:  # noqa: BLE001
            logger = getattr(window, "_logger", None)
            if logger is not None:
                logger.error(f"Content build step [{index}] failed: {exc}", exc_info=True)
            setattr(window, "_startup_state", "startup_failed")
            window._dismiss_splash()
            window._content_built = True
            return

        _pump_startup_events(window)
        if schedule_next and index + 1 < self._STEP_COUNT:
            self._schedule_step(index + 1)

    def _step_watchdog(self) -> None:
        window = self._window
        if getattr(window, "_startup_watchdog_installed", False):
            return
        from utils.observability import install_main_thread_watchdog, register_main_window

        register_main_window(window)
        install_main_thread_watchdog(QApplication.instance())
        window._startup_watchdog_installed = True

    def _step_sidebar_shell(self) -> None:
        from PyQt6.QtWidgets import QVBoxLayout

        from sidebar import Sidebar
        from tooltip import Tooltip

        window = self._window
        window.sidebar = Sidebar(window)
        window.sidebar.setStyleSheet(window._style_manager.get_style("window", "sidebar"))
        window.tooltip = Tooltip(window)
        window.right_container = QWidget(window)
        window.right_container.setObjectName("right_container")
        window.right_container.setStyleSheet(
            window._style_manager.get_style("window", "right_container")
        )
        right_layout = QVBoxLayout(window.right_container)
        right_layout.setSpacing(0)
        right_layout.setContentsMargins(0, 0, 0, 0)
        window._right_layout = right_layout

    def _step_mqtt_tab_manager(self) -> None:
        from utils.mqtt_tab_manager import MqttTabManager

        window = self._window
        window.mqtt_tab_manager = MqttTabManager(
            window.right_container,
            tooltip=window.tooltip,
            main_window=window,
        )

    def _step_left_container(self) -> None:
        from utils.left_container.container_manager import LeftContainerManager

        window = self._window
        window.left_container_manager = LeftContainerManager(
            window, window.tooltip, window.mqtt_tab_manager
        )
        right_layout = getattr(window, "_right_layout", None)
        if right_layout is not None:
            right_layout.addWidget(window.mqtt_tab_manager)

    def _step_setup_layout(self) -> None:
        self._window.setup_layout()
        # 侧栏已加入布局，首次定位菜单按钮（此时 mapTo 坐标正确）
        sidebar = getattr(self._window, 'sidebar', None)
        am = getattr(sidebar, 'animation_manager', None) if sidebar is not None else None
        if am is not None:
            am._position_menu_button()

    def _step_apply_theme(self) -> None:
        from utils.app_theme_manager import global_app_theme_manager
        from utils.theme_applier import apply_app_theme

        window = self._window
        global_app_theme_manager.effective_theme_changed.connect(
            window._on_effective_theme_changed
        )
        # 启动页期间只刷壳层，完整主题延后到 splash 关闭后，减轻主线程卡顿
        apply_app_theme(window, scope="shell")
        _pump_startup_events(window)

    def _step_finalize(self) -> None:
        window = self._window
        window._content_built = True
        window._ensure_tab_styles_applied()
        rpc = getattr(window, "right_panel_collapse_manager", None)
        if rpc is not None:
            rpc.ensure_expanded()
        window._sync_window_chrome()
        window._sync_mqtt_timers()

        # 侧栏与折叠钮延后到 splash 关闭后再显示，避免 raise 盖住启动页
        sidebar = getattr(window, 'sidebar', None)
        am = getattr(sidebar, 'animation_manager', None) if sidebar is not None else None
        if am is not None:
            am._position_menu_button()  # splash 期间仅定位并保持隐藏

    def _step_enter_main_window(self) -> None:
        window = self._window
        setattr(window, "_startup_state", "main_ready")
        logger = getattr(window, "_logger", None)
        if logger is not None:
            logger.info("Startup state: main_ready")
        # 淡出前再同步壳层，确保透明页下是主题画布色而非系统白底
        try:
            sync = getattr(window, "_sync_window_chrome", None)
            if callable(sync):
                sync()
            chrome = getattr(window, "update_window_corner_chrome", None)
            if callable(chrome):
                chrome(force=True)
            window.update()
        except Exception:
            pass
        window._dismiss_splash()

        # splash 关闭后再恢复页签，避免启动页期间嵌套创建页面
        mqtt_tm = getattr(window, "mqtt_tab_manager", None)
        begin_tabs = getattr(mqtt_tm, "begin_deferred_tab_state_load", None)
        if callable(begin_tabs):
            QTimer.singleShot(0, begin_tabs)

        # splash 关闭后再补全工作区主题（此前仅 shell）
        def _apply_full_theme() -> None:
            if not getattr(window, "_is_alive", False):
                return
            try:
                from utils.theme_applier import apply_app_theme

                apply_app_theme(window, scope="mqtt")
            except Exception:
                pass

        QTimer.singleShot(0, _apply_full_theme)

        lcm = getattr(window, "left_container_manager", None)
        if lcm is not None and not getattr(lcm, "_window_shown", False):
            QTimer.singleShot(0, lcm.mark_window_shown)

        QTimer.singleShot(100, window._ensure_tab_styles_applied)
        QTimer.singleShot(100, window._sync_window_chrome)
        QTimer.singleShot(100, window._sync_mqtt_timers)

        # 打包首次启动：引导遮罩结束后再进非关键初始化（避免网关弹窗抢前）
        showed_onboarding = False
        try:
            show_fn = getattr(window, "_show_onboarding_if_needed", None)
            if callable(show_fn):
                showed_onboarding = bool(show_fn())
        except Exception:
            showed_onboarding = False

        if showed_onboarding:
            overlay = getattr(window, "_onboarding", None)
            if overlay is not None:
                overlay.finished.connect(self._on_onboarding_finished)
                return
        self._schedule_post_splash_startup()

    def _on_onboarding_finished(self) -> None:
        window = self._window
        if window is not None:
            setattr(window, "_onboarding", None)
        self._schedule_post_splash_startup()

    def _schedule_post_splash_startup(self) -> None:
        window = self._window
        if window is None or not getattr(window, "_is_alive", False):
            return
        QTimer.singleShot(150, window.init_non_critical_components)
        QTimer.singleShot(200, self._run_post_startup_tasks)

        # 空闲时预计算浅色样式，避免首次切换主题卡顿
        try:
            from utils.style_manager import global_style_manager
            QTimer.singleShot(2000, global_style_manager.preload_light_palettes)
        except Exception:
            pass

    def _run_post_startup_tasks(self) -> None:
        window = self._window
        if window is None or not getattr(window, "_is_alive", False):
            return
        setattr(window, "_startup_state", "post_startup")
        logger = getattr(window, "_logger", None)
        if logger is not None:
            logger.info("Startup state: post_startup")
        tasks = list(getattr(window, "_post_startup_tasks", []) or [])
        self._run_post_startup_task(tasks, 0)

    def _run_post_startup_task(self, tasks: List[Tuple[str, Callable[[], None]]], index: int) -> None:
        window = self._window
        if window is None or not getattr(window, "_is_alive", False):
            return
        if index >= len(tasks):
            return
        name, task = tasks[index]

        def _step() -> None:
            if not getattr(window, "_is_alive", False):
                return
            try:
                task()
            except Exception as exc:  # noqa: BLE001
                logger = getattr(window, "_logger", None)
                if logger is not None:
                    logger.warning(f"Post-startup step [{name}] failed and was skipped: {exc}", exc_info=True)
            self._run_post_startup_task(tasks, index + 1)

        QTimer.singleShot(0, _step)
