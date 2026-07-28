"""Right-side structured performance report (themed native Qt, no WebEngine)."""

from __future__ import annotations

from typing import Any, Optional

from PyQt6.QtCore import Qt, QUrl
from PyQt6.QtGui import QColor, QDesktopServices
from PyQt6.QtWidgets import (
    QFrame,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QProgressBar,
    QSizePolicy,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from components.custom_button import CustomButton
from components.custom_scroll_area import CustomScrollArea
from utils.style_manager import global_style_manager
from utils.theme_styles import (
    apply_themed_style,
    danger_text_color,
    error_hint_style,
    hint_text_style,
    success_text_color,
    warning_text_color,
)

_METRIC_KEYS = ("LCP", "INP", "CLS", "FCP", "TTFB", "TBT", "SI")
_STATUS_LABEL = {
    "good": "良好",
    "ni": "需改进",
    "poor": "较差",
    "na": "—",
}
_DEVICE_LABEL = {
    "desktop": "桌面",
    "mobile": "移动端",
}


def _fmt_value(metric: Any) -> str:
    if not isinstance(metric, dict):
        return "—"
    value = metric.get("value")
    if value is None:
        return "—"
    unit = metric.get("unit") or ""
    try:
        if unit == "s":
            return f"{float(value):.2f} s"
        if unit == "":
            return f"{float(value):.3f}"
    except (TypeError, ValueError):
        pass
    return f"{value}{unit}"


def _fmt_status(metric: Any) -> str:
    if not isinstance(metric, dict):
        return "—"
    return _STATUS_LABEL.get(metric.get("status"), metric.get("status") or "—")


def _status_color(status: Any) -> str:
    key = str(status or "")
    if key == "good":
        return success_text_color()
    if key == "ni":
        return warning_text_color()
    if key == "poor":
        return danger_text_color()
    return ""


def _metric_ratio(metric: Any) -> Optional[int]:
    """Map metric value vs good/poor thresholds to 0–100 (higher = better)."""
    if not isinstance(metric, dict):
        return None
    value = metric.get("value")
    good = metric.get("good")
    poor = metric.get("poor")
    if value is None or good is None or poor is None:
        return None
    try:
        v = float(value)
        g = float(good)
        p = float(poor)
    except (TypeError, ValueError):
        return None
    if p <= g:
        # lower-is-better metrics (LCP, CLS, …)
        if v <= g:
            return 100
        if v >= p:
            return 12
        span = max(p - g, 1e-9)
        return max(12, int(100 - ((v - g) / span) * 88))
    # higher-is-better fallback
    if v >= g:
        return 100
    if v <= p:
        return 12
    span = max(g - p, 1e-9)
    return max(12, int(((v - p) / span) * 88 + 12))


def _device_zh(value: Any) -> str:
    text = str(value or "").strip()
    return _DEVICE_LABEL.get(text, text or "—")


class PerfReportView(QWidget):
    """Right container: empty / running / structured report + open full HTML."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self._report_url: Optional[str] = None
        self._banner_mode = "empty"  # empty | running | error
        self._overall_passed: Optional[bool] = None
        self._group_headers: list[QLabel] = []
        self._score_labels: list[QLabel] = []
        self._tables: list[QTableWidget] = []
        self._progress_bars: list[QProgressBar] = []
        self._cards: list[QFrame] = []
        self._build_ui()
        self.apply_theme()
        self.show_empty()

    def _build_ui(self) -> None:
        root = QVBoxLayout(self)
        root.setContentsMargins(16, 16, 16, 16)
        root.setSpacing(12)

        header = QHBoxLayout()
        self.title_label = QLabel("测试报告", self)
        apply_themed_style(self.title_label, "page_title")
        header.addWidget(self.title_label)
        header.addStretch(1)

        self.open_btn = CustomButton(self, "在浏览器打开完整报告")
        apply_themed_style(self.open_btn, "neutral_action")
        self.open_btn.setEnabled(False)
        self.open_btn.clicked.connect(self._open_full_report)
        header.addWidget(self.open_btn)
        root.addLayout(header)

        self.summary_card = QFrame(self)
        self.summary_card.setObjectName("MqttConfigSection")
        summary_layout = QVBoxLayout(self.summary_card)
        summary_layout.setContentsMargins(14, 14, 14, 14)
        summary_layout.setSpacing(8)

        summary_head = QHBoxLayout()
        summary_head.setSpacing(8)
        self.summary_accent = QFrame(self.summary_card)
        self.summary_accent.setObjectName("MqttSectionAccent")
        self.summary_accent.setFixedWidth(3)
        self.summary_accent.setMinimumHeight(18)
        summary_head.addWidget(self.summary_accent)
        self.summary_title = QLabel("结果概览", self.summary_card)
        self.summary_title.setObjectName("MqttSectionHeader")
        summary_head.addWidget(self.summary_title, 1)
        summary_layout.addLayout(summary_head)

        self.overall_label = QLabel(self.summary_card)
        apply_themed_style(self.overall_label, "body_label")
        summary_layout.addWidget(self.overall_label)

        self.meta_label = QLabel(self.summary_card)
        self.meta_label.setWordWrap(True)
        self.meta_label.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        apply_themed_style(self.meta_label, "body_label")
        summary_layout.addWidget(self.meta_label)
        root.addWidget(self.summary_card)
        self.summary_card.hide()

        self.status_banner = QLabel(self)
        self.status_banner.setWordWrap(True)
        self.status_banner.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.status_banner.setSizePolicy(
            QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding
        )
        root.addWidget(self.status_banner, 1)

        scroll = CustomScrollArea(self)
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.Shape.NoFrame)
        apply_themed_style(scroll, "embedded_scroll_area")
        self._table_host = QWidget(scroll)
        self._table_layout = QVBoxLayout(self._table_host)
        self._table_layout.setContentsMargins(0, 0, 0, 0)
        self._table_layout.setSpacing(12)
        scroll.setWidget(self._table_host)
        self._scroll = scroll
        root.addWidget(scroll, 1)

    def apply_theme(self) -> None:
        sm = global_style_manager
        apply_themed_style(self.title_label, "page_title")
        apply_themed_style(self.open_btn, "neutral_action")
        apply_themed_style(self.meta_label, "body_label")
        apply_themed_style(self._scroll, "embedded_scroll_area")
        self._apply_overall_style()
        self._apply_banner_style()

        card_qss = sm.get_style("mqtt_page", "section_card")
        accent_qss = sm.get_style("mqtt_page", "section_accent")
        header_qss = sm.get_style("mqtt_page", "section_header")
        self.summary_card.setStyleSheet(card_qss)
        self.summary_accent.setStyleSheet(accent_qss)
        self.summary_title.setStyleSheet(header_qss)
        for card in self._cards:
            card.setStyleSheet(card_qss)
            for accent in card.findChildren(QFrame, "MqttSectionAccent"):
                accent.setStyleSheet(accent_qss)
            for head in card.findChildren(QLabel, "MqttSectionHeader"):
                head.setStyleSheet(header_qss)

        for table in self._tables:
            apply_themed_style(table, "simple_table")
        for head in self._group_headers:
            apply_themed_style(head, "caption_label")
        for bar in self._progress_bars:
            self._style_progress_bar(bar, bar.property("perfStatus") or "na")
        for score in self._score_labels:
            self._style_score_label(score, score.property("perfScore"))

    def _apply_overall_style(self) -> None:
        if self._overall_passed is None:
            apply_themed_style(self.overall_label, "body_label")
            return
        key = "result_pass" if self._overall_passed else "result_fail"
        apply_themed_style(self.overall_label, key)

    def _apply_banner_style(self) -> None:
        if self._banner_mode == "error":
            self.status_banner.setStyleSheet(error_hint_style())
        else:
            self.status_banner.setStyleSheet(hint_text_style())

    def show_empty(self) -> None:
        self._report_url = None
        self._overall_passed = None
        self._banner_mode = "empty"
        self.open_btn.setEnabled(False)
        self.overall_label.clear()
        self.meta_label.clear()
        self.summary_card.hide()
        self._clear_tables()
        self._scroll.hide()
        self.status_banner.show()
        self.status_banner.setText(
            "尚未运行测试。\n在左侧填写 URL 并开始测试后，报告将显示在此处。"
        )
        self._apply_banner_style()

    def show_running(self, message: str = "测试进行中…") -> None:
        self._report_url = None
        self._overall_passed = None
        self._banner_mode = "running"
        self.open_btn.setEnabled(False)
        self.overall_label.clear()
        self.meta_label.clear()
        self.summary_card.hide()
        self._clear_tables()
        self._scroll.hide()
        self.status_banner.show()
        self.status_banner.setText(message or "测试进行中…")
        self._apply_banner_style()

    def set_running_status(self, message: str) -> None:
        """Update running banner text without wiping the right pane."""
        if self._banner_mode != "running":
            return
        text = (message or "").strip()
        if not text:
            return
        self.status_banner.setText(text)
        self._apply_banner_style()

    def show_error(self, message: str) -> None:
        self._report_url = None
        self._overall_passed = None
        self._banner_mode = "error"
        self.open_btn.setEnabled(False)
        self.overall_label.clear()
        self.meta_label.clear()
        self.summary_card.hide()
        self._clear_tables()
        self._scroll.hide()
        self.status_banner.show()
        self.status_banner.setText(f"任务失败\n{message}")
        self._apply_banner_style()

    def show_summary(self, summary: object, report_url: str = "") -> None:
        data = summary if isinstance(summary, dict) else {}
        self._report_url = report_url or None
        self.open_btn.setEnabled(bool(self._report_url))
        self.status_banner.hide()
        self.summary_card.show()
        self._scroll.show()

        passed = bool(data.get("overallPassed"))
        self._overall_passed = passed
        self.overall_label.setText(
            f"整体结果：{'PASS（达标）' if passed else 'FAIL（未达标）'}"
        )
        self._apply_overall_style()

        meta = data.get("meta") or {}
        cfg = meta.get("config") or {}
        meta_bits = [
            f"生成时间：{meta.get('generatedAt') or '—'}",
            f"设备：{_device_zh(cfg.get('formFactor'))}",
            f"次数：{cfg.get('runs') or '—'}",
            f"Lighthouse：{'开' if cfg.get('lighthouse') else '关'}",
        ]
        urls = cfg.get("urls") or []
        if urls:
            meta_bits.append("URL：" + ", ".join(str(u) for u in urls))
        self.meta_label.setText("\n".join(meta_bits))
        apply_themed_style(self.meta_label, "body_label")

        self._clear_tables()
        results = data.get("results") or []
        if not results:
            empty = QLabel("无分组结果数据。", self._table_host)
            empty.setStyleSheet(hint_text_style())
            self._table_layout.addWidget(empty)
            self._table_layout.addStretch(1)
            return

        for group in results:
            if not isinstance(group, dict):
                continue
            self._table_layout.addWidget(self._build_group_block(group))
        self._table_layout.addStretch(1)
        self.apply_theme()

    def _build_group_block(self, group: dict) -> QWidget:
        card = QFrame(self._table_host)
        card.setObjectName("MqttConfigSection")
        self._cards.append(card)
        layout = QVBoxLayout(card)
        layout.setContentsMargins(14, 14, 14, 14)
        layout.setSpacing(10)

        head_row = QHBoxLayout()
        head_row.setSpacing(8)
        accent = QFrame(card)
        accent.setObjectName("MqttSectionAccent")
        accent.setFixedWidth(3)
        accent.setMinimumHeight(18)
        head_row.addWidget(accent)

        url = group.get("url") or "—"
        network = group.get("networkLabel") or group.get("network") or "—"
        form_factor = _device_zh(group.get("formFactor"))
        group_passed = bool(group.get("passed"))
        title = QLabel(
            f"{url}",
            card,
        )
        title.setObjectName("MqttSectionHeader")
        title.setWordWrap(True)
        head_row.addWidget(title, 1)

        lh = group.get("lighthouse") if isinstance(group.get("lighthouse"), dict) else {}
        score_raw = lh.get("performanceScore") if isinstance(lh, dict) else None
        score_val = None
        if score_raw is not None:
            try:
                score_val = int(round(float(score_raw) * 100))
            except (TypeError, ValueError):
                score_val = None
        if score_val is not None:
            score_label = QLabel(f"{score_val}", card)
            score_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
            score_label.setFixedSize(56, 56)
            score_label.setProperty("perfScore", score_val)
            self._style_score_label(score_label, score_val)
            self._score_labels.append(score_label)
            head_row.addWidget(score_label)
        layout.addLayout(head_row)

        chips = QLabel(
            f"{network}  ·  {form_factor}  ·  "
            f"{'PASS' if group_passed else 'FAIL'}",
            card,
        )
        chips.setWordWrap(True)
        apply_themed_style(chips, "caption_label")
        self._group_headers.append(chips)
        layout.addWidget(chips)

        vitals = group.get("webVitals") or {}
        bars_host = QWidget(card)
        bars_layout = QVBoxLayout(bars_host)
        bars_layout.setContentsMargins(0, 0, 0, 0)
        bars_layout.setSpacing(6)
        for key in _METRIC_KEYS:
            metric = vitals.get(key) if isinstance(vitals, dict) else None
            ratio = _metric_ratio(metric)
            if ratio is None:
                continue
            row = QHBoxLayout()
            row.setSpacing(8)
            name = key
            if isinstance(metric, dict) and metric.get("label"):
                name = str(metric.get("label"))
            name_lbl = QLabel(name, bars_host)
            name_lbl.setMinimumWidth(140)
            apply_themed_style(name_lbl, "caption_label")
            row.addWidget(name_lbl)
            bar = QProgressBar(bars_host)
            bar.setRange(0, 100)
            bar.setValue(ratio)
            bar.setTextVisible(False)
            bar.setFixedHeight(8)
            status = metric.get("status") if isinstance(metric, dict) else "na"
            bar.setProperty("perfStatus", status)
            self._style_progress_bar(bar, status)
            self._progress_bars.append(bar)
            row.addWidget(bar, 1)
            val_lbl = QLabel(_fmt_value(metric), bars_host)
            val_lbl.setMinimumWidth(72)
            val_lbl.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
            color = _status_color(status)
            if color:
                val_lbl.setStyleSheet(f"color: {color}; background: transparent;")
            else:
                apply_themed_style(val_lbl, "caption_label")
            row.addWidget(val_lbl)
            bars_layout.addLayout(row)
        if bars_layout.count():
            layout.addWidget(bars_host)

        table = QTableWidget(len(_METRIC_KEYS), 3, card)
        table.setHorizontalHeaderLabels(["指标", "数值", "评级"])
        table.verticalHeader().setVisible(False)
        table.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        table.setSelectionMode(QTableWidget.SelectionMode.NoSelection)
        table.horizontalHeader().setSectionResizeMode(0, QHeaderView.ResizeMode.Stretch)
        table.horizontalHeader().setSectionResizeMode(1, QHeaderView.ResizeMode.ResizeToContents)
        table.horizontalHeader().setSectionResizeMode(2, QHeaderView.ResizeMode.ResizeToContents)
        apply_themed_style(table, "simple_table")

        for row, key in enumerate(_METRIC_KEYS):
            metric = vitals.get(key) if isinstance(vitals, dict) else None
            label = key
            if isinstance(metric, dict) and metric.get("label"):
                label = metric.get("label")
            table.setItem(row, 0, QTableWidgetItem(str(label)))
            table.setItem(row, 1, QTableWidgetItem(_fmt_value(metric)))
            status_item = QTableWidgetItem(_fmt_status(metric))
            color = _status_color(metric.get("status") if isinstance(metric, dict) else None)
            if color:
                status_item.setForeground(QColor(color))
            table.setItem(row, 2, status_item)

        table.setMinimumHeight(28 * (len(_METRIC_KEYS) + 1))
        self._tables.append(table)
        layout.addWidget(table)
        return card

    def _style_progress_bar(self, bar: QProgressBar, status: Any) -> None:
        color = _status_color(status) or "rgba(148, 163, 184, 0.85)"
        bar.setStyleSheet(
            f"""
            QProgressBar {{
                background: rgba(148, 163, 184, 0.18);
                border: none;
                border-radius: 4px;
            }}
            QProgressBar::chunk {{
                background: {color};
                border-radius: 4px;
            }}
            """
        )

    def _style_score_label(self, label: QLabel, score: Any) -> None:
        try:
            value = int(score)
        except (TypeError, ValueError):
            value = -1
        if value >= 90:
            color = success_text_color()
        elif value >= 50:
            color = warning_text_color()
        elif value >= 0:
            color = danger_text_color()
        else:
            color = "rgba(148, 163, 184, 0.9)"
        label.setStyleSheet(
            f"""
            QLabel {{
                color: {color};
                background: rgba(148, 163, 184, 0.12);
                border: 2px solid {color};
                border-radius: 28px;
                font-size: 18px;
                font-weight: 700;
            }}
            """
        )

    def _clear_tables(self) -> None:
        self._group_headers.clear()
        self._score_labels.clear()
        self._tables.clear()
        self._progress_bars.clear()
        self._cards.clear()
        while self._table_layout.count():
            item = self._table_layout.takeAt(0)
            w = item.widget()
            if w is not None:
                w.deleteLater()

    def _open_full_report(self) -> None:
        if not self._report_url:
            return
        QDesktopServices.openUrl(QUrl(self._report_url))
