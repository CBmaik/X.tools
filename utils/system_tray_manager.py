from __future__ import annotations

import json
import os
from typing import TYPE_CHECKING

from PyQt6.QtCore import QObject, QSize, Qt
from PyQt6.QtGui import QBrush, QCloseEvent, QColor, QIcon, QPainter, QPixmap
from PyQt6.QtWidgets import QApplication, QSystemTrayIcon

from components.common_menu import CommonMenu
from utils.path_manager import global_path_manager

if TYPE_CHECKING:
    from main_window import MainWindow

TRAY_CONFIG_FILE = "tray.json"
TRAY_CONFIG_KEY = "close_to_tray"
DEFAULT_CLOSE_TO_TRAY = True

_TRAY_STATUS_ONLINE_COLOR = QColor(72, 213, 151)
_TRAY_STATUS_OFFLINE_COLOR = QColor(255, 107, 107)


def _tray_icon_with_status_dot(base_icon: QIcon, *, online: bool) -> QIcon:
    """在托盘图标右侧绘制在线/离线状态圆点。"""
    sizes = base_icon.availableSizes()
    if not sizes:
        sizes = [QSize(16, 16), QSize(20, 20), QSize(24, 24), QSize(32, 32)]

    dot_color = _TRAY_STATUS_ONLINE_COLOR if online else _TRAY_STATUS_OFFLINE_COLOR
    result = QIcon()
    for size in sizes:
        side = max(size.width(), size.height())
        pixmap = base_icon.pixmap(size)
        if pixmap.isNull():
            continue

        composed = QPixmap(side, side)
        composed.fill(Qt.GlobalColor.transparent)

        painter = QPainter(composed)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.drawPixmap(0, 0, pixmap)

        dot_d = max(6, round(side * 0.42))
        margin = max(0, round(side * 0.02))
        x = side - dot_d - margin
        y = (side - dot_d) // 2

        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(QBrush(dot_color))
        painter.drawEllipse(x, y, dot_d, dot_d)
        painter.end()

        result.addPixmap(composed)
    return result


def _tray_config_path() -> str:
    return os.path.join(global_path_manager.get_config_path(), TRAY_CONFIG_FILE)


def load_close_to_tray() -> bool:
    path = _tray_config_path()
    if not os.path.exists(path):
        return DEFAULT_CLOSE_TO_TRAY
    try:
        with open(path, "r", encoding="utf-8") as file:
            data = json.load(file)
    except (OSError, json.JSONDecodeError):
        return DEFAULT_CLOSE_TO_TRAY
    value = data.get(TRAY_CONFIG_KEY, DEFAULT_CLOSE_TO_TRAY)
    return value if isinstance(value, bool) else DEFAULT_CLOSE_TO_TRAY


def save_close_to_tray(value: bool) -> None:
    path = _tray_config_path()
    os.makedirs(os.path.dirname(path), exist_ok=True)
    temp_path = f"{path}.tmp"
    with open(temp_path, "w", encoding="utf-8") as file:
        json.dump({TRAY_CONFIG_KEY: value}, file, ensure_ascii=False, indent=2)
        file.write("\n")
    os.replace(temp_path, path)


class SystemTrayManager(QObject):
    """系统托盘：关闭窗口时缩到托盘，托盘菜单恢复/退出。"""

    def __init__(self, app: QApplication, window: MainWindow, icon: QIcon) -> None:
        super().__init__(window)
        self._app = app
        self._window = window
        self._base_icon = icon
        self._alm_online_state: bool | None = None
        self._tray: QSystemTrayIcon | None = None
        self._close_to_tray = load_close_to_tray()
        self._force_quit = False
        self._shown_tray_hint = False
        self._close_to_tray_action = None

    @property
    def is_available(self) -> bool:
        return QSystemTrayIcon.isSystemTrayAvailable() and not self._base_icon.isNull()

    def install(self) -> None:
        if not self.is_available:
            return

        self._tray = QSystemTrayIcon(self._base_icon, self._window)
        self._tray.setToolTip(self._tray_tooltip())
        self._tray.setContextMenu(self._build_menu())
        self._tray.activated.connect(self._on_activated)
        self._tray.show()

        online = getattr(self._window, "_alm_online_state", None)
        if isinstance(online, bool):
            self.set_alm_online_status(online)

    def set_alm_online_status(self, online: bool) -> None:
        """根据 ALM 在线/离线状态更新托盘图标（右侧绿点/红点）。"""
        if self._alm_online_state == online:
            return
        self._alm_online_state = online
        if self._tray is None or self._base_icon.isNull():
            return

        self._tray.setIcon(_tray_icon_with_status_dot(self._base_icon, online=online))
        self._tray.setToolTip(self._tray_tooltip())

    def _tray_tooltip(self) -> str:
        title = self._window.windowTitle()
        online = self._alm_online_state
        if online is None:
            online = getattr(self._window, "_alm_online_state", None)
        if not isinstance(online, bool):
            return title
        status = "在线" if online else "离线"
        return f"{title}\nALM：{status}"

    def handle_close_event(self, event: QCloseEvent) -> bool:
        """处理主窗口关闭。返回 True 表示已拦截（缩到托盘）。"""
        if self._force_quit:
            event.accept()
            return False
        if self._close_to_tray and self._tray is not None:
            event.ignore()
            self.hide_to_tray()
            return True
        if self._tray is not None:
            event.accept()
            self.quit_application()
            return False
        event.accept()
        return False

    def show_main_window(self) -> None:
        self._window.showNormal()
        self._window.raise_()
        self._window.activateWindow()
        icon = getattr(self._window, "ai_floating_icon", None)
        if icon is not None:
            if not icon.is_desktop_floating():
                icon.show()
            icon.clamp_in_parent()
            icon.raise_()
        if hasattr(self._window, "_relayout_xiaotai_popups"):
            self._window._relayout_xiaotai_popups()
        if getattr(self._window, "_alm_tray_poll_ui_dirty", False) and hasattr(
            self._window, "_refresh_alm_ui_after_tray_poll"
        ):
            self._window._refresh_alm_ui_after_tray_poll()

    def hide_to_tray(self) -> None:
        self._window.hide()
        icon = getattr(self._window, "ai_floating_icon", None)
        if icon is not None and icon.is_desktop_floating():
            icon.show()
            icon.raise_()
        if self._tray is None:
            return
        if not self._shown_tray_hint:
            self._tray.showMessage(
                self._window.windowTitle(),
                "程序已最小化到系统托盘；双击图标可恢复窗口。",
                QSystemTrayIcon.MessageIcon.Information,
                3000,
            )
            self._shown_tray_hint = True

    def quit_application(self) -> None:
        self._force_quit = True
        if hasattr(self._window, "_shutdown_runtime_resources"):
            self._window._shutdown_runtime_resources()
        if self._tray is not None:
            self._tray.hide()
        self._app.quit()

    def _build_menu(self) -> CommonMenu:
        menu = CommonMenu(self._window)
        menu.add_option("显示主窗口", self.show_main_window)
        menu.add_separator()

        action = menu.addAction("关闭时最小化到托盘")
        action.setCheckable(True)
        action.setChecked(self._close_to_tray)
        action.triggered.connect(self._toggle_close_to_tray)
        self._close_to_tray_action = action

        menu.add_separator()
        menu.add_option("退出", self.quit_application)
        return menu

    def _toggle_close_to_tray(self, checked: bool) -> None:
        self._close_to_tray = checked
        save_close_to_tray(checked)
        if self._close_to_tray_action is not None:
            self._close_to_tray_action.setChecked(checked)

    def _on_activated(self, reason: QSystemTrayIcon.ActivationReason) -> None:
        if reason in (
            QSystemTrayIcon.ActivationReason.DoubleClick,
            QSystemTrayIcon.ActivationReason.Trigger,
        ):
            self.show_main_window()
