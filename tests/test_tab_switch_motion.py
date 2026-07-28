"""工作区 Tab 壳层淡入：开关 / 取消 / 同步状态不变。"""

from __future__ import annotations

import sys
from unittest.mock import MagicMock

from PyQt6.QtCore import QCoreApplication
from PyQt6.QtWidgets import QApplication, QWidget

from utils.tab_page_switcher import TabPageSwitcher
from utils import ui_motion


_APP = None


def _qapp() -> QApplication:
    global _APP
    _APP = QApplication.instance() or QApplication(sys.argv)
    return _APP


def _reset_motion(monkeypatch, enabled: bool = True):
    ui_motion.reset_tab_switch_burst()
    ui_motion.invalidate_motion_pref_cache()
    monkeypatch.setattr(ui_motion, "motion_enabled", lambda: enabled)


def test_motion_duration_token():
    from utils.design_tokens import motion_duration

    assert motion_duration("tab") == 160


def test_should_animate_skips_first_create(monkeypatch):
    _reset_motion(monkeypatch, enabled=True)
    ui_motion.note_tab_switch_burst()
    assert (
        ui_motion.should_animate_tab_present(already_created=False, page_data={})
        is False
    )


def test_should_animate_skips_when_disabled(monkeypatch):
    _reset_motion(monkeypatch, enabled=False)
    ui_motion.note_tab_switch_burst()
    assert (
        ui_motion.should_animate_tab_present(
            already_created=True, page_data={"pages_created": True}
        )
        is False
    )


def test_should_animate_allows_created_tab(monkeypatch):
    _reset_motion(monkeypatch, enabled=True)
    ui_motion.note_tab_switch_burst()
    assert (
        ui_motion.should_animate_tab_present(
            already_created=True, page_data={"pages_created": True}
        )
        is True
    )


def test_burst_skips_after_three_switches(monkeypatch):
    _reset_motion(monkeypatch, enabled=True)
    assert ui_motion.note_tab_switch_burst() is False
    assert ui_motion.note_tab_switch_burst() is False
    assert ui_motion.note_tab_switch_burst() is True
    assert ui_motion.is_tab_switch_burst() is True
    assert (
        ui_motion.should_animate_tab_present(already_created=True, page_data={})
        is False
    )


def test_fade_in_and_cancel_clears_effect(monkeypatch):
    _qapp()
    _reset_motion(monkeypatch, enabled=True)
    owner = QWidget()
    shell = QWidget(owner)
    anim = ui_motion.fade_in_widget(shell, owner=owner, duration_ms=200)
    assert anim is not None
    assert shell.graphicsEffect() is not None
    ui_motion.cancel_running(owner)
    assert shell.graphicsEffect() is None


def test_fade_in_finished_removes_effect(monkeypatch):
    _qapp()
    _reset_motion(monkeypatch, enabled=True)
    owner = QWidget()
    shell = QWidget(owner)
    done = []
    anim = ui_motion.fade_in_widget(
        shell, owner=owner, duration_ms=1, on_done=lambda: done.append(1)
    )
    assert anim is not None
    # 推进事件循环直到动画结束
    for _ in range(50):
        QCoreApplication.processEvents()
        if done:
            break
        anim.currentTime()  # touch
        if anim.state() == anim.State.Stopped:
            QCoreApplication.processEvents()
            break
    # 强制 stop+finish 路径：若仍在跑则 setCurrentTime
    if not done:
        anim.setCurrentTime(anim.duration())
        QCoreApplication.processEvents()
    assert done == [1]
    assert shell.graphicsEffect() is None


def _make_parent(tab_count: int = 2):
    parent = MagicMock()
    parent.active_tab_index = 0
    parent.tab_pages = []
    parent.page_layout = MagicMock()
    containers = []
    for i in range(tab_count):
        c = QWidget()
        containers.append(c)
        parent.tab_pages.append(
            {
                "title": f"tab{i}",
                "pages_created": True,
                "tab_container": c,
                "tab_container_in_layout": True,
                "mqtt_page": MagicMock(),
                "other_page": MagicMock(),
                "is_mqtt_config_showing": False,
                "is_loading": False,
            }
        )
    parent.update_tab_style = MagicMock()
    parent.update_add_tab_button_visibility = MagicMock()
    parent.save_tab_state = MagicMock()
    parent.tab_changed = MagicMock()
    parent.main_window = None
    return parent, containers


def test_on_tab_clicked_keeps_sync_state_and_may_animate(monkeypatch):
    _qapp()
    _reset_motion(monkeypatch, enabled=True)
    monkeypatch.setattr("utils.qt_main_thread.defer_on_main_thread", lambda fn: None)
    monkeypatch.setattr("utils.tab_device_migrator.schedule_tab_migrate", lambda title: None)

    parent, containers = _make_parent(2)
    creator = MagicMock()
    switcher = TabPageSwitcher(tab_page_creator=creator)
    fade_calls = []

    def _fade(widget, owner=None, **kwargs):
        fade_calls.append(widget)
        return None

    monkeypatch.setattr(ui_motion, "fade_in_widget", _fade)
    # 重新绑定 show_tab_container 内部 import 路径：直接 patch 模块函数即可
    monkeypatch.setattr("utils.ui_motion.fade_in_widget", _fade)

    switcher.on_tab_clicked(1, parent)

    assert parent.active_tab_index == 1
    creator.create_pages_for_tab.assert_called_once_with(1, parent)
    parent.tab_changed.emit.assert_called_once_with("tab1")
    assert not containers[0].isVisible()
    assert containers[1].isVisible()
    assert fade_calls == [containers[1]]


def test_on_tab_clicked_same_index_noop(monkeypatch):
    _qapp()
    _reset_motion(monkeypatch, enabled=True)
    parent, _ = _make_parent(2)
    creator = MagicMock()
    switcher = TabPageSwitcher(tab_page_creator=creator)
    switcher.on_tab_clicked(0, parent)
    creator.create_pages_for_tab.assert_not_called()
    parent.tab_changed.emit.assert_not_called()


def test_on_tab_clicked_skips_fade_when_motion_off(monkeypatch):
    _qapp()
    _reset_motion(monkeypatch, enabled=False)
    monkeypatch.setattr("utils.qt_main_thread.defer_on_main_thread", lambda fn: None)
    monkeypatch.setattr("utils.tab_device_migrator.schedule_tab_migrate", lambda title: None)

    parent, containers = _make_parent(2)
    creator = MagicMock()
    switcher = TabPageSwitcher(tab_page_creator=creator)
    fade_calls = []
    monkeypatch.setattr(
        "utils.ui_motion.fade_in_widget",
        lambda *a, **k: fade_calls.append(1),
    )

    switcher.on_tab_clicked(1, parent)

    assert parent.active_tab_index == 1
    parent.tab_changed.emit.assert_called_once_with("tab1")
    assert containers[1].isVisible()
    assert fade_calls == []


def test_theme_save_preserves_ui_motion(tmp_path, monkeypatch):
    pref = tmp_path / "app_preferences.json"
    pref.write_text(
        '{"theme_preference": "light", "ui_motion": "off"}',
        encoding="utf-8",
    )
    monkeypatch.setattr(
        "utils.app_theme_manager._config_path", lambda: str(pref)
    )
    from utils.app_theme_manager import AppThemeManager

    mgr = AppThemeManager()
    mgr._preference = "dark"
    mgr.save_preference()
    import json

    data = json.loads(pref.read_text(encoding="utf-8"))
    assert data["theme_preference"] == "dark"
    assert data["ui_motion"] == "off"
