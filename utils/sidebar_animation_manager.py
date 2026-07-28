class SidebarAnimationManager:
    """侧边栏展开/收起：收起后宽度为 0，切换按钮挂到主窗口内容区左上角（各页通用）。"""

    MENU_BTN_SIZE = 24
    EXPANDED_WIDTH = 70
    COLLAPSED_WIDTH = 0
    # 收起态：与顶栏行高对齐的左上角偏移（相对主窗口 chrome pad）
    # 与 layout_constants.LEFT_TOP_BAR_MARGIN_LEFT(=34) 配套：8+24+2
    COLLAPSED_OFFSET_X = 8
    COLLAPSED_OFFSET_Y = 7
    # 展开态：与顶栏图标同量级的上边距
    EXPANDED_OFFSET_Y = 7

    def __init__(self, sidebar):
        self.sidebar = sidebar
        self.menu_btn_size = self.MENU_BTN_SIZE
        self.collapsed_width = self.COLLAPSED_WIDTH
        self.expanded_width = self.EXPANDED_WIDTH
        self._is_collapsed = False

    @property
    def is_collapsed(self) -> bool:
        return self._is_collapsed

    def _scaled(self, value: int) -> int:
        from utils.qt_scale import scaled

        return scaled(value, self.sidebar)

    def _main_window(self):
        return getattr(self.sidebar, "parent", None) or self.sidebar.parentWidget()

    def _chrome_pad(self, mw) -> int:
        if mw is None or not hasattr(mw, "_chrome_shadow_pad"):
            return 0
        try:
            return int(mw._chrome_shadow_pad())
        except Exception:
            return 0

    def _startup_chrome_ready(self) -> bool:
        """启动遮罩消失前不显示菜单钮（其父级为主窗口，raise 会盖过 splash）。"""
        mw = self._main_window()
        if mw is None:
            return True
        if getattr(mw, "_splash", None) is not None:
            return False
        state = getattr(mw, "_startup_state", None)
        if state in ("splash_visible", "content_building", "startup_failed"):
            return False
        return True

    def toggle_sidebar(self):
        """切换侧边栏展开/收起"""
        try:
            if self._is_collapsed:
                self.expand_sidebar()
            else:
                self.collapse_sidebar()
            btn = getattr(self.sidebar, "menu_btn", None)
            if btn is not None and self._startup_chrome_ready():
                btn.raise_()
                btn.show()
            # 标题栏 panel 按钮已改控右侧容器，不再同步左侧栏状态
        except Exception as e:
            from utils.logger import global_logger

            global_logger.warning(f"切换侧边栏状态失败: {e}")

    def expand_sidebar(self):
        """展开侧边栏，切换按钮回到主窗口侧栏右上。"""
        self._is_collapsed = False
        self.sidebar.setFixedWidth(self._scaled(self.expanded_width))
        self.sidebar.show()
        self._position_menu_button()
        self._update_menu_tooltip()
        self._update_menu_icon()
        # 右侧已收起时：扩展窗口宽度，避免挤占左容器
        self._sync_right_panel_shell_width()

    def collapse_sidebar(self):
        """折叠侧边栏为 0 宽，切换按钮移到主窗口内容区左上角（MQTT/ALM/BI/Perf 共用）。"""
        self._is_collapsed = True
        self.sidebar.setMinimumWidth(0)
        self.sidebar.setFixedWidth(self._scaled(self.collapsed_width))
        self._position_menu_button()
        self._update_menu_tooltip()
        self._update_menu_icon()
        # 右侧已收起时：收缩窗口宽度，左容器宽度保持
        self._sync_right_panel_shell_width()

    def _sync_right_panel_shell_width(self) -> None:
        mw = self._main_window()
        if mw is None:
            return
        rpc = getattr(mw, "right_panel_collapse_manager", None)
        sync = getattr(rpc, "sync_shell_width_for_sidebar_change", None)
        if callable(sync):
            sync()

    def _position_menu_button(self) -> None:
        btn = getattr(self.sidebar, "menu_btn", None)
        if btn is None:
            return
        size = self._scaled(self.menu_btn_size)
        btn.setFixedSize(size, size)
        mw = self._main_window()
        pad = self._chrome_pad(mw)

        if mw is not None and btn.parent() is not mw:
            btn.setParent(mw)

        if self._is_collapsed:
            # 侧栏宽为 0：按钮叠在内容区左上，不依赖 MQTT left_container（切页仍可见）
            btn.move(
                pad + self._scaled(self.COLLAPSED_OFFSET_X),
                pad + self._scaled(self.COLLAPSED_OFFSET_Y),
            )
        else:
            # 展开态：侧栏局部坐标映射到主窗口，避免忽略 chrome 阴影 pad 导致偏上
            oy = self._scaled(self.EXPANDED_OFFSET_Y)
            if mw is not None and self.sidebar is not None:
                from PyQt6.QtCore import QPoint

                pt = self.sidebar.mapTo(
                    mw, QPoint(max(0, self.sidebar.width() - size), oy)
                )
                btn.move(pt)
            else:
                x = pad + max(0, self._scaled(self.expanded_width) - size)
                btn.move(x, pad + oy)

        if self._startup_chrome_ready():
            btn.show()
            btn.raise_()
        else:
            btn.hide()

    def _update_menu_tooltip(self) -> None:
        btn = getattr(self.sidebar, "menu_btn", None)
        if btn is None:
            return
        btn.setToolTip("展开侧边栏" if self._is_collapsed else "收起侧边栏")

    def _update_menu_icon(self) -> None:
        btn = getattr(self.sidebar, "menu_btn", None)
        if btn is None:
            return
        setter = getattr(btn, "set_sidebar_expanded", None)
        if callable(setter):
            setter(not self._is_collapsed)
