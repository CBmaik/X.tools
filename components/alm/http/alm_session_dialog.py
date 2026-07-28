from __future__ import annotations

from PyQt6.QtCore import Qt, QRectF, pyqtSignal
from PyQt6.QtGui import QMouseEvent, QPainter, QPen
from PyQt6.QtWidgets import (
    QFormLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from components.alm.ui.cursor_helper import apply_pointer_cursor
from components.alm.ui.icon_paint_utils import apply_icon_render_hints
from components.alm.support.color_utils import qcolor_from_css
from components.common.segmented_control import (
    SEGMENT_BUTTON_ID,
    SEGMENT_FRAME_ID,
    SegmentedControl,
)
from components.dialogs.base_dialog import ModalDialog
from components.alm.theme_bridge import global_theme_manager
from components.alm.theme_bridge.component_styles import dialog_stylesheet

from .alm_browser_auth import find_browser_executable, iter_browser_profile_dirs
from .alm_credentials_store import (
    BROWSER_KIND_CHROME,
    BROWSER_KIND_EDGE,
    clear_alm_credentials,
    load_alm_browser_headed,
    load_alm_browser_kind,
    load_alm_credentials,
    save_alm_browser_headed,
    save_alm_browser_kind,
    save_alm_credentials,
)


class _BrowserHeadedSwitch(QWidget):
    """ALM 登录弹窗：浏览器有头模式开关。"""

    toggled = pyqtSignal(bool)

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("AlmBrowserHeadedSwitch")
        self.setFixedSize(30, 16)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self._checked = False

    def isChecked(self) -> bool:
        return self._checked

    def setChecked(self, checked: bool) -> None:
        checked = bool(checked)
        if self._checked == checked:
            return
        self._checked = checked
        self.update()

    def mousePressEvent(self, event: QMouseEvent) -> None:  # noqa: N802
        if event.button() == Qt.MouseButton.LeftButton:
            self.setChecked(not self._checked)
            self.toggled.emit(self._checked)
        super().mousePressEvent(event)

    def paintEvent(self, event) -> None:  # noqa: N802
        _ = event
        tokens = global_theme_manager.tokens
        painter = QPainter(self)
        apply_icon_render_hints(painter)
        track = QRectF(0.5, 2.5, self.width() - 1.0, self.height() - 5.0)
        radius = track.height() / 2.0
        if self._checked:
            painter.setPen(QPen(qcolor_from_css(tokens.accent_border), 1.0))
            painter.setBrush(qcolor_from_css(tokens.accent_soft))
            thumb_color = qcolor_from_css(tokens.accent)
        else:
            painter.setPen(QPen(qcolor_from_css(tokens.dialog_border), 1.0))
            painter.setBrush(qcolor_from_css(tokens.dialog_input_bg))
            thumb_color = qcolor_from_css(tokens.dialog_hint)
        painter.drawRoundedRect(track, radius, radius)
        thumb_d = track.height() - 4.0
        thumb_y = track.top() + 2.0
        thumb_x = track.right() - thumb_d - 2.0 if self._checked else track.left() + 2.0
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(thumb_color)
        painter.drawEllipse(QRectF(thumb_x, thumb_y, thumb_d, thumb_d))
        painter.end()


class ALMLoginDialog(ModalDialog):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWindowTitle("ALM 登录")
        self.setWindowFlag(Qt.WindowType.FramelessWindowHint)
        self.setFixedWidth(420)
        self.setStyleSheet(dialog_stylesheet())
        global_theme_manager.theme_changed.connect(self._apply_dialog_theme)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(24, 20, 24, 20)
        layout.setSpacing(16)

        title_row = QHBoxLayout()
        title_row.setContentsMargins(0, 0, 0, 0)
        title_row.setSpacing(8)

        title = QLabel("ALM 登录")
        title.setObjectName("Title")
        title_row.addWidget(title)
        title_row.addStretch(1)

        self._headed_label = QLabel("有头模式")
        self._headed_label.setObjectName("Hint")
        self._headed_label.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
        title_row.addWidget(self._headed_label, 0, Qt.AlignmentFlag.AlignVCenter)

        self._headed_switch = _BrowserHeadedSwitch(self)
        self._headed_switch.setChecked(load_alm_browser_headed())
        self._headed_switch.toggled.connect(self._on_browser_headed_toggled)
        title_row.addWidget(self._headed_switch, 0, Qt.AlignmentFlag.AlignVCenter)

        layout.addLayout(title_row)

        browser_row = QHBoxLayout()
        browser_row.setContentsMargins(0, 0, 0, 0)
        browser_row.setSpacing(10)
        browser_label = QLabel("本机浏览器")
        browser_label.setObjectName("Field")
        browser_row.addWidget(browser_label, 0, Qt.AlignmentFlag.AlignVCenter)
        self._browser_kind_segment = SegmentedControl(
            (
                (BROWSER_KIND_EDGE, "Edge"),
                (BROWSER_KIND_CHROME, "Chrome"),
            ),
            parent=self,
            frame_id=SEGMENT_FRAME_ID,
            button_id=SEGMENT_BUTTON_ID,
        )
        self._browser_kind_segment.set_value(load_alm_browser_kind(), emit=False)
        self._browser_kind_segment.value_changed.connect(self._on_browser_kind_changed)
        browser_row.addWidget(self._browser_kind_segment, 0, Qt.AlignmentFlag.AlignVCenter)
        browser_row.addStretch(1)
        layout.addLayout(browser_row)

        self.hint = QLabel(self._default_hint_text())
        self.hint.setObjectName("Hint")
        self.hint.setWordWrap(True)
        layout.addWidget(self.hint)

        form = QFormLayout()
        form.setContentsMargins(0, 4, 0, 0)
        form.setSpacing(10)
        form.setLabelAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)

        self.account_input = QLineEdit()
        self.account_input.setPlaceholderText("账号（可选，作回退）")
        form.addRow(self._field_label("账号"), self.account_input)

        self.password_input = QLineEdit()
        self.password_input.setPlaceholderText("密码（可选，作回退）")
        self.password_input.setEchoMode(QLineEdit.EchoMode.Password)
        form.addRow(self._field_label("密码"), self.password_input)
        layout.addLayout(form)

        credentials = load_alm_credentials()
        self.account_input.setText(credentials.get("username", ""))
        self.password_input.setText(credentials.get("password", ""))

        actions = QHBoxLayout()
        actions.addStretch(1)

        clear_btn = QPushButton("清除")
        clear_btn.clicked.connect(self._clear_credentials)
        actions.addWidget(clear_btn)

        cancel_btn = QPushButton("取消")
        cancel_btn.clicked.connect(self.reject)
        actions.addWidget(cancel_btn)

        save_btn = QPushButton("确认")
        save_btn.setObjectName("Primary")
        save_btn.setDefault(True)
        save_btn.clicked.connect(self.accept)
        actions.addWidget(save_btn)
        layout.addLayout(actions)

        for btn in (clear_btn, cancel_btn, save_btn):
            apply_pointer_cursor(btn)

    @staticmethod
    def _default_hint_text() -> str:
        return (
            "优先静默复用所选浏览器已登录的 ALM 会话；"
            "失败后若开启有头模式，会弹出浏览器并保持打开直到登录完成。"
            "建议填写账号密码作自动填表回退。"
        )

    def _on_browser_headed_toggled(self, checked: bool) -> None:
        save_alm_browser_headed(checked)

    def _on_browser_kind_changed(self, kind: str) -> None:
        save_alm_browser_kind(kind)
        self.hint.setText(self._default_hint_text())

    def _field_label(self, text: str) -> QLabel:
        label = QLabel(text)
        label.setObjectName("Field")
        return label

    def _clear_credentials(self) -> None:
        self.account_input.clear()
        self.password_input.clear()
        clear_alm_credentials()
        # 清除凭据后保留当前浏览器选择
        save_alm_browser_kind(self._browser_kind_segment.value())
        save_alm_browser_headed(self._headed_switch.isChecked())

    def accept(self) -> None:
        username = self.account_input.text().strip()
        password = self.password_input.text()
        kind = self._browser_kind_segment.value()
        has_creds = bool(username and password)
        has_browser = bool(find_browser_executable(kind) and iter_browser_profile_dirs(kind))

        if not has_creds and not has_browser:
            display = "Chrome" if kind == BROWSER_KIND_CHROME else "Edge"
            self.hint.setText(
                f"未找到本机 {display} 配置，请填写账号密码，或安装并登录 {display} 后再试。"
            )
            self.account_input.setFocus()
            return

        if (username and not password) or (password and not username):
            self.hint.setText("账号与密码需同时填写，或都留空以仅复用浏览器登录态。")
            (self.account_input if not username else self.password_input).setFocus()
            return

        save_alm_credentials(
            username,
            password,
            browser_headed=self._headed_switch.isChecked(),
            browser_kind=kind,
        )
        super().accept()

    def _apply_dialog_theme(self, _theme: str = "") -> None:
        self.setStyleSheet(dialog_stylesheet())
        self._headed_switch.update()
        self._browser_kind_segment.apply_theme()
        self._browser_kind_segment.set_value(self._browser_kind_segment.value(), emit=False)
