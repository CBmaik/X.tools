from typing import Dict, Tuple

from PyQt6.QtWidgets import QWidget, QHBoxLayout
from PyQt6.QtCore import QSize, Qt, QRectF, QTimer, QPointF
from PyQt6.QtGui import QIcon, QPainter, QPen, QColor, QPixmap
from components.common.icon_button import IconButton
from components.custom_button import CustomButton
from utils.sidebar_animation_manager import SidebarAnimationManager
from utils.style_manager import global_style_manager
from utils.theme_palette import chrome_icon_color

_CHROME_ICON_CACHE: Dict[Tuple[str, int, str], QIcon] = {}


def clear_chrome_icon_cache() -> None:
    _CHROME_ICON_CACHE.clear()


def _chrome_icon(kind: str, logical_side: int = 64) -> QIcon:
    """自绘标题栏图标：描边色随主题切换，避免浅色背景下不可见。"""
    color = chrome_icon_color()
    key = (kind, logical_side, color)
    if key in _CHROME_ICON_CACHE:
        return _CHROME_ICON_CACHE[key]

    pm = QPixmap(logical_side, logical_side)
    pm.fill(Qt.GlobalColor.transparent)
    painter = QPainter(pm)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
    pen = QPen(QColor(color))
    pen.setWidthF(max(1.25, logical_side / 22.0))
    pen.setCapStyle(Qt.PenCapStyle.SquareCap)
    pen.setJoinStyle(Qt.PenJoinStyle.MiterJoin)
    painter.setPen(pen)

    s = float(logical_side)
    inset = s * 0.28

    if kind == "minimize":
        y = s * 0.5
        painter.drawLine(QPointF(inset, y), QPointF(s - inset, y))
    elif kind == "maximize":
        painter.drawRect(QRectF(inset, inset, s - 2 * inset, s - 2 * inset))
    elif kind == "restore":
        w = s - 2 * inset
        h = s - 2 * inset
        shift = s * 0.14
        painter.drawRect(QRectF(inset, inset, w - shift * 0.35, h - shift * 0.35))
        painter.drawRect(QRectF(inset + shift, inset + shift, w - shift * 0.35, h - shift * 0.35))
    elif kind == "close":
        m = inset * 0.85
        painter.drawLine(QPointF(m, m), QPointF(s - m, s - m))
        painter.drawLine(QPointF(s - m, m), QPointF(m, s - m))
    painter.end()

    icon = QIcon(pm)
    _CHROME_ICON_CACHE[key] = icon
    return icon


class WindowControls(QWidget):
    """窗口控制按钮组件"""

    # 侧栏钮与侧栏右上角 menu_btn 同规格；其余为系统窗控 30×30
    BUTTON_SIDE = 30
    SIDEBAR_BUTTON_SIDE = SidebarAnimationManager.MENU_BTN_SIZE
    # 面板钮与系统窗控之间留白，避免与最小化挤成一团
    PANEL_CHROME_GAP = 8
    _icon_raster = 64
    _icon_display = QSize(16, 16)

    @classmethod
    def chrome_width(cls) -> int:
        return cls.SIDEBAR_BUTTON_SIDE + cls.PANEL_CHROME_GAP + 3 * cls.BUTTON_SIDE

    def __init__(self, parent=None, main_window=None):
        super().__init__(parent)
        self.parent = parent
        self.main_window = main_window

        self.setStyleSheet("background: transparent;")

        self.init_ui()

    def _startup_chrome_ready(self) -> bool:
        """启动遮罩消失前不展示面板钮，避免盖在 splash 上。"""
        mw = self.main_window
        if mw is None:
            return True
        if getattr(mw, "_splash", None) is not None:
            return False
        state = getattr(mw, "_startup_state", None)
        if state in ("splash_visible", "content_building", "startup_failed"):
            return False
        return True

    def _apply_chrome_button_defaults(self, btn):
        btn.setFixedSize(30, 30)
        btn.setIconSize(self._icon_display)
        btn.setFocusPolicy(Qt.FocusPolicy.NoFocus)

    def _schedule_chrome_sync(self):
        """同步主窗口上全部 WindowControls 实例（MQTT/HTTP 各一套）。"""
        mw = self.main_window
        if mw is None:
            self.sync_maximize_button()
            return
        sync_now = getattr(mw, '_sync_window_chrome_now', None)
        if callable(sync_now):
            sync_now()
        schedule = getattr(mw, '_schedule_chrome_sync', None)
        if callable(schedule):
            schedule()
            return
        sync = getattr(mw, '_sync_window_chrome', None)
        if callable(sync):
            QTimer.singleShot(0, sync)
        else:
            self.sync_maximize_button()

    def _configure_sidebar_button(self) -> None:
        """与侧栏右上角收起/展开按钮同尺寸、同背景样式。"""
        from utils.qt_scale import scaled

        size = scaled(self.SIDEBAR_BUTTON_SIDE, self)
        self.sidebar_btn.setFixedSize(size, size)
        self.sidebar_btn.set_icon_size(max(12, size - 6))
        self.sidebar_btn.set_line_width(1.25)
        self.sidebar_btn.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.sidebar_btn.setStyleSheet(
            global_style_manager.get_style("button", "sidebar_menu")
        )

    def init_ui(self):
        """初始化UI组件"""
        layout = QHBoxLayout(self)
        layout.setSpacing(0)
        layout.setContentsMargins(0, 0, 0, 0)

        self.sidebar_btn = IconButton(IconButton.ICON_SIDEBAR_RIGHT, self)
        self._configure_sidebar_button()
        self.sidebar_btn.setToolTip("收起右侧容器")
        self.sidebar_btn.clicked.connect(self.toggle_right_panel)
        # 启动页期间隐藏，待 splash 关闭后再显示
        self.sidebar_btn.setVisible(False)

        self.minimize_btn = CustomButton(self, "", "button", "window_control")
        self._apply_chrome_button_defaults(self.minimize_btn)
        self.minimize_btn.setIcon(_chrome_icon("minimize", self._icon_raster))
        self.minimize_btn.setToolTip("最小化")
        if self.main_window:
            minimize = getattr(self.main_window, 'minimize_chrome_window', None)
            if callable(minimize):
                self.minimize_btn.clicked.connect(minimize)
            else:
                self.minimize_btn.clicked.connect(self._minimize_fallback)

        self.maximize_btn = CustomButton(self, "", "button", "window_control")
        self._apply_chrome_button_defaults(self.maximize_btn)
        if self.main_window:
            self.maximize_btn.clicked.connect(self.toggle_maximize)

        self.close_btn = CustomButton(self, "", "button", "window_control_close")
        self._apply_chrome_button_defaults(self.close_btn)
        self.close_btn.setIcon(_chrome_icon("close", self._icon_raster))
        self.close_btn.setToolTip("关闭")
        if self.main_window:
            self.close_btn.clicked.connect(self.main_window.close)

        layout.addWidget(self.sidebar_btn, 0, Qt.AlignmentFlag.AlignVCenter)
        layout.addSpacing(self.PANEL_CHROME_GAP)
        layout.addWidget(self.minimize_btn, 0, Qt.AlignmentFlag.AlignVCenter)
        layout.addWidget(self.maximize_btn, 0, Qt.AlignmentFlag.AlignVCenter)
        layout.addWidget(self.close_btn, 0, Qt.AlignmentFlag.AlignVCenter)

        if self.main_window:
            self.sync_maximize_button()
            self.sync_sidebar_button()
            self.reveal_panel_button_if_ready()

    def reveal_panel_button_if_ready(self) -> None:
        """启动完成后显示右侧面板折叠钮（垂直居中于窗控行）。"""
        ready = self._startup_chrome_ready()
        self.sidebar_btn.setVisible(ready)
        if ready:
            self.sync_sidebar_button()

    def _minimize_fallback(self):
        if not self.main_window:
            return
        self.main_window.showMinimized()
        self._schedule_chrome_sync()

    def _right_panel_collapse_manager(self):
        if self.main_window is None:
            return None
        return getattr(self.main_window, "right_panel_collapse_manager", None)

    def sync_sidebar_button(self):
        """根据右侧容器 / 测试管理功能容器状态更新提示与图标态。"""
        workspace = self._active_test_mgmt_workspace()
        if workspace is not None:
            expanded = bool(workspace.is_tools_panel_expanded())
            self.sidebar_btn.setToolTip(
                "收起功能容器" if expanded else "展开功能容器"
            )
            setter = getattr(self.sidebar_btn, "set_sidebar_expanded", None)
            if callable(setter):
                setter(expanded)
            return
        mgr = self._right_panel_collapse_manager()
        collapsed = bool(getattr(mgr, "is_collapsed", False)) if mgr is not None else False
        self.sidebar_btn.setToolTip("展开右侧容器" if collapsed else "收起右侧容器")
        setter = getattr(self.sidebar_btn, "set_sidebar_expanded", None)
        if callable(setter):
            setter(not collapsed)

    def toggle_right_panel(self):
        """切换右侧整体容器 / 测试管理功能容器展开收起。"""
        workspace = self._active_test_mgmt_workspace()
        if workspace is not None:
            workspace.toggle_tools_panel()
            self.sync_sidebar_button()
            return
        mgr = self._right_panel_collapse_manager()
        if mgr is None:
            return
        toggle = getattr(mgr, "toggle", None)
        if callable(toggle):
            toggle()
        self.sync_sidebar_button()

    def _active_test_mgmt_workspace(self):
        """当前内容页为测试管理时返回 workspace，否则 None。"""
        mw = self.main_window
        if mw is None:
            return None
        workspace = getattr(mw, "test_mgmt_workspace", None)
        if workspace is None:
            return None
        stack = getattr(mw, "content_stack", None)
        if stack is None:
            return None
        if stack.currentWidget() is workspace:
            return workspace
        return None

    # 兼容旧调用名
    def toggle_sidebar(self):
        self.toggle_right_panel()

    def sync_maximize_button(self):
        """根据主窗口真实状态同步中间钮图标与提示（单一真相）。"""
        if not self.main_window:
            return

        mw = self.main_window
        self.maximize_btn.setIconSize(self._icon_display)

        if mw.isFullScreen():
            self.maximize_btn.setToolTip("退出全屏")
            self.maximize_btn.setIcon(_chrome_icon("restore", self._icon_raster))
            self.maximize_btn.setText("")
        elif mw.isMaximized():
            self.maximize_btn.setToolTip("还原")
            self.maximize_btn.setIcon(_chrome_icon("restore", self._icon_raster))
            self.maximize_btn.setText("")
        else:
            self.maximize_btn.setToolTip("最大化")
            self.maximize_btn.setIcon(_chrome_icon("maximize", self._icon_raster))
            self.maximize_btn.setText("")

    def toggle_maximize(self):
        """切换窗口最大化 / 全屏退出（与 sync 形成闭环）。"""
        if not self.main_window:
            return

        mw = self.main_window
        guard = bool(getattr(mw, '_chrome_toggle_guard', False))
        if guard:
            return

        toggle = getattr(mw, 'toggle_chrome_maximize', None)
        if callable(toggle):
            toggle()
            return

        if mw.isFullScreen():
            mw.showNormal()
        elif mw.isMaximized():
            mw.showNormal()
        else:
            mw.showMaximized()

        self._schedule_chrome_sync()

    def apply_theme(self) -> None:
        """主题切换后刷新按钮样式与自绘图标。"""
        clear_chrome_icon_cache()
        self._configure_sidebar_button()
        apply_sidebar = getattr(self.sidebar_btn, "apply_theme", None)
        if callable(apply_sidebar):
            apply_sidebar()
        for btn in (self.minimize_btn, self.maximize_btn, self.close_btn):
            if hasattr(btn, "apply_theme"):
                btn.apply_theme()
        self.minimize_btn.setIcon(_chrome_icon("minimize", self._icon_raster))
        self.close_btn.setIcon(_chrome_icon("close", self._icon_raster))
        self.sync_maximize_button()
        self.sync_sidebar_button()
        self.reveal_panel_button_if_ready()
