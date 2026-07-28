from __future__ import annotations

import html as html_module
import re
from typing import Any, Callable

from PyQt6.QtCore import Qt, QTimer
from PyQt6.QtGui import QColor
from PyQt6.QtWidgets import (
    QApplication,
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QPushButton,
    QSizePolicy,
    QTableWidget,
    QTableWidgetItem,
    QTextEdit,
    QVBoxLayout,
    QWidget,
)

from components.alm.ui.cursor_helper import apply_pointer_cursor
from components.custom_scroll_area import CustomScrollArea
from components.dialogs.base_dialog import ModalDialog
from components.scrollbar_helper import install_custom_scrollbars
from components.alm.http.alm_surface_styles import alm_test_plan_case_detail_popup_style
from components.alm.http.alm_table_helpers import (
    format_alm_timestamp,
    format_test_plan_case_result_label,
    resolve_test_plan_case_result_colors,
)
from components.alm.theme_bridge import global_theme_manager
from components.alm.theme_bridge.component_styles import dialog_stylesheet


def _normalized_text(value: Any) -> str:
    token = str(value or "").strip()
    if not token or token.lower() in {"none", "null"}:
        return ""
    return token


def _display_time(value: str) -> str:
    token = _normalized_text(value)
    if not token:
        return ""
    formatted = format_alm_timestamp(token)
    if not formatted or formatted == "-":
        return ""
    return formatted


def _plain_text_from_html(value: str) -> str:
    token = str(value or "").strip()
    if not token or token.lower() in {"none", "null"}:
        return ""
    if "<" not in token:
        return token
    text = re.sub(r"<[^>]+>", "", token)
    return _normalized_text(html_module.unescape(text))


_CONTENT_EDIT_MIN_HEIGHT = 38
_CONTENT_EDIT_MAX_HEIGHT = 140
_CONTENT_EDIT_VERTICAL_PADDING = 20
_STEPS_HEADER_HEIGHT = 32
_STEPS_ROW_MIN_HEIGHT = 34


def _adjust_content_edit_height(
    edit: QTextEdit,
    *,
    min_height: int = _CONTENT_EDIT_MIN_HEIGHT,
    max_height: int = _CONTENT_EDIT_MAX_HEIGHT,
) -> None:
    edit.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
    edit.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
    viewport_width = edit.viewport().width()
    if viewport_width <= 0:
        viewport_width = max(edit.width() - 24, 240)
    doc = edit.document()
    doc.setTextWidth(viewport_width)
    layout = doc.documentLayout()
    doc_height = layout.documentSize().height() if layout is not None else doc.size().height()
    natural_height = int(doc_height + _CONTENT_EDIT_VERTICAL_PADDING + 4)
    if natural_height > max_height:
        edit.setFixedHeight(max_height)
        edit.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAsNeeded)
        from components.scrollbar_helper import install_custom_scrollbars

        install_custom_scrollbars(edit)
        return
    edit.setFixedHeight(max(min_height, natural_height))


def _set_content_edit(edit: QTextEdit, text: str) -> None:
    token = _normalized_text(text)
    edit.setProperty("empty", False)
    edit.setPlainText(token)
    edit.style().unpolish(edit)
    edit.style().polish(edit)
    _adjust_content_edit_height(edit)


class AlmTestPlanCaseDetailPopup(ModalDialog):
    """测试计划用例执行详情弹窗。"""

    _HOST_MARGIN = 32
    _PREFERRED_WIDTH = 1160
    _PREFERRED_HEIGHT = 720
    _ABSOLUTE_MIN_WIDTH = 880
    _ABSOLUTE_MIN_HEIGHT = 560
    _HOST_SIZE_RATIO = 0.9

    def __init__(
        self,
        parent: QWidget | None = None,
        *,
        plan_name: str = "",
        on_prev: Callable[[], None] | None = None,
        on_next: Callable[[], None] | None = None,
    ) -> None:
        super().__init__(parent)
        self.setObjectName("AlmTestPlanCaseDetailPopup")
        self.setWindowFlag(Qt.WindowType.FramelessWindowHint)
        self.close_on_overlay_click = True
        self._on_prev = on_prev
        self._on_next = on_next
        self._loading = False
        self._nav_can_prev = False
        self._nav_can_next = False
        self._cached_detail: dict[str, Any] | None = None
        self._side_value_labels: dict[str, QLabel | QTextEdit] = {}
        global_theme_manager.theme_changed.connect(self._apply_popup_theme)

        root = QVBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)

        toolbar = QWidget(self)
        toolbar.setObjectName("AlmTestPlanCaseDetailToolbar")
        toolbar.setFixedHeight(40)
        toolbar_layout = QHBoxLayout(toolbar)
        toolbar_layout.setContentsMargins(12, 0, 12, 0)
        toolbar_layout.setSpacing(8)

        self._plan_hint = QLabel(toolbar)
        self._plan_hint.setObjectName("AlmTestPlanCaseDetailPlanHint")
        self._plan_hint.setText(
            f"所在测试计划：{plan_name.strip()}" if plan_name.strip() else ""
        )
        toolbar_layout.addWidget(self._plan_hint, 1)

        nav_wrap = QHBoxLayout()
        nav_wrap.setSpacing(6)
        self._prev_btn = QPushButton("上一条用例", toolbar)
        self._prev_btn.setObjectName("AlmTestPlanCaseDetailNavButton")
        self._next_btn = QPushButton("下一条用例", toolbar)
        self._next_btn.setObjectName("AlmTestPlanCaseDetailNavButton")
        self._index_label = QLabel("", toolbar)
        self._index_label.setObjectName("AlmTestPlanCaseDetailNavIndex")
        self._index_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        apply_pointer_cursor(self._prev_btn)
        apply_pointer_cursor(self._next_btn)
        self._prev_btn.clicked.connect(self._invoke_prev)
        self._next_btn.clicked.connect(self._invoke_next)
        nav_wrap.addWidget(self._prev_btn)
        nav_wrap.addWidget(self._index_label)
        nav_wrap.addWidget(self._next_btn)
        toolbar_layout.addLayout(nav_wrap)

        close_btn = QPushButton("关闭", toolbar)
        close_btn.setObjectName("AlmTestPlanCaseDetailCloseButton")
        apply_pointer_cursor(close_btn)
        close_btn.clicked.connect(self.reject)
        toolbar_layout.addWidget(close_btn)
        root.addWidget(toolbar)

        body = QHBoxLayout()
        body.setContentsMargins(0, 0, 0, 0)
        body.setSpacing(0)

        scroll = CustomScrollArea(self)
        scroll.setObjectName("AlmTestPlanCaseDetailScroll")
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.Shape.NoFrame)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)

        left = QWidget(scroll)
        left.setObjectName("AlmTestPlanCaseDetailScrollBody")
        left_layout = QVBoxLayout(left)
        left_layout.setContentsMargins(18, 16, 18, 18)
        left_layout.setSpacing(14)

        title_row = QHBoxLayout()
        title_row.setSpacing(10)
        title_row.setAlignment(Qt.AlignmentFlag.AlignTop)
        self._case_id_label = QLabel(left)
        self._case_id_label.setObjectName("AlmTestPlanCaseDetailCaseIdBadge")
        self._case_id_label.setAlignment(Qt.AlignmentFlag.AlignTop)
        self._case_title_label = QLabel(left)
        self._case_title_label.setObjectName("AlmTestPlanCaseDetailCaseTitle")
        self._case_title_label.setWordWrap(True)
        self._case_title_label.setSizePolicy(
            QSizePolicy.Policy.Expanding,
            QSizePolicy.Policy.Preferred,
        )
        title_row.addWidget(self._case_id_label, 0, Qt.AlignmentFlag.AlignTop)
        title_row.addWidget(self._case_title_label, 1)
        left_layout.addLayout(title_row)

        meta_card = QFrame(left)
        meta_card.setObjectName("AlmTestPlanCaseDetailMetaCard")
        meta_outer = QVBoxLayout(meta_card)
        meta_outer.setContentsMargins(14, 12, 14, 12)
        meta_outer.setSpacing(0)
        meta = QGridLayout()
        meta.setHorizontalSpacing(20)
        meta.setVerticalSpacing(10)
        meta.setColumnStretch(1, 1)
        meta.setColumnStretch(3, 1)
        self._meta_values: dict[str, QLabel] = {}
        entries = (
            ("优先级", "priority"),
            ("用例类型", "type"),
            ("适用产品", "product"),
            ("用例设计依据", "design"),
            ("更新时间", "updated"),
            ("创建时间", "created"),
        )
        for index, (label_text, key) in enumerate(entries):
            row = index // 2
            col_base = (index % 2) * 2
            label = QLabel(f"{label_text}", meta_card)
            label.setObjectName("AlmTestPlanCaseDetailMetaLabel")
            value = QLabel("", meta_card)
            value.setObjectName("AlmTestPlanCaseDetailMetaValue")
            value.setWordWrap(True)
            meta.addWidget(label, row, col_base, Qt.AlignmentFlag.AlignTop)
            meta.addWidget(value, row, col_base + 1)
            self._meta_values[key] = value
        module_label = QLabel("所属模块", meta_card)
        module_label.setObjectName("AlmTestPlanCaseDetailMetaLabel")
        module_value = QLabel("", meta_card)
        module_value.setObjectName("AlmTestPlanCaseDetailMetaValue")
        module_value.setWordWrap(True)
        module_row = len(entries) // 2 + (1 if len(entries) % 2 else 0)
        meta.addWidget(module_label, module_row, 0, Qt.AlignmentFlag.AlignTop)
        meta.addWidget(module_value, module_row, 1, 1, 3)
        self._meta_values["module"] = module_value
        meta_outer.addLayout(meta)
        left_layout.addWidget(meta_card)

        left_layout.addWidget(self._section_title("前置条件", left))
        cond_box, self._condition_view = self._content_box(left)
        left_layout.addWidget(cond_box)

        left_layout.addWidget(self._section_title("按步骤执行", left))
        steps_frame = QFrame(left)
        steps_frame.setObjectName("AlmTestPlanCaseDetailStepsFrame")
        steps_frame_layout = QVBoxLayout(steps_frame)
        steps_frame_layout.setContentsMargins(0, 0, 0, 0)
        steps_frame_layout.setSpacing(0)
        self._steps_table = QTableWidget(steps_frame)
        self._steps_table.setObjectName("AlmTestPlanCaseDetailStepsTable")
        self._steps_table.setColumnCount(5)
        step_headers = ["编号", "步骤描述", "预期结果", "实际结果", "步骤结果"]
        self._steps_table.setHorizontalHeaderLabels(step_headers)
        for col_index, title in enumerate(step_headers):
            header_item = QTableWidgetItem(title)
            if col_index in (0, 4):
                header_item.setTextAlignment(
                    int(Qt.AlignmentFlag.AlignHCenter | Qt.AlignmentFlag.AlignVCenter)
                )
            self._steps_table.setHorizontalHeaderItem(col_index, header_item)
        header = self._steps_table.horizontalHeader()
        header.setStretchLastSection(False)
        header.setDefaultAlignment(
            Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter
        )
        header.setSectionResizeMode(0, QHeaderView.ResizeMode.Fixed)
        header.setSectionResizeMode(1, QHeaderView.ResizeMode.Stretch)
        header.setSectionResizeMode(2, QHeaderView.ResizeMode.Stretch)
        header.setSectionResizeMode(3, QHeaderView.ResizeMode.Stretch)
        header.setSectionResizeMode(4, QHeaderView.ResizeMode.Fixed)
        self._steps_table.setColumnWidth(0, 44)
        self._steps_table.setColumnWidth(4, 76)
        self._steps_table.verticalHeader().setVisible(False)
        self._steps_table.verticalHeader().setDefaultSectionSize(36)
        self._steps_table.setFrameShape(QFrame.Shape.NoFrame)
        self._steps_table.setAlternatingRowColors(False)
        self._steps_table.setShowGrid(True)
        self._steps_table.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self._steps_table.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self._steps_table.setWordWrap(True)
        self._steps_table.setTextElideMode(Qt.TextElideMode.ElideNone)
        self._steps_table.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        self._steps_table.setSelectionMode(QTableWidget.SelectionMode.NoSelection)
        self._steps_table.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self._steps_table.setSizePolicy(
            QSizePolicy.Policy.Expanding,
            QSizePolicy.Policy.Fixed,
        )
        steps_frame_layout.addWidget(self._steps_table)
        left_layout.addWidget(steps_frame)

        left_layout.addWidget(self._section_title("备注", left))
        desc_box, self._desc_view = self._content_box(left)
        left_layout.addWidget(desc_box)

        scroll.setWidget(left)
        body.addWidget(scroll, 1)

        side = QWidget(self)
        side.setObjectName("AlmTestPlanCaseDetailSidePanel")
        side.setFixedWidth(300)
        side_layout = QVBoxLayout(side)
        side_layout.setContentsMargins(16, 16, 16, 16)
        side_layout.setSpacing(12)

        side_layout.addWidget(self._section_title("执行结果", side))

        self._result_buttons: dict[str, QLabel] = {}
        result_row = QHBoxLayout()
        result_row.setSpacing(6)
        for key, label in (
            ("passed", "通过"),
            ("failed", "失败"),
            ("blocked", "阻塞"),
            ("skipped", "跳过"),
        ):
            badge = QLabel(label, side)
            badge.setObjectName("AlmTestPlanCaseDetailResultBadge")
            badge.setAlignment(Qt.AlignmentFlag.AlignCenter)
            badge.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
            badge.setFixedHeight(24)
            self._result_buttons[key] = badge
            result_row.addWidget(badge, 1)
        side_layout.addLayout(result_row)

        side_layout.addWidget(self._side_block(side, "最后执行时间", "executed"))
        side_layout.addWidget(self._side_block(side, "执行结果备注", "note", multiline=True), 1)
        side_layout.addWidget(self._side_block(side, "执行人", "executor"))

        body.addWidget(side)
        root.addLayout(body, 1)

        self._status_label = QLabel("", self)
        self._status_label.setObjectName("AlmTestPlanCaseDetailStatusLine")
        self._status_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        root.addWidget(self._status_label)

        self.apply_theme()
        self._fit_to_host_window()

    def _resolve_host_window(self) -> QWidget | None:
        ref = self.parentWidget()
        if ref is not None:
            win = ref.window()
            if win is not None and win.isWindow():
                return win
        active = QApplication.activeWindow()
        if active is not None and active.isWindow():
            return active
        return None

    def _fit_to_host_window(self) -> None:
        host = self._resolve_host_window()
        margin = self._HOST_MARGIN

        if host is None:
            self.setMinimumSize(self._ABSOLUTE_MIN_WIDTH, self._ABSOLUTE_MIN_HEIGHT)
            self.setMaximumSize(16777215, 16777215)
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

        target_w = min(
            self._PREFERRED_WIDTH,
            int(max_w * self._HOST_SIZE_RATIO),
        )
        target_h = min(
            self._PREFERRED_HEIGHT,
            int(max_h * self._HOST_SIZE_RATIO),
        )
        self.resize(max(min_w, target_w), max(min_h, target_h))

        cx = host_geo.x() + (host_geo.width() - self.width()) // 2
        cy = host_geo.y() + (host_geo.height() - self.height()) // 2
        cx = max(host_geo.x() + margin, cx)
        cy = max(host_geo.y() + margin, cy)
        cx = min(cx, host_geo.x() + host_geo.width() - self.width() - margin)
        cy = min(cy, host_geo.y() + host_geo.height() - self.height() - margin)
        self.move(cx, cy)

    def center_in_parent(self) -> None:
        self._fit_to_host_window()

    def _section_title(self, text: str, parent: QWidget) -> QLabel:
        label = QLabel(text, parent)
        label.setObjectName("AlmTestPlanCaseDetailSectionTitle")
        return label

    def _content_box(self, parent: QWidget) -> tuple[QFrame, QTextEdit]:
        frame = QFrame(parent)
        frame.setObjectName("AlmTestPlanCaseDetailContentBox")
        layout = QVBoxLayout(frame)
        layout.setContentsMargins(0, 0, 0, 0)
        edit = QTextEdit(frame)
        edit.setObjectName("AlmTestPlanCaseDetailContentEdit")
        edit.setReadOnly(True)
        edit.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        edit.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        edit.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        layout.addWidget(edit)
        return frame, edit

    def _side_block(
        self,
        parent: QWidget,
        title: str,
        key: str,
        *,
        multiline: bool = False,
    ) -> QFrame:
        block = QFrame(parent)
        block.setObjectName("AlmTestPlanCaseDetailSideBlock")
        layout = QVBoxLayout(block)
        layout.setContentsMargins(12, 10, 12, 10)
        layout.setSpacing(6)
        title_label = QLabel(title, block)
        title_label.setObjectName("AlmTestPlanCaseDetailSideLabel")
        layout.addWidget(title_label)
        if multiline:
            edit = QTextEdit(block)
            edit.setObjectName("AlmTestPlanCaseDetailContentEdit")
            edit.setReadOnly(True)
            edit.setMinimumHeight(100)
            layout.addWidget(edit)
            self._side_value_labels[key] = edit
        else:
            value = QLabel("", block)
            value.setObjectName("AlmTestPlanCaseDetailSideValue")
            value.setWordWrap(True)
            layout.addWidget(value)
            self._side_value_labels[key] = value
        return block

    def apply_theme(self) -> None:
        self.setStyleSheet(
            dialog_stylesheet()
            + alm_test_plan_case_detail_popup_style()
        )
        self._paint_result_badges("")

    def _apply_popup_theme(self, _theme: str = "") -> None:
        self.apply_theme()

    def _paint_result_badges(self, active_key: str) -> None:
        for key, badge in self._result_buttons.items():
            bg, fg, border = resolve_test_plan_case_result_colors(key)
            active = key == active_key
            if active:
                badge.setStyleSheet(
                    f"QLabel#AlmTestPlanCaseDetailResultBadge {{"
                    f"background:{bg}; color:{fg}; border:2px solid {border};"
                    f"border-radius:4px; padding:2px 4px; font-size:11px; font-weight:700;"
                    f"min-height:24px; max-height:24px;"
                    f"}}"
                )
            else:
                badge.setStyleSheet(
                    f"QLabel#AlmTestPlanCaseDetailResultBadge {{"
                    f"background:{bg}; color:{fg}; border:1px solid {border};"
                    f"border-radius:4px; padding:2px 4px; font-size:11px; font-weight:500;"
                    f"min-height:24px; max-height:24px;"
                    f"}}"
                )
            badge.setText(format_test_plan_case_result_label(key))

    def _invoke_prev(self) -> None:
        if self._loading or not self._nav_can_prev or self._on_prev is None:
            return
        self._on_prev()

    def _invoke_next(self) -> None:
        if self._loading or not self._nav_can_next or self._on_next is None:
            return
        self._on_next()

    def _apply_nav_button_state(self) -> None:
        self._prev_btn.setEnabled(self._nav_can_prev and not self._loading)
        self._next_btn.setEnabled(self._nav_can_next and not self._loading)

    def set_loading(self, loading: bool, message: str = "") -> None:
        self._loading = loading
        self._status_label.setText(message if loading else "")
        self._status_label.setVisible(bool(message))
        self._apply_nav_button_state()

    def set_navigation(
        self,
        *,
        case_uuids: list[str],
        current_uuid: str,
        can_prev: bool,
        can_next: bool,
    ) -> None:
        self._nav_can_prev = can_prev
        self._nav_can_next = can_next
        total = len([token for token in case_uuids if token])
        index = 0
        for idx, token in enumerate(case_uuids):
            if token == current_uuid:
                index = idx + 1
                break
        self._index_label.setText(f"{index} / {total}" if total else "")
        self._apply_nav_button_state()

    def prefill_condition(self, condition: str) -> None:
        _set_content_edit(
            self._condition_view,
            _plain_text_from_html(str(condition or "")),
        )

    def apply_detail(self, detail: dict[str, Any] | None, *, error_text: str = "") -> None:
        self.set_loading(False)
        if error_text:
            self._cached_detail = None
            self._case_title_label.setText("加载失败")
            self._case_id_label.setText("")
            self._status_label.setText(error_text)
            self._status_label.setVisible(True)
            return
        if not detail:
            self._cached_detail = None
            self._case_title_label.setText("无数据")
            self._status_label.setText("未获取到用例详情")
            self._status_label.setVisible(True)
            return

        self._status_label.setVisible(False)
        self._cached_detail = dict(detail)
        self._case_id_label.setText(str(detail.get("case_id", "")).strip())
        self._case_title_label.setText(str(detail.get("case_name", "")).strip())

        plan_name = str(detail.get("plan_name", "")).strip()
        if plan_name:
            self._plan_hint.setText(f"所在测试计划：{plan_name}")

        self._meta_values["priority"].setText(
            self._meta_text(detail.get("priority_value", ""))
        )
        self._meta_values["type"].setText(self._meta_text(detail.get("type_value", "")))
        self._meta_values["product"].setText(self._meta_text(detail.get("custom_product", "")))
        self._meta_values["design"].setText(self._meta_text(detail.get("design_basis", "")))
        self._meta_values["updated"].setText(_display_time(detail.get("update_time", "")))
        self._meta_values["created"].setText(_display_time(detail.get("create_time", "")))
        self._meta_values["module"].setText(self._meta_text(detail.get("module_path", "")))

        _set_content_edit(
            self._condition_view,
            _plain_text_from_html(str(detail.get("condition", ""))),
        )
        _set_content_edit(
            self._desc_view,
            _plain_text_from_html(str(detail.get("desc", ""))),
        )

        note_widget = self._side_value_labels.get("note")
        if isinstance(note_widget, QTextEdit):
            _set_content_edit(
                note_widget,
                _plain_text_from_html(str(detail.get("note", ""))),
            )

        executed = self._side_value_labels.get("executed")
        if isinstance(executed, QLabel):
            executed.setText(_display_time(detail.get("executed_time", "")))

        executor = self._side_value_labels.get("executor")
        if isinstance(executor, QLabel):
            executor.setText(self._meta_text(detail.get("executor_name", "")))

        self._paint_result_badges(str(detail.get("result", "")).strip())
        self._fill_steps_table(detail.get("steps"))

    def active_case_context(self) -> dict[str, str]:
        """弹窗当前展示的用例上下文，供小泰 AI 查询实际结果时使用。"""
        if not self.isVisible():
            return {}
        detail = self._cached_detail if isinstance(self._cached_detail, dict) else {}
        case_id = str(detail.get("case_id") or self._case_id_label.text() or "").strip()
        case_name = str(detail.get("case_name") or self._case_title_label.text() or "").strip()
        if not case_id and not case_name:
            return {}
        ctx: dict[str, str] = {}
        if case_id:
            ctx["case_identifier"] = case_id
            ctx["detail_case_id"] = case_id
        if case_name:
            ctx["detail_case_name"] = case_name
        plan_case_key = str(detail.get("plan_case_key") or "").strip()
        if plan_case_key:
            ctx["detail_plan_case_key"] = plan_case_key
        case_uuid = str(detail.get("case_uuid") or "").strip()
        if case_uuid:
            ctx["detail_case_uuid"] = case_uuid
        return ctx

    @staticmethod
    def _meta_text(value: Any) -> str:
        return _normalized_text(value)

    @staticmethod
    def _step_cell_text(value: Any) -> str:
        return _normalized_text(value)

    @staticmethod
    def _step_display_number(step: dict[str, Any], row_index: int) -> str:
        """步骤编号展示为 1 起始（接口常见为 0 起始）。"""
        raw = step.get("index")
        if raw is None or raw == "":
            return str(row_index + 1)
        try:
            num = int(raw)
        except (TypeError, ValueError):
            return str(row_index + 1)
        if num >= 0 and num == row_index:
            return str(row_index + 1)
        if num >= 1:
            return str(num)
        return str(row_index + 1)

    def _resize_steps_table_rows(self, row_count: int) -> None:
        if row_count <= 0:
            return
        self._steps_table.resizeRowsToContents()
        for row_index in range(row_count):
            height = self._steps_table.rowHeight(row_index)
            self._steps_table.setRowHeight(row_index, max(_STEPS_ROW_MIN_HEIGHT, height + 2))

    def _sync_steps_table_height(self, row_count: int) -> None:
        header = self._steps_table.horizontalHeader()
        header_h = header.height()
        if header_h <= 0:
            header_h = _STEPS_HEADER_HEIGHT
        frame = self._steps_table.frameWidth() * 2
        if row_count <= 0:
            self._steps_table.setFixedHeight(header_h + frame)
            return
        self._steps_table.doItemsLayout()
        last_row = row_count - 1
        content_bottom = (
            self._steps_table.rowViewportPosition(last_row)
            + self._steps_table.rowHeight(last_row)
        )
        self._steps_table.setFixedHeight(header_h + content_bottom + frame)

    def _fill_steps_table(self, steps: Any) -> None:
        rows = steps if isinstance(steps, list) else []
        self._steps_table.clearSpans()
        self._steps_table.setRowCount(len(rows))
        tokens = global_theme_manager.tokens
        alt_bg = QColor(tokens.alm_member_card_bg)
        base_bg = QColor(tokens.right_container_bg)

        filled_rows = 0
        for row_index, step in enumerate(rows):
            if not isinstance(step, dict):
                continue
            index_text = self._step_display_number(step, row_index)
            result_key = str(step.get("step_result", "")).strip()
            result_label = (
                format_test_plan_case_result_label(result_key) if result_key else ""
            )
            cells = (
                index_text,
                self._step_cell_text(step.get("desc")),
                self._step_cell_text(step.get("expected")),
                self._step_cell_text(step.get("actual")),
                result_label,
            )
            row_bg = alt_bg if row_index % 2 else base_bg
            for col_index, text in enumerate(cells):
                item = QTableWidgetItem(text)
                item.setFlags(Qt.ItemFlag.ItemIsEnabled)
                if col_index == 0:
                    item.setTextAlignment(
                        int(Qt.AlignmentFlag.AlignHCenter | Qt.AlignmentFlag.AlignVCenter)
                    )
                elif col_index == 4:
                    item.setTextAlignment(
                        int(Qt.AlignmentFlag.AlignHCenter | Qt.AlignmentFlag.AlignVCenter)
                    )
                else:
                    item.setTextAlignment(
                        int(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter)
                    )
                if col_index == 4 and result_key:
                    result_bg, fg, _border = resolve_test_plan_case_result_colors(result_key)
                    item.setForeground(QColor(fg))
                    item.setBackground(QColor(result_bg))
                else:
                    item.setBackground(row_bg)
                self._steps_table.setItem(row_index, col_index, item)
            filled_rows += 1

        self._resize_steps_table_rows(filled_rows)
        self._sync_steps_table_height(filled_rows)
        if filled_rows > 0:
            QTimer.singleShot(0, lambda count=filled_rows: self._sync_steps_table_height(count))

        if not rows:
            self._steps_table.setRowCount(0)
            self._sync_steps_table_height(0)

    def _sync_content_box_heights(self) -> None:
        _adjust_content_edit_height(self._condition_view)
        _adjust_content_edit_height(self._desc_view)

    def resizeEvent(self, event) -> None:  # noqa: N802
        super().resizeEvent(event)
        self._sync_content_box_heights()
        row_count = self._steps_table.rowCount()
        if row_count > 0:
            self._resize_steps_table_rows(row_count)
            self._sync_steps_table_height(row_count)

    def present(self) -> None:
        self._fit_to_host_window()
        self.show()
        self.raise_()
        self.activateWindow()
        QTimer.singleShot(0, self._sync_content_box_heights)
