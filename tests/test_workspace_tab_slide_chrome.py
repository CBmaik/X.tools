"""WorkspaceTabSlideChrome + ui_motion.animate_geometry."""

from __future__ import annotations

import sys
from types import SimpleNamespace

from PyQt6.QtCore import QRect
from PyQt6.QtWidgets import QApplication, QHBoxLayout, QWidget

from components.workspace_tab_slide_chrome import WorkspaceTabSlideChrome
from utils import ui_motion


_APP = None


def _qapp() -> QApplication:
    global _APP
    _APP = QApplication.instance() or QApplication(sys.argv)
    return _APP


def test_animate_geometry_snaps_when_motion_off():
    _qapp()
    ui_motion.set_motion_preference("off")
    ui_motion.invalidate_motion_pref_cache()
    try:
        host = QWidget()
        child = QWidget(host)
        child.setGeometry(0, 0, 40, 28)
        host.resize(200, 40)
        host.show()
        _qapp().processEvents()
        target = QRect(80, 1, 60, 26)
        anim = ui_motion.animate_geometry(child, target, owner=host, animated=True)
        assert anim is None
        assert child.geometry() == target
    finally:
        ui_motion.set_motion_preference("on")
        ui_motion.invalidate_motion_pref_cache()


def test_animate_geometry_returns_anim_when_motion_on():
    _qapp()
    ui_motion.set_motion_preference("on")
    ui_motion.invalidate_motion_pref_cache()
    host = QWidget()
    child = QWidget(host)
    child.setGeometry(0, 0, 40, 28)
    host.resize(200, 40)
    host.show()
    child.show()
    _qapp().processEvents()
    target = QRect(80, 1, 60, 26)
    anim = ui_motion.animate_geometry(child, target, owner=host, animated=True)
    assert anim is not None
    ui_motion.stop_geometry_animation(child)


def test_workspace_slide_chrome_moves_to_tab():
    _qapp()
    bar = QWidget()
    layout = QHBoxLayout(bar)
    layout.setContentsMargins(0, 0, 0, 0)
    layout.setSpacing(0)
    t0 = QWidget(bar)
    t0.setFixedSize(100, 28)
    t1 = QWidget(bar)
    t1.setFixedSize(100, 28)
    layout.addWidget(t0)
    layout.addWidget(t1)
    bar.resize(220, 28)
    bar.show()
    _qapp().processEvents()

    manager = SimpleNamespace(
        tab_container=bar,
        tabs=[t0, t1],
        active_tab_index=0,
        add_tab_btn=None,
    )
    chrome = WorkspaceTabSlideChrome()
    chrome.attach(manager)
    _qapp().processEvents()
    assert chrome._indicator is not None
    assert chrome._indicator.isVisible()
    g0 = chrome._indicator.geometry()
    assert g0.width() == t0.width() - 2
    assert g0.height() == t0.height() - 2

    manager.active_tab_index = 1
    chrome.move_to_index(1, animated=False)
    _qapp().processEvents()
    g1 = chrome._indicator.geometry()
    assert g1.x() == t1.geometry().x() + 1
    chrome.cleanup()


def test_capsule_slide_token():
    from utils.design_tokens import motion_duration

    assert motion_duration("capsule_slide") == 220
    assert ui_motion.motion_duration("capsule_slide") == 220


def test_workspace_capsule_uses_elevated_fill():
    """顶栏活动页签胶囊面色应强于内层 surface，便于辨认当前页。"""
    from components.page_inner_capsule_tab_bar import CapsuleIndicator
    from utils.design_tokens import color
    from utils.theme_palette import is_app_dark

    _qapp()
    ind = CapsuleIndicator(None, role="workspace")
    ind.refresh_colors()
    dark = is_app_dark()
    expected = color("surface-elevated", dark=True) if dark else color("surface-inset", dark=False)
    assert ind._fill.name().lower() == expected.lower()
    assert ind._role == "workspace"
    # 内层默认仍用 surface，互不干扰
    inner = CapsuleIndicator(None, role="inner")
    inner.refresh_colors()
    assert inner._fill.name().lower() == color("surface", dark=dark).lower()


def test_restore_finalize_aligns_capsule_to_active_tab():
    """模拟启动恢复：分块加签期间 active 仍为 0，finalize 后胶囊应对齐真实活动页。"""
    _qapp()
    bar = QWidget()
    layout = QHBoxLayout(bar)
    layout.setContentsMargins(0, 0, 0, 0)
    layout.setSpacing(0)
    t0 = QWidget(bar)
    t0.setFixedSize(100, 28)
    t1 = QWidget(bar)
    t1.setFixedSize(100, 28)
    layout.addWidget(t0)
    layout.addWidget(t1)
    bar.resize(220, 28)
    bar.show()
    _qapp().processEvents()

    chrome = WorkspaceTabSlideChrome()

    def sync_tab_slide_chrome(*, animated: bool = False):
        del animated
        chrome.sync_now()

    def update_tab_widths():
        sync_tab_slide_chrome(animated=False)

    manager = SimpleNamespace(
        tab_container=bar,
        tabs=[t0, t1],
        active_tab_index=0,
        add_tab_btn=None,
        sync_tab_slide_chrome=sync_tab_slide_chrome,
        update_tab_widths=update_tab_widths,
        tab_state_manager=SimpleNamespace(_restoring=True),
    )
    chrome.attach(manager)
    # 恢复中误同步到 0（旧行为）后，finalize 必须纠正到真实 active
    chrome.move_to_index(0, animated=False)
    _qapp().processEvents()
    assert chrome._indicator.geometry().x() == t0.geometry().x() + 1

    manager.active_tab_index = 1
    manager.tab_state_manager._restoring = False
    update_tab_widths()
    _qapp().processEvents()

    g = chrome._indicator.geometry()
    assert g.x() == t1.geometry().x() + 1
    assert g.width() == t1.width() - 2
    chrome.cleanup()


def test_deferred_sync_after_zero_geometry():
    """首帧 tab geometry 为 0 时，布局完成后应能对齐到 active。"""
    _qapp()
    bar = QWidget()
    layout = QHBoxLayout(bar)
    layout.setContentsMargins(0, 0, 0, 0)
    layout.setSpacing(0)
    t0 = QWidget(bar)
    t1 = QWidget(bar)
    layout.addWidget(t0)
    layout.addWidget(t1)

    manager = SimpleNamespace(
        tab_container=bar,
        tabs=[t0, t1],
        active_tab_index=1,
        add_tab_btn=None,
    )
    chrome = WorkspaceTabSlideChrome()
    chrome.attach(manager)
    assert chrome._index == 1

    t0.setFixedSize(100, 28)
    t1.setFixedSize(100, 28)
    bar.resize(220, 28)
    bar.show()
    _qapp().processEvents()

    g = chrome._indicator.geometry()
    assert chrome._indicator.isVisible()
    assert g.x() == t1.geometry().x() + 1
    chrome.cleanup()
