"""测点/事件/服务子 Tab：外层胶囊轨道 + 内层滑动选中胶囊。"""

from __future__ import annotations

from PyQt6.QtCore import QPropertyAnimation, QRect, QRectF, Qt
from PyQt6.QtGui import QColor, QPainter, QPainterPath, QPen
from PyQt6.QtWidgets import QHBoxLayout, QPushButton, QSizePolicy, QWidget

from utils.theme_styles import apply_themed_style

_TRACK_HEIGHT = 40
_TRACK_PAD = 4
_BTN_HEIGHT = _TRACK_HEIGHT - 2 * _TRACK_PAD  # 32：选中胶囊高度，半圆半径=16
# 选中胶囊相对按钮几何内缩，两端半圆更清晰
_INDICATOR_INSET = 1


def _enable_styled_background(widget: QWidget) -> None:
    """QWidget 需开启 WA_StyledBackground，QSS 背景与圆角才会绘制。"""
    widget.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)


class CapsuleIndicator(QWidget):
    """自绘真胶囊：圆角 = 短边一半，避免 QSS border-radius 画成圆角长条。

    ``role``:
    - ``inner``：测点/事件/服务轨道内选中块（surface on elevated track）
    - ``workspace``：顶栏活动页签（更强面色，与收起态 CollapsedTabPill 对齐）
    """

    def __init__(self, parent=None, *, role: str = "inner"):
        super().__init__(parent)
        self.setObjectName("PageInnerCapsuleIndicator")
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
        self._role = "workspace" if role == "workspace" else "inner"
        self._fill = QColor("#FFFFFF")
        self._border = QColor("#E0E8E8")
        self._refreshing = False
        # 注册主题 key（仅一次）；颜色由 refresh_colors 读 token，禁止在 StyleChange 里再 setStyleSheet
        apply_themed_style(self, "page_inner_capsule_indicator")
        self.refresh_colors()

    def refresh_colors(self) -> None:
        if self._refreshing:
            return
        self._refreshing = True
        try:
            from utils.design_tokens import color
            from utils.theme_palette import is_app_dark

            dark = is_app_dark()
            if self._role == "workspace":
                # 与 collapsed_tab_pill 一致，并加淡 primary 描边强化「当前页」
                if dark:
                    self._fill = QColor(color("surface-elevated", dark=True))
                else:
                    self._fill = QColor(color("surface-inset", dark=False))
                border = QColor(color("primary", dark=dark))
                border.setAlpha(110 if dark else 90)
                self._border = border
            else:
                self._fill = QColor(color("surface", dark=dark))
                self._border = QColor(color("border", dark=dark))
            self.update()
        finally:
            self._refreshing = False

    def changeEvent(self, event) -> None:
        super().changeEvent(event)
        # 主题 refresh 会 setStyleSheet → StyleChange；只重读 token，禁止再写 QSS
        try:
            from PyQt6.QtCore import QEvent

            if event.type() in (QEvent.Type.StyleChange, QEvent.Type.PaletteChange):
                self.refresh_colors()
        except Exception:
            pass

    def paintEvent(self, event) -> None:
        del event
        if self.width() <= 0 or self.height() <= 0:
            return
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        # 内缩 0.5px 避免抗锯齿裁切
        rect = QRectF(self.rect()).adjusted(0.5, 0.5, -0.5, -0.5)
        radius = min(rect.width(), rect.height()) / 2.0
        path = QPainterPath()
        path.addRoundedRect(rect, radius, radius)
        painter.setPen(QPen(self._border, 1.0))
        painter.setBrush(self._fill)
        painter.drawPath(path)


class PageInnerCapsuleTabBar(QWidget):
    """Capsule segmented control with sliding indicator under checkable tabs."""

    def __init__(self, parent=None, tab_names: list[str] | None = None, initial_index: int = 0):
        super().__init__(parent)
        self.setObjectName("PageInnerCapsuleTrack")
        _enable_styled_background(self)
        apply_themed_style(self, "page_inner_tab_bar")
        self.setFixedHeight(_TRACK_HEIGHT)

        self._index = 0
        self._buttons: list[QPushButton] = []
        self._anim: QPropertyAnimation | None = None
        self._style_syncing = False

        self._indicator = CapsuleIndicator(self)
        self._indicator.lower()

        row = QHBoxLayout(self)
        row.setContentsMargins(_TRACK_PAD, _TRACK_PAD, _TRACK_PAD, _TRACK_PAD)
        row.setSpacing(0)

        for name in tab_names or []:
            btn = QPushButton(name, self)
            apply_themed_style(btn, "page_inner_tab")
            btn.setCheckable(True)
            btn.setCursor(Qt.CursorShape.PointingHandCursor)
            btn.setFocusPolicy(Qt.FocusPolicy.NoFocus)
            # 必须撑满轨道内高，否则选中块只有 ~13px，视觉上像扁长条
            btn.setFixedHeight(_BTN_HEIGHT)
            btn.setSizePolicy(
                QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed
            )
            self._buttons.append(btn)
            row.addWidget(btn, 1)  # 等宽分段，选中胶囊更规整

        if self._buttons:
            idx = max(0, min(int(initial_index), len(self._buttons) - 1))
            self._index = idx
            self._buttons[idx].setChecked(True)

    def buttons(self) -> list[QPushButton]:
        return list(self._buttons)

    def current_index(self) -> int:
        return self._index

    def set_active_index(self, index: int, *, animated: bool = True) -> None:
        if not self._buttons:
            return
        index = max(0, min(int(index), len(self._buttons) - 1))
        for i, btn in enumerate(self._buttons):
            btn.setChecked(i == index)
        prev = self._index
        self._index = index
        self._move_indicator(animated=animated and prev != index)

    def showEvent(self, event) -> None:
        super().showEvent(event)
        self._move_indicator(animated=False)

    def resizeEvent(self, event) -> None:
        super().resizeEvent(event)
        self._move_indicator(animated=False)

    def changeEvent(self, event) -> None:
        super().changeEvent(event)
        # 仅同步自绘颜色；禁止在此 setStyleSheet（会再次触发 StyleChange → 递归爆栈）
        try:
            from PyQt6.QtCore import QEvent

            if event.type() != QEvent.Type.PaletteChange:
                return
            if self._style_syncing:
                return
            self._style_syncing = True
            try:
                if isinstance(self._indicator, CapsuleIndicator):
                    self._indicator.refresh_colors()
            finally:
                self._style_syncing = False
        except Exception:
            self._style_syncing = False

    def _button_rect(self, index: int) -> QRect:
        if not (0 <= index < len(self._buttons)):
            return QRect()
        geo = self._buttons[index].geometry()
        inset = _INDICATOR_INSET
        return QRect(
            geo.x() + inset,
            geo.y() + inset,
            max(0, geo.width() - 2 * inset),
            max(0, geo.height() - 2 * inset),
        )

    def _stop_anim(self) -> None:
        from utils.ui_motion import stop_geometry_animation

        stop_geometry_animation(self._indicator)
        self._anim = None

    def _move_indicator(self, *, animated: bool) -> None:
        from utils.ui_motion import animate_geometry

        target = self._button_rect(self._index)
        if target.isNull() or target.width() <= 0 or target.height() <= 0:
            return

        self._anim = animate_geometry(
            self._indicator,
            target,
            owner=self,
            animated=animated,
        )
        self._indicator.raise_()
        for btn in self._buttons:
            btn.raise_()
