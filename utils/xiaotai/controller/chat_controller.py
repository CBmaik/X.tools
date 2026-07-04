from __future__ import annotations

import time
from typing import TYPE_CHECKING

from PyQt6.QtCore import QEvent, QPoint, QRect, Qt, QThreadPool, QTimer
from PyQt6.QtWidgets import QApplication, QWidget

from components.ai.alm_data_tools import is_alm_db_available
from components.ai.alm_query_slots import AlmQuerySlots, empty_slots
from components.ai.alm_tool_registry import should_handle_as_data_query
from components.ai.alm_ui_context import effective_scope_for_prompt, resolve_alm_query_scope, sanitize_scope
from utils.xiaotai.llm.conversation import (
    build_openai_messages,
    conversation_turn_count,
    trim_messages,
)
from utils.xiaotai.llm.query_task import (
    AlmDataQuerySignals,
    AlmDataQueryTask,
    DeepSeekChatTask,
    LocalAlmToolQuerySignals,
    LocalAlmToolQueryTask,
)
from utils.xiaotai.llm.config_store import API_KEY_KEY, SYSTEM_PROMPT_KEY
from utils.xiaotai.llm.deepseek_stream import STREAM_ENABLED_KEY, THINKING_ENABLED_KEY
from utils.xiaotai.components.chat_popups import (
    XiaotaiInputPopup,
    XiaotaiReplyPopup,
    _XiaotaiHostWindowBridge,
)
from utils.xiaotai.tools.device_crud_tools import device_crud_tools
from utils.xiaotai.components.mascot_avatar import MascotVisualState
from utils.xiaotai.components.bubble_timing import record_xiaotai_chat_opened
from utils.xiaotai.components.speech_bubble import hide_xiaotai_hover_bubble, hide_xiaotai_speech
from utils.xiaotai.support.dialog_overlay import dialog_overlay_controller
from utils.xiaotai.support.draggable_popup import clamp_popup_to_screen
from utils.logger import global_logger
from utils.xiaotai.support.text_limits import append_bounded

if TYPE_CHECKING:
    from main_window import MainWindow


class XiaotaiUiController:
    POPUP_WIDTH_BASE = 720
    POPUP_WIDTH_MIN = 620
    POPUP_WIDTH_MAX = 860
    INPUT_WIDTH_ANCHORED_BASE = 460
    INPUT_WIDTH_ANCHORED_MIN = 360
    INPUT_WIDTH_ANCHORED_MAX = 540
    ANCHOR_GAP = 10
    FOCUS_OVERLAY_OPACITY = 0.46
    POPUP_MARGIN = 16
    POPUP_GAP = 12
    REPLY_ABSOLUTE_MIN_HEIGHT = 160
    SIDEBAR_GAP = 12
    MAX_STREAM_BUFFER_CHARS = 240_000

    def __init__(self, host: "MainWindow", anchor: QWidget):
        self.host = host
        self._anchor = anchor
        self._pool = QThreadPool.globalInstance()
        self._task: DeepSeekChatTask | AlmDataQueryTask | None = None
        self._messages: list[dict[str, str]] = []
        self._streaming = False
        self._assistant_buffer = ""
        self._thinking_buffer = ""
        self._stream_chunks_seen = False
        self._alm_pipeline = False
        self._status_tick_at = 0.0
        self.input_popup: XiaotaiInputPopup | None = None
        self.reply_popup: XiaotaiReplyPopup | None = None
        self._alm_scope: dict | None = None
        self._session_open = False
        self._popups_suppressed = False
        self._overlay_acquired = False
        self._host_sync = _XiaotaiHostWindowBridge(self)

        # 单一信号对象 + 单次 connect，避免双路槽导致流式正文重复。
        self._chat_signals = AlmDataQuerySignals()
        queued = Qt.ConnectionType.QueuedConnection
        self._chat_signals.status.connect(self._on_status, queued)
        self._chat_signals.thinking_chunk.connect(self._on_thinking_chunk, queued)
        self._chat_signals.chunk.connect(self._on_chunk, queued)
        self._chat_signals.finished.connect(self._on_finished, queued)
        self._chat_signals.error.connect(self._on_error, queued)

        self._local_tool_signals = LocalAlmToolQuerySignals()
        self._local_tool_signals.finished.connect(self._on_local_tool_finished, queued)
        self._local_tool_signals.empty.connect(self._on_local_tool_empty, queued)
        self._local_tool_signals.error.connect(self._on_local_tool_error, queued)
        self._local_tool_prompt = ""
        self._query_slots: AlmQuerySlots = empty_slots()

    @property
    def is_open(self) -> bool:
        return self._session_open

    def toggle(self) -> None:
        if self.is_open:
            self.close_all()
            return
        self.open_input()

    def open_input(self) -> None:
        hide_xiaotai_speech(restore_hover=False)
        hide_xiaotai_hover_bubble()
        record_xiaotai_chat_opened()
        auto = getattr(self.host, "_xiaotai_autonomous", None)
        if auto is not None:
            auto.on_chat_opened()
        self._session_open = True
        if self.input_popup is None:
            self.input_popup = XiaotaiInputPopup(self._anchor, self)
        if self._is_desktop_floating_anchor():
            self._show_open_popups()
        elif self.host.isMinimized() or not self.host.isVisible():
            self._suppress_popups_for_host()
        else:
            self._show_open_popups()
        self._sync_sidebar_checked(True)

    def _show_open_popups(self) -> None:
        self._sync_popup_window_attachment()
        self._show_focus_overlay()
        if self.input_popup is None:
            return
        self.input_popup.show()
        self.input_popup.raise_()
        if self.reply_popup is not None and self._reply_should_be_visible():
            self.reply_popup.show()
            self.reply_popup.raise_()
        self.relayout_popups()
        self.input_popup.activateWindow()
        self.input_popup.focus_prompt()
        self._refresh_idle_status()

    def _show_focus_overlay(self) -> None:
        if self._is_desktop_floating_anchor():
            self._raise_ai_chrome()
            return
        if self._overlay_acquired:
            self._raise_ai_chrome()
            return
        overlay = dialog_overlay_controller.acquire(
            self.host,
            target_opacity=self.FOCUS_OVERLAY_OPACITY,
        )
        self._overlay_acquired = True
        overlay.clicked.connect(self._on_focus_overlay_clicked, Qt.ConnectionType.UniqueConnection)
        fade = overlay.create_fade_animation(overlay._target_opacity, duration_ms=240)
        fade.start()
        self._raise_ai_chrome()

    def _hide_focus_overlay(self, *, immediate: bool = True) -> None:
        if not self._overlay_acquired:
            return
        overlay = dialog_overlay_controller.get_overlay(self.host)
        if overlay is not None:
            try:
                overlay.clicked.disconnect(self._on_focus_overlay_clicked)
            except (TypeError, RuntimeError):
                pass
        self._overlay_acquired = False
        dialog_overlay_controller.release(self.host, immediate=immediate)

    def _on_focus_overlay_clicked(self) -> None:
        if self.is_open:
            self.close_all()

    def _raise_ai_chrome(self) -> None:
        overlay = dialog_overlay_controller.get_overlay(self.host)
        if overlay is not None and overlay.isVisible():
            overlay.raise_()
        floating = getattr(self.host, "xiaotai_floating_icon", None)
        if floating is not None:
            floating.show()
            floating.raise_()
        if self.input_popup is not None and self.input_popup.isVisible():
            self.input_popup.raise_()
        if self.reply_popup is not None and self.reply_popup.isVisible():
            self.reply_popup.raise_()

    def _reply_should_be_visible(self) -> bool:
        if self.reply_popup is None:
            return False
        if self._streaming:
            return True
        return bool(self.reply_popup._plain_buffer.strip())

    def _host_frame_global(self) -> QRect:
        return self.host.frameGeometry()

    def _uses_floating_anchor(self) -> bool:
        return getattr(self._anchor, "objectName", lambda: "")() == "XiaotaiFloatingIcon"

    def _is_desktop_floating_anchor(self) -> bool:
        if not self._uses_floating_anchor():
            return False
        is_desktop = getattr(self._anchor, "is_desktop_floating", None)
        return bool(is_desktop() if callable(is_desktop) else False)

    def _screen_available_rect(self, at_global: QPoint) -> QRect:
        screen = QApplication.screenAt(at_global) or QApplication.primaryScreen()
        if screen is None:
            return QRect(0, 0, 1920, 1080)
        return screen.availableGeometry()

    def _popup_bounds_rect(self, ref_global: QPoint) -> QRect:
        if self._is_desktop_floating_anchor():
            return self._screen_available_rect(ref_global)
        return self._host_frame_global()

    def _popups_can_show(self) -> bool:
        if self._popups_suppressed:
            return False
        if self._is_desktop_floating_anchor():
            return True
        return self.host.isVisible() and not self.host.isMinimized()

    def _sync_popup_window_attachment(self) -> None:
        desktop = self._is_desktop_floating_anchor()
        for popup in (self.input_popup, self.reply_popup):
            if popup is None:
                continue
            was_visible = popup.isVisible()
            if desktop:
                if popup.parent() is not None:
                    popup.hide()
                    popup.setParent(None)
                    popup.setWindowFlags(
                        Qt.WindowType.Tool
                        | Qt.WindowType.FramelessWindowHint
                        | Qt.WindowType.WindowStaysOnTopHint
                    )
                    from utils.xiaotai.support.win_no_taskbar import apply_no_taskbar

                    QTimer.singleShot(0, lambda p=popup: apply_no_taskbar(p, owner=self.host))
            elif popup.parent() is not self.host:
                popup.hide()
                popup.setParent(self.host)
                popup.setWindowFlags(
                    Qt.WindowType.Tool | Qt.WindowType.FramelessWindowHint
                )
            should_show = was_visible or (
                self._session_open and popup is self.input_popup
            )
            if should_show:
                popup.show()

    def on_floating_mode_changed(self) -> None:
        self._sync_popup_window_attachment()
        if self._session_open and self._popups_can_show():
            self.relayout_popups()
            self._raise_ai_chrome()

    def _anchor_global_rect(self) -> QRect:
        anchor = self._anchor
        if anchor is None or not anchor.isVisible():
            return QRect()
        top_left = anchor.mapToGlobal(QPoint(0, 0))
        return QRect(top_left, anchor.size())

    def effective_popup_width(self) -> int:
        if self._uses_floating_anchor():
            anchor = self._anchor_global_rect()
            if anchor.isValid():
                bounds = self._popup_bounds_rect(anchor.center())
                space_right = (
                    bounds.right() - anchor.right() - self.ANCHOR_GAP - self.POPUP_MARGIN
                )
                space_left = (
                    anchor.left() - bounds.left() - self.ANCHOR_GAP - self.POPUP_MARGIN
                )
                if self._is_desktop_floating_anchor():
                    available = space_right
                    if available < self.INPUT_WIDTH_ANCHORED_MIN:
                        available = max(space_right, space_left)
                else:
                    available = max(space_right, space_left)
                return max(
                    self.INPUT_WIDTH_ANCHORED_MIN,
                    min(
                        self.INPUT_WIDTH_ANCHORED_MAX,
                        min(self.INPUT_WIDTH_ANCHORED_BASE, available),
                    ),
                )
            return self.INPUT_WIDTH_ANCHORED_BASE

        host = self._host_frame_global()
        sidebar_w = self.host.sidebar.width() if hasattr(self.host, "sidebar") else 0
        left_stack = getattr(self.host, "left_stack", None)
        left_w = left_stack.width() if left_stack is not None else 340
        available = host.width() - sidebar_w - left_w - self.POPUP_MARGIN * 2 - self.SIDEBAR_GAP
        return max(
            self.POPUP_WIDTH_MIN,
            min(self.POPUP_WIDTH_MAX, max(self.POPUP_WIDTH_BASE, available)),
        )

    def _reply_space_above(self, input_top_y: int, *, ref_x: int) -> int:
        bounds = self._popup_bounds_rect(QPoint(ref_x, input_top_y))
        return max(0, input_top_y - bounds.top() - self.POPUP_MARGIN - self.POPUP_GAP)

    def _reply_space_below(self, input_bottom_y: int, *, ref_x: int) -> int:
        bounds = self._popup_bounds_rect(QPoint(ref_x, input_bottom_y))
        return max(0, bounds.bottom() - self.POPUP_MARGIN - input_bottom_y - self.POPUP_GAP)

    def _pick_reply_placement(
        self, input_top_y: int, input_height: int, *, ref_x: int
    ) -> tuple[bool, int]:
        """返回 (是否放在输入框上方, 可用最大高度)。"""
        space_above = self._reply_space_above(input_top_y, ref_x=ref_x)
        space_below = self._reply_space_below(input_top_y + input_height, ref_x=ref_x)
        pref_min = XiaotaiReplyPopup.POPUP_MIN_HEIGHT
        abs_min = self.REPLY_ABSOLUTE_MIN_HEIGHT
        cap = XiaotaiReplyPopup.POPUP_MAX_HEIGHT

        if not self._uses_floating_anchor():
            host = self._host_frame_global()
            chrome = 150
            available = (
                host.height()
                - self.POPUP_MARGIN * 2
                - input_height
                - self.POPUP_GAP
                - chrome
            )
            return True, max(abs_min, min(cap, available))

        if space_above >= pref_min:
            return True, min(cap, space_above)
        if space_below >= pref_min:
            return False, min(cap, space_below)
        if space_above >= space_below:
            return True, max(abs_min, min(cap, space_above))
        return False, max(abs_min, min(cap, space_below))

    def effective_reply_max_height(
        self, input_top_y: int, input_height: int, *, above: bool, ref_x: int
    ) -> int:
        if above:
            available = self._reply_space_above(input_top_y, ref_x=ref_x)
        else:
            available = self._reply_space_below(input_top_y + input_height, ref_x=ref_x)

        if not self._uses_floating_anchor():
            host = self._host_frame_global()
            chrome = 150
            available = (
                host.height()
                - self.POPUP_MARGIN * 2
                - input_height
                - self.POPUP_GAP
                - chrome
            )

        return max(
            self.REPLY_ABSOLUTE_MIN_HEIGHT,
            min(XiaotaiReplyPopup.POPUP_MAX_HEIGHT, available),
        )

    def _input_popup_top_left(self, input_w: int, input_h: int) -> QPoint:
        margin = self.POPUP_MARGIN
        anchor = self._anchor_global_rect()
        if not anchor.isValid():
            host = self._host_frame_global()
            return QPoint(host.left() + margin, host.bottom() - margin - input_h)

        gap = self.ANCHOR_GAP
        bounds = self._popup_bounds_rect(anchor.center())
        x_right = anchor.right() + gap
        x_left = anchor.left() - gap - input_w

        if self._is_desktop_floating_anchor():
            if x_right + input_w <= bounds.right() - margin:
                x = x_right
            else:
                x = max(bounds.left() + margin, min(x_right, bounds.right() - margin - input_w))
        elif x_right + input_w <= bounds.right() - margin:
            x = x_right
        elif x_left >= bounds.left() + margin:
            x = x_left
        else:
            x = max(bounds.left() + margin, min(x_right, bounds.right() - margin - input_w))

        y = anchor.center().y() - input_h // 2
        return QPoint(x, y)

    def clamp_popup_top_left(self, popup: QWidget, top_left: QPoint) -> QPoint:
        if self._is_desktop_floating_anchor():
            return clamp_popup_to_screen(popup, top_left, margin=self.POPUP_MARGIN)

        host = self._host_frame_global()
        margin = self.POPUP_MARGIN
        max_x = host.right() - popup.width() - margin
        max_y = host.bottom() - popup.height() - margin
        x = max(host.left() + margin, min(top_left.x(), max_x))
        y = max(host.top() + margin, min(top_left.y(), max_y))
        return QPoint(x, y)

    def _suppress_popups_for_host(self) -> None:
        if self._popups_suppressed or self._is_desktop_floating_anchor():
            return
        self._hide_focus_overlay(immediate=True)
        if self.input_popup is not None and self.input_popup.isVisible():
            self.input_popup.hide()
        if self.reply_popup is not None and self.reply_popup.isVisible():
            self.reply_popup.hide()
        self._popups_suppressed = True

    def _restore_popups_for_host(self) -> None:
        if not self._popups_suppressed or not self._session_open:
            return
        self._popups_suppressed = False
        self._show_open_popups()

    def relayout_popups(self) -> None:
        if not self._popups_can_show():
            return
        self._sync_popup_window_attachment()
        input_popup = self.input_popup
        if input_popup is None or not input_popup.isVisible():
            return

        margin = self.POPUP_MARGIN
        gap = self.POPUP_GAP
        popup_w = self.effective_popup_width()

        input_popup.setFixedWidth(popup_w)
        input_popup.adjustSize()

        input_w = input_popup.width()
        input_h = input_popup.height()
        input_pos = self.clamp_popup_top_left(
            input_popup,
            self._input_popup_top_left(input_w, input_h),
        )
        input_popup.move(input_pos)

        reply = self.reply_popup
        reply_visible = reply is not None and reply.isVisible()
        if reply_visible:
            ref_x = input_pos.x() + input_w // 2
            bounds_top = self._popup_bounds_rect(QPoint(ref_x, input_pos.y())).top()
            reply_above, max_reply_h = self._pick_reply_placement(
                input_pos.y(), input_h, ref_x=ref_x
            )
            reply.resize_for_layout(popup_w, max_reply_h)
            reply.adjustSize()
            reply_h = min(reply.height(), max_reply_h)
            if reply_above:
                y_reply = input_pos.y() - gap - reply_h
                if y_reply < bounds_top + margin:
                    reply_above = False
                    max_reply_h = self.effective_reply_max_height(
                        input_pos.y(), input_h, above=False, ref_x=ref_x
                    )
                    reply.resize_for_layout(popup_w, max_reply_h)
                    reply.adjustSize()
                    reply_h = min(reply.height(), max_reply_h)
            if reply_above:
                y_reply = max(bounds_top + margin, input_pos.y() - gap - reply_h)
            else:
                y_reply = input_pos.y() + input_h + gap
            reply.move(
                self.clamp_popup_top_left(reply, QPoint(input_pos.x(), y_reply))
            )
            reply.raise_()

        self._raise_ai_chrome()

    def ensure_reply_popup(self) -> XiaotaiReplyPopup:
        if self.reply_popup is None:
            self.reply_popup = XiaotaiReplyPopup(self._anchor, self)
        if (
            not self._popups_suppressed
            and self._popups_can_show()
            and not self.reply_popup.isVisible()
        ):
            self.reply_popup.show()
        if self.reply_popup.isVisible():
            self.relayout_popups()
            self.reply_popup.raise_()
        return self.reply_popup

    def focus_input(self) -> None:
        self.open_input()
        if self.input_popup is not None:
            self.input_popup.focus_prompt()

    def submit_canned_prompt(self, text: str) -> None:
        prompt = text.strip()
        if not prompt:
            return
        self.open_input()
        if self.input_popup is not None and self.input_popup._input is not None:
            self.input_popup._input.setText(prompt)
        self.submit_prompt()

    def _refresh_idle_status(self) -> None:
        if self.reply_popup is None or self._streaming:
            return
        self.reply_popup.set_status("")

    def close_reply(self) -> None:
        if self.reply_popup is not None:
            self.reply_popup.hide()

    def close_all(self) -> None:
        self._session_open = False
        self._popups_suppressed = False
        self._hide_focus_overlay(immediate=True)
        if self._streaming:
            self.stop_generation()
        if self.input_popup is not None:
            self.input_popup.hide()
        if self.reply_popup is not None:
            self.reply_popup.compact_memory()
            self.reply_popup.hide()
        self._release_query_scope()
        self._sync_sidebar_checked(False)
        # 隐藏悬浮图标
        floating = getattr(self.host, "xiaotai_floating_icon", None)
        if floating is not None:
            floating.hide()

    def shutdown(self) -> None:
        self.close_all()
        if self._task is not None:
            if hasattr(self._task, "cancel"):
                self._task.cancel()
            self._task = None
        self._messages.clear()
        self._assistant_buffer = ""
        self._thinking_buffer = ""
        if self.reply_popup is not None:
            self.reply_popup.compact_memory(force_clear=True)
        if self.input_popup is not None:
            self.input_popup.clear_prompt()
        for signals in (self._chat_signals, self._local_tool_signals):
            for name in ("status", "thinking_chunk", "chunk", "finished", "error", "empty"):
                signal = getattr(signals, name, None)
                if signal is not None:
                    try:
                        signal.disconnect()
                    except (TypeError, RuntimeError):
                        pass

    # ==================== 设备CRUD接口 ====================

    def _get_tab_title(self) -> str | None:
        """获取当前活动页签标题（内部方法）"""
        tab_manager = getattr(self.host, "mqtt_tab_manager", None)
        if tab_manager is None:
            return None
        active_index = tab_manager.active_tab_index
        if 0 <= active_index < len(tab_manager.tab_labels):
            return tab_manager.tab_labels[active_index].text()
        return None

    def get_current_tab_title(self) -> str | None:
        """获取当前活动页签标题"""
        return self._get_tab_title()

    def query_devices(self) -> list | None:
        """查询当前页签的设备列表"""
        tab_title = self._get_tab_title()
        return device_crud_tools.query_devices(tab_title) if tab_title else None

    def query_devices_async(self, callback) -> None:
        """异步查询当前页签的设备列表"""
        tab_title = self._get_tab_title()
        if tab_title:
            device_crud_tools.query_devices_async(tab_title, callback)
        else:
            callback([])

    def create_device(self, name: str, dev_key: str, dev_sn: str = "", param_data=None) -> tuple[bool, str]:
        """创建新设备"""
        tab_title = self._get_tab_title()
        return device_crud_tools.create_device(tab_title, name, dev_key, dev_sn, param_data) if tab_title else (False, "无法获取当前页签")

    def update_device(self, device_id: int, updates: dict) -> tuple[bool, str]:
        """更新设备信息"""
        tab_title = self._get_tab_title()
        return device_crud_tools.update_device(tab_title, device_id, updates) if tab_title else (False, "无法获取当前页签")

    def delete_device(self, device_id: int) -> tuple[bool, str]:
        """删除设备"""
        tab_title = self._get_tab_title()
        return device_crud_tools.delete_device(tab_title, device_id) if tab_title else (False, "无法获取当前页签")

    def query_points(self, device_id: int) -> list | None:
        """查询设备测点列表"""
        tab_title = self._get_tab_title()
        return device_crud_tools.query_points(tab_title, device_id) if tab_title else None

    def create_point(self, device_id: int, point_data: dict) -> tuple[bool, str]:
        """创建测点"""
        tab_title = self._get_tab_title()
        return device_crud_tools.create_point(tab_title, device_id, point_data) if tab_title else (False, "无法获取当前页签")

    def update_point(self, device_id: int, point_key: str, updates: dict) -> tuple[bool, str]:
        """更新测点"""
        tab_title = self._get_tab_title()
        return device_crud_tools.update_point(tab_title, device_id, point_key, updates) if tab_title else (False, "无法获取当前页签")

    def delete_point(self, device_id: int, point_key: str) -> tuple[bool, str]:
        """删除测点"""
        tab_title = self._get_tab_title()
        return device_crud_tools.delete_point(tab_title, device_id, point_key) if tab_title else (False, "无法获取当前页签")

    def query_events(self, device_id: int) -> list | None:
        """查询设备事件列表"""
        tab_title = self._get_tab_title()
        return device_crud_tools.query_events(tab_title, device_id) if tab_title else None

    def query_services(self, device_id: int) -> list | None:
        """查询设备服务列表"""
        tab_title = self._get_tab_title()
        return device_crud_tools.query_services(tab_title, device_id) if tab_title else None

    def _release_query_scope(self) -> None:
        scope = self._alm_scope
        if isinstance(scope, dict):
            scope.pop("_live_host", None)
        self._alm_scope = None

    def reset_conversation(self) -> None:
        if self._streaming:
            self.stop_generation()
        self._messages = []
        self._assistant_buffer = ""
        self._thinking_buffer = ""
        self._release_query_scope()
        self._query_slots = empty_slots()
        if self.reply_popup is not None:
            self.reply_popup.compact_memory(force_clear=True)
            self.reply_popup.set_status("已开启新对话 · 可多轮追问")
        self.focus_input()

    def apply_theme(self) -> None:
        if self.input_popup is not None:
            self.input_popup.apply_theme()
        if self.reply_popup is not None:
            self.reply_popup.apply_theme()

    def _present_local_answer(self, prompt: str, answer: str) -> None:
        if self.input_popup is not None:
            self.input_popup.clear_prompt()
        self._messages.append({"role": "user", "content": prompt})
        self._messages.append({"role": "assistant", "content": answer})
        self._messages = trim_messages(self._messages)
        reply = self.ensure_reply_popup()
        if conversation_turn_count(self._messages) <= 1:
            reply.set_plain_text("")
        reply.append_user_message(prompt)
        reply.begin_assistant_reply()
        reply.set_stream_active(True)
        reply.set_assistant_body(f"{answer}\n")
        reply.end_stream_render()
        turn = conversation_turn_count(self._messages)
        reply.set_status(f"本地数据 · 第 {turn} 轮")
        global_logger.info("[AI] local data answer, chars=%s turn=%s", len(answer), turn)

    def _start_local_tool_query(self, prompt: str) -> None:
        self._local_tool_prompt = prompt
        self.input_popup.clear_prompt()
        reply = self.ensure_reply_popup()
        turn = conversation_turn_count(self._messages) + 1
        reply.append_user_message(prompt)
        reply.begin_assistant_reply()
        reply.set_status(f"正在查询本地库… · 第 {turn} 轮")
        reply.set_busy(True)
        self.input_popup.set_busy(True)
        self._streaming = True
        self._sync_floating_mascot()
        task = LocalAlmToolQueryTask(
            prompt,
            allow_analysis_snapshot=True,
            scope=self._query_scope,
            alm_scope=sanitize_scope(self._alm_scope),
            query_slots=self._query_slots,
            signals=self._local_tool_signals,
        )
        self._task = task
        self._pool.start(task)

    def _on_local_tool_finished(self, answer: str) -> None:
        if getattr(self.host, "_runtime_resources_shutdown", False):
            return
        prompt = self._local_tool_prompt
        self._streaming = False
        if isinstance(self._task, LocalAlmToolQueryTask) and self._task.updated_slots is not None:
            self._query_slots = self._task.updated_slots
        self._task = None
        if self.input_popup is not None:
            self.input_popup.set_busy(False)
        if self.reply_popup is not None:
            self.reply_popup.set_busy(False)
        self._sync_floating_mascot()
        if prompt and answer:
            self._present_local_answer(prompt, answer)

    def _on_local_tool_empty(self) -> None:
        prompt = self._local_tool_prompt
        self._streaming = False
        self._task = None
        if self.input_popup is not None:
            self.input_popup.set_busy(False)
        if self.reply_popup is not None:
            self.reply_popup.set_busy(False)
        self._sync_floating_mascot()
        reply = self.ensure_reply_popup()
        reply.set_plain_text(
            "[提示] 该问题需要智能分析，请配置 API Key；"
            "或改用更具体的统计问法（如「有多少进行中的缺陷」）。"
        )
        reply.set_status("需要配置")
        if prompt:
            global_logger.info("[AI] local tool empty for prompt=%s", prompt[:80])

    def _on_local_tool_error(self, error_text: str) -> None:
        self._streaming = False
        self._task = None
        if self.input_popup is not None:
            self.input_popup.set_busy(False)
        if self.reply_popup is not None:
            self.reply_popup.set_busy(False)
        self._sync_floating_mascot()
        reply = self.ensure_reply_popup()
        reply.set_plain_text(f"[提示] {error_text}")
        reply.set_status("查询失败")

    def handle_input_key(self, watched, event) -> bool:
        if self.input_popup is None or self.input_popup._input is not watched:
            return False
        if event.type() != QEvent.Type.KeyPress:
            return False
        if event.key() in {Qt.Key.Key_Return, Qt.Key.Key_Enter}:
            self.submit_prompt()
            return True
        return False

    def submit_prompt(self) -> None:
        if self._streaming or self.input_popup is None:
            return
        prompt = self.input_popup.prompt_text()
        if not prompt:
            return

        self._alm_scope = resolve_alm_query_scope(self.host)
        self._query_scope = effective_scope_for_prompt(prompt, self._alm_scope)

        config = self.input_popup.config_snapshot()
        has_api_key = bool(config.get(API_KEY_KEY))
        from components.bi.bi_ui_context import should_use_bi_dashboard_chat

        use_data_pipeline = should_handle_as_data_query(prompt, self._messages)
        if should_use_bi_dashboard_chat(self.host, prompt):
            use_data_pipeline = False

        if use_data_pipeline and not has_api_key:
            self._start_local_tool_query(prompt)
            return

        if not has_api_key and not use_data_pipeline:
            reply = self.ensure_reply_popup()
            reply.set_plain_text("[提示] 未配置 API Key，请在 config/deepseek_credentials.json 中填写。")
            reply.set_status("需要配置")
            return

        if not has_api_key:
            reply = self.ensure_reply_popup()
            reply.set_plain_text(
                "[提示] 该问题需要智能分析，请配置 API Key；"
                "或改用更具体的统计问法（如「有多少进行中的缺陷」）。"
            )
            reply.set_status("需要配置")
            return

        self.input_popup.clear_prompt()
        self._messages.append({"role": "user", "content": prompt})
        self._messages = trim_messages(self._messages)
        turn = conversation_turn_count(self._messages)

        reply = self.ensure_reply_popup()
        if turn <= 1:
            reply.set_plain_text("")
        thinking_mode = bool(config.get(THINKING_ENABLED_KEY, False))
        stream_mode = bool(config.get(STREAM_ENABLED_KEY, True))
        reply.append_user_message(prompt, thinking_mode=thinking_mode)
        reply.begin_assistant_reply(thinking_mode=thinking_mode)
        reply.set_stream_active(stream_mode)
        reply.set_busy(True)
        self.input_popup.set_busy(True)
        self._assistant_buffer = ""
        self._thinking_buffer = ""
        self._stream_chunks_seen = False
        self._status_tick_at = 0.0
        self._streaming = True
        self._sync_floating_mascot()

        if use_data_pipeline:
            db_ok, db_message = is_alm_db_available()
            if not db_ok:
                reply.append_plain_text(f"\n[提示] {db_message}\n")
                reply.set_status("需要同步数据")
                self._messages.pop()
                self.input_popup.set_busy(False)
                reply.set_busy(False)
                self._streaming = False
                return

            self._alm_pipeline = True
            reply.set_status(f"正在查询本地库… · 第 {turn} 轮")
            task = AlmDataQueryTask(
                prompt,
                list(self._messages),
                config=config,
                signals=self._chat_signals,
                alm_scope=sanitize_scope(self._alm_scope),
                query_slots=self._query_slots,
            )
            self._task = task
        else:
            self._alm_pipeline = False
            if not stream_mode:
                status = "正在生成文本…"
            elif thinking_mode:
                status = "正在思考…"
            else:
                status = "正在回答…"
            reply.set_status(f"{status} · 第 {turn} 轮")
            system_prompt = str(config[SYSTEM_PROMPT_KEY])
            request_messages = build_openai_messages(
                system_prompt=system_prompt,
                history=self._messages,
            )
            task = DeepSeekChatTask(
                request_messages,
                config=config,
                signals=self._chat_signals,
            )
            self._task = task
        self._pool.start(task)

    def _on_status(self, text: str) -> None:
        if self.reply_popup is not None and text:
            self.reply_popup.set_status(text)

    def _on_thinking_chunk(self, text: str) -> None:
        if not text or self._stream_chunks_seen:
            return
        self._thinking_buffer = append_bounded(
            self._thinking_buffer,
            text,
            self.MAX_STREAM_BUFFER_CHARS,
        )
        if self.reply_popup is not None:
            self.reply_popup.set_thinking_body(self._thinking_buffer)
            status = "正在思考并分析数据…" if self._alm_pipeline else "正在思考…"
            self._touch_stream_status(status)

    def stop_generation(self) -> None:
        if self._task is not None:
            self._task.cancel()
        if self.reply_popup is not None and self._streaming:
            stopped = (self._assistant_buffer or "").strip() or "（已停止）"
            self.reply_popup.set_assistant_body(stopped)
            self.reply_popup.end_stream_render()
        self._finish_streaming("已停止")

    def _touch_stream_status(self, text: str) -> None:
        if self.reply_popup is None or not text:
            return
        now = time.monotonic()
        if now - self._status_tick_at < 0.35:
            return
        self._status_tick_at = now
        self.reply_popup.set_status(text)

    def _on_chunk(self, text: str) -> None:
        if getattr(self.host, "_runtime_resources_shutdown", False):
            return
        if not text:
            return
        first_content = not self._stream_chunks_seen
        self._stream_chunks_seen = True
        self._assistant_buffer = append_bounded(
            self._assistant_buffer,
            text,
            self.MAX_STREAM_BUFFER_CHARS,
        )
        if self.reply_popup is not None:
            if first_content:
                self.reply_popup.collapse_thinking_section()
            self.reply_popup.set_assistant_body(self._assistant_buffer)
            self._touch_stream_status("正在回答…")

    def _on_finished(self, full_text: str) -> None:
        if isinstance(self._task, AlmDataQueryTask) and self._task.updated_slots is not None:
            self._query_slots = self._task.updated_slots
        content = (self._assistant_buffer or full_text or "").strip()
        if self.reply_popup is not None:
            if content:
                self.reply_popup.collapse_thinking_section()
                self.reply_popup.set_assistant_body(content)
            else:
                self.reply_popup.set_assistant_body("[提示] 模型未返回文本内容。")
            self.reply_popup.end_stream_render()
        if content:
            self._messages.append({"role": "assistant", "content": content})
            self._messages = trim_messages(self._messages)
        self._task = None
        global_logger.info("[AI] chat finished, chars=%s", len(content))
        done_status = "数据分析完成" if self._alm_pipeline else "完成"
        self._finish_streaming(done_status)

    def _on_error(self, error_text: str) -> None:
        global_logger.error("[AI] chat failed: %s", error_text)
        if self.reply_popup is not None:
            self.reply_popup.set_assistant_body(f"[错误] {error_text}")
            self.reply_popup.end_stream_render()
        self._task = None
        self._finish_streaming("请求失败")

    def _finish_streaming(self, status: str) -> None:
        self._streaming = False
        self._sync_floating_mascot()
        self._alm_pipeline = False
        self._assistant_buffer = ""
        self._thinking_buffer = ""
        self._stream_chunks_seen = False
        if self.input_popup is not None:
            self.input_popup.set_busy(False)
        if self.reply_popup is not None:
            if self.reply_popup._stream_active:
                self.reply_popup.end_stream_render()
            else:
                self.reply_popup.flush_markdown_render()
            self.reply_popup.set_busy(False)
            if status in {"完成", "数据分析完成", "本地数据"}:
                self.reply_popup.set_status("")
            else:
                self.reply_popup.set_status(status)
            self.relayout_popups()

    def _sync_floating_mascot(self) -> None:
        floating = getattr(self.host, "xiaotai_floating_icon", None)
        if floating is None:
            return
        if self._streaming:
            floating.set_mascot_state(MascotVisualState.BUSY)
        elif self._session_open:
            floating.set_mascot_state(MascotVisualState.ACTIVE)
        else:
            floating.set_mascot_state(MascotVisualState.IDLE)
        floating.raise_()

    def _sync_sidebar_checked(self, checked: bool) -> None:
        self._sync_floating_mascot()
        if checked:
            return
        left_stack = getattr(self.host, "left_stack", None)
        sidebar = getattr(self.host, "sidebar", None)
        if left_stack is not None and sidebar is not None:
            index = left_stack.currentIndex()
            page = "http" if index == 1 else "mqtt"
            sidebar.set_active_button(page)
