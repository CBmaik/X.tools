from __future__ import annotations

from PyQt6.QtCore import QRect, Qt
from PyQt6.QtGui import QColor, QPainter
from PyQt6.QtWidgets import (
    QAbstractScrollArea,
    QScrollBar,
    QStyle,
    QStyleFactory,
    QStyleOptionSlider,
    QTableView,
)

from utils.color_utils import qcolor_from_css
from utils.scrollbar_styles import (
    VERT_WIDTH,
    VERT_WIDTH_EXPANDED,
    get_public_scrollbar_style,
)
_fusion_style_cache: QStyle | None = None


def _theme_tokens():
    from utils.theme_manager import global_theme_manager

    return global_theme_manager.tokens


def _get_fusion_scrollbar_style() -> QStyle | None:
    """Fusion 提供滑块几何；绘制由 paintEvent 完成。"""
    global _fusion_style_cache
    if _fusion_style_cache is None:
        _fusion_style_cache = QStyleFactory.create("Fusion")
    return _fusion_style_cache


class CustomScrollBar(QScrollBar):
    """胶囊圆角滚动条（自绘）；悬停仅视觉放大，可滚动时始终显示。"""

    def __init__(
        self,
        orientation: Qt.Orientation = Qt.Orientation.Vertical,
        parent=None,
    ) -> None:
        super().__init__(orientation, parent)
        self.is_hovered = False
        self._groove_expanded = False
        self._slider_dragging = False
        self._last_handle_hovered = False

        self.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.setAttribute(Qt.WidgetAttribute.WA_Hover, True)
        fusion = _get_fusion_scrollbar_style()
        if fusion is not None:
            self.setStyle(fusion)
        self.apply_theme_style()

        self.sliderPressed.connect(self._on_slider_pressed)
        self.sliderReleased.connect(self._on_slider_released)
        self.valueChanged.connect(self._on_value_changed)
        self.rangeChanged.connect(self._on_range_changed)
        self._on_range_changed(self.minimum(), self.maximum())

    def apply_theme_style(self, tokens=None) -> None:
        fusion = _get_fusion_scrollbar_style()
        if fusion is not None:
            self.setStyle(fusion)
        if tokens is None and self._is_todo_popup_scroll():
            from utils.component_theme_styles import todo_popup_tokens

            tokens = todo_popup_tokens()
        self.setStyleSheet(get_public_scrollbar_style(tokens))
        self.update()

    def _is_todo_popup_scroll(self) -> bool:
        parent = self.parent()
        return isinstance(parent, QAbstractScrollArea) and parent.objectName() == "TodoPopupScroll"

    def _style_tokens(self):
        if self._is_todo_popup_scroll():
            from utils.component_theme_styles import todo_popup_tokens

            return todo_popup_tokens()
        return _theme_tokens()

    def _theme_colors(self) -> dict[str, QColor]:
        tokens = self._style_tokens()
        return {
            "track": qcolor_from_css(tokens.scrollbar_track),
            "handle": qcolor_from_css(tokens.scrollbar_handle),
            "hover": qcolor_from_css(tokens.scrollbar_handle_hover),
            "pressed": qcolor_from_css(tokens.scrollbar_handle_pressed),
        }

    def _gutter_background(self) -> QColor:
        """滚动条槽位底色：与表格/侧栏/待办列表一致，避免与容器反差过大。"""
        if self._is_todo_popup_scroll():
            from utils.component_theme_styles import todo_popup_list_bg

            return qcolor_from_css(todo_popup_list_bg(opaque=True))
        tokens = _theme_tokens()
        parent = self.parent()
        if isinstance(parent, QTableView):
            return qcolor_from_css(tokens.alm_table_bg)
        if isinstance(parent, QAbstractScrollArea):
            return qcolor_from_css(tokens.left_container_bg)
        return qcolor_from_css(tokens.right_container_bg)

    def _is_vertical(self) -> bool:
        return self.orientation() == Qt.Orientation.Vertical

    def _visual_expanded(self) -> bool:
        return self._groove_expanded or self.is_hovered or self.isSliderDown()

    def _paint_thickness(self) -> int:
        expanded = self._visual_expanded()
        return VERT_WIDTH_EXPANDED if expanded else VERT_WIDTH

    def _track_rect(self) -> QRect:
        layout = self.rect().adjusted(1, 1, -1, -1)
        thickness = self._paint_thickness()
        if self._is_vertical():
            x = layout.x() + max(0, (layout.width() - thickness) // 2)
            return QRect(x, layout.y(), thickness, layout.height())
        y = layout.y() + max(0, (layout.height() - thickness) // 2)
        return QRect(layout.x(), y, layout.width(), thickness)

    def _track_radius(self, track_rect: QRect) -> float:
        if self._is_vertical():
            return track_rect.width() / 2.0
        return track_rect.height() / 2.0

    def _slider_sub_rect(self) -> QRect:
        opt = QStyleOptionSlider()
        self.initStyleOption(opt)
        style = self.style()
        if style is None:
            return QRect()
        return style.subControlRect(
            QStyle.ComplexControl.CC_ScrollBar,
            opt,
            QStyle.SubControl.SC_ScrollBarSlider,
            self,
        )

    def _handle_hovered(self, handle_rect: QRect) -> bool:
        if not handle_rect.isValid():
            return False
        from PyQt6.QtGui import QCursor

        return handle_rect.contains(self.mapFromGlobal(QCursor.pos()))

    def _set_groove_expanded(self, expanded: bool, *, force: bool = False) -> None:
        if not force and expanded == self._groove_expanded:
            return
        self._groove_expanded = expanded
        self.update()

    def paintEvent(self, event) -> None:  # noqa: N802
        painter = QPainter(self)
        painter.fillRect(self.rect(), self._gutter_background())
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)

        colors = self._theme_colors()
        track = self._track_rect()
        track_radius = self._track_radius(track)

        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(colors["track"])
        painter.drawRoundedRect(track, track_radius, track_radius)

        if self.maximum() <= self.minimum():
            return

        handle = self._slider_sub_rect()
        if not handle.isValid():
            return

        if self.isSliderDown():
            handle_color = colors["pressed"]
        elif self._handle_hovered(handle):
            handle_color = colors["hover"]
        elif self._visual_expanded():
            handle_color = colors["hover"]
        else:
            handle_color = colors["handle"]

        handle_radius = min(handle.width(), handle.height()) / 2.0
        painter.setBrush(handle_color)
        painter.drawRoundedRect(handle, handle_radius, handle_radius)

    def _on_range_changed(self, minimum: int, maximum: int) -> None:
        if maximum > minimum:
            self.show()
        else:
            self.hide()

    def enterEvent(self, event) -> None:
        self.is_hovered = True
        self._set_groove_expanded(True)
        super().enterEvent(event)

    def leaveEvent(self, event) -> None:
        self.is_hovered = False
        self._last_handle_hovered = False
        if not self._slider_dragging:
            self._set_groove_expanded(False)
        super().leaveEvent(event)

    def focusInEvent(self, event) -> None:  # noqa: N802
        event.ignore()

    def _on_slider_pressed(self) -> None:
        self._slider_dragging = True
        self._set_groove_expanded(True)

    def _on_slider_released(self) -> None:
        self._slider_dragging = False
        if not self.underMouse():
            self._set_groove_expanded(False)

    def _on_value_changed(self, _value: int) -> None:
        self._repaint_if_handle_hover_changed()

    def wheelEvent(self, event) -> None:
        super().wheelEvent(event)
        self._repaint_if_handle_hover_changed()

    def mouseMoveEvent(self, event) -> None:
        super().mouseMoveEvent(event)
        self._repaint_if_handle_hover_changed()

    def _repaint_if_handle_hover_changed(self) -> None:
        handle = self._slider_sub_rect()
        hovered = self._handle_hovered(handle)
        if hovered == self._last_handle_hovered:
            return
        self._last_handle_hovered = hovered
        self.update()

    def cleanup(self) -> None:
        try:
            try:
                self.valueChanged.disconnect(self._on_value_changed)
            except TypeError:
                pass
            try:
                self.rangeChanged.disconnect(self._on_range_changed)
            except TypeError:
                pass
            try:
                self.sliderPressed.disconnect(self._on_slider_pressed)
            except TypeError:
                pass
            try:
                self.sliderReleased.disconnect(self._on_slider_released)
            except TypeError:
                pass
        except Exception as exc:
            from utils.logger import global_logger

            global_logger.error(f"清理自定义滚动条资源失败: {exc}")
