"""测试管理输入框：`/` 唤起 Skill 选择弹层。"""

from __future__ import annotations

from dataclasses import dataclass

from PyQt6.QtCore import Qt, pyqtSignal
from PyQt6.QtGui import QKeyEvent
from PyQt6.QtWidgets import (
    QFrame,
    QHBoxLayout,
    QLabel,
    QListWidget,
    QListWidgetItem,
    QToolButton,
    QVBoxLayout,
    QWidget,
)

from components.test_mgmt.test_mgmt_skill_registry import SkillSpec, short_description
from utils import design_tokens as tokens
from utils.theme_palette import is_app_dark, text_muted, text_primary


@dataclass
class SlashToken:
    """输入框中当前激活的 /query 片段。"""

    start: int
    end: int
    query: str


def find_active_slash_token(text: str, cursor: int) -> SlashToken | None:
    """光标处若处于 `/` 技能查询中，返回 token；否则 None。"""
    body = str(text or "")
    pos = max(0, min(int(cursor), len(body)))
    # 向前找本行起点
    line_start = body.rfind("\n", 0, pos) + 1
    segment = body[line_start:pos]
    slash_at = segment.rfind("/")
    if slash_at < 0:
        return None
    abs_slash = line_start + slash_at
    # `/` 须在行首或空白后
    if abs_slash > line_start and not body[abs_slash - 1].isspace():
        return None
    query = body[abs_slash + 1 : pos]
    # 查询中不允许空白（空格结束 slash 模式）
    if any(ch.isspace() for ch in query):
        return None
    return SlashToken(start=abs_slash, end=pos, query=query)


def filter_skills(skills: list[SkillSpec], query: str) -> list[SkillSpec]:
    q = str(query or "").strip().lower()
    if not q:
        return list(skills)
    matched: list[SkillSpec] = []
    for spec in skills:
        blob = f"{spec.id} {spec.name} {spec.description}".lower()
        if q in blob:
            matched.append(spec)
    return matched


class SkillSlashPopup(QFrame):
    """输入框上方的 Skill 列表弹层。"""

    skill_chosen = pyqtSignal(str)
    dismissed = pyqtSignal()

    def __init__(self, parent: QWidget | None = None):
        super().__init__(parent, Qt.WindowType.Popup)
        self.setObjectName("TestMgmtSkillSlashPopup")
        self.setWindowFlags(
            Qt.WindowType.Popup
            | Qt.WindowType.FramelessWindowHint
            | Qt.WindowType.NoDropShadowWindowHint
        )
        self._skills: list[SkillSpec] = []

        root = QVBoxLayout(self)
        root.setContentsMargins(8, 8, 8, 8)
        root.setSpacing(6)

        self._header = QLabel("技能", self)
        self._header.setObjectName("TestMgmtSkillSlashHeader")
        root.addWidget(self._header)

        self._list = QListWidget(self)
        self._list.setObjectName("TestMgmtSkillSlashList")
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
            QFrame#TestMgmtSkillSlashPopup {{
                background: {surface};
                border: 1px solid {border};
                border-radius: 12px;
            }}
            QLabel#TestMgmtSkillSlashHeader {{
                color: {muted};
                font-size: 12px;
                font-weight: 600;
                padding: 2px 6px;
                background: transparent;
                border: none;
            }}
            QListWidget#TestMgmtSkillSlashList {{
                background: transparent;
                border: none;
                outline: none;
                color: {fg};
                font-size: 13px;
            }}
            QListWidget#TestMgmtSkillSlashList::item {{
                padding: 8px 10px;
                border-radius: 8px;
                margin: 1px 0;
            }}
            QListWidget#TestMgmtSkillSlashList::item:selected {{
                background: {hover};
            }}
            QListWidget#TestMgmtSkillSlashList::item:hover {{
                background: {hover};
            }}
            """
        )

    def set_skills(self, skills: list[SkillSpec], query: str = "") -> None:
        filtered = filter_skills(skills, query)
        self._skills = filtered
        self._header.setText(f"技能（{len(filtered)}）")
        self._list.clear()
        if not filtered:
            item = QListWidgetItem("无匹配技能")
            item.setFlags(Qt.ItemFlag.NoItemFlags)
            self._list.addItem(item)
            return
        for spec in filtered:
            desc = short_description(spec.description, 48)
            label = f"✦  {spec.name}"
            if desc:
                label = f"✦  {spec.name}    {desc}"
            item = QListWidgetItem(label)
            item.setData(Qt.ItemDataRole.UserRole, spec.id)
            item.setToolTip(spec.description or spec.name)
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
        skill_id = str(item.data(Qt.ItemDataRole.UserRole) or "").strip()
        if not skill_id:
            return False
        self.skill_chosen.emit(skill_id)
        self.hide()
        return True

    def _on_item_clicked(self, item: QListWidgetItem) -> None:
        skill_id = str(item.data(Qt.ItemDataRole.UserRole) or "").strip()
        if not skill_id:
            return
        self.skill_chosen.emit(skill_id)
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


class SkillInlineChip(QFrame):
    """嵌入输入框内的 Skill 胶囊（文字从胶囊右侧继续输入）。"""

    clear_requested = pyqtSignal()

    def __init__(self, parent: QWidget | None = None):
        super().__init__(parent)
        self.setObjectName("TestMgmtSkillInInputChip")
        layout = QHBoxLayout(self)
        layout.setContentsMargins(8, 2, 2, 2)
        layout.setSpacing(4)

        self._icon = QLabel("✦", self)
        self._icon.setObjectName("TestMgmtSkillInInputIcon")
        self._name = QLabel("", self)
        self._name.setObjectName("TestMgmtSkillInInputName")
        self._close = QToolButton(self)
        self._close.setObjectName("TestMgmtSkillInInputClose")
        self._close.setText("×")
        self._close.setCursor(Qt.CursorShape.PointingHandCursor)
        self._close.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self._close.setToolTip("移除 Skill")
        self._close.clicked.connect(self.clear_requested.emit)

        layout.addWidget(self._icon)
        layout.addWidget(self._name)
        layout.addWidget(self._close)
        self.setFixedHeight(26)
        self.hide()
        self._skill_id = ""

    def set_skill(self, skill_id: str | None) -> None:
        value = str(skill_id or "").strip()
        self._skill_id = value
        if not value:
            self.hide()
            self._name.setText("")
            return
        self._name.setText(value)
        self.setToolTip(f"已调用 Skill：{value}")
        self.adjustSize()
        self.show()
        self.raise_()

    def is_active(self) -> bool:
        return bool(self._skill_id)
