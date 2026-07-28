"""右侧整体容器（right_container）收起/展开：单一真相源 + 窗控闭环。"""

from __future__ import annotations

from typing import TYPE_CHECKING

from PyQt6.QtCore import QSize, Qt, QTimer
from PyQt6.QtWidgets import QWidget

if TYPE_CHECKING:
    from PyQt6.QtWidgets import QSplitter


class RightPanelCollapseManager:
    """收起 right_container，并将窗控条组装到左侧顶栏右上角。

    收起态宽度原则：只保留「侧栏 + 左侧容器」当前宽度，不把左栏拉满整窗。
    """

    def __init__(self, main_window) -> None:
        self.main_window = main_window
        self._is_collapsed = False
        self._saved_splitter_sizes: list[int] | None = None
        self._saved_right_max_width: int | None = None
        self._saved_left_max_width: int | None = None
        self._saved_left_width: int | None = None
        self._saved_handle_width: int | None = None
        self._saved_window_size: QSize | None = None
        self._saved_was_maximized = False
        self._saved_stretch: tuple[int, int] | None = None

    @property
    def is_collapsed(self) -> bool:
        return self._is_collapsed

    def toggle(self) -> None:
        if self._is_collapsed:
            self.expand()
        else:
            self.collapse()

    def collapse(self) -> None:
        if self._is_collapsed:
            return
        mw = self.main_window
        splitter = getattr(mw, "main_splitter", None)
        right = getattr(mw, "right_container", None)
        left = self._left_widget()
        if splitter is None or right is None:
            return

        sizes = list(splitter.sizes())
        if len(sizes) >= 2:
            self._saved_splitter_sizes = sizes
        left_w = sizes[0] if sizes else int(getattr(mw, "left_container_fixed_width", 360))
        min_left = int(getattr(mw, "left_container_min_width", 360))
        left_w = max(left_w, min_left)
        self._saved_left_width = left_w
        self._saved_right_max_width = right.maximumWidth()
        self._saved_handle_width = splitter.handleWidth()
        self._saved_window_size = mw.size()
        self._saved_was_maximized = bool(mw.isMaximized() or mw.isFullScreen())
        # QSplitter 无 stretchFactor getter；展开态默认左不伸、右伸
        self._saved_stretch = (0, 1)

        if left is not None:
            self._saved_left_max_width = left.maximumWidth()
            # 锁定左栏为当前宽度，避免 splitter 把左栏拉满
            left.setMaximumWidth(left_w)

        right.setMaximumWidth(0)
        right.hide()
        splitter.setStretchFactor(0, 0)
        splitter.setStretchFactor(1, 0)
        splitter.setSizes([left_w, 0])
        self._set_splitter_interactive(splitter, False)

        self._is_collapsed = True
        self._apply_collapsed_window_width(left_w)
        self._apply_collapsed_chrome()
        self._set_collapsed_tab_pill_visible(True)
        self._set_collapsed_online_publish(True)
        self._sync_chrome_button()

    def expand(self) -> None:
        if not self._is_collapsed:
            return
        mw = self.main_window
        splitter = getattr(mw, "main_splitter", None)
        right = getattr(mw, "right_container", None)
        left = self._left_widget()

        self._restore_expanded_chrome()

        if left is not None:
            max_w = self._saved_left_max_width
            if max_w is None or max_w <= 0:
                max_w = 16777215
            left.setMaximumWidth(max_w)

        if right is not None:
            max_w = self._saved_right_max_width
            if max_w is None or max_w <= 0:
                max_w = 16777215
            right.setMaximumWidth(max_w)
            right.show()

        if splitter is not None:
            self._set_splitter_interactive(splitter, True)
            if self._saved_handle_width is not None:
                splitter.setHandleWidth(self._saved_handle_width)
            if self._saved_stretch is not None:
                splitter.setStretchFactor(0, self._saved_stretch[0])
                splitter.setStretchFactor(1, self._saved_stretch[1])
            else:
                splitter.setStretchFactor(0, 0)
                splitter.setStretchFactor(1, 1)

        self._restore_expanded_window_size()

        if splitter is not None:
            sizes = self._saved_splitter_sizes
            if sizes and len(sizes) >= 2:
                splitter.setSizes(sizes)
            else:
                left_w = getattr(mw, "left_container_fixed_width", 360)
                right_w = max(100, mw.width() - left_w - 40)
                splitter.setSizes([left_w, right_w])

        self._is_collapsed = False
        self._saved_splitter_sizes = None
        self._saved_right_max_width = None
        self._saved_left_max_width = None
        self._saved_left_width = None
        self._saved_handle_width = None
        self._saved_window_size = None
        self._saved_was_maximized = False
        self._saved_stretch = None
        self._set_collapsed_tab_pill_visible(False)
        # 发布时间同步常开：展开时不再关闭
        self._sync_chrome_button()
        sync = getattr(mw, "_sync_window_chrome", None)
        if callable(sync):
            sync()

    def _set_collapsed_tab_pill_visible(self, visible: bool) -> None:
        lcm = self._left_container_manager()
        setter = getattr(lcm, "set_collapsed_tab_pill_visible", None)
        if callable(setter):
            setter(visible)

    def _set_collapsed_online_publish(self, enabled: bool = True) -> None:
        """确保卡片发布时间同步开启（展开/收起均展示）。"""
        lcm = self._left_container_manager()
        card_list = getattr(lcm, "file_card_list", None) if lcm is not None else None
        setter = getattr(card_list, "set_collapsed_online_publish", None)
        if callable(setter):
            setter(True)

    def ensure_expanded(self) -> None:
        """启动兜底 / 销毁前还原，避免父子错乱。"""
        if self._is_collapsed:
            self.expand()

    def refresh_collapsed_chrome(self) -> None:
        """MQTT 顶栏按钮晚于布局创建时，若已收起则补齐 chrome。"""
        if self._is_collapsed:
            self._apply_collapsed_chrome()
            self._sync_chrome_button()

    def enforce_collapsed_sizes(self) -> None:
        """resize / splitterMoved 守卫：收起态仅保持左侧容器宽度。"""
        if not self._is_collapsed:
            return
        self.sync_shell_width_for_sidebar_change()

    def sync_shell_width_for_sidebar_change(self) -> None:
        """右侧已收起时：侧栏展开/收起 → 扩展/收缩窗口，左容器宽度不变。

        窗口客户区宽度 = 当前侧栏宽度 + 锁定的左侧容器宽度。
        """
        if not self._is_collapsed:
            return
        mw = self.main_window
        splitter = getattr(mw, "main_splitter", None)
        left_w = self._saved_left_width or int(
            getattr(mw, "left_container_fixed_width", 360)
        )
        left = self._left_widget()
        if left is not None and left.maximumWidth() != left_w:
            left.setMaximumWidth(left_w)
        if splitter is not None:
            splitter.setSizes([left_w, 0])
        self._apply_collapsed_window_width(left_w)

    def _sidebar_width(self) -> int:
        mw = self.main_window
        getter = getattr(mw, "sidebar_width", None)
        if callable(getter):
            try:
                return max(0, int(getter()))
            except Exception:
                pass
        sidebar = getattr(mw, "sidebar", None)
        if sidebar is not None:
            return max(0, int(sidebar.width()))
        return 70

    def _chrome_shadow_pad(self) -> int:
        mw = self.main_window
        getter = getattr(mw, "_chrome_shadow_pad", None) if mw is not None else None
        if callable(getter):
            try:
                return max(0, int(getter()))
            except Exception:
                pass
        return 0

    def _collapsed_window_width(self, left_w: int) -> int:
        """收起态窗口宽度 = 侧栏 + 左侧容器 + 左右阴影 pad（避免顶栏关闭钮被裁切）。"""
        pad = self._chrome_shadow_pad()
        return max(1, self._sidebar_width() + max(1, left_w) + 2 * pad)

    def _apply_collapsed_window_width(self, left_w: int) -> None:
        mw = self.main_window
        if mw.isFullScreen() or mw.isMaximized():
            # 最大化/全屏下无法可靠收窄；仅锁定左栏宽度
            return
        target = self._collapsed_window_width(left_w)
        if abs(mw.width() - target) > 1:
            mw.resize(target, mw.height())

    def _restore_expanded_window_size(self) -> None:
        mw = self.main_window
        if self._saved_was_maximized:
            enter = getattr(mw, "enter_chrome_maximized", None)
            if callable(enter):
                enter()
            elif not mw.isMaximized() and not mw.isFullScreen():
                mw.showMaximized()
            settle = getattr(mw, "_schedule_window_layout_settle", None)
            if callable(settle):
                settle()
            return
        size = self._saved_window_size
        if size is not None and size.isValid():
            mw.resize(size)
            settle = getattr(mw, "_schedule_window_layout_settle", None)
            if callable(settle):
                settle()

    def _left_widget(self) -> QWidget | None:
        lcm = self._left_container_manager()
        if lcm is None:
            return None
        getter = getattr(lcm, "get_left_container", None)
        if callable(getter):
            return getter()
        return getattr(lcm, "left_container", None)

    def _set_splitter_interactive(self, splitter: QSplitter, enabled: bool) -> None:
        try:
            handle = splitter.handle(1)
        except Exception:
            handle = None
        if handle is not None:
            handle.setEnabled(enabled)
        if not enabled:
            splitter.setHandleWidth(0)
        elif self._saved_handle_width is not None:
            splitter.setHandleWidth(self._saved_handle_width)

    def _window_controls(self):
        mw = self.main_window
        stack = getattr(mw, "content_stack", None)
        if stack is not None and int(stack.currentIndex()) == 1:
            workspace = getattr(mw, "perf_workspace", None) or getattr(mw, "perf_panel", None)
            controls = getattr(workspace, "window_controls", None) if workspace is not None else None
            if controls is not None:
                return controls
        tm = getattr(mw, "mqtt_tab_manager", None)
        return getattr(tm, "window_controls", None) if tm is not None else None

    def _left_container_manager(self):
        return getattr(self.main_window, "left_container_manager", None)

    def _mqtt_status_manager(self):
        return getattr(self.main_window, "mqtt_status_manager", None)

    def _sync_chrome_button(self) -> None:
        controls = self._window_controls()
        sync = getattr(controls, "sync_sidebar_button", None) if controls else None
        if callable(sync):
            sync()

    @staticmethod
    def _layout_of(widget: QWidget | None):
        if widget is None:
            return None
        return widget.layout()

    @staticmethod
    def _take_widget(layout, widget: QWidget | None) -> None:
        if layout is None or widget is None:
            return
        idx = layout.indexOf(widget)
        if idx >= 0:
            layout.takeAt(idx)

    def _apply_collapsed_chrome(self) -> None:
        lcm = self._left_container_manager()
        controls = self._window_controls()
        msm = self._mqtt_status_manager()
        if lcm is None or controls is None:
            return

        host = getattr(lcm, "collapsed_chrome_host", None)
        host_layout = self._layout_of(host)
        if host is None or host_layout is None:
            return

        # 清空 host，避免重复插入
        while host_layout.count():
            item = host_layout.takeAt(0)
            w = item.widget()
            if w is not None:
                w.setParent(host)

        actions_host = getattr(lcm, "settings_actions_host", None)

        mqtt_btn = getattr(msm, "mqtt_status_btn", None) if msm is not None else None
        if mqtt_btn is not None:
            lcm.detach_settings_button(mqtt_btn)
            host_layout.addWidget(mqtt_btn, 0, Qt.AlignmentFlag.AlignVCenter)
            mqtt_btn.show()

        for attr in ("gateway_icon", "subscribe_icon", "settings_btn"):
            btn = getattr(msm, attr, None) if msm is not None else None
            if btn is not None:
                btn.hide()
        if actions_host is not None:
            actions_host.hide()

        controls_layout = self._layout_of(controls)
        for btn in (controls.sidebar_btn, controls.minimize_btn, controls.close_btn):
            self._take_widget(controls_layout, btn)
            host_layout.addWidget(btn, 0, Qt.AlignmentFlag.AlignVCenter)
            if btn is controls.sidebar_btn:
                reveal = getattr(controls, "reveal_panel_button_if_ready", None)
                if callable(reveal):
                    reveal()
                else:
                    btn.show()
            else:
                btn.show()

        controls.maximize_btn.hide()
        controls.hide()
        host.show()
        host.raise_()
        # chrome 入列后按可用宽度重算页签胶囊，避免重叠
        refresh = getattr(lcm, "refresh_current_tab_pill", None)
        if callable(refresh):
            QTimer.singleShot(0, refresh)

    def _restore_expanded_chrome(self) -> None:
        lcm = self._left_container_manager()
        controls = self._window_controls()
        msm = self._mqtt_status_manager()
        if lcm is None or controls is None:
            return

        host = getattr(lcm, "collapsed_chrome_host", None)
        host_layout = self._layout_of(host)
        controls_layout = self._layout_of(controls)
        if host_layout is not None:
            for btn in (controls.sidebar_btn, controls.minimize_btn, controls.close_btn):
                self._take_widget(host_layout, btn)

        if controls_layout is not None:
            # 还原顺序：panel → gap → min → max → close
            for btn in (
                controls.sidebar_btn,
                controls.minimize_btn,
                controls.maximize_btn,
                controls.close_btn,
            ):
                self._take_widget(controls_layout, btn)
            while controls_layout.count():
                controls_layout.takeAt(0)
            controls_layout.addWidget(
                controls.sidebar_btn, 0, Qt.AlignmentFlag.AlignVCenter
            )
            gap = int(getattr(controls, "PANEL_CHROME_GAP", 8) or 0)
            if gap > 0:
                controls_layout.addSpacing(gap)
            controls_layout.addWidget(
                controls.minimize_btn, 0, Qt.AlignmentFlag.AlignVCenter
            )
            controls_layout.addWidget(
                controls.maximize_btn, 0, Qt.AlignmentFlag.AlignVCenter
            )
            controls_layout.addWidget(
                controls.close_btn, 0, Qt.AlignmentFlag.AlignVCenter
            )

        controls.maximize_btn.show()
        # 启动页未结束前不强制显示面板钮
        reveal = getattr(controls, "reveal_panel_button_if_ready", None)
        if callable(reveal):
            reveal()
        else:
            controls.sidebar_btn.show()
        controls.minimize_btn.show()
        controls.close_btn.show()
        controls.show()

        mqtt_btn = getattr(msm, "mqtt_status_btn", None) if msm is not None else None
        if mqtt_btn is not None and host_layout is not None:
            self._take_widget(host_layout, mqtt_btn)
            lcm.attach_settings_button_before(
                mqtt_btn, getattr(msm, "settings_btn", None)
            )
            mqtt_btn.show()

        for attr in ("gateway_icon", "subscribe_icon", "settings_btn"):
            btn = getattr(msm, attr, None) if msm is not None else None
            if btn is not None:
                btn.show()

        actions_host = getattr(lcm, "settings_actions_host", None)
        if actions_host is not None:
            actions_host.show()
        if host is not None:
            host.hide()
