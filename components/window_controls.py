from typing import Dict, Tuple

from PyQt6.QtWidgets import QWidget, QHBoxLayout
from PyQt6.QtCore import QSize, Qt, QRectF, QTimer, QPointF
from PyQt6.QtGui import QIcon, QPainter, QPen, QColor, QPixmap
from components.custom_button import CustomButton

_CHROME_ICON_CACHE: Dict[Tuple[str, int], QIcon] = {}


def _chrome_icon(kind: str, logical_side: int = 64) -> QIcon:
    """自绘标题栏图标：统一白色描边，避免系统图标与样式 color 不同步。"""
    key = (kind, logical_side)
    if key in _CHROME_ICON_CACHE:
        return _CHROME_ICON_CACHE[key]

    pm = QPixmap(logical_side, logical_side)
    pm.fill(Qt.GlobalColor.transparent)
    painter = QPainter(pm)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
    pen = QPen(QColor(255, 255, 255))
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

    _icon_raster = 64
    _icon_display = QSize(16, 16)

    def __init__(self, parent=None, main_window=None):
        super().__init__(parent)
        self.parent = parent
        self.main_window = main_window

        self.setStyleSheet("background: transparent;")

        self.init_ui()

    def _apply_chrome_button_defaults(self, btn):
        btn.setFixedSize(30, 30)
        btn.setIconSize(self._icon_display)
        btn.setFocusPolicy(Qt.FocusPolicy.NoFocus)

    def init_ui(self):
        """初始化UI组件"""
        layout = QHBoxLayout(self)
        layout.setSpacing(0)
        layout.setContentsMargins(0, 0, 0, 0)

        self.minimize_btn = CustomButton(self, "", "button", "window_control")
        self._apply_chrome_button_defaults(self.minimize_btn)
        self.minimize_btn.setIcon(_chrome_icon("minimize", self._icon_raster))
        self.minimize_btn.setToolTip("最小化")
        if self.main_window:
            self.minimize_btn.clicked.connect(self.main_window.showMinimized)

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

        layout.addWidget(self.minimize_btn)
        layout.addWidget(self.maximize_btn)
        layout.addWidget(self.close_btn)

        if self.main_window:
            self.sync_maximize_button()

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
        if mw.isFullScreen():
            mw.showNormal()
        elif mw.isMaximized():
            mw.showNormal()
        else:
            mw.showMaximized()

        QTimer.singleShot(0, self.sync_maximize_button)
