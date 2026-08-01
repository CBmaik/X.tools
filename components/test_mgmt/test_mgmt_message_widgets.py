"""对话消息小部件：用户 / 助手 / 提示 / 错误。"""

from __future__ import annotations

from pathlib import Path

from PyQt6.QtCore import QEvent, Qt, QTimer, QUrl, pyqtSignal
from PyQt6.QtGui import QDesktopServices, QGuiApplication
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
    _markdown_block_to_html,
    plain_or_markdown_html,
    prepare_streaming_markdown_source,
    text_needs_markdown_render,
    xiaotai_markdown_document_style,
)
from components.test_mgmt.test_mgmt_assistant_layout import prepare_assistant_blocks
from components.test_mgmt.test_mgmt_file_cards import (
    artifact_cards_from_text,
    badge_label,
    format_size,
    kind_for_path,
    merge_artifact_cards,
    normalize_local_path,
    path_from_open_href,
    safe_file_size,
)
from components.test_mgmt.test_mgmt_thinking_block import (
    BREATH_TICK_MS,
    breath_advance,
    breath_g,
)
from components.test_mgmt.tm_chat_styles import (
    assistant_doc_css,
    flatten_text_browser,
    ghost_icon_btn_qss,
    ghost_small_btn_qss,
    user_card_fill,
)
from utils import design_tokens as tokens
from utils.design_tokens import (
    CHAT_BODY_PX,
    CHAT_META_PX,
    CHAT_THINKING_PX,
    font_stack,
)
from utils.qt_font_utils import (
    apply_document_stylesheet,
    configure_qtext_document_font,
    make_ui_font,
)
from utils.theme_palette import is_app_dark, text_muted, text_primary, text_secondary


class _PassthroughWheelTextBrowser(QTextBrowser):
    """高度已撑满文档时关闭内部竖滚；竖向滚轮交给外层 QScrollArea。

    宽表开启横条时：横向滚轮/Shift+滚轮在本地横滑，不抢外层。
    """

    def __init__(self, parent: QWidget | None = None):
        super().__init__(parent)
        self.viewport().installEventFilter(self)

    def eventFilter(self, obj, event) -> bool:  # noqa: N802
        if obj is self.viewport() and event.type() == QEvent.Type.Wheel:
            self._forward_wheel(event)
            return True
        return super().eventFilter(obj, event)

    def wheelEvent(self, event) -> None:  # noqa: N802
        self._forward_wheel(event)

    def _forward_wheel(self, event) -> None:
        dx = int(event.angleDelta().x())
        dy = int(event.angleDelta().y())
        hbar = self.horizontalScrollBar()
        # 横向优先：本控件有横滑空间时本地消化
        if hbar is not None and hbar.maximum() > 0:
            prefer_h = abs(dx) > abs(dy) or (
                bool(event.modifiers() & Qt.KeyboardModifier.ShiftModifier) and dy != 0
            )
            if prefer_h:
                delta = dx if abs(dx) >= abs(dy) else dy
                steps = max(1, abs(delta) // 120) * hbar.singleStep()
                if delta > 0:
                    hbar.setValue(hbar.value() - steps)
                elif delta < 0:
                    hbar.setValue(hbar.value() + steps)
                event.accept()
                return
        parent = self.parentWidget()
        while parent is not None:
            if isinstance(parent, QScrollArea):
                parent.wheelEvent(event)
                if not event.isAccepted():
                    bar = parent.verticalScrollBar()
                    delta = dy
                    steps = max(1, abs(delta) // 120) * bar.singleStep()
                    if delta > 0:
                        bar.setValue(bar.value() - steps)
                    elif delta < 0:
                        bar.setValue(bar.value() + steps)
                    event.accept()
                return
            parent = parent.parentWidget()
        event.ignore()


class UserMessageWidget(QFrame):
    """用户消息：圆角卡片；附件在正文上方；宽度随内容收缩。"""

    attachment_open_requested = pyqtSignal(str)
    edit_user_requested = pyqtSignal(str)

    _CARD_PAD_H = 28  # 左右 14+14
    _MIN_W = 96
    _MAX_RATIO = 0.92

    def __init__(self, parent: QWidget | None = None):
        super().__init__(parent)
        self.setObjectName("TmUserMessage")
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Maximum)
        self.setAttribute(Qt.WidgetAttribute.WA_Hover, True)
        self.setFocusPolicy(Qt.FocusPolicy.ClickFocus)
        self._plain = ""
        self._actions_enabled = True
        self._actions_revealed = False

        root = QVBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)

        self._card = QFrame(self)
        self._card.setObjectName("TmUserCard")
        self._card.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        self._card.setSizePolicy(
            QSizePolicy.Policy.Maximum, QSizePolicy.Policy.Maximum
        )
        card_layout = QVBoxLayout(self._card)
        card_layout.setContentsMargins(14, 12, 14, 12)
        card_layout.setSpacing(8)

        self._label = QLabel("你", self._card)
        self._label.setObjectName("TmMsgLabel")
        self._label.hide()
        card_layout.addWidget(self._label)

        # 附件在正文上方
        self._files = QWidget(self._card)
        self._files.setObjectName("TmUserFiles")
        self._files.setSizePolicy(
            QSizePolicy.Policy.Maximum, QSizePolicy.Policy.Maximum
        )
        self._files_layout = QVBoxLayout(self._files)
        self._files_layout.setContentsMargins(0, 0, 0, 0)
        self._files_layout.setSpacing(6)
        self._files_layout.setAlignment(Qt.AlignmentFlag.AlignLeft)
        card_layout.addWidget(self._files)
        self._files.hide()

        self._body = _PassthroughWheelTextBrowser(self._card)
        self._body.setObjectName("TmUserBody")
        self._body.setOpenExternalLinks(False)
        self._body.setOpenLinks(False)
        self._body.setReadOnly(True)
        self._body.setFrameShape(QFrame.Shape.NoFrame)
        self._body.setHorizontalScrollBarPolicy(
            Qt.ScrollBarPolicy.ScrollBarAlwaysOff
        )
        self._body.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self._body.setSizePolicy(
            QSizePolicy.Policy.Preferred, QSizePolicy.Policy.Maximum
        )
        self._body.anchorClicked.connect(self._on_anchor)
        flatten_text_browser(self._body)
        card_layout.addWidget(self._body)

        self._skill = QLabel(self._card)
        self._skill.setObjectName("TmUserMeta")
        self._skill.hide()
        card_layout.addWidget(self._skill)

        self._actions = QWidget(self._card)
        self._actions.setObjectName("TmUserActions")
        self._actions.setFixedHeight(28)
        actions_layout = QHBoxLayout(self._actions)
        actions_layout.setContentsMargins(0, 0, 0, 0)
        actions_layout.setSpacing(4)
        self._edit_btn = QPushButton("✎", self._actions)
        self._edit_btn.setObjectName("TmUserEditBtn")
        self._edit_btn.setFlat(True)
        self._edit_btn.setToolTip("编辑")
        self._edit_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self._edit_btn.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self._edit_btn.clicked.connect(lambda: self.edit_user_requested.emit(self._plain))
        actions_layout.addWidget(self._edit_btn)
        actions_layout.addStretch(1)
        card_layout.addWidget(self._actions)
        # 始终占位，避免 hover 时布局跳动
        self._actions.show()
        self._actions_opacity = 0.0

        root.addWidget(self._card, 0, Qt.AlignmentFlag.AlignRight)
        self.apply_theme()
        self._sync_actions_visibility()

    def enterEvent(self, event) -> None:  # noqa: N802
        super().enterEvent(event)
        self._actions_revealed = True
        self._sync_actions_visibility()

    def leaveEvent(self, event) -> None:  # noqa: N802
        super().leaveEvent(event)
        if not self._actions_child_focused():
            self._actions_revealed = False
            self._sync_actions_visibility()

    def focusInEvent(self, event) -> None:  # noqa: N802
        super().focusInEvent(event)
        self._actions_revealed = True
        self._sync_actions_visibility()

    def focusOutEvent(self, event) -> None:  # noqa: N802
        super().focusOutEvent(event)
        if not self._actions_child_focused() and not self.underMouse():
            self._actions_revealed = False
            self._sync_actions_visibility()

    def _actions_child_focused(self) -> bool:
        from PyQt6.QtWidgets import QApplication

        fw = QApplication.focusWidget()
        return fw is not None and (fw is self._edit_btn or self._actions.isAncestorOf(fw))

    def _sync_actions_visibility(self) -> None:
        show = bool(self._actions_enabled) and (
            self._actions_revealed or self._actions_child_focused()
        )
        # 行高始终保留；用 opacity/enabled 控制可见交互
        self._actions.setVisible(True)
        self._actions_opacity = 1.0 if show else 0.0
        try:
            from PyQt6.QtWidgets import QGraphicsOpacityEffect

            effect = self._actions.graphicsEffect()
            if not isinstance(effect, QGraphicsOpacityEffect):
                effect = QGraphicsOpacityEffect(self._actions)
                self._actions.setGraphicsEffect(effect)
            effect.setOpacity(self._actions_opacity)
        except Exception:
            pass
        self._edit_btn.setEnabled(bool(show))
        # 未揭示时不抢焦点环
        self._edit_btn.setFocusPolicy(
            Qt.FocusPolicy.StrongFocus if show else Qt.FocusPolicy.NoFocus
        )

    def set_text(self, text: str) -> None:
        cleaned = str(text or "").strip()
        self._plain = cleaned or "（空消息）"
        self._render_body()
        self.refresh_smart_width()

    def set_skill(self, skill_id: str | None) -> None:
        sid = str(skill_id or "").strip()
        if sid:
            self._skill.setText(f"Skill：{sid}")
            self._skill.show()
        else:
            self._skill.hide()
        self.refresh_smart_width()

    def set_attachment_paths(self, paths: list[str] | None) -> None:
        while self._files_layout.count():
            item = self._files_layout.takeAt(0)
            w = item.widget()
            if w is not None:
                w.deleteLater()
        for raw in paths or []:
            path = normalize_local_path(str(raw))
            if not path:
                continue
            row = _AttachmentRow(path, self._files, variant="inset")
            row.open_requested.connect(self.attachment_open_requested.emit)
            self._files_layout.addWidget(
                row,
                0,
                Qt.AlignmentFlag.AlignLeft,
            )
        self._files.setVisible(self._files_layout.count() > 0)
        self.refresh_smart_width()

    def set_attachment_names(self, names: list[str] | None) -> None:
        if self._files_layout.count() > 0:
            return
        for name in names or []:
            n = str(name or "").strip()
            if not n:
                continue
            row = QLabel(f"附件：{n}", self._files)
            row.setObjectName("TmUserMeta")
            row.setSizePolicy(
                QSizePolicy.Policy.Maximum, QSizePolicy.Policy.Maximum
            )
            self._files_layout.addWidget(row, 0, Qt.AlignmentFlag.AlignLeft)
        self._files.setVisible(self._files_layout.count() > 0)
        self.refresh_smart_width()

    def refresh_smart_width(self, column_width: int | None = None) -> None:
        """按正文/附件内容收缩卡片宽度，过长时在列宽内换行。"""
        avail = int(column_width or 0)
        if avail <= 0:
            parent = self.parentWidget()
            if parent is not None and parent.width() > 0:
                avail = parent.width()
        if avail <= 0:
            avail = 520
        max_inner = max(64, int(avail * self._MAX_RATIO) - self._CARD_PAD_H)
        max_card = max(self._MIN_W, max_inner + self._CARD_PAD_H)

        parts: list[int] = [
            self._label.fontMetrics().horizontalAdvance(self._label.text()),
        ]
        if self._skill.isVisible():
            parts.append(
                self._skill.fontMetrics().horizontalAdvance(self._skill.text())
            )

        body = self._plain or ""
        bfm = self._body.fontMetrics()
        # 按纯文本估宽，避免 HTML 标签干扰
        for line in body.splitlines() or [body]:
            parts.append(bfm.horizontalAdvance(line))

        for i in range(self._files_layout.count()):
            w = self._files_layout.itemAt(i).widget()
            if w is None:
                continue
            ideal = getattr(w, "ideal_width", None)
            if callable(ideal):
                parts.append(int(ideal()))
            else:
                parts.append(int(w.sizeHint().width()))

        inner = max(parts) if parts else 64
        inner = max(64, min(inner, max_inner))
        card_w = max(self._MIN_W, min(inner + self._CARD_PAD_H, max_card))

        self._body.setFixedWidth(card_w - self._CARD_PAD_H)
        for i in range(self._files_layout.count()):
            w = self._files_layout.itemAt(i).widget()
            apply = getattr(w, "apply_width_budget", None)
            if callable(apply):
                apply(card_w - self._CARD_PAD_H)

        self._card.setFixedWidth(card_w)
        self._fit_body_height()
        self.setMinimumWidth(0)
        self.setMaximumWidth(16777215)
        self.updateGeometry()

    def _render_body(self) -> None:
        inner = plain_or_markdown_html(self._plain)
        html = f'<div class="tm-user-doc">{inner}</div>'
        configure_qtext_document_font(
            self._body.document(), make_ui_font(point_size=10.5), default_pt=10.5
        )
        apply_document_stylesheet(self._body.document(), self._doc_style())
        self._body.setHtml(html)
        self._fit_body_height()

    def _fit_body_height(self) -> None:
        doc = self._body.document()
        doc.setTextWidth(max(40, self._body.viewport().width() or self._body.width()))
        h = int(doc.size().height()) + 6
        self._body.setFixedHeight(max(22, h))

    def resizeEvent(self, event) -> None:  # noqa: N802
        super().resizeEvent(event)
        self._fit_body_height()

    def _on_anchor(self, url: QUrl) -> None:
        scheme = (url.scheme() or "").lower()
        if scheme in {"http", "https"}:
            QDesktopServices.openUrl(url)
            return
        if scheme in {"tm-open", "file"}:
            path = path_from_open_href(url.toString())
            if path:
                self.attachment_open_requested.emit(path)
                return
            if scheme == "file":
                QDesktopServices.openUrl(url)

    def _doc_style(self) -> str:
        from components.test_mgmt.tm_chat_styles import CHAT_BODY_LH

        fg = text_primary()
        ui = font_stack("ui")
        return (
            xiaotai_markdown_document_style()
            + f"""
            .tm-user-doc {{
                color: {fg};
                font-size: {CHAT_BODY_PX}px;
                font-family: {ui};
                line-height: {CHAT_BODY_LH};
            }}
            .tm-user-doc .xm-p {{ margin: 0 0 8px 0; line-height: {CHAT_BODY_LH}; }}
            """
        )

    def apply_theme(self) -> None:
        dark = is_app_dark()
        muted = text_muted()
        fg = text_primary()
        fill = user_card_fill(dark=dark)
        ui = font_stack("ui")
        r = tokens.radius("xl")
        r_sm = tokens.radius("sm")
        self.setStyleSheet(
            f"""
            QFrame#TmUserMessage {{
                background: transparent;
                border: none;
            }}
            QFrame#TmUserCard {{
                background: {fill};
                border: none;
                border-top-left-radius: {r}px;
                border-top-right-radius: {r_sm}px;
                border-bottom-right-radius: {r}px;
                border-bottom-left-radius: {r}px;
            }}
            QLabel#TmMsgLabel {{
                color: {muted};
                font-family: {ui};
                font-size: {CHAT_META_PX}px;
                font-weight: 500;
                letter-spacing: 0.02em;
                background: transparent;
                border: none;
            }}
            QTextBrowser#TmUserBody {{
                color: {fg};
                font-family: {ui};
                font-size: {CHAT_BODY_PX}px;
                background: transparent;
                border: none;
                padding: 0;
            }}
            QLabel#TmUserMeta {{
                color: {muted};
                font-family: {ui};
                font-size: {CHAT_META_PX}px;
                background: transparent;
                border: none;
            }}
            QWidget#TmUserFiles {{
                background: transparent;
                border: none;
            }}
            QWidget#TmUserActions {{
                background: transparent;
                border: none;
                min-height: 28px;
            }}
            """
            + ghost_icon_btn_qss("TmUserEditBtn", dark=dark)
        )
        self._body.setFont(make_ui_font(point_size=10.5))
        for i in range(self._files_layout.count()):
            w = self._files_layout.itemAt(i).widget()
            apply = getattr(w, "_apply_row_theme", None)
            if callable(apply):
                apply()
        if self._plain:
            self._render_body()
        self.refresh_smart_width()
        self._sync_actions_visibility()


class AssistantMessageWidget(QFrame):
    attachment_open_requested = pyqtSignal(str)
    regenerate_requested = pyqtSignal()

    def __init__(self, parent: QWidget | None = None):
        super().__init__(parent)
        self.setObjectName("TmAssistantMessage")
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Maximum)
        self.setAttribute(Qt.WidgetAttribute.WA_Hover, True)
        self.setFocusPolicy(Qt.FocusPolicy.ClickFocus)
        self._plain = ""
        self._show_actions = False
        self._actions_revealed = False
        self._busy = False
        self._streaming = False
        self._lazy_pending = False
        self._has_wide_table = False
        self._caret_phase = 0.0
        self._caret_opacity = 0.85
        self._caret_styled = False
        self._layout_preamble = ""
        self._layout_result = ""
        self._extra_artifact_paths: list[str] = []

        self._caret_timer = QTimer(self)
        self._caret_timer.setInterval(BREATH_TICK_MS)
        self._caret_timer.timeout.connect(self._on_caret_pulse)

        root = QVBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(8)

        self._label = QLabel("助手", self)
        self._label.setObjectName("TmMsgLabel")
        root.addWidget(self._label)

        # Cursor 序：过程说明 → 文件卡 → 结果正文
        self._preamble = QLabel(self)
        self._preamble.setObjectName("TmAssistantPreamble")
        self._preamble.setWordWrap(True)
        self._preamble.setTextInteractionFlags(
            Qt.TextInteractionFlag.TextSelectableByMouse
        )
        self._preamble.hide()
        root.addWidget(self._preamble)

        self._files_caption = QLabel("产物", self)
        self._files_caption.setObjectName("TmAssistantFilesCaption")
        self._files_caption.setSizePolicy(
            QSizePolicy.Policy.Maximum, QSizePolicy.Policy.Maximum
        )
        self._files_caption.hide()
        root.addWidget(self._files_caption, 0, Qt.AlignmentFlag.AlignLeft)

        self._files = QWidget(self)
        self._files.setObjectName("TmAssistantFiles")
        self._files_layout = QVBoxLayout(self._files)
        self._files_layout.setContentsMargins(0, 2, 0, 8)
        self._files_layout.setSpacing(6)
        root.addWidget(self._files)
        self._files.hide()

        self._result_rule = QFrame(self)
        self._result_rule.setObjectName("TmAssistantResultRule")
        self._result_rule.setFixedHeight(1)
        self._result_rule.setFrameShape(QFrame.Shape.NoFrame)
        self._result_rule.hide()
        root.addWidget(self._result_rule)

        self._browser = _PassthroughWheelTextBrowser(self)
        self._browser.setObjectName("TmAssistantBody")
        self._browser.setOpenExternalLinks(False)
        self._browser.setOpenLinks(False)
        self._browser.setReadOnly(True)
        self._browser.setFrameShape(QFrame.Shape.NoFrame)
        self._browser.setHorizontalScrollBarPolicy(
            Qt.ScrollBarPolicy.ScrollBarAlwaysOff
        )
        self._browser.setVerticalScrollBarPolicy(
            Qt.ScrollBarPolicy.ScrollBarAlwaysOff
        )
        self._browser.setSizePolicy(
            QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Minimum
        )
        self._browser.anchorClicked.connect(self._on_anchor)
        flatten_text_browser(self._browser)
        root.addWidget(self._browser)

        # 流式光标：独立 label 仅改透明度，避免每 40ms 全量 setHtml
        self._caret_label = QLabel("|", self)
        self._caret_label.setObjectName("TmStreamCaret")
        self._caret_label.setFixedHeight(18)
        self._caret_label.hide()
        root.addWidget(self._caret_label, 0, Qt.AlignmentFlag.AlignLeft)

        self._actions = QWidget(self)
        self._actions.setObjectName("TmAssistantActions")
        self._actions.setFixedHeight(28)
        actions_layout = QHBoxLayout(self._actions)
        actions_layout.setContentsMargins(0, 0, 0, 0)
        actions_layout.setSpacing(4)
        self._copy_btn = QPushButton("⎘", self._actions)
        self._copy_btn.setObjectName("TmCopyBtn")
        self._copy_btn.setFlat(True)
        self._copy_btn.setToolTip("复制")
        self._copy_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self._copy_btn.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self._copy_btn.clicked.connect(self._copy)
        actions_layout.addWidget(self._copy_btn)
        self._regen_btn = QPushButton("↻", self._actions)
        self._regen_btn.setObjectName("TmRegenBtn")
        self._regen_btn.setFlat(True)
        self._regen_btn.setToolTip("重新生成")
        self._regen_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self._regen_btn.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self._regen_btn.clicked.connect(self.regenerate_requested.emit)
        actions_layout.addWidget(self._regen_btn)
        actions_layout.addStretch(1)
        root.addWidget(self._actions)
        # 始终占位行高；交互靠 opacity / enabled
        self._actions.show()
        self._actions_opacity = 0.0

        self.apply_theme()
        self._sync_actions_visibility()

    def enterEvent(self, event) -> None:  # noqa: N802
        super().enterEvent(event)
        self._actions_revealed = True
        self._sync_actions_visibility()

    def leaveEvent(self, event) -> None:  # noqa: N802
        super().leaveEvent(event)
        if not self._actions_child_focused():
            self._actions_revealed = False
            self._sync_actions_visibility()

    def focusInEvent(self, event) -> None:  # noqa: N802
        super().focusInEvent(event)
        self._actions_revealed = True
        self._sync_actions_visibility()

    def focusOutEvent(self, event) -> None:  # noqa: N802
        super().focusOutEvent(event)
        if not self._actions_child_focused() and not self.underMouse():
            self._actions_revealed = False
            self._sync_actions_visibility()

    def set_busy(self, busy: bool) -> None:
        """Turn 进行中：隐藏重新生成，避免并发 regen。"""
        self._busy = bool(busy)
        self._sync_actions_visibility()

    def _actions_child_focused(self) -> bool:
        from PyQt6.QtWidgets import QApplication

        fw = QApplication.focusWidget()
        return fw is not None and self._actions.isAncestorOf(fw)

    def _sync_actions_visibility(self) -> None:
        interactive = bool(self._show_actions) and not self._streaming and (
            self._actions_revealed or self._actions_child_focused()
        )
        # 行高始终保留，避免定稿后布局跳动
        self._actions.setVisible(True)
        self._actions_opacity = 1.0 if interactive else 0.0
        try:
            from PyQt6.QtWidgets import QGraphicsOpacityEffect

            effect = self._actions.graphicsEffect()
            if not isinstance(effect, QGraphicsOpacityEffect):
                effect = QGraphicsOpacityEffect(self._actions)
                self._actions.setGraphicsEffect(effect)
            effect.setOpacity(self._actions_opacity)
        except Exception:
            pass
        self._copy_btn.setEnabled(bool(interactive))
        # busy / streaming 时隐藏 Regen（硬约束）
        show_regen = (
            bool(self._show_actions)
            and not self._busy
            and not self._streaming
        )
        self._regen_btn.setVisible(show_regen)
        self._regen_btn.setEnabled(bool(interactive and show_regen))
        focus_pol = (
            Qt.FocusPolicy.StrongFocus if interactive else Qt.FocusPolicy.NoFocus
        )
        self._copy_btn.setFocusPolicy(focus_pol)
        self._regen_btn.setFocusPolicy(
            focus_pol if show_regen else Qt.FocusPolicy.NoFocus
        )

    def set_body(
        self,
        text: str,
        *,
        cursor: bool = False,
        with_actions: bool = False,
        artifact_paths: list[str] | None = None,
        lazy: bool = False,
    ) -> None:
        self._plain = str(text or "")
        self._streaming = bool(cursor)
        self._show_actions = bool(with_actions) and bool(self._plain.strip())
        if artifact_paths is not None:
            self._extra_artifact_paths = [
                str(p).strip() for p in artifact_paths if str(p).strip()
            ]
        # 会话切换：非视口助手先占位，进入视口再 setHtml
        if lazy and with_actions and not cursor:
            self._lazy_pending = True
            self._label.hide()
            self._preamble.hide()
            self._files_caption.hide()
            self._result_rule.hide()
            self._files.hide()
            self._show_actions = False
            self._sync_actions_visibility()
            self._browser.show()
            self._browser.setProperty("streaming", False)
            self._browser.clear()
            self._browser.setFixedHeight(40)
            self._stop_caret_pulse()
            return
        self._lazy_pending = False
        # 流式：弱化过程感 + HTML 块光标；定稿后分块强化结果层级
        if cursor or not with_actions:
            self._label.hide()
            self._preamble.hide()
            self._files_caption.hide()
            self._result_rule.hide()
            self._layout_preamble = ""
            self._layout_result = self._plain
            self._browser.show()
            self._browser.setProperty("streaming", True)
            self._browser.setProperty("afterArtifacts", False)
            self._set_streaming_html(self._plain, cursor=cursor)
            self._restyle_browser()
            # 流式量高交给 transcript 单一 layout+scroll commit，避免双跳
            if not cursor:
                self._fit_browser_height()
            self._files.hide()
            self._actions_revealed = False
            self._sync_actions_visibility()
            if cursor:
                if not self._caret_timer.isActive():
                    self._caret_timer.start()
            else:
                self._stop_caret_pulse()
            return
        self._stop_caret_pulse()
        # Cursor 式：弱化角色标签；preamble → 文件卡 → result
        self._label.hide()
        self._browser.setProperty("streaming", False)
        cards = merge_artifact_cards(self._plain, self._extra_artifact_paths)
        artifact_paths_merged = [
            str(c.get("path") or "").strip()
            for c in cards
            if str(c.get("path") or "").strip()
        ]
        preamble, result = prepare_assistant_blocks(
            self._plain, artifact_paths=artifact_paths_merged or None
        )
        self._layout_preamble = preamble
        self._layout_result = result or self._plain
        if preamble:
            self._preamble.setText(preamble)
            self._preamble.show()
        else:
            self._preamble.clear()
            self._preamble.hide()

        result_src = result or self._plain
        has_result = bool(result_src.strip())
        has_cards = bool(cards)
        self._browser.setProperty("afterArtifacts", has_cards and has_result)
        self._result_rule.setVisible(False)
        self._restyle_browser()
        if has_result:
            inner = _markdown_block_to_html(result_src) if result_src.strip() else ""
            if not inner:
                escaped = _escape_html_breaks(result_src)
                inner = f'<div class="tm-plain">{escaped}</div>'
            self._has_wide_table = "xm-table" in inner
            html = (
                f'<div class="tm-assistant-doc">'
                f'<div class="tm-assistant-result">'
                f'<a name="tm-assistant-result"></a>{inner}</div></div>'
            )
            apply_document_stylesheet(self._browser.document(), self._doc_style())
            configure_qtext_document_font(
                self._browser.document(), make_ui_font(point_size=10.5), default_pt=10.5
            )
            self._browser.setHtml(html)
            self._browser.show()
            self._fit_browser_height()
        else:
            self._has_wide_table = False
            self._browser.clear()
            self._browser.hide()
            self._browser.setHorizontalScrollBarPolicy(
                Qt.ScrollBarPolicy.ScrollBarAlwaysOff
            )
        self._refresh_artifacts(True)
        # 仅有产物卡、无正文时也允许复制原始全文
        self._show_actions = bool(with_actions) and (
            bool(self._plain.strip()) or has_cards
        )
        self._sync_actions_visibility()

    def body_text(self) -> str:
        return self._plain

    def needs_lazy_render(self) -> bool:
        return bool(getattr(self, "_lazy_pending", False))

    def ensure_content_rendered(self) -> None:
        if not self.needs_lazy_render():
            return
        self.set_body(
            self._plain,
            cursor=False,
            with_actions=True,
            artifact_paths=list(self._extra_artifact_paths),
            lazy=False,
        )

    def set_extra_artifact_paths(self, paths: list[str] | None) -> None:
        self._extra_artifact_paths = [
            str(p).strip() for p in (paths or []) if str(p).strip()
        ]

    def _stop_caret_pulse(self) -> None:
        if self._caret_timer.isActive():
            self._caret_timer.stop()
        self._caret_opacity = 0.85
        try:
            self._caret_label.hide()
        except RuntimeError:
            pass

    def _ensure_caret_style(self) -> None:
        """主题色只在首次/主题切换时写 stylesheet；脉冲只改 opacity effect。"""
        if getattr(self, "_caret_styled", False):
            return
        dark = is_app_dark()
        accent = tokens.color("primary", dark=dark)
        self._caret_label.setText("|")
        self._caret_label.setStyleSheet(
            f"QLabel#TmStreamCaret {{"
            f" color: {accent};"
            f" font-size: {CHAT_BODY_PX}px;"
            f" font-weight: 400;"
            f" background: transparent;"
            f" padding: 0 1px;"
            f" margin: 0;"
            f"}}"
        )
        self._caret_styled = True

    def _sync_caret_label(self, *, visible: bool) -> None:
        self._ensure_caret_style()
        op = max(0.35, min(0.9, float(self._caret_opacity)))
        try:
            from PyQt6.QtWidgets import QGraphicsOpacityEffect

            effect = self._caret_label.graphicsEffect()
            if not isinstance(effect, QGraphicsOpacityEffect):
                effect = QGraphicsOpacityEffect(self._caret_label)
                self._caret_label.setGraphicsEffect(effect)
            effect.setOpacity(op)
        except Exception:
            pass
        self._caret_label.setVisible(bool(visible))

    def _on_caret_pulse(self) -> None:
        if not self._streaming:
            self._stop_caret_pulse()
            return
        self._caret_phase = breath_advance(self._caret_phase)
        # 约 0.35–0.9 透明度脉冲：仅改 opacity effect，禁止每 tick setStyleSheet
        self._caret_opacity = 0.35 + 0.55 * breath_g(self._caret_phase)
        self._sync_caret_label(visible=True)

    def _set_streaming_html(self, text: str, *, cursor: bool) -> None:
        # 内容更新走 set_body / UiDebounce；光标用独立 label 脉冲，禁止每 tick setHtml。
        from components.test_mgmt.tm_chat_styles import CHAT_BODY_LH

        ink = text_secondary()
        if text_needs_markdown_render(text):
            src = prepare_streaming_markdown_source(text)
            inner = _markdown_block_to_html(src)
            if not inner:
                inner = (
                    f'<div class="tm-plain" style="color:{ink};font-size:{CHAT_BODY_PX}px;'
                    f'line-height:{CHAT_BODY_LH};font-family:{font_stack("ui")};">'
                    f"{_escape_html_breaks(text)}</div>"
                )
            self._has_wide_table = "xm-table" in (inner or "")
            body_html = inner
        else:
            self._has_wide_table = False
            body = _escape_html_breaks(text)
            body_html = (
                f'<div class="tm-plain" style="color:{ink};font-size:{CHAT_BODY_PX}px;'
                f'line-height:{CHAT_BODY_LH};font-family:{font_stack("ui")};">{body}</div>'
            )
        html = f'<div class="tm-assistant-doc tm-streaming">{body_html}</div>'
        configure_qtext_document_font(
            self._browser.document(), make_ui_font(point_size=10.5), default_pt=10.5
        )
        apply_document_stylesheet(self._browser.document(), self._doc_style())
        self._browser.setHtml(html)
        if cursor:
            self._sync_caret_label(visible=True)
        else:
            self._stop_caret_pulse()

    def _refresh_artifacts(self, enabled: bool) -> None:
        while self._files_layout.count():
            item = self._files_layout.takeAt(0)
            w = item.widget()
            if w is not None:
                w.deleteLater()
        if not enabled:
            self._files.hide()
            self._files_caption.hide()
            return
        cards = merge_artifact_cards(self._plain, self._extra_artifact_paths)
        for card in cards:
            path = str(card.get("path") or "")
            name = str(card.get("name") or Path(path).name)
            if path:
                row = _AttachmentRow(path, self._files, variant="elevated")
                row.open_requested.connect(self.attachment_open_requested.emit)
                self._files_layout.addWidget(row)
            elif name:
                lab = QLabel(name, self._files)
                lab.setObjectName("TmUserMeta")
                self._files_layout.addWidget(lab)
        has = self._files_layout.count() > 0
        self._files.setVisible(has)
        # E3：默认隐藏「产物」caption，减少 chrome
        self._files_caption.hide()

    def _restyle_browser(self) -> None:
        sty = self._browser.style()
        if sty is not None:
            sty.unpolish(self._browser)
            sty.polish(self._browser)
        self._browser.update()

    def _fit_browser_height(self) -> None:
        if self._browser.isHidden():
            return
        doc = self._browser.document()
        vw = max(100, self._browser.viewport().width() or self._browser.width() or 100)
        if self._has_wide_table:
            # 先按理想宽度量测，宽于视口则开横条
            doc.setTextWidth(-1)
            ideal = int(doc.idealWidth())
            if ideal > vw + 4:
                self._browser.setHorizontalScrollBarPolicy(
                    Qt.ScrollBarPolicy.ScrollBarAsNeeded
                )
                doc.setTextWidth(max(ideal, vw))
                hbar_h = self._browser.horizontalScrollBar().sizeHint().height()
                h = int(doc.size().height()) + 8 + max(0, hbar_h)
            else:
                self._browser.setHorizontalScrollBarPolicy(
                    Qt.ScrollBarPolicy.ScrollBarAlwaysOff
                )
                doc.setTextWidth(vw)
                h = int(doc.size().height()) + 8
        else:
            self._browser.setHorizontalScrollBarPolicy(
                Qt.ScrollBarPolicy.ScrollBarAlwaysOff
            )
            doc.setTextWidth(vw)
            h = int(doc.size().height()) + 8
        target = max(24, h)
        # 高度差 <4px 跳过，减少流式/resize 时 setFixedHeight 风暴
        if abs(int(self._browser.height()) - target) < 4:
            return
        self._browser.setFixedHeight(target)

    def resizeEvent(self, event) -> None:  # noqa: N802
        super().resizeEvent(event)
        # 流式中由 transcript layout+scroll 合并量高，避免每个 resize 同步扫
        if not self._streaming:
            self._fit_browser_height()

    def _copy(self) -> None:
        if not self._plain:
            return
        QGuiApplication.clipboard().setText(self._plain)
        prev_tip = self._copy_btn.toolTip() or "复制"
        self._copy_btn.setToolTip("已复制")
        # 兼容旧测试：短暂改文案提示
        prev_text = self._copy_btn.text()
        self._copy_btn.setText("✓")
        def _restore() -> None:
            self._copy_btn.setText(prev_text or "⎘")
            self._copy_btn.setToolTip(prev_tip)

        QTimer.singleShot(1200, _restore)

    def _on_anchor(self, url: QUrl) -> None:
        scheme = (url.scheme() or "").lower()
        if scheme in {"http", "https"}:
            QDesktopServices.openUrl(url)
            return
        if scheme in {"tm-open", "file"}:
            path = path_from_open_href(url.toString())
            if path:
                self.attachment_open_requested.emit(path)
                return
            if scheme == "file":
                QDesktopServices.openUrl(url)

    def apply_theme(self) -> None:
        dark = is_app_dark()
        muted = text_muted()
        secondary = text_secondary()
        fg = text_primary()
        ui = font_stack("ui")
        self.setStyleSheet(
            f"""
            QLabel#TmMsgLabel {{
                color: {muted};
                font-family: {ui};
                font-size: {CHAT_META_PX}px;
                font-weight: 500;
                letter-spacing: 0.02em;
            }}
            QLabel#TmAssistantPreamble {{
                color: {secondary};
                font-family: {ui};
                font-size: {CHAT_BODY_PX - 1}px;
                font-weight: 400;
                line-height: 1.65;
                padding: 0 0 6px 0;
                margin: 0;
                border: none;
                background: transparent;
            }}
            QLabel#TmAssistantFilesCaption {{
                color: {muted};
                font-family: {ui};
                font-size: {CHAT_META_PX}px;
                font-weight: 500;
                letter-spacing: 0.02em;
                padding: 0;
                margin: 0;
                background: transparent;
                border: none;
            }}
            QFrame#TmAssistantResultRule {{
                background: transparent;
                border: none;
                max-height: 0px;
                margin: 0;
            }}
            QFrame#TmAssistantMessage {{
                background: transparent;
                border: none;
            }}
            QTextBrowser#TmAssistantBody {{
                background: transparent;
                border: none;
                color: {fg};
                font-family: {ui};
                font-size: {CHAT_BODY_PX}px;
            }}
            QTextBrowser#TmAssistantBody[streaming="true"] {{
                color: {secondary};
                font-family: {ui};
                font-size: {CHAT_BODY_PX}px;
                border: none;
                padding-left: 0;
                background: transparent;
            }}
            QTextBrowser#TmAssistantBody[afterArtifacts="true"] {{
                border-top: none;
                padding-top: 4px;
                margin-top: 0;
            }}
            QWidget#TmAssistantFiles {{
                background: transparent;
                border: none;
            }}
            QWidget#TmAssistantActions {{
                background: transparent;
                border: none;
                min-height: 28px;
            }}
            QLabel#TmUserMeta {{
                color: {muted};
                font-family: {ui};
                font-size: {CHAT_META_PX}px;
            }}
            """
            + ghost_icon_btn_qss("TmCopyBtn", "TmRegenBtn", dark=dark)
        )
        # 主题切换后需重写光标色；脉冲路径只改 opacity
        self._caret_styled = False
        flatten_text_browser(self._browser)
        self._browser.setFont(make_ui_font(point_size=10.5))
        self._preamble.setFont(make_ui_font(point_size=10))
        for i in range(self._files_layout.count()):
            w = self._files_layout.itemAt(i).widget()
            apply = getattr(w, "_apply_row_theme", None)
            if callable(apply):
                apply()
        self._restyle_browser()
        if self._streaming and self._caret_label.isVisible():
            self._ensure_caret_style()
        self._sync_actions_visibility()

    def _doc_style(self) -> str:
        return xiaotai_markdown_document_style() + assistant_doc_css()


def _escape_html_breaks(text: str) -> str:
    return (
        str(text or "")
        .replace("&", "&amp;")
        .replace("<", "&lt;")
        .replace(">", "&gt;")
        .replace("\n", "<br/>")
    )


class NoticeMessageWidget(QFrame):
    """极简提示行：灰字前缀；warn 仅细琥珀左边条。"""

    def __init__(self, parent: QWidget | None = None):
        super().__init__(parent)
        self.setObjectName("TmNoticeMessage")
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        self._title = ""
        self._body = ""
        self._variant = "default"

        layout = QHBoxLayout(self)
        # A5：左边条外再 +4px 内边距
        layout.setContentsMargins(10, 4, 4, 4)
        layout.setSpacing(0)

        self._badge = QLabel(self)
        self._badge.setObjectName("TmNoticeBadge")
        self._badge.hide()

        self._line = QLabel(self)
        self._line.setObjectName("TmNoticeLine")
        self._line.setWordWrap(True)
        layout.addWidget(self._line, 1)
        self.apply_theme()

    def set_content(self, text: str, *, title: str = "") -> None:
        self._title = str(title or "").strip()
        self._body = str(text or "").strip()
        self._variant = self._resolve_variant(self._title)
        self._badge.hide()
        if self._variant == "tools":
            self._line.setText(f"工具 · {self._body}" if self._body else "工具")
        elif self._variant == "stop":
            self._line.setText(
                f"已停止 · {self._body}" if self._body else "已停止生成。"
            )
        elif self._variant == "warn":
            self._line.setText(
                f"{self._title} · {self._body}"
                if self._title and self._body
                else (self._body or self._title)
            )
        else:
            self._line.setText(
                f"{self._title}：{self._body}"
                if self._title and self._body
                else (self._body or self._title)
            )
        self.apply_theme()

    @staticmethod
    def _resolve_variant(title: str) -> str:
        t = str(title or "").strip()
        if t in {"工具", "探索"}:
            return "tools"
        if t in {"已停止", "停止"}:
            return "stop"
        if t in {"文件未落盘", "告警", "警告"}:
            return "warn"
        return "default"

    def apply_theme(self) -> None:
        dark = is_app_dark()
        muted = text_muted()
        ui = font_stack("ui")
        warn = tokens.color("status-warning", dark=dark)
        info = tokens.color("status-info", dark=dark)
        if self._variant == "warn":
            bar = warn
            fg = text_primary()
            weight = 500
        elif self._variant in {"tools", "stop"}:
            bar = info
            fg = muted
            weight = 400
        else:
            bar = "transparent"
            fg = muted
            weight = 400
        self.setStyleSheet(
            f"""
            QFrame#TmNoticeMessage {{
                background: transparent;
                border: none;
                border-left: 2px solid {bar};
                border-radius: 0;
            }}
            QLabel#TmNoticeLine {{
                color: {fg};
                font-family: {ui};
                font-size: {CHAT_META_PX}px;
                font-weight: {weight};
                background: transparent;
                border: none;
                padding: 2px 4px 2px 4px;
            }}
            """
        )


class ErrorMessageWidget(QFrame):
    """与 Notice warn 同构：无「提示」标签，左危险边条；可重试上一轮。"""

    retry_requested = pyqtSignal()

    def __init__(self, parent: QWidget | None = None):
        super().__init__(parent)
        self.setObjectName("TmErrorMessage")
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        layout = QHBoxLayout(self)
        layout.setContentsMargins(10, 4, 4, 4)
        layout.setSpacing(8)
        self._body = QLabel(self)
        self._body.setObjectName("TmErrorBody")
        self._body.setWordWrap(True)
        self._body.setTextInteractionFlags(
            Qt.TextInteractionFlag.TextSelectableByMouse
        )
        layout.addWidget(self._body, 1)
        self._retry_btn = QPushButton("重试", self)
        self._retry_btn.setObjectName("TmErrorRetryBtn")
        self._retry_btn.setFlat(True)
        self._retry_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self._retry_btn.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self._retry_btn.setToolTip("重新生成上一轮")
        self._retry_btn.clicked.connect(self.retry_requested.emit)
        layout.addWidget(self._retry_btn, 0, Qt.AlignmentFlag.AlignTop)
        self.apply_theme()

    def set_message(self, message: str) -> None:
        self._body.setText(str(message or "").strip() or "未知错误")

    def apply_theme(self) -> None:
        dark = is_app_dark()
        fg = text_primary()
        ui = font_stack("ui")
        danger = tokens.color("status-danger", dark=dark)
        self.setStyleSheet(
            f"""
            QFrame#TmErrorMessage {{
                background: transparent;
                border: none;
                border-left: 2px solid {danger};
                border-radius: 0;
            }}
            QLabel#TmErrorBody {{
                background: transparent;
                border: none;
                padding: 2px 4px 2px 4px;
                color: {fg};
                font-family: {ui};
                font-size: {CHAT_BODY_PX}px;
                font-weight: 500;
            }}
            """
            + ghost_small_btn_qss("TmErrorRetryBtn", dark=dark)
        )


class _AttachmentRow(QFrame):
    """对话内附件条。variant=elevated 贴对话底；inset 嵌在用户卡片内。"""

    open_requested = pyqtSignal(str)

    def __init__(
        self,
        path: str,
        parent: QWidget | None = None,
        *,
        variant: str = "elevated",
    ):
        super().__init__(parent)
        self.setObjectName("TmAttRow")
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        self.setSizePolicy(QSizePolicy.Policy.Maximum, QSizePolicy.Policy.Maximum)
        self._path = path
        self._variant = "inset" if variant == "inset" else "elevated"
        self._full_name = Path(path).name
        kind = kind_for_path(path)
        layout = QHBoxLayout(self)
        # B6：统一行高 / 内边距
        self.setFixedHeight(36)
        layout.setContentsMargins(10, 6, 10, 6)
        layout.setSpacing(8)

        self._badge = QLabel(badge_label(kind), self)
        self._badge.setObjectName("TmAttBadge")
        self._badge.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self._badge.setProperty("kind", kind)
        self._badge.hide()

        self._btn = QPushButton(self._full_name, self)
        self._btn.setObjectName("TmAttLink")
        self._btn.setFlat(True)
        self._btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self._btn.setToolTip(path)
        self._btn.setSizePolicy(
            QSizePolicy.Policy.Maximum, QSizePolicy.Policy.Preferred
        )
        self._btn.clicked.connect(self._open)
        layout.addWidget(self._btn, 0)

        size = format_size(safe_file_size(path))
        self._meta: QLabel | None = None
        if size:
            self._meta = QLabel(size, self)
            self._meta.setObjectName("TmAttMeta")
            self._meta.setSizePolicy(
                QSizePolicy.Policy.Maximum, QSizePolicy.Policy.Preferred
            )
            layout.addWidget(self._meta)

        self._apply_row_theme()

    def ideal_width(self) -> int:
        """按完整文件名估算自然宽度。"""
        name_w = self._btn.fontMetrics().horizontalAdvance(self._full_name)
        meta_w = (
            self._meta.fontMetrics().horizontalAdvance(self._meta.text())
            if self._meta is not None
            else 0
        )
        gaps = 8
        pad = 20
        badge = 0
        gap_extra = gaps if self._meta is not None else 0
        return pad + badge + gaps + gap_extra + name_w + meta_w

    def apply_width_budget(self, budget: int) -> None:
        """在预算内展示；过长则省略文件名。"""
        budget = max(80, int(budget))
        meta_w = (
            self._meta.fontMetrics().horizontalAdvance(self._meta.text()) + 10
            if self._meta is not None
            else 0
        )
        badge = 0
        pad = 20
        chrome = pad + badge + 10 + meta_w
        name_budget = max(40, budget - chrome)
        fm = self._btn.fontMetrics()
        elided = fm.elidedText(
            self._full_name, Qt.TextElideMode.ElideMiddle, name_budget
        )
        self._btn.setText(elided)
        self.setFixedWidth(min(budget, max(self.ideal_width(), chrome + 40)))
        actual = chrome + fm.horizontalAdvance(elided)
        self.setFixedWidth(min(budget, max(80, actual)))

    def _apply_row_theme(self) -> None:
        dark = is_app_dark()
        muted = text_muted()
        accent = tokens.color("primary", dark=dark)
        fg = text_primary()
        border = tokens.color("border-subtle", dark=dark)
        r = tokens.radius("md")
        # 附件种类色：危险/信息/成功映射 status token；Word 用 primary 区分
        pdf_bg = tokens.color("status-danger", dark=dark)
        word_bg = tokens.color("primary", dark=dark)
        excel_bg = tokens.color("status-success", dark=dark)
        image_bg = tokens.color("status-info", dark=dark)
        kind = str(self._badge.property("kind") or "file")
        bar = {
            "pdf": pdf_bg,
            "word": word_bg,
            "excel": excel_bg,
            "image": image_bg,
        }.get(kind, border)
        ui = font_stack("ui")
        # 统一透明底 + 左边色条，避免附件再叠一层白卡
        frame_css = f"""
            QFrame#TmAttRow {{
                background: transparent;
                border: none;
                border-left: 2px solid {bar};
                border-radius: {r}px;
            }}
            """
        self.setStyleSheet(
            frame_css
            + f"""
            QPushButton#TmAttLink {{
                color: {fg};
                text-align: left;
                border: none;
                background: transparent;
                font-family: {ui};
                font-size: {CHAT_THINKING_PX}px;
                font-weight: 600;
                padding: 0;
            }}
            QPushButton#TmAttLink:hover {{ color: {accent}; }}
            QLabel#TmAttMeta {{
                color: {muted};
                font-family: {ui};
                font-size: {CHAT_META_PX}px;
            }}
            """
        )

    def _open(self) -> None:
        path = str(self._path or "").strip()
        if path:
            self.open_requested.emit(path)
