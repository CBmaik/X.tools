"""小泰自主打招呼与智能巡检（悬浮话术）。"""

from __future__ import annotations

from datetime import datetime
from typing import Any

from PyQt6.QtCore import QObject, QTimer

from components.common.ui_debounce import UiDebounceTimer

from components.ai.xiaotai_greeting import pick_greeting
from components.ai.xiaotai_insight_engine import (
    ChangeKind,
    XiaotaiSituation,
    capture_situation_ui_snapshot,
    compare_situations,
    generate_change_report,
    load_autonomous_state,
    load_last_signature,
    persist_situation_snapshot,
    save_autonomous_state,
    should_speak_periodic_patrol,
    situation_signature,
    situation_worth_speaking,
)
from components.ai.xiaotai_situation_async import SituationBuildAsync
from components.common.xiaotai_bubble_timing import BubbleImportance, classify_speech_importance
from components.common.xiaotai_speech_bubble import (
    hide_xiaotai_hover_bubble,
    hide_xiaotai_speech,
    show_xiaotai_speech,
)


class XiaotaiAutonomousController(QObject):
    """启动打招呼、监听数据变化并按需智能巡检。"""

    GREET_DELAY_MS = 2800
    MONITOR_INTERVAL_MS = 5 * 60 * 1000
    MONITOR_INTERVAL_STABLE_MS = 12 * 60 * 1000
    CHANGE_DEBOUNCE_MS = 1800

    def __init__(self, host: Any) -> None:
        super().__init__(host)
        self.host = host
        self._greeted = False
        self._stable_cycles = 0
        self._state = load_autonomous_state()
        self._situation_async = SituationBuildAsync(parent=self)
        self._situation_async.situation_built.connect(self._on_situation_built)

        self._greet_timer = QTimer(self)
        self._greet_timer.setSingleShot(True)
        self._greet_timer.timeout.connect(self._do_greet)

        self._monitor_timer = QTimer(self)
        self._monitor_timer.timeout.connect(self._do_periodic_check)

        self._change_debounce = UiDebounceTimer(
            self,
            self._do_debounced_change_report,
            delay_ms=self.CHANGE_DEBOUNCE_MS,
        )

    def start(self) -> None:
        self._greet_timer.start(self.GREET_DELAY_MS)
        self._monitor_timer.start(self.MONITOR_INTERVAL_MS)

    def stop(self) -> None:
        self._greet_timer.stop()
        self._monitor_timer.stop()
        self._change_debounce.cancel()
        hide_xiaotai_speech(restore_hover=False)
        hide_xiaotai_hover_bubble()

    def on_chat_opened(self) -> None:
        hide_xiaotai_speech(restore_hover=False)
        hide_xiaotai_hover_bubble()

    def on_alm_data_changed(self) -> None:
        """ALM 刷新后防抖汇报，避免连续刷新打断气泡。"""
        if not self._can_speak():
            return
        self._change_debounce.schedule()

    def _can_speak(self) -> bool:
        host = self.host
        if host is None:
            return False
        icon = getattr(host, "ai_floating_icon", None)
        if icon is None:
            return False
        try:
            if hasattr(icon, "is_alive") and not icon.is_alive():
                return False
            if not icon.isVisible():
                return False
            if getattr(icon, "_dragging", False):
                return False
            if not icon.is_desktop_floating() and (
                not host.isVisible() or host.isMinimized()
            ):
                return False
        except RuntimeError:
            return False
        chat = getattr(host, "_xiaotai_chat", None)
        if chat is not None and chat.is_open:
            return False
        return True

    def _importance_for_change(self, kind: ChangeKind) -> BubbleImportance:
        if kind == ChangeKind.ALERT:
            return BubbleImportance.ALERT
        if kind == ChangeKind.MAJOR:
            return BubbleImportance.NOTICE
        if kind == ChangeKind.MODERATE:
            return BubbleImportance.INFORMATIONAL
        return BubbleImportance.ROUTINE

    def _record_spoken(self, situation_signature_dict: dict[str, Any]) -> None:
        self._state["last_spoken_at"] = datetime.now().isoformat(timespec="seconds")
        self._state["last_signature"] = situation_signature_dict
        save_autonomous_state(self._state)

    def _show_bubble(
        self,
        text: str,
        *,
        importance: BubbleImportance | None = None,
        situation_signature_dict: dict[str, Any] | None = None,
    ) -> None:
        if not self._can_speak():
            return
        icon = getattr(self.host, "ai_floating_icon", None)
        if icon is None:
            return
        try:
            show_xiaotai_speech(icon, text, importance=importance)
        except RuntimeError:
            return
        if situation_signature_dict is not None:
            self._record_spoken(situation_signature_dict)

    def _adjust_monitor_interval(self) -> None:
        interval = (
            self.MONITOR_INTERVAL_STABLE_MS
            if self._stable_cycles >= 3
            else self.MONITOR_INTERVAL_MS
        )
        if self._monitor_timer.interval() != interval:
            self._monitor_timer.setInterval(interval)

    def _schedule_situation(self, mode: str) -> None:
        if not self._can_speak() and mode != "greet":
            return
        if mode == "greet" and (self._greeted or not self._can_speak()):
            return
        snapshot = capture_situation_ui_snapshot(self.host)
        self._situation_async.build(mode, snapshot)

    def _do_greet(self) -> None:
        self._schedule_situation("greet")

    def _do_debounced_change_report(self) -> None:
        self._schedule_situation("change")

    def _do_periodic_check(self) -> None:
        self._schedule_situation("periodic")

    def _on_situation_built(self, mode: str, situation: object) -> None:
        if not isinstance(situation, XiaotaiSituation):
            return
        if mode == "greet":
            self._handle_greet_situation(situation)
        elif mode == "change":
            self._handle_change_situation(situation)
        elif mode == "periodic":
            self._handle_periodic_situation(situation)

    def _handle_greet_situation(self, situation: XiaotaiSituation) -> None:
        if self._greeted or not self._can_speak():
            return
        self._greeted = True
        sig = situation_signature(situation)
        persist_situation_snapshot(situation, self._state)
        self._state = load_autonomous_state()

        if not situation_worth_speaking(situation):
            return

        greeting = pick_greeting(self.host)
        self._show_bubble(
            greeting,
            importance=classify_speech_importance(greeting),
            situation_signature_dict=sig,
        )

    def _handle_change_situation(self, situation: XiaotaiSituation) -> None:
        if not self._can_speak():
            return
        previous = load_last_signature(self._state)
        change = compare_situations(previous, situation)
        sig = situation_signature(situation)

        if change.kind == ChangeKind.NONE:
            self._stable_cycles += 1
            persist_situation_snapshot(situation, self._state)
            self._state = load_autonomous_state()
            self._adjust_monitor_interval()
            return

        self._stable_cycles = 0
        if change.kind == ChangeKind.MINOR:
            persist_situation_snapshot(situation, self._state)
            self._state = load_autonomous_state()
            self._adjust_monitor_interval()
            return

        if change.kind not in {ChangeKind.ALERT, ChangeKind.MAJOR}:
            persist_situation_snapshot(situation, self._state)
            self._state = load_autonomous_state()
            self._adjust_monitor_interval()
            return

        report = generate_change_report(situation, change)
        if not report.strip():
            persist_situation_snapshot(situation, self._state)
            self._state = load_autonomous_state()
            self._adjust_monitor_interval()
            return

        self._show_bubble(
            report,
            importance=self._importance_for_change(change.kind),
            situation_signature_dict=sig,
        )
        persist_situation_snapshot(situation, self._state)
        self._state = load_autonomous_state()
        self._adjust_monitor_interval()

    def _handle_periodic_situation(self, situation: XiaotaiSituation) -> None:
        if not self._can_speak():
            return

        previous = load_last_signature(self._state)
        change = compare_situations(previous, situation)

        if change.kind != ChangeKind.NONE:
            self._stable_cycles = 0
            if change.kind in {ChangeKind.ALERT, ChangeKind.MAJOR}:
                report = generate_change_report(situation, change)
                if report.strip():
                    sig = situation_signature(situation)
                    self._show_bubble(
                        report,
                        importance=self._importance_for_change(change.kind),
                        situation_signature_dict=sig,
                    )
            persist_situation_snapshot(situation, self._state)
            self._state = load_autonomous_state()
            self._adjust_monitor_interval()
            return

        self._stable_cycles += 1

        should_speak, message = should_speak_periodic_patrol(
            situation,
            stable_cycles=self._stable_cycles,
            last_spoken_at=str(self._state.get("last_spoken_at") or "").strip() or None,
        )
        if should_speak and message:
            sig = situation_signature(situation)
            self._show_bubble(
                message,
                importance=classify_speech_importance(message),
                situation_signature_dict=sig,
            )

        persist_situation_snapshot(situation, self._state)
        self._state = load_autonomous_state()
        self._adjust_monitor_interval()
