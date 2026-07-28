"""悬浮菜单圆角外壳：实色底板 + mask 裁切四角（Windows 上保证四角都是圆角）。"""

from __future__ import annotations

from PyQt6.QtCore import QRectF, Qt
from PyQt6.QtGui import QColor, QPainter, QPainterPath, QPen, QRegion


class RoundedPopupShellMixin:
    """实色圆角悬浮层：paint 实色圆角 + setMask 裁切窗体四角。"""

    shell_draw_border = True
    shell_call_super_paint = False

    def _init_rounded_shell(self) -> None:
        # 不依赖半透明窗体；用 mask 裁出四角圆角
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, False)
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        try:
            self.setAutoFillBackground(False)
        except Exception:
            pass
        self._popup_shell_path = None
        self._popup_shell_size = None
        self._popup_shell_radius = None
        try:
            self.setContentsMargins(0, 0, 0, 0)
        except Exception:
            pass

    def invalidate_rounded_shell(self) -> None:
        self._popup_shell_path = None
        self._popup_shell_size = None
        self._popup_shell_radius = None
        self._apply_rounded_mask()
        try:
            self.update()
        except RuntimeError:
            pass

    def shell_shadow_pad(self) -> int:
        return 0

    def shell_corner_radius(self) -> int:
        from components.common.floating_menu_style import floating_menu_radius_px

        return floating_menu_radius_px()

    def shell_fill_color(self) -> QColor:
        from components.common.floating_menu_style import floating_menu_fill_css

        return QColor(floating_menu_fill_css())

    def shell_border_color(self) -> QColor:
        from components.common.floating_menu_style import floating_menu_border_css

        return QColor(floating_menu_border_css())

    def _rounded_path(self) -> QPainterPath:
        radius = float(self.shell_corner_radius())
        size = self.size()
        path = self._popup_shell_path
        if (
            path is None
            or self._popup_shell_size != size
            or self._popup_shell_radius != radius
        ):
            path = QPainterPath()
            rect = QRectF(self.rect()).adjusted(0.5, 0.5, -0.5, -0.5)
            if rect.width() > 1 and rect.height() > 1:
                path.addRoundedRect(rect, radius, radius)
            self._popup_shell_path = path
            self._popup_shell_size = size
            self._popup_shell_radius = radius
        return path

    def _apply_rounded_mask(self) -> None:
        if self.width() <= 0 or self.height() <= 0:
            return
        path = self._rounded_path()
        if path.isEmpty():
            return
        self.setMask(QRegion(path.toFillPolygon().toPolygon()))

    def resizeEvent(self, event) -> None:  # noqa: N802
        super().resizeEvent(event)
        self._apply_rounded_mask()

    def showEvent(self, event) -> None:  # noqa: N802
        super().showEvent(event)
        self._apply_rounded_mask()

    def paintEvent(self, event) -> None:  # noqa: N802
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        path = self._rounded_path()
        if not path.isEmpty():
            painter.fillPath(path, self.shell_fill_color())
            if getattr(self, "shell_draw_border", True):
                pen = QPen(self.shell_border_color())
                pen.setWidth(1)
                painter.setPen(pen)
                painter.drawPath(path)
        painter.end()

        if getattr(self, "shell_call_super_paint", False):
            super().paintEvent(event)
