"""测试管理：Plan 审阅面板（待办勾选 + 开始执行 / 重新规划）。"""

from __future__ import annotations

from typing import Any

from PyQt6.QtCore import Qt, pyqtSignal
from PyQt6.QtWidgets import (
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from utils import design_tokens as tokens
from utils.theme_palette import is_app_dark, text_muted, text_primary


def normalize_plan(raw: dict[str, Any] | None) -> dict[str, Any]:
    """规范化 plan 字典。"""
    from components.test_mgmt.test_mgmt_todo_gate import enrich_todo

    data = raw if isinstance(raw, dict) else {}
    title = str(data.get("title") or "").strip() or "未命名计划"
    overview = str(data.get("overview") or "").strip()
    todos_raw = data.get("todos") if isinstance(data.get("todos"), list) else []
    todos: list[dict[str, Any]] = []
    for i, item in enumerate(todos_raw):
        if not isinstance(item, dict):
            continue
        tid = str(item.get("id") or f"t{i + 1}").strip() or f"t{i + 1}"
        content = str(item.get("content") or "").strip()
        if not content:
            continue
        status = str(item.get("status") or "pending").strip().lower()
        if status not in {"pending", "in_progress", "done", "cancelled"}:
            status = "pending"
        enriched = enrich_todo({**item, "id": tid, "content": content, "status": status})
        todos.append(enriched)
    # 约定：最多一个 in_progress（保留最后一个）
    last_ip = None
    for t in todos:
        if t["status"] == "in_progress":
            if last_ip is not None:
                last_ip["status"] = "pending"
            last_ip = t
    out: dict[str, Any] = {"title": title, "overview": overview, "todos": todos}
    last_err = str(data.get("last_todo_error") or "").strip()
    if last_err:
        out["last_todo_error"] = last_err
    return out


def plan_progress_summary(plan: dict[str, Any] | None) -> str:
    """例如「2/5 完成」。"""
    data = normalize_plan(plan)
    todos = [
        t
        for t in (data.get("todos") or [])
        if str(t.get("status")) != "cancelled"
    ]
    total = len(todos)
    if total <= 0:
        return "0/0 完成"
    done = sum(1 for t in todos if str(t.get("status")) == "done")
    return f"{done}/{total} 完成"


def merge_plan_todos(
    plan: dict[str, Any] | None,
    todos: list[Any] | None,
    *,
    merge: bool = True,
) -> dict[str, Any]:
    """按 id 合并或整表替换 todos，返回规范化 plan。"""
    current = normalize_plan(plan)
    incoming_raw = todos if isinstance(todos, list) else []
    incoming: list[dict[str, Any]] = []
    for i, item in enumerate(incoming_raw):
        if not isinstance(item, dict):
            continue
        tid = str(item.get("id") or f"t{i + 1}").strip() or f"t{i + 1}"
        content = str(item.get("content") or "").strip()
        status = str(item.get("status") or "").strip().lower()
        if status and status not in {"pending", "in_progress", "done", "cancelled"}:
            status = "pending"
        patch: dict[str, Any] = {"id": tid}
        if content:
            patch["content"] = content
        if status:
            patch["status"] = status
        for key in ("kind", "requires", "evidence"):
            if key in item and item.get(key) is not None:
                patch[key] = item.get(key)
        incoming.append(patch)

    if not merge:
        # 整表替换：要求每项有 content
        replaced: list[dict[str, Any]] = []
        for i, patch in enumerate(incoming):
            content = patch.get("content") or ""
            if not content:
                continue
            row: dict[str, Any] = {
                "id": patch["id"],
                "content": content,
                "status": patch.get("status") or "pending",
            }
            for key in ("kind", "requires", "evidence"):
                if key in patch:
                    row[key] = patch[key]
            replaced.append(row)
        out = normalize_plan(
            {
                "title": current["title"],
                "overview": current["overview"],
                "todos": replaced,
            }
        )
        if current.get("last_todo_error"):
            out["last_todo_error"] = current["last_todo_error"]
        return out

    by_id = {t["id"]: dict(t) for t in current["todos"]}
    order = [t["id"] for t in current["todos"]]
    for patch in incoming:
        tid = patch["id"]
        if tid in by_id:
            if "content" in patch and patch["content"]:
                by_id[tid]["content"] = patch["content"]
            if "status" in patch and patch["status"]:
                by_id[tid]["status"] = patch["status"]
            for key in ("kind", "requires", "evidence"):
                if key in patch and patch.get(key) is not None:
                    by_id[tid][key] = patch[key]
        else:
            content = patch.get("content") or ""
            if not content:
                continue
            row = {
                "id": tid,
                "content": content,
                "status": patch.get("status") or "pending",
            }
            for key in ("kind", "requires", "evidence"):
                if key in patch:
                    row[key] = patch[key]
            by_id[tid] = row
            order.append(tid)
    merged = [by_id[tid] for tid in order if tid in by_id]
    out = normalize_plan(
        {
            "title": current["title"],
            "overview": current["overview"],
            "todos": merged,
        }
    )
    if current.get("last_todo_error"):
        out["last_todo_error"] = current["last_todo_error"]
    return out


class TestMgmtPlanPanel(QWidget):
    """右侧计划审阅：标题 / 概述 / 可勾选步骤。"""

    execute_requested = pyqtSignal()
    replan_requested = pyqtSignal()
    plan_edited = pyqtSignal(object)  # dict plan

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("TestMgmtPlanPanel")
        self._plan: dict[str, Any] = normalize_plan(None)
        self._suppress = False
        self._execution_mode = False

        root = QVBoxLayout(self)
        root.setContentsMargins(12, 12, 12, 12)
        root.setSpacing(10)

        header = QHBoxLayout()
        header.setContentsMargins(0, 0, 0, 0)
        header.setSpacing(8)
        self._title = QLabel("计划", self)
        self._title.setObjectName("TestMgmtPlanTitle")
        self._title.setWordWrap(True)
        self._progress = QLabel("", self)
        self._progress.setObjectName("TestMgmtPlanProgress")
        self._progress.hide()
        header.addWidget(self._title, 1)
        header.addWidget(self._progress, 0, Qt.AlignmentFlag.AlignTop)
        root.addLayout(header)

        self._overview = QLabel("", self)
        self._overview.setObjectName("TestMgmtPlanOverview")
        self._overview.setWordWrap(True)
        self._overview.setTextInteractionFlags(
            Qt.TextInteractionFlag.TextSelectableByMouse
        )
        root.addWidget(self._overview)

        self._hint = QLabel("审阅步骤后点击「开始执行」。", self)
        self._hint.setObjectName("TestMgmtPlanHint")
        self._hint.setWordWrap(True)
        root.addWidget(self._hint)

        self._list = QListWidget(self)
        self._list.setObjectName("TestMgmtPlanTodoList")
        self._list.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self._list.itemChanged.connect(self._on_item_changed)
        self._list.itemDoubleClicked.connect(self._on_item_double_clicked)
        root.addWidget(self._list, 1)

        self._edit = QLineEdit(self)
        self._edit.setObjectName("TestMgmtPlanTodoEdit")
        self._edit.setPlaceholderText("双击步骤可编辑…")
        self._edit.hide()
        self._edit.editingFinished.connect(self._commit_edit)
        self._edit_row = -1
        root.addWidget(self._edit)

        actions = QHBoxLayout()
        actions.setContentsMargins(0, 0, 0, 0)
        actions.setSpacing(8)
        self._btn_replan = QPushButton("重新规划", self)
        self._btn_replan.setObjectName("TestMgmtPlanSecondaryBtn")
        self._btn_replan.setCursor(Qt.CursorShape.PointingHandCursor)
        self._btn_replan.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self._btn_replan.clicked.connect(self.replan_requested.emit)
        self._btn_exec = QPushButton("开始执行", self)
        self._btn_exec.setObjectName("TestMgmtPlanPrimaryBtn")
        self._btn_exec.setCursor(Qt.CursorShape.PointingHandCursor)
        self._btn_exec.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self._btn_exec.clicked.connect(self.execute_requested.emit)
        actions.addWidget(self._btn_replan)
        actions.addStretch(1)
        actions.addWidget(self._btn_exec)
        root.addLayout(actions)

        self.apply_theme()
        self._sync_empty_state()

    def plan(self) -> dict[str, Any]:
        return normalize_plan(self._plan)

    def set_execution_mode(self, active: bool) -> None:
        """执行中：只读进度，隐藏执行/重规划按钮。"""
        self._execution_mode = bool(active)
        self._btn_exec.setVisible(not self._execution_mode)
        self._btn_replan.setVisible(not self._execution_mode)
        self._edit.hide()
        self._rebuild_list()
        self._sync_empty_state()

    def set_plan(self, plan: dict[str, Any] | None) -> None:
        self._plan = normalize_plan(plan)
        self._rebuild_list()
        self._sync_empty_state()

    def clear_plan(self) -> None:
        self.set_plan(None)

    def _sync_empty_state(self) -> None:
        has = bool(self._plan.get("todos"))
        self._title.setText(str(self._plan.get("title") or "计划"))
        overview = str(self._plan.get("overview") or "").strip()
        self._overview.setText(overview)
        self._overview.setVisible(bool(overview))
        summary = plan_progress_summary(self._plan) if has else ""
        self._progress.setText(summary)
        self._progress.setVisible(bool(has and self._execution_mode))
        self._btn_exec.setEnabled(has and not self._execution_mode)
        if not has:
            self._hint.setText("开启 Plan 并发送目标后，步骤将显示在此处。")
        elif self._execution_mode:
            in_prog = [
                str(t.get("content") or t.get("id") or "")
                for t in (self._plan.get("todos") or [])
                if str(t.get("status") or "") == "in_progress"
            ]
            err = str(self._plan.get("last_todo_error") or "").strip()
            base = f"执行中 · {summary}"
            if in_prog:
                base += f" · 当前：{in_prog[0]}"
            if err:
                self._hint.setText(f"{base}。todo_write 被拒：{err}")
            else:
                self._hint.setText(f"{base}。进度由 Agent 通过 todo_write 更新。")
        else:
            self._hint.setText("审阅步骤后点击「开始执行」。")

    def _rebuild_list(self) -> None:
        self._suppress = True
        self._list.clear()
        for todo in self._plan.get("todos") or []:
            status = str(todo.get("status") or "pending")
            content = str(todo.get("content") or "")
            if self._execution_mode:
                prefix = {
                    "done": "✓ ",
                    "in_progress": "◉ ",
                    "cancelled": "— ",
                    "pending": "○ ",
                }.get(status, "○ ")
                item = QListWidgetItem(f"{prefix}{content}")
                item.setFlags(
                    Qt.ItemFlag.ItemIsEnabled | Qt.ItemFlag.ItemIsSelectable
                )
                if status == "cancelled":
                    item.setFlags(item.flags() & ~Qt.ItemFlag.ItemIsEnabled)
            else:
                item = QListWidgetItem(content)
                item.setFlags(
                    item.flags()
                    | Qt.ItemFlag.ItemIsUserCheckable
                    | Qt.ItemFlag.ItemIsEditable
                )
                if status == "done":
                    item.setCheckState(Qt.CheckState.Checked)
                elif status == "cancelled":
                    item.setCheckState(Qt.CheckState.Unchecked)
                    item.setFlags(item.flags() & ~Qt.ItemFlag.ItemIsEnabled)
                else:
                    # pending / in_progress 在审阅态均未勾选
                    item.setCheckState(Qt.CheckState.Unchecked)
            item.setData(Qt.ItemDataRole.UserRole, str(todo.get("id") or ""))
            item.setData(Qt.ItemDataRole.UserRole + 1, status)
            self._list.addItem(item)
        self._suppress = False

    def _collect_from_list(self) -> dict[str, Any]:
        if self._execution_mode:
            return normalize_plan(self._plan)
        todos: list[dict[str, str]] = []
        for i in range(self._list.count()):
            item = self._list.item(i)
            tid = str(item.data(Qt.ItemDataRole.UserRole) or f"t{i + 1}")
            content = item.text().strip()
            if not content:
                continue
            if not (item.flags() & Qt.ItemFlag.ItemIsEnabled):
                status = "cancelled"
            elif item.checkState() == Qt.CheckState.Checked:
                status = "done"
            else:
                status = "pending"
            todos.append({"id": tid, "content": content, "status": status})
        return {
            "title": str(self._plan.get("title") or "计划"),
            "overview": str(self._plan.get("overview") or ""),
            "todos": todos,
        }

    def _on_item_changed(self, _item: QListWidgetItem) -> None:
        if self._suppress or self._execution_mode:
            return
        self._plan = self._collect_from_list()
        self.plan_edited.emit(self.plan())

    def _on_item_double_clicked(self, item: QListWidgetItem) -> None:
        if self._execution_mode:
            return
        row = self._list.row(item)
        self._edit_row = row
        self._edit.setText(item.text())
        self._edit.show()
        self._edit.setFocus()
        self._edit.selectAll()

    def _commit_edit(self) -> None:
        if self._execution_mode:
            self._edit.hide()
            self._edit_row = -1
            return
        row = self._edit_row
        self._edit_row = -1
        text = self._edit.text().strip()
        self._edit.hide()
        if row < 0 or row >= self._list.count():
            return
        if not text:
            return
        self._suppress = True
        self._list.item(row).setText(text)
        self._suppress = False
        self._plan = self._collect_from_list()
        self.plan_edited.emit(self.plan())

    def apply_theme(self) -> None:
        fg = text_primary()
        muted = text_muted()
        dark = is_app_dark()
        bg = tokens.color("surface", dark=dark)
        list_bg = tokens.color("surface-elevated", dark=dark) if dark else tokens.color(
            "surface-inset", dark=False
        )
        border = tokens.color("border", dark=dark)
        primary = tokens.color("primary", dark=dark)
        primary_fg = tokens.color("on-primary", dark=dark)
        secondary_bg = tokens.state_layer_hover(dark=dark)
        self.setStyleSheet(
            f"""
            QWidget#TestMgmtPlanPanel {{
                background: {bg};
            }}
            QLabel#TestMgmtPlanTitle {{
                color: {fg};
                font-size: 15px;
                font-weight: 600;
            }}
            QLabel#TestMgmtPlanProgress {{
                color: {muted};
                font-size: 12px;
                font-weight: 500;
            }}
            QLabel#TestMgmtPlanOverview,
            QLabel#TestMgmtPlanHint {{
                color: {muted};
                font-size: 12px;
            }}
            QListWidget#TestMgmtPlanTodoList {{
                background: {list_bg};
                border: 1px solid {border};
                border-radius: 8px;
                color: {fg};
                font-size: 13px;
                padding: 4px;
                outline: none;
            }}
            QListWidget#TestMgmtPlanTodoList::item {{
                padding: 8px 6px;
                border-radius: 4px;
            }}
            QListWidget#TestMgmtPlanTodoList::item:selected {{
                background: {tokens.primary_rgba(0.18, dark=dark)};
            }}
            QLineEdit#TestMgmtPlanTodoEdit {{
                background: {list_bg};
                border: 1px solid {border};
                border-radius: 6px;
                color: {fg};
                padding: 6px 8px;
                font-size: 13px;
            }}
            QPushButton#TestMgmtPlanPrimaryBtn {{
                background: {primary};
                color: {primary_fg};
                border: none;
                border-radius: 6px;
                padding: 8px 16px;
                font-size: 13px;
                font-weight: 600;
            }}
            QPushButton#TestMgmtPlanPrimaryBtn:disabled {{
                background: {secondary_bg};
                color: {muted};
            }}
            QPushButton#TestMgmtPlanSecondaryBtn {{
                background: {secondary_bg};
                color: {fg};
                border: 1px solid {border};
                border-radius: 6px;
                padding: 8px 14px;
                font-size: 13px;
            }}
            """
        )
