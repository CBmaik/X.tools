from __future__ import annotations

import html as html_module
import re
from typing import Any

from PyQt6.QtCore import Qt
from PyQt6.QtWidgets import (
    QApplication,
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QSizePolicy,
    QSplitter,
    QStackedWidget,
    QTextEdit,
    QVBoxLayout,
    QWidget,
)

from components.alm.ui.cursor_helper import apply_pointer_cursor
from components.alm.ui.member_avatar import MemberNameWidget
from components.custom_scroll_area import CustomScrollArea
from components.dialogs.base_dialog import ModalDialog
from components.scrollbar_helper import install_custom_scrollbars
from components.alm.http.alm_list_styles import ALM_MEMBER_AVATAR_SIZE, member_name_stylesheet
from components.alm.http.alm_surface_styles import alm_work_item_detail_popup_style
from components.alm.http.alm_table_helpers import format_alm_timestamp
from components.alm.theme_bridge import global_theme_manager
from components.alm.theme_bridge.component_styles import dialog_stylesheet


_MEMBER_FIELD_LABELS = frozenset({"负责人", "创建者"})
_META_MEMBER_AVATAR_SIZE = 20
_WATCHER_AVATAR_SIZE = 22


def _text(value: Any, *, empty: str = "未设置") -> str:
    if value is None:
        return empty
    if isinstance(value, bool):
        return "是" if value else "否"
    if isinstance(value, dict):
        for key in ("value", "name", "label"):
            token = str(value.get(key, "")).strip()
            if token and token.lower() not in {"none", "null"}:
                return token
        return empty
    token = str(value).strip()
    if not token or token.lower() in {"none", "null"}:
        return empty
    return token


def _is_member_field(label: str) -> bool:
    return str(label or "").strip() in _MEMBER_FIELD_LABELS


def _member_value_widget(
    raw: str,
    *,
    avatar_size: int = ALM_MEMBER_AVATAR_SIZE,
    empty: str = "未设置",
    empty_object_name: str = "AlmWorkItemDetailFieldValue",
    parent: QWidget | None = None,
) -> QWidget:
    token = str(raw or "").strip()
    if not token or token == empty:
        label = QLabel(empty, parent)
        label.setObjectName(empty_object_name)
        label.setWordWrap(True)
        label.setAlignment(
            Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter
        )
        return label
    return MemberNameWidget(
        token,
        avatar_size=avatar_size,
        text_style=member_name_stylesheet(),
        parent=parent,
    )


def _plain_description(value: str) -> str:
    token = str(value or "").strip()
    if not token:
        return ""
    if "<" not in token:
        return token
    text = re.sub(r"<[^>]+>", "", token)
    return html_module.unescape(text).strip()


def _option_field(task: dict[str, Any], field_key: str) -> str:
    raw = task.get(field_key)
    return _text(raw)


def work_item_detail_tab_counts(task: dict[str, Any]) -> dict[str, int]:
    return {
        "sub_tasks": int(task.get("subTaskCount") or 0),
        "related_cases": int(task.get("relatedCasesCount") or 0),
        "related_plans": int(task.get("relatedTestcasePlansCount") or 0),
        "related_tasks": int(task.get("relatedTasksCount") or 0),
        "files": int(task.get("attachmentCount") or 0),
    }


def work_item_detail_attribute_rows(task: dict[str, Any]) -> list[tuple[str, str]]:
    status = task.get("status")
    assign = task.get("assign")
    sprint = task.get("sprint")
    return [
        ("测试类型", _option_field(task, "_BKiEajbQ")),
        ("此版本是否下发生产", _option_field(task, "_KBs6jeW8")),
        ("优先级", _text(task.get("priority"))),
        ("截止日期", format_alm_timestamp(_text(task.get("deadline"), empty="")) or "未设置"),
        ("状态", _text(status)),
        ("负责人", _text(assign)),
        ("项目阶段", _option_field(task, "_P6a7Y1gj")),
        ("所属迭代", _text(sprint)),
        ("RDM项目编号", _text(task.get("_LLQqmDX7"))),
        ("测试反馈", _text(task.get("_2zqeWAgS"))),
        ("已完成项出现时间", _text(task.get("_3o75KFma"))),
    ]


def work_item_detail_basic_rows(task: dict[str, Any]) -> list[tuple[str, str]]:
    return [
        ("所属项目", _text(task.get("project"))),
        ("工作项类型", _text(task.get("issueType"))),
        ("创建者", _text(task.get("owner"))),
        ("创建时间", format_alm_timestamp(_text(task.get("createTime"), empty="")) or "未设置"),
        ("更新时间", format_alm_timestamp(_text(task.get("serverUpdateStamp"), empty="")) or "未设置"),
    ]


class AlmWorkItemDetailPopup(ModalDialog):
    """ALM 工作项详情（对齐 Web 端 Task 详情布局）。"""

    _FIELD_LABEL_WIDTH = 116
    _FIELD_PAIR_GAP = 28
    _HOST_MARGIN = 28
    _PREFERRED_WIDTH = 1180
    _PREFERRED_HEIGHT = 760
    _ABSOLUTE_MIN_WIDTH = 900
    _ABSOLUTE_MIN_HEIGHT = 560
    _HOST_SIZE_RATIO = 0.9

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("AlmWorkItemDetailPopup")
        self.setWindowFlag(Qt.WindowType.FramelessWindowHint)
        self.close_on_overlay_click = True
        self._host_widget: QWidget | None = None
        self._loading_label: QLabel | None = None
        self._error_label: QLabel | None = None
        self._content_stack: QStackedWidget | None = None
        self._detail_body: QWidget | None = None
        self._tab_buttons: list[QPushButton] = []
        self._tab_stack: QStackedWidget | None = None
        self._description_edit: QTextEdit | None = None
        self._attr_grid: QGridLayout | None = None
        self._basic_grid: QGridLayout | None = None
        self._watchers_layout: QVBoxLayout | None = None
        self._title_label: QLabel | None = None
        self._number_label: QLabel | None = None
        self._meta_layout: QHBoxLayout | None = None
        self._meta_host: QWidget | None = None
        self._build_ui()
        global_theme_manager.theme_changed.connect(self._apply_popup_theme)
        self.apply_theme()

    def apply_theme(self) -> None:
        self.setStyleSheet(
            dialog_stylesheet()
            + alm_work_item_detail_popup_style()
        )

    def _apply_popup_theme(self, _theme: str = "") -> None:
        self.apply_theme()

    def set_loading(self, *, task_number: str = "", task_name: str = "") -> None:
        self._set_header_preview(task_number, task_name)
        if self._meta_layout is not None:
            while self._meta_layout.count():
                item = self._meta_layout.takeAt(0)
                widget = item.widget()
                if widget is not None:
                    widget.deleteLater()
        if self._meta_host is not None:
            self._meta_host.setMinimumHeight(0)
            self._meta_host.hide()
        if self._content_stack is not None:
            self._content_stack.setCurrentIndex(0)
        if self._loading_label is not None:
            self._loading_label.setText("正在加载工作项详情…")
        if self._error_label is not None:
            self._error_label.clear()

    def apply_detail(self, task: dict[str, Any] | None, *, error_text: str = "") -> None:
        if error_text:
            if self._content_stack is not None:
                self._content_stack.setCurrentIndex(0)
            if self._error_label is not None:
                self._error_label.setText(error_text)
            if self._loading_label is not None:
                self._loading_label.clear()
            return
        if not isinstance(task, dict):
            self.apply_detail(None, error_text="未获取到工作项详情")
            return

        if self._content_stack is not None:
            self._content_stack.setCurrentIndex(1)
        if self._loading_label is not None:
            self._loading_label.clear()
        if self._error_label is not None:
            self._error_label.clear()

        number = _text(task.get("number"), empty="")
        name = _text(task.get("name"), empty="工作项")
        self._set_header_preview(number, name)
        if self._meta_host is not None:
            self._meta_host.show()
        self._fill_meta_chips(task)
        self._sync_meta_area_height()
        self._fill_tabs(task)
        self._fill_detail_tab(task)
        self._fill_watchers(task)

    def _build_ui(self) -> None:
        host = QWidget(self)
        host.setObjectName("AlmWorkItemDetailHost")
        layout = QVBoxLayout(host)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)

        header = QWidget(host)
        header.setObjectName("AlmWorkItemDetailHeader")
        header.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Minimum)
        header_layout = QVBoxLayout(header)
        header_layout.setContentsMargins(18, 14, 18, 12)
        header_layout.setSpacing(10)

        title_row = QHBoxLayout()
        self._number_label = QLabel("#—", header)
        self._number_label.setObjectName("AlmWorkItemDetailNumber")
        self._title_label = QLabel("", header)
        self._title_label.setObjectName("AlmWorkItemDetailTitle")
        self._title_label.setWordWrap(True)
        self._title_label.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Preferred)
        title_row.addWidget(self._number_label, 0, Qt.AlignmentFlag.AlignTop)
        title_row.addWidget(self._title_label, 1)
        close_btn = QPushButton("关闭", header)
        close_btn.setObjectName("AlmWorkItemDetailCloseButton")
        apply_pointer_cursor(close_btn)
        close_btn.clicked.connect(self.reject)
        title_row.addWidget(close_btn, 0, Qt.AlignmentFlag.AlignTop)
        header_layout.addLayout(title_row)

        self._meta_host = QWidget(header)
        self._meta_host.setObjectName("AlmWorkItemDetailMetaHost")
        self._meta_host.setSizePolicy(
            QSizePolicy.Policy.Expanding,
            QSizePolicy.Policy.Minimum,
        )
        self._meta_layout = QHBoxLayout(self._meta_host)
        self._meta_layout.setContentsMargins(0, 0, 0, 0)
        self._meta_layout.setSpacing(8)
        header_layout.addWidget(self._meta_host)

        layout.addWidget(header)

        tab_bar = QWidget(host)
        tab_bar.setObjectName("AlmWorkItemDetailTabBar")
        tab_layout = QHBoxLayout(tab_bar)
        tab_layout.setContentsMargins(16, 0, 16, 0)
        tab_layout.setSpacing(2)
        self._tab_stack = QStackedWidget(host)
        tab_specs = (
            ("详情", "detail"),
            ("子工作项", "sub_tasks"),
            ("周期与进度", "cycle"),
            ("测试情况", "tests"),
            ("工时", "hours"),
            ("关联内容", "related"),
            ("文件", "files"),
        )
        for index, (label, key) in enumerate(tab_specs):
            btn = QPushButton(label, tab_bar)
            btn.setObjectName("AlmWorkItemDetailTabBtn")
            btn.setCheckable(True)
            btn.setChecked(index == 0)
            apply_pointer_cursor(btn)
            btn.clicked.connect(lambda _checked=False, i=index: self._switch_tab(i))
            self._tab_buttons.append(btn)
            tab_layout.addWidget(btn)
            page = QWidget()
            page_layout = QVBoxLayout(page)
            page_layout.setContentsMargins(0, 0, 0, 0)
            if key == "detail":
                self._detail_body = self._build_detail_page(page)
                page_layout.addWidget(self._detail_body, 1)
            else:
                placeholder = QLabel("该页签内容暂未接入", page)
                placeholder.setObjectName("AlmWorkItemDetailPlaceholder")
                placeholder.setAlignment(Qt.AlignmentFlag.AlignCenter)
                page_layout.addWidget(placeholder, 1)
            self._tab_stack.addWidget(page)
        tab_layout.addStretch(1)
        layout.addWidget(tab_bar)

        splitter = QSplitter(Qt.Orientation.Horizontal, host)
        splitter.addWidget(self._tab_stack)
        side = QWidget(splitter)
        side.setObjectName("AlmWorkItemDetailSidePanel")
        side.setMinimumWidth(220)
        side.setMaximumWidth(300)
        side_layout = QVBoxLayout(side)
        side_layout.setContentsMargins(16, 14, 16, 14)
        side_layout.setSpacing(10)
        side_title = QLabel("关注者", side)
        side_title.setObjectName("AlmWorkItemDetailSideTitle")
        side_layout.addWidget(side_title)
        watchers_scroll = CustomScrollArea(side)
        watchers_scroll.setFrameShape(QFrame.Shape.NoFrame)
        watchers_scroll.setWidgetResizable(True)
        watchers_host = QWidget(watchers_scroll)
        self._watchers_layout = QVBoxLayout(watchers_host)
        self._watchers_layout.setContentsMargins(0, 0, 0, 0)
        self._watchers_layout.setSpacing(6)
        self._watchers_layout.addStretch(1)
        watchers_scroll.setWidget(watchers_host)
        side_layout.addWidget(watchers_scroll, 1)
        splitter.addWidget(side)
        splitter.setStretchFactor(0, 1)
        splitter.setStretchFactor(1, 0)
        splitter.setSizes([860, 240])

        self._content_stack = QStackedWidget(host)
        status_page = QWidget(host)
        status_layout = QVBoxLayout(status_page)
        status_layout.setContentsMargins(24, 24, 24, 24)
        self._loading_label = QLabel("", status_page)
        self._loading_label.setObjectName("AlmWorkItemDetailLoading")
        self._loading_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self._error_label = QLabel("", status_page)
        self._error_label.setObjectName("AlmWorkItemDetailError")
        self._error_label.setWordWrap(True)
        self._error_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        status_layout.addStretch(1)
        status_layout.addWidget(self._loading_label)
        status_layout.addWidget(self._error_label)
        status_layout.addStretch(1)
        self._content_stack.addWidget(status_page)
        content_wrap = QWidget(host)
        content_layout = QVBoxLayout(content_wrap)
        content_layout.setContentsMargins(0, 0, 0, 0)
        content_layout.addWidget(splitter, 1)
        self._content_stack.addWidget(content_wrap)
        layout.addWidget(self._content_stack, 1)

        self._host_widget = host
        root = QVBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)
        root.addWidget(host)

    def present(self) -> None:
        self._fit_to_host_window()
        self.show()
        self.raise_()
        self.activateWindow()

    def center_in_parent(self) -> None:
        self._fit_to_host_window()

    def _resolve_host_window(self) -> QWidget | None:
        parent = self.parentWidget()
        if parent is not None:
            return parent.window()
        active = QApplication.activeWindow()
        if active is not None and active.isWindow():
            return active
        return None

    def _fit_to_host_window(self) -> None:
        host = self._resolve_host_window()
        margin = self._HOST_MARGIN
        if host is None:
            self.setMinimumSize(self._ABSOLUTE_MIN_WIDTH, self._ABSOLUTE_MIN_HEIGHT)
            self.resize(
                min(self._PREFERRED_WIDTH, 1200),
                min(self._PREFERRED_HEIGHT, 760),
            )
            self.center_on_screen()
            return
        host_geo = host.frameGeometry()
        max_w = max(640, host_geo.width() - margin * 2)
        max_h = max(480, host_geo.height() - margin * 2)
        self.setMaximumSize(max_w, max_h)
        min_w = min(self._ABSOLUTE_MIN_WIDTH, max_w)
        min_h = min(self._ABSOLUTE_MIN_HEIGHT, max_h)
        self.setMinimumSize(min_w, min_h)
        target_w = min(self._PREFERRED_WIDTH, int(max_w * self._HOST_SIZE_RATIO))
        target_h = min(self._PREFERRED_HEIGHT, int(max_h * self._HOST_SIZE_RATIO))
        self.resize(max(min_w, target_w), max(min_h, target_h))
        cx = host_geo.x() + (host_geo.width() - self.width()) // 2
        cy = host_geo.y() + (host_geo.height() - self.height()) // 2
        cx = max(host_geo.x() + margin, min(cx, host_geo.x() + host_geo.width() - self.width() - margin))
        cy = max(host_geo.y() + margin, min(cy, host_geo.y() + host_geo.height() - self.height() - margin))
        self.move(cx, cy)

    def _build_detail_page(self, parent: QWidget) -> QWidget:
        scroll = CustomScrollArea(parent)
        scroll.setObjectName("AlmWorkItemDetailScroll")
        scroll.setFrameShape(QFrame.Shape.NoFrame)
        scroll.setWidgetResizable(True)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        body = QWidget(scroll)
        body.setObjectName("AlmWorkItemDetailScrollBody")
        layout = QVBoxLayout(body)
        layout.setContentsMargins(18, 14, 18, 18)
        layout.setSpacing(12)

        desc_card, desc_layout = self._section_card(body)
        desc_layout.addWidget(self._section_title("描述", desc_card))
        self._description_edit = QTextEdit(desc_card)
        self._description_edit.setObjectName("AlmWorkItemDetailDescription")
        self._description_edit.setReadOnly(True)
        self._description_edit.setMinimumHeight(64)
        self._description_edit.setMaximumHeight(140)
        install_custom_scrollbars(self._description_edit)
        desc_layout.addWidget(self._description_edit)
        layout.addWidget(desc_card)

        attr_card, attr_layout = self._section_card(body)
        attr_layout.addWidget(self._section_title("属性", attr_card))
        attr_host = QWidget(attr_card)
        self._attr_grid = QGridLayout(attr_host)
        self._attr_grid.setContentsMargins(0, 0, 0, 0)
        self._configure_field_grid(self._attr_grid)
        attr_layout.addWidget(attr_host)
        layout.addWidget(attr_card)

        basic_card, basic_layout = self._section_card(body)
        basic_layout.addWidget(self._section_title("基础信息", basic_card))
        basic_host = QWidget(basic_card)
        self._basic_grid = QGridLayout(basic_host)
        self._basic_grid.setContentsMargins(0, 0, 0, 0)
        self._configure_field_grid(self._basic_grid)
        basic_layout.addWidget(basic_host)
        layout.addWidget(basic_card)

        layout.addStretch(1)
        scroll.setWidget(body)
        return scroll

    def _section_card(self, parent: QWidget) -> tuple[QFrame, QVBoxLayout]:
        card = QFrame(parent)
        card.setObjectName("AlmWorkItemDetailSectionCard")
        layout = QVBoxLayout(card)
        layout.setContentsMargins(14, 12, 14, 12)
        layout.setSpacing(8)
        return card, layout

    @staticmethod
    def _section_title(text: str, parent: QWidget) -> QLabel:
        label = QLabel(text, parent)
        label.setObjectName("AlmWorkItemDetailSectionTitle")
        return label

    @classmethod
    def _configure_field_grid(cls, grid: QGridLayout) -> None:
        grid.setHorizontalSpacing(cls._FIELD_PAIR_GAP)
        grid.setVerticalSpacing(2)
        for column in (0, 2):
            grid.setColumnMinimumWidth(column, cls._FIELD_LABEL_WIDTH)
            grid.setColumnStretch(column, 0)
        for column in (1, 3):
            grid.setColumnStretch(column, 1)

    def _switch_tab(self, index: int) -> None:
        if self._tab_stack is None:
            return
        self._tab_stack.setCurrentIndex(index)
        for tab_index, btn in enumerate(self._tab_buttons):
            btn.setChecked(tab_index == index)

    def _set_header_preview(self, number: str, name: str) -> None:
        if self._number_label is not None:
            token = str(number or "").strip()
            self._number_label.setText(f"#{token}" if token else "#—")
        if self._title_label is not None:
            self._title_label.setText(str(name or "").strip())

    def _fill_meta_chips(self, task: dict[str, Any]) -> None:
        if self._meta_layout is None:
            return
        while self._meta_layout.count():
            item = self._meta_layout.takeAt(0)
            widget = item.widget()
            if widget is not None:
                widget.deleteLater()
        chips = [
            ("负责人", _text(task.get("assign"))),
            ("此版本是否下发生产", _option_field(task, "_KBs6jeW8")),
            ("当前状态", _text(task.get("status"))),
            ("优先级", _text(task.get("priority"))),
            ("所属迭代", _text(task.get("sprint"))),
        ]
        for label, value in chips:
            self._meta_layout.addWidget(self._meta_chip(label, value))
        self._meta_layout.addStretch(1)

    def _sync_meta_area_height(self) -> None:
        if self._meta_host is None:
            return
        self._meta_host.adjustSize()
        height = max(34, self._meta_host.sizeHint().height())
        self._meta_host.setMinimumHeight(height)

    def _meta_chip(self, label: str, value: str) -> QFrame:
        frame = QFrame()
        frame.setObjectName("AlmWorkItemDetailMetaChip")
        layout = QHBoxLayout(frame)
        layout.setContentsMargins(10, 7, 12, 7)
        layout.setSpacing(6)
        title = QLabel(f"{label}", frame)
        title.setObjectName("AlmWorkItemDetailMetaLabel")
        layout.addWidget(title, 0, Qt.AlignmentFlag.AlignVCenter)
        if _is_member_field(label):
            layout.addWidget(
                _member_value_widget(
                    value,
                    avatar_size=_META_MEMBER_AVATAR_SIZE,
                    empty_object_name="AlmWorkItemDetailMetaValue",
                    parent=frame,
                ),
                1,
                Qt.AlignmentFlag.AlignVCenter,
            )
        else:
            text = QLabel(value, frame)
            text.setObjectName("AlmWorkItemDetailMetaValue")
            text.setWordWrap(False)
            layout.addWidget(text, 1, Qt.AlignmentFlag.AlignVCenter)
        return frame

    def _fill_tabs(self, task: dict[str, Any]) -> None:
        counts = work_item_detail_tab_counts(task)
        labels = [
            "详情",
            f"子工作项 {counts['sub_tasks']}",
            "周期与进度",
            f"测试情况 {counts['related_cases']}",
            "工时",
            f"关联内容 {counts['related_tasks']}",
            f"文件 {counts['files']}",
        ]
        for btn, label in zip(self._tab_buttons, labels):
            btn.setText(label)

    def _fill_detail_tab(self, task: dict[str, Any]) -> None:
        desc = _plain_description(
            str(task.get("descriptionText") or task.get("description") or "")
        )
        if self._description_edit is not None:
            self._description_edit.setPlainText(desc or "暂无描述")
        self._fill_field_grid(self._attr_grid, work_item_detail_attribute_rows(task))
        self._fill_field_grid(self._basic_grid, work_item_detail_basic_rows(task))

    def _fill_field_grid(
        self,
        grid: QGridLayout | None,
        rows: list[tuple[str, str]],
    ) -> None:
        if grid is None:
            return
        while grid.count():
            item = grid.takeAt(0)
            widget = item.widget()
            if widget is not None:
                widget.deleteLater()

        if not rows:
            return

        split_at = (len(rows) + 1) // 2
        left_rows = rows[:split_at]
        right_rows = rows[split_at:]

        max_rows = max(len(left_rows), len(right_rows))
        for row_index in range(max_rows):
            if row_index < len(left_rows):
                self._add_field_pair(grid, left_rows[row_index], row_index, base_col=0)
            if row_index < len(right_rows):
                self._add_field_pair(grid, right_rows[row_index], row_index, base_col=2)

    def _add_field_pair(
        self,
        grid: QGridLayout,
        pair: tuple[str, str],
        row_index: int,
        *,
        base_col: int,
    ) -> None:
        label, value = pair
        row_frame = QFrame()
        row_frame.setObjectName("AlmWorkItemDetailFieldRow")
        if row_index % 2 == 1:
            row_frame.setProperty("altRow", True)
            row_frame.style().unpolish(row_frame)
            row_frame.style().polish(row_frame)

        row_layout = QHBoxLayout(row_frame)
        row_layout.setContentsMargins(4, 0, 8, 0)
        row_layout.setSpacing(8)

        label_widget = QLabel(label)
        label_widget.setObjectName("AlmWorkItemDetailFieldLabel")
        label_widget.setFixedWidth(self._FIELD_LABEL_WIDTH)
        label_widget.setAlignment(
            Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter
        )

        if _is_member_field(label):
            value_widget = _member_value_widget(value, parent=row_frame)
        else:
            value_widget = QLabel(value, row_frame)
            value_widget.setObjectName("AlmWorkItemDetailFieldValue")
            value_widget.setWordWrap(True)
            value_widget.setSizePolicy(
                QSizePolicy.Policy.Expanding,
                QSizePolicy.Policy.Preferred,
            )
            value_widget.setAlignment(
                Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter
            )

        row_layout.addWidget(label_widget, 0)
        row_layout.addWidget(value_widget, 1)
        grid.addWidget(row_frame, row_index, base_col, 1, 2)

    def _fill_watchers(self, task: dict[str, Any]) -> None:
        if self._watchers_layout is None:
            return
        while self._watchers_layout.count():
            item = self._watchers_layout.takeAt(0)
            widget = item.widget()
            if widget is not None:
                widget.deleteLater()
        watchers = task.get("watchers")
        parent = self._watchers_layout.parentWidget()
        if not isinstance(watchers, list) or not watchers:
            empty = QLabel("暂无关注者", parent)
            empty.setObjectName("AlmWorkItemDetailWatcherName")
            self._watchers_layout.addWidget(empty)
        else:
            for watcher in watchers:
                if not isinstance(watcher, dict):
                    continue
                name = _text(watcher)
                if name == "未设置":
                    continue
                chip = QFrame(parent)
                chip.setObjectName("AlmWorkItemDetailWatcherChip")
                chip_layout = QHBoxLayout(chip)
                chip_layout.setContentsMargins(6, 4, 8, 4)
                chip_layout.setSpacing(0)
                chip_layout.addWidget(
                    _member_value_widget(
                        name,
                        avatar_size=_WATCHER_AVATAR_SIZE,
                        empty_object_name="AlmWorkItemDetailWatcherName",
                        parent=chip,
                    )
                )
                self._watchers_layout.addWidget(chip)
        self._watchers_layout.addStretch(1)
