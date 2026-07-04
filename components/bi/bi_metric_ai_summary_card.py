"""BI 邮件页：小泰 AI 指标摘要（点击 AI 图标展示带三角指向的解读气泡）。"""

from __future__ import annotations

from PyQt6.QtCore import QPoint, QRect, Qt, QTimer
from PyQt6.QtGui import QFont
from PyQt6.QtWidgets import QFrame, QHBoxLayout, QLabel, QPushButton, QSizePolicy, QVBoxLayout, QWidget

from components.bi.bi_metric_styles import (
    bi_metric_ai_summary_inline_stylesheet,
    bi_metric_ai_summary_stylesheet,
)
from components.bi.bi_metric_ai_summary_tooltip import format_summary_tooltip_html
from utils.pointed_tooltip import (
    hide_pointed_tooltip,
    pointed_tooltip_visible,
    show_pointed_tooltip,
)


class BiMetricAiSummaryCard(QFrame):
    MIN_HEIGHT = 72

    def __init__(self, parent: QWidget | None = None, *, compact: bool = False) -> None:
        super().__init__(parent)
        self._compact = compact
        self._summary_text = ""
        self._generating = False
        self._badge_blink_on = False
        self._ai_summary_tooltip_pinned = False
        self.setObjectName("BiMetricAiSummaryInline" if compact else "BiMetricAiSummaryCard")
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)

        root = QVBoxLayout(self)
        if compact:
            root.setContentsMargins(0, 4, 0, 0)
        else:
            root.setContentsMargins(16, 12, 16, 12)
        root.setSpacing(0)

        header = QHBoxLayout()
        header.setContentsMargins(0, 0, 0, 0)
        header.setSpacing(6)

        self._title_label = QLabel("小泰解读", self)
        self._title_label.setObjectName("BiMetricAiSummaryTitle")
        header.addWidget(self._title_label, 0, Qt.AlignmentFlag.AlignVCenter)

        header.addStretch(1)

        self._status_label = QLabel("", self)
        self._status_label.setObjectName("BiMetricAiSummaryStatus")
        header.addWidget(self._status_label, 0, Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignRight)

        self._ai_badge_btn = QPushButton("AI", self)
        self._ai_badge_btn.setObjectName("BiMetricAiSummaryBadge")
        self._ai_badge_btn.setFlat(True)
        self._ai_badge_btn.setFixedSize(16, 16)
        self._ai_badge_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self._ai_badge_btn.setToolTip("点击查看小泰解读")
        self._ai_badge_btn.clicked.connect(self._on_ai_badge_clicked)
        header.addWidget(self._ai_badge_btn, 0, Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignRight)

        self._blink_timer = QTimer(self)
        self._blink_timer.setInterval(480)
        self._blink_timer.timeout.connect(self._toggle_badge_blink)

        root.addLayout(header)
        self.apply_theme()
        self._sync_card_height()
        self.set_loading()

    def apply_theme(self) -> None:
        if self._compact:
            self.setStyleSheet(bi_metric_ai_summary_inline_stylesheet())
        else:
            self.setStyleSheet(bi_metric_ai_summary_stylesheet())
        self._refresh_badge_style()

    def set_loading(self, message: str = "正在深度分析看板数据…") -> None:
        self._status_label.setText("生成中")
        self._summary_text = str(message or "").strip()
        self._set_generating(True)
        self._refresh_open_tooltip()

    def set_pending(self) -> None:
        """筛选变更后的防抖等待期：展示待更新状态，提示小泰即将解读。"""
        self._status_label.setText("待更新")
        self._set_generating(True)
        self._refresh_open_tooltip()

    def set_streaming(self) -> None:
        self._status_label.setText("生成中")
        self._set_generating(True)

    def set_done(self) -> None:
        self._status_label.setText("")
        self._set_generating(False)
        self._refresh_open_tooltip()

    def set_error(self, message: str) -> None:
        self._status_label.setText("")
        self._summary_text = str(message or "").strip()
        self._set_generating(False)
        self._refresh_open_tooltip()

    def set_summary_text(self, text: str) -> None:
        self._summary_text = str(text or "").strip()
        self._refresh_open_tooltip()

    def append_summary_text(self, text: str) -> None:
        if not text:
            return
        self._summary_text = f"{self._summary_text}{text}"
        self._refresh_open_tooltip()

    def summary_text(self) -> str:
        return self._summary_text

    def hideEvent(self, event) -> None:  # noqa: N802
        hide_pointed_tooltip()
        self._ai_summary_tooltip_pinned = False
        self._blink_timer.stop()
        super().hideEvent(event)

    def _set_generating(self, generating: bool) -> None:
        self._generating = bool(generating)
        button = self._ai_badge_btn
        button.setProperty("generating", self._generating)
        if self._generating:
            self._badge_blink_on = True
            button.setProperty("blink", "on")
            self._blink_timer.start()
        else:
            self._blink_timer.stop()
            button.setProperty("blink", "")
        self._refresh_badge_style()

    def _toggle_badge_blink(self) -> None:
        if not self._generating:
            self._blink_timer.stop()
            return
        self._badge_blink_on = not self._badge_blink_on
        self._ai_badge_btn.setProperty("blink", "on" if self._badge_blink_on else "off")
        self._refresh_badge_style()

    def _refresh_badge_style(self) -> None:
        button = self._ai_badge_btn
        style = button.style()
        style.unpolish(button)
        style.polish(button)
        button.update()

    def _on_ai_badge_clicked(self) -> None:
        if not pointed_tooltip_visible():
            self._ai_summary_tooltip_pinned = False
        elif self._ai_summary_tooltip_pinned:
            hide_pointed_tooltip()
            self._ai_summary_tooltip_pinned = False
            return
        hide_pointed_tooltip()
        self._show_summary_tooltip()
        self._ai_summary_tooltip_pinned = True

    def _refresh_open_tooltip(self) -> None:
        if self._ai_summary_tooltip_pinned and pointed_tooltip_visible():
            self._show_summary_tooltip()

    def _tooltip_text(self) -> str:
        status = self._status_label.text().strip()
        if status == "待更新":
            return "筛选条件已变更，小泰将在数据稳定约 3 秒后更新解读…"
        text = self._summary_text.strip()
        if text:
            return text
        if status == "生成中":
            return "正在深度分析看板数据，请稍候…"
        return "暂无解读内容，请调整筛选条件后重试。"

    def _show_summary_tooltip(self) -> None:
        anchor = self._ai_badge_btn
        if not anchor.isVisible():
            return
        global_rect = QRect(anchor.mapToGlobal(QPoint(0, 0)), anchor.size())
        show_pointed_tooltip(
            format_summary_tooltip_html(self._tooltip_text()),
            anchor_widget=anchor,
            anchor_global_rect=global_rect,
            max_width=400,
            min_width=240,
            pad_h=14,
            pad_v=12,
            font_point_size=12,
            font_weight=QFont.Weight.Normal,
            force_multiline=True,
            rich_text=True,
        )

    def _sync_card_height(self) -> None:
        header_height = 16 if self._compact else 22
        if self._compact:
            total_height = 4 + header_height
        else:
            total_height = 12 + header_height + 12
        self.setMinimumHeight(max(0 if self._compact else self.MIN_HEIGHT, total_height))
        self.updateGeometry()
