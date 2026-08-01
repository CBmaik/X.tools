"""深度思考 / 工具步骤 / Explored 组：极简文字层次 + paintEvent 单通道呼吸。"""

from __future__ import annotations

import math
from pathlib import Path

from PyQt6.QtCore import QEvent, Qt, QTimer, QUrl, pyqtSignal
from PyQt6.QtGui import QColor, QDesktopServices, QPainter, QPaintEvent, QWheelEvent
from PyQt6.QtWidgets import (
    QFrame,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QScrollArea,
    QSizePolicy,
    QTextBrowser,
    QVBoxLayout,
    QWidget,
)

from components.ai.xiaotai_markdown import (
    plain_or_markdown_html,
    xiaotai_markdown_document_style,
)
from components.test_mgmt.test_mgmt_file_cards import (
    badge_label,
    elide_name,
    format_size,
    kind_for_path,
    normalize_local_path,
    path_from_open_href,
    safe_file_size,
)
from components.test_mgmt.test_mgmt_timeline import (
    format_duration_label,
    format_elapsed_label,
    format_step_body_html,
    tool_badge_label,
)
from utils import design_tokens as tokens
from utils.design_tokens import CHAT_CODE_PX, CHAT_META_PX, CHAT_THINKING_PX, font_stack
from utils.qt_font_utils import (
    apply_document_stylesheet,
    configure_qtext_document_font,
    make_ui_font,
)
from utils.theme_palette import is_app_dark, text_muted, text_primary, text_secondary

# 统一呼吸：~90ms tick，降低 stylesheet/viewport 刷新税
BREATH_TICK_MS = 90
BREATH_PHASE_STEP = 0.40


def breath_advance(phase: float) -> float:
    return (float(phase) + BREATH_PHASE_STEP) % (math.pi * 2)


def breath_g(phase: float) -> float:
    return 0.5 + 0.5 * math.sin(float(phase))


def _lerp_color(a: str, b: str, t: float) -> QColor:
    ca, cb = QColor(a), QColor(b)
    u = max(0.0, min(1.0, float(t)))
    return QColor(
        int(ca.red() + (cb.red() - ca.red()) * u),
        int(ca.green() + (cb.green() - ca.green()) * u),
        int(ca.blue() + (cb.blue() - ca.blue()) * u),
        255,
    )


def _rgba(color: str, alpha: float) -> str:
    c = QColor(color)
    a = max(0.0, min(1.0, float(alpha)))
    return f"rgba({c.red()}, {c.green()}, {c.blue()}, {a:.3f})"


class _EdgePassthroughTextBrowser(QTextBrowser):
    """块内可滚时自己处理；到顶/底继续外滚或无需内部滚动时交给外层。"""

    def __init__(self, parent: QWidget | None = None):
        super().__init__(parent)
        self.setOpenExternalLinks(False)
        self.setOpenLinks(False)
        self.viewport().installEventFilter(self)

    def eventFilter(self, obj, event) -> bool:  # noqa: N802
        if obj is self.viewport() and event.type() == QEvent.Type.Wheel:
            self._handle_wheel(event)
            return True
        return super().eventFilter(obj, event)

    def wheelEvent(self, event: QWheelEvent) -> None:  # noqa: N802
        self._handle_wheel(event)

    def _handle_wheel(self, event: QWheelEvent) -> None:
        bar = self.verticalScrollBar()
        delta = event.angleDelta().y()
        need_outer = bar.maximum() <= 0
        if not need_outer:
            at_top = bar.value() <= bar.minimum()
            at_bottom = bar.value() >= bar.maximum()
            need_outer = (delta < 0 and at_bottom) or (delta > 0 and at_top)
        if not need_outer:
            QTextBrowser.wheelEvent(self, event)
            return
        parent = self.parentWidget()
        while parent is not None:
            if isinstance(parent, QScrollArea):
                parent.wheelEvent(event)
                if not event.isAccepted():
                    outer = parent.verticalScrollBar()
                    steps = max(1, abs(delta) // 120) * outer.singleStep()
                    if delta > 0:
                        outer.setValue(outer.value() - steps)
                    elif delta < 0:
                        outer.setValue(outer.value() + steps)
                    event.accept()
                return
            parent = parent.parentWidget()
        event.ignore()


class ThinkingBlockWidget(QFrame):
    """极简深度思考：标题行 + 可选正文；live 时 paint 呼吸光点。"""

    toggled = pyqtSignal(bool)

    BODY_MAX_HEIGHT = 220

    def __init__(self, item_id: str = "", parent: QWidget | None = None):
        super().__init__(parent)
        self.setObjectName("TmThinkingBlock")
        self._item_id = str(item_id or "")
        self._collapsed = True
        self._live = False
        self._duration_ms: float | None = None
        self._title_idle = "深度思考"
        self._title_live = "深度思考中"
        self._cached_body = ""
        self._glow_phase = 0.0
        self._glow_strength = 0.0

        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Maximum)
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        self.setAttribute(Qt.WidgetAttribute.WA_OpaquePaintEvent, False)

        root = QVBoxLayout(self)
        root.setContentsMargins(0, 2, 0, 2)
        root.setSpacing(4)

        head_row = QWidget(self)
        head_row.setObjectName("TmThinkingHeadRow")
        head_layout = QHBoxLayout(head_row)
        head_layout.setContentsMargins(0, 0, 0, 0)
        head_layout.setSpacing(6)

        self._dot = QLabel("●", head_row)
        self._dot.setObjectName("TmThinkingDot")
        self._dot.setFixedWidth(12)
        self._dot.hide()
        head_layout.addWidget(self._dot, 0, Qt.AlignmentFlag.AlignVCenter)

        self._header = QPushButton(head_row)
        self._header.setObjectName("TmThinkingHeader")
        self._header.setCursor(Qt.CursorShape.PointingHandCursor)
        self._header.setFlat(True)
        self._header.clicked.connect(self._on_header_clicked)
        head_layout.addWidget(self._header, 1)
        root.addWidget(head_row)

        self._panel = QFrame(self)
        self._panel.setObjectName("TmThinkingPanel")
        self._panel.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        panel_layout = QVBoxLayout(self._panel)
        panel_layout.setContentsMargins(0, 0, 0, 0)
        panel_layout.setSpacing(0)

        self._body = _EdgePassthroughTextBrowser(self._panel)
        self._body.setObjectName("TmThinkingBody")
        self._body.setReadOnly(True)
        self._body.setFrameShape(QFrame.Shape.NoFrame)
        self._body.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAsNeeded)
        self._body.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self._body.setMaximumHeight(self.BODY_MAX_HEIGHT)
        self._body.setMinimumHeight(0)
        self._body.setSizePolicy(
            QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Maximum
        )
        self._body.anchorClicked.connect(self._on_anchor)
        from components.test_mgmt.tm_chat_styles import flatten_text_browser

        flatten_text_browser(self._body)
        panel_layout.addWidget(self._body)
        root.addWidget(self._panel)

        self._glow_timer = QTimer(self)
        self._glow_timer.setInterval(BREATH_TICK_MS)
        self._glow_timer.timeout.connect(self._on_glow_tick)

        self.apply_theme()
        self._refresh_header()
        self.set_collapsed(True)
        self._sync_live_chrome()

    @property
    def item_id(self) -> str:
        return self._item_id

    def set_item_id(self, item_id: str) -> None:
        self._item_id = str(item_id or "")

    def is_collapsed(self) -> bool:
        return bool(self._collapsed)

    def set_collapsed(self, collapsed: bool) -> None:
        self._collapsed = bool(collapsed)
        if not self._collapsed and self._cached_body:
            self._render_body()
        self._sync_live_chrome()
        self._refresh_header()
        self.toggled.emit(self._collapsed)

    def toggle(self) -> None:
        self.set_collapsed(not self._collapsed)

    def set_live(self, live: bool) -> None:
        self._live = bool(live)
        self._refresh_header()
        self.apply_theme()
        self._sync_live_chrome()

    def set_duration_ms(self, duration_ms: float | None) -> None:
        self._duration_ms = duration_ms
        self._refresh_header()

    def set_body(self, text: str) -> None:
        plain = str(text or "")
        self._cached_body = plain
        if self._collapsed:
            self._sync_live_chrome()
            self._refresh_header()
            return
        self._render_body()
        if self._live:
            bar = self._body.verticalScrollBar()
            bar.setValue(bar.maximum())
        self._sync_live_chrome()
        self._refresh_header()

    def body_text(self) -> str:
        return self._cached_body

    def _render_body(self) -> None:
        inner = plain_or_markdown_html(self._cached_body, streaming=self._live)
        html = f'<div class="tm-thinking-doc">{inner}</div>'
        configure_qtext_document_font(
            self._body.document(),
            make_ui_font(point_size=9.75),
            default_pt=9.75,
        )
        apply_document_stylesheet(self._body.document(), self._doc_style())
        self._body.setHtml(html)
        self._fit_body_height()

    def _fit_body_height(self) -> None:
        doc = self._body.document()
        doc.setTextWidth(max(80, self._body.viewport().width() or self._body.width()))
        h = int(doc.size().height()) + 16
        self._body.setFixedHeight(min(self.BODY_MAX_HEIGHT, max(36, h)))

    def _doc_style(self) -> str:
        ink = text_secondary()
        ui = font_stack("ui")
        return (
            xiaotai_markdown_document_style()
            + f"""
            .tm-thinking-doc {{
                color: {ink};
                font-size: {CHAT_THINKING_PX}px;
                font-family: {ui};
                font-style: normal;
                line-height: 1.7;
            }}
            .tm-thinking-doc .xm-p {{
                margin: 0 0 6px 0;
                color: {ink};
                line-height: 1.7;
            }}
            .tm-thinking-doc .xm-h1, .tm-thinking-doc .xm-h2,
            .tm-thinking-doc .xm-h3, .tm-thinking-doc .xm-h4 {{
                color: {ink};
                font-size: {CHAT_THINKING_PX}px;
                margin: 4px 0 6px 0;
                border: none;
                padding: 0;
                font-weight: 600;
                font-style: normal;
            }}
            .tm-thinking-doc .xm-li {{
                margin: 3px 0;
                line-height: 1.7;
            }}
            """
        )

    def _on_anchor(self, url: QUrl) -> None:
        scheme = (url.scheme() or "").lower()
        if scheme in {"http", "https"}:
            QDesktopServices.openUrl(url)
            return
        if scheme in {"tm-open", "file"}:
            path = path_from_open_href(url.toString())
            if path:
                QDesktopServices.openUrl(QUrl.fromLocalFile(str(Path(path))))
                return
            if scheme == "file":
                QDesktopServices.openUrl(url)

    def _on_header_clicked(self) -> None:
        if self._live and not (self._cached_body or "").strip():
            return
        self.toggle()

    def _refresh_header(self) -> None:
        has_body = bool((self._cached_body or "").strip())
        if self._live and not has_body:
            chevron = ""
            title = self._title_live
        elif self._collapsed:
            chevron = "▸"
            title = self._title_idle
        else:
            chevron = "▾"
            title = self._title_idle
        duration = format_duration_label(self._duration_ms)
        parts = [title]
        if duration and not self._live:
            parts.append(duration)
        if chevron:
            parts.append(chevron)
        self._header.setText("  ".join(parts))
        self._dot.setVisible(bool(self._live))

    def _sync_live_chrome(self) -> None:
        has_body = bool((self._cached_body or "").strip())
        show_panel = (not self._collapsed) and has_body
        self._panel.setVisible(show_panel)
        if self._live:
            if not self._glow_timer.isActive():
                self._glow_phase = 0.0
                self._glow_timer.start()
            self._on_glow_tick()
        else:
            self._glow_timer.stop()
            self._glow_strength = 0.0
            self._dot.hide()
            self._apply_header_color(0.0)

    def _on_glow_tick(self) -> None:
        if not self._live:
            self._glow_timer.stop()
            self._glow_strength = 0.0
            self._dot.hide()
            self._apply_header_color(0.0)
            return
        self._glow_phase = breath_advance(self._glow_phase)
        self._glow_strength = breath_g(self._glow_phase)
        self._apply_header_color(self._glow_strength)

    def _apply_header_color(self, g: float) -> None:
        # 量化后才重写 stylesheet，避免 90ms 全量样式抖动
        bucket = int(max(0.0, min(1.0, float(g))) * 6)
        live = bool(self._live)
        if (
            getattr(self, "_glow_style_bucket", None) == bucket
            and getattr(self, "_glow_style_live", None) == live
        ):
            return
        self._glow_style_bucket = bucket
        self._glow_style_live = live
        dark = is_app_dark()
        accent = tokens.color("primary", dark=dark)
        muted = text_muted()
        if live:
            fg = _lerp_color(muted, accent, 0.25 + 0.75 * g).name()
            dot_a = 0.20 + 0.80 * g
            self._dot.setStyleSheet(
                f"""
                QLabel#TmThinkingDot {{
                    color: {tokens.primary_rgba(dot_a, dark=dark)};
                    font-size: {CHAT_META_PX}px;
                    background: transparent;
                    border: none;
                    padding: 0;
                }}
                """
            )
        else:
            fg = muted
        self._header.setStyleSheet(
            f"""
            QPushButton#TmThinkingHeader {{
                background: transparent;
                border: none;
                color: {fg};
                font-family: {font_stack("ui")};
                font-size: {CHAT_META_PX}px;
                font-weight: 500;
                text-align: left;
                padding: 2px 2px 4px 2px;
                min-height: 18px;
            }}
            QPushButton#TmThinkingHeader:hover {{
                color: {text_primary()};
            }}
            """
        )

    def apply_theme(self) -> None:
        self.setStyleSheet(
            f"""
            QFrame#TmThinkingBlock {{
                background: transparent;
                border: none;
            }}
            QWidget#TmThinkingHeadRow {{
                background: transparent;
                border: none;
            }}
            QFrame#TmThinkingPanel {{
                background: transparent;
                border: none;
                border-radius: 0;
            }}
            QTextBrowser#TmThinkingBody {{
                background: transparent;
                border: none;
                color: {text_secondary()};
                font-family: {font_stack("ui")};
                font-size: {CHAT_THINKING_PX}px;
                font-style: normal;
                padding: 2px 2px 6px 2px;
            }}
            """
        )
        from components.test_mgmt.tm_chat_styles import flatten_text_browser

        flatten_text_browser(self._body)
        self._body.setFont(make_ui_font(point_size=9.75))
        if not self._collapsed and self._cached_body:
            self._render_body()
        self._refresh_header()
        self._apply_header_color(self._glow_strength if self._live else 0.0)


class StepBlockWidget(QFrame):
    """极简工具步骤：无彩色徽章满框；running 左边条 paint 呼吸。"""

    toggled = pyqtSignal(bool)
    attachment_open_requested = pyqtSignal(str)
    write_accept_requested = pyqtSignal(str)
    write_reject_requested = pyqtSignal(str)
    panel_open_requested = pyqtSignal(str)  # tool name → 侧栏 Terminal/Browser/Files/Plan

    def __init__(self, item_id: str = "", parent: QWidget | None = None):
        super().__init__(parent)
        self.setObjectName("TmStepBlock")
        self._item_id = str(item_id or "")
        self._collapsed = True
        self._status = "done"
        self._title = "执行步骤"
        self._summary = ""
        self._tool = ""
        self._args_preview = ""
        self._duration_ms: float | None = None
        self._started_at: float | None = None
        self._glow_phase = 0.0
        self._glow_strength = 0.0

        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Maximum)
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        self.setAttribute(Qt.WidgetAttribute.WA_OpaquePaintEvent, False)

        root = QVBoxLayout(self)
        root.setContentsMargins(10, 0, 0, 0)
        root.setSpacing(0)

        head_row = QWidget(self)
        head_row.setObjectName("TmStepHeadRow")
        head_layout = QHBoxLayout(head_row)
        head_layout.setContentsMargins(4, 4, 4, 4)
        head_layout.setSpacing(6)

        self._badge = QLabel("TOOL", head_row)
        self._badge.setObjectName("TmStepBadge")
        self._badge.hide()

        # A4：固定三列 — 状态点 | 省略标题 | chevron
        self._status_mark = QLabel("✓", head_row)
        self._status_mark.setObjectName("TmStepStatusMark")
        self._status_mark.setFixedWidth(14)
        self._status_mark.setAlignment(Qt.AlignmentFlag.AlignCenter)
        head_layout.addWidget(self._status_mark, 0, Qt.AlignmentFlag.AlignVCenter)

        self._header = QPushButton(head_row)
        self._header.setObjectName("TmStepHeader")
        self._header.setCursor(Qt.CursorShape.PointingHandCursor)
        self._header.setFlat(True)
        self._header.setSizePolicy(
            QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Preferred
        )
        self._header.clicked.connect(self._on_header_clicked)
        head_layout.addWidget(self._header, 1)

        self._chevron = QLabel("▸", head_row)
        self._chevron.setObjectName("TmStepChevron")
        self._chevron.setFixedWidth(14)
        self._chevron.setAlignment(Qt.AlignmentFlag.AlignCenter)
        head_layout.addWidget(self._chevron, 0, Qt.AlignmentFlag.AlignVCenter)

        self._review = QWidget(head_row)
        self._review.setObjectName("TmStepReview")
        review_layout = QHBoxLayout(self._review)
        review_layout.setContentsMargins(0, 0, 0, 0)
        review_layout.setSpacing(4)
        self._accept_btn = QPushButton("接受", self._review)
        self._accept_btn.setObjectName("TmStepAcceptBtn")
        self._accept_btn.setFlat(True)
        self._accept_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self._accept_btn.clicked.connect(
            lambda: self.write_accept_requested.emit(self._item_id)
        )
        self._reject_btn = QPushButton("拒绝", self._review)
        self._reject_btn.setObjectName("TmStepRejectBtn")
        self._reject_btn.setFlat(True)
        self._reject_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self._reject_btn.clicked.connect(
            lambda: self.write_reject_requested.emit(self._item_id)
        )
        review_layout.addWidget(self._accept_btn)
        review_layout.addWidget(self._reject_btn)
        self._review.hide()
        head_layout.addWidget(self._review, 0, Qt.AlignmentFlag.AlignRight)

        root.addWidget(head_row)

        self._body_wrap = QWidget(self)
        self._body_wrap.setObjectName("TmStepBodyWrap")
        body_layout = QVBoxLayout(self._body_wrap)
        body_layout.setContentsMargins(8, 2, 8, 8)
        body_layout.setSpacing(4)

        self._args_label = QLabel(self._body_wrap)
        self._args_label.setObjectName("TmStepArgs")
        self._args_label.setWordWrap(True)
        self._args_label.hide()
        body_layout.addWidget(self._args_label)

        self._body_label = QLabel(self._body_wrap)
        self._body_label.setObjectName("TmStepBody")
        self._body_label.setWordWrap(True)
        self._body_label.setTextFormat(Qt.TextFormat.RichText)
        self._body_label.setTextInteractionFlags(
            Qt.TextInteractionFlag.TextSelectableByMouse
            | Qt.TextInteractionFlag.LinksAccessibleByMouse
        )
        self._body_label.setOpenExternalLinks(False)
        body_layout.addWidget(self._body_label)

        self._files = QWidget(self._body_wrap)
        self._files_layout = QVBoxLayout(self._files)
        self._files_layout.setContentsMargins(0, 0, 0, 0)
        self._files_layout.setSpacing(4)
        body_layout.addWidget(self._files)

        root.addWidget(self._body_wrap)

        self._glow_timer = QTimer(self)
        self._glow_timer.setInterval(BREATH_TICK_MS)
        self._glow_timer.timeout.connect(self._on_glow_tick)

        self.apply_theme()
        self.set_collapsed(True)

    @property
    def item_id(self) -> str:
        return self._item_id

    def set_item_id(self, item_id: str) -> None:
        self._item_id = str(item_id or "")

    def is_collapsed(self) -> bool:
        return bool(self._collapsed)

    def set_collapsed(self, collapsed: bool) -> None:
        if self._status == "running":
            collapsed = False
        self._collapsed = bool(collapsed)
        self._sync_body_shell()
        self._refresh_header()
        self.toggled.emit(self._collapsed)

    def toggle(self) -> None:
        self.set_collapsed(not self._collapsed)

    def _on_header_clicked(self) -> None:
        self.toggle()
        tool = str(self._tool or "").strip()
        if tool:
            self.panel_open_requested.emit(tool)

    def set_status(self, status: str) -> None:
        self._status = str(status or "done")
        if self._status == "running":
            self.set_collapsed(False)
            if not self._glow_timer.isActive():
                self._glow_phase = 0.0
                self._glow_timer.start()
        else:
            self._glow_timer.stop()
            self._glow_strength = 0.0
        self.apply_theme()
        self._sync_body_shell()
        self._refresh_header()
        self.update()

    def set_title(self, title: str) -> None:
        self._title = str(title or "执行步骤")
        self._refresh_header()

    def set_summary(self, summary: str) -> None:
        self._summary = str(summary or "")
        self._refresh_header()

    def set_tool(self, tool: str | None) -> None:
        self._tool = str(tool or "").strip()
        self._badge.setText(tool_badge_label(self._tool))
        self._badge.hide()
        self.apply_theme()

    def set_args_preview(self, preview: str | None) -> None:
        text = str(preview or "").strip()
        self._args_preview = text
        if text:
            self._args_label.setText(f"参数 · {text}")
            self._args_label.show()
        else:
            self._args_label.clear()
            self._args_label.hide()
        self._sync_body_shell()

    def set_started_at(self, started_at: float | None) -> None:
        self._started_at = (
            float(started_at) if isinstance(started_at, (int, float)) else None
        )
        self._refresh_header()

    def set_duration_ms(self, duration_ms: float | None) -> None:
        self._duration_ms = duration_ms
        self._refresh_header()

    def set_write_review(
        self,
        tool: str | None,
        meta: dict | None,
        *,
        status: str = "done",
    ) -> None:
        data = meta if isinstance(meta, dict) else {}
        name = str(tool or self._tool or "").strip()
        is_write = name in {"write_file", "search_replace"} and str(status) == "done"
        if not is_write:
            self._review.hide()
            return
        if data.get("write_accepted"):
            self._accept_btn.setText("已接受")
            self._accept_btn.setEnabled(False)
            self._reject_btn.hide()
            self._review.show()
            return
        if data.get("write_rejected"):
            self._accept_btn.setText("已拒绝")
            self._accept_btn.setEnabled(False)
            self._reject_btn.hide()
            self._review.show()
            return
        self._accept_btn.setText("接受")
        self._accept_btn.setEnabled(True)
        self._reject_btn.setText("拒绝")
        self._reject_btn.setEnabled(True)
        self._reject_btn.show()
        self._review.show()

    def set_body(self, text: str) -> None:
        raw = str(text or "")
        if not raw.strip():
            self._body_label.clear()
            self._body_label.hide()
        else:
            dark = is_app_dark()
            html = format_step_body_html(self._tool, raw, dark=dark)
            self._body_label.setText(html)
            self._body_label.show()
        self._sync_body_shell()

    def set_paths(self, paths: list[str] | None) -> None:
        while self._files_layout.count():
            item = self._files_layout.takeAt(0)
            w = item.widget()
            if w is not None:
                w.deleteLater()
        for raw in paths or []:
            path = normalize_local_path(str(raw))
            if not path:
                continue
            row = _FileLinkRow(path, self._files)
            row.open_requested.connect(self.attachment_open_requested.emit)
            self._files_layout.addWidget(row)
        self._files.setVisible(self._files_layout.count() > 0)
        self._sync_body_shell()

    def _has_body_content(self) -> bool:
        if self._args_preview.strip():
            return True
        if self._body_label.isVisible() and bool(self._body_label.text().strip()):
            return True
        if self._files_layout.count() > 0:
            return True
        return False

    def _sync_body_shell(self) -> None:
        if self._collapsed:
            self._body_wrap.setVisible(False)
            return
        if self._status == "running" and not self._has_body_content():
            self._body_wrap.setVisible(False)
            return
        self._body_wrap.setVisible(True)

    def _on_glow_tick(self) -> None:
        if self._status != "running":
            self._glow_timer.stop()
            self._glow_strength = 0.0
            self._refresh_header()
            self.update()
            return
        self._glow_phase = breath_advance(self._glow_phase)
        self._glow_strength = breath_g(self._glow_phase)
        # 仅刷新 elapsed 文案 + paintEvent 侧条；禁止每 tick 全量 stylesheet
        self._refresh_header()
        self.update()

    def _refresh_header(self) -> None:
        chevron = "▸" if self._collapsed else "▾"
        if self._status == "running":
            mark = "●"
        elif self._status == "error":
            mark = "✕"
        elif self._status == "pending":
            mark = "○"
        else:
            mark = "✓"
        self._status_mark.setText(mark)
        self._chevron.setText(chevron)
        tool_tag = ""
        if self._tool and self._status != "running":
            tag = tool_badge_label(self._tool)
            if tag and tag != "TOOL":
                tool_tag = f"[{tag}] "
        parts = [f"{tool_tag}{self._title}"]
        if self._summary:
            parts.append(f"· {self._summary}")
        if self._status == "running":
            parts.append(format_elapsed_label(self._started_at))
        else:
            duration = format_duration_label(self._duration_ms)
            if duration and self._status == "done":
                parts.append(duration)
            elif self._status == "error":
                parts.append("失败")
        title = "  ".join(p for p in parts if p)
        # 省略过长标题，避免挤压 chevron；未布局时保留全文
        fm = self._header.fontMetrics()
        width = int(self._header.width() or 0)
        if width >= 120:
            elided = fm.elidedText(title, Qt.TextElideMode.ElideRight, width)
            self._header.setText(elided)
            self._header.setToolTip(title if elided != title else "")
        else:
            self._header.setText(title)
            self._header.setToolTip("")

    def paintEvent(self, event: QPaintEvent) -> None:  # noqa: N802
        super().paintEvent(event)
        dark = is_app_dark()
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        h = self.height()
        if self._status == "running":
            accent = QColor(tokens.color("primary", dark=dark))
            g = self._glow_strength
            accent.setAlpha(int(255 * (0.25 + 0.75 * g)))
            painter.fillRect(0, 2, 3, max(0, h - 4), accent)
            halo = QColor(accent)
            halo.setAlpha(int(70 * g))
            painter.fillRect(3, 2, 2, max(0, h - 4), halo)
        elif self._status == "error":
            err = QColor(tokens.color("status-danger", dark=dark))
            err.setAlpha(180)
            painter.fillRect(0, 2, 2, max(0, h - 4), err)

    def _apply_inner_theme(self) -> None:
        dark = is_app_dark()
        muted = text_muted()
        accent = tokens.color("primary", dark=dark)
        err = tokens.color("status-danger", dark=dark)
        ui = font_stack("ui")
        if self._status == "running":
            header_fg = accent
            args_fg = accent
        elif self._status == "error":
            header_fg = err
            args_fg = muted
        else:
            header_fg = muted
            args_fg = muted
        self._status_mark.setStyleSheet(
            f"""
            QLabel#TmStepStatusMark {{
                color: {header_fg};
                font-family: {ui};
                font-size: {CHAT_META_PX}px;
                background: transparent;
                border: none;
                padding: 0;
            }}
            """
        )
        self._chevron.setStyleSheet(
            f"""
            QLabel#TmStepChevron {{
                color: {muted};
                font-family: {ui};
                font-size: {CHAT_META_PX}px;
                background: transparent;
                border: none;
                padding: 0;
            }}
            """
        )
        self._header.setStyleSheet(
            f"""
            QPushButton#TmStepHeader {{
                background: transparent;
                border: none;
                color: {header_fg};
                font-family: {ui};
                font-size: {CHAT_META_PX}px;
                font-weight: 500;
                text-align: left;
                padding: 2px 4px;
                min-height: 16px;
            }}
            QPushButton#TmStepHeader:hover {{
                color: {text_primary()};
            }}
            """
        )
        self._args_label.setStyleSheet(
            f"""
            QLabel#TmStepArgs {{
                color: {args_fg};
                font-size: {CHAT_META_PX}px;
                font-family: {font_stack("mono")};
                background: transparent;
                border: none;
            }}
            """
        )
        self._body_label.setStyleSheet(
            f"""
            QLabel#TmStepBody {{
                color: {muted};
                font-size: {CHAT_CODE_PX}px;
                font-family: {font_stack("mono")};
                background: transparent;
                border: none;
            }}
            """
        )

    def apply_theme(self) -> None:
        dark = is_app_dark()
        ok = tokens.color("status-success", dark=dark)
        danger = tokens.color("status-danger", dark=dark)
        muted = text_muted()
        ui = font_stack("ui")
        self.setStyleSheet(
            f"""
            QFrame#TmStepBlock {{
                background: transparent;
                border: none;
            }}
            QWidget#TmStepHeadRow {{
                background: transparent;
                border: none;
            }}
            QPushButton#TmStepAcceptBtn {{
                background: transparent;
                border: 1px solid {ok};
                border-radius: 4px;
                color: {ok};
                font-family: {ui};
                font-size: {CHAT_META_PX}px;
                padding: 2px 8px;
                min-height: 20px;
            }}
            QPushButton#TmStepAcceptBtn:hover {{
                background: rgba(16, 185, 129, 0.12);
            }}
            QPushButton#TmStepAcceptBtn:disabled {{
                border-color: {muted};
                color: {muted};
                background: transparent;
            }}
            QPushButton#TmStepRejectBtn {{
                background: transparent;
                border: 1px solid {danger};
                border-radius: 4px;
                color: {danger};
                font-family: {ui};
                font-size: {CHAT_META_PX}px;
                padding: 2px 8px;
                min-height: 20px;
            }}
            QPushButton#TmStepRejectBtn:hover {{
                background: rgba(248, 113, 113, 0.12);
            }}
            """
        )
        self._apply_inner_theme()
        self._refresh_header()


class ExploredGroupWidget(QFrame):
    """已调用 N 个工具：默认折叠，展开后挂载本轮 Step 控件。"""

    toggled = pyqtSignal(bool)
    attachment_open_requested = pyqtSignal(str)
    write_accept_all_requested = pyqtSignal()
    write_reject_all_requested = pyqtSignal()

    def __init__(self, item_id: str = "", parent: QWidget | None = None):
        super().__init__(parent)
        self.setObjectName("TmExploredGroup")
        self._item_id = str(item_id or "")
        self._collapsed = True
        self._title = "已调用工具"
        self._detail = ""
        self._step_ids: list[str] = []
        self._pending_review = 0

        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Maximum)
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)

        root = QVBoxLayout(self)
        root.setContentsMargins(0, 2, 0, 2)
        root.setSpacing(2)

        head = QWidget(self)
        head.setObjectName("TmExploredHeadRow")
        head_layout = QHBoxLayout(head)
        head_layout.setContentsMargins(4, 4, 4, 4)
        head_layout.setSpacing(6)

        self._status_mark = QLabel("◆", head)
        self._status_mark.setObjectName("TmExploredStatusMark")
        self._status_mark.setFixedWidth(14)
        self._status_mark.setAlignment(Qt.AlignmentFlag.AlignCenter)
        head_layout.addWidget(self._status_mark, 0, Qt.AlignmentFlag.AlignVCenter)

        self._header = QPushButton(head)
        self._header.setObjectName("TmExploredHeader")
        self._header.setFlat(True)
        self._header.setCursor(Qt.CursorShape.PointingHandCursor)
        self._header.setSizePolicy(
            QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Preferred
        )
        self._header.clicked.connect(self.toggle)
        head_layout.addWidget(self._header, 1)

        self._chevron = QLabel("▸", head)
        self._chevron.setObjectName("TmExploredChevron")
        self._chevron.setFixedWidth(14)
        self._chevron.setAlignment(Qt.AlignmentFlag.AlignCenter)
        head_layout.addWidget(self._chevron, 0, Qt.AlignmentFlag.AlignVCenter)

        self._batch = QWidget(head)
        self._batch.setObjectName("TmExploredBatch")
        batch_layout = QHBoxLayout(self._batch)
        batch_layout.setContentsMargins(0, 0, 0, 0)
        batch_layout.setSpacing(4)
        self._accept_all_btn = QPushButton("全部接受", self._batch)
        self._accept_all_btn.setObjectName("TmExploredAcceptAll")
        self._accept_all_btn.setFlat(True)
        self._accept_all_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self._accept_all_btn.clicked.connect(self.write_accept_all_requested.emit)
        self._reject_all_btn = QPushButton("全部拒绝", self._batch)
        self._reject_all_btn.setObjectName("TmExploredRejectAll")
        self._reject_all_btn.setFlat(True)
        self._reject_all_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self._reject_all_btn.clicked.connect(self.write_reject_all_requested.emit)
        batch_layout.addWidget(self._accept_all_btn)
        batch_layout.addWidget(self._reject_all_btn)
        self._batch.hide()
        head_layout.addWidget(self._batch, 0, Qt.AlignmentFlag.AlignRight)

        root.addWidget(head)

        self._children = QWidget(self)
        self._children.setObjectName("TmExploredChildren")
        self._children_layout = QVBoxLayout(self._children)
        self._children_layout.setContentsMargins(8, 2, 0, 4)
        self._children_layout.setSpacing(2)
        root.addWidget(self._children)
        self._children.hide()

        self.apply_theme()
        self._refresh_header()

    @property
    def item_id(self) -> str:
        return self._item_id

    def set_item_id(self, item_id: str) -> None:
        self._item_id = str(item_id or "")

    def is_collapsed(self) -> bool:
        return bool(self._collapsed)

    def set_title(self, title: str) -> None:
        self._title = str(title or "已调用工具")
        self._refresh_header()

    def set_detail_summary(self, text: str) -> None:
        """折叠头短摘要（文件名 / +N/−M），由 timeline helper 生成。"""
        self._detail = str(text or "").strip()
        self._refresh_header()

    def set_step_ids(self, ids: list[str] | None) -> None:
        self._step_ids = [str(x) for x in (ids or []) if str(x).strip()]

    def step_ids(self) -> list[str]:
        return list(self._step_ids)

    def set_pending_review_count(self, count: int) -> None:
        self._pending_review = max(0, int(count))
        self._batch.setVisible(self._pending_review >= 2)
        self._refresh_header()

    def set_collapsed(self, collapsed: bool) -> None:
        self._collapsed = bool(collapsed)
        self._children.setVisible(not self._collapsed)
        self._refresh_header()
        self.toggled.emit(self._collapsed)

    def toggle(self) -> None:
        self.set_collapsed(not self._collapsed)

    def adopt_step(self, widget: QWidget) -> None:
        if widget is None:
            return
        parent = widget.parentWidget()
        if parent is not None and parent.layout() is not None:
            parent.layout().removeWidget(widget)
        widget.setParent(self._children)
        self._children_layout.addWidget(widget)
        widget.show()

    def _refresh_header(self) -> None:
        chevron = "▸" if self._collapsed else "▾"
        self._chevron.setText(chevron)
        extra = ""
        if self._detail:
            extra += f" · {self._detail}"
        if self._pending_review >= 2:
            extra += f" · {self._pending_review} 待审阅"
        title = f"{self._title}{extra}"
        fm = self._header.fontMetrics()
        width = int(self._header.width() or 0)
        if width >= 120:
            elided = fm.elidedText(title, Qt.TextElideMode.ElideRight, width)
            self._header.setText(elided)
            self._header.setToolTip(title if elided != title else "")
        else:
            self._header.setText(title)
            self._header.setToolTip("")

    def apply_theme(self) -> None:
        dark = is_app_dark()
        muted = text_muted()
        ok = tokens.color("status-success", dark=dark)
        danger = tokens.color("status-danger", dark=dark)
        ui = font_stack("ui")
        # 与过程行同层：无 inset 底条，避免灰条再叠一层
        self.setStyleSheet(
            f"""
            QFrame#TmExploredGroup {{
                background: transparent;
                border: none;
            }}
            QLabel#TmExploredStatusMark,
            QLabel#TmExploredChevron {{
                color: {muted};
                font-family: {ui};
                font-size: {CHAT_META_PX}px;
                background: transparent;
                border: none;
            }}
            QPushButton#TmExploredHeader {{
                background: transparent;
                border: none;
                color: {muted};
                font-family: {ui};
                font-size: {CHAT_META_PX}px;
                font-weight: 500;
                text-align: left;
                padding: 2px 4px;
            }}
            QPushButton#TmExploredHeader:hover {{
                color: {text_primary()};
            }}
            QWidget#TmExploredChildren {{
                background: transparent;
                border: none;
            }}
            QPushButton#TmExploredAcceptAll {{
                background: transparent;
                border: 1px solid {ok};
                border-radius: 4px;
                color: {ok};
                font-family: {ui};
                font-size: {CHAT_META_PX}px;
                padding: 2px 8px;
            }}
            QPushButton#TmExploredRejectAll {{
                background: transparent;
                border: 1px solid {danger};
                border-radius: 4px;
                color: {danger};
                font-family: {ui};
                font-size: {CHAT_META_PX}px;
                padding: 2px 8px;
            }}
            """
        )
        self._refresh_header()


class _FileLinkRow(QFrame):
    open_requested = pyqtSignal(str)

    def __init__(self, path: str, parent: QWidget | None = None):
        super().__init__(parent)
        self._path = path
        name = Path(path).name
        kind = kind_for_path(path)
        layout = QHBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(8)
        badge = QLabel(badge_label(kind), self)
        badge.setObjectName("TmFileBadge")
        layout.addWidget(badge)
        btn = QPushButton(elide_name(name, 28), self)
        btn.setObjectName("TmFileLink")
        btn.setFlat(True)
        btn.setCursor(Qt.CursorShape.PointingHandCursor)
        btn.setToolTip(path)
        btn.clicked.connect(self._open)
        layout.addWidget(btn, 1)
        size = format_size(safe_file_size(path))
        if size:
            meta = QLabel(size, self)
            meta.setObjectName("TmFileMeta")
            layout.addWidget(meta)
        dark = is_app_dark()
        muted = text_muted()
        accent = tokens.color("primary", dark=dark)
        ui = font_stack("ui")
        self.setStyleSheet(
            f"""
            QLabel#TmFileBadge {{
                color: {muted};
                font-family: {ui};
                font-size: 10px;
                font-weight: 700;
                min-width: 28px;
            }}
            QPushButton#TmFileLink {{
                color: {text_primary()};
                text-align: left;
                border: none;
                background: transparent;
                font-family: {ui};
                font-size: {CHAT_META_PX}px;
                font-weight: 600;
            }}
            QPushButton#TmFileLink:hover {{ color: {accent}; }}
            QLabel#TmFileMeta {{
                color: {muted};
                font-family: {ui};
                font-size: {CHAT_META_PX}px;
            }}
            """
        )

    def _open(self) -> None:
        self.open_requested.emit(self._path)
        QDesktopServices.openUrl(QUrl.fromLocalFile(str(Path(self._path))))
