"""通用两段切换：与设置菜单「深色 / 浅色」同款样式。"""

from __future__ import annotations

from PyQt6.QtCore import QSize, Qt, pyqtSignal
from PyQt6.QtWidgets import QFrame, QHBoxLayout, QPushButton, QSizePolicy, QWidget

from components.common.floating_menu_style import (
    floating_menu_muted_css,
    floating_menu_text_css,
)
from utils.theme_palette import is_app_dark


SEGMENT_BTN_W = 52
SEGMENT_BTN_H = 22
SEGMENT_PAD = 3
SEGMENT_GAP = 2
SEGMENT_OUTER_W = SEGMENT_PAD * 2 + SEGMENT_BTN_W * 2 + SEGMENT_GAP  # 112
SEGMENT_OUTER_H = SEGMENT_PAD * 2 + SEGMENT_BTN_H  # 28

# 设置「深色/浅色」与 ALM 登录 Edge/Chrome 共用同一套 objectName
SEGMENT_FRAME_ID = "SidebarAppearanceSegment"
SEGMENT_BUTTON_ID = "SidebarAppearanceSegBtn"


def segmented_control_stylesheet(
    *,
    frame_id: str = SEGMENT_FRAME_ID,
    button_id: str = SEGMENT_BUTTON_ID,
) -> str:
    from utils.design_tokens import color

    muted = floating_menu_muted_css()
    text = floating_menu_text_css()
    dark = is_app_dark()
    if dark:
        seg_track = color("surface-inset", dark=True)
        seg_active_bg = color("surface-elevated", dark=True)
        seg_active_text = color("foreground", dark=True)
        seg_active_border = "rgba(255,255,255,0.08)"
    else:
        seg_track = color("surface-inset", dark=False)
        seg_active_bg = "#FFFFFF"
        seg_active_text = text
        seg_active_border = "rgba(0,0,0,0.06)"
    return f"""
    QFrame#{frame_id} {{
        background: {seg_track};
        border: none;
        border-radius: 9px;
    }}
    QPushButton#{button_id} {{
        background: transparent;
        color: {muted};
        border: 1px solid transparent;
        border-radius: 7px;
        font-size: 12px;
        font-weight: 500;
        padding: 0;
        margin: 0;
        min-height: {SEGMENT_BTN_H}px;
        max-height: {SEGMENT_BTN_H}px;
        min-width: {SEGMENT_BTN_W}px;
        max-width: {SEGMENT_BTN_W}px;
        text-align: center;
    }}
    QPushButton#{button_id}[selected="true"] {{
        background: {seg_active_bg};
        color: {seg_active_text};
        border: 1px solid {seg_active_border};
        font-weight: 600;
    }}
    """


class SegmentedControl(QFrame):
    """等宽两段切换（轨道内上下左右居中）。"""

    value_changed = pyqtSignal(str)

    def __init__(
        self,
        options: tuple[tuple[str, str], ...],
        *,
        parent: QWidget | None = None,
        frame_id: str = SEGMENT_FRAME_ID,
        button_id: str = SEGMENT_BUTTON_ID,
    ) -> None:
        super().__init__(parent)
        if len(options) < 2:
            raise ValueError("SegmentedControl requires at least two options")
        self._options = options
        self._frame_id = frame_id
        self._button_id = button_id
        self._value = options[0][0]
        self.setObjectName(frame_id)
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        self.setSizePolicy(QSizePolicy.Policy.Fixed, QSizePolicy.Policy.Fixed)

        layout = QHBoxLayout(self)
        layout.setContentsMargins(SEGMENT_PAD, SEGMENT_PAD, SEGMENT_PAD, SEGMENT_PAD)
        layout.setSpacing(SEGMENT_GAP)
        layout.setAlignment(Qt.AlignmentFlag.AlignCenter)

        self._buttons: dict[str, QPushButton] = {}
        for key, label in options:
            btn = QPushButton(label, self)
            btn.setObjectName(button_id)
            btn.setCursor(Qt.CursorShape.PointingHandCursor)
            btn.setFocusPolicy(Qt.FocusPolicy.NoFocus)
            btn.setFixedSize(SEGMENT_BTN_W, SEGMENT_BTN_H)
            btn.setSizePolicy(QSizePolicy.Policy.Fixed, QSizePolicy.Policy.Fixed)
            btn.clicked.connect(lambda _=False, k=key: self._on_pick(k))
            layout.addWidget(btn, 0, Qt.AlignmentFlag.AlignCenter)
            self._buttons[key] = btn

        # 支持多于两段时按按钮数撑开宽度
        outer_w = SEGMENT_PAD * 2 + SEGMENT_BTN_W * len(options) + SEGMENT_GAP * (len(options) - 1)
        self.setFixedSize(outer_w, SEGMENT_OUTER_H)
        self.apply_theme()
        self.set_value(self._value, emit=False)

    def sizeHint(self) -> QSize:  # noqa: N802
        return QSize(self.width(), SEGMENT_OUTER_H)

    def minimumSizeHint(self) -> QSize:  # noqa: N802
        return self.sizeHint()

    def value(self) -> str:
        return self._value

    def set_value(self, value: str, *, emit: bool = False) -> None:
        keys = {k for k, _ in self._options}
        if value not in keys:
            value = self._options[0][0]
        self._value = value
        for key, btn in self._buttons.items():
            btn.setProperty("selected", "true" if key == value else "false")
            btn.style().unpolish(btn)
            btn.style().polish(btn)
            btn.update()
        if emit:
            self.value_changed.emit(value)

    def apply_theme(self) -> None:
        self.setStyleSheet(
            segmented_control_stylesheet(
                frame_id=self._frame_id,
                button_id=self._button_id,
            )
        )

    def _on_pick(self, key: str) -> None:
        if key == self._value:
            return
        self.set_value(key, emit=True)
