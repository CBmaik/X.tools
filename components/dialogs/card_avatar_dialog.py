"""设备卡片头像选择：内置图库 + 拖放/粘贴自定义图 + 恢复默认。"""

from __future__ import annotations

import os
import tempfile

from PyQt6.QtCore import Qt, QUrl, pyqtSignal
from PyQt6.QtGui import QEnterEvent, QImage, QKeySequence, QShortcut
from PyQt6.QtWidgets import (
    QApplication,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from components.dialogs.base_dialog import ModalDialog
from components.dialogs.dialog_chrome import DialogHeaderBar, install_dialog_chrome
from utils.card_avatar_pixmap import load_avatar_pixmap
from utils.card_avatar_store import (
    builtin_path,
    builtin_picker_ids,
    get_card_avatar,
    resolve_avatar_image_path,
    save_custom_avatar,
    set_card_avatar,
    validate_upload_file,
)
from utils.design_tokens import color, radius
from utils.style_manager import global_style_manager
from utils.theme_palette import is_app_dark

_ALLOWED_EXT = {".png", ".jpg", ".jpeg", ".webp"}


def _hand(btn: QPushButton) -> QPushButton:
    btn.setCursor(Qt.CursorShape.PointingHandCursor)
    btn.setFocusPolicy(Qt.FocusPolicy.NoFocus)
    return btn


def _local_image_path_from_url(url: QUrl) -> str:
    if not url.isLocalFile():
        return ""
    path = url.toLocalFile()
    if not path or not os.path.isfile(path):
        return ""
    if os.path.splitext(path)[1].lower() not in _ALLOWED_EXT:
        return ""
    return path


class _AvatarTile(QLabel):
    """可选中的内置头像格子。"""

    clicked = pyqtSignal(str)

    TILE = 64
    # 接近格子尺寸，留边给 2px 选中描边；缩放由 load_avatar_pixmap contain+trim
    ICON = 60

    def __init__(self, avatar_id: str, parent=None):
        super().__init__(parent)
        self.avatar_id = avatar_id
        self._selected = False
        self._hovered = False
        self.setFixedSize(self.TILE, self.TILE)
        self.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setPixmap(load_avatar_pixmap(builtin_path(avatar_id), size=self.ICON, radius=10))
        self._apply_chrome()

    def set_selected(self, selected: bool) -> None:
        self._selected = bool(selected)
        self._apply_chrome()

    def enterEvent(self, event: QEnterEvent) -> None:
        self._hovered = True
        self._apply_chrome()
        super().enterEvent(event)

    def leaveEvent(self, event) -> None:
        self._hovered = False
        self._apply_chrome()
        super().leaveEvent(event)

    def _apply_chrome(self) -> None:
        dark = is_app_dark()
        r = radius("md")
        bg = color("input-bg", dark=dark)
        if self._selected:
            border = color("primary", dark=dark)
            width = 2
            bg = color("focus-ring-bg", dark=dark)
        elif self._hovered:
            border = color("primary", dark=dark)
            width = 1
            bg = color("input-bg-hover", dark=dark)
        else:
            border = color("border", dark=dark) if dark else color("border-subtle", dark=False)
            if border == "transparent":
                border = "#D5DEDE"
            width = 1
        self.setStyleSheet(
            f"QLabel {{"
            f" border: {width}px solid {border};"
            f" border-radius: {r + 2}px;"
            f" background: {bg};"
            f"}}"
        )

    def mousePressEvent(self, event):
        if event.button() == Qt.MouseButton.LeftButton:
            self.clicked.emit(self.avatar_id)
            event.accept()
            return
        super().mousePressEvent(event)


class _DropZone(QLabel):
    """拖放 / 粘贴图片区域。"""

    file_dropped = pyqtSignal(str)
    paste_requested = pyqtSignal()

    def __init__(self, parent=None):
        super().__init__(parent)
        self._active = False
        self.setAcceptDrops(True)
        self.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.setMinimumHeight(56)
        self.setWordWrap(True)
        self.setText("拖动图片到此处，或 Ctrl+V 粘贴")
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setFocusPolicy(Qt.FocusPolicy.ClickFocus)
        self._apply_chrome()

    def set_active(self, active: bool) -> None:
        self._active = bool(active)
        self._apply_chrome()

    def _apply_chrome(self) -> None:
        dark = is_app_dark()
        r = radius("md")
        primary = color("primary", dark=dark)
        muted = color("muted", dark=dark)
        border = primary if self._active else (
            color("border", dark=dark) if dark else color("border-subtle", dark=False)
        )
        if border == "transparent":
            border = "#D5DEDE"
        bg = color("focus-ring-bg", dark=dark) if self._active else color("input-bg", dark=dark)
        self.setStyleSheet(
            f"QLabel {{"
            f" border: 1px dashed {border};"
            f" border-radius: {r + 2}px;"
            f" background: {bg};"
            f" color: {muted if not self._active else primary};"
            f" font-size: 13px;"
            f" padding: 12px 14px;"
            f"}}"
        )

    def dragEnterEvent(self, event) -> None:
        if self._first_image_path(event.mimeData()):
            event.acceptProposedAction()
            self.set_active(True)
            return
        event.ignore()

    def dragLeaveEvent(self, event) -> None:
        self.set_active(False)
        super().dragLeaveEvent(event)

    def dropEvent(self, event) -> None:
        self.set_active(False)
        path = self._first_image_path(event.mimeData())
        if path:
            self.file_dropped.emit(path)
            event.acceptProposedAction()
            return
        event.ignore()

    def mousePressEvent(self, event) -> None:
        if event.button() == Qt.MouseButton.LeftButton:
            self.setFocus(Qt.FocusReason.MouseFocusReason)
            event.accept()
            return
        super().mousePressEvent(event)

    def keyPressEvent(self, event) -> None:
        if event.matches(QKeySequence.StandardKey.Paste):
            self.paste_requested.emit()
            event.accept()
            return
        super().keyPressEvent(event)

    @staticmethod
    def _first_image_path(mime) -> str:
        if mime is None:
            return ""
        if mime.hasUrls():
            for url in mime.urls():
                path = _local_image_path_from_url(url)
                if path:
                    return path
        return ""


class CardAvatarDialog(ModalDialog):
    """选择设备卡片头像。"""

    avatar_chosen = pyqtSignal(str, str)

    def __init__(
        self,
        parent=None,
        *,
        tab_title: str,
        file_name: str,
    ):
        super().__init__(parent)
        self.setModal(True)
        self.setWindowTitle("更换图标")
        self.setAcceptDrops(True)
        self._tab_title = tab_title or ""
        self._file_name = file_name or ""
        self._pending_source = "default"
        self._pending_value = ""
        self._tiles: dict[str, _AvatarTile] = {}
        self._temp_paths: list[str] = []

        current = get_card_avatar(self._tab_title, self._file_name)
        self._pending_source = current.get("source", "default")
        self._pending_value = current.get("value", "")

        sm = global_style_manager
        shell = sm.get_style("app_dialog", "shell")
        if shell:
            self.setStyleSheet(shell)

        main_layout = QVBoxLayout(self)
        main_layout.setSpacing(0)
        main_layout.setContentsMargins(0, 0, 0, 0)
        install_dialog_chrome(self, main_layout, "更换图标", apply_shell=False)
        self._chrome_header = DialogHeaderBar("更换图标", self, show_close=True)
        main_layout.addWidget(self._chrome_header)

        body = QWidget(self)
        body.setObjectName("DialogChromeBody")
        body_layout = QVBoxLayout(body)
        body_layout.setContentsMargins(18, 14, 18, 16)
        body_layout.setSpacing(14)
        main_layout.addWidget(body, 1)

        self.setFixedWidth(480)

        preview_row = QHBoxLayout()
        preview_row.setSpacing(14)
        self._preview = QLabel(body)
        self._preview.setFixedSize(72, 72)
        self._preview.setAlignment(Qt.AlignmentFlag.AlignCenter)
        preview_row.addWidget(self._preview, 0, Qt.AlignmentFlag.AlignVCenter)

        text_col = QVBoxLayout()
        text_col.setSpacing(4)
        text_col.setContentsMargins(0, 0, 0, 0)
        self._hint_title = QLabel("选择设备图标", body)
        self._hint = QLabel("挑选内置图标，或拖入 / 粘贴自定义图片", body)
        self._hint.setWordWrap(True)
        text_col.addWidget(self._hint_title)
        text_col.addWidget(self._hint)
        text_col.addStretch(1)
        preview_row.addLayout(text_col, 1)
        body_layout.addLayout(preview_row)

        self._section = QLabel("内置图标", body)
        body_layout.addWidget(self._section)

        grid_host = QWidget(body)
        grid = QGridLayout(grid_host)
        grid.setContentsMargins(0, 0, 0, 0)
        grid.setHorizontalSpacing(12)
        grid.setVerticalSpacing(12)
        for i, aid in enumerate(builtin_picker_ids()):
            tile = _AvatarTile(aid, grid_host)
            tile.clicked.connect(self._on_builtin_clicked)
            self._tiles[aid] = tile
            grid.addWidget(tile, i // 4, i % 4)
        body_layout.addWidget(grid_host)

        self._drop_zone = _DropZone(body)
        self._drop_zone.file_dropped.connect(self._apply_image_path)
        self._drop_zone.paste_requested.connect(self._apply_clipboard)
        body_layout.addWidget(self._drop_zone)

        action_row = QHBoxLayout()
        action_row.setContentsMargins(0, 0, 0, 0)
        self._default_btn = _hand(QPushButton("使用默认", body))
        self._default_btn.setFixedHeight(32)
        self._default_btn.clicked.connect(self._on_use_default)
        action_row.addWidget(self._default_btn)
        action_row.addStretch(1)
        body_layout.addLayout(action_row)

        self._error_label = QLabel("", body)
        self._error_label.hide()
        body_layout.addWidget(self._error_label)

        btn_row = QHBoxLayout()
        btn_row.setSpacing(10)
        btn_row.addStretch(1)
        self._cancel_btn = _hand(QPushButton("取消", body))
        self._cancel_btn.setFixedHeight(36)
        self._cancel_btn.setMinimumWidth(88)
        self._cancel_btn.clicked.connect(self.reject)
        self._ok_btn = _hand(QPushButton("确定", body))
        self._ok_btn.setFixedHeight(36)
        self._ok_btn.setMinimumWidth(96)
        self._ok_btn.setObjectName("PrimaryButton")
        self._ok_btn.clicked.connect(self._on_accept)
        btn_row.addWidget(self._cancel_btn)
        btn_row.addWidget(self._ok_btn)
        body_layout.addLayout(btn_row)

        paste_shortcut = QShortcut(QKeySequence.StandardKey.Paste, self)
        paste_shortcut.activated.connect(self._apply_clipboard)

        self.apply_theme()
        self._refresh_selection_ui()
        self._refresh_preview()
        self.adjustSize()
        self.center_in_parent()

    def showEvent(self, event) -> None:
        self.apply_theme()
        super().showEvent(event)

    def closeEvent(self, event) -> None:
        self._cleanup_temps()
        super().closeEvent(event)

    def reject(self) -> None:
        self._cleanup_temps()
        super().reject()

    def dragEnterEvent(self, event) -> None:
        if _DropZone._first_image_path(event.mimeData()):
            event.acceptProposedAction()
            self._drop_zone.set_active(True)
            return
        event.ignore()

    def dragLeaveEvent(self, event) -> None:
        self._drop_zone.set_active(False)
        super().dragLeaveEvent(event)

    def dropEvent(self, event) -> None:
        self._drop_zone.set_active(False)
        path = _DropZone._first_image_path(event.mimeData())
        if path:
            self._apply_image_path(path)
            event.acceptProposedAction()
            return
        event.ignore()

    def apply_theme(self) -> None:
        dark = is_app_dark()
        sm = global_style_manager
        shell = sm.get_style("app_dialog", "shell")
        if shell:
            self.setStyleSheet(shell)
        if hasattr(self, "_chrome_header"):
            self._chrome_header.apply_theme()

        fg = color("foreground", dark=dark)
        muted = color("muted", dark=dark)
        primary = color("primary", dark=dark)
        primary_hover = color("primary-hover", dark=dark)
        border = color("border", dark=dark) if dark else color("border-subtle", dark=False)
        if border == "transparent":
            border = "#D5DEDE"
        bg = color("input-bg", dark=dark)
        r = radius("md")

        self._preview.setStyleSheet(
            f"QLabel {{"
            f" border: 1px solid {border};"
            f" border-radius: {r + 2}px;"
            f" background: {bg};"
            f"}}"
        )
        self._hint_title.setStyleSheet(
            f"color: {fg}; font-size: 14px; font-weight: 600; background: transparent;"
        )
        self._hint.setStyleSheet(
            f"color: {muted}; font-size: 12px; background: transparent;"
        )
        self._section.setStyleSheet(
            f"color: {fg}; font-size: 13px; font-weight: 600; background: transparent;"
        )
        self._error_label.setStyleSheet(
            f"color: {color('destructive', dark=dark)}; font-size: 12px; background: transparent;"
        )
        self._drop_zone._apply_chrome()

        ghost = f"""
            QPushButton {{
                background: transparent;
                color: {muted};
                border: none;
                border-radius: {r}px;
                font-size: 12px;
                font-weight: 500;
                padding: 4px 8px;
            }}
            QPushButton:hover {{
                color: {primary};
                background: {color('focus-ring-bg', dark=dark)};
            }}
        """
        self._default_btn.setStyleSheet(ghost)

        cancel_style = sm.get_style("app_dialog", "secondary_button") or sm.get_style(
            "confirm_dialog", "cancel_button"
        )
        ok_style = sm.get_style("app_dialog", "primary_button") or sm.get_style(
            "confirm_dialog", "confirm_button"
        )
        if cancel_style:
            self._cancel_btn.setStyleSheet(cancel_style)
        if ok_style:
            self._ok_btn.setStyleSheet(ok_style)
        else:
            self._ok_btn.setStyleSheet(
                f"""
                QPushButton {{
                    background: {primary};
                    color: {color('on-primary', dark=dark)};
                    border: none;
                    border-radius: {r}px;
                    padding: 8px 18px;
                    font-size: 14px;
                    font-weight: 600;
                }}
                QPushButton:hover {{ background: {primary_hover}; }}
                """
            )

        for tile in self._tiles.values():
            tile._apply_chrome()

    def _cleanup_temps(self) -> None:
        for path in self._temp_paths:
            try:
                if path and os.path.isfile(path):
                    os.remove(path)
            except OSError:
                pass
        self._temp_paths.clear()

    def _set_error(self, message: str) -> None:
        if message:
            self._error_label.setText(message)
            self._error_label.show()
        else:
            self._error_label.hide()
            self._error_label.clear()

    def _on_builtin_clicked(self, avatar_id: str) -> None:
        if avatar_id == "default":
            self._pending_source = "default"
            self._pending_value = ""
        else:
            self._pending_source = "builtin"
            self._pending_value = avatar_id
        self._set_error("")
        self._drop_zone.setText("拖动图片到此处，或 Ctrl+V 粘贴")
        self._refresh_selection_ui()
        self._refresh_preview()

    def _on_use_default(self) -> None:
        self._pending_source = "default"
        self._pending_value = ""
        self._set_error("")
        self._drop_zone.setText("拖动图片到此处，或 Ctrl+V 粘贴")
        self._refresh_selection_ui()
        self._refresh_preview()

    def _apply_image_path(self, path: str) -> None:
        ok, err = validate_upload_file(path)
        if not ok:
            self._set_error(err)
            return
        self._pending_source = "custom_pending"
        self._pending_value = path
        self._set_error("")
        self._refresh_selection_ui()
        self._refresh_preview()
        self._drop_zone.setText("已选择自定义图片，确定后生效")

    def _apply_clipboard(self) -> None:
        clipboard = QApplication.clipboard()
        mime = clipboard.mimeData() if clipboard is not None else None
        if mime is None:
            self._set_error("剪贴板为空")
            return

        path = _DropZone._first_image_path(mime)
        if path:
            self._apply_image_path(path)
            return

        image = clipboard.image()
        if image is None or image.isNull():
            # 部分应用粘贴为 pixmap
            pixmap = clipboard.pixmap()
            if pixmap is not None and not pixmap.isNull():
                image = pixmap.toImage()
        if image is None or image.isNull():
            self._set_error("剪贴板中没有可用图片")
            return

        temp_path = self._write_temp_image(image)
        if not temp_path:
            self._set_error("无法保存粘贴的图片")
            return
        self._apply_image_path(temp_path)

    def _write_temp_image(self, image: QImage) -> str:
        try:
            fd, path = tempfile.mkstemp(prefix="xtools_avatar_", suffix=".png")
            os.close(fd)
            if not image.save(path, "PNG"):
                try:
                    os.remove(path)
                except OSError:
                    pass
                return ""
            self._temp_paths.append(path)
            return path
        except OSError:
            return ""

    def _refresh_selection_ui(self) -> None:
        selected_id = ""
        if self._pending_source == "builtin":
            selected_id = self._pending_value
        elif self._pending_source == "default":
            selected_id = "default"
        for aid, tile in self._tiles.items():
            tile.set_selected(
                aid == selected_id and self._pending_source in ("builtin", "default")
            )

    def _refresh_preview(self) -> None:
        size, radius_px = 64, 12
        if self._pending_source == "custom_pending" and self._pending_value:
            self._preview.setPixmap(
                load_avatar_pixmap(self._pending_value, size=size, radius=radius_px)
            )
            return
        if self._pending_source == "custom":
            path = resolve_avatar_image_path(self._tab_title, self._file_name)
            self._preview.setPixmap(load_avatar_pixmap(path, size=size, radius=radius_px))
            return
        if self._pending_source == "builtin":
            path = builtin_path(self._pending_value)
        else:
            path = builtin_path("default")
        self._preview.setPixmap(load_avatar_pixmap(path, size=size, radius=radius_px))

    def _on_accept(self) -> None:
        source = self._pending_source
        value = self._pending_value
        if source == "custom_pending":
            ok, result = save_custom_avatar(self._tab_title, self._file_name, value)
            if not ok:
                self._set_error(result)
                return
            self._cleanup_temps()
            self.avatar_chosen.emit("custom", result)
            self.accept()
            return
        if source == "default":
            set_card_avatar(self._tab_title, self._file_name, "default", "")
            self._cleanup_temps()
            self.avatar_chosen.emit("default", "")
            self.accept()
            return
        if source == "builtin":
            set_card_avatar(self._tab_title, self._file_name, "builtin", value)
            self._cleanup_temps()
            self.avatar_chosen.emit("builtin", value)
            self.accept()
            return
        if source == "custom":
            self._cleanup_temps()
            self.avatar_chosen.emit("custom", value)
            self.accept()
            return
        self.reject()

    @classmethod
    def run(cls, parent, *, tab_title: str, file_name: str):
        """Show dialog; return (accepted, source, value)."""
        dlg = cls(parent, tab_title=tab_title, file_name=file_name)
        result = {"ok": False, "source": "default", "value": ""}

        def _on_chosen(source, value):
            result["ok"] = True
            result["source"] = source
            result["value"] = value

        dlg.avatar_chosen.connect(_on_chosen)
        accepted = dlg.exec() == cls.DialogCode.Accepted
        if accepted and result["ok"]:
            return True, result["source"], result["value"]
        return False, "", ""
