from __future__ import annotations

from typing import Any

from PyQt6.QtCore import QPoint, QSize, Qt, pyqtSignal
from PyQt6.QtWidgets import (
    QFrame,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QVBoxLayout,
    QWidget,
)

from components.alm.ui.cursor_helper import apply_pointer_cursor
from components.alm.ui.member_avatar import MemberAvatarLabel, format_member_search_row
from components.alm.theme_bridge.component_styles import assignee_picker_popup_stylesheet
from components.common.rounded_popup_shell import RoundedPopupShellMixin


def format_assignee_picker_display(record: dict[str, Any]) -> str:
    name = str(record.get("name", "")).strip()
    key = str(record.get("key", "")).strip()
    email = str(record.get("email", "")).strip()
    primary = format_member_search_row(name, key) if name else ""
    if email:
        return f"{primary} {email}".strip() if primary else email
    return primary or name


class _AssigneePickerRowWidget(QWidget):
    def __init__(self, record: dict[str, Any], parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setAutoFillBackground(False)
        self.setStyleSheet("background: transparent;")
        layout = QHBoxLayout(self)
        layout.setContentsMargins(8, 2, 8, 2)
        layout.setSpacing(8)

        name = str(record.get("name", "")).strip()
        key = str(record.get("key", "")).strip()
        email = str(record.get("email", "")).strip()
        avatar_name = format_member_search_row(name, key) or name
        layout.addWidget(MemberAvatarLabel(avatar_name, size=22), 0, Qt.AlignmentFlag.AlignVCenter)

        text_wrap = QVBoxLayout()
        text_wrap.setContentsMargins(0, 0, 0, 0)
        text_wrap.setSpacing(0)
        primary = QLabel(format_member_search_row(name, key) or name)
        primary.setObjectName("AssigneeMemberPickerMemberPrimary")
        text_wrap.addWidget(primary)
        if email:
            secondary = QLabel(email)
            secondary.setObjectName("AssigneeMemberPickerMemberSecondary")
            text_wrap.addWidget(secondary)
        layout.addLayout(text_wrap, 1)


class AssigneeMemberPickerPopup(RoundedPopupShellMixin, QFrame):
    """工作项负责人选择弹层：搜索框 + 成员列表。"""

    member_selected = pyqtSignal(dict)
    search_requested = pyqtSignal(str)

    POPUP_WIDTH = 300
    ROW_HEIGHT = 38
    ROW_HEIGHT_WITH_EMAIL = 44
    MAX_VISIBLE_ROWS = 7
    _active_instances: list["AssigneeMemberPickerPopup"] = []

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent, Qt.WindowType.Popup | Qt.WindowType.FramelessWindowHint)
        self.setObjectName("AssigneeMemberPickerPopup")
        self._init_rounded_shell()
        self._anchor_rect = None
        AssigneeMemberPickerPopup._active_instances.append(self)
        self.destroyed.connect(self._on_destroyed)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(6, 6, 6, 6)
        layout.setSpacing(4)

        search_box = QFrame(self)
        search_box.setObjectName("AssigneeMemberPickerSearchBox")
        search_box.setFixedHeight(32)
        search_layout = QHBoxLayout(search_box)
        search_layout.setContentsMargins(8, 0, 8, 0)
        search_layout.setSpacing(0)

        self._search_input = QLineEdit(search_box)
        self._search_input.setObjectName("AssigneeMemberPickerSearchInput")
        self._search_input.setPlaceholderText("搜索成员")
        self._search_input.textChanged.connect(self.search_requested.emit)
        search_layout.addWidget(self._search_input, 1)
        layout.addWidget(search_box)

        self._list = QListWidget(self)
        self._list.setFrameShape(QFrame.Shape.NoFrame)
        self._list.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self._list.setVerticalScrollMode(QListWidget.ScrollMode.ScrollPerPixel)
        apply_pointer_cursor(self._list)
        self._list.itemClicked.connect(self._handle_item_clicked)
        from components.scrollbar_helper import install_custom_scrollbars

        install_custom_scrollbars(self._list)
        layout.addWidget(self._list, 1)

        self.apply_theme()

    @classmethod
    def instances(cls) -> list["AssigneeMemberPickerPopup"]:
        return [item for item in cls._active_instances if item is not None]

    def _on_destroyed(self, *_args) -> None:
        try:
            AssigneeMemberPickerPopup._active_instances.remove(self)
        except ValueError:
            pass

    def apply_theme(self) -> None:
        self.setStyleSheet(assignee_picker_popup_stylesheet())
        self.invalidate_rounded_shell()

    def clear_results(self) -> None:
        self._list.clear()

    def hide_popup(self) -> None:
        self.hide()

    def focus_search(self) -> None:
        self._search_input.setFocus()
        self._search_input.selectAll()

    def set_search_text(self, text: str) -> None:
        self._search_input.blockSignals(True)
        try:
            self._search_input.setText(str(text or ""))
        finally:
            self._search_input.blockSignals(False)

    def set_results(self, rows: list[dict[str, Any]]) -> None:
        self._list.clear()
        row_heights: list[int] = []
        for row in rows:
            if not isinstance(row, dict):
                continue
            record = {
                "name": str(row.get("name", "")).strip(),
                "key": str(row.get("key", "")).strip(),
                "uuid": str(row.get("uuid", "")).strip(),
                "email": str(row.get("email", "")).strip(),
            }
            if not record["name"]:
                continue
            if not record.get("display"):
                record["display"] = format_assignee_picker_display(record)
            item = QListWidgetItem()
            item.setFlags(Qt.ItemFlag.ItemIsEnabled | Qt.ItemFlag.ItemIsSelectable)
            item.setData(Qt.ItemDataRole.UserRole, record)
            row_widget = _AssigneePickerRowWidget(record)
            row_widget.setAutoFillBackground(False)
            apply_pointer_cursor(row_widget, recursive=True)
            row_height = self.ROW_HEIGHT_WITH_EMAIL if record.get("email") else self.ROW_HEIGHT
            hint = row_widget.sizeHint()
            if hint.height() < row_height:
                hint = QSize(max(hint.width(), self.POPUP_WIDTH - 12), row_height)
            item.setSizeHint(hint)
            self._list.addItem(item)
            self._list.setItemWidget(item, row_widget)
            row_heights.append(row_height)

        if self._list.count() <= self.MAX_VISIBLE_ROWS:
            self._list.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        else:
            self._list.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAsNeeded)

        visible_count = max(1, min(self._list.count(), self.MAX_VISIBLE_ROWS))
        if row_heights:
            list_height = sum(row_heights[:visible_count]) + max(0, visible_count - 1) * 2 + 4
        else:
            list_height = self.ROW_HEIGHT + 4
        search_height = 32
        chrome = 12
        pad = self.shell_shadow_pad()
        self.setFixedSize(
            self.POPUP_WIDTH + pad * 2,
            search_height + list_height + chrome + pad * 2,
        )
        self._reposition()

    def show_below_cell(self, global_rect) -> None:
        self._anchor_rect = global_rect
        self._reposition()
        self.show()
        self.raise_()
        self.focus_search()

    def _reposition(self) -> None:
        if self._anchor_rect is None:
            return
        pad = self.shell_shadow_pad()
        rect = self._anchor_rect
        x = rect.left() - pad
        y = rect.bottom() + 2 - pad
        self.move(QPoint(x, y))

    def _handle_item_clicked(self, item: QListWidgetItem) -> None:
        record = item.data(Qt.ItemDataRole.UserRole)
        if isinstance(record, dict) and str(record.get("name", "")).strip():
            self.member_selected.emit(record)
        self.hide_popup()
