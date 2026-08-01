"""对话区内嵌 Plan 选择卡（WorkBuddy 风格编号行）。"""

from __future__ import annotations

from typing import Any

from PyQt6.QtCore import Qt, pyqtSignal
from PyQt6.QtGui import QFontMetrics, QKeyEvent
from PyQt6.QtWidgets import (
    QFrame,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPushButton,
    QScrollArea,
    QSizePolicy,
    QToolButton,
    QVBoxLayout,
    QWidget,
)

from components.test_mgmt.test_mgmt_plan_panel import normalize_plan
from components.test_mgmt.test_mgmt_plan_parse import normalize_ask
from utils import design_tokens as tokens
from utils.design_tokens import CHAT_BODY_PX, CHAT_META_PX
from utils.theme_palette import is_app_dark, text_muted, text_primary


class _PassthroughWheelScrollArea(QScrollArea):
    """内容未溢出时把滚轮交给外层 transcript；溢出时先滚自身。"""

    def wheelEvent(self, event) -> None:  # noqa: N802
        bar = self.verticalScrollBar()
        if bar.maximum() <= 0:
            self._forward_wheel(event)
            return
        delta = event.angleDelta().y()
        at_top = bar.value() <= bar.minimum()
        at_bottom = bar.value() >= bar.maximum()
        if (delta > 0 and at_top) or (delta < 0 and at_bottom):
            self._forward_wheel(event)
            return
        super().wheelEvent(event)

    def _forward_wheel(self, event) -> None:
        parent = self.parentWidget()
        while parent is not None:
            if isinstance(parent, QScrollArea) and parent is not self:
                parent.wheelEvent(event)
                if not event.isAccepted():
                    bar = parent.verticalScrollBar()
                    delta = event.angleDelta().y()
                    steps = max(1, abs(delta) // 120) * bar.singleStep()
                    if delta > 0:
                        bar.setValue(bar.value() - steps)
                    elif delta < 0:
                        bar.setValue(bar.value() + steps)
                    event.accept()
                return
            parent = parent.parentWidget()
        event.ignore()


class _PlanChoiceRow(QFrame):
    """单行编号步骤：勾选 + 文案 + 悬停箭头。"""

    toggled = pyqtSignal(str, bool)  # todo_id, checked(pending=False means done)

    def __init__(
        self,
        todo_id: str,
        index: int,
        content: str,
        *,
        done: bool = False,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self.setObjectName("TestMgmtPlanChoiceRow")
        self._todo_id = todo_id
        self._done = bool(done)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setAttribute(Qt.WidgetAttribute.WA_Hover, True)
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)

        row = QHBoxLayout(self)
        row.setContentsMargins(12, 10, 12, 10)
        row.setSpacing(10)

        self._num = QLabel(str(index), self)
        self._num.setObjectName("TestMgmtPlanChoiceNum")
        self._num.setFixedWidth(22)
        self._num.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self._num.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)

        self._check = QToolButton(self)
        self._check.setObjectName("TestMgmtPlanChoiceCheck")
        self._check.setCheckable(True)
        self._check.setChecked(self._done)
        self._check.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self._check.setFixedSize(18, 18)
        self._check.setText("✓" if self._done else "")
        self._check.toggled.connect(self._on_check)

        self._text = QLabel(content, self)
        self._text.setObjectName("TestMgmtPlanChoiceText")
        self._text.setWordWrap(True)
        self._text.setTextInteractionFlags(Qt.TextInteractionFlag.NoTextInteraction)
        self._text.setCursor(Qt.CursorShape.IBeamCursor)

        self._edit = QLineEdit(self)
        self._edit.setObjectName("TestMgmtPlanChoiceRowEdit")
        self._edit.hide()
        self._edit.editingFinished.connect(self._commit_edit)
        self._editing = False

        self._arrow = QLabel("→", self)
        self._arrow.setObjectName("TestMgmtPlanChoiceArrow")
        self._arrow.hide()

        self._text_host = QWidget(self)
        text_host_layout = QVBoxLayout(self._text_host)
        text_host_layout.setContentsMargins(0, 0, 0, 0)
        text_host_layout.setSpacing(0)
        text_host_layout.addWidget(self._text)
        text_host_layout.addWidget(self._edit)

        row.addWidget(self._num, 0, Qt.AlignmentFlag.AlignTop)
        row.addWidget(self._check, 0, Qt.AlignmentFlag.AlignTop)
        row.addWidget(self._text_host, 1)
        row.addWidget(self._arrow, 0, Qt.AlignmentFlag.AlignVCenter)

        self._on_content_edited = None  # Callable[[str, str], None] | None

    def todo_id(self) -> str:
        return self._todo_id

    def is_done(self) -> bool:
        return bool(self._check.isChecked())

    def content(self) -> str:
        if self._editing:
            return self._edit.text().strip() or self._text.text()
        return self._text.text()

    def set_content(self, text: str) -> None:
        self._text.setText(str(text or ""))

    def _on_check(self, checked: bool) -> None:
        self._done = bool(checked)
        self._check.setText("✓" if checked else "")
        self.toggled.emit(self._todo_id, checked)

    def begin_edit(self) -> None:
        self._editing = True
        self._edit.setText(self._text.text())
        self._text.hide()
        self._edit.show()
        self._edit.setFocus()
        self._edit.selectAll()

    def _commit_edit(self) -> None:
        if not self._editing:
            return
        self._editing = False
        text = self._edit.text().strip()
        self._edit.hide()
        self._text.show()
        if not text:
            return
        if text == self._text.text():
            return
        self._text.setText(text)
        cb = getattr(self, "_on_content_edited", None)
        if callable(cb):
            cb(self._todo_id, text)

    def enterEvent(self, event) -> None:  # noqa: N802
        self._arrow.show()
        self.setProperty("hovered", True)
        self.style().unpolish(self)
        self.style().polish(self)
        super().enterEvent(event)

    def leaveEvent(self, event) -> None:  # noqa: N802
        self._arrow.hide()
        self.setProperty("hovered", False)
        self.style().unpolish(self)
        self.style().polish(self)
        super().leaveEvent(event)

    def mouseDoubleClickEvent(self, event) -> None:  # noqa: N802
        if event.button() == Qt.MouseButton.LeftButton:
            child = self.childAt(event.position().toPoint())
            if child is self._text or child is self._text_host or child is self._edit:
                self.begin_edit()
                event.accept()
                return
        super().mouseDoubleClickEvent(event)

    def mousePressEvent(self, event) -> None:  # noqa: N802
        if event.button() == Qt.MouseButton.LeftButton and not self._editing:
            # 点击行切换勾选（点在 check / 编辑框上时跳过）
            child = self.childAt(event.position().toPoint())
            if child is not self._check and child is not self._edit:
                self._check.toggle()
                event.accept()
                return
        super().mousePressEvent(event)


class TestMgmtPlanChoiceCard(QFrame):
    """对话区 Plan 选择卡（审批计划 / 执行中 ask）。"""

    execute_requested = pyqtSignal(object, str)  # plan dict, supplement
    choice_confirmed = pyqtSignal(object, str)  # selection dict, supplement
    replan_requested = pyqtSignal()
    dismissed = pyqtSignal()
    plan_edited = pyqtSignal(object)

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("TestMgmtPlanChoiceCard")
        self.setSizePolicy(QSizePolicy.Policy.Fixed, QSizePolicy.Policy.Maximum)
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self._mode = "plan"  # plan | ask
        self._plan: dict[str, Any] = normalize_plan(None)
        self._ask: dict[str, Any] | None = None
        self._rows: list[_PlanChoiceRow] = []
        self._suppress = False
        self._selected_ids: set[str] = set()

        root = QVBoxLayout(self)
        root.setContentsMargins(16, 14, 16, 14)
        root.setSpacing(10)

        header = QHBoxLayout()
        header.setContentsMargins(0, 0, 0, 0)
        header.setSpacing(8)
        self._title = QLabel("计划", self)
        self._title.setObjectName("TestMgmtPlanChoiceTitle")
        self._title.setWordWrap(True)
        self._badge = QLabel("", self)
        self._badge.setObjectName("TestMgmtPlanChoiceBadge")
        self._badge.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        self._close = QToolButton(self)
        self._close.setObjectName("TestMgmtPlanChoiceClose")
        self._close.setText("×")
        self._close.setCursor(Qt.CursorShape.PointingHandCursor)
        self._close.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self._close.setToolTip("关闭")
        self._close.clicked.connect(self.dismissed.emit)
        header.addWidget(self._title, 1)
        header.addWidget(self._badge, 0, Qt.AlignmentFlag.AlignTop)
        header.addWidget(self._close, 0, Qt.AlignmentFlag.AlignTop)
        root.addLayout(header)

        self._overview = QLabel("", self)
        self._overview.setObjectName("TestMgmtPlanChoiceOverview")
        self._overview.setWordWrap(True)
        self._overview.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        self._overview.hide()
        root.addWidget(self._overview)

        self._scroll = _PassthroughWheelScrollArea(self)
        self._scroll.setObjectName("TestMgmtPlanChoiceScroll")
        self._scroll.setWidgetResizable(True)
        self._scroll.setFrameShape(QFrame.Shape.NoFrame)
        self._scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self._scroll.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self._list_host = QWidget(self._scroll)
        self._list_host.setObjectName("TestMgmtPlanChoiceList")
        self._list_layout = QVBoxLayout(self._list_host)
        self._list_layout.setContentsMargins(0, 0, 0, 0)
        self._list_layout.setSpacing(4)
        self._scroll.setWidget(self._list_host)
        root.addWidget(self._scroll, 0)

        supplement_row = QHBoxLayout()
        supplement_row.setContentsMargins(0, 0, 0, 0)
        supplement_row.setSpacing(6)
        pencil = QLabel("✎", self)
        pencil.setObjectName("TestMgmtPlanChoicePencil")
        self._supplement = QLineEdit(self)
        self._supplement.setObjectName("TestMgmtPlanChoiceSupplement")
        self._supplement.setPlaceholderText("其他补充…")
        self._supplement.setClearButtonEnabled(True)
        supplement_row.addWidget(pencil)
        supplement_row.addWidget(self._supplement, 1)
        root.addLayout(supplement_row)

        actions = QHBoxLayout()
        actions.setContentsMargins(0, 4, 0, 0)
        actions.setSpacing(8)
        self._btn_skip = QPushButton("跳过", self)
        self._btn_skip.setObjectName("TestMgmtPlanChoiceGhostBtn")
        self._btn_skip.setCursor(Qt.CursorShape.PointingHandCursor)
        self._btn_skip.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self._btn_skip.clicked.connect(self.dismissed.emit)
        self._btn_replan = QPushButton("重新规划", self)
        self._btn_replan.setObjectName("TestMgmtPlanChoiceGhostBtn")
        self._btn_replan.setCursor(Qt.CursorShape.PointingHandCursor)
        self._btn_replan.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self._btn_replan.clicked.connect(self.replan_requested.emit)
        self._btn_exec = QPushButton("开始执行", self)
        self._btn_exec.setObjectName("TestMgmtPlanChoicePrimaryBtn")
        self._btn_exec.setCursor(Qt.CursorShape.PointingHandCursor)
        self._btn_exec.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self._btn_exec.clicked.connect(self._emit_execute)
        actions.addWidget(self._btn_skip)
        actions.addWidget(self._btn_replan)
        actions.addStretch(1)
        actions.addWidget(self._btn_exec)
        root.addLayout(actions)

        self.hide()
        self.apply_theme()

    def plan(self) -> dict[str, Any]:
        return self._collect_plan()

    def supplement_text(self) -> str:
        return self._supplement.text().strip()

    def set_plan(self, plan: dict[str, Any] | None) -> None:
        self._mode = "plan"
        self._ask = None
        self._selected_ids.clear()
        self._plan = normalize_plan(plan)
        self._btn_replan.show()
        self._btn_skip.setText("跳过")
        self._btn_exec.setText("开始执行")
        self._rebuild_rows()
        self._title.setText(str(self._plan.get("title") or "计划"))
        overview = str(self._plan.get("overview") or "").strip()
        self._overview.setText(overview)
        self._overview.setVisible(bool(overview))
        n = len(self._plan.get("todos") or [])
        self._badge.setText(f"{n} 项" if n else "")
        self._badge.setVisible(n > 0)
        self._btn_exec.setEnabled(n > 0)
        self._supplement.clear()
        self._supplement.setVisible(True)
        self.fit_to_available_height(None)

    def set_ask(self, ask: dict[str, Any] | None) -> None:
        """执行中用户选择：图一风格编号行。"""
        normalized = normalize_ask(ask)
        self._mode = "ask"
        self._ask = normalized
        self._selected_ids.clear()
        self._btn_replan.hide()
        self._btn_skip.setText("稍后自己输入")
        self._btn_exec.setText("确认并继续")
        if normalized is None:
            self._rebuild_ask_rows([])
            self._title.setText("请选择")
            self._overview.hide()
            self._badge.hide()
            self._btn_exec.setEnabled(False)
            return
        options = list(normalized.get("options") or [])
        # 单选默认勾第一项，多选不默认
        if normalized.get("type") == "single_choice" and options:
            self._selected_ids = {str(options[0].get("id") or "o1")}
        self._rebuild_ask_rows(options)
        self._title.setText(str(normalized.get("title") or "请选择"))
        prompt = str(normalized.get("prompt") or "").strip()
        self._overview.setText(prompt)
        self._overview.setVisible(bool(prompt))
        n = len(options)
        self._badge.setText(f"{n} 项" if n else "")
        self._badge.setVisible(n > 0)
        self._btn_exec.setEnabled(bool(self._selected_ids))
        allow = bool(normalized.get("allow_supplement", True))
        self._supplement.setVisible(allow)
        self._supplement.clear()
        self.fit_to_available_height(None)

    def clear(self) -> None:
        self._mode = "plan"
        self._ask = None
        self.set_plan(None)
        self.hide()

    def _rebuild_rows(self) -> None:
        while self._rows:
            row = self._rows.pop()
            self._list_layout.removeWidget(row)
            row.deleteLater()
        todos = self._plan.get("todos") or []
        for i, todo in enumerate(todos, start=1):
            status = str(todo.get("status") or "pending")
            # 勾选 = 纳入执行；cancelled 显示为未勾选以便重新纳入
            included = status != "cancelled"
            row = _PlanChoiceRow(
                str(todo.get("id") or f"t{i}"),
                i,
                str(todo.get("content") or ""),
                done=included,
                parent=self._list_host,
            )
            row.toggled.connect(self._on_row_toggled)
            row._on_content_edited = self._on_row_content_edited
            self._rows.append(row)
            self._list_layout.addWidget(row)

    def _rebuild_ask_rows(self, options: list[dict[str, str]]) -> None:
        while self._rows:
            row = self._rows.pop()
            self._list_layout.removeWidget(row)
            row.deleteLater()
        self._suppress = True
        try:
            for i, opt in enumerate(options, start=1):
                oid = str(opt.get("id") or f"o{i}")
                label = str(opt.get("label") or "")
                row = _PlanChoiceRow(
                    oid,
                    i,
                    label,
                    done=(oid in self._selected_ids),
                    parent=self._list_host,
                )
                row.toggled.connect(self._on_ask_row_toggled)
                row._on_content_edited = self._on_ask_content_edited
                self._rows.append(row)
                self._list_layout.addWidget(row)
        finally:
            self._suppress = False

    def _on_row_toggled(self, _todo_id: str, _checked: bool) -> None:
        if self._suppress or self._mode != "plan":
            return
        self._plan = self._collect_plan()
        # 至少一项纳入才可执行
        self._btn_exec.setEnabled(any(row.is_done() for row in self._rows))
        self.plan_edited.emit(self.plan())

    def _on_row_content_edited(self, _todo_id: str, _text: str) -> None:
        if self._suppress or self._mode != "plan":
            return
        self._plan = self._collect_plan()
        self.plan_edited.emit(self.plan())

    def _on_ask_content_edited(self, option_id: str, text: str) -> None:
        if self._suppress or self._mode != "ask" or self._ask is None:
            return
        options = list(self._ask.get("options") or [])
        for opt in options:
            if str(opt.get("id") or "") == str(option_id):
                opt["label"] = text
                break
        self._ask["options"] = options

    def _on_ask_row_toggled(self, option_id: str, checked: bool) -> None:
        if self._suppress or self._mode != "ask" or self._ask is None:
            return
        oid = str(option_id)
        multi = str(self._ask.get("type") or "") == "multi_choice"
        if multi:
            if checked:
                self._selected_ids.add(oid)
            else:
                self._selected_ids.discard(oid)
        else:
            # 单选：点选一项则独占
            self._selected_ids = {oid} if checked else set()
            self._suppress = True
            try:
                for row in self._rows:
                    want = row.todo_id() in self._selected_ids
                    if row.is_done() != want:
                        row._check.setChecked(want)
            finally:
                self._suppress = False
        self._btn_exec.setEnabled(bool(self._selected_ids))

    def _collect_plan(self) -> dict[str, Any]:
        todos: list[dict[str, str]] = []
        for row in self._rows:
            # 勾选 = pending（纳入）；取消勾选 = cancelled（排除）
            todos.append(
                {
                    "id": row.todo_id(),
                    "content": row.content(),
                    "status": "pending" if row.is_done() else "cancelled",
                }
            )
        return {
            "title": str(self._plan.get("title") or "计划"),
            "overview": str(self._plan.get("overview") or ""),
            "todos": todos,
        }

    def _collect_ask_selection(self) -> dict[str, Any]:
        labels: list[str] = []
        ids: list[str] = []
        label_by_id = {
            row.todo_id(): row.content() for row in self._rows
        }
        for oid in self._selected_ids:
            ids.append(oid)
            labels.append(label_by_id.get(oid, oid))
        return {
            "todo_id": str((self._ask or {}).get("todo_id") or ""),
            "ids": ids,
            "labels": labels,
            "type": str((self._ask or {}).get("type") or "single_choice"),
        }

    def _emit_execute(self) -> None:
        if self._mode == "ask":
            if not self._selected_ids:
                return
            self.choice_confirmed.emit(
                self._collect_ask_selection(), self.supplement_text()
            )
            return
        plan = self._collect_plan()
        if not plan.get("todos"):
            return
        self.execute_requested.emit(plan, self.supplement_text())

    def keyPressEvent(self, event: QKeyEvent) -> None:  # noqa: N802
        key = event.key()
        # 行内编辑时交给编辑框
        focus = self.focusWidget()
        if isinstance(focus, QLineEdit) and focus is not self._supplement:
            super().keyPressEvent(event)
            return
        if key in (Qt.Key.Key_Return, Qt.Key.Key_Enter):
            if self._btn_exec.isEnabled():
                self._emit_execute()
                event.accept()
                return
        if key == Qt.Key.Key_Escape:
            self.dismissed.emit()
            event.accept()
            return
        super().keyPressEvent(event)

    def _chrome_height(self) -> int:
        """标题/概述/补充/按钮等非列表高度估算。"""
        margins = self.layout().contentsMargins() if self.layout() else None
        pad = (margins.top() + margins.bottom()) if margins else 28
        spacing = (self.layout().spacing() * 4) if self.layout() else 40
        h = pad + spacing
        h += max(28, self._title.sizeHint().height())
        if self._overview.isVisible():
            h += max(20, self._overview.sizeHint().height())
        h += max(36, self._supplement.sizeHint().height())
        h += max(36, self._btn_exec.sizeHint().height())
        return h

    def _list_content_height(self) -> int:
        if not self._rows:
            return 0
        self._list_host.adjustSize()
        hint = self._list_host.sizeHint().height()
        if hint > 0:
            return hint
        return sum(max(40, r.sizeHint().height()) for r in self._rows) + 4 * max(
            0, len(self._rows) - 1
        )

    def fit_to_available_height(self, max_total_height: int | None) -> None:
        """按选项完整高度展开；仅当超出可用高度时才滚动。"""
        content_h = self._list_content_height()
        chrome = self._chrome_height()
        if max_total_height is None or max_total_height <= 0:
            list_h = max(content_h, 1)
            self._scroll.setVerticalScrollBarPolicy(
                Qt.ScrollBarPolicy.ScrollBarAlwaysOff
            )
            self._scroll.setFixedHeight(list_h)
            self.setMaximumHeight(16777215)
            self.adjustSize()
            return
        list_budget = max(80, int(max_total_height) - chrome)
        if content_h <= list_budget:
            self._scroll.setVerticalScrollBarPolicy(
                Qt.ScrollBarPolicy.ScrollBarAlwaysOff
            )
            self._scroll.setFixedHeight(max(content_h, 1))
        else:
            self._scroll.setVerticalScrollBarPolicy(
                Qt.ScrollBarPolicy.ScrollBarAsNeeded
            )
            self._scroll.setFixedHeight(list_budget)
        total = chrome + self._scroll.height()
        self.setFixedHeight(min(total, int(max_total_height)))
        self.adjustSize()

    def apply_available_width(self, width: int) -> None:
        w = max(320, int(width))
        self.setFixedWidth(w)
        # 宽度变化后重算换行高度
        for row in self._rows:
            row._text.setFixedWidth(max(120, w - 90))
            row.adjustSize()

    def apply_theme(self) -> None:
        dark = is_app_dark()
        fg = text_primary()
        muted = text_muted()
        ui = tokens.font_stack("ui")
        # 对齐 Composer / 用户气泡：surface-elevated + border + Teal primary
        card_bg = tokens.color("surface-elevated", dark=dark)
        inset_bg = tokens.color("surface", dark=dark)
        input_bg = tokens.color("input-bg", dark=dark)
        border = tokens.color("border", dark=dark)
        border_subtle = tokens.color("border-subtle", dark=dark)
        hover = tokens.state_layer_hover(dark=dark)
        primary = tokens.color("primary", dark=dark)
        primary_hover = tokens.color("primary-hover", dark=dark)
        on_primary = tokens.color("on-primary", dark=dark)
        selected_bg = tokens.primary_rgba(0.14, dark=dark)
        r = tokens.radius("lg")
        r_md = tokens.radius("md")
        r_sm = tokens.radius("sm")
        # C2：去掉重投影；靠 surface-elevated + border-subtle
        self._shadow_disabled = True
        try:
            self.setGraphicsEffect(None)
        except Exception:
            pass
        self.setStyleSheet(
            f"""
            QFrame#TestMgmtPlanChoiceCard {{
                background: {card_bg};
                border: 1px solid {border_subtle};
                border-radius: {r}px;
            }}
            QLabel#TestMgmtPlanChoiceTitle {{
                color: {fg};
                font-family: {ui};
                font-size: {CHAT_BODY_PX}px;
                font-weight: 600;
                background: transparent;
            }}
            QLabel#TestMgmtPlanChoiceOverview {{
                color: {muted};
                font-family: {ui};
                font-size: {CHAT_META_PX}px;
                background: transparent;
                border: none;
                border-radius: 0;
                padding: 2px 0 4px 0;
            }}
            QLabel#TestMgmtPlanChoiceBadge {{
                color: {muted};
                font-family: {ui};
                font-size: {CHAT_META_PX}px;
                font-weight: 500;
                background: {inset_bg};
                border: 1px solid {border_subtle};
                border-radius: {r_sm}px;
                padding: 2px 8px;
            }}
            QToolButton#TestMgmtPlanChoiceClose {{
                color: {muted};
                background: transparent;
                border: none;
                font-size: 16px;
                padding: 0 4px;
            }}
            QToolButton#TestMgmtPlanChoiceClose:hover {{
                color: {fg};
            }}
            QWidget#TestMgmtPlanChoiceList {{
                background: transparent;
            }}
            QScrollArea#TestMgmtPlanChoiceScroll {{
                background: transparent;
                border: none;
            }}
            QFrame#TestMgmtPlanChoiceRow {{
                background: transparent;
                border: 1px solid transparent;
                border-radius: {r_md}px;
            }}
            QFrame#TestMgmtPlanChoiceRow[hovered="true"] {{
                background: {hover};
                border-color: {border_subtle};
            }}
            QLabel#TestMgmtPlanChoiceNum {{
                color: {muted};
                font-family: {ui};
                font-size: {CHAT_META_PX}px;
                font-weight: 600;
                background: {inset_bg};
                border: 1px solid {border_subtle};
                border-radius: {r_sm}px;
                padding: 1px 0;
            }}
            QLabel#TestMgmtPlanChoiceText {{
                color: {fg};
                font-family: {ui};
                font-size: 13px;
                background: transparent;
            }}
            QLabel#TestMgmtPlanChoiceArrow {{
                color: {muted};
                font-size: 14px;
                background: transparent;
            }}
            QToolButton#TestMgmtPlanChoiceCheck {{
                background: transparent;
                border: 1px solid {border};
                border-radius: 9px;
                color: {on_primary};
                font-size: 10px;
                padding: 0;
            }}
            QToolButton#TestMgmtPlanChoiceCheck:hover {{
                border-color: {primary};
                background: {selected_bg};
            }}
            QToolButton#TestMgmtPlanChoiceCheck:checked {{
                background: {primary};
                color: {on_primary};
                border-color: {primary};
            }}
            QLabel#TestMgmtPlanChoicePencil {{
                color: {muted};
                font-size: 13px;
                background: transparent;
            }}
            QLineEdit#TestMgmtPlanChoiceSupplement,
            QLineEdit#TestMgmtPlanChoiceRowEdit {{
                background: {input_bg};
                border: 1px solid {border};
                border-radius: {r_md}px;
                color: {fg};
                font-family: {ui};
                padding: 8px 10px;
                font-size: 13px;
                selection-background-color: {tokens.primary_rgba(0.35, dark=dark)};
            }}
            QLineEdit#TestMgmtPlanChoiceSupplement:focus,
            QLineEdit#TestMgmtPlanChoiceRowEdit:focus {{
                border-color: {primary};
                background: {tokens.color("input-bg-focus", dark=dark)};
            }}
            QPushButton#TestMgmtPlanChoiceGhostBtn {{
                background: transparent;
                border: none;
                color: {muted};
                font-family: {ui};
                font-size: 13px;
                padding: 6px 10px;
            }}
            QPushButton#TestMgmtPlanChoiceGhostBtn:hover {{
                color: {fg};
                background: {hover};
                border-radius: {r_sm}px;
            }}
            QPushButton#TestMgmtPlanChoicePrimaryBtn {{
                background: {primary};
                color: {on_primary};
                border: none;
                border-radius: {r_md}px;
                padding: 8px 16px;
                font-family: {ui};
                font-size: 13px;
                font-weight: 600;
            }}
            QPushButton#TestMgmtPlanChoicePrimaryBtn:hover {{
                background: {primary_hover};
            }}
            QPushButton#TestMgmtPlanChoicePrimaryBtn:disabled {{
                background: {hover};
                color: {muted};
            }}
            """
        )
        # 收紧 title 行高，避免过长标题撑爆
        fm = QFontMetrics(self._title.font())
        self._title.setMinimumHeight(fm.height())
