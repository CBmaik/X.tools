"""统一弹窗壳层：无边框 + 自定义标题栏 + 可选拖拽。"""

from __future__ import annotations

from PyQt6.QtCore import QSize, Qt
from PyQt6.QtGui import QIcon, QPixmap
from PyQt6.QtWidgets import QDialog, QHBoxLayout, QLabel, QPushButton, QVBoxLayout, QWidget

from components.common.close_x_button import CloseXButton
from components.common.popup_drag import PopupDragController
from utils.style_manager import global_style_manager


def make_close_button(dialog: QDialog, parent: QWidget | None = None) -> QPushButton:
    """创建统一 × 关闭按钮（28×28，app_dialog.close_button）。"""
    btn = CloseXButton(parent or dialog)
    btn.setObjectName("DialogHeaderCloseBtn")
    btn.setFixedSize(28, 28)
    style = global_style_manager.get_style("app_dialog", "close_button")
    if not style:
        style = global_style_manager.get_style("button", "window_control_close")
    btn.setStyleSheet(style or "")
    btn.clicked.connect(dialog.reject)
    return btn


def apply_gateway_close_button_theme(btn: QPushButton | None) -> None:
    """按当前主题刷新 GatewayCloseBtn 图标与 QSS。"""
    if btn is None:
        return
    try:
        from utils.path_manager import global_path_manager

        sm = global_style_manager
        btn.setStyleSheet(sm.get_style("gateway_dialog", "close_button") or "")
        icon_name = "close_icon.svg" if sm.is_dark_mode else "close_icon_dark.svg"
        icon_path = global_path_manager.get_icon_path(icon_name)
        btn.setIcon(QIcon(QPixmap(icon_path)))
        btn.setIconSize(QSize(16, 16))
    except Exception:
        pass


def make_gateway_close_button(
    on_click,
    parent: QWidget | None = None,
) -> QPushButton:
    """创建网关风格关闭按钮（SVG 图标 + gateway_dialog.close_button）。"""
    btn = QPushButton(parent)
    btn.setObjectName("GatewayCloseBtn")
    btn.setCursor(Qt.CursorShape.PointingHandCursor)
    apply_gateway_close_button_theme(btn)
    if callable(on_click):
        btn.clicked.connect(on_click)
    return btn


def apply_frameless_dialog_flags(dialog: QDialog) -> None:
    """移除系统标题栏，使用项目自定义弹窗壳层。"""
    dialog.setWindowFlag(Qt.WindowType.FramelessWindowHint, True)
    dialog.setWindowFlag(Qt.WindowType.WindowTitleHint, False)
    dialog.setWindowFlag(Qt.WindowType.WindowCloseButtonHint, False)
    dialog.setWindowFlag(Qt.WindowType.WindowSystemMenuHint, False)
    # 非 ModalDialog 子类（如 MQTT 消息弹窗）也可启用统一圆角外壳
    init_shell = getattr(dialog, "_init_rounded_shell", None)
    if callable(init_shell):
        init_shell()


class DialogHeaderBar(QWidget):
    """标准弹窗顶栏：标题 + 可选右侧控件 + 关闭。"""

    def __init__(
        self,
        title: str,
        dialog: QDialog,
        *,
        trailing: QWidget | None = None,
        show_close: bool = True,
        parent: QWidget | None = None,
    ):
        super().__init__(parent or dialog)
        self._dialog = dialog
        self._drag = PopupDragController(dialog)
        self.setObjectName("DialogHeaderBar")

        layout = QHBoxLayout(self)
        layout.setContentsMargins(10, 6, 6, 6)
        layout.setSpacing(6)

        self._title_label = QLabel(title, self)
        self._title_label.setObjectName("DialogHeaderTitle")
        layout.addWidget(self._title_label, 0, Qt.AlignmentFlag.AlignVCenter)
        layout.addStretch(1)

        if trailing is not None:
            layout.addWidget(trailing, 0, Qt.AlignmentFlag.AlignVCenter)

        self._close_btn = None
        if show_close:
            self._close_btn = make_close_button(dialog, parent=self)
            layout.addWidget(self._close_btn, 0, Qt.AlignmentFlag.AlignVCenter)

        self.apply_theme()

    def set_title(self, title: str) -> None:
        self._title_label.setText(title)

    def apply_theme(self) -> None:
        sm = global_style_manager
        bar_style = sm.get_style("app_dialog", "header_bar")
        title_style = sm.get_style("app_dialog", "header_title")
        close_style = sm.get_style("app_dialog", "close_button") or sm.get_style(
            "button", "window_control_close"
        )
        if bar_style:
            self.setStyleSheet(bar_style)
        if title_style:
            self._title_label.setStyleSheet(title_style)
        if self._close_btn is not None:
            self._close_btn.setStyleSheet(close_style or "")

    def mousePressEvent(self, event):
        if event.button() == Qt.MouseButton.LeftButton:
            self._drag.start(event.globalPosition().toPoint())
            event.accept()
            return
        super().mousePressEvent(event)

    def mouseMoveEvent(self, event):
        if self._drag.dragging and event.buttons() == Qt.MouseButton.LeftButton:
            self._drag.update(event.globalPosition().toPoint())
            event.accept()
            return
        super().mouseMoveEvent(event)

    def mouseReleaseEvent(self, event):
        if event.button() == Qt.MouseButton.LeftButton:
            self._drag.stop()
            event.accept()
            return
        super().mouseReleaseEvent(event)


def install_dialog_chrome(
    dialog: QDialog,
    layout: QVBoxLayout,
    title: str,
    *,
    trailing: QWidget | None = None,
    show_close: bool = True,
    apply_shell: bool = False,
) -> None:
    """为已有 layout 的弹窗应用无边框样式（已移除标题栏）。"""
    apply_frameless_dialog_flags(dialog)
    if apply_shell:
        shell = global_style_manager.get_style("app_dialog", "shell")
        if shell:
            dialog.setStyleSheet(shell)


def wrap_dialog_content(dialog: QDialog, title: str, *, trailing: QWidget | None = None) -> QVBoxLayout:
    """创建无边框弹窗的根 layout（已移除标题栏）。"""
    apply_frameless_dialog_flags(dialog)
    shell = global_style_manager.get_style("app_dialog", "shell")
    if shell:
        dialog.setStyleSheet(shell)
    root = QVBoxLayout(dialog)
    root.setSpacing(0)
    root.setContentsMargins(0, 0, 0, 0)
    body = QWidget(dialog)
    body.setObjectName("DialogChromeBody")
    body_style = global_style_manager.get_style("app_dialog", "content")
    if body_style:
        body.setStyleSheet(body_style)
    body_layout = QVBoxLayout(body)
    body_layout.setContentsMargins(0, 0, 0, 0)
    body_layout.setSpacing(0)
    root.addWidget(body, 1)
    # 将 body_layout 挂到 dialog 上，便于子类继续填充
    dialog._chrome_body = body  # type: ignore[attr-defined]
    dialog._chrome_body_layout = body_layout  # type: ignore[attr-defined]
    return body_layout
