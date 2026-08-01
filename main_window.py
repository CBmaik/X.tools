from typing import Optional

from PyQt6.QtCore import Qt, QTimer, QEvent
from PyQt6.QtGui import QIcon
from PyQt6.QtWidgets import (
    QWidget, QHBoxLayout, QVBoxLayout, QLabel, QSplitter, QApplication, QStackedWidget
)
from window_base import WindowBase, WindowState
from main_window_ai_mixin import AiPageMixin


class MainWindow(AiPageMixin, WindowBase):
    def __init__(self, app_icon: Optional[QIcon] = None, shell_mode: bool = False):
        super().__init__()

        from utils.path_manager import global_path_manager
        from utils.logger import global_logger
        from utils.style_manager import global_style_manager
        from utils.main_window_init_manager import MainWindowInitManager

        self._logger = global_logger
        self._style_manager = global_style_manager

        # 添加生命周期标志（修复：防止窗口关闭后回调仍执行）
        self._is_alive = True
        self._stale_mqtt_tab_indices: set[int] = set()
        self._tray_manager = None

        # App Shell 模式相关状态
        self._shell_mode = shell_mode
        self._splash = None
        self._content_built = False
        self._content_build_started = False
        self._content_build_sequencer = None
        self._post_startup_tasks = []
        self._startup_state = "splash_visible" if shell_mode else "content_building"

        if app_icon is not None and not app_icon.isNull():
            self.setWindowIcon(app_icon)
        else:
            try:
                from utils.app_icon import load_app_icon

                fallback_icon = load_app_icon()
                if not fallback_icon.isNull():
                    self.setWindowIcon(fallback_icon)
            except Exception as e:
                self._logger.error(f"Failed to set window icon: {e}")

        self.left_container_fixed_width = 360
        self.left_container_min_width = 360

        # resizeEvent / WindowStateChange 防抖（合并连续 layout，避免最大化时重复重算）
        from utils.runtime_tuning import main_window_resize_throttle_ms

        self._resize_throttle_ms = main_window_resize_throttle_ms()
        self._resize_debounce_timer = QTimer(self)
        self._resize_debounce_timer.setSingleShot(True)
        self._resize_debounce_timer.timeout.connect(self._execute_window_layout_settle)

        self._mqtt_timer_sync_timer = QTimer(self)
        self._mqtt_timer_sync_timer.setSingleShot(True)
        self._mqtt_timer_sync_timer.timeout.connect(self._sync_mqtt_timers)

        # 分割线延迟高亮：光标停留500ms后高亮

        self.init_manager = MainWindowInitManager(self)
        self.init_manager.setup_window_properties()
        self.init_manager.setup_initial_size()

        self.setMinimumSize(200, 200)
        app = QApplication.instance()
        if app is not None:
            app.installEventFilter(self)

        if shell_mode:
            self._install_splash()
        else:
            self.build_content()

    _MOUSE_FILTER_EVENTS = frozenset({
        QEvent.Type.MouseButtonPress,
        QEvent.Type.MouseMove,
        QEvent.Type.MouseButtonRelease,
        QEvent.Type.MouseButtonDblClick,
    })

    def eventFilter(self, watched, event):
        if not getattr(self, '_is_alive', False):
            return False

        if self._xiaotai_chat_handles_key(watched, event):
            return True

        if event.type() not in self._MOUSE_FILTER_EVENTS:
            return False

        if not isinstance(watched, QWidget):
            return False
        if watched is not self and not self.isAncestorOf(watched):
            return False

        et = event.type()
        global_pos = event.globalPosition().toPoint()

        if et == QEvent.Type.MouseButtonPress:
            if event.button() != Qt.MouseButton.LeftButton:
                return False
            if (self.window_state == WindowState.NORMAL and
                    not self._fixed_resize_blocked() and
                    self.try_start_resize_at_global_point(global_pos)):
                return True
            # 武装标题栏拖拽（不吞按下，保证双击最大化/还原）
            if (self.window_state == WindowState.NORMAL and
                    self._is_title_bar_chrome_hit(watched, global_pos)):
                self.arm_title_drag_at_global(global_pos)
            return False

        if et == QEvent.Type.MouseMove:
            if event.buttons() & Qt.MouseButton.LeftButton:
                if (
                    getattr(self, "_title_drag_armed", False)
                    or self._pending_unsnap
                    or self.window_state == WindowState.DRAGGING
                ):
                    if self.update_title_drag_at_global(global_pos):
                        return True
            elif (self.window_state == WindowState.NORMAL and
                    event.buttons() == Qt.MouseButton.NoButton):
                self.sync_resize_hover_from_global_point(global_pos)
            return False

        if et == QEvent.Type.MouseButtonRelease:
            if event.button() == Qt.MouseButton.LeftButton and (
                getattr(self, "_title_drag_armed", False)
                or self._pending_unsnap
                or self.window_state == WindowState.DRAGGING
            ):
                # 未超阈值的单击/双击：只清除武装态，不吞 release
                was_dragging = self.window_state == WindowState.DRAGGING
                self.end_title_drag()
                return was_dragging
            return False

        if et == QEvent.Type.MouseButtonDblClick:
            if (event.button() == Qt.MouseButton.LeftButton and
                    self._is_title_bar_chrome_hit(watched, global_pos)):
                self.toggle_chrome_maximize()
                return True

        return False

    def _is_title_bar_chrome_hit(self, watched: QWidget, global_pos) -> bool:
        """页签顶栏空白区（非窗口控件/页签按钮）视为标题栏交互区。"""
        for name in ('mqtt_tab_manager',):
            tab_manager = getattr(self, name, None)
            if tab_manager is None:
                continue
            top = getattr(tab_manager, 'top_container', None)
            if top is None or not top.isVisible():
                continue
            if watched is not top and watched is not tab_manager and not top.isAncestorOf(watched):
                continue

            local = top.mapFromGlobal(global_pos)
            if not top.rect().contains(local):
                continue

            controls = getattr(tab_manager, 'window_controls', None)
            if controls is not None and controls.isVisible():
                ctrl_local = controls.mapFromGlobal(global_pos)
                if controls.rect().contains(ctrl_local):
                    return False

            tab_container = getattr(tab_manager, 'tab_container', None)
            if tab_container is not None:
                tab_local = tab_container.mapFromGlobal(global_pos)
                add_btn = getattr(tab_manager, 'add_tab_btn', None)
                if add_btn is not None and add_btn.geometry().contains(tab_local):
                    return False
                for tab in getattr(tab_manager, 'tabs', None) or []:
                    if tab.geometry().contains(tab_local):
                        return False

            return True

        return False

    def _install_splash(self) -> None:
        if not getattr(self, '_is_alive', False):
            return
        try:
            from utils.splash_overlay import SplashOverlay
            from utils.theme_palette import is_app_dark

            self._splash = SplashOverlay(self, dark=is_app_dark())
        except Exception as e:
            self._logger.error(f"Failed to install startup splash: {e}", exc_info=True)
            self._splash = None

    def _dismiss_splash(self) -> None:
        """淡出并销毁启动遮罩。"""
        splash = getattr(self, '_splash', None)
        if splash is None:
            self._reveal_startup_sidebar_chrome()
            return
        self._splash = None
        try:
            splash.fade_out(300)
        except Exception as e:
            self._logger.debug(f"淡出启动遮罩失败，直接销毁: {e}")
            try:
                splash.deleteLater()
            except Exception:
                pass
        self._reveal_startup_sidebar_chrome()

    def _reveal_startup_sidebar_chrome(self) -> None:
        """启动页结束后再显示侧栏与折叠按钮，避免盖在 splash 上。"""
        if not getattr(self, "_is_alive", False):
            return
        sidebar = getattr(self, "sidebar", None)
        if sidebar is not None:
            sidebar.show()
            am = getattr(sidebar, "animation_manager", None)
            if am is not None:
                am._position_menu_button()
            elif getattr(sidebar, "menu_btn", None) is not None:
                sidebar.menu_btn.setVisible(True)
                sidebar.menu_btn.show()
                sidebar.menu_btn.raise_()
        for controls in self._iter_window_controls():
            reveal = getattr(controls, "reveal_panel_button_if_ready", None)
            if callable(reveal):
                reveal()

    def _show_onboarding_if_needed(self) -> bool:
        """打包首次启动时展示使用引导。返回 True 表示已展示并等待 finished。"""
        if not getattr(self, "_is_alive", False):
            return False
        try:
            from utils.onboarding_pref import should_show_onboarding

            if not should_show_onboarding():
                return False
            from components.onboarding.onboarding_overlay import OnboardingOverlay

            self._onboarding = OnboardingOverlay(self)
            self._logger.info("Startup: showing first-run onboarding guide")
            return True
        except Exception as e:
            self._logger.error(f"Failed to show onboarding guide: {e}", exc_info=True)
            self._onboarding = None
            return False

    def build_content(self):
        """Build core content through the startup content sequencer."""
        if not getattr(self, '_is_alive', False):
            return
        if getattr(self, '_content_built', False) or getattr(self, '_content_build_started', False):
            return
        self._content_build_started = True
        self._startup_state = "content_building"
        try:
            from utils.startup_bootstrap import ContentBuildSequencer

            self._content_build_sequencer = ContentBuildSequencer(self, parent=self)
            if getattr(self, '_shell_mode', False):
                self._content_build_sequencer.start()
            else:
                self._content_build_sequencer.run_to_completion()
        except Exception as e:
            self._logger.error(f"Core content initialization failed: {e}", exc_info=True)
            self._startup_state = "startup_failed"
            self._dismiss_splash()

    def init_non_critical_components(self):
        # 添加生命周期检查（修复：防止窗口关闭后回调访问已销毁对象）
        if not getattr(self, '_is_alive', False):
            return

        try:
            from utils.mqtt.mqtt_status_manager import MqttStatusManager
            self.mqtt_status_manager = MqttStatusManager(self, self.mqtt_tab_manager, self.left_container_manager)
            self.mqtt_status_manager.sync_from_main_window(self)

            # 活动页签首次展示且完全无数据时引导网关注册
            mqtt_tm = getattr(self, "mqtt_tab_manager", None)
            prompt = getattr(mqtt_tm, "maybe_prompt_gateway_setup", None) if mqtt_tm else None
            if callable(prompt):
                prompt(delay_ms=100)

            from utils.observability import install_main_thread_watchdog, register_main_window

            register_main_window(self)
            install_main_thread_watchdog(QApplication.instance())

            self._ensure_xiaotai_chrome()
            QTimer.singleShot(800, self._maybe_start_ai_autonomous)
        except Exception as e:
            self._logger.error(f"初始化非关键组件失败: {e}", exc_info=True)

    def _ensure_xiaotai_chrome(self, force: bool = False) -> None:
        """创建悬浮小泰并初始化聊天/自主控制器（幂等）。"""
        from components.common.xiaotai_floating_preferences import is_xiaotai_enabled

        if not force and not is_xiaotai_enabled():
            return
        existing = getattr(self, "ai_floating_icon", None)
        if existing is not None:
            try:
                if getattr(existing, "is_alive", lambda: True)():
                    return
            except RuntimeError:
                pass
            self.ai_floating_icon = None
            # 旧图标已销毁时同步丢掉聊天/自主控制器，避免锚到僵尸对象
            old_chat = getattr(self, "_xiaotai_chat", None)
            if old_chat is not None:
                try:
                    old_chat.shutdown()
                except Exception:
                    pass
                self._xiaotai_chat = None
            old_auto = getattr(self, "_xiaotai_autonomous", None)
            if old_auto is not None:
                try:
                    old_auto.stop()
                except Exception:
                    pass
                self._xiaotai_autonomous = None
                self._ai_autonomous_started = False
        try:
            from components.common.xiaotai_floating_icon import XiaotaiFloatingIcon

            self.ai_floating_icon = XiaotaiFloatingIcon(self, host=self)
            self.ai_floating_icon.clicked.connect(self._toggle_xiaotai_chat)
            self.ai_floating_icon.show()
            icon = self.ai_floating_icon
            QTimer.singleShot(
                0,
                lambda: icon.apply_saved_placement()
                if getattr(icon, "is_alive", lambda: False)()
                else None,
            )
            self.ai_floating_icon.raise_()
            self._init_ai_page_state()
        except Exception as e:
            self._logger.error(f"初始化小泰 AI 失败: {e}", exc_info=True)

    def _on_effective_theme_changed(self, _theme: str) -> None:
        """主题切换：壳层瞬间 + 可见页优先；AI/小泰在 Phase C 异步刷新。"""
        if not getattr(self, "_is_alive", False):
            return

        mqtt_tm = getattr(self, "mqtt_tab_manager", None)
        if mqtt_tm is not None:
            active = getattr(mqtt_tm, "active_tab_index", 0)
            n = len(getattr(mqtt_tm, "tab_pages", []) or [])
            self._stale_mqtt_tab_indices = {i for i in range(n) if i != active}

        from utils.theme_applier import apply_app_theme

        apply_app_theme(self, scope="auto")

    def _catch_up_stale_theme_if_needed(self) -> None:
        """侧栏/页签切换时统一补刷 stale 主题。"""
        try:
            from utils.theme_applier import catch_up_stale_theme

            catch_up_stale_theme(self)
        except Exception:
            pass

    def _refresh_stale_mqtt_tab_if_needed(self) -> None:
        mqtt_tm = getattr(self, "mqtt_tab_manager", None)
        if mqtt_tm is None:
            return
        active = getattr(mqtt_tm, "active_tab_index", 0)
        stale = getattr(self, "_stale_mqtt_tab_indices", None) or set()
        if active not in stale:
            return

        from utils.theme_applier import refresh_active_mqtt_workspace

        refresh_active_mqtt_workspace(self)
        stale.discard(active)

    def sidebar_width(self) -> int:
        sidebar = getattr(self, 'sidebar', None)
        if sidebar is not None:
            return sidebar.width()
        return 70

    def left_panel_width(self) -> int:
        splitter = getattr(self, 'main_splitter', None)
        if splitter is not None:
            sizes = splitter.sizes()
            if sizes:
                return sizes[0]
        return getattr(self, 'left_container_fixed_width', 360)

    def setup_layout(self):
        try:
            main_layout = QHBoxLayout(self)
            main_layout.setSpacing(0)
            # margins synced by WindowBase._sync_chrome_content_margins
            pad = self._chrome_shadow_pad() if hasattr(self, '_chrome_shadow_pad') else 0
            main_layout.setContentsMargins(pad, pad, pad, pad)

            main_layout.addWidget(self.sidebar)

            from utils.theme_palette import main_splitter_stylesheet

            main_splitter = QSplitter(Qt.Orientation.Horizontal, self)
            main_splitter.setStyleSheet(main_splitter_stylesheet())

            left_container_widget = self.left_container_manager.get_left_container()
            left_container_widget.setMinimumWidth(self.left_container_min_width)

            main_splitter.addWidget(left_container_widget)
            main_splitter.addWidget(self.right_container)

            self.main_splitter = main_splitter

            main_splitter.splitterMoved.connect(self.on_splitter_moved)

            right_width = max(100, self.width() - self.left_container_fixed_width - 40)
            main_splitter.setSizes([self.left_container_fixed_width, right_width])

            from components.alm.http.alm_task_scheduler import AlmTaskScheduler

            # Shared ALM/BI background scheduler (private pool, max 4).
            self._alm_task_scheduler = AlmTaskScheduler(parent=self)

            self.content_stack = QStackedWidget(self)
            self.content_stack.addWidget(main_splitter)  # 0 = MQTT workspace

            # Perf / ALM 延后到首次打开或 splash 关闭后预热，缩短启动页主线程冻结
            self.perf_workspace = None
            self.perf_panel = None
            self._perf_placeholder = QWidget(self)
            perf_layout = QVBoxLayout(self._perf_placeholder)
            perf_layout.setContentsMargins(0, 0, 0, 0)
            perf_hint = QLabel("页面性能将在首次打开时加载…", self._perf_placeholder)
            perf_hint.setAlignment(Qt.AlignmentFlag.AlignCenter)
            perf_layout.addWidget(perf_hint)
            self.content_stack.addWidget(self._perf_placeholder)  # 1 = perf placeholder

            self.alm_workspace = None
            self._alm_placeholder = QWidget(self)
            alm_layout = QVBoxLayout(self._alm_placeholder)
            alm_layout.setContentsMargins(0, 0, 0, 0)
            alm_hint = QLabel("ALM 工作区将在首次打开时加载…", self._alm_placeholder)
            alm_hint.setAlignment(Qt.AlignmentFlag.AlignCenter)
            alm_layout.addWidget(alm_hint)
            self.content_stack.addWidget(self._alm_placeholder)  # 2 = ALM placeholder

            # BI is lazy-created on first sidebar open to keep MQTT startup light.
            self.bi_workspace = None
            self._bi_placeholder = QWidget(self)
            ph_layout = QVBoxLayout(self._bi_placeholder)
            ph_layout.setContentsMargins(0, 0, 0, 0)
            ph_hint = QLabel("BI 工作区将在首次打开时加载…", self._bi_placeholder)
            ph_hint.setAlignment(Qt.AlignmentFlag.AlignCenter)
            ph_layout.addWidget(ph_hint)
            self.content_stack.addWidget(self._bi_placeholder)  # 3 = BI placeholder

            from components.common.feature_code_store import is_test_mgmt_enabled

            self.test_mgmt_workspace = None
            self._test_mgmt_placeholder = None
            if is_test_mgmt_enabled():
                self._test_mgmt_placeholder = QWidget(self)
                tm_layout = QVBoxLayout(self._test_mgmt_placeholder)
                tm_layout.setContentsMargins(0, 0, 0, 0)
                tm_hint = QLabel(
                    "测试管理将在首次打开时加载…", self._test_mgmt_placeholder
                )
                tm_hint.setAlignment(Qt.AlignmentFlag.AlignCenter)
                tm_layout.addWidget(tm_hint)
                self.content_stack.addWidget(self._test_mgmt_placeholder)  # 4 = test_mgmt
            main_layout.addWidget(self.content_stack)

            # 分割线 handle 延迟高亮：使用可复用过滤器
            from utils.splitter_hover_filter import SplitterHandleHoverFilter
            self._main_splitter_hover_filter = SplitterHandleHoverFilter(main_splitter, vertical=False)

            from utils.right_panel_collapse_manager import RightPanelCollapseManager

            self.right_panel_collapse_manager = RightPanelCollapseManager(self)

            self.update_window_corner_chrome(force=True)

            self.sidebar.set_mqtt_icon_clicked_callback(self._show_mqtt_workspace)
            self.sidebar.set_perf_icon_clicked_callback(self._show_perf_workspace)
            self.sidebar.set_alm_icon_clicked_callback(self._show_alm_workspace)
            self.sidebar.set_bi_icon_clicked_callback(self._show_bi_workspace)
            if is_test_mgmt_enabled():
                self.sidebar.set_test_mgmt_icon_clicked_callback(
                    self._show_test_mgmt_workspace
                )
            self.sidebar.set_active_button('mqtt')
            self.mqtt_tab_manager.tab_changed.connect(self.on_tab_changed)

        except Exception as e:
            self._logger.error(f'设置窗口布局失败: {e}')

    def _show_mqtt_workspace(self) -> None:
        stack = getattr(self, "content_stack", None)
        if stack is not None:
            stack.setCurrentIndex(0)
        mqtt_tm = getattr(self, "mqtt_tab_manager", None)
        if mqtt_tm is not None:
            mqtt_tm.tab_page_switcher.show_mqtt_page(mqtt_tm)
        self.sidebar.set_active_button("mqtt")
        sync = getattr(self, "_sync_window_chrome", None)
        if callable(sync):
            sync()
        self._catch_up_stale_theme_if_needed()

    def _show_perf_workspace(self) -> None:
        workspace = self._ensure_perf_workspace()
        stack = getattr(self, "content_stack", None)
        if stack is not None and workspace is not None:
            stack.setCurrentWidget(workspace)
        if workspace is not None:
            workspace.refresh_install_state()
            if hasattr(workspace, "on_shown"):
                workspace.on_shown()
        self.sidebar.set_active_button("perf")
        sync = getattr(self, "_sync_window_chrome", None)
        if callable(sync):
            sync()
        self._catch_up_stale_theme_if_needed()

    def _ensure_perf_workspace(self):
        """Lazy-create PerfWorkspace on first use."""
        workspace = getattr(self, "perf_workspace", None) or getattr(self, "perf_panel", None)
        if workspace is not None:
            return workspace
        from components.perf.perf_workspace import PerfWorkspace

        stack = getattr(self, "content_stack", None)
        if stack is None:
            return None
        workspace = PerfWorkspace(self)
        self.perf_workspace = workspace
        self.perf_panel = workspace
        placeholder = getattr(self, "_perf_placeholder", None)
        if placeholder is not None:
            idx = stack.indexOf(placeholder)
            stack.removeWidget(placeholder)
            placeholder.deleteLater()
            self._perf_placeholder = None
            if idx >= 0:
                stack.insertWidget(idx, workspace)
            else:
                stack.addWidget(workspace)
        else:
            stack.addWidget(workspace)
        return workspace

    def _show_alm_workspace(self) -> None:
        from components.common.feature_code_store import is_tab_unlocked

        if not is_tab_unlocked("alm"):
            return
        workspace = self._ensure_alm_workspace()
        stack = getattr(self, "content_stack", None)
        if stack is not None and workspace is not None:
            stack.setCurrentWidget(workspace)
        if workspace is not None and hasattr(workspace, "on_shown"):
            workspace.on_shown()
        self.sidebar.set_active_button("alm")
        sync = getattr(self, "_sync_window_chrome", None)
        if callable(sync):
            sync()
        self._catch_up_stale_theme_if_needed()

    def _ensure_alm_workspace(self):
        """Lazy-create AlmWorkspace on first use."""
        workspace = getattr(self, "alm_workspace", None)
        if workspace is not None:
            return workspace
        from components.alm.alm_workspace import AlmWorkspace

        stack = getattr(self, "content_stack", None)
        if stack is None:
            return None
        workspace = AlmWorkspace(self)
        self.alm_workspace = workspace
        if self._tray_manager is not None:
            workspace._tray_manager = self._tray_manager
            online = getattr(workspace, "_alm_online_state", None)
            if isinstance(online, bool):
                self._tray_manager.set_alm_online_status(online)
        placeholder = getattr(self, "_alm_placeholder", None)
        if placeholder is not None:
            idx = stack.indexOf(placeholder)
            stack.removeWidget(placeholder)
            placeholder.deleteLater()
            self._alm_placeholder = None
            if idx >= 0:
                stack.insertWidget(idx, workspace)
            else:
                stack.addWidget(workspace)
        else:
            stack.addWidget(workspace)
        return workspace

    def _ensure_bi_workspace(self):
        """Lazy-create BiWorkspace on first use."""
        workspace = getattr(self, "bi_workspace", None)
        if workspace is not None:
            return workspace
        from components.bi.bi_workspace import BiWorkspace

        stack = getattr(self, "content_stack", None)
        if stack is None:
            return None
        workspace = BiWorkspace(self)
        self.bi_workspace = workspace
        placeholder = getattr(self, "_bi_placeholder", None)
        if placeholder is not None:
            idx = stack.indexOf(placeholder)
            stack.removeWidget(placeholder)
            placeholder.deleteLater()
            self._bi_placeholder = None
            if idx >= 0:
                stack.insertWidget(idx, workspace)
            else:
                stack.addWidget(workspace)
        else:
            stack.addWidget(workspace)
        return workspace

    def _show_bi_workspace(self) -> None:
        from components.common.feature_code_store import is_tab_unlocked

        if not is_tab_unlocked("bi"):
            return
        workspace = self._ensure_bi_workspace()
        stack = getattr(self, "content_stack", None)
        if stack is not None and workspace is not None:
            stack.setCurrentWidget(workspace)
        if workspace is not None and hasattr(workspace, "on_shown"):
            workspace.on_shown()
        self.sidebar.set_active_button("bi")
        sync = getattr(self, "_sync_window_chrome", None)
        if callable(sync):
            sync()
        self._catch_up_stale_theme_if_needed()

    def _show_test_mgmt_workspace(self) -> None:
        from components.common.feature_code_store import is_test_mgmt_enabled

        if not is_test_mgmt_enabled():
            return
        workspace = self._ensure_test_mgmt_workspace()
        stack = getattr(self, "content_stack", None)
        if stack is not None and workspace is not None:
            stack.setCurrentWidget(workspace)
        if workspace is not None and hasattr(workspace, "on_shown"):
            workspace.on_shown()
        self.sidebar.set_active_button("test_mgmt")
        sync = getattr(self, "_sync_window_chrome", None)
        if callable(sync):
            sync()
        self._catch_up_stale_theme_if_needed()

    def _ensure_test_mgmt_workspace(self):
        """Lazy-create TestMgmtWorkspace on first use."""
        from components.common.feature_code_store import is_test_mgmt_enabled

        if not is_test_mgmt_enabled():
            return None
        workspace = getattr(self, "test_mgmt_workspace", None)
        if workspace is not None:
            return workspace
        from components.test_mgmt.test_mgmt_workspace import TestMgmtWorkspace

        stack = getattr(self, "content_stack", None)
        if stack is None:
            return None
        workspace = TestMgmtWorkspace(self)
        workspace.apply_theme()
        self.test_mgmt_workspace = workspace
        placeholder = getattr(self, "_test_mgmt_placeholder", None)
        if placeholder is not None:
            idx = stack.indexOf(placeholder)
            stack.removeWidget(placeholder)
            placeholder.deleteLater()
            self._test_mgmt_placeholder = None
            if idx >= 0:
                stack.insertWidget(idx, workspace)
            else:
                stack.addWidget(workspace)
        else:
            stack.addWidget(workspace)
        return workspace

    def _resolve_mqtt_tab_title(self, fallback: str = '') -> str:
        mqtt_tm = getattr(self, 'mqtt_tab_manager', None)
        if not mqtt_tm or not getattr(mqtt_tm, 'tab_pages', None):
            return fallback
        idx = mqtt_tm.active_tab_index
        if 0 <= idx < len(mqtt_tm.tab_pages):
            page = mqtt_tm.tab_pages[idx]
            if isinstance(page, dict) and page.get('title'):
                return page['title']
        return fallback

    def on_tab_changed(self, tab_title):
        try:
            if not getattr(self, '_is_alive', False):
                return

            sender = self.sender()
            mqtt_tm = getattr(self, 'mqtt_tab_manager', None)
            if mqtt_tm is None:
                return
            if sender is not None and sender != mqtt_tm:
                return

            resolved_title = self._resolve_mqtt_tab_title(tab_title)

            if self.left_container_manager and resolved_title:
                self.left_container_manager.update_files_on_tab_change(
                    resolved_title, page_type='mqtt'
                )

                if 0 <= mqtt_tm.active_tab_index < len(mqtt_tm.tab_pages):
                    current_tab_data = mqtt_tm.tab_pages[mqtt_tm.active_tab_index]
                    if isinstance(current_tab_data, dict) and 'focused_card' in current_tab_data:
                        focused_card = current_tab_data['focused_card']
                        is_showing_list = not current_tab_data.get('is_mqtt_config_showing', True)
                        if is_showing_list and focused_card:
                            lcm = self.left_container_manager
                            if lcm.file_list_manager:
                                lcm.file_list_manager.set_focused_card(focused_card)
                        else:
                            lcm = self.left_container_manager
                            if lcm.file_list_manager:
                                lcm.file_list_manager.clear_focused_card()

            from utils.qt_main_thread import defer_on_main_thread

            def _deferred_tab_side_effects() -> None:
                if self.left_container_manager:
                    publish_control = self.left_container_manager.publish_control
                    if publish_control:
                        publish_control.load_publish_config()
                from utils.log.update.log_update_manager import LogUpdateManager
                from utils.mqtt.mqtt_status_manager import MqttStatusManager

                LogUpdateManager.sync_from_main_window(self)
                MqttStatusManager.sync_from_main_window(self)

            defer_on_main_thread(_deferred_tab_side_effects)

            self._refresh_stale_mqtt_tab_if_needed()
            self._catch_up_stale_theme_if_needed()

        except Exception as e:
            self._logger.error(f'处理页签切换事件失败: {e}')

    def set_tray_manager(self, manager) -> None:
        """安装系统托盘管理器，并同步到 ALM 工作区（在线状态圆点）。"""
        self._tray_manager = manager
        alm = getattr(self, "alm_workspace", None)
        if alm is not None:
            alm._tray_manager = manager

    def showEvent(self, event):
        try:
            super().showEvent(event)
            sidebar = getattr(self, 'sidebar', None)
            if sidebar is not None:
                am = getattr(sidebar, 'animation_manager', None)
                # splash / 启动构建期间不显示菜单按钮
                splash = getattr(self, '_splash', None)
                state = getattr(self, '_startup_state', None)
                early = splash is not None or state in (
                    "splash_visible",
                    "content_building",
                )
                if am is not None and not early:
                    am._position_menu_button()
                elif am is None and getattr(sidebar, 'menu_btn', None) and not early:
                    sidebar.menu_btn.setVisible(True)
                    sidebar.menu_btn.show()
                    sidebar.menu_btn.raise_()
                if not early:
                    for controls in self._iter_window_controls():
                        reveal = getattr(controls, "reveal_panel_button_if_ready", None)
                        if callable(reveal):
                            reveal()

            # shell 模式下内容尚未构造，跳过依赖 tab/sidebar 的延迟刷新
            if not getattr(self, '_content_built', False):
                return
            if getattr(self, '_startup_state', None) not in ("main_ready", "post_startup"):
                return

            # 托盘恢复后：补刷 ALM 在隐藏期间积压的 UI
            alm = getattr(self, "alm_workspace", None)
            if (
                alm is not None
                and getattr(alm, "_alm_tray_poll_ui_dirty", False)
                and hasattr(alm, "_refresh_alm_ui_after_tray_poll")
            ):
                alm._refresh_alm_ui_after_tray_poll()

            # 新增：延迟确保标签页样式正确显示
            # 原因：load_tab_state() 是异步操作，可能在窗口显示后才完成
            # 使用 QTimer.singleShot 等待所有异步加载完成后再强制刷新样式
            from PyQt6.QtCore import QTimer
            QTimer.singleShot(100, self._ensure_tab_styles_applied)
            QTimer.singleShot(100, self._sync_window_chrome)
            QTimer.singleShot(100, self._sync_mqtt_timers)
        except Exception as e:
            self._logger.error(f'处理窗口显示事件失败: {e}')

    def _ensure_tab_styles_applied(self):
        """确保 MQTT 标签页管理器的活动标签页样式正确显示"""
        try:
            if self.mqtt_tab_manager and self.mqtt_tab_manager.tabs:
                self.mqtt_tab_manager.update_tab_style()
        except Exception as e:
            self._logger.debug(f'确保标签页样式失败: {e}')

    def _sync_mqtt_timers(self) -> None:
        try:
            from utils.log.update.log_update_manager import LogUpdateManager

            LogUpdateManager.sync_from_main_window(self)
        except Exception as e:
            self._logger.debug(f"同步 MQTT 日志定时器失败: {e}")
        try:
            from utils.mqtt.mqtt_status_manager import MqttStatusManager

            MqttStatusManager.sync_from_main_window(self)
        except Exception as e:
            self._logger.debug(f"同步 MQTT 状态栏定时器失败: {e}")

    def _sync_window_chrome(self):
        """同步页签栏上的窗口控制按钮与主窗口真实状态。"""
        if not getattr(self, '_is_alive', False):
            return
        for controls in self._iter_window_controls():
            controls.sync_maximize_button()
            sync_sidebar = getattr(controls, "sync_sidebar_button", None)
            if callable(sync_sidebar):
                sync_sidebar()
        # 侧栏收起态：切页后将展开钮抬到最前（挂在主窗口，不依赖 MQTT left_container）
        sidebar = getattr(self, "sidebar", None)
        am = getattr(sidebar, "animation_manager", None) if sidebar is not None else None
        if am is not None and getattr(am, "is_collapsed", False):
            am._position_menu_button()

    def _iter_window_controls(self):
        """MQTT / 页面性能各自一套 WindowControls。"""
        seen = set()
        tab_manager = getattr(self, 'mqtt_tab_manager', None)
        mqtt_controls = getattr(tab_manager, 'window_controls', None) if tab_manager else None
        if mqtt_controls is not None:
            seen.add(id(mqtt_controls))
            yield mqtt_controls
        workspace = getattr(self, "perf_workspace", None) or getattr(self, "perf_panel", None)
        perf_controls = getattr(workspace, "window_controls", None) if workspace else None
        if perf_controls is not None and id(perf_controls) not in seen:
            yield perf_controls

    def _schedule_mqtt_timer_sync(self) -> None:
        """WindowStateChange 时合并 MQTT 定时器同步，避免最大化瞬间阻塞 UI。"""
        timer = getattr(self, '_mqtt_timer_sync_timer', None)
        if timer is None:
            self._sync_mqtt_timers()
            return
        timer.start(getattr(self, '_resize_throttle_ms', 50))

    def _schedule_window_layout_settle(self) -> None:
        """合并 maximize/resize 后的布局收尾（splitter / 侧栏 / 双表）。"""
        timer = getattr(self, "_resize_debounce_timer", None)
        if timer is None:
            self._execute_window_layout_settle()
            return
        timer.start(getattr(self, "_resize_throttle_ms", 88))

    def changeEvent(self, event):
        super().changeEvent(event)
        if event.type() == QEvent.Type.WindowStateChange:
            self._schedule_window_layout_settle()
            self._schedule_mqtt_timer_sync()

    def hideEvent(self, event):
        super().hideEvent(event)
        self._sync_mqtt_timers()
        # 缩到托盘：切换 ALM 后台轮询模式
        if getattr(self, "_tray_manager", None) is not None and not self.isVisible():
            alm = getattr(self, "alm_workspace", None)
            scheduler = getattr(alm, "_alm_background_scheduler", None) if alm is not None else None
            if scheduler is not None:
                try:
                    scheduler.on_tray_hidden()
                except Exception:
                    pass
                try:
                    scheduler._poke_gui_loop()
                except Exception:
                    pass
                try:
                    scheduler.request_poll_if_overdue("tray-hide")
                except Exception:
                    pass

    def resizeEvent(self, event):
        super().resizeEvent(event)
        splash = getattr(self, '_splash', None)
        if splash is not None:
            try:
                splash.setGeometry(self.rect())
                splash.raise_()
            except Exception:
                pass
        onboarding = getattr(self, '_onboarding', None)
        if onboarding is not None:
            try:
                onboarding.setGeometry(self.rect())
                onboarding.raise_()
            except Exception:
                pass
        # 热路径仅折叠态侧栏按钮；展开态在 settle 中 reposition
        sidebar = getattr(self, 'sidebar', None)
        am = getattr(sidebar, 'animation_manager', None) if sidebar is not None else None
        if am is not None and am.is_collapsed:
            am._position_menu_button()
        self._schedule_window_layout_settle()

    def _execute_resize(self):
        """兼容旧名：实际走窗口布局 settle。"""
        self._execute_window_layout_settle()

    def _execute_window_layout_settle(self):
        """状态稳定后：splitter + 侧栏按钮 + 可见双表几何/操作列。"""
        splitter = getattr(self, 'main_splitter', None)
        if splitter is not None:
            rpc = getattr(self, "right_panel_collapse_manager", None)
            if rpc is not None and rpc.is_collapsed:
                rpc.enforce_collapsed_sizes()
            else:
                right_width = max(100, self.width() - self.left_container_fixed_width - 40)
                splitter.setSizes([self.left_container_fixed_width, right_width])

        sidebar = getattr(self, "sidebar", None)
        am = getattr(sidebar, "animation_manager", None) if sidebar is not None else None
        if am is not None:
            try:
                am._position_menu_button()
            except Exception:
                pass

        self._settle_visible_action_columns()
        icon = getattr(self, "ai_floating_icon", None)
        if icon is not None:
            try:
                if not icon.is_desktop_floating():
                    icon.clamp_in_parent()
                icon.raise_()
            except RuntimeError:
                pass
        if hasattr(self, "_relayout_xiaotai_popups"):
            self._relayout_xiaotai_popups()

    def _settle_visible_action_columns(self) -> None:
        """最大化/还原后重建视口内操作列并同步双表几何。"""
        try:
            from components.table.fixed_action_column_container import (
                FixedActionColumnContainer,
            )
        except Exception:
            return
        try:
            containers = self.findChildren(FixedActionColumnContainer)
        except RuntimeError:
            return
        for container in containers:
            try:
                if not container.isVisible():
                    continue
                schedule = getattr(container, "schedule_resync", None)
                if callable(schedule):
                    schedule(rebuild_actions=True)
                else:
                    container.resync_geometry(rebuild_actions=True)
            except RuntimeError:
                continue

    def on_splitter_moved(self, pos, index):
        if not self.main_splitter:
            return

        try:
            rpc = getattr(self, "right_panel_collapse_manager", None)
            if rpc is not None and rpc.is_collapsed:
                rpc.enforce_collapsed_sizes()
                return

            sizes = self.main_splitter.sizes()
            if len(sizes) < 2:
                return

            left_width = sizes[0]

            if left_width < self.left_container_min_width:
                left_width = self.left_container_min_width
                right_width = max(100, self.width() - left_width - 40)
                self.main_splitter.setSizes([left_width, right_width])
                self.left_container_fixed_width = left_width
            elif left_width > self.left_container_fixed_width + 50:
                self.left_container_fixed_width = left_width

        except Exception as e:
            self._logger.error(f'处理splitter移动事件失败: {e}')

    def _cleanup_manager(self, attr: str, label: str) -> None:
        mgr = getattr(self, attr, None)
        if mgr is None:
            return
        try:
            mgr.cleanup()
        except Exception as e:
            self._logger.error(f"清理{label}失败: {e}")
        finally:
            setattr(self, attr, None)

    def closeEvent(self, event):
        try:
            tray = getattr(self, "_tray_manager", None)
            if tray is not None and tray.handle_close_event(event):
                if hasattr(self, "_on_hidden_to_tray"):
                    self._on_hidden_to_tray()
                return

            # 托盘「退出」或 close_to_tray=False 可能已在 handle_close_event 里 cleanup
            if not getattr(self, "_is_alive", False) or getattr(
                self, "_runtime_resources_shutdown", False
            ):
                event.accept()
                return

            mqtt_tm = getattr(self, 'mqtt_tab_manager', None)
            if mqtt_tm:
                mqtt_tm.save_tab_state()
            alm = getattr(self, "alm_workspace", None)
            if alm is not None and hasattr(alm, "_persist_alm_filter_state"):
                try:
                    alm._persist_alm_filter_state(immediate=True)
                except Exception:
                    pass
            self.cleanup()
            super().closeEvent(event)
            QApplication.instance().quit()
        except Exception as e:
            self._logger.error(f'处理窗口关闭事件失败: {e}')
            super().closeEvent(event)
            try:
                QApplication.instance().quit()
            except Exception:
                pass

    def cleanup(self):
        # 先设置生命周期标志（修复：阻止后续延迟回调执行）
        self._is_alive = False
        self._runtime_resources_shutdown = True

        tray = getattr(self, "_tray_manager", None)
        if tray is not None:
            try:
                icon = getattr(tray, "_tray", None)
                if icon is not None:
                    icon.hide()
            except Exception:
                pass

        if hasattr(self, "_shutdown_ai_runtime_resources"):
            try:
                self._shutdown_ai_runtime_resources()
            except Exception as e:
                self._logger.error(f"清理小泰 AI 失败: {e}")

        rpc = getattr(self, "right_panel_collapse_manager", None)
        if rpc is not None:
            try:
                rpc.ensure_expanded()
            except Exception:
                pass
            self.right_panel_collapse_manager = None

        # 销毁启动遮罩（若仍存在）
        splash = getattr(self, '_splash', None)
        if splash is not None:
            self._splash = None
            try:
                splash.deleteLater()
            except Exception:
                pass

        onboarding = getattr(self, '_onboarding', None)
        if onboarding is not None:
            self._onboarding = None
            try:
                onboarding.deleteLater()
            except Exception:
                pass

        try:
            app = QApplication.instance()
            if app is not None:
                app.removeEventFilter(self)
        except Exception:
            pass

        try:
            mqtt_tm = getattr(self, 'mqtt_tab_manager', None)
            if mqtt_tm:
                try:
                    mqtt_tm.tab_changed.disconnect(self.on_tab_changed)
                except TypeError:
                    pass

            perf_workspace = getattr(self, "perf_workspace", None) or getattr(
                self, "perf_panel", None
            )
            if perf_workspace is not None:
                try:
                    perf_workspace.cleanup()
                except Exception as e:
                    self._logger.error(f"清理性能工作区失败: {e}")
                self.perf_workspace = None
                self.perf_panel = None

            # BI first so its loaders disconnect before shared scheduler cancel.
            bi_workspace = getattr(self, "bi_workspace", None)
            if bi_workspace is not None:
                try:
                    bi_workspace.cleanup()
                except Exception as e:
                    self._logger.error(f"清理 BI 工作区失败: {e}")
                self.bi_workspace = None

            test_mgmt_workspace = getattr(self, "test_mgmt_workspace", None)
            if test_mgmt_workspace is not None:
                try:
                    test_mgmt_workspace.cleanup()
                except Exception as e:
                    self._logger.error(f"清理测试管理工作区失败: {e}")
                self.test_mgmt_workspace = None

            alm_workspace = getattr(self, "alm_workspace", None)
            if alm_workspace is not None:
                try:
                    alm_workspace.cleanup()
                except Exception as e:
                    self._logger.error(f"清理 ALM 工作区失败: {e}")
                self.alm_workspace = None

            scheduler = getattr(self, "_alm_task_scheduler", None)
            if scheduler is not None:
                try:
                    scheduler.cancel_tasks()
                    scheduler.shutdown(wait_ms=1500)
                except Exception as e:
                    self._logger.error(f"清理 ALM 任务调度器失败: {e}")
                self._alm_task_scheduler = None
            try:
                from components.alm.http.alm_task_scheduler import shutdown_fallback_scheduler

                shutdown_fallback_scheduler(wait_ms=1500)
            except Exception as e:
                self._logger.error(f"清理 fallback 任务调度器失败: {e}")

            self._cleanup_manager("sidebar", "Sidebar")

            for attr, label in (
                ("left_container_manager", "MQTT左侧容器管理器"),
                ("mqtt_status_manager", "MQTT状态管理器"),
                ("tooltip", "Tooltip"),
                ("mqtt_tab_manager", "MqttTabManager"),
            ):
                self._cleanup_manager(attr, label)

            self.init_manager = None
            self.right_container = None
            self.main_splitter = None
            self.content_stack = None

            super().cleanup()

        except Exception as e:
            self._logger.error(f"清理主窗口资源失败: {e}", exc_info=True)
