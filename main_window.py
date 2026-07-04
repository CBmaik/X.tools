from typing import Optional

from PyQt6.QtCore import Qt, QTimer, QUrl, QEvent
from PyQt6.QtGui import QDesktopServices, QIcon
from PyQt6.QtWidgets import (
    QWidget, QVBoxLayout, QHBoxLayout, QSplitter, QApplication
)
from window_base import WindowBase, WindowState

class MainWindow(WindowBase):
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

        # App Shell 模式相关状态
        self._shell_mode = shell_mode
        self._splash = None
        self._content_built = False

        if app_icon is not None and not app_icon.isNull():
            self.setWindowIcon(app_icon)
        else:
            try:
                icon_path = global_path_manager.get_resource_path("creatives/X.tools.png")
                self.setWindowIcon(QIcon(icon_path))
            except Exception as e:
                self._logger.error(f"Failed to set window icon: {e}")

        self.left_container_fixed_width = 360
        self.left_container_min_width = 360

        # resizeEvent / WindowStateChange 防抖（合并连续 layout，避免最大化时重复重算）
        from utils.runtime_tuning import main_window_resize_throttle_ms

        self._resize_throttle_ms = main_window_resize_throttle_ms()
        self._resize_debounce_timer = QTimer(self)
        self._resize_debounce_timer.setSingleShot(True)
        self._resize_debounce_timer.timeout.connect(self._execute_resize)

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
            # 仅显示外壳 + 启动遮罩；重组件由 build_content() 异步构造
            self._install_splash()
        else:
            # 回退路径：保持原同步初始化行为
            self.build_content()

    _MOUSE_FILTER_EVENTS = frozenset({
        QEvent.Type.MouseButtonPress,
        QEvent.Type.MouseMove,
        QEvent.Type.MouseButtonDblClick,
    })

    def eventFilter(self, watched, event):
        """在子控件铺满时仍能命中主窗口边缘缩放，并在客户区内同步边缘悬停光标。"""
        if not getattr(self, '_is_alive', False):
            return False

        if event.type() not in self._MOUSE_FILTER_EVENTS:
            return False

        if not isinstance(watched, QWidget):
            return False
        if watched is not self and not self.isAncestorOf(watched):
            return False

        et = event.type()
        if et == QEvent.Type.MouseButtonPress:
            if (self.window_state == WindowState.NORMAL and
                    event.button() == Qt.MouseButton.LeftButton and
                    self.try_start_resize_at_global_point(event.globalPosition().toPoint())):
                return True
            return False

        if et == QEvent.Type.MouseMove:
            if (self.window_state == WindowState.NORMAL and
                    event.buttons() == Qt.MouseButton.NoButton):
                self.sync_resize_hover_from_global_point(event.globalPosition().toPoint())
            return False

        if et == QEvent.Type.MouseButtonDblClick:
            if (event.button() == Qt.MouseButton.LeftButton and
                    self._is_title_bar_double_click(watched, event)):
                self.toggle_chrome_maximize()
                return True

        return False

    def _is_title_bar_double_click(self, watched: QWidget, event) -> bool:
        """页签栏空白区域双击切换最大化（排除页签、加号钮、窗口控制钮）。"""
        if self._fixed_resize_blocked():
            return False

        global_pos = event.globalPosition().toPoint()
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
        """Shell 模式下安装启动遮罩。"""
        if not getattr(self, '_is_alive', False):
            return
        try:
            from utils.splash_overlay import SplashOverlay

            # 遮罩配色尽量跟随当前主题偏好，失败则默认深色
            dark = True
            try:
                from utils.theme_palette import is_app_dark

                dark = is_app_dark()
            except Exception:
                dark = True
            self._splash = SplashOverlay(self, dark=dark)
        except Exception as e:
            self._logger.error(f"安装启动遮罩失败: {e}", exc_info=True)
            self._splash = None

    def _dismiss_splash(self) -> None:
        """淡出并销毁启动遮罩。"""
        splash = getattr(self, '_splash', None)
        if splash is None:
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

    def build_content(self):
        """构造核心组件（Sidebar / Tooltip / MqttTabManager / 左侧容器 / 布局 / 主题）。

        shell_mode=True 时由 main.py 在异步初始化完成后调用；
        shell_mode=False 时由 __init__ 同步调用（回退路径）。
        """
        if not getattr(self, '_is_alive', False):
            return
        if getattr(self, '_content_built', False):
            return
        self._content_built = True

        try:
            from sidebar import Sidebar
            from utils.mqtt_tab_manager import MqttTabManager
            from utils.left_container.container_manager import LeftContainerManager

            self.sidebar = Sidebar(self)
            self.sidebar.setStyleSheet(self._style_manager.get_style('window', 'sidebar'))

            from tooltip import Tooltip
            self.tooltip = Tooltip(self)

            self.right_container = QWidget(self)
            self.right_container.setObjectName("right_container")
            self.right_container.setStyleSheet(self._style_manager.get_style('window', 'right_container'))

            right_layout = QVBoxLayout(self.right_container)
            right_layout.setSpacing(0)
            right_layout.setContentsMargins(0, 0, 0, 0)

            self.mqtt_tab_manager = MqttTabManager(self.right_container, tooltip=self.tooltip, main_window=self)

            self.left_container_manager = LeftContainerManager(self, self.tooltip, self.mqtt_tab_manager)

            right_layout.addWidget(self.mqtt_tab_manager)

            self.setup_layout()

            from utils.app_theme_manager import global_app_theme_manager
            from utils.theme_applier import apply_app_theme

            global_app_theme_manager.effective_theme_changed.connect(
                self._on_effective_theme_changed
            )
            apply_app_theme(self)

            # shell 模式下 showEvent 早于 build_content，mark_window_shown 被跳过；
            # 内容就位后补触发首屏设备列表加载（等价于原非 shell 流程里 showEvent 做的事）。
            lcm = getattr(self, 'left_container_manager', None)
            if lcm is not None and not getattr(lcm, '_window_shown', False):
                lcm.mark_window_shown()

            # 内容就位后淡出启动遮罩
            self._dismiss_splash()

            # shell 模式下 showEvent 已跳过这些延迟同步，内容就位后补跑一次
            QTimer.singleShot(100, self._ensure_tab_styles_applied)
            QTimer.singleShot(100, self._sync_window_chrome)
            QTimer.singleShot(100, self._sync_mqtt_timers)

            # 非关键组件继续延迟初始化
            QTimer.singleShot(100, self.init_non_critical_components)
        except Exception as e:
            self._logger.error(f"初始化核心组件失败: {e}", exc_info=True)
            # 出错也要消除遮罩，避免卡在加载态
            self._dismiss_splash()

    def init_non_critical_components(self):
        # 添加生命周期检查（修复：防止窗口关闭后回调访问已销毁对象）
        if not getattr(self, '_is_alive', False):
            return

        try:
            from utils.mqtt.mqtt_status_manager import MqttStatusManager
            self.mqtt_status_manager = MqttStatusManager(self, self.mqtt_tab_manager, self.left_container_manager)
            self.mqtt_status_manager.sync_from_main_window(self)

            from utils.observability import install_main_thread_watchdog, register_main_window

            register_main_window(self)
            install_main_thread_watchdog(QApplication.instance())

            try:
                from utils.xiaotai.bootstrap import (
                    install_xiaotai_floating_icon,
                    install_xiaotai_ui_controller,
                )
                self.xiaotai_floating_icon = install_xiaotai_floating_icon(self, show_default=False)
                self._xiaotai_chat = install_xiaotai_ui_controller(self, self.xiaotai_floating_icon)
                self.xiaotai_floating_icon.clicked.connect(self._xiaotai_chat.toggle)
                self._logger.info("[XiaotaiAI] 小泰AI完整功能初始化成功")
            except Exception as xiaotai_exc:
                self._logger.error(f"初始化小泰AI失败: {xiaotai_exc}", exc_info=True)
        except Exception as e:
            self._logger.error(f"初始化非关键组件失败: {e}", exc_info=True)

    def _on_effective_theme_changed(self, _theme: str) -> None:
        """主题切换：仅刷新活动页签工作区，其余页签在切换时补刷。"""
        # #region agent log
        try:
            import json, time
            with open("debug-b36b03.log", "a", encoding="utf-8") as _f:
                _f.write(json.dumps({"sessionId": "b36b03", "timestamp": int(time.time() * 1000), "location": "main_window.py:_on_effective_theme_changed", "message": "theme_changed_handler", "data": {"theme": _theme}, "hypothesisId": "A", "runId": "post-fix"}) + "\n")
        except Exception:
            pass
        # #endregion
        if not getattr(self, "_is_alive", False):
            return

        mqtt_tm = getattr(self, "mqtt_tab_manager", None)
        if mqtt_tm is not None:
            active = getattr(mqtt_tm, "active_tab_index", 0)
            n = len(getattr(mqtt_tm, "tab_pages", []) or [])
            self._stale_mqtt_tab_indices = {i for i in range(n) if i != active}

        from utils.theme_applier import apply_app_theme

        apply_app_theme(self, scope="auto")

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
            main_layout.setContentsMargins(0, 0, 0, 0)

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

            main_layout.addWidget(main_splitter)

            # 分割线 handle 延迟高亮：使用可复用过滤器
            from utils.splitter_hover_filter import SplitterHandleHoverFilter
            self._main_splitter_hover_filter = SplitterHandleHoverFilter(main_splitter, vertical=False)

            self.sidebar.set_mqtt_icon_clicked_callback(
                lambda: self.mqtt_tab_manager.tab_page_switcher.show_mqtt_page(
                    self.mqtt_tab_manager
                )
            )
            self.sidebar.set_active_button('mqtt')
            self.sidebar.download_icon.clicked.connect(
                lambda: QDesktopServices.openUrl(
                    QUrl("https://applink.feishu.cn/client/chat/chatter/add_by_link?link_token=1e5sb146-278d-48f2-9bcf-17bf793aafdf")
                )
            )

            self.mqtt_tab_manager.tab_changed.connect(self.on_tab_changed)

        except Exception as e:
            self._logger.error(f'设置窗口布局失败: {e}')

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

        except Exception as e:
            self._logger.error(f'处理页签切换事件失败: {e}')

    def showEvent(self, event):
        try:
            super().showEvent(event)
            left_mgr = getattr(self, 'left_container_manager', None)
            if left_mgr is not None:
                left_mgr.mark_window_shown()
            sidebar = getattr(self, 'sidebar', None)
            if sidebar is not None and getattr(sidebar, 'menu_btn', None):
                sidebar.menu_btn.setVisible(True)
                sidebar.menu_btn.show()
                sidebar.menu_btn.raise_()

            # shell 模式下内容尚未构造，跳过依赖 tab/sidebar 的延迟刷新
            if not getattr(self, '_content_built', False):
                return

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
        tab_manager = getattr(self, 'mqtt_tab_manager', None)
        controls = getattr(tab_manager, 'window_controls', None) if tab_manager else None
        if controls is not None:
            controls.sync_maximize_button()

    def _schedule_mqtt_timer_sync(self) -> None:
        """WindowStateChange 时合并 MQTT 定时器同步，避免最大化瞬间阻塞 UI。"""
        timer = getattr(self, '_mqtt_timer_sync_timer', None)
        if timer is None:
            self._sync_mqtt_timers()
            return
        timer.start(getattr(self, '_resize_throttle_ms', 50))

    def changeEvent(self, event):
        super().changeEvent(event)
        if event.type() == QEvent.Type.WindowStateChange:
            if getattr(self, 'main_splitter', None):
                self._resize_debounce_timer.start(self._resize_throttle_ms)
            self._schedule_mqtt_timer_sync()

    def hideEvent(self, event):
        super().hideEvent(event)
        self._sync_mqtt_timers()

    def resizeEvent(self, event):
        super().resizeEvent(event)
        if getattr(self, 'main_splitter', None):
            self._resize_debounce_timer.start(self._resize_throttle_ms)

    def _execute_resize(self):
        """实际执行 Splitter 尺寸调整"""
        splitter = getattr(self, 'main_splitter', None)
        if not splitter:
            return
        right_width = max(100, self.width() - self.left_container_fixed_width - 40)
        splitter.setSizes([self.left_container_fixed_width, right_width])

    def on_splitter_moved(self, pos, index):
        if not self.main_splitter:
            return

        try:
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
            mqtt_tm = getattr(self, 'mqtt_tab_manager', None)
            if mqtt_tm:
                mqtt_tm.save_tab_state()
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

        # 销毁启动遮罩（若仍存在）
        splash = getattr(self, '_splash', None)
        if splash is not None:
            self._splash = None
            try:
                splash.deleteLater()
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

            super().cleanup()

        except Exception as e:
            self._logger.error(f"清理主窗口资源失败: {e}", exc_info=True)
