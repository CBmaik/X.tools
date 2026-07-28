"""标题栏侧栏按钮：与侧栏右上角 menu_btn 同规格。"""

from __future__ import annotations

from PyQt6.QtWidgets import QApplication, QWidget

from components.common.icon_button import IconButton
from components.window_controls import WindowControls
from utils.sidebar_animation_manager import SidebarAnimationManager

_APP = None


def _qapp() -> QApplication:
    global _APP
    _APP = QApplication.instance() or QApplication([])
    return _APP


def test_chrome_width_includes_sidebar_button() -> None:
    assert WindowControls.SIDEBAR_BUTTON_SIDE == SidebarAnimationManager.MENU_BTN_SIZE
    assert WindowControls.chrome_width() == (
        SidebarAnimationManager.MENU_BTN_SIZE
        + WindowControls.PANEL_CHROME_GAP
        + 3 * 30
    )


def test_sidebar_btn_matches_menu_btn_style() -> None:
    _qapp()
    host = QWidget()
    controls = WindowControls(host, main_window=host)
    btn = controls.sidebar_btn
    assert isinstance(btn, IconButton)
    assert btn._icon_type == IconButton.ICON_SIDEBAR_RIGHT
    assert btn.width() == SidebarAnimationManager.MENU_BTN_SIZE
    assert btn.height() == SidebarAnimationManager.MENU_BTN_SIZE
    assert "border-radius: 4px" in btn.styleSheet()
    assert "background: transparent" in btn.styleSheet()


def test_sidebar_btn_is_left_of_minimize() -> None:
    _qapp()
    host = QWidget()
    controls = WindowControls(host, main_window=host)
    layout = controls.layout()
    assert layout.indexOf(controls.sidebar_btn) == 0
    # index 1 为 PANEL_CHROME_GAP 间距项
    assert layout.indexOf(controls.minimize_btn) == 2
    assert layout.indexOf(controls.maximize_btn) == 3
    assert layout.indexOf(controls.close_btn) == 4


def test_sidebar_btn_hidden_until_startup_ready() -> None:
    _qapp()
    host = QWidget()
    host._splash = object()
    host._startup_state = "content_building"
    controls = WindowControls(host, main_window=host)
    assert controls.sidebar_btn.isHidden() is True
    host._splash = None
    host._startup_state = "main_ready"
    controls.reveal_panel_button_if_ready()
    assert controls.sidebar_btn.isHidden() is False
