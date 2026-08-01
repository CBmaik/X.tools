"""测试管理对话区：QScrollArea 时间线列表（深度思考 / 步骤为真折叠控件）。"""

from __future__ import annotations

import time
from typing import Any

from PyQt6.QtCore import (
    QEasingCurve,
    QEvent,
    QPropertyAnimation,
    Qt,
    QTimer,
    pyqtSignal,
)
from PyQt6.QtWidgets import (
    QFrame,
    QGraphicsOpacityEffect,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QScrollArea,
    QSizePolicy,
    QVBoxLayout,
    QWidget,
)

from components.ai.deepseek_stream import strip_duplicated_reasoning
from components.common.ui_debounce import UiDebounceTimer
from components.test_mgmt.test_mgmt_agent_tools import visible_assistant_text
from components.test_mgmt.test_mgmt_composer import preferred_composer_width
from components.test_mgmt.test_mgmt_message_widgets import (
    AssistantMessageWidget,
    ErrorMessageWidget,
    NoticeMessageWidget,
    UserMessageWidget,
)
from components.test_mgmt.test_mgmt_thinking_block import (
    BREATH_TICK_MS,
    ExploredGroupWidget,
    StepBlockWidget,
    ThinkingBlockWidget,
    breath_advance,
    breath_g,
)
from components.test_mgmt.test_mgmt_timeline import (
    TimelineItem,
    deserialize_timeline,
    format_explored_collapsed_summary,
    format_explored_tools_label,
    new_item_id,
    serialize_timeline,
    step_summary_from_paths,
)
from utils import design_tokens as tokens
from utils.design_tokens import (
    CHAT_GAP_PROCESS,
    CHAT_GAP_RESULT,
    CHAT_GAP_TURN,
    CHAT_META_PX,
)
from utils.theme_palette import is_app_dark, text_muted, text_primary


class _TurnStatusChip(QFrame):
    """回合级状态：● + 纯文字；仅点号呼吸（无胶囊）。"""

    def __init__(self, parent: QWidget | None = None):
        super().__init__(parent)
        self.setObjectName("TmTurnStatusChip")
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        layout = QHBoxLayout(self)
        layout.setContentsMargins(0, 6, 0, 6)
        layout.setSpacing(8)
        self._dot = QLabel("●", self)
        self._dot.setObjectName("TmTurnStatusDot")
        layout.addWidget(self._dot, 0, Qt.AlignmentFlag.AlignLeft)
        self._pill = QLabel(self)
        self._pill.setObjectName("TmTurnStatusPill")
        layout.addWidget(self._pill, 0, Qt.AlignmentFlag.AlignLeft)
        self._hint = QLabel(self)
        self._hint.setObjectName("TmTurnStatusHint")
        layout.addWidget(self._hint, 0, Qt.AlignmentFlag.AlignLeft)
        layout.addStretch(1)
        self._phase = ""
        self._pulse_phase = 0.0
        self._pulse_strength = 0.55
        self._pulse = QTimer(self)
        self._pulse.setInterval(BREATH_TICK_MS)
        self._pulse.timeout.connect(self._on_pulse)
        self.hide()
        self.apply_theme()

    def set_status(self, text: str, *, phase: str = "running", hint: str = "") -> None:
        body = str(text or "").strip()
        if not body:
            self.clear_status()
            return
        self._phase = str(phase or "running")
        self._pill.setText(body)
        hint_text = str(hint or "").strip()
        self._hint.setText(hint_text)
        self._hint.setVisible(bool(hint_text))
        self._dot.setVisible(self._phase in {"running", "tools"})
        if self._phase in {"running", "tools"}:
            if not self._pulse.isActive():
                self._pulse_phase = 0.0
                self._pulse.start()
        else:
            self._pulse.stop()
            self._pulse_strength = 0.35
        self.apply_theme()
        self.show()

    def clear_status(self) -> None:
        self._pulse.stop()
        self._pill.clear()
        self._hint.clear()
        self._dot.hide()
        self.hide()

    def _on_pulse(self) -> None:
        if self._phase not in {"running", "tools"} or self.isHidden():
            self._pulse.stop()
            return
        self._pulse_phase = breath_advance(self._pulse_phase)
        self._pulse_strength = breath_g(self._pulse_phase)
        self._apply_pulse_styles()

    def _apply_pulse_styles(self) -> None:
        dark = is_app_dark()
        accent = tokens.color("primary", dark=dark)
        muted = text_muted()
        g = self._pulse_strength if self._phase in {"running", "tools"} else 0.35
        fg = muted if self._phase == "done" else accent
        self._pill.setStyleSheet(
            f"""
            QLabel#TmTurnStatusPill {{
                color: {fg};
                background: transparent;
                border: none;
                padding: 0;
                font-family: {tokens.font_stack("ui")};
                font-size: {CHAT_META_PX + 1}px;
                font-weight: 500;
            }}
            """
        )
        self._dot.setStyleSheet(
            f"""
            QLabel#TmTurnStatusDot {{
                color: {tokens.primary_rgba(0.20 + 0.80 * g, dark=dark)};
                font-size: {CHAT_META_PX}px;
                padding: 0 2px 0 0;
                background: transparent;
                border: none;
            }}
            """
        )

    def apply_theme(self) -> None:
        muted = text_muted()
        self.setStyleSheet(
            """
            QFrame#TmTurnStatusChip {
                background: transparent;
                border: none;
            }
            """
        )
        self._hint.setStyleSheet(
            f"""
            QLabel#TmTurnStatusHint {{
                color: {muted};
                font-size: {CHAT_META_PX}px;
                background: transparent;
                border: none;
            }}
            """
        )
        self._apply_pulse_styles()


class TestMgmtTranscriptView(QWidget):
    """可滚动对话正文：按 TimelineItem 挂载独立小部件。"""

    attachment_open_requested = pyqtSignal(str)
    regenerate_requested = pyqtSignal(str)  # assistant item id
    error_retry_requested = pyqtSignal(str)  # error item id
    edit_user_requested = pyqtSignal(str, str)  # user item id, text
    write_accept_requested = pyqtSignal(str)  # step item id
    write_reject_requested = pyqtSignal(str)  # step item id
    write_accept_all_requested = pyqtSignal()
    write_reject_all_requested = pyqtSignal()
    step_panel_requested = pyqtSignal(str)  # tool name → 功能区页签
    # B3：供 workspace 粘性状态条镜像
    turn_status_changed = pyqtSignal(str, str, str)  # text, phase, hint
    turn_status_cleared = pyqtSignal()

    RENDER_DELAY_MS = 100
    RENDER_DELAY_LONG_MS = 220
    RENDER_LONG_CHARS = 2000
    FORCE_FLUSH_DELTA = 80
    LAYOUT_SCROLL_MS = 32
    MAX_ASSISTANT_CHARS = 120_000
    MAX_THINKING_CHARS = 80_000
    # 贴底滞回：进入跟随 / 离开跟随
    NEAR_BOTTOM_PX = 100
    FAR_BOTTOM_PX = 180
    USER_INTENT_LATCH_SEC = 0.4
    SCROLL_ANIM_MS = 150
    SCROLL_ANIM_MIN_DELTA = 8
    SCROLL_ANIM_MAX_DELTA = 800

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setObjectName("TestMgmtTranscriptHost")
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)

        self._items: list[TimelineItem] = []
        self._items_by_id: dict[str, TimelineItem] = {}
        self._widgets_by_id: dict[str, QWidget] = {}

        self._assistant_buffer = ""
        self._thinking_buffer = ""
        self._thinking_collapsed = False
        self._thinking_mode = True
        self._streaming = False
        self._content_width = 0
        self._scroll_pinned = True
        self._scroll_programmatic = False
        self._scroll_animating = False
        self._user_intent_until = 0.0
        self._active_thinking_id: str | None = None
        self._turn_started_at: float | None = None
        self._layout_scroll_want_scroll = False
        self._layout_scroll_refit_all = False
        self._layout_scroll_animate = False
        self._scroll_anim: QPropertyAnimation | None = None
        self._jump_opacity: QGraphicsOpacityEffect | None = None

        self._live_thinking: ThinkingBlockWidget | None = None
        self._live_assistant: AssistantMessageWidget | None = None
        self._commit_artifact_paths: list[str] = []
        self._turn_status: _TurnStatusChip | None = None
        # True 时列表内 chip 不展示（由 workspace sticky 接管）
        self._external_turn_status = False

        root = QHBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)

        self._scroll = QScrollArea(self)
        self._scroll.setObjectName("TestMgmtTranscriptScroll")
        self._scroll.setWidgetResizable(True)
        self._scroll.setFrameShape(QFrame.Shape.NoFrame)
        self._scroll.setHorizontalScrollBarPolicy(
            Qt.ScrollBarPolicy.ScrollBarAlwaysOff
        )
        self._scroll.setVerticalScrollBarPolicy(
            Qt.ScrollBarPolicy.ScrollBarAsNeeded
        )
        bar = self._scroll.verticalScrollBar()
        bar.valueChanged.connect(self._on_scroll)
        bar.sliderPressed.connect(self._on_scrollbar_pressed)
        self._scroll.viewport().installEventFilter(self)

        self._viewport = QWidget()
        self._viewport.setObjectName("TestMgmtTranscriptViewport")
        vp_layout = QHBoxLayout(self._viewport)
        vp_layout.setContentsMargins(0, 0, 0, 0)
        vp_layout.setSpacing(0)

        self._column = QFrame(self._viewport)
        self._column.setObjectName("TestMgmtTranscriptColumn")
        self._column.setSizePolicy(
            QSizePolicy.Policy.Fixed, QSizePolicy.Policy.Minimum
        )
        self._list = QVBoxLayout(self._column)
        self._list.setContentsMargins(0, 8, 0, 24)
        self._list.setSpacing(10)
        self._list.addStretch(1)

        # 回合状态 chip 紧挨 stretch 前
        self._turn_status = _TurnStatusChip(self._column)
        idx = max(0, self._list.count() - 1)
        self._list.insertWidget(idx, self._turn_status)

        vp_layout.addStretch(1)
        vp_layout.addWidget(self._column, 0, Qt.AlignmentFlag.AlignTop)
        vp_layout.addStretch(1)

        self._scroll.setWidget(self._viewport)
        root.addWidget(self._scroll, 1)

        self._jump_btn = QPushButton("↓ 最新", self)
        self._jump_btn.setObjectName("TmJumpLatestBtn")
        self._jump_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self._jump_btn.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self._jump_btn.setToolTip("回到最新消息")
        self._jump_btn.clicked.connect(self._on_jump_latest)
        self._jump_btn.hide()
        self._jump_btn.raise_()
        try:
            self._jump_opacity = QGraphicsOpacityEffect(self._jump_btn)
            self._jump_opacity.setOpacity(0.0)
            self._jump_btn.setGraphicsEffect(self._jump_opacity)
        except Exception:
            self._jump_opacity = None

        self._debounce = UiDebounceTimer(
            self, self._flush_live, delay_ms=self.RENDER_DELAY_MS
        )
        self._layout_scroll = UiDebounceTimer(
            self, self._run_layout_scroll, delay_ms=self.LAYOUT_SCROLL_MS
        )
        self.apply_theme()

    def _stream_delay_ms(self) -> int:
        if len(self._assistant_buffer) >= self.RENDER_LONG_CHARS:
            return self.RENDER_DELAY_LONG_MS
        return self.RENDER_DELAY_MS

    def _should_force_flush(self, prev_len: int, new_body: str) -> bool:
        if len(new_body) - prev_len >= self.FORCE_FLUSH_DELTA:
            return True
        added = new_body[prev_len:]
        if "\n" in added:
            return True
        window = new_body[max(0, prev_len - 3) :]
        return "```" in window or "```" in added

    # ------------------------------------------------------------------ API
    def apply_available_width(self, available: int) -> None:
        target = preferred_composer_width(int(available))
        if target == self._content_width and self._column.width() == target:
            return
        self._content_width = target
        self._column.setFixedWidth(target)
        for w in self._widgets_by_id.values():
            if isinstance(w, UserMessageWidget):
                w.refresh_smart_width(target)
        # 量高合并到 layout+scroll，避免宽度变化时立刻扫全部助手
        self._schedule_layout_scroll(scroll=False, refit_all=True)

    def timeline_snapshot(self) -> list[dict[str, Any]]:
        # 同步折叠态到 meta
        for item_id, widget in self._widgets_by_id.items():
            item = self._items_by_id.get(item_id)
            if item is None:
                continue
            if isinstance(widget, ThinkingBlockWidget):
                item.meta = dict(item.meta or {})
                item.meta["collapsed"] = widget.is_collapsed()
            elif isinstance(widget, StepBlockWidget):
                item.meta = dict(item.meta or {})
                item.meta["collapsed"] = widget.is_collapsed()
            elif isinstance(widget, ExploredGroupWidget):
                item.meta = dict(item.meta or {})
                item.meta["collapsed"] = widget.is_collapsed()
                item.meta["step_ids"] = widget.step_ids()
        return serialize_timeline(self._items)

    def load_timeline(self, raw: list[Any] | None) -> None:
        self.setUpdatesEnabled(False)
        self._column.setUpdatesEnabled(False)
        try:
            self.clear()
            try:
                from PyQt6.QtCore import QEvent
                from PyQt6.QtWidgets import QApplication

                QApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)
            except Exception:
                pass
            items = deserialize_timeline(raw)
            # 先挂 step/thinking，再挂 explored（便于 adopt）
            ordered = [i for i in items if i.kind != "explored"] + [
                i for i in items if i.kind == "explored"
            ]
            for item in ordered:
                if item.kind in {"thinking", "step", "explored"}:
                    item.meta = dict(item.meta or {})
                    item.meta["collapsed"] = True
                    if item.status == "running":
                        item.status = "done"
                self._mount_item(item, scroll=False, lazy_assistant=True)
        finally:
            self._column.setUpdatesEnabled(True)
            self.setUpdatesEnabled(True)
        self._pin_and_scroll_to_end(animate=False)
        self._schedule_layout_scroll(scroll=True, refit_all=False, animate=False)
        QTimer.singleShot(0, self._ensure_visible_assistants_rendered)

    def append_item(self, item: TimelineItem) -> TimelineItem:
        self._finalize_open_assistant()
        if not item.id:
            item.id = new_item_id()
        self._mount_item(item, scroll=True)
        return item

    def update_item(self, item_id: str, **patch: Any) -> TimelineItem | None:
        item = self._items_by_id.get(str(item_id))
        if item is None:
            return None
        if "status" in patch and patch["status"] is not None:
            item.status = patch["status"]  # type: ignore[assignment]
        if "title" in patch and patch["title"] is not None:
            item.title = str(patch["title"])
        if "body" in patch and patch["body"] is not None:
            item.body = str(patch["body"])
        if "meta" in patch and isinstance(patch["meta"], dict):
            merged = dict(item.meta or {})
            merged.update(patch["meta"])
            item.meta = merged
        for key in ("collapsed", "paths", "tool", "duration_ms", "summary", "args_preview"):
            if key in patch:
                item.meta = dict(item.meta or {})
                item.meta[key] = patch[key]
        self._sync_widget(item)
        return item

    def get_item(self, item_id: str) -> TimelineItem | None:
        return self._items_by_id.get(str(item_id))

    def refresh_explored_review_counts(self) -> None:
        """接受/拒绝后刷新 Explored 组的批量审阅条。"""
        for item in list(self._items):
            if item.kind == "explored":
                self._sync_widget(item)

    def messages_snapshot(self) -> list[dict[str, str]]:
        """从 timeline 重建 user/assistant 消息列表（不含步骤/思考）。"""
        out: list[dict[str, str]] = []
        for item in self._items:
            if item.kind == "user" and item.body.strip():
                out.append({"role": "user", "content": item.body})
            elif item.kind == "assistant" and item.body.strip():
                out.append({"role": "assistant", "content": item.body})
        return out

    def prepare_regenerate(self, assistant_item_id: str) -> tuple[str, list[str]]:
        """移除助手条目及之后内容，返回前一条用户文本与附件路径。"""
        aid = str(assistant_item_id or "").strip()
        idx = next((i for i, it in enumerate(self._items) if it.id == aid), -1)
        if idx < 0:
            return "", []
        user_text = ""
        attach_paths: list[str] = []
        for j in range(idx - 1, -1, -1):
            prev = self._items[j]
            if prev.kind == "user":
                user_text = str(prev.body or "").strip()
                meta = prev.meta or {}
                raw_paths = meta.get("attachment_paths") or []
                if isinstance(raw_paths, list):
                    attach_paths = [str(p) for p in raw_paths if str(p).strip()]
                break
        to_remove = [it.id for it in self._items[idx:]]
        for iid in to_remove:
            self._items = [it for it in self._items if it.id != iid]
            self._items_by_id.pop(iid, None)
            self._remove_widget(iid)
        self._schedule_height_refit()
        return user_text, attach_paths

    def truncate_from_user(self, user_item_id: str) -> None:
        """从指定 user 条目起截断 timeline（含该条）。"""
        uid = str(user_item_id or "").strip()
        idx = next((i for i, it in enumerate(self._items) if it.id == uid), -1)
        if idx < 0:
            return
        to_remove = [it.id for it in self._items[idx:]]
        for iid in to_remove:
            self._items = [it for it in self._items if it.id != iid]
            self._items_by_id.pop(iid, None)
            self._remove_widget(iid)
        self._schedule_height_refit()

    def finish_item(
        self,
        item_id: str,
        *,
        status: str = "done",
        body: str | None = None,
        **meta_extra: Any,
    ) -> TimelineItem | None:
        patch: dict[str, Any] = {"status": status}
        if body is not None:
            patch["body"] = body
        if meta_extra:
            patch["meta"] = meta_extra
        item = self.update_item(item_id, **patch)
        if item is not None and item.kind in {"thinking", "step"}:
            item.meta = dict(item.meta or {})
            item.meta.setdefault("collapsed", True)
            self._sync_widget(item)
        return item

    def append_user(
        self,
        text: str,
        attachment_names: list[str] | None = None,
        *,
        attachment_paths: list[str] | None = None,
        skill_id: str | None = None,
        extract_notes: list[str] | None = None,
    ) -> TimelineItem:
        del extract_notes  # 旁注改由 step 展示
        self._finalize_open_assistant()
        cleaned = str(text or "").strip()
        paths = [str(p).strip() for p in (attachment_paths or []) if str(p).strip()]
        names = [str(n).strip() for n in (attachment_names or []) if str(n).strip()]
        sid = str(skill_id or "").strip()
        item = TimelineItem(
            id=new_item_id(),
            kind="user",
            status="done",
            title="你",
            body=cleaned,
            meta={
                "attachment_paths": paths,
                "attachment_names": names,
                "skill_id": sid,
            },
        )
        self._mount_item(item, scroll=False)
        self._pin_and_scroll_to_end()
        return item

    def append_notice(self, text: str, *, title: str = "") -> TimelineItem:
        item = TimelineItem(
            id=new_item_id(),
            kind="notice",
            status="done",
            title=str(title or ""),
            body=str(text or "").strip(),
        )
        return self.append_item(item)

    def begin_step(
        self,
        title: str,
        *,
        tool: str | None = None,
        summary: str = "",
        item_id: str | None = None,
        args_preview: str = "",
        body: str = "",
        arguments: dict[str, Any] | None = None,
    ) -> TimelineItem:
        meta: dict[str, Any] = {
            "tool": str(tool or ""),
            "summary": str(summary or ""),
            "args_preview": str(args_preview or ""),
            "collapsed": False,
            "started_at": time.monotonic(),
        }
        if isinstance(arguments, dict):
            meta["arguments"] = dict(arguments)
        item = TimelineItem(
            id=item_id or new_item_id(),
            kind="step",
            status="running",
            title=str(title or "执行步骤"),
            body=str(body or ""),
            meta=meta,
        )
        return self.append_item(item)

    def update_step(
        self,
        item_id: str,
        *,
        summary: str | None = None,
        body: str | None = None,
        args_preview: str | None = None,
        title: str | None = None,
        status: str | None = None,
    ) -> TimelineItem | None:
        patch: dict[str, Any] = {}
        if title is not None:
            patch["title"] = title
        if status is not None:
            patch["status"] = status
        if body is not None:
            patch["body"] = body
        meta: dict[str, Any] = {}
        if summary is not None:
            meta["summary"] = summary
        if args_preview is not None:
            meta["args_preview"] = args_preview
        if meta:
            patch["meta"] = meta
        return self.update_item(item_id, **patch) if patch else self._items_by_id.get(
            str(item_id)
        )

    def complete_step(
        self,
        item_id: str,
        *,
        body: str = "",
        paths: list[str] | None = None,
        summary: str | None = None,
        status: str = "done",
        args_preview: str | None = None,
        collapsed: bool | None = None,
        meta: dict[str, Any] | None = None,
    ) -> TimelineItem | None:
        item = self._items_by_id.get(str(item_id))
        started = None
        if item is not None:
            started = (item.meta or {}).get("started_at")
        duration_ms = None
        if isinstance(started, (int, float)):
            duration_ms = max(0.0, (time.monotonic() - float(started)) * 1000.0)
        path_list = [str(p).strip() for p in (paths or []) if str(p).strip()]
        sum_text = summary
        if sum_text is None and path_list:
            sum_text = step_summary_from_paths(path_list)
        collapse = True if collapsed is None else bool(collapsed)
        meta_extra: dict[str, Any] = {
            "paths": path_list,
            "summary": str(sum_text or ""),
            "duration_ms": duration_ms,
            "collapsed": collapse,
        }
        if args_preview is not None:
            meta_extra["args_preview"] = args_preview
        if isinstance(meta, dict):
            meta_extra.update(meta)
        return self.finish_item(
            item_id,
            status=status,
            body=body,
            **meta_extra,
        )

    def fail_running_steps(self, *, reason: str = "已取消") -> int:
        """将仍处于 running 的步骤收口为 error（停止/异常时）。"""
        n = 0
        for item in list(self._items):
            if item.kind != "step" or item.status != "running":
                continue
            self.complete_step(
                item.id,
                status="error",
                summary=reason,
                body=reason,
            )
            n += 1
        return n

    def set_external_turn_status(self, enabled: bool) -> None:
        """启用后列表内 chip 隐藏，状态仅通过信号给 sticky 条。"""
        self._external_turn_status = bool(enabled)
        if self._external_turn_status and self._turn_status is not None:
            self._turn_status.clear_status()

    def set_turn_status(
        self,
        text: str,
        *,
        phase: str = "running",
        hint: str = "",
    ) -> None:
        body = str(text or "").strip()
        if not body:
            self.clear_turn_status()
            return
        self.turn_status_changed.emit(
            body, str(phase or "running"), str(hint or "")
        )
        if self._turn_status is None:
            return
        if self._external_turn_status:
            # B4：sticky 接管时列表内轻量隐藏，避免双份呼吸
            self._turn_status.clear_status()
            return
        self._turn_status.set_status(body, phase=phase, hint=hint)
        self._scroll_to_end_if_pinned()

    def clear_turn_status(self) -> None:
        self.turn_status_cleared.emit()
        if self._turn_status is not None:
            self._turn_status.clear_status()

    def show_explored_tools(
        self,
        count: int,
        step_ids: list[str] | None = None,
    ) -> None:
        ids = [str(x).strip() for x in (step_ids or []) if str(x).strip()]
        n = max(int(count or 0), len(ids))
        label = format_explored_tools_label(n)
        if not label:
            return
        item = TimelineItem(
            id=new_item_id(),
            kind="explored",
            status="done",
            title=label,
            body=label,
            meta={
                "step_ids": ids,
                "count": n,
                "collapsed": True,
            },
        )
        self._mount_item(item, scroll=True)
        self.clear_turn_status()

    def begin_assistant(self, *, thinking_mode: bool = True) -> None:
        self._finalize_open_assistant()
        self._assistant_buffer = ""
        self._thinking_buffer = ""
        self._thinking_collapsed = False
        self._thinking_mode = bool(thinking_mode)
        self._active_thinking_id = new_item_id()
        self._streaming = True
        self._turn_started_at = time.monotonic()
        self._set_pinned(True)
        self._set_assistants_busy(True)

        if self._thinking_mode:
            w = ThinkingBlockWidget(self._active_thinking_id, self._column)
            w.set_live(True)
            w.set_collapsed(False)
            w.set_body("")
            self._live_thinking = w
            self._insert_before_stretch(w)
        else:
            self._live_thinking = None

        self._live_assistant = None
        self._pin_and_scroll_to_end()

    def set_thinking_body(self, text: str) -> None:
        body = str(text or "")
        if len(body) > self.MAX_THINKING_CHARS:
            body = body[-self.MAX_THINKING_CHARS :]
        self._thinking_buffer = body
        self._thinking_mode = True
        self._streaming = True
        if self._live_thinking is None and self._active_thinking_id:
            w = ThinkingBlockWidget(self._active_thinking_id, self._column)
            w.set_live(True)
            w.set_collapsed(False)
            self._live_thinking = w
            # 插在 live assistant 之前
            if self._live_assistant is not None:
                idx = self._list.indexOf(self._live_assistant)
                self._list.insertWidget(max(0, idx), w)
            else:
                self._insert_before_stretch(w)
        self._debounce.schedule(self._stream_delay_ms())

    def set_assistant_body(self, text: str) -> None:
        """写入原始缓冲；剥离/可见化在 ``_flush_live`` 执行（避免每 token CPU）。"""
        body = str(text or "")
        if len(body) > self.MAX_ASSISTANT_CHARS:
            body = body[-self.MAX_ASSISTANT_CHARS :]
        prev_len = len(self._assistant_buffer)
        # 一旦开始出正文：折叠思考并关闭 live 呼吸，避免与「生成回复中」叠图标
        if body.strip() and not self._thinking_collapsed:
            self._thinking_collapsed = True
            if self._live_thinking is not None:
                self._live_thinking.set_collapsed(True)
                self._live_thinking.set_live(False)
            self.set_turn_status(
                "生成回复中",
                phase="running",
                hint="你尽管天马行空，琐碎的活交给我",
            )
        self._assistant_buffer = body
        self._streaming = True
        if self._live_assistant is None:
            w = AssistantMessageWidget(self._column)
            w.attachment_open_requested.connect(self.attachment_open_requested.emit)
            self._live_assistant = w
            self._insert_before_stretch(w)
        if self._should_force_flush(prev_len, body):
            self._debounce.schedule(0)
        else:
            self._debounce.schedule(self._stream_delay_ms())

    def end_assistant(self, *, artifact_paths: list[str] | None = None) -> None:
        self._streaming = False
        self._debounce.cancel()
        self._flush_live()
        if artifact_paths is not None:
            self._commit_artifact_paths = [
                str(p).strip() for p in artifact_paths if str(p).strip()
            ]
        self._commit_open_assistant(collapsed_thinking=True)
        self._assistant_buffer = ""
        self._thinking_buffer = ""
        self._thinking_collapsed = False
        self._thinking_mode = True
        self._active_thinking_id = None
        self._turn_started_at = None
        self._commit_artifact_paths = []
        self._set_assistants_busy(False)
        self.clear_turn_status()
        self._scroll_to_end_if_pinned()

    def discard_open_assistant_body(self) -> None:
        """进入工具环前丢弃寒暄正文，避免过程话术打断时间线主结果。"""
        self._assistant_buffer = ""
        if self._live_assistant is None:
            return
        self._list.removeWidget(self._live_assistant)
        self._live_assistant.setParent(None)
        self._live_assistant.deleteLater()
        self._live_assistant = None
        self._debounce.cancel()

    def set_error(self, message: str) -> None:
        self._streaming = False
        self._debounce.cancel()
        self._flush_live()
        self._commit_open_assistant(collapsed_thinking=True)
        self._assistant_buffer = ""
        self._thinking_buffer = ""
        self._thinking_collapsed = False
        self._thinking_mode = True
        self._active_thinking_id = None
        self._turn_started_at = None
        self._set_assistants_busy(False)
        self.clear_turn_status()
        msg = str(message or "").strip() or "未知错误"
        self._mount_item(
            TimelineItem(
                id=new_item_id(),
                kind="error",
                status="error",
                title="提示",
                body=msg,
            ),
            scroll=True,
        )

    def clear(self) -> None:
        self._debounce.cancel()
        self._layout_scroll.cancel()
        self._layout_scroll_want_scroll = False
        self._layout_scroll_refit_all = False
        self._remove_live_widgets()
        for wid in list(self._widgets_by_id.keys()):
            self._remove_widget(wid)
        self._items.clear()
        self._items_by_id.clear()
        self._widgets_by_id.clear()
        self._assistant_buffer = ""
        self._thinking_buffer = ""
        self._thinking_collapsed = False
        self._thinking_mode = True
        self._streaming = False
        self._active_thinking_id = None
        self._turn_started_at = None
        self._set_assistants_busy(False)
        self.clear_turn_status()
        self._set_pinned(True)
        self._sync_jump_btn()

    # -------------------------------------------------------------- internals
    def _set_assistants_busy(self, busy: bool) -> None:
        for w in self._widgets_by_id.values():
            if isinstance(w, AssistantMessageWidget):
                w.set_busy(busy)
        if isinstance(self._live_assistant, AssistantMessageWidget):
            self._live_assistant.set_busy(busy)

    def _insert_before_stretch(self, widget: QWidget) -> None:
        # stretch 始终在末尾；turn_status 紧挨 stretch；新条目插在 turn_status 前
        insert_at = max(0, self._list.count() - 1)
        if self._turn_status is not None:
            ts_idx = self._list.indexOf(self._turn_status)
            if ts_idx >= 0:
                insert_at = ts_idx
        prev = None
        if insert_at > 0:
            prev_item = self._list.itemAt(insert_at - 1)
            prev = prev_item.widget() if prev_item is not None else None
        chip = isinstance(
            widget, (ThinkingBlockWidget, StepBlockWidget, ExploredGroupWidget)
        )
        prev_chip = isinstance(
            prev, (ThinkingBlockWidget, StepBlockWidget, ExploredGroupWidget)
        )
        if isinstance(widget, AssistantMessageWidget):
            widget.setContentsMargins(0, CHAT_GAP_RESULT, 0, 4)
        elif isinstance(widget, UserMessageWidget):
            widget.setContentsMargins(0, CHAT_GAP_TURN, 0, 6)
        elif isinstance(widget, NoticeMessageWidget):
            widget.setContentsMargins(0, 6, 0, 4)
        elif isinstance(widget, ErrorMessageWidget):
            widget.setContentsMargins(0, 8, 0, 4)
        elif isinstance(widget, ExploredGroupWidget):
            widget.setContentsMargins(0, 6, 0, 4)
        elif chip and prev_chip:
            widget.setContentsMargins(0, CHAT_GAP_PROCESS, 0, 0)
        elif chip:
            widget.setContentsMargins(0, 4, 0, 0)
        self._list.insertWidget(insert_at, widget)

    def _mount_item(
        self, item: TimelineItem, *, scroll: bool, lazy_assistant: bool = False
    ) -> None:
        if item.id in self._items_by_id:
            self._items_by_id[item.id] = item
            for i, existing in enumerate(self._items):
                if existing.id == item.id:
                    self._items[i] = item
                    break
            self._sync_widget(item, lazy_assistant=lazy_assistant)
            if scroll:
                self._scroll_to_end_if_pinned()
            return
        self._items.append(item)
        self._items_by_id[item.id] = item
        widget = self._create_widget(item)
        self._widgets_by_id[item.id] = widget
        self._insert_before_stretch(widget)
        self._sync_widget(item, lazy_assistant=lazy_assistant)
        if scroll:
            self._scroll_to_end_if_pinned()

    def _create_widget(self, item: TimelineItem) -> QWidget:
        kind = item.kind
        if kind == "user":
            w = UserMessageWidget(self._column)
            w.attachment_open_requested.connect(self.attachment_open_requested.emit)
            w.edit_user_requested.connect(
                lambda text, iid=item.id: self.edit_user_requested.emit(iid, text)
            )
            return w
        if kind == "thinking":
            w = ThinkingBlockWidget(item.id, self._column)
            w.toggled.connect(
                lambda collapsed, iid=item.id: self._on_block_toggled(iid, collapsed)
            )
            return w
        if kind == "step":
            w = StepBlockWidget(item.id, self._column)
            w.toggled.connect(
                lambda collapsed, iid=item.id: self._on_block_toggled(iid, collapsed)
            )
            w.attachment_open_requested.connect(self.attachment_open_requested.emit)
            w.write_accept_requested.connect(self.write_accept_requested.emit)
            w.write_reject_requested.connect(self.write_reject_requested.emit)
            w.panel_open_requested.connect(self.step_panel_requested.emit)
            return w
        if kind == "explored":
            w = ExploredGroupWidget(item.id, self._column)
            w.toggled.connect(
                lambda collapsed, iid=item.id: self._on_block_toggled(iid, collapsed)
            )
            w.attachment_open_requested.connect(self.attachment_open_requested.emit)
            w.write_accept_all_requested.connect(self.write_accept_all_requested.emit)
            w.write_reject_all_requested.connect(self.write_reject_all_requested.emit)
            return w
        if kind == "assistant":
            w = AssistantMessageWidget(self._column)
            w.attachment_open_requested.connect(self.attachment_open_requested.emit)
            w.regenerate_requested.connect(
                lambda iid=item.id: self.regenerate_requested.emit(iid)
            )
            return w
        if kind == "error":
            w = ErrorMessageWidget(self._column)
            w.retry_requested.connect(
                lambda iid=item.id: self.error_retry_requested.emit(iid)
            )
            return w
        if kind == "notice":
            return NoticeMessageWidget(self._column)
        return QWidget(self._column)

    def _on_block_toggled(self, item_id: str, collapsed: bool) -> None:
        item = self._items_by_id.get(item_id)
        if item is None:
            return
        item.meta = dict(item.meta or {})
        item.meta["collapsed"] = bool(collapsed)

    def _sync_widget(self, item: TimelineItem, *, lazy_assistant: bool = False) -> None:
        widget = self._widgets_by_id.get(item.id)
        if widget is None:
            return
        meta = item.meta or {}
        if isinstance(widget, UserMessageWidget):
            widget.set_text(item.body)
            widget.set_skill(str(meta.get("skill_id") or "") or None)
            paths = meta.get("attachment_paths") or []
            names = meta.get("attachment_names") or []
            if isinstance(paths, list) and paths:
                widget.set_attachment_paths([str(p) for p in paths])
            elif isinstance(names, list) and names:
                widget.set_attachment_names([str(n) for n in names])
            widget.apply_theme()
            widget.refresh_smart_width(self._content_width or self._column.width())
        elif isinstance(widget, ThinkingBlockWidget):
            widget.set_item_id(item.id)
            widget.set_live(False)
            widget.set_body(item.body)
            widget.set_duration_ms(meta.get("duration_ms"))
            widget.set_collapsed(bool(meta.get("collapsed", True)))
            widget.apply_theme()
        elif isinstance(widget, StepBlockWidget):
            widget.set_item_id(item.id)
            widget.set_tool(str(meta.get("tool") or ""))
            widget.set_title(item.title or "执行步骤")
            widget.set_summary(str(meta.get("summary") or ""))
            widget.set_args_preview(str(meta.get("args_preview") or ""))
            widget.set_body(item.body)
            paths = meta.get("paths") or []
            if isinstance(paths, list):
                widget.set_paths([str(p) for p in paths])
            started = meta.get("started_at")
            widget.set_started_at(
                float(started) if isinstance(started, (int, float)) else None
            )
            widget.set_duration_ms(meta.get("duration_ms"))
            widget.set_status(item.status)
            if item.status != "running":
                widget.set_collapsed(bool(meta.get("collapsed", True)))
            widget.set_write_review(
                str(meta.get("tool") or ""),
                meta,
                status=item.status,
            )
            widget.apply_theme()
        elif isinstance(widget, ExploredGroupWidget):
            widget.set_item_id(item.id)
            widget.set_title(item.title or item.body or "已调用工具")
            ids = meta.get("step_ids") or []
            resolved: list[str] = []
            if isinstance(ids, list):
                for raw in ids:
                    sid = str(raw)
                    if not sid:
                        continue
                    if sid not in self._widgets_by_id:
                        import logging

                        logging.getLogger(__name__).debug(
                            "ExploredGroup %s: missing step_id %s, skip",
                            item.id,
                            sid,
                        )
                        continue
                    resolved.append(sid)
                widget.set_step_ids(resolved)
            pending = 0
            for sid in resolved:
                step_item = self._items_by_id.get(sid)
                if step_item is None:
                    continue
                sm = step_item.meta or {}
                if sm.get("pending_review") and not sm.get("write_accepted") and not sm.get(
                    "write_rejected"
                ):
                    pending += 1
            widget.set_pending_review_count(pending)
            summaries: list[str] = []
            path_acc: list[str] = []
            for sid in resolved:
                step_item = self._items_by_id.get(sid)
                if step_item is None:
                    continue
                sm = step_item.meta or {}
                s = str(sm.get("summary") or "").strip()
                if s:
                    summaries.append(s)
                for p in sm.get("paths") or []:
                    ps = str(p or "").strip()
                    if ps:
                        path_acc.append(ps)
            widget.set_detail_summary(
                format_explored_collapsed_summary(
                    summaries,
                    paths=path_acc,
                    step_count=len(resolved),
                )
            )
            widget.set_collapsed(bool(meta.get("collapsed", True)))
            for sid in widget.step_ids():
                step_w = self._widgets_by_id.get(sid)
                if isinstance(step_w, StepBlockWidget):
                    # 从主列布局摘下再挂入组
                    idx = self._list.indexOf(step_w)
                    if idx >= 0:
                        self._list.removeWidget(step_w)
                    widget.adopt_step(step_w)
            widget.apply_theme()
        elif isinstance(widget, AssistantMessageWidget):
            paths = meta.get("artifact_paths") or []
            extra = [str(p) for p in paths] if isinstance(paths, list) else []
            widget.set_body(
                item.body,
                cursor=False,
                with_actions=True,
                artifact_paths=extra,
                lazy=bool(lazy_assistant),
            )
            widget.apply_theme()
            widget.setContentsMargins(0, CHAT_GAP_RESULT, 0, 4)
        elif isinstance(widget, ErrorMessageWidget):
            widget.set_message(item.body)
            widget.apply_theme()
        elif isinstance(widget, NoticeMessageWidget):
            widget.set_content(item.body, title=item.title)
            widget.apply_theme()

    def _remove_widget(self, item_id: str) -> None:
        widget = self._widgets_by_id.pop(item_id, None)
        if widget is None:
            return
        self._list.removeWidget(widget)
        widget.setParent(None)
        widget.deleteLater()

    def _remove_live_widgets(self) -> None:
        for w in (self._live_thinking, self._live_assistant):
            if w is None:
                continue
            self._list.removeWidget(w)
            w.setParent(None)
            w.deleteLater()
        self._live_thinking = None
        self._live_assistant = None

    def _commit_open_assistant(self, *, collapsed_thinking: bool) -> None:
        duration_ms = None
        if self._turn_started_at is not None:
            duration_ms = max(0.0, (time.monotonic() - self._turn_started_at) * 1000.0)
        thinking_id = self._active_thinking_id or new_item_id()

        # 移除 live 控件，改为 committed widgets
        self._remove_live_widgets()

        if self._thinking_buffer.strip():
            item = TimelineItem(
                id=thinking_id,
                kind="thinking",
                status="done",
                title="深度思考",
                body=self._thinking_buffer,
                meta={
                    "collapsed": bool(collapsed_thinking),
                    "duration_ms": duration_ms,
                },
            )
            self._mount_item(item, scroll=False)
        if self._assistant_buffer.strip():
            arts = list(self._commit_artifact_paths)
            item = TimelineItem(
                id=new_item_id(),
                kind="assistant",
                status="done",
                title="助手",
                body=self._assistant_buffer,
                meta={"artifact_paths": arts} if arts else {},
            )
            self._mount_item(item, scroll=False)

    def _finalize_open_assistant(self) -> None:
        if self._streaming and (
            self._assistant_buffer.strip() or self._thinking_buffer.strip()
        ):
            self._debounce.cancel()
            self._flush_live()
            self._commit_open_assistant(collapsed_thinking=True)
        else:
            self._remove_live_widgets()
        self._assistant_buffer = ""
        self._thinking_buffer = ""
        self._thinking_collapsed = False
        self._active_thinking_id = None
        self._turn_started_at = None
        self._streaming = False
        self._debounce.cancel()

    def _flush_live(self) -> None:
        if self._live_thinking is not None:
            self._live_thinking.set_body(self._thinking_buffer)
            if self._thinking_collapsed or self._live_assistant is not None:
                # 已进入正文或强制折叠：禁止再点亮呼吸（避免多出光点残影）
                self._live_thinking.set_collapsed(True)
                self._live_thinking.set_live(False)
            else:
                self._live_thinking.set_live(True)
                if self._thinking_buffer.strip():
                    self._live_thinking.set_collapsed(False)
            self._live_thinking._refresh_header()
        if self._live_assistant is not None:
            display = self._assistant_buffer
            if self._thinking_buffer.strip():
                display = strip_duplicated_reasoning(display, self._thinking_buffer)
            display = visible_assistant_text(display)
            self._live_assistant.set_body(
                display, cursor=True, with_actions=False
            )
        # flush 内只调度一次 layout+scroll，避免与 refit 双滚
        self._schedule_layout_scroll(scroll=self._scroll_pinned, refit_all=False)

    def is_scroll_pinned(self) -> bool:
        return bool(self._scroll_pinned)

    def _distance_from_bottom(self) -> int:
        bar = self._scroll.verticalScrollBar()
        maximum = int(bar.maximum())
        if maximum <= 0:
            return 0
        return max(0, maximum - int(bar.value()))

    def _is_near_bottom(self) -> bool:
        return self._distance_from_bottom() <= self.NEAR_BOTTOM_PX

    def _is_far_from_bottom(self) -> bool:
        return self._distance_from_bottom() > self.FAR_BOTTOM_PX

    def _user_intent_active(self) -> bool:
        return time.monotonic() < float(self._user_intent_until or 0.0)

    def _clear_user_intent(self) -> None:
        self._user_intent_until = 0.0

    def _mark_user_scroll_away(self) -> None:
        """用户主动上翻：进入 Reading + 短时意图锁，取消贴底动画。"""
        self._cancel_scroll_animation()
        self._user_intent_until = time.monotonic() + self.USER_INTENT_LATCH_SEC
        self._set_pinned(False)

    def _set_pinned(self, pinned: bool) -> None:
        self._scroll_pinned = bool(pinned)
        self._sync_jump_btn()

    def _pin_and_scroll_to_end(self, *, animate: bool = True) -> None:
        self._clear_user_intent()
        self._set_pinned(True)
        self._schedule_layout_scroll(scroll=True, refit_all=False, animate=animate)

    def _scroll_to_end_if_pinned(self) -> None:
        if self._scroll_pinned and not self._user_intent_active():
            self._scroll_to_end()
        else:
            self._sync_jump_btn()

    def _scroll_to_end(self) -> None:
        """流式跟随贴底：合并到 layout+scroll，无动画（避免每 tick 缓动）。"""
        self._schedule_layout_scroll(scroll=True, refit_all=False, animate=False)

    def _finish_scroll_to_end(self) -> None:
        """同步贴底（测试/紧急路径）；正常 UI 走 _scroll_to_end 防抖。"""
        self._cancel_scroll_animation()
        self._layout_scroll.cancel()
        self._layout_scroll_want_scroll = True
        self._layout_scroll_refit_all = False
        self._layout_scroll_animate = False
        self._run_layout_scroll()

    def _schedule_height_refit(self) -> None:
        """布局稳定后再算助手气泡高度。"""
        self._schedule_layout_scroll(
            scroll=self._scroll_pinned and not self._user_intent_active(),
            refit_all=True,
            animate=False,
        )

    def _refit_assistant_heights(self) -> None:
        """同步量高（测试/紧急路径）；流式正常走 layout+scroll 合并。"""
        self._layout_scroll.cancel()
        self._layout_scroll_refit_all = False
        self._layout_scroll_want_scroll = False
        self._layout_scroll_animate = False
        self._scroll_programmatic = True
        try:
            for w in self._widgets_by_id.values():
                if isinstance(w, AssistantMessageWidget):
                    if w.needs_lazy_render():
                        w.ensure_content_rendered()
                    w._fit_browser_height()
                    w.updateGeometry()
            if self._live_assistant is not None:
                self._live_assistant._fit_browser_height()
                self._live_assistant.updateGeometry()
            col_h = max(0, int(self._column.sizeHint().height()))
            self._column.setMinimumHeight(col_h)
            self._viewport.setMinimumHeight(col_h)
            self._column.updateGeometry()
            self._viewport.updateGeometry()
        finally:
            self._scroll_programmatic = False

    def _schedule_layout_scroll(
        self,
        *,
        scroll: bool = False,
        refit_all: bool = False,
        animate: bool = False,
    ) -> None:
        if scroll:
            self._layout_scroll_want_scroll = True
        if refit_all:
            self._layout_scroll_refit_all = True
        if animate:
            self._layout_scroll_animate = True
        self._layout_scroll.schedule(self.LAYOUT_SCROLL_MS)

    def _assistant_in_viewport(self, widget: QWidget) -> bool:
        try:
            vr = self._scroll.viewport().rect()
            top_left = widget.mapTo(self._scroll.viewport(), widget.rect().topLeft())
            bottom_right = widget.mapTo(
                self._scroll.viewport(), widget.rect().bottomRight()
            )
            return bottom_right.y() >= 0 and top_left.y() <= vr.height()
        except RuntimeError:
            return True

    def _run_layout_scroll(self) -> None:
        refit_all = self._layout_scroll_refit_all
        want_scroll = self._layout_scroll_want_scroll
        animate = self._layout_scroll_animate
        self._layout_scroll_refit_all = False
        self._layout_scroll_want_scroll = False
        self._layout_scroll_animate = False

        # 整段 fit + minHeight + 贴底均视为程序滚动，避免误 unpin
        self._scroll_programmatic = True
        try:
            if refit_all:
                for w in self._widgets_by_id.values():
                    if isinstance(w, AssistantMessageWidget) and self._assistant_in_viewport(
                        w
                    ):
                        w._fit_browser_height()
                        w.updateGeometry()
            if self._live_assistant is not None:
                self._live_assistant._fit_browser_height()
                self._live_assistant.updateGeometry()
            col_h = max(0, int(self._column.sizeHint().height()))
            if col_h > 0:
                self._column.setMinimumHeight(col_h)
                self._viewport.setMinimumHeight(col_h)
            follow = (
                want_scroll
                and self._scroll_pinned
                and not self._user_intent_active()
            )
            if follow:
                self._apply_scroll_to_bottom(animate=animate)
        finally:
            if not self._scroll_animating:
                self._scroll_programmatic = False
        self._sync_jump_btn()

    def _apply_scroll_to_bottom(self, *, animate: bool) -> None:
        bar = self._scroll.verticalScrollBar()
        target = int(bar.maximum())
        current = int(bar.value())
        delta = abs(target - current)
        if delta < 2:
            self._cancel_scroll_animation()
            bar.setValue(target)
            return
        if (
            animate
            and self.SCROLL_ANIM_MIN_DELTA <= delta <= self.SCROLL_ANIM_MAX_DELTA
        ):
            self._start_scroll_animation(target)
            return
        self._cancel_scroll_animation()
        bar.setValue(target)

    def _start_scroll_animation(self, target: int) -> None:
        bar = self._scroll.verticalScrollBar()
        self._cancel_scroll_animation()
        anim = QPropertyAnimation(bar, b"value", self)
        anim.setDuration(self.SCROLL_ANIM_MS)
        anim.setStartValue(int(bar.value()))
        anim.setEndValue(int(target))
        anim.setEasingCurve(QEasingCurve.Type.OutCubic)
        self._scroll_anim = anim
        self._scroll_animating = True
        self._scroll_programmatic = True

        def _done() -> None:
            self._scroll_animating = False
            self._scroll_programmatic = False
            self._scroll_anim = None
            # 动画结束时内容可能又长了：若仍跟随则瞬间贴底
            if self._scroll_pinned and not self._user_intent_active():
                bar2 = self._scroll.verticalScrollBar()
                if abs(int(bar2.maximum()) - int(bar2.value())) > 2:
                    self._scroll_programmatic = True
                    try:
                        bar2.setValue(bar2.maximum())
                    finally:
                        self._scroll_programmatic = False
            self._sync_jump_btn()

        anim.finished.connect(_done)
        anim.start()

    def _cancel_scroll_animation(self) -> None:
        anim = self._scroll_anim
        self._scroll_anim = None
        self._scroll_animating = False
        if anim is not None:
            try:
                anim.stop()
            except Exception:
                pass

    def _ensure_visible_assistants_rendered(self) -> None:
        for w in self._widgets_by_id.values():
            if isinstance(w, AssistantMessageWidget) and w.needs_lazy_render():
                if self._assistant_in_viewport(w):
                    w.ensure_content_rendered()
        if self._live_assistant is not None:
            self._live_assistant.ensure_content_rendered()

    def eventFilter(self, obj, event) -> bool:  # noqa: N802
        if obj is self._scroll.viewport() and event.type() == QEvent.Type.Wheel:
            dy = int(event.angleDelta().y())
            # Qt：正 dy = 滚轮上滑 = 内容下移 = 离开底部
            if dy > 0:
                self._mark_user_scroll_away()
            elif dy < 0 and self._is_near_bottom() and not self._user_intent_active():
                self._set_pinned(True)
        return super().eventFilter(obj, event)

    def _on_scrollbar_pressed(self) -> None:
        if self._is_far_from_bottom() or not self._is_near_bottom():
            # 拖动滑块离开底部附近时视为阅读意图
            if self._is_far_from_bottom():
                self._mark_user_scroll_away()

    def _on_scroll(self, value: int) -> None:
        del value  # 以当前 bar 状态为准
        if self._scroll_programmatic or self._scroll_animating:
            return
        if self._user_intent_active():
            self._set_pinned(False)
            self._ensure_visible_assistants_rendered()
            return
        # 滞回：跟随中需越过 FAR 才离开；阅读中回到 NEAR 才跟随
        if self._scroll_pinned:
            if self._is_far_from_bottom():
                self._set_pinned(False)
        else:
            if self._is_near_bottom():
                self._set_pinned(True)
        self._ensure_visible_assistants_rendered()

    def _on_jump_latest(self) -> None:
        self._pin_and_scroll_to_end(animate=True)

    def _sync_jump_btn(self) -> None:
        bar = self._scroll.verticalScrollBar()
        show = (
            not self._scroll_pinned
            and int(bar.maximum()) > 0
            and not self._is_near_bottom()
        )
        was_visible = self._jump_btn.isVisible()
        self._jump_btn.setVisible(show)
        if show:
            self._position_jump_btn()
            if self._jump_opacity is not None:
                self._jump_opacity.setOpacity(1.0 if show else 0.0)
        elif was_visible and self._jump_opacity is not None:
            self._jump_opacity.setOpacity(0.0)

    def _position_jump_btn(self) -> None:
        margin = 16
        btn = self._jump_btn
        btn.adjustSize()
        x = max(margin, self.width() - btn.width() - margin)
        y = max(margin, self.height() - btn.height() - margin)
        btn.move(x, y)
        btn.raise_()

    def resizeEvent(self, event) -> None:  # noqa: N802
        super().resizeEvent(event)
        if self._jump_btn.isVisible():
            self._position_jump_btn()

    def apply_theme(self) -> None:
        dark = is_app_dark()
        # 与 body 同底：不再铺一层 background「灰井」，消除白卡叠灰底
        border = tokens.color("border", dark=dark)
        subtle = tokens.color("border-subtle", dark=dark)
        fg = text_primary()
        muted = text_muted()
        hover = tokens.state_layer_hover(dark=dark)
        ui = tokens.font_stack("ui")
        self.setStyleSheet(
            f"""
            QWidget#TestMgmtTranscriptHost {{
                background: transparent;
                border: none;
            }}
            QScrollArea#TestMgmtTranscriptScroll {{
                background: transparent;
                border: none;
            }}
            QScrollArea#TestMgmtTranscriptScroll > QWidget {{
                background: transparent;
            }}
            QWidget#TestMgmtTranscriptViewport {{
                background: transparent;
            }}
            QFrame#TestMgmtTranscriptColumn {{
                background: transparent;
                border: none;
            }}
            QPushButton#TmJumpLatestBtn {{
                background: transparent;
                color: {muted};
                border: 1px solid {subtle};
                border-radius: {tokens.radius("pill")}px;
                padding: 4px 10px;
                font-family: {ui};
                font-size: 11px;
                font-weight: 500;
            }}
            QPushButton#TmJumpLatestBtn:hover {{
                background: {hover};
                color: {fg};
                border-color: {border};
            }}
            """
        )
        if self._jump_opacity is not None:
            self._jump_btn.setGraphicsEffect(self._jump_opacity)
            self._jump_opacity.setOpacity(1.0 if self._jump_btn.isVisible() else 0.0)
        try:
            self._scroll.viewport().setAutoFillBackground(False)
        except Exception:
            pass
        for w in self._widgets_by_id.values():
            apply = getattr(w, "apply_theme", None)
            if callable(apply):
                apply()
        if self._live_thinking is not None:
            self._live_thinking.apply_theme()
        if self._live_assistant is not None:
            self._live_assistant.apply_theme()
        if self._turn_status is not None:
            self._turn_status.apply_theme()
        self._sync_jump_btn()

    # 兼容旧测试：拼出可读 HTML/文本快照
    @property
    def _prefix_html(self) -> str:
        parts: list[str] = []
        for item in self._items:
            parts.append(f"[{item.kind}] {item.title} {item.body}")
            widget = self._widgets_by_id.get(item.id)
            if isinstance(widget, ThinkingBlockWidget):
                parts.append("深度思考")
                if not widget.is_collapsed():
                    parts.append(widget.body_text())
            elif isinstance(widget, StepBlockWidget):
                parts.append(item.title or "执行步骤")
        return "\n".join(parts)

    def _document_html(self) -> str:
        """兼容旧测例：返回当前可见文本快照。"""
        chunks: list[str] = [self._prefix_html]
        if self._live_thinking is not None:
            chunks.append("深度思考")
            if self._live_thinking.is_collapsed() is False or not self._thinking_buffer:
                if not self._thinking_buffer.strip():
                    chunks.append("深度思考中")
                    chunks.append("tm-thinking-card")
                else:
                    chunks.append(self._thinking_buffer)
                    chunks.append("tm-thinking-card")
                    chunks.append("深度思考")
        if self._live_assistant is not None:
            chunks.append("助手")
            chunks.append(self._assistant_buffer)
        return "\n".join(chunks)
