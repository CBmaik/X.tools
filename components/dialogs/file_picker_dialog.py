"""自定义文件选择弹窗（替代系统 QFileDialog）。"""

from __future__ import annotations

import os

from PyQt6.QtCore import Qt
from PyQt6.QtWidgets import (
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QPushButton,
)

from components.dialogs.base_dialog import ModalDialog
from components.dialogs.dialog_chrome import wrap_dialog_content
from utils.style_manager import global_style_manager


class FilePickerDialog(ModalDialog):
    """项目风格文件选择器。"""

    def __init__(
        self,
        parent,
        *,
        title: str,
        start_dir: str,
        name_filter: str = "All Files (*.*)",
        save_mode: bool = False,
        default_name: str = "",
        multi: bool = False,
    ):
        super().__init__(parent)
        self.setModal(True)
        self._save_mode = save_mode
        self._multi = multi
        self._selected_paths: list[str] = []
        self._extensions = self._parse_filter(name_filter)
        self._current_dir = start_dir if os.path.isdir(start_dir) else os.path.dirname(start_dir) or os.getcwd()

        body_layout = wrap_dialog_content(self, title)
        body_layout.setContentsMargins(16, 12, 16, 16)
        body_layout.setSpacing(12)

        path_row = QHBoxLayout()
        self._path_label = QLabel("当前目录", self)
        path_row.addWidget(self._path_label)
        body_layout.addLayout(path_row)

        self._path_edit = QLineEdit(self._current_dir, self)
        self._path_edit.setReadOnly(True)
        body_layout.addWidget(self._path_edit)

        nav_row = QHBoxLayout()
        self._up_btn = QPushButton("上级目录", self)
        self._up_btn.clicked.connect(self._go_up)
        nav_row.addWidget(self._up_btn)
        nav_row.addStretch(1)
        body_layout.addLayout(nav_row)

        self._file_list = QListWidget(self)
        if multi and not save_mode:
            self._file_list.setSelectionMode(QListWidget.SelectionMode.ExtendedSelection)
        else:
            self._file_list.setSelectionMode(QListWidget.SelectionMode.SingleSelection)
        self._file_list.itemDoubleClicked.connect(self._on_item_activated)
        from components.scrollbar_helper import install_custom_scrollbars

        install_custom_scrollbars(self._file_list)
        body_layout.addWidget(self._file_list, 1)

        if save_mode:
            name_row = QHBoxLayout()
            name_row.addWidget(QLabel("文件名", self))
            self._name_edit = QLineEdit(default_name, self)
            name_row.addWidget(self._name_edit, 1)
            body_layout.addLayout(name_row)
        else:
            self._name_edit = None

        btn_row = QHBoxLayout()
        btn_row.addStretch(1)
        cancel_btn = QPushButton("取消", self)
        cancel_btn.clicked.connect(self.reject)
        btn_row.addWidget(cancel_btn)
        ok_btn = QPushButton("保存" if save_mode else "打开", self)
        ok_btn.clicked.connect(self._accept_selection)
        btn_row.addWidget(ok_btn)
        body_layout.addLayout(btn_row)

        self._cancel_btn = cancel_btn
        self._ok_btn = ok_btn
        self.apply_theme()
        self._refresh_listing()
        self.setMinimumSize(520, 420)

    @staticmethod
    def _parse_filter(name_filter: str) -> tuple[str, ...]:
        exts: list[str] = []
        for part in name_filter.split(";;"):
            if "(" in part and ")" in part:
                inside = part.split("(", 1)[1].rsplit(")", 1)[0]
                for token in inside.split():
                    if token.startswith("*."):
                        exts.append(token[2:].lower())
        return tuple(exts) if exts else ("",)

    def apply_theme(self) -> None:
        sm = global_style_manager
        shell = sm.get_style("app_dialog", "shell")
        if shell:
            self.setStyleSheet(shell)
        if hasattr(self, "_chrome_header"):
            self._chrome_header.apply_theme()
        for widget, key in (
            (self._path_label, "path_label"),
            (self._path_edit, "path_input"),
            (self._file_list, "file_list"),
            (self._up_btn, "nav_button"),
            (self._cancel_btn, "secondary_button"),
            (self._ok_btn, "primary_button"),
        ):
            style = sm.get_style("app_dialog", key)
            if style:
                widget.setStyleSheet(style)

    def _refresh_listing(self) -> None:
        self._path_edit.setText(self._current_dir)
        self._file_list.clear()
        try:
            entries = sorted(os.listdir(self._current_dir))
        except OSError:
            entries = []
        for name in entries:
            full = os.path.join(self._current_dir, name)
            if os.path.isdir(full):
                item = QListWidgetItem(f"[目录] {name}")
                item.setData(Qt.ItemDataRole.UserRole, full)
                item.setData(Qt.ItemDataRole.UserRole + 1, "dir")
                self._file_list.addItem(item)
        for name in entries:
            full = os.path.join(self._current_dir, name)
            if not os.path.isfile(full):
                continue
            if self._extensions and self._extensions != ("",):
                ext = os.path.splitext(name)[1].lstrip(".").lower()
                if ext and ext not in self._extensions:
                    continue
            item = QListWidgetItem(name)
            item.setData(Qt.ItemDataRole.UserRole, full)
            item.setData(Qt.ItemDataRole.UserRole + 1, "file")
            self._file_list.addItem(item)

    def _go_up(self) -> None:
        parent = os.path.dirname(self._current_dir.rstrip("\\/"))
        if parent and parent != self._current_dir:
            self._current_dir = parent
            self._refresh_listing()

    def _on_item_activated(self, item: QListWidgetItem) -> None:
        kind = item.data(Qt.ItemDataRole.UserRole + 1)
        path = item.data(Qt.ItemDataRole.UserRole)
        if kind == "dir" and path:
            self._current_dir = path
            self._refresh_listing()
            return
        if not self._save_mode:
            self._accept_selection()

    def _accept_selection(self) -> None:
        if self._save_mode:
            name = (self._name_edit.text() if self._name_edit else "").strip()
            if not name:
                return
            self._selected_paths = [os.path.join(self._current_dir, name)]
            self.accept()
            return
        paths = []
        for item in self._file_list.selectedItems():
            if item.data(Qt.ItemDataRole.UserRole + 1) == "file":
                paths.append(item.data(Qt.ItemDataRole.UserRole))
        if not paths:
            return
        self._selected_paths = paths
        self.accept()

    @classmethod
    def get_save_file_name(
        cls,
        parent,
        title: str,
        start_path: str,
        name_filter: str,
    ) -> tuple[str, str]:
        start_dir = os.path.dirname(start_path) or os.getcwd()
        default_name = os.path.basename(start_path)
        dlg = cls(
            parent,
            title=title,
            start_dir=start_dir,
            name_filter=name_filter,
            save_mode=True,
            default_name=default_name,
        )
        if dlg.exec() != ModalDialog.DialogCode.Accepted:
            return "", ""
        return dlg._selected_paths[0], name_filter

    @classmethod
    def get_open_file_names(
        cls,
        parent,
        title: str,
        start_dir: str,
        name_filter: str,
    ) -> tuple[list[str], str]:
        dlg = cls(
            parent,
            title=title,
            start_dir=start_dir,
            name_filter=name_filter,
            multi=True,
        )
        if dlg.exec() != ModalDialog.DialogCode.Accepted:
            return [], ""
        return dlg._selected_paths, name_filter
