"""PageInnerCapsuleTabBar：几何对齐、styled background 与 motion-off。"""

from __future__ import annotations

import sys

from PyQt6.QtCore import Qt
from PyQt6.QtWidgets import QApplication, QWidget

from components.page_inner_capsule_tab_bar import PageInnerCapsuleTabBar
from utils import ui_motion
from utils.pages.common import PageCreatorCommon
from utils.theme_palette import page_surface_stylesheet
from utils.theme_styles import (
    page_inner_tab_stylesheet,
    themed_stylesheet,
)


_APP = None


def _qapp() -> QApplication:
    global _APP
    _APP = QApplication.instance() or QApplication(sys.argv)
    return _APP


def test_create_three_tabs_initial_index():
    _qapp()
    bar = PageInnerCapsuleTabBar(None, tab_names=["测点", "事件", "服务"], initial_index=1)
    assert len(bar.buttons()) == 3
    assert bar.current_index() == 1
    assert bar.buttons()[1].isChecked()
    assert not bar.buttons()[0].isChecked()


def test_style_change_does_not_recurse():
    """StyleChange 中不得再 setStyleSheet，否则会 RecursionError。"""
    from PyQt6.QtCore import QEvent

    from utils.theme_styles import apply_themed_style

    _qapp()
    bar = PageInnerCapsuleTabBar(None, tab_names=["测点", "事件", "服务"], initial_index=0)
    bar.show()
    _qapp().processEvents()
    # 模拟主题刷新多次写 QSS
    for _ in range(20):
        apply_themed_style(bar, "page_inner_tab_bar")
        bar._indicator.refresh_colors()
        _qapp().sendEvent(bar, QEvent(QEvent.Type.StyleChange))
        _qapp().sendEvent(bar._indicator, QEvent(QEvent.Type.StyleChange))
        _qapp().processEvents()
    assert bar.current_index() == 0


def test_track_and_indicator_enable_styled_background():
    """轨道走 QSS；选中胶囊自绘真胶囊（短边一半圆角）。"""
    from components.page_inner_capsule_tab_bar import CapsuleIndicator

    _qapp()
    bar = PageInnerCapsuleTabBar(None, tab_names=["测点", "事件", "服务"], initial_index=0)
    assert bar.testAttribute(Qt.WidgetAttribute.WA_StyledBackground)
    assert isinstance(bar._indicator, CapsuleIndicator)
    assert "background-color" in bar.styleSheet()
    assert "border-radius" in bar.styleSheet()


def test_factory_parent_stylesheet_is_scoped():
    """外层透明样式必须带 #PageInnerTabBar，否则会级联抹掉子胶囊背景。"""
    _qapp()
    container, _buttons = PageCreatorCommon.create_tab_container(
        None, ["测点", "事件", "服务"], initial_index=0
    )
    ss = container.styleSheet()
    assert "PageInnerTabBar" in ss
    assert "background: transparent" in ss.replace(" ", "") or "background:transparent" in ss.replace(
        " ", ""
    )
    # 无选择器的裸 background 不得单独出现为整段规则
    assert not ss.strip().startswith("background")


def test_capsule_visible_under_page_surface_parent():
    """模拟测点页 PageSurface 无选择器 background，子胶囊仍保留自身样式。"""
    _qapp()
    surface = QWidget()
    surface.setObjectName("PageSurface")
    surface.setStyleSheet(page_surface_stylesheet())
    container, _buttons = PageCreatorCommon.create_tab_container(
        surface, ["测点", "事件", "服务"], initial_index=2
    )
    bar = container._capsule_bar
    from components.page_inner_capsule_tab_bar import CapsuleIndicator

    assert bar.testAttribute(Qt.WidgetAttribute.WA_StyledBackground)
    assert "PageInnerCapsuleTrack" in bar.styleSheet()
    assert "background-color" in bar.styleSheet()
    assert isinstance(bar._indicator, CapsuleIndicator)


def test_set_active_index_aligns_indicator_geometry():
    _qapp()
    bar = PageInnerCapsuleTabBar(None, tab_names=["测点", "事件", "服务"], initial_index=0)
    bar.resize(300, 40)
    bar.show()
    _qapp().processEvents()

    bar.set_active_index(2, animated=False)
    _qapp().processEvents()

    assert bar.current_index() == 2
    assert bar.buttons()[2].isChecked()
    ind = bar._indicator.geometry()
    btn = bar.buttons()[2].geometry()
    # 选中胶囊相对按钮内缩 1px
    assert ind.x() == btn.x() + 1
    assert ind.y() == btn.y() + 1
    assert ind.width() == btn.width() - 2
    assert ind.height() == btn.height() - 2
    # 撑满轨道内高后，选中块约为 30px（32-2 inset），半径=h/2 成真胶囊
    assert ind.height() >= 28
    assert ind.width() >= ind.height()


def test_motion_disabled_jumps_without_anim(monkeypatch):
    _qapp()
    monkeypatch.setattr(ui_motion, "motion_enabled", lambda: False)
    bar = PageInnerCapsuleTabBar(None, tab_names=["测点", "事件", "服务"], initial_index=0)
    bar.resize(300, 40)
    bar.show()
    _qapp().processEvents()

    bar.set_active_index(1, animated=True)
    _qapp().processEvents()

    assert bar._anim is None
    btn = bar.buttons()[1].geometry()
    ind = bar._indicator.geometry()
    assert ind.x() == btn.x() + 1
    assert ind.width() == btn.width() - 2


def test_factory_exposes_capsule_bar():
    _qapp()
    container, buttons = PageCreatorCommon.create_tab_container(
        None, ["测点", "事件", "服务"], initial_index=2
    )
    assert len(buttons) == 3
    bar = getattr(container, "_capsule_bar", None)
    assert bar is not None
    assert bar.current_index() == 2
    assert buttons[2].isChecked()


def test_page_inner_tab_checked_background_transparent():
    qss = page_inner_tab_stylesheet()
    assert "QPushButton:checked" in qss
    # 选中态不得再铺实色底（由滑动胶囊承担）
    checked_block = qss.split("QPushButton:checked")[1].split("QPushButton:checked:hover")[0]
    assert "background-color: transparent" in checked_block


def test_capsule_style_keys_registered():
    track = themed_stylesheet("page_inner_tab_bar")
    indicator = themed_stylesheet("page_inner_capsule_indicator")
    assert "PageInnerCapsuleTrack" in track
    assert "PageInnerCapsuleIndicator" in indicator
    assert "transparent" in indicator
