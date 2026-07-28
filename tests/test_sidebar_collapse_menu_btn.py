"""Sidebar collapse: width 0 and menu_btn stays on main window (all pages)."""

from PyQt6.QtWidgets import QApplication, QWidget

from utils.sidebar_animation_manager import SidebarAnimationManager

_APP = None


def _qapp():
    global _APP
    _APP = QApplication.instance() or QApplication([])
    return _APP


class _FakeLCM:
    def __init__(self, left_container):
        self._left_container = left_container

    def get_left_container(self):
        return self._left_container


def _build_harness(*, with_left_container: bool = True):
    _qapp()
    mw = QWidget()
    mw.resize(800, 600)
    mw.show()
    sidebar = QWidget(mw)
    sidebar.parent = mw
    sidebar.setFixedWidth(SidebarAnimationManager.EXPANDED_WIDTH)
    left = QWidget(mw)
    left.setGeometry(70, 0, 360, 600)
    if with_left_container:
        mw.left_container_manager = _FakeLCM(left)

    from components.common.icon_button import IconButton

    btn = IconButton(IconButton.ICON_SIDEBAR, mw)
    sidebar.menu_btn = btn
    am = SidebarAnimationManager(sidebar)
    return mw, sidebar, left, btn, am


def test_collapse_sets_width_zero_and_keeps_btn_on_main_window():
    mw, sidebar, left, btn, am = _build_harness()
    am.collapse_sidebar()
    assert am.is_collapsed is True
    assert sidebar.width() == 0
    assert btn.parent() is mw
    assert btn.parent() is not left
    assert btn.pos().x() == SidebarAnimationManager.COLLAPSED_OFFSET_X
    assert btn.pos().y() == SidebarAnimationManager.COLLAPSED_OFFSET_Y
    assert "展开" in btn.toolTip()
    assert btn.isVisible()


def test_collapse_without_mqtt_left_container_still_shows_expand_btn():
    """ALM/BI/Perf 等页无 left_container 时，收起后展开钮仍挂在主窗口。"""
    mw, sidebar, _left, btn, am = _build_harness(with_left_container=False)
    assert not hasattr(mw, "left_container_manager") or mw.left_container_manager is None
    am.collapse_sidebar()
    assert btn.parent() is mw
    assert btn.isVisible()
    assert "展开" in btn.toolTip()


def test_expand_restores_width_and_keeps_btn_on_main_window():
    mw, sidebar, left, btn, am = _build_harness()
    am.collapse_sidebar()
    assert btn.parent() is mw

    am.expand_sidebar()
    assert am.is_collapsed is False
    assert sidebar.width() == SidebarAnimationManager.EXPANDED_WIDTH
    assert btn.parent() is mw
    assert btn.pos().x() == SidebarAnimationManager.EXPANDED_WIDTH - SidebarAnimationManager.MENU_BTN_SIZE
    assert "收起" in btn.toolTip()


def test_toggle_roundtrip():
    mw, sidebar, left, btn, am = _build_harness()
    am.toggle_sidebar()
    assert am.is_collapsed and btn.parent() is mw and sidebar.width() == 0
    am.toggle_sidebar()
    assert not am.is_collapsed and btn.parent() is mw
    assert sidebar.width() == SidebarAnimationManager.EXPANDED_WIDTH
