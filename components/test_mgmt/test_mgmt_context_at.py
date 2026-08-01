"""测试管理输入框：`@` 唤起项目内文件模糊选择弹层。"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

from PyQt6.QtCore import Qt, pyqtSignal
from PyQt6.QtGui import QKeyEvent
from PyQt6.QtWidgets import (
    QFrame,
    QLabel,
    QListWidget,
    QListWidgetItem,
    QVBoxLayout,
    QWidget,
)

from components.test_mgmt.test_mgmt_project_fs import list_files, normalize_root
from utils import design_tokens as tokens
from utils.theme_palette import is_app_dark, text_muted, text_primary


@dataclass
class AtToken:
    """输入框中当前激活的 @query 片段。"""

    start: int
    end: int
    query: str


def find_active_at_token(text: str, cursor: int) -> AtToken | None:
    """光标处若处于 `@` 文件查询中，返回 token；否则 None。"""
    body = str(text or "")
    pos = max(0, min(int(cursor), len(body)))
    line_start = body.rfind("\n", 0, pos) + 1
    segment = body[line_start:pos]
    at_at = segment.rfind("@")
    if at_at < 0:
        return None
    abs_at = line_start + at_at
    if abs_at > line_start and not body[abs_at - 1].isspace():
        return None
    query = body[abs_at + 1 : pos]
    if any(ch.isspace() for ch in query):
        return None
    return AtToken(start=abs_at, end=pos, query=query)


def list_project_entries(
    root: str | Path | None,
    *,
    max_files: int = 400,
) -> list[tuple[str, str]]:
    """返回 (显示名, 绝对路径) 列表；含顶层目录。"""
    base = normalize_root(root)
    if base is None:
        return []
    out: list[tuple[str, str]] = []
    try:
        for entry in sorted(base.iterdir(), key=lambda p: (not p.is_dir(), p.name.lower())):
            if entry.name.startswith(".") or entry.name in {
                "__pycache__",
                "node_modules",
                ".git",
            }:
                continue
            if entry.is_dir():
                rel = entry.name.replace("\\", "/") + "/"
                out.append((rel, str(entry.resolve())))
    except OSError:
        pass
    for rel in list_files(base, "**/*", max_files=max_files):
        try:
            abs_path = str((base / rel).resolve())
        except OSError:
            continue
        out.append((rel.replace("\\", "/"), abs_path))
    return out


def filter_project_entries(
    entries: list[tuple[str, str]], query: str, *, limit: int = 40
) -> list[tuple[str, str]]:
    q = str(query or "").strip().lower().replace("\\", "/")
    if not q:
        return list(entries[:limit])
    scored: list[tuple[int, tuple[str, str]]] = []
    for rel, abs_path in entries:
        blob = rel.lower()
        name = Path(rel.rstrip("/")).name.lower()
        if q in name:
            score = 0
        elif name.startswith(q):
            score = 1
        elif q in blob:
            score = 2 + blob.find(q)
        else:
            # 简单子序列模糊
            i = 0
            for ch in name:
                if i < len(q) and ch == q[i]:
                    i += 1
            if i < len(q):
                continue
            score = 100 + len(name)
        scored.append((score, (rel, abs_path)))
    scored.sort(key=lambda x: (x[0], x[1][0].lower()))
    return [item for _, item in scored[:limit]]


class ContextAtPopup(QFrame):
    """输入框上方的 @ 文件列表弹层。"""

    path_chosen = pyqtSignal(str)  # abs path
    dismissed = pyqtSignal()

    def __init__(self, parent: QWidget | None = None):
        super().__init__(parent, Qt.WindowType.Popup)
        self.setObjectName("TestMgmtContextAtPopup")
        self.setWindowFlags(
            Qt.WindowType.Popup
            | Qt.WindowType.FramelessWindowHint
            | Qt.WindowType.NoDropShadowWindowHint
        )
        self._entries: list[tuple[str, str]] = []

        root = QVBoxLayout(self)
        root.setContentsMargins(8, 8, 8, 8)
        root.setSpacing(6)

        self._header = QLabel("项目文件", self)
        self._header.setObjectName("TestMgmtContextAtHeader")
        root.addWidget(self._header)

        self._list = QListWidget(self)
        self._list.setObjectName("TestMgmtContextAtList")
        self._list.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self._list.setVerticalScrollMode(QListWidget.ScrollMode.ScrollPerPixel)
        self._list.itemClicked.connect(self._on_item_clicked)
        root.addWidget(self._list)

        self.setFixedWidth(420)
        self.setMinimumHeight(120)
        self.setMaximumHeight(320)
        self.apply_theme()

    def apply_theme(self) -> None:
        dark = is_app_dark()
        surface = tokens.color("surface-elevated", dark=dark)
        fg = text_primary()
        muted = text_muted()
        border = tokens.color("border", dark=dark)
        hover = tokens.state_layer_hover(dark=dark)
        self.setStyleSheet(
            f"""
            QFrame#TestMgmtContextAtPopup {{
                background: {surface};
                border: 1px solid {border};
                border-radius: 12px;
            }}
            QLabel#TestMgmtContextAtHeader {{
                color: {muted};
                font-size: 12px;
                font-weight: 600;
                padding: 2px 6px;
                background: transparent;
                border: none;
            }}
            QListWidget#TestMgmtContextAtList {{
                background: transparent;
                border: none;
                outline: none;
                color: {fg};
                font-size: 13px;
            }}
            QListWidget#TestMgmtContextAtList::item {{
                padding: 8px 10px;
                border-radius: 8px;
                margin: 1px 0;
            }}
            QListWidget#TestMgmtContextAtList::item:selected {{
                background: {hover};
            }}
            QListWidget#TestMgmtContextAtList::item:hover {{
                background: {hover};
            }}
            """
        )

    def set_entries(self, entries: list[tuple[str, str]], query: str = "") -> None:
        filtered = filter_project_entries(entries, query)
        self._entries = filtered
        self._header.setText(f"项目文件（{len(filtered)}）")
        self._list.clear()
        if not filtered:
            item = QListWidgetItem("无匹配文件（可继续输入过滤）")
            item.setFlags(Qt.ItemFlag.NoItemFlags)
            self._list.addItem(item)
            return
        for rel, abs_path in filtered:
            icon = "📁" if rel.endswith("/") else "📄"
            item = QListWidgetItem(f"{icon}  {rel}")
            item.setData(Qt.ItemDataRole.UserRole, abs_path)
            item.setToolTip(abs_path)
            self._list.addItem(item)
        self._list.setCurrentRow(0)

    def move_selection(self, delta: int) -> None:
        if self._list.count() <= 0:
            return
        row = self._list.currentRow()
        if row < 0:
            row = 0
        nxt = max(0, min(self._list.count() - 1, row + int(delta)))
        self._list.setCurrentRow(nxt)

    def accept_current(self) -> bool:
        item = self._list.currentItem()
        if item is None:
            return False
        path = str(item.data(Qt.ItemDataRole.UserRole) or "").strip()
        if not path:
            return False
        self.path_chosen.emit(path)
        self.hide()
        return True

    def _on_item_clicked(self, item: QListWidgetItem) -> None:
        path = str(item.data(Qt.ItemDataRole.UserRole) or "").strip()
        if not path:
            return
        self.path_chosen.emit(path)
        self.hide()

    def hideEvent(self, event) -> None:  # noqa: N802
        super().hideEvent(event)
        self.dismissed.emit()

    def keyPressEvent(self, event: QKeyEvent) -> None:  # noqa: N802
        key = event.key()
        if key in (Qt.Key.Key_Return, Qt.Key.Key_Enter):
            if self.accept_current():
                event.accept()
                return
        if key == Qt.Key.Key_Escape:
            self.hide()
            event.accept()
            return
        if key == Qt.Key.Key_Up:
            self.move_selection(-1)
            event.accept()
            return
        if key == Qt.Key.Key_Down:
            self.move_selection(1)
            event.accept()
            return
        super().keyPressEvent(event)
