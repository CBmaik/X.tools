from __future__ import annotations

from PyQt6.QtCore import Qt
from PyQt6.QtGui import QColor
from PyQt6.QtWidgets import QHBoxLayout, QLabel, QPushButton, QWidget

from components.button_mini_spinner import MiniSpinnerWidget
from components.alm.ui.member_avatar import (
    member_avatar_color,
    member_avatar_initials,
)
from components.alm.http.alm_surface_styles import (
    alm_login_btn_loading_style,
    alm_login_btn_logged_in_style,
    alm_login_btn_style,
)
from utils.qt_font_utils import ensure_positive_point_size
from components.alm.theme_bridge import global_theme_manager


class _LoginUserAvatar(QLabel):
    """登录区圆角头像，仅用于已登录态，不影响表格 MemberAvatarLabel。"""

    def __init__(self, raw_name: str, *, size: int = 28, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._raw_name = str(raw_name or "")
        self._size = size
        self.setFixedSize(size, size)
        self.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)
        self._apply_style()

    def set_raw_name(self, raw_name: str) -> None:
        self._raw_name = str(raw_name or "")
        self._apply_style()

    def _apply_style(self) -> None:
        initials = member_avatar_initials(self._raw_name)
        color = member_avatar_color(self._raw_name)
        radius = self._size // 2
        font_pt = max(8, self._size // 3 if len(initials) >= 2 else self._size // 2)
        self.setText(initials)
        self.setStyleSheet(
            f"""
            QLabel {{
                background: {color};
                color: #ffffff;
                border-radius: {radius}px;
                font-size: {font_pt}px;
                font-weight: 600;
            }}
            """
        )
        font = ensure_positive_point_size(self.font(), default_pt=font_pt)
        self.setFont(font)


class AlmLoginButton(QPushButton):
    """ALM 登录按钮：空闲 / 登录中 / 已登录（文字或用户头像）。"""

    _SIZE_IDLE = (48, 28)
    _SIZE_LOADING_MIN = (52, 28)
    _SIZE_LOGGED_IN = (72, 28)
    _SIZE_AVATAR = (28, 28)
    _LOADING_SPINNER_GAP = 6

    _AVATAR_BTN_STYLE = """
    QPushButton {
        background: transparent;
        border: none;
        padding: 0;
    }
    QPushButton:hover {
        background: transparent;
        border: none;
    }
    QPushButton:pressed {
        background: transparent;
        border: none;
    }
    """

    def __init__(self, text: str = "登录", parent=None):
        super().__init__(text, parent)
        self._state = "idle"
        self._user_display_name = ""
        self._base_style = alm_login_btn_style()
        self._loading_style = alm_login_btn_loading_style()
        self._logged_in_style = alm_login_btn_logged_in_style()
        self.setCursor(Qt.CursorShape.PointingHandCursor)

        self._loading_host = QWidget(self)
        self._loading_host.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)
        self._loading_host.hide()
        loading_layout = QHBoxLayout(self._loading_host)
        loading_layout.setContentsMargins(0, 0, 0, 0)
        loading_layout.setSpacing(self._LOADING_SPINNER_GAP)
        self._loading_spinner = MiniSpinnerWidget(
            self._loading_host,
            size=14,
            accent=self._spinner_accent(),
        )
        self._loading_label = QLabel("登录中", self._loading_host)
        self._loading_label.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)
        loading_layout.addWidget(self._loading_spinner)
        loading_layout.addWidget(self._loading_label)

        self._avatar_host = QWidget(self)
        self._avatar_host.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)
        self._avatar_host.hide()
        avatar_layout = QHBoxLayout(self._avatar_host)
        avatar_layout.setContentsMargins(0, 0, 0, 0)
        avatar_layout.setSpacing(0)
        self._user_avatar = _LoginUserAvatar("", size=self._SIZE_AVATAR[0], parent=self._avatar_host)
        avatar_layout.addWidget(self._user_avatar)

        self._apply_idle()

    @staticmethod
    def _spinner_accent() -> QColor:
        try:
            return QColor(str(global_theme_manager.tokens.accent))
        except Exception:
            return QColor(24, 144, 255, 230)

    def resizeEvent(self, event) -> None:
        super().resizeEvent(event)
        self._position_loading_host()
        self._position_avatar_host()

    def _apply_loading_label_theme(self) -> None:
        try:
            color = str(global_theme_manager.tokens.text_secondary)
        except Exception:
            color = "#8a8f98"
        self._loading_label.setStyleSheet(
            f"QLabel {{ color: {color}; font-size: 12px; background: transparent; border: none; }}"
        )
        self._loading_label.setFont(ensure_positive_point_size(self._loading_label.font(), default_pt=12))

    def _loading_host_size(self, loading_text: str) -> tuple[int, int]:
        self._loading_label.setText(str(loading_text or "登录中").strip() or "登录中")
        self._loading_host.adjustSize()
        width = max(self._SIZE_LOADING_MIN[0], self._loading_host.sizeHint().width())
        return width, self._SIZE_LOADING_MIN[1]

    def _position_loading_host(self) -> None:
        host = getattr(self, "_loading_host", None)
        if host is None or host.isHidden():
            return
        x = (self.width() - host.width()) // 2
        y = (self.height() - host.height()) // 2
        host.setGeometry(x, max(0, y), host.width(), host.height())

    def _position_avatar_host(self) -> None:
        host = getattr(self, "_avatar_host", None)
        if host is None or host.isHidden():
            return
        x = (self.width() - host.width()) // 2
        y = (self.height() - host.height()) // 2
        host.setGeometry(x, max(0, y), host.width(), host.height())

    def _hide_avatar(self) -> None:
        self._avatar_host.hide()
        self._user_display_name = ""

    def _hide_loading(self) -> None:
        self._loading_spinner.stop()
        self._loading_host.hide()

    def _apply_idle(self) -> None:
        self._state = "idle"
        self._hide_loading()
        self._hide_avatar()
        self.setText("登录")
        self.setFixedSize(*self._SIZE_IDLE)
        self.setEnabled(True)
        self.setStyleSheet(self._base_style)

    def _apply_loading(self, loading_text: str) -> None:
        self._state = "loading"
        self._hide_avatar()
        self._apply_loading_label_theme()
        host_w, host_h = self._loading_host_size(loading_text)
        self.setText("")
        self._loading_host.setFixedSize(host_w, host_h)
        self.setFixedSize(host_w, host_h)
        self.setEnabled(False)
        self.setStyleSheet(self._loading_style)
        self._loading_host.show()
        self._loading_spinner.start()
        self._position_loading_host()
        self._loading_host.raise_()

    def _apply_logged_in_text(self) -> None:
        self._state = "logged_in"
        self._hide_loading()
        self._hide_avatar()
        self.setText("已登录")
        self.setFixedSize(*self._SIZE_LOGGED_IN)
        self.setEnabled(True)
        self.setStyleSheet(self._logged_in_style)
        self.setCursor(Qt.CursorShape.PointingHandCursor)

    def _apply_logged_in_avatar(self, raw_name: str) -> None:
        self._state = "logged_in"
        self._user_display_name = str(raw_name or "").strip()
        self._hide_loading()
        self.setText("")
        self.setFixedSize(*self._SIZE_AVATAR)
        self.setEnabled(True)
        self.setStyleSheet(self._AVATAR_BTN_STYLE)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self._user_avatar.set_raw_name(self._user_display_name)
        self._avatar_host.setFixedSize(*self._SIZE_AVATAR)
        self._avatar_host.show()
        self._position_avatar_host()
        self._avatar_host.raise_()

    def is_loading(self) -> bool:
        return self._state == "loading"

    def set_loading(self, loading: bool, *, loading_text: str = "登录中") -> None:
        if loading:
            if self._state == "loading":
                host_w, host_h = self._loading_host_size(loading_text)
                self._loading_host.setFixedSize(host_w, host_h)
                self.setFixedSize(host_w, host_h)
                self._position_loading_host()
                return
            self._apply_loading(loading_text)
            return
        if self._state != "loading":
            return
        self._apply_idle()

    def set_logged_in(self, logged_in: bool, *, user_name: str | None = None) -> None:
        if self._state == "loading":
            return
        if not logged_in:
            self._apply_idle()
            return
        normalized = str(user_name or "").strip()
        if not normalized and self._state == "logged_in" and self._user_display_name:
            normalized = self._user_display_name
        if normalized:
            self._apply_logged_in_avatar(normalized)
        else:
            self._apply_logged_in_text()

    def apply_theme(self) -> None:
        self._base_style = alm_login_btn_style()
        self._loading_style = alm_login_btn_loading_style()
        self._logged_in_style = alm_login_btn_logged_in_style()
        self._loading_spinner.set_accent(self._spinner_accent())
        self._apply_loading_label_theme()
        if self._state == "loading":
            self.setStyleSheet(self._loading_style)
        elif self._state == "logged_in":
            if self._user_display_name:
                self._user_avatar.set_raw_name(self._user_display_name)
                self.setStyleSheet(self._AVATAR_BTN_STYLE)
            else:
                self.setStyleSheet(self._logged_in_style)
        else:
            self.setStyleSheet(self._base_style)
