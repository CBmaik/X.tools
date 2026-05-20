from __future__ import annotations

import json
import os
from typing import TYPE_CHECKING

from PyQt6.QtCore import QObject
from PyQt6.QtGui import QCloseEvent, QIcon
from PyQt6.QtWidgets import QApplication, QSystemTrayIcon

from components.common_menu import CommonMenu
from utils.path_manager import global_path_manager

if TYPE_CHECKING:
    from main_window import MainWindow

TRAY_CONFIG_FILE = "tray.json"
TRAY_CONFIG_KEY = "close_to_tray"
DEFAULT_CLOSE_TO_TRAY = True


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
        self._icon = icon
        self._tray: QSystemTrayIcon | None = None
        self._close_to_tray = load_close_to_tray()
        self._force_quit = False
        self._shown_tray_hint = False
        self._close_to_tray_action = None

    @property
    def is_available(self) -> bool:
        return QSystemTrayIcon.isSystemTrayAvailable() and not self._icon.isNull()

    def install(self) -> None:
        if not self.is_available:
            return

        self._tray = QSystemTrayIcon(self._icon, self._window)
        self._tray.setToolTip(self._window.windowTitle())
        self._tray.setContextMenu(self._build_menu())
        self._tray.activated.connect(self._on_activated)
        self._tray.show()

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

    def hide_to_tray(self) -> None:
        self._window.hide()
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
