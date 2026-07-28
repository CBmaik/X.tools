"""Startup sequencer defers post-splash work until onboarding finishes."""
from __future__ import annotations

import sys
from types import SimpleNamespace

from PyQt6.QtCore import QObject, pyqtSignal
from PyQt6.QtWidgets import QApplication

_APP = None


def _qapp() -> QApplication:
    global _APP
    _APP = QApplication.instance() or QApplication(sys.argv)
    return _APP


class _FakeOverlay(QObject):
    finished = pyqtSignal()


def test_enter_main_defers_until_onboarding_finished(monkeypatch):
    _qapp()
    from utils.startup_bootstrap import ContentBuildSequencer

    calls: list[str] = []
    overlay = _FakeOverlay()

    window = SimpleNamespace(
        _is_alive=True,
        _logger=None,
        _onboarding=overlay,
        left_container_manager=None,
        _ensure_tab_styles_applied=lambda: calls.append("styles"),
        _sync_window_chrome=lambda: calls.append("chrome"),
        _sync_mqtt_timers=lambda: calls.append("timers"),
        init_non_critical_components=lambda: calls.append("non_critical"),
        _dismiss_splash=lambda: calls.append("splash"),
        update=lambda: None,
        update_window_corner_chrome=lambda force=False: None,
        _show_onboarding_if_needed=lambda: True,
        _post_startup_tasks=[],
    )

    seq = ContentBuildSequencer(window)
    scheduled: list[tuple] = []

    def fake_single_shot(ms, cb):
        scheduled.append((ms, cb))

    monkeypatch.setattr(
        "utils.startup_bootstrap.QTimer.singleShot",
        fake_single_shot,
    )

    seq._step_enter_main_window()
    assert "splash" in calls
    for _ms, cb in list(scheduled):
        cb()
    assert "non_critical" not in calls

    scheduled.clear()
    overlay.finished.emit()
    assert any(ms == 150 for ms, _ in scheduled)
    for _ms, cb in scheduled:
        cb()
    assert "non_critical" in calls


def test_enter_main_schedules_immediately_without_onboarding(monkeypatch):
    _qapp()
    from utils.startup_bootstrap import ContentBuildSequencer

    calls: list[str] = []
    window = SimpleNamespace(
        _is_alive=True,
        _logger=None,
        left_container_manager=None,
        _ensure_tab_styles_applied=lambda: None,
        _sync_window_chrome=lambda: None,
        _sync_mqtt_timers=lambda: None,
        init_non_critical_components=lambda: calls.append("non_critical"),
        _dismiss_splash=lambda: None,
        update=lambda: None,
        update_window_corner_chrome=lambda force=False: None,
        _show_onboarding_if_needed=lambda: False,
        _post_startup_tasks=[],
    )
    seq = ContentBuildSequencer(window)
    scheduled = []

    monkeypatch.setattr(
        "utils.startup_bootstrap.QTimer.singleShot",
        lambda ms, cb: scheduled.append((ms, cb)),
    )
    seq._step_enter_main_window()
    assert any(ms == 150 for ms, _ in scheduled)
    for ms, cb in scheduled:
        if ms == 150:
            cb()
    assert "non_critical" in calls
