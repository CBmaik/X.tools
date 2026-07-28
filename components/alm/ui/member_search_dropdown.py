from __future__ import annotations

from typing import Any

from PyQt6.QtCore import QPoint, QSize, Qt, pyqtSignal
from PyQt6.QtWidgets import QFrame, QLabel, QListWidget, QListWidgetItem, QVBoxLayout, QWidget

from components.alm.theme_bridge.component_styles import (
    member_dropdown_row_text_style,
    member_dropdown_stylesheet,
)
from components.common.rounded_popup_shell import RoundedPopupShellMixin

from .cursor_helper import apply_pointer_cursor
from .member_avatar import (
    MemberNameWidget,
    format_member_search_row,
    member_search_display_text,
    member_search_selection_name,
)


class MemberSearchDropdown(RoundedPopupShellMixin, QFrame):
    member_selected = pyqtSignal(dict)

    ROW_HEIGHT = 36
    MAX_VISIBLE_ROWS = 6
    _active_instances: list["MemberSearchDropdown"] = []

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent, Qt.WindowType.Popup | Qt.WindowType.FramelessWindowHint)
        self.setObjectName("MemberDropdown")
        self._init_rounded_shell()
        self._anchor: QWidget | None = None
        MemberSearchDropdown._active_instances.append(self)
        self.destroyed.connect(self._on_destroyed)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)

        self._list = QListWidget(self)
        self._list.setFrameShape(QFrame.Shape.NoFrame)
        self._list.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self._list.setVerticalScrollMode(QListWidget.ScrollMode.ScrollPerPixel)
        apply_pointer_cursor(self._list)
        self._list.itemClicked.connect(self._handle_item_clicked)
        from components.scrollbar_helper import install_custom_scrollbars

        install_custom_scrollbars(self._list)
        layout.addWidget(self._list)
        self.apply_theme()

    @classmethod
    def instances(cls) -> list["MemberSearchDropdown"]:
        return [item for item in cls._active_instances if item is not None]

    def _on_destroyed(self, *_args) -> None:
        try:
            MemberSearchDropdown._active_instances.remove(self)
        except ValueError:
            pass

    def apply_theme(self) -> None:
        self.setStyleSheet(member_dropdown_stylesheet())
        self.invalidate_rounded_shell()
        text_style = member_dropdown_row_text_style()
        for index in range(self._list.count()):
            item = self._list.item(index)
            if item is None:
                continue
            widget = self._list.itemWidget(item)
            if widget is not None:
                for label in widget.findChildren(QLabel):
                    label.setStyleSheet(text_style)

    def set_anchor(self, anchor: QWidget) -> None:
        self._anchor = anchor

    def clear_results(self) -> None:
        self._list.clear()

    def hide_popup(self) -> None:
        self.hide()

    def set_results(self, rows: list[str] | list[dict[str, Any]]) -> None:
        self._list.clear()
        item_width = max(220, (self._anchor.width() if self._anchor else 0) - 8)
        text_style = member_dropdown_row_text_style()
        for row in rows:
            if isinstance(row, dict):
                record = {
                    "name": str(row.get("name", "")).strip(),
                    "key": str(row.get("key", "")).strip(),
                    "uuid": str(row.get("uuid", "")).strip(),
                }
                kind = str(row.get("kind", "")).strip()
                if kind:
                    record["kind"] = kind
                display_text = str(row.get("display", "")).strip() or member_search_display_text(
                    format_member_search_row(record["name"], record["key"], record["uuid"])
                )
            else:
                display_text = member_search_display_text(str(row))
                record = {
                    "name": member_search_selection_name(str(row)),
                    "key": "",
                    "uuid": "",
                }
            if not record["name"]:
                continue
            item = QListWidgetItem()
            item.setFlags(Qt.ItemFlag.ItemIsEnabled | Qt.ItemFlag.ItemIsSelectable)
            item.setData(Qt.ItemDataRole.UserRole, record)
            row_widget = MemberNameWidget(
                display_text,
                avatar_size=22,
                text_style=text_style,
                cell_margins=(10, 4, 10, 4),
            )
            row_widget.setAutoFillBackground(False)
            apply_pointer_cursor(row_widget, recursive=True)
            hint = row_widget.sizeHint()
            if hint.height() < self.ROW_HEIGHT:
                hint = QSize(max(hint.width(), item_width), self.ROW_HEIGHT)
            item.setSizeHint(hint)
            self._list.addItem(item)
            self._list.setItemWidget(item, row_widget)

        if self._list.count() <= self.MAX_VISIBLE_ROWS:
            self._list.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        else:
            self._list.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAsNeeded)

        visible_rows = max(1, min(self._list.count(), self.MAX_VISIBLE_ROWS))
        pad = self.shell_shadow_pad()
        self.setFixedHeight(visible_rows * self.ROW_HEIGHT + 8 + pad * 2)
        if self._anchor is not None:
            self.setFixedWidth(self._anchor.width() + pad * 2)
        self._show_below_anchor()

    def _show_below_anchor(self) -> None:
        if self._anchor is None:
            self.hide()
            return
        pad = self.shell_shadow_pad()
        global_pos = self._anchor.mapToGlobal(
            QPoint(-pad, self._anchor.height() + 2 - pad)
        )
        self.move(global_pos)
        self.show()
        self.raise_()

    def _handle_item_clicked(self, item: QListWidgetItem) -> None:
        record = item.data(Qt.ItemDataRole.UserRole)
        if isinstance(record, dict) and str(record.get("name", "")).strip():
            self.member_selected.emit(record)
        self.hide_popup()
