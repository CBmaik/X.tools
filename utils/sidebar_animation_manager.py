class SidebarAnimationManager:
    """
    侧边栏动画管理器，负责处理侧边栏的显示和隐藏动画
    """

    MENU_BTN_SIZE = 40
    EXPANDED_WIDTH = 70

    def __init__(self, sidebar):
        self.sidebar = sidebar
        self.menu_btn_size = self.MENU_BTN_SIZE
        # 收起后仍保留按钮条宽度，避免宽度为 0 时按钮被左侧设备列表遮挡无法点击
        self.collapsed_width = self.MENU_BTN_SIZE
        self.expanded_width = self.EXPANDED_WIDTH
        self._is_collapsed = False

    @property
    def is_collapsed(self) -> bool:
        return self._is_collapsed

    def toggle_sidebar(self):
        """切换侧边栏展开/收起"""
        try:
            if self._is_collapsed:
                self.expand_sidebar()
            else:
                self.collapse_sidebar()
            btn = getattr(self.sidebar, 'menu_btn', None)
            if btn is not None:
                btn.raise_()
                btn.show()
        except Exception as e:
            from utils.logger import global_logger
            global_logger.warning(f"切换侧边栏状态失败: {e}")

    def expand_sidebar(self):
        """展开侧边栏"""
        self._is_collapsed = False
        self.sidebar.setFixedWidth(self.expanded_width)
        self._position_menu_button()
        self._update_menu_tooltip()

    def collapse_sidebar(self):
        """折叠侧边栏（仅保留汉堡按钮条）"""
        self._is_collapsed = True
        self.sidebar.setFixedWidth(self.collapsed_width)
        self._position_menu_button()
        self._update_menu_tooltip()

    def _position_menu_button(self) -> None:
        btn = getattr(self.sidebar, 'menu_btn', None)
        if btn is None:
            return
        size = self.menu_btn_size
        if self._is_collapsed:
            x = max(0, (self.collapsed_width - size) // 2)
        else:
            x = max(0, self.expanded_width - size)
        btn.move(x, 0)
        btn.setFixedSize(size, size)

    def _update_menu_tooltip(self) -> None:
        btn = getattr(self.sidebar, 'menu_btn', None)
        if btn is None:
            return
        btn.setToolTip("展开侧边栏" if self._is_collapsed else "收起侧边栏")
