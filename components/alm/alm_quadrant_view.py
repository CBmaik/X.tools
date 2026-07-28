"""ALM 四象限视图：点击成员卡片后展示个人工作项/缺陷/测试计划/测试用例数据。"""

from __future__ import annotations

from utils.design_tokens import color

import datetime
from collections import defaultdict

from PyQt6.QtCore import Qt, pyqtSignal
from PyQt6.QtGui import QFontMetrics, QPainter
from PyQt6.QtWidgets import (
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QSizePolicy,
    QVBoxLayout,
    QWidget,
)

from components.custom_scroll_area import CustomScrollArea
from components.alm.ui.cursor_helper import apply_pointer_cursor
from components.alm.ui.icon_paint_utils import (
    paint_bug_icon,
    paint_chart_bars_icon,
    paint_chevron_back_icon,
    paint_clipboard_icon,
    paint_flame_icon,
    paint_flask_icon,
    paint_hourglass_icon,
)
from components.alm.theme_bridge import global_theme_manager

_MAX_SUMMARY_ROWS = 4
_MAX_ACTION_ITEMS = 5
_STAT_HEIGHT = 44
_HIGH_PRIORITIES = ("P0", "P1", "高", "极高", "紧急")
_PRIORITY_RANK = {
    "P0": 0,
    "紧急": 0,
    "极高": 0,
    "P1": 1,
    "高": 1,
    "P2": 2,
    "中": 2,
    "P3": 3,
    "低": 3,
}

_STAT_ICONS = {
    "work": paint_clipboard_icon,
    "pending": paint_hourglass_icon,
    "priority": paint_flame_icon,
}
_CELL_ICONS = {
    0: paint_clipboard_icon,
    1: paint_bug_icon,
    2: paint_chart_bars_icon,
    3: paint_flask_icon,
}


def _t():
    return global_theme_manager.tokens


def work_item_action_sort_key(row) -> tuple[int, int, str]:
    """Sort key: higher priority first, then nearer deadline, then title."""
    priority = str(row[8] if len(row) > 8 else "").strip()
    deadline = str(row[16] if len(row) > 16 else "").strip()
    title = str(row[2] if len(row) > 2 else "").strip()
    rank = _PRIORITY_RANK.get(priority, 9)
    days = 10_000
    if deadline:
        try:
            if len(deadline) >= 10:
                deadline_date = datetime.datetime.strptime(deadline[:10], "%Y-%m-%d").date()
                days = (deadline_date - datetime.date.today()).days
        except ValueError:
            pass
    return (rank, days, title)


def parse_deadline_warning(deadline_raw: str) -> dict | None:
    """解析截止日期，返回预警信息。"""
    try:
        deadline = deadline_raw.strip()
        if not deadline:
            return None
        if len(deadline) >= 10:
            deadline_date = datetime.datetime.strptime(deadline[:10], "%Y-%m-%d").date()
            today = datetime.date.today()
            delta = (deadline_date - today).days
            if delta < 0:
                return {"label": f"逾期{-delta}天", "color": color("status-danger")}
            if delta == 0:
                return {"label": "今天截止", "color": color("status-warning")}
            if delta <= 3:
                return {"label": f"{delta}天后截止", "color": color("status-warning")}
    except Exception:
        pass
    return None


class _ElideLabel(QLabel):
    """Single-line label that elides on the right when too narrow."""

    def __init__(self, text: str = "", parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._full_text = text
        self.setText(text)
        self.setWordWrap(False)

    def set_full_text(self, text: str) -> None:
        self._full_text = text
        self._apply_elide()

    def resizeEvent(self, event) -> None:  # noqa: N802
        super().resizeEvent(event)
        self._apply_elide()

    def _apply_elide(self) -> None:
        metrics = QFontMetrics(self.font())
        elided = metrics.elidedText(self._full_text, Qt.TextElideMode.ElideRight, max(20, self.width()))
        self.setText(elided)
        self.setToolTip(self._full_text if elided != self._full_text else "")


class _PaintedIcon(QWidget):
    """固定尺寸的矢量图标槽。"""

    def __init__(
        self,
        paint_fn,
        *,
        color: str,
        size: int = 28,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self._paint_fn = paint_fn
        self._color = color
        self.setFixedSize(size, size)
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)

    def set_color(self, color: str) -> None:
        self._color = color
        self.update()

    def paintEvent(self, event) -> None:  # noqa: N802
        del event
        painter = QPainter(self)
        self._paint_fn(painter, self.rect(), self._color)
        painter.end()


class _QuadrantBackButton(QPushButton):
    """苹果风返回：自绘 chevron + 文案，无描边盒子。"""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("AlmQuadrantBackBtn")
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setFlat(True)
        self.setFixedHeight(32)
        self.setMinimumWidth(72)
        self._icon = _PaintedIcon(paint_chevron_back_icon, color=color("status-info"), size=18, parent=self)
        row = QHBoxLayout(self)
        row.setContentsMargins(4, 0, 10, 0)
        row.setSpacing(2)
        row.addWidget(self._icon, 0, Qt.AlignmentFlag.AlignVCenter)
        label = QLabel("返回", self)
        label.setObjectName("AlmQuadrantBackLabel")
        label.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)
        row.addWidget(label, 0, Qt.AlignmentFlag.AlignVCenter)

    def apply_theme(self) -> None:
        t = _t()
        self._icon.set_color(t.accent)
        self.setStyleSheet(
            f"""
            QPushButton#AlmQuadrantBackBtn {{
                background: transparent;
                border: none;
                border-radius: 8px;
                padding: 0;
            }}
            QPushButton#AlmQuadrantBackBtn:hover {{
                background: {t.accent}14;
            }}
            QPushButton#AlmQuadrantBackBtn:pressed {{
                background: {t.accent}22;
            }}
            QLabel#AlmQuadrantBackLabel {{
                color: {t.accent};
                font-size: 15px;
                font-weight: 500;
                background: transparent;
            }}
            """
        )


class _QuadrantCell(QFrame):
    """单个象限卡片：状态汇总 + 可行动清单。"""

    clicked = pyqtSignal(int)
    item_clicked = pyqtSignal(int, str, str, str)  # tab_index, uuid, number, name

    def __init__(
        self,
        title: str,
        tab_index: int,
        accent_key: str,
        empty_title: str,
        parent: QWidget | None = None,
    ):
        super().__init__(parent)
        self._tab_index = tab_index
        self._accent_key = accent_key
        color_primary = color(accent_key)  # type: ignore[arg-type]
        self._color_primary = color_primary
        self._empty_title = empty_title
        self.setObjectName("AlmQuadrantCell")
        apply_pointer_cursor(self)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(16, 14, 16, 14)
        layout.setSpacing(10)

        header = QHBoxLayout()
        header.setContentsMargins(0, 0, 0, 0)
        header.setSpacing(10)

        icon_container = QFrame(self)
        icon_container.setObjectName("AlmQuadrantIconContainer")
        icon_container.setFixedSize(36, 36)
        self._icon_container = icon_container
        icon_container.setStyleSheet(
            f"""
            QFrame#AlmQuadrantIconContainer {{
                background: {color_primary}18;
                border-radius: 10px;
            }}
            """
        )
        icon_layout = QVBoxLayout(icon_container)
        icon_layout.setContentsMargins(0, 0, 0, 0)
        icon_layout.setAlignment(Qt.AlignmentFlag.AlignCenter)
        paint_fn = _CELL_ICONS.get(tab_index, paint_clipboard_icon)
        self._icon = _PaintedIcon(paint_fn, color=color_primary, size=22, parent=icon_container)
        icon_layout.addWidget(self._icon)
        header.addWidget(icon_container)

        title_layout = QVBoxLayout()
        title_layout.setContentsMargins(0, 0, 0, 0)
        title_layout.setSpacing(2)

        self._title_label = QLabel(title)
        self._title_label.setObjectName("AlmQuadrantTitle")
        title_layout.addWidget(self._title_label)

        self._subtitle_label = QLabel("查看全部")
        self._subtitle_label.setObjectName("AlmQuadrantSubtitle")
        title_layout.addWidget(self._subtitle_label)

        header.addLayout(title_layout)
        header.addStretch(1)

        badge_container = QFrame(self)
        badge_container.setObjectName("AlmQuadrantBadgeContainer")
        badge_container.setFixedSize(32, 32)
        self._badge_container = badge_container
        badge_container.setStyleSheet(
            f"""
            QFrame#AlmQuadrantBadgeContainer {{
                background: {color_primary};
                border-radius: 16px;
            }}
            """
        )
        badge_layout = QVBoxLayout(badge_container)
        badge_layout.setContentsMargins(0, 0, 0, 0)
        badge_layout.setAlignment(Qt.AlignmentFlag.AlignCenter)

        self._count_label = QLabel("0")
        self._count_label.setObjectName("AlmQuadrantBadge")
        badge_layout.addWidget(self._count_label)
        header.addWidget(badge_container)

        layout.addLayout(header)

        self._divider = QFrame()
        self._divider.setObjectName("AlmQuadrantDivider")
        self._divider.setFixedHeight(1)
        layout.addWidget(self._divider)

        self._scroll = CustomScrollArea(self)
        self._scroll.setObjectName("AlmQuadrantScroll")
        self._scroll.setWidgetResizable(True)
        self._scroll.setFrameShape(QFrame.Shape.NoFrame)
        self._scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self._scroll.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAsNeeded)
        self._scroll.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)

        self._summary_host = QWidget()
        self._summary_host.setObjectName("AlmQuadrantSummaryHost")
        summary_layout = QVBoxLayout(self._summary_host)
        summary_layout.setContentsMargins(0, 0, 4, 0)
        summary_layout.setSpacing(2)
        summary_layout.setAlignment(Qt.AlignmentFlag.AlignTop)
        self._scroll.setWidget(self._summary_host)
        layout.addWidget(self._scroll, 1)

        self._status_rows: list[_SummaryRow | _ItemRow] = []
        self._apply_style()

    def mousePressEvent(self, event):
        if event is not None and event.button() == Qt.MouseButton.LeftButton:
            self.clicked.emit(self._tab_index)
        super().mousePressEvent(event)

    def set_data(
        self,
        total_count: int,
        status_items: list[tuple[str, int, str, tuple | None, dict | None]],
    ):
        """更新象限数据。

        status_items: [(label, count, fg_color, click_data, extra_info), ...]
        - click_data is None → 汇总行
        - click_data is (uuid, number, name) → 可点击条目行
        """
        self._count_label.setText(str(total_count))
        if total_count > 0:
            self._subtitle_label.setText(f"查看全部 {total_count} 条")
            self._subtitle_label.show()
        else:
            self._subtitle_label.setText("暂无")
            self._subtitle_label.show()

        for sr in self._status_rows:
            sr.remove_from_layout()
        self._status_rows.clear()

        layout = self._summary_host.layout()
        assert layout is not None
        while layout.count():
            item = layout.takeAt(0)
            widget = item.widget()
            if widget is not None:
                widget.deleteLater()

        if not status_items:
            empty = QLabel(f"{self._empty_title}\n同步数据后显示")
            empty.setObjectName("AlmQuadrantEmpty")
            empty.setAlignment(Qt.AlignmentFlag.AlignCenter)
            empty.setWordWrap(True)
            layout.addWidget(empty)
        else:
            for label_text, count, fg_color, click_data, extra_info in status_items:
                if click_data is not None:
                    row = _ItemRow(
                        label_text,
                        fg_color,
                        click_data,
                        self._summary_host,
                        extra_info=extra_info,
                        on_clicked=self._on_status_row_clicked,
                    )
                else:
                    row = _SummaryRow(label_text, count, fg_color, self._summary_host)
                layout.addWidget(row.widget)
                self._status_rows.append(row)

        layout.addStretch(1)
        self._apply_style()

    def _on_status_row_clicked(self, click_data: tuple[str, str, str]):
        item_uuid, item_number, item_name = click_data
        self.item_clicked.emit(self._tab_index, item_uuid, item_number, item_name)

    def apply_theme(self):
        self._color_primary = color(self._accent_key)  # type: ignore[arg-type]
        self._icon.set_color(self._color_primary)
        self._icon_container.setStyleSheet(
            f"""
            QFrame#AlmQuadrantIconContainer {{
                background: {self._color_primary}18;
                border-radius: 10px;
            }}
            """
        )
        self._badge_container.setStyleSheet(
            f"""
            QFrame#AlmQuadrantBadgeContainer {{
                background: {self._color_primary};
                border-radius: 16px;
            }}
            """
        )
        self._apply_style()

    def _apply_style(self):
        t = _t()
        self.setStyleSheet(
            f"""
            QFrame#AlmQuadrantCell {{
                background: {t.alm_filter_field_bg};
                border: 1px solid {t.alm_filter_panel_border};
                border-radius: 16px;
            }}
            QFrame#AlmQuadrantCell:hover {{
                border: 2px solid {self._color_primary};
            }}
            QLabel#AlmQuadrantTitle {{
                color: {t.text_primary};
                font-size: 15px;
                font-weight: 600;
                background: transparent;
            }}
            QLabel#AlmQuadrantSubtitle {{
                color: {t.text_muted};
                font-size: 11px;
                background: transparent;
            }}
            QLabel#AlmQuadrantBadge {{
                color: white;
                font-size: 13px;
                font-weight: 700;
                background: transparent;
            }}
            QFrame#AlmQuadrantDivider {{
                background: {t.row_divider};
                border: none;
            }}
            QLabel#AlmQuadrantEmpty {{
                color: {t.text_muted};
                font-size: 12px;
                padding: 16px 8px;
                background: transparent;
            }}
            QScrollArea#AlmQuadrantScroll {{
                background: transparent;
                border: none;
            }}
            QScrollArea#AlmQuadrantScroll > QWidget > QWidget {{
                background: transparent;
            }}
            """
        )


class _StatItem:
    """横向紧凑统计条：图标 + 数值/标签（高度约 44px）。"""

    def __init__(self, label: str, icon_key: str, accent_key: str, parent: QWidget):
        self.widget = QFrame(parent)
        self.widget.setObjectName("AlmQuadrantStatItem")
        self.widget.setFixedHeight(_STAT_HEIGHT)
        self.widget.setSizePolicy(QSizePolicy.Policy.Minimum, QSizePolicy.Policy.Fixed)
        self._accent_key = accent_key
        accent = color(accent_key)  # type: ignore[arg-type]

        row = QHBoxLayout(self.widget)
        row.setContentsMargins(10, 6, 14, 6)
        row.setSpacing(10)

        icon_wrap = QFrame(self.widget)
        icon_wrap.setObjectName("AlmQuadrantStatIconWrap")
        icon_wrap.setFixedSize(28, 28)
        self._icon_wrap = icon_wrap
        icon_wrap.setStyleSheet(
            f"""
            QFrame#AlmQuadrantStatIconWrap {{
                background: {accent}16;
                border-radius: 8px;
            }}
            """
        )
        icon_layout = QVBoxLayout(icon_wrap)
        icon_layout.setContentsMargins(0, 0, 0, 0)
        icon_layout.setAlignment(Qt.AlignmentFlag.AlignCenter)
        paint_fn = _STAT_ICONS.get(icon_key, paint_clipboard_icon)
        self._icon = _PaintedIcon(paint_fn, color=accent, size=18, parent=icon_wrap)
        icon_layout.addWidget(self._icon)
        row.addWidget(icon_wrap, 0, Qt.AlignmentFlag.AlignVCenter)

        text_col = QVBoxLayout()
        text_col.setContentsMargins(0, 0, 0, 0)
        text_col.setSpacing(0)

        self._value_label = QLabel("0")
        self._value_label.setObjectName("AlmQuadrantStatValue")
        text_col.addWidget(self._value_label)

        label_label = QLabel(label)
        label_label.setObjectName("AlmQuadrantStatLabel")
        text_col.addWidget(label_label)
        row.addLayout(text_col, 0)

    def set_value(self, value: int):
        self._value_label.setText(str(value))

    def apply_theme(self) -> None:
        t = _t()
        accent = color(self._accent_key)  # type: ignore[arg-type]
        self.widget.setStyleSheet(
            f"""
            QFrame#AlmQuadrantStatItem {{
                background: {t.alm_filter_field_bg};
                border: 1px solid {t.alm_filter_panel_border};
                border-radius: 12px;
            }}
            QLabel#AlmQuadrantStatValue {{
                color: {t.text_primary};
                font-size: 16px;
                font-weight: 700;
                background: transparent;
            }}
            QLabel#AlmQuadrantStatLabel {{
                color: {t.text_muted};
                font-size: 11px;
                background: transparent;
            }}
            """
        )
        self._icon_wrap.setStyleSheet(
            f"""
            QFrame#AlmQuadrantStatIconWrap {{
                background: {accent}16;
                border-radius: 8px;
            }}
            """
        )
        self._icon.set_color(accent)


class _SummaryRow:
    """状态/等级汇总行：色点 + 标签 + 计数。"""

    def __init__(self, label_text: str, count: int, fg_color: str, parent: QWidget):
        self.widget = QWidget(parent)
        self.widget.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, False)
        self.widget.setStyleSheet("background: transparent;")

        row = QHBoxLayout(self.widget)
        row.setContentsMargins(0, 4, 0, 4)
        row.setSpacing(8)

        dot = QFrame(self.widget)
        dot.setFixedSize(8, 8)
        dot.setStyleSheet(f"background: {fg_color}; border: none; border-radius: 4px;")
        row.addWidget(dot, 0, Qt.AlignmentFlag.AlignVCenter)

        name_label = QLabel(label_text, self.widget)
        name_label.setStyleSheet(
            f"color: {_t().text_primary}; font-size: 13px; font-weight: 500; background: transparent;"
        )
        name_label.setWordWrap(False)
        row.addWidget(name_label, 1)

        count_label = QLabel(str(count), self.widget)
        count_label.setStyleSheet(
            f"color: {fg_color}; font-size: 13px; font-weight: 600; background: transparent;"
        )
        row.addWidget(count_label, 0, Qt.AlignmentFlag.AlignVCenter)

    def remove_from_layout(self):
        self.widget.setParent(None)
        self.widget.deleteLater()


class _ItemRow:
    """可行动条目：标题（省略）+ 元信息行。"""

    def __init__(
        self,
        label_text: str,
        fg_color: str,
        click_data: tuple[str, str, str],
        parent: QWidget,
        *,
        extra_info: dict | None = None,
        on_clicked=None,
    ):
        self.widget = QWidget(parent)
        self._click_data = click_data
        self._on_clicked = on_clicked
        apply_pointer_cursor(self.widget)
        self.widget.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        self.widget.setStyleSheet("background: transparent;")

        col = QVBoxLayout(self.widget)
        col.setContentsMargins(14, 4, 0, 4)
        col.setSpacing(2)

        title = _ElideLabel(label_text, self.widget)
        title.setStyleSheet(
            f"color: {fg_color}; font-size: 12px; background: transparent; text-decoration: underline;"
        )
        col.addWidget(title)

        meta_parts: list[str] = []
        meta_color = _t().text_secondary
        if extra_info and isinstance(extra_info, dict):
            priority = extra_info.get("priority")
            if priority:
                meta_parts.append(str(priority.get("label", "")))
                meta_color = str(priority.get("color") or meta_color)
            project = str(extra_info.get("project") or "").strip()
            if project:
                short = project if len(project) <= 14 else project[:14] + "…"
                meta_parts.append(short)
            deadline = extra_info.get("deadline")
            if deadline:
                meta_parts.append(str(deadline.get("label", "")))
                meta_color = str(deadline.get("color") or meta_color)

        if meta_parts:
            meta = QLabel(" · ".join(meta_parts), self.widget)
            meta.setStyleSheet(f"color: {meta_color}; font-size: 10px; background: transparent;")
            meta.setWordWrap(False)
            col.addWidget(meta)

        self.widget.mousePressEvent = self._mouse_press_event  # type: ignore[method-assign]

    def _mouse_press_event(self, event):
        if event is not None and event.button() == Qt.MouseButton.LeftButton and self._click_data and self._on_clicked:
            self._on_clicked(self._click_data)
            event.accept()
            return
        if event is not None:
            event.ignore()

    def remove_from_layout(self):
        self.widget.setParent(None)
        self.widget.deleteLater()


class AlmQuadrantView(QWidget):
    """四象限视图：展示单个成员的工作项/缺陷/测试计划/测试用例数据。"""

    cell_clicked = pyqtSignal(int)
    item_clicked = pyqtSignal(int, str, str, str)
    back_clicked = pyqtSignal()

    def __init__(self, parent: QWidget | None = None):
        super().__init__(parent)
        self.setObjectName("AlmQuadrantView")
        self.setStyleSheet("background: transparent;")

        layout = QVBoxLayout(self)
        layout.setContentsMargins(24, 16, 24, 20)
        layout.setSpacing(12)

        top_bar = QHBoxLayout()
        top_bar.setContentsMargins(0, 0, 0, 0)
        top_bar.setSpacing(12)

        self._back_btn = _QuadrantBackButton(self)
        self._back_btn.clicked.connect(self.back_clicked.emit)
        top_bar.addWidget(self._back_btn, 0, Qt.AlignmentFlag.AlignVCenter)
        top_bar.addStretch(1)

        self._member_header = QLabel()
        self._member_header.setObjectName("AlmQuadrantMemberHeader")
        top_bar.addWidget(self._member_header, 0, Qt.AlignmentFlag.AlignVCenter)
        layout.addLayout(top_bar)

        stats_bar = QHBoxLayout()
        stats_bar.setContentsMargins(0, 0, 0, 0)
        stats_bar.setSpacing(10)

        self._stats_items: list[_StatItem] = []
        for label, icon_key, accent_key in (
            ("总工作项", "work", "status-info"),
            ("待处理", "pending", "status-warning"),
            ("高优先级", "priority", "status-danger"),
        ):
            stat = _StatItem(label, icon_key, accent_key, parent=self)
            self._stats_items.append(stat)
            stats_bar.addWidget(stat.widget, 0)
        stats_bar.addStretch(1)
        layout.addLayout(stats_bar)

        grid = QGridLayout()
        grid.setContentsMargins(0, 0, 0, 0)
        grid.setSpacing(12)
        grid.setColumnStretch(0, 1)
        grid.setColumnStretch(1, 1)
        grid.setRowStretch(0, 1)
        grid.setRowStretch(1, 1)

        self._cell_work_items = _QuadrantCell(
            "工作项", 0, "status-info", "该成员暂无工作项", self
        )
        self._cell_defects = _QuadrantCell(
            "缺陷", 1, "status-danger", "该成员暂无缺陷", self
        )
        self._cell_test_plans = _QuadrantCell(
            "测试计划", 2, "status-warning", "该成员暂无测试计划", self
        )
        self._cell_test_cases = _QuadrantCell(
            "测试用例", 3, "status-success", "该成员暂无测试用例", self
        )
        grid.addWidget(self._cell_work_items, 0, 0)
        grid.addWidget(self._cell_defects, 0, 1)
        grid.addWidget(self._cell_test_plans, 1, 0)
        grid.addWidget(self._cell_test_cases, 1, 1)
        layout.addLayout(grid, 1)

        self._cell_work_items.clicked.connect(self.cell_clicked.emit)
        self._cell_work_items.item_clicked.connect(self.item_clicked.emit)
        self._cell_defects.clicked.connect(self.cell_clicked.emit)
        self._cell_defects.item_clicked.connect(self.item_clicked.emit)
        self._cell_test_plans.clicked.connect(self.cell_clicked.emit)
        self._cell_test_plans.item_clicked.connect(self.item_clicked.emit)
        self._cell_test_cases.clicked.connect(self.cell_clicked.emit)
        self._cell_test_cases.item_clicked.connect(self.item_clicked.emit)

        self._apply_style()

    def refresh_data(self, member_name: str, rows_by_tab: dict[int, list]):
        self._member_header.setText(member_name)

        work_rows = rows_by_tab.get(0, [])
        if len(self._stats_items) >= 3:
            self._stats_items[0].set_value(len(work_rows))
            pending = sum(
                1
                for row in work_rows
                if (str(row[4] or "").strip() if len(row) > 4 else "") in ("进行中", "未开始")
            )
            self._stats_items[1].set_value(pending)
            high = sum(
                1
                for row in work_rows
                if (str(row[8] or "").strip() if len(row) > 8 else "") in _HIGH_PRIORITIES
            )
            self._stats_items[2].set_value(high)

        self._refresh_work_items(work_rows)
        self._refresh_defects(rows_by_tab.get(1, []))
        self._refresh_test_plans(rows_by_tab.get(2, []))
        self._refresh_test_cases(rows_by_tab.get(3, []))

    def _refresh_work_items(self, rows: list):
        status_colors = self._work_item_status_colors()
        priority_colors = self._work_item_priority_colors()

        grouped: dict[str, list] = defaultdict(list)
        for row in rows:
            status = str(row[4] or "").strip() if len(row) > 4 else "未分类"
            grouped[status].append(row)

        items: list[tuple[str, int, str, tuple | None, dict | None]] = []
        for status, status_rows in sorted(grouped.items(), key=lambda x: -len(x[1]))[:_MAX_SUMMARY_ROWS]:
            fg = status_colors.get(status, _t().text_muted)
            items.append((status, len(status_rows), fg, None, None))

        ranked = sorted(rows, key=work_item_action_sort_key)
        for row in ranked[:_MAX_ACTION_ITEMS]:
            task_name = str(row[2] if len(row) > 2 else "").strip()
            if not task_name:
                continue
            task_uuid = str(row[11] if len(row) > 11 else "").strip()
            task_number = str(row[12] if len(row) > 12 else "").strip()
            priority = str(row[8] if len(row) > 8 else "").strip()
            project = str(row[6] if len(row) > 6 else "").strip()
            deadline = str(row[16] if len(row) > 16 else "").strip()
            status = str(row[4] or "").strip() if len(row) > 4 else ""
            fg = status_colors.get(status, _t().accent)

            priority_info = None
            if priority:
                priority_info = {
                    "label": priority,
                    "color": priority_colors.get(priority, "#8e8e93"),
                }
            deadline_info = parse_deadline_warning(deadline) if deadline else None
            items.append(
                (
                    task_name,
                    0,
                    fg,
                    (task_uuid, task_number, task_name),
                    {
                        "priority": priority_info,
                        "project": project,
                        "deadline": deadline_info,
                    },
                )
            )

        self._cell_work_items.set_data(len(rows), items)

    def _refresh_defects(self, rows: list):
        level_colors = self._defect_level_colors()
        status_colors = self._defect_status_colors()

        level_counts: dict[str, int] = defaultdict(int)
        status_counts: dict[str, int] = defaultdict(int)
        for row in rows:
            level = str(row[24] or "").strip() if len(row) > 24 else ""
            if level:
                level_counts[level] += 1
            status = str(row[4] or "").strip() if len(row) > 4 else ""
            if status:
                status_counts[status] += 1

        items: list[tuple[str, int, str, tuple | None, dict | None]] = []
        for label, count in sorted(level_counts.items(), key=lambda x: -x[1])[:2]:
            items.append((label, count, level_colors.get(label, _t().text_muted), None, None))
        remaining = _MAX_SUMMARY_ROWS - len(items)
        for label, count in sorted(status_counts.items(), key=lambda x: -x[1])[: max(0, remaining)]:
            items.append((label, count, status_colors.get(label, _t().text_muted), None, None))

        self._cell_defects.set_data(len(rows), items)

    def _refresh_test_plans(self, rows: list):
        t = _t()
        passed = in_progress = draft = not_passed = 0
        priority_counts: dict[str, int] = defaultdict(int)

        for row in rows:
            status = str(row[4] or "").strip() if len(row) > 4 else ""
            if status in ("通过", "回归通过", "已完成", "执行完成"):
                passed += 1
            elif status in ("进行中", "执行中"):
                in_progress += 1
            elif status in ("草稿", "待提交"):
                draft += 1
            else:
                not_passed += 1
            priority = str(row[8] or "").strip() if len(row) > 8 else ""
            if priority:
                priority_counts[priority] += 1

        candidates = [
            ("已通过", passed, color("status-success")),
            ("执行中", in_progress, color("status-warning")),
            ("草稿", draft, color("status-info")),
            ("未通过", not_passed, color("status-danger")),
        ]
        items: list[tuple[str, int, str, tuple | None, dict | None]] = [
            (label, count, color, None, None) for label, count, color in candidates if count
        ]
        for label, count in sorted(priority_counts.items(), key=lambda x: -x[1]):
            if len(items) >= _MAX_SUMMARY_ROWS:
                break
            items.append((label, count, t.accent, None, None))

        self._cell_test_plans.set_data(len(rows), items[:_MAX_SUMMARY_ROWS])

    def _refresh_test_cases(self, rows: list):
        t = _t()
        passed = failed = blocked = skipped = todo = 0
        priority_counts: dict[str, int] = defaultdict(int)

        for row in rows:
            result_raw = str(row[14] if len(row) > 14 else "").strip()
            if result_raw in ("passed", "通过"):
                passed += 1
            elif result_raw in ("failed", "失败"):
                failed += 1
            elif result_raw == "blocked":
                blocked += 1
            elif result_raw == "skipped":
                skipped += 1
            else:
                todo += 1
            priority = str(row[8] if len(row) > 8 else "").strip()
            if priority:
                priority_counts[priority] += 1

        candidates = [
            ("通过", passed, color("status-success")),
            ("失败", failed, color("status-danger")),
            ("阻塞", blocked, color("status-warning")),
            ("跳过", skipped, color("status-muted")),
            ("待办", todo, t.accent),
        ]
        items: list[tuple[str, int, str, tuple | None, dict | None]] = [
            (label, count, color, None, None) for label, count, color in candidates if count
        ][:_MAX_SUMMARY_ROWS]
        for label, count in sorted(priority_counts.items(), key=lambda x: -x[1]):
            if len(items) >= _MAX_SUMMARY_ROWS:
                break
            items.append((label, count, color("status-warning"), None, None))

        self._cell_test_cases.set_data(len(rows), items[:_MAX_SUMMARY_ROWS])

    def apply_theme(self):
        self._apply_style()
        self._cell_work_items.apply_theme()
        self._cell_defects.apply_theme()
        self._cell_test_plans.apply_theme()
        self._cell_test_cases.apply_theme()

    def _apply_style(self):
        t = _t()
        self._member_header.setStyleSheet(
            f"""
            color: {t.text_primary};
            font-size: 17px;
            font-weight: 600;
            letter-spacing: -0.2px;
            background: transparent;
            """
        )
        self._back_btn.apply_theme()
        for stat in self._stats_items:
            stat.apply_theme()

    @staticmethod
    def _work_item_status_colors() -> dict[str, str]:
        return {
            "已完成": color("status-success"),
            "进行中": color("status-warning"),
            "未开始": color("status-info"),
            "新建": color("status-info"),
            "测试提交": color("status-info"),
            "回归通过": color("status-success"),
            "关闭": color("status-success"),
            "待回归": color("status-warning"),
            "修复中": color("status-warning"),
            "待修复": color("status-warning"),
            "已修复": color("status-success"),
            "重新打开": color("status-warning"),
        }

    @staticmethod
    def _defect_level_colors() -> dict[str, str]:
        return {"严重": color("status-danger"), "一般": color("status-warning"), "轻微": color("status-success")}

    @staticmethod
    def _work_item_priority_colors() -> dict[str, str]:
        return {
            "P0": color("status-danger"),
            "P1": color("status-warning"),
            "P2": color("status-warning"),
            "P3": color("status-info"),
            "紧急": color("status-danger"),
            "高": color("status-warning"),
            "中": color("status-warning"),
            "低": color("status-info"),
        }

    @staticmethod
    def _parse_deadline_warning(deadline_raw: str) -> dict | None:
        return parse_deadline_warning(deadline_raw)

    @staticmethod
    def _defect_status_colors() -> dict[str, str]:
        return {
            "待修复": color("status-warning"),
            "修复中": color("status-warning"),
            "已修复": color("status-success"),
            "已关闭": color("status-success"),
            "重新打开": color("status-danger"),
            "待分析": color("status-info"),
            "待回归": color("status-warning"),
            "测试提交": color("status-info"),
        }
