from collections import deque

from PyQt6.QtWidgets import (
    QWidget,
    QLabel,
    QVBoxLayout,
    QApplication,
)
from PyQt6.QtCore import (
    Qt,
    QTimer,
    QPropertyAnimation,
    QPoint,
    QEasingCurve,
    QParallelAnimationGroup,
)
from PyQt6.QtGui import QShortcut, QKeySequence
from utils.logger import global_logger
import time

STATUS_STYLES = {
    "success": """
        QWidget {
            background: rgba(26, 188, 156, 0.9);
            border-radius: 6px;
        }
    """,
    "error": """
        QWidget {
            background: rgba(252, 92, 101, 0.9);
            border-radius: 6px;
        }
    """,
    "warning": """
        QWidget {
            background: rgba(241, 196, 15, 0.9);
            border-radius: 6px;
        }
    """,
    "info": """
        QWidget {
            background: rgba(52, 152, 219, 0.9);
            border-radius: 6px;
        }
    """,
    "default": """
        QWidget {
            background: rgba(0, 0, 0, 0.8);
            border-radius: 6px;
        }
    """,
}

VALID_STATUSES = frozenset({"default", "success", "error", "warning", "info"})

PENDING_MAXLEN = 32
PENDING_FAST_DRAIN_THRESHOLD = 8
DISMISS_WATCHDOG_MS = 500


def _icon_for_status(status):
    if status == "success":
        return "✓"
    if status == "error":
        return "✗"
    if status == "warning":
        return "⚠"
    return "ℹ"


def _process_text(text, max_length=200, suffix="..."):
    if text is None or not isinstance(text, str):
        return ""
    if len(text) > max_length:
        return text[: max_length - len(suffix)] + suffix
    return text


class TooltipToast(QWidget):
    """单条悬浮提示（由 Tooltip 堆栈管理器创建与定位）。"""

    def __init__(
        self,
        manager,
        text,
        status="default",
        duration=None,
        custom_style=None,
        match_signature=None,
        dedupe_key=None,
    ):
        super().__init__(None)
        self._manager = manager
        self._dismissing = False
        self.current_status = status
        self.max_text_length = 200
        self.text_truncation_suffix = "..."
        self._base_text = text if isinstance(text, str) else ""
        self._repeat_count = 1
        self._dedupe_key = dedupe_key
        self._match_signature = match_signature

        self.setWindowFlags(Qt.WindowType.ToolTip | Qt.WindowType.FramelessWindowHint)
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        self.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating)
        self.setMinimumSize(350, 75)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(15, 12, 15, 12)
        layout.setSpacing(0)

        self.label = QLabel(self)
        self.label.setStyleSheet(
            "color: white; font-size: 14px; font-weight: 500; padding-left: 10px;"
        )
        self.label.setAlignment(Qt.AlignmentFlag.AlignVCenter)
        self.label.setWordWrap(True)
        self.label.setMinimumWidth(300)
        self.label.setTextFormat(Qt.TextFormat.PlainText)
        layout.addWidget(self.label, 0, Qt.AlignmentFlag.AlignLeft)

        self._apply_status(status, custom_style)
        self.refresh_display()
        self.adjustSize()

        self._anim_group = None
        self._fade_out_callback = None

        self._hide_timer = QTimer(self)
        self._hide_timer.setSingleShot(True)
        self._hide_timer.timeout.connect(self._on_auto_hide)

        hide_ms = duration if duration is not None else manager.auto_hide_duration
        self._hide_timer.start(hide_ms)

    def refresh_display(self):
        icon = _icon_for_status(self.current_status)
        processed = _process_text(
            self._base_text, self.max_text_length, self.text_truncation_suffix
        )
        suffix = f" (×{self._repeat_count})" if self._repeat_count > 1 else ""
        self.label.setText(f"{icon} {processed}{suffix}")

    def bump_repeat(self, text, duration=None):
        self._repeat_count += 1
        if text:
            self._base_text = text
        self.refresh_display()
        self.adjustSize()
        hide_ms = duration if duration is not None else self._manager.auto_hide_duration
        self._hide_timer.start(hide_ms)

    def _apply_status(self, status, custom_style=None):
        if custom_style:
            try:
                self.setStyleSheet(custom_style)
                return
            except Exception as e:
                global_logger.error(f"Error applying custom style: {e}")
        style = STATUS_STYLES.get(status, STATUS_STYLES["default"])
        self.setStyleSheet(style)

    def _on_auto_hide(self):
        if self._manager is not None:
            animate = self._manager._should_animate()
            self._manager._dismiss_toast(self, animate=animate)

    @staticmethod
    def _safe_stop_qobject(obj):
        """安全停止 Qt 动画对象，避免对已 DeleteWhenStopped 销毁的 C++ 对象调用 stop()。"""
        if obj is None:
            return
        try:
            import sip
            if sip.isdeleted(obj):
                return
        except ImportError:
            pass
        try:
            obj.stop()
            obj.deleteLater()
        except RuntimeError:
            pass

    def _stop_animations(self):
        group = self._anim_group
        self._anim_group = None
        self._safe_stop_qobject(group)

    def _run_parallel(self, anims, on_finished=None):
        self._stop_animations()
        group = QParallelAnimationGroup(self)
        for anim in anims:
            group.addAnimation(anim)
        self._anim_group = group
        group.finished.connect(self._clear_anim_group)
        if on_finished is not None:
            group.finished.connect(on_finished)
        group.start()

    def _clear_anim_group(self):
        """动画正常结束后的清理（仅 deleteLater，不 stop）。"""
        group = self._anim_group
        self._anim_group = None
        if group is None:
            return
        try:
            import sip
            if sip.isdeleted(group):
                return
        except ImportError:
            pass
        try:
            group.deleteLater()
        except RuntimeError:
            pass

    def fade_in_at(self, target_pos: QPoint):
        """自下方轻微滑入并淡入（瀑布栈底新条）。"""
        mgr = self._manager
        if not mgr._should_animate():
            self.move(target_pos)
            self.setWindowOpacity(1)
            return

        offset = mgr.slide_enter_offset
        start_pos = QPoint(target_pos.x(), target_pos.y() + offset)
        self.move(start_pos)
        self.setWindowOpacity(0)

        opacity = QPropertyAnimation(self, b"windowOpacity")
        opacity.setDuration(mgr.animation_duration_enter)
        opacity.setEasingCurve(QEasingCurve.Type.OutCubic)
        opacity.setStartValue(0.0)
        opacity.setEndValue(1.0)

        pos = QPropertyAnimation(self, b"pos")
        pos.setDuration(mgr.animation_duration_enter)
        pos.setEasingCurve(QEasingCurve.Type.OutCubic)
        pos.setStartValue(start_pos)
        pos.setEndValue(target_pos)

        self._run_parallel([opacity, pos])

    def animate_to(self, target_pos: QPoint, duration=None):
        """堆叠重排时平滑移动到目标位置。"""
        mgr = self._manager
        if duration is None:
            duration = mgr.animation_duration_reflow
        current = self.pos()
        if current == target_pos:
            return
        if not mgr._should_animate():
            self.move(target_pos)
            return

        self._stop_animations()
        pos = QPropertyAnimation(self, b"pos")
        pos.setDuration(duration)
        pos.setEasingCurve(QEasingCurve.Type.OutCubic)
        pos.setStartValue(current)
        pos.setEndValue(target_pos)
        self._anim_group = pos
        pos.finished.connect(self._clear_anim_group)
        pos.start()

    def fade_out(self, callback=None):
        mgr = self._manager
        if not mgr._should_animate():
            if callback:
                callback()
            return

        self._stop_animations()
        current = max(0.0, min(1.0, float(self.windowOpacity())))
        if current <= 0.0:
            if callback:
                callback()
            return

        start_pos = self.pos()
        end_pos = QPoint(start_pos.x(), start_pos.y() - mgr.slide_exit_offset)

        opacity = QPropertyAnimation(self, b"windowOpacity")
        opacity.setDuration(mgr.animation_duration_exit)
        opacity.setEasingCurve(QEasingCurve.Type.InCubic)
        opacity.setStartValue(current)
        opacity.setEndValue(0.0)

        pos = QPropertyAnimation(self, b"pos")
        pos.setDuration(mgr.animation_duration_exit)
        pos.setEasingCurve(QEasingCurve.Type.InCubic)
        pos.setStartValue(start_pos)
        pos.setEndValue(end_pos)

        self._fade_out_callback = callback
        self._run_parallel([opacity, pos], on_finished=self._on_fade_out_finished)

    def _on_fade_out_finished(self):
        self._anim_group = None
        cb = self._fade_out_callback
        self._fade_out_callback = None
        if cb:
            cb()

    def request_dismiss(self, animate=True):
        if self._manager is not None:
            self._manager._dismiss_toast(self, animate=animate)

    def update_text(self, text):
        self._base_text = text if isinstance(text, str) else ""
        self._repeat_count = 1
        self.refresh_display()
        self.adjustSize()

    def set_status(self, status, custom_style=None):
        if status not in VALID_STATUSES:
            status = "default"
        self.current_status = status
        self._apply_status(status, custom_style)


class Tooltip(QWidget):
    """悬浮提示堆栈管理器：最多 5 条垂直瀑布展示，新消息在下方。"""

    POS_TOP_RIGHT = "top_right"
    POS_TOP_LEFT = "top_left"
    POS_BOTTOM_RIGHT = "bottom_right"
    POS_BOTTOM_LEFT = "bottom_left"
    POS_CENTER = "center"
    POS_TOP_CENTER = "top_center"
    POS_BOTTOM_CENTER = "bottom_center"

    def __init__(self, parent=None, auto_hide_duration=3000):
        super().__init__(parent)
        self.setAttribute(Qt.WidgetAttribute.WA_DontShowOnScreen, True)

        self.auto_hide_duration = auto_hide_duration
        self.default_position = self.POS_TOP_RIGHT
        self.custom_style = None
        self.current_status = "default"

        self.max_visible_toasts = 5
        self.stack_gap = 8
        self._toasts = []
        self._pending = deque(maxlen=PENDING_MAXLEN)
        self._pending_index = {}
        self._processing_pending = False
        self._drain_fast_mode = False
        self._pending_drain_fast_active = False

        self._pending_timer = QTimer(self)
        self._pending_timer.setSingleShot(True)
        self._pending_timer.timeout.connect(self._process_pending)

        self._dismiss_watchdog_timer = QTimer(self)
        self._dismiss_watchdog_timer.setSingleShot(True)
        self._dismiss_watchdog_timer.timeout.connect(self._on_dismiss_watchdog)
        self._last_layout = {
            "position_type": self.POS_TOP_RIGHT,
            "offset": (0, 0),
            "within_main_window": True,
            "fixed_position": None,
        }

        self.screen_width = 1920
        self.screen_height = 1080
        self.update_screen_size()

        self._screen_listeners_connected = False
        app = QApplication.instance()
        if app is not None:
            app.screenAdded.connect(self._on_screen_configuration_changed)
            app.screenRemoved.connect(self._on_screen_configuration_changed)
            self._screen_listeners_connected = True

        self.animation_enabled = True
        self.animation_duration = 320
        self.animation_duration_enter = 320
        self.animation_duration_exit = 260
        self.animation_duration_reflow = 200
        self.slide_enter_offset = 14
        self.slide_exit_offset = 8

        self._last_display_signature = None
        self._last_display_time_ms = 0
        self.duplicate_suppress_ms = 1200

        self._reflow_timer = QTimer(self)
        self._reflow_timer.setSingleShot(True)
        self._reflow_timer.timeout.connect(self._flush_reflow)
        self._reflow_animate = False
        self._reflow_skip_toast = None

        self._burst_mode = False
        self._burst_show_times = []
        self._burst_reset_timer = QTimer(self)
        self._burst_reset_timer.setSingleShot(True)
        self._burst_reset_timer.timeout.connect(self._exit_burst_mode)

        self.max_text_length = 200
        self.text_truncation_suffix = "..."

        self._escape_shortcut = None
        if parent is not None:
            self._escape_shortcut = QShortcut(QKeySequence(Qt.Key.Key_Escape), parent)
            self._escape_shortcut.setContext(Qt.ShortcutContext.ApplicationShortcut)
            self._escape_shortcut.activated.connect(self._on_escape_shortcut)

        if parent is not None:
            parent.installEventFilter(self)

    def eventFilter(self, obj, event):
        from PyQt6.QtCore import QEvent
        if obj is self.parent() and event.type() == QEvent.Type.Resize:
            if self._toasts:
                self._schedule_reflow(animate=self._should_animate())
        return super().eventFilter(obj, event)

    def _on_escape_shortcut(self):
        if self._toasts:
            self.hide_tooltip()

    def _display_signature(self, text, status, dedupe_key=None):
        if dedupe_key:
            return (status, f"key:{dedupe_key}")
        processed = _process_text(text, self.max_text_length, self.text_truncation_suffix)
        return (status, processed)

    def _should_suppress_duplicate(self, text, status, dedupe_key=None):
        sig = self._display_signature(text, status, dedupe_key)
        if self._last_display_signature != sig:
            return False
        return (time.time() * 1000 - self._last_display_time_ms) < self.duplicate_suppress_ms

    def _record_display_signature(self, text, status, dedupe_key=None):
        self._last_display_signature = self._display_signature(text, status, dedupe_key)
        self._last_display_time_ms = time.time() * 1000

    def _note_show_burst(self):
        now = time.time() * 1000
        self._burst_show_times = [t for t in self._burst_show_times if now - t < 500]
        self._burst_show_times.append(now)
        if len(self._burst_show_times) >= 3:
            self._burst_mode = True
        self._burst_reset_timer.start(1000)

    def _exit_burst_mode(self):
        self._burst_mode = False
        self._burst_show_times.clear()

    def _has_dismissing_toast(self):
        return any(getattr(t, "_dismissing", False) for t in self._toasts)

    def _should_animate(self):
        return (
            self.animation_enabled
            and not self._burst_mode
            and not self._drain_fast_mode
        )

    def _clear_pending_queue(self):
        self._pending.clear()
        self._pending_index.clear()

    def _find_matching_toast(self, text, status, dedupe_key=None, include_dismissing=False):
        sig = self._display_signature(text, status, dedupe_key)
        for toast in self._toasts:
            if not include_dismissing and getattr(toast, "_dismissing", False):
                continue
            if toast._match_signature == sig:
                return toast
        return None

    def _find_matching_pending(self, text, status, dedupe_key=None):
        sig = self._display_signature(text, status, dedupe_key)
        return self._pending_index.get(sig)

    def _merge_pending_entry(self, text, status, duration, dedupe_key=None):
        entry = self._find_matching_pending(text, status, dedupe_key)
        if entry is not None:
            entry["count"] += 1
            entry["text"] = text
            if duration is not None:
                entry["duration"] = duration
            return True
        return False

    def _enqueue_pending(self, text, status, duration, dedupe_key=None):
        if self._merge_pending_entry(text, status, duration, dedupe_key):
            return
        sig = self._display_signature(text, status, dedupe_key)
        if len(self._pending) == self._pending.maxlen:
            evicted = self._pending[0]
            self._pending_index.pop(evicted["signature"], None)
        entry = {
            "text": text,
            "status": status,
            "duration": duration,
            "dedupe_key": dedupe_key,
            "signature": sig,
            "count": 1,
        }
        self._pending.append(entry)
        self._pending_index[sig] = entry

    def _pop_pending_head(self):
        if not self._pending:
            return None
        entry = self._pending.popleft()
        self._pending_index.pop(entry["signature"], None)
        return entry

    def _resolve_show_target(self, text, status, duration=None, dedupe_key=None):
        """
        统一 show / drain 的展示决策。
        返回: coalesce | suppress | pending_merge | enqueue | create
        """
        match = self._find_matching_toast(text, status, dedupe_key)
        if match is not None:
            return ("coalesce", match)

        if self._should_suppress_duplicate(text, status, dedupe_key):
            return ("suppress", None)

        if self._merge_pending_entry(text, status, duration, dedupe_key):
            return ("pending_merge", None)

        dismissing_match = self._find_matching_toast(
            text, status, dedupe_key, include_dismissing=True
        )
        if dismissing_match is not None and getattr(dismissing_match, "_dismissing", False):
            self._enqueue_pending(text, status, duration, dedupe_key)
            return ("pending_merge", None)

        if len(self._toasts) >= self.max_visible_toasts:
            self._enqueue_pending(text, status, duration, dedupe_key)
            return ("enqueue", None)

        return ("create", None)

    def _merge_entry_into_toast(self, toast, entry, move_to_end=True):
        toast._repeat_count += entry.get("count", 1)
        if entry.get("text"):
            toast._base_text = entry["text"]
        toast.refresh_display()
        toast.adjustSize()
        duration = entry.get("duration")
        hide_ms = duration if duration is not None else self.auto_hide_duration
        toast._hide_timer.start(hide_ms)
        if move_to_end and toast in self._toasts:
            self._toasts.remove(toast)
            self._toasts.append(toast)

    def _schedule_pending_drain(self):
        if not self._pending_timer.isActive():
            self._pending_timer.start(0)

    def _arm_dismiss_watchdog(self):
        if self._has_dismissing_toast() and not self._dismiss_watchdog_timer.isActive():
            self._dismiss_watchdog_timer.start(DISMISS_WATCHDOG_MS)

    def _on_dismiss_watchdog(self):
        if not self._has_dismissing_toast():
            return
        for toast in list(self._toasts):
            if not getattr(toast, "_dismissing", False):
                continue
            finish = getattr(toast, "_dismiss_finish", None)
            if finish is not None:
                toast._stop_animations()
                finish()
        if self._pending:
            self._schedule_pending_drain()

    def _coalesce_toast(self, toast, text, status, duration, schedule_reflow=True):
        toast.bump_repeat(text, duration)
        if toast in self._toasts:
            self._toasts.remove(toast)
            self._toasts.append(toast)
        if schedule_reflow:
            self._schedule_reflow(animate=self._should_animate())

    def _schedule_reflow(self, animate=True, skip_toast=None):
        self._reflow_animate = self._reflow_animate or (animate and self._should_animate())
        if skip_toast is not None:
            self._reflow_skip_toast = skip_toast
        if not self._reflow_timer.isActive():
            self._reflow_timer.start(0)

    def _flush_reflow(self):
        animate = self._reflow_animate and self._should_animate()
        skip = self._reflow_skip_toast
        self._reflow_animate = False
        self._reflow_skip_toast = None
        layout_cache = self._build_layout_cache()
        self._reflow_stack(animate=animate, skip_toast=skip, layout_cache=layout_cache)
        if self._pending_drain_fast_active:
            self._pending_drain_fast_active = False
            self._drain_fast_mode = False

    def _on_toast_removed(self):
        if self._pending and not self._has_dismissing_toast():
            self._schedule_pending_drain()
        elif self._toasts:
            self._schedule_reflow(animate=self._should_animate())

    def _process_pending(self):
        if self._processing_pending or not self._pending:
            return
        if self._has_dismissing_toast():
            self._arm_dismiss_watchdog()
            return

        self._processing_pending = True
        drained = 0
        use_fast = len(self._pending) >= PENDING_FAST_DRAIN_THRESHOLD
        prev_drain_fast = self._drain_fast_mode
        if use_fast:
            self._drain_fast_mode = True

        try:
            if len(self._toasts) >= self.max_visible_toasts:
                self._dismiss_toast(self._toasts[0], animate=False, notify=False)
                return

            last_enter_toast = None
            while self._pending and len(self._toasts) < self.max_visible_toasts:
                entry = self._pop_pending_head()
                if entry is None:
                    break

                match = self._find_matching_toast(
                    entry["text"],
                    entry["status"],
                    entry.get("dedupe_key"),
                )
                if match is not None:
                    self._merge_entry_into_toast(match, entry)
                    drained += 1
                    continue

                last_enter_toast = self._create_and_show_toast(
                    entry["text"],
                    entry["status"],
                    entry.get("duration"),
                    dedupe_key=entry.get("dedupe_key"),
                    initial_repeat=entry.get("count", 1),
                    schedule_reflow=False,
                )
                drained += 1

            if drained > 0:
                self._enforce_stack_screen_bounds()
                batch_fast = drained > 1 or use_fast
                if batch_fast:
                    self._drain_fast_mode = True
                    self._pending_drain_fast_active = True
                animate_reflow = self._should_animate() and not batch_fast
                self._schedule_reflow(
                    animate=animate_reflow,
                    skip_toast=last_enter_toast if animate_reflow and last_enter_toast else None,
                )
                if last_enter_toast is not None and animate_reflow:
                    layout_cache = self._build_layout_cache()
                    positions = self._compute_stack_positions(layout_cache=layout_cache)
                    if positions:
                        last_enter_toast.fade_in_at(positions[-1])
        finally:
            self._processing_pending = False
            if drained == 0:
                self._drain_fast_mode = prev_drain_fast

    def _resolve_screen(self):
        try:
            parent = self.parent()
            if isinstance(parent, QWidget):
                screen = parent.screen()
                if screen is not None:
                    return screen
            app = QApplication.instance()
            if app is not None:
                return app.primaryScreen()
        except RuntimeError:
            pass
        return None

    def _on_screen_configuration_changed(self, *_args):
        global_logger.debug("Screen configuration changed, refreshing tooltip stack layout")
        self.update_screen_size()
        if self._toasts:
            self._schedule_reflow(animate=self._should_animate())

    @staticmethod
    def _is_deleted_qt_error(exc):
        return isinstance(exc, RuntimeError) and "has been deleted" in str(exc)

    def _handle_show_error(self, exc, context):
        if self._is_deleted_qt_error(exc):
            global_logger.debug("Tooltip stack layout skipped (%s): %s", context, exc)
            return
        global_logger.error(f"Error showing tooltip{context}: {exc}")

    def update_screen_size(self):
        screen = self._resolve_screen()
        if screen is not None:
            try:
                screen_geo = screen.geometry()
                self.screen_width = screen_geo.width()
                self.screen_height = screen_geo.height()
                return
            except RuntimeError:
                pass
        self.screen_width = 1920
        self.screen_height = 1080

    def show_tooltip(
        self,
        text,
        position=None,
        position_type=None,
        offset=None,
        status="default",
        duration=None,
        within_main_window=True,
        dedupe_key=None,
    ):
        if not text or not isinstance(text, str):
            return
        if status not in VALID_STATUSES:
            status = "default"

        self._note_show_burst()

        if position_type is None:
            position_type = self.default_position
        if offset is None:
            offset = (0, 0)
        elif not isinstance(offset, (list, tuple)) or len(offset) != 2:
            offset = (0, 0)

        self._last_layout = {
            "position_type": position_type,
            "offset": offset,
            "within_main_window": within_main_window,
            "fixed_position": position,
        }

        try:
            action, payload = self._resolve_show_target(
                text, status, duration=duration, dedupe_key=dedupe_key
            )
            if action == "suppress":
                global_logger.debug("Tooltip duplicate suppressed: %s", text[:50])
                return
            if action == "coalesce":
                self._coalesce_toast(payload, text, status, duration)
                self._record_display_signature(text, status, dedupe_key)
                return
            if action in ("pending_merge", "enqueue"):
                self._record_display_signature(text, status, dedupe_key)
                self._schedule_pending_drain()
                return
            if action == "create":
                self._create_and_show_toast(
                    text, status, duration, dedupe_key=dedupe_key, initial_repeat=1
                )
                self._record_display_signature(text, status, dedupe_key)
        except Exception as e:
            self._handle_show_error(e, "")

    def _create_and_show_toast(
        self,
        text,
        status,
        duration=None,
        dedupe_key=None,
        initial_repeat=1,
        schedule_reflow=True,
    ):
        style = self.custom_style if self.custom_style else None
        signature = self._display_signature(text, status, dedupe_key)
        toast = TooltipToast(
            self,
            text,
            status,
            duration,
            style,
            match_signature=signature,
            dedupe_key=dedupe_key,
        )
        if initial_repeat > 1:
            toast._repeat_count = initial_repeat
            toast.refresh_display()
            toast.adjustSize()

        self._toasts.append(toast)
        if schedule_reflow:
            self._enforce_stack_screen_bounds()

        layout_cache = self._build_layout_cache()
        positions = self._compute_stack_positions(layout_cache=layout_cache)
        target_pos = positions[-1] if positions else QPoint(0, 0)

        use_enter_anim = self._should_animate()
        if use_enter_anim:
            toast.move(
                QPoint(
                    target_pos.x(),
                    target_pos.y() + self.slide_enter_offset,
                )
            )
            toast.setWindowOpacity(0)
        else:
            toast.move(target_pos)
            toast.setWindowOpacity(1)

        toast.show()
        if schedule_reflow:
            self._schedule_reflow(
                animate=use_enter_anim,
                skip_toast=toast if use_enter_anim else None,
            )
            if use_enter_anim:
                toast.fade_in_at(target_pos)
        return toast

    def _dismiss_toast(self, toast, animate=True, notify=True):
        _ = notify
        if toast not in self._toasts or getattr(toast, "_dismissing", False):
            return
        if self._burst_mode or self._drain_fast_mode:
            animate = False
        toast._dismissing = True
        toast._hide_timer.stop()

        def finish():
            toast._dismiss_finish = None
            toast._manager = None
            if toast in self._toasts:
                self._toasts.remove(toast)
            try:
                toast.hide()
            except RuntimeError:
                pass
            toast.deleteLater()
            if not self._has_dismissing_toast() and self._dismiss_watchdog_timer.isActive():
                self._dismiss_watchdog_timer.stop()
            self._on_toast_removed()

        toast._dismiss_finish = finish
        self._arm_dismiss_watchdog()

        if animate and self._should_animate():
            toast.fade_out(finish)
        else:
            finish()

    def _stack_layout_context(self, within_main_window):
        self.update_screen_size()
        main_window_geo = None
        if within_main_window:
            main_window = self.parent() or QApplication.activeWindow()
            if main_window:
                main_window_geo = main_window.geometry()

        available_geo = None
        screen = self._resolve_screen()
        if screen is not None:
            try:
                available_geo = screen.availableGeometry()
            except RuntimeError:
                pass
        available_width = available_geo.width() if available_geo else self.screen_width
        available_height = available_geo.height() if available_geo else self.screen_height
        available_x = available_geo.x() if available_geo else 0
        available_y = available_geo.y() if available_geo else 0
        return main_window_geo, available_x, available_y, available_width, available_height

    def _reference_stack_width(self):
        if not self._toasts:
            return 350
        return max(t.width() for t in self._toasts)

    def _build_layout_cache(self):
        layout = self._last_layout
        within = layout["within_main_window"]
        main_window_geo, av_x, av_y, av_w, av_h = self._stack_layout_context(within)
        ref_w = self._reference_stack_width()
        ref_h = 75
        if layout["fixed_position"] is not None:
            pos = layout["fixed_position"]
            anchor_x, anchor_y = pos.x(), pos.y()
        else:
            pos = self.calculate_position(
                layout["position_type"],
                layout["offset"],
                within,
                ref_w,
                ref_h,
            )
            anchor_x, anchor_y = pos.x(), pos.y()
        return {
            "within": within,
            "main_window_geo": main_window_geo,
            "av_x": av_x,
            "av_y": av_y,
            "av_w": av_w,
            "av_h": av_h,
            "anchor_x": anchor_x,
            "anchor_y": anchor_y,
            "ref_w": ref_w,
        }

    def _compute_anchor_top_left(self, ref_w=None):
        layout = self._last_layout
        within = layout["within_main_window"]
        if ref_w is None:
            ref_w = self._reference_stack_width()
        ref_h = 75

        if layout["fixed_position"] is not None:
            pos = layout["fixed_position"]
            return pos.x(), pos.y()

        pos = self.calculate_position(
            layout["position_type"],
            layout["offset"],
            within,
            ref_w,
            ref_h,
        )
        return pos.x(), pos.y()

    def _compute_stack_positions(self, layout_cache=None):
        """计算堆栈中每条 toast 的目标位置（上→下）。"""
        if not self._toasts:
            return []
        if layout_cache is None:
            layout_cache = self._build_layout_cache()

        main_window_geo = layout_cache["main_window_geo"]
        av_x = layout_cache["av_x"]
        av_y = layout_cache["av_y"]
        av_w = layout_cache["av_w"]
        av_h = layout_cache["av_h"]
        anchor_x = layout_cache["anchor_x"]
        anchor_y = layout_cache["anchor_y"]
        ref_w = layout_cache["ref_w"]

        positions = []
        y = anchor_y
        for toast in self._toasts:
            w, h = toast.width(), toast.height()
            x = anchor_x + (ref_w - w)
            x, y = self._check_boundaries(
                x, y, w, h, main_window_geo, av_x, av_y, av_w, av_h
            )
            positions.append(QPoint(x, y))
            y += h + self.stack_gap
        return positions

    def _reflow_stack(self, animate=False, skip_toast=None, layout_cache=None):
        if not self._toasts:
            return
        try:
            positions = self._compute_stack_positions(layout_cache=layout_cache)
            use_animate = animate and self._should_animate()
            for toast, target in zip(self._toasts, positions):
                if toast is skip_toast or getattr(toast, "_dismissing", False):
                    continue
                if use_animate:
                    toast.animate_to(target)
                else:
                    toast._stop_animations()
                    toast.move(target)
        except Exception as e:
            self._handle_show_error(e, " (reflow)")

    def _enforce_stack_screen_bounds(self):
        layout = self._last_layout
        within = layout["within_main_window"]
        dismissed_any = False
        while len(self._toasts) > 1:
            main_window_geo, av_x, av_y, av_w, av_h = self._stack_layout_context(within)
            anchor_x, anchor_y = self._compute_anchor_top_left()
            y = anchor_y
            bottom = anchor_y
            for toast in self._toasts:
                bottom = y + toast.height()
                y = bottom + self.stack_gap
            limit_bottom = (
                main_window_geo.y() + main_window_geo.height() - 5
                if main_window_geo
                else av_y + av_h - 5
            )
            if bottom <= limit_bottom:
                break
            self._dismiss_toast(self._toasts[0], animate=False, notify=False)
            dismissed_any = True
        if dismissed_any:
            self._schedule_reflow(animate=self._should_animate())

    def calculate_position(
        self, position_type=None, offset=None, within_main_window=False, width=350, height=75
    ):
        if position_type is None:
            position_type = self.default_position
        if offset is None:
            offset = (0, 0)
        elif not isinstance(offset, (list, tuple)) or len(offset) != 2:
            offset = (0, 0)

        main_window_geo, available_x, available_y, available_width, available_height = (
            self._stack_layout_context(within_main_window)
        )

        x, y = self._calculate_position_by_type(
            position_type,
            width,
            height,
            main_window_geo,
            available_x,
            available_y,
            available_width,
            available_height,
        )
        x += offset[0]
        y += offset[1]
        x, y = self._check_boundaries(
            x, y, width, height, main_window_geo,
            available_x, available_y, available_width, available_height,
        )
        return QPoint(x, y)

    def _calculate_position_by_type(
        self, position_type, width, height, main_window_geo, available_x, available_y, available_width, available_height
    ):
        if self.parent() is not None:
            return self._calculate_position_with_parent(position_type, width, height)
        return self._calculate_position_without_parent(
            position_type, width, height, main_window_geo,
            available_x, available_y, available_width, available_height,
        )

    def _calculate_position_with_parent(self, position_type, width, height):
        parent = self.parent()
        if position_type == self.POS_TOP_RIGHT:
            parent_global = parent.mapToGlobal(parent.rect().topRight())
            return parent_global.x() - width + 15, parent_global.y() + 60
        if position_type == self.POS_TOP_LEFT:
            parent_global = parent.mapToGlobal(parent.rect().topLeft())
            return parent_global.x() + 15, parent_global.y() + 60
        if position_type == self.POS_BOTTOM_RIGHT:
            parent_global = parent.mapToGlobal(parent.rect().bottomRight())
            return parent_global.x() - width + 15, parent_global.y() - height - 15
        if position_type == self.POS_BOTTOM_LEFT:
            parent_global = parent.mapToGlobal(parent.rect().bottomLeft())
            return parent_global.x() + 15, parent_global.y() - height - 15
        parent_global = parent.mapToGlobal(parent.rect().topRight())
        return parent_global.x() - width - 15, parent_global.y() + 60

    def _calculate_position_without_parent(
        self, position_type, width, height, main_window_geo, available_x, available_y, available_width, available_height
    ):
        if position_type == self.POS_TOP_RIGHT:
            if main_window_geo:
                return main_window_geo.x() + main_window_geo.width() - width - 15, main_window_geo.y() + 60
            return available_x + available_width - width - 15, available_y + 60
        if position_type == self.POS_TOP_LEFT:
            if main_window_geo:
                return main_window_geo.x() + 15, main_window_geo.y() + 60
            return available_x + 15, available_y + 60
        if position_type == self.POS_BOTTOM_RIGHT:
            if main_window_geo:
                return (
                    main_window_geo.x() + main_window_geo.width() - width - 15,
                    main_window_geo.y() + main_window_geo.height() - height - 15,
                )
            return available_x + available_width - width - 15, available_y + available_height - height - 15
        if position_type == self.POS_BOTTOM_LEFT:
            if main_window_geo:
                return (
                    main_window_geo.x() + 15,
                    main_window_geo.y() + main_window_geo.height() - height - 15,
                )
            return available_x + 15, available_y + available_height - height - 15
        if position_type == self.POS_CENTER:
            if main_window_geo:
                return (
                    main_window_geo.x() + (main_window_geo.width() - width) // 2,
                    main_window_geo.y() + (main_window_geo.height() - height) // 2,
                )
            return (
                available_x + (available_width - width) // 2,
                available_y + (available_height - height) // 2,
            )
        if position_type == self.POS_TOP_CENTER:
            if main_window_geo:
                return main_window_geo.x() + (main_window_geo.width() - width) // 2, main_window_geo.y() + 60
            return available_x + (available_width - width) // 2, available_y + 60
        if position_type == self.POS_BOTTOM_CENTER:
            if main_window_geo:
                return (
                    main_window_geo.x() + (main_window_geo.width() - width) // 2,
                    main_window_geo.y() + main_window_geo.height() - height - 15,
                )
            return available_x + (available_width - width) // 2, available_y + available_height - height - 15
        if main_window_geo:
            return main_window_geo.x() + main_window_geo.width() - width - 15, main_window_geo.y() + 60
        return available_x + available_width - width - 15, available_y + 60

    def _check_boundaries(self, x, y, width, height, main_window_geo, available_x, available_y, available_width, available_height):
        if main_window_geo:
            x = max(main_window_geo.x() + 5, min(x, main_window_geo.x() + main_window_geo.width() - width - 5))
            y = max(main_window_geo.y() + 5, min(y, main_window_geo.y() + main_window_geo.height() - height - 5))
        else:
            x = max(available_x + 5, min(x, available_x + available_width - width - 5))
            y = max(available_y + 5, min(y, available_y + available_height - height - 5))
        return x, y

    def set_status(self, status):
        if status not in VALID_STATUSES:
            status = "default"
        self.current_status = status
        if self._toasts:
            self._toasts[-1].set_status(status, self.custom_style)

    def hide_tooltip(self):
        self._clear_pending_queue()
        if self._pending_timer.isActive():
            self._pending_timer.stop()
        if self._reflow_timer.isActive():
            self._reflow_timer.stop()
        if self._dismiss_watchdog_timer.isActive():
            self._dismiss_watchdog_timer.stop()
        self._reflow_animate = False
        self._processing_pending = False
        self._drain_fast_mode = False
        self._pending_drain_fast_active = False
        self._last_display_signature = None
        self._last_display_time_ms = 0

        toasts = list(self._toasts)
        self._toasts.clear()
        for toast in toasts:
            toast._hide_timer.stop()
            toast._stop_animations()
            toast._dismissing = True
            toast._manager = None
            try:
                toast.hide()
            except RuntimeError:
                pass
            toast.deleteLater()

    def cleanup(self):
        try:
            self._clear_pending_queue()
            if self._pending_timer.isActive():
                self._pending_timer.stop()
            if self._reflow_timer.isActive():
                self._reflow_timer.stop()
            if self._dismiss_watchdog_timer.isActive():
                self._dismiss_watchdog_timer.stop()
            self._reflow_animate = False
            self._processing_pending = False
            self._drain_fast_mode = False
            self._pending_drain_fast_active = False
            if self._burst_reset_timer.isActive():
                self._burst_reset_timer.stop()
            self._burst_mode = False
            self._burst_show_times.clear()

            if self._escape_shortcut is not None:
                self._escape_shortcut.setEnabled(False)
                self._escape_shortcut.deleteLater()
                self._escape_shortcut = None

            parent = self.parent()
            if parent is not None:
                try:
                    parent.removeEventFilter(self)
                except RuntimeError:
                    pass

            if self._screen_listeners_connected:
                app = QApplication.instance()
                if app is not None:
                    try:
                        app.screenAdded.disconnect(self._on_screen_configuration_changed)
                    except TypeError:
                        pass
                    try:
                        app.screenRemoved.disconnect(self._on_screen_configuration_changed)
                    except TypeError:
                        pass
                self._screen_listeners_connected = False

            for toast in list(self._toasts):
                toast._hide_timer.stop()
                toast._stop_animations()
                toast._manager = None
                try:
                    toast.hide()
                except RuntimeError:
                    pass
                toast.deleteLater()
            self._toasts.clear()
        except Exception:
            pass
