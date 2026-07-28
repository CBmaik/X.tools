from __future__ import annotations

import time
from typing import TYPE_CHECKING

from PyQt6.QtCore import Qt
from PyQt6.QtGui import QColor
from PyQt6.QtWidgets import (
    QApplication,
    QFrame,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QTextEdit,
    QVBoxLayout,
    QWidget,
)

from components.common.ui_debounce import UiDebounceTimer
from components.common.close_x_button import CloseXButton, close_x_centering_qss
from components.ai.xiaotai_markdown import (
    build_assistant_message_html,
    chat_plain_to_html,
    chat_prefix_to_html,
    compose_chat_html,
    text_needs_markdown_render,
    xiaotai_markdown_document_style,
)
from components.ai.xiaotai_popup_base import _DraggableHeader, _XiaotaiPopupBase
from components.common.cursor_helper import apply_pointer_cursor
from utils.qt_font_utils import apply_document_stylesheet, configure_qtext_document_font, ensure_positive_point_size
from components.alm.support.text_limits import append_bounded, truncate_text
from components.alm.theme_bridge.component_styles import (
    xiaotai_popup_body_frame_style,
    xiaotai_popup_chip_style,
    xiaotai_popup_close_btn_style,
    xiaotai_popup_footer_frame_style,
    xiaotai_popup_header_divider_style,
    xiaotai_popup_primary_btn_style,
    xiaotai_popup_reply_style,
    xiaotai_popup_status_chip_style,
    xiaotai_popup_stop_btn_style,
    xiaotai_popup_subtitle_style,
    xiaotai_popup_title_style,
    xiaotai_reply_surface_style,
)
from components.alm.support.scrollbar_helper import install_custom_scrollbars

if TYPE_CHECKING:
    from components.ai.xiaotai_chat_controller import XiaotaiChatController


class XiaotaiReplyPopup(_XiaotaiPopupBase):
    BODY_MIN_HEIGHT = 300
    POPUP_MIN_HEIGHT = 420
    POPUP_MAX_HEIGHT = 560
    MARKDOWN_RENDER_STEP = 72
    PLAIN_RENDER_STEP = 280
    THINKING_RENDER_STEP = 140
    RENDER_DEBOUNCE_MS = 100
    STREAM_MAX_RENDER_INTERVAL_MS = 280
    MAX_PLAIN_BUFFER_CHARS = 360_000

    def __init__(self, anchor: QWidget, controller: "XiaotaiChatController"):
        super().__init__(anchor, controller.host, object_name="XiaotaiReplyPopup")
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
        self._controller = controller
        self._surface: QFrame | None = None
        self._title_label: QLabel | None = None
        self._status_label: QLabel | None = None
        self._body: QTextEdit | None = None
        self._plain_buffer = ""
        self._last_render_len = 0
        self._defer_assistant = False
        self._thinking_section_active = False
        self._thinking_body_start = 0
        self._content_started = False
        self._assistant_body_start = 0
        self._last_stream_render_len = 0
        self._last_thinking_render_len = 0
        self._stream_active = False
        self._thinking_collapsed = False
        self._prefix_html_cache = ""
        self._prefix_cache_key = -1
        self._last_paint_at = 0.0
        self._scroll_follow = True
        self._pending_scroll_end = True
        self._render_debounce = UiDebounceTimer(
            self,
            self._on_render_debounced,
            delay_ms=self.RENDER_DEBOUNCE_MS,
        )
        self._build_ui()
        self.apply_theme()

    def _build_ui(self) -> None:
        width = self._controller.effective_popup_width()
        inner_width = width - 48
        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.setSpacing(0)

        self._surface = QFrame(self)
        self._surface.setObjectName("XiaotaiReplySurface")
        surface_layout = QVBoxLayout(self._surface)
        surface_layout.setContentsMargins(0, 0, 0, 0)
        surface_layout.setSpacing(0)
        outer.addWidget(self._surface)

        accent = QFrame(self._surface)
        accent.setObjectName("XiaotaiAccentBar")
        accent.setFixedHeight(2)
        surface_layout.addWidget(accent)

        content = QWidget(self._surface)
        content.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        layout = QVBoxLayout(content)
        layout.setContentsMargins(14, 10, 14, 12)
        layout.setSpacing(0)

        header = _DraggableHeader(self)
        header.setFixedHeight(38)
        header_layout = QHBoxLayout(header)
        header_layout.setContentsMargins(0, 0, 0, 0)
        header_layout.setSpacing(8)

        title_wrap = QVBoxLayout()
        title_wrap.setSpacing(0)
        title_wrap.setContentsMargins(0, 0, 0, 0)
        self._title_label = QLabel("小泰", header)
        title_wrap.addWidget(self._title_label)
        subtitle = QLabel("ALM 智能助手", header)
        subtitle.setObjectName("XiaotaiReplySubtitle")
        self._subtitle_label = subtitle
        title_wrap.addWidget(subtitle)
        header_layout.addLayout(title_wrap)
        header_layout.addStretch(1)

        self._stop_btn = QPushButton("停止", header)
        apply_pointer_cursor(self._stop_btn)
        self._stop_btn.clicked.connect(self._controller.stop_generation)
        header_layout.addWidget(self._stop_btn)

        close_btn = CloseXButton(header)
        close_btn.setFixedSize(22, 22)
        close_btn.clicked.connect(self._controller.close_reply)
        self._close_btn = close_btn
        header_layout.addWidget(close_btn)
        layout.addWidget(header)

        divider = QFrame(content)
        divider.setFrameShape(QFrame.Shape.HLine)
        divider.setStyleSheet(xiaotai_popup_header_divider_style())
        layout.addWidget(divider)
        layout.addSpacing(10)

        body_frame = QFrame(content)
        body_frame.setObjectName("XiaotaiReplyBodyFrame")
        body_layout = QVBoxLayout(body_frame)
        body_layout.setContentsMargins(0, 4, 0, 4)
        self._body = QTextEdit(body_frame)
        self._body.setObjectName("XiaotaiReplyBody")
        self._body.setReadOnly(True)
        self._body.setAcceptRichText(True)
        self._body.setMinimumHeight(self.BODY_MIN_HEIGHT)
        self._body.setMaximumWidth(inner_width)
        doc = self._body.document()
        self._body.setFont(ensure_positive_point_size(self._body.font(), default_pt=13))
        configure_qtext_document_font(doc, self._body, default_pt=13)
        apply_document_stylesheet(doc, xiaotai_markdown_document_style())
        doc.setDocumentMargin(8)
        install_custom_scrollbars(self._body)
        self._body.verticalScrollBar().valueChanged.connect(self._on_scroll_changed)
        body_layout.addWidget(self._body)
        layout.addWidget(body_frame, 1)
        layout.addSpacing(8)

        footer = QFrame(content)
        footer.setObjectName("XiaotaiReplyFooter")
        footer_layout = QHBoxLayout(footer)
        footer_layout.setContentsMargins(0, 0, 0, 0)
        footer_layout.setSpacing(8)
        self._status_label = QLabel("", footer)
        self._status_label.setVisible(False)
        footer_layout.addWidget(self._status_label, 0, Qt.AlignmentFlag.AlignVCenter)
        footer_layout.addStretch(1)
        copy_btn = QPushButton("复制", footer)
        apply_pointer_cursor(copy_btn)
        copy_btn.clicked.connect(self._copy_latest_reply)
        footer_layout.addWidget(copy_btn)
        continue_btn = QPushButton("继续提问", footer)
        apply_pointer_cursor(continue_btn)
        continue_btn.clicked.connect(self._controller.focus_input)
        footer_layout.addWidget(continue_btn)
        new_chat_btn = QPushButton("新对话", footer)
        apply_pointer_cursor(new_chat_btn)
        new_chat_btn.clicked.connect(self._controller.reset_conversation)
        footer_layout.addWidget(new_chat_btn)
        layout.addWidget(footer)
        self._copy_btn = copy_btn
        self._continue_btn = continue_btn
        self._new_chat_btn = new_chat_btn
        surface_layout.addWidget(content)

        self.setFixedWidth(width)
        self.setMinimumHeight(self.POPUP_MIN_HEIGHT)
        self.setMaximumHeight(self.POPUP_MAX_HEIGHT)
        self._content_widget = content

    def resize_for_layout(self, width: int, max_height: int) -> None:
        self.setFixedWidth(width)
        capped = max(
            self._controller.REPLY_ABSOLUTE_MIN_HEIGHT,
            min(max_height, self.POPUP_MAX_HEIGHT),
        )
        self.setMinimumHeight(min(self.POPUP_MIN_HEIGHT, capped))
        self.setMaximumHeight(capped)
        inner_width = width - 48
        if self._body is not None:
            body_min = max(120, capped - 150)
            self._body.setMinimumHeight(body_min)
            self._body.setMinimumWidth(inner_width)
            self._body.setMaximumWidth(inner_width)

    def apply_theme(self, _theme: str = "") -> None:
        super().apply_theme(_theme)
        inner_width = self._controller.effective_popup_width() - 48
        if self._surface is not None:
            self._surface.setStyleSheet(xiaotai_reply_surface_style())
        if self._title_label is not None:
            self._title_label.setStyleSheet(xiaotai_popup_title_style())
        if hasattr(self, "_subtitle_label"):
            self._subtitle_label.setStyleSheet(xiaotai_popup_subtitle_style())
        if self._status_label is not None:
            self._status_label.setStyleSheet(xiaotai_popup_status_chip_style())
        if self._body is not None:
            self._body.setMinimumWidth(inner_width)
            self._body.setMaximumWidth(inner_width)
            self._body.setStyleSheet(xiaotai_popup_reply_style())
            self._body.setFont(ensure_positive_point_size(self._body.font(), default_pt=13))
            doc = self._body.document()
            configure_qtext_document_font(doc, self._body, default_pt=13)
            apply_document_stylesheet(doc, xiaotai_markdown_document_style())
        body_frame = self.findChild(QFrame, "XiaotaiReplyBodyFrame")
        if body_frame is not None:
            body_frame.setStyleSheet(xiaotai_popup_body_frame_style())
        footer = self.findChild(QFrame, "XiaotaiReplyFooter")
        if footer is not None:
            footer.setStyleSheet(xiaotai_popup_footer_frame_style())
        if hasattr(self, "_close_btn"):
            self._close_btn.setStyleSheet(
                xiaotai_popup_close_btn_style() + close_x_centering_qss()
            )
        self._stop_btn.setStyleSheet(xiaotai_popup_stop_btn_style())
        chip_style = xiaotai_popup_chip_style()
        self._continue_btn.setStyleSheet(chip_style)
        self._new_chat_btn.setStyleSheet(chip_style)
        if hasattr(self, "_copy_btn"):
            self._copy_btn.setStyleSheet(chip_style)
        if self._plain_buffer:
            self._render_markdown(scroll_end=False)

    def compact_memory(self, *, force_clear: bool = False) -> None:
        if self._render_debounce.is_active():
            self._render_debounce.cancel()
        if force_clear:
            self._plain_buffer = ""
        elif len(self._plain_buffer) > self.MAX_PLAIN_BUFFER_CHARS:
            self._plain_buffer = truncate_text(
                self._plain_buffer,
                self.MAX_PLAIN_BUFFER_CHARS,
            )
        self._reset_stream_render_state()
        if self._body is not None:
            if force_clear or not self._plain_buffer.strip():
                self._body.clear()
            else:
                self._render_markdown(scroll_end=False, force_full=True)

    def _bound_plain_buffer(self, text: str) -> str:
        bounded = truncate_text(str(text or ""), self.MAX_PLAIN_BUFFER_CHARS)
        self._plain_buffer = bounded
        return bounded

    def _on_scroll_changed(self, value: int) -> None:
        if self._body is None:
            return
        bar = self._body.verticalScrollBar()
        self._scroll_follow = value >= bar.maximum() - 32

    def _schedule_render(self, *, scroll_end: bool = True, force: bool = False) -> None:
        self._pending_scroll_end = scroll_end
        if force:
            if self._render_debounce.is_active():
                self._render_debounce.cancel()
            self._on_render_debounced()
            return
        now = time.monotonic()
        if (
            self._stream_active
            and self._last_paint_at > 0
            and (now - self._last_paint_at) * 1000 >= self.STREAM_MAX_RENDER_INTERVAL_MS
        ):
            if self._render_debounce.is_active():
                self._render_debounce.cancel()
            self._on_render_debounced()
            return
        self._render_debounce.schedule()

    def _on_render_debounced(self) -> None:
        self._render_markdown(scroll_end=self._pending_scroll_end)

    def _should_paint_assistant(self, body: str) -> bool:
        if not body and not self._stream_active:
            return False
        step = (
            self.MARKDOWN_RENDER_STEP
            if text_needs_markdown_render(body)
            else self.PLAIN_RENDER_STEP
        )
        delta = len(body) - self._last_stream_render_len
        if delta >= step:
            return True
        if "\n" in body[-max(1, delta) :] and text_needs_markdown_render(body):
            return True
        return False

    def latest_assistant_plain(self) -> str:
        text = self._plain_buffer
        if "\n小泰\n" in text:
            return text.rsplit("\n小泰\n", 1)[-1].strip()
        return text.strip()

    def _copy_latest_reply(self) -> None:
        content = self.latest_assistant_plain()
        if not content:
            self.set_status("暂无回复可复制")
            return
        QApplication.clipboard().setText(content)
        self.set_status("已复制最新回复")

    def set_status(self, text: str) -> None:
        if self._status_label is not None:
            cleaned = str(text or "").strip()
            self._status_label.setText(cleaned)
            self._status_label.setVisible(bool(cleaned))

    def set_busy(self, busy: bool) -> None:
        self._stop_btn.setEnabled(busy)

    def set_plain_text(self, text: str) -> None:
        self._bound_plain_buffer(text)
        self._reset_stream_render_state()
        self._render_markdown(scroll_end=False)

    def _reset_stream_render_state(self) -> None:
        self._last_render_len = 0
        self._assistant_body_start = 0
        self._thinking_body_start = 0
        self._thinking_section_active = False
        self._content_started = False
        self._last_stream_render_len = 0
        self._last_thinking_render_len = 0
        self._stream_active = False
        self._thinking_collapsed = False
        self._prefix_html_cache = ""
        self._prefix_cache_key = -1
        self._last_paint_at = 0.0

    def set_stream_active(self, active: bool) -> None:
        self._stream_active = bool(active)
        if active:
            self._last_paint_at = 0.0
            if not self._content_started:
                self._schedule_render(scroll_end=True, force=True)

    def end_stream_render(self) -> None:
        """流式结束：停止防抖并做最终完整渲染（去掉光标）。"""
        self._stream_active = False
        if self._render_debounce.is_active():
            self._render_debounce.cancel()
        self._prefix_html_cache = ""
        self._prefix_cache_key = -1
        self._last_stream_render_len = 0
        self._last_render_len = len(self._plain_buffer)
        self._render_markdown(scroll_end=True, force_full=True)

    def _invalidate_prefix_cache(self) -> None:
        self._prefix_html_cache = ""
        self._prefix_cache_key = -1

    def _assistant_plain(self) -> str:
        if self._assistant_body_start > len(self._plain_buffer):
            return ""
        return self._plain_buffer[self._assistant_body_start :]

    def _ensure_prefix_html(self) -> str:
        key = self._assistant_body_start
        if self._prefix_html_cache and self._prefix_cache_key == key:
            return self._prefix_html_cache
        prefix = self._plain_buffer[: self._assistant_body_start]
        self._prefix_html_cache = chat_prefix_to_html(
            prefix,
            collapse_thinking=self._thinking_collapsed,
        )
        self._prefix_cache_key = key
        return self._prefix_html_cache

    def _compose_html(self, *, show_cursor: bool = False) -> str:
        assistant = self._assistant_plain()
        if (
            self._stream_active
            and self._content_started
            and not text_needs_markdown_render(assistant)
        ):
            prefix_html = self._ensure_prefix_html()
            assistant_html = build_assistant_message_html(
                assistant,
                cursor=show_cursor,
                markdown=False,
            )
            return compose_chat_html(prefix_html, assistant_html)
        buffer = self._plain_buffer
        if show_cursor and self._content_started:
            buffer = buffer[: self._assistant_body_start] + assistant + "▍"
        return chat_plain_to_html(buffer)

    def _render_markdown(
        self,
        *,
        scroll_end: bool = True,
        force_full: bool = False,
    ) -> None:
        if self._body is None:
            return
        show_cursor = self._stream_active and not force_full
        use_fast = (
            self._stream_active
            and not force_full
            and not text_needs_markdown_render(self._assistant_plain())
        )
        if force_full or not use_fast:
            self._invalidate_prefix_cache()

        html_text = self._compose_html(show_cursor=show_cursor)
        bar = self._body.verticalScrollBar()
        follow = scroll_end and self._scroll_follow
        old_scroll = bar.value()

        if html_text:
            configure_qtext_document_font(self._body.document(), self._body, default_pt=13)
            self._body.setHtml(html_text)
        else:
            self._body.clear()

        if follow:
            bar.setValue(bar.maximum())
        else:
            bar.setValue(min(old_scroll, bar.maximum()))

        self._last_paint_at = time.monotonic()

    def flush_markdown_render(self) -> None:
        if self._render_debounce.is_active():
            self._render_debounce.cancel()
        self._last_render_len = len(self._plain_buffer)
        self._last_stream_render_len = len(self._assistant_plain())
        self._render_markdown(scroll_end=True, force_full=not self._stream_active)

    def append_plain_text(self, text: str) -> None:
        if not text:
            return
        if self._defer_assistant:
            self._plain_buffer += "\n\n小泰\n"
            self._defer_assistant = False
            self._assistant_body_start = len(self._plain_buffer)
        self._plain_buffer = append_bounded(self._plain_buffer, text, self.MAX_PLAIN_BUFFER_CHARS)
        if (
            len(self._plain_buffer) - self._last_render_len >= self.MARKDOWN_RENDER_STEP
            or "\n" in text
        ):
            self._last_render_len = len(self._plain_buffer)
            self._schedule_render(scroll_end=True)

    def set_thinking_body(self, text: str) -> None:
        """流式思考：单段「思考」区全量替换，避免重复标题与叠加。"""
        if not self._thinking_section_active:
            self._plain_buffer += "\n思考\n"
            self._thinking_body_start = len(self._plain_buffer)
            self._thinking_section_active = True
            self._invalidate_prefix_cache()
        body = truncate_text(str(text or ""), self.MAX_PLAIN_BUFFER_CHARS)
        self._plain_buffer = truncate_text(
            self._plain_buffer[: self._thinking_body_start] + body,
            self.MAX_PLAIN_BUFFER_CHARS,
        )
        self._last_render_len = len(self._plain_buffer)
        if len(body) - self._last_thinking_render_len >= self.THINKING_RENDER_STEP:
            self._last_thinking_render_len = len(body)
            self._schedule_render(scroll_end=True)

    def collapse_thinking_section(self) -> None:
        if self._thinking_section_active and not self._thinking_collapsed:
            self._thinking_collapsed = True
            self._invalidate_prefix_cache()
            self._schedule_render(scroll_end=True, force=True)

    def set_assistant_body(self, text: str) -> None:
        """流式回复：按助手段全量替换正文，避免 append 与 finished 叠加导致重复。"""
        if not self._content_started:
            self._content_started = True
            if self._defer_assistant:
                self._plain_buffer += "\n\n小泰\n"
                self._defer_assistant = False
            # 思考区在助手段之前；首包正文到达时再锚定 assistant 起点
            self._assistant_body_start = len(self._plain_buffer)
            self._invalidate_prefix_cache()
        body = truncate_text(str(text or ""), self.MAX_PLAIN_BUFFER_CHARS)
        self._plain_buffer = truncate_text(
            self._plain_buffer[: self._assistant_body_start] + body,
            self.MAX_PLAIN_BUFFER_CHARS,
        )
        self._last_render_len = len(self._plain_buffer)
        if text_needs_markdown_render(body) and not text_needs_markdown_render(
            body[: max(0, len(body) - 80)]
        ):
            self._invalidate_prefix_cache()
        if self._should_paint_assistant(body):
            self._last_stream_render_len = len(body)
            self._schedule_render(scroll_end=True)

    def append_user_message(self, text: str, *, thinking_mode: bool = False) -> None:
        user = text.strip()
        if thinking_mode:
            self._plain_buffer += f"\n你\n{user}\n"
            self._defer_assistant = True
        else:
            self._plain_buffer += f"\n你\n{user}\n\n小泰\n"
            self._defer_assistant = False
        self._scroll_follow = True
        self._last_render_len = len(self._plain_buffer)
        self._schedule_render(scroll_end=True)

    def begin_assistant_reply(self, *, thinking_mode: bool = False) -> None:
        self._thinking_section_active = False
        self._thinking_collapsed = False
        self._thinking_body_start = len(self._plain_buffer)
        self._content_started = False
        self._assistant_body_start = len(self._plain_buffer)
        self._last_stream_render_len = 0
        self._last_thinking_render_len = 0
        self._invalidate_prefix_cache()
        if thinking_mode:
            self._defer_assistant = True

    def _reposition(self) -> None:
        self._controller.relayout_popups()
