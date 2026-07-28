"""统一弹窗圆角外壳：透明窗体 + paintEvent 自绘实色圆角底板。"""

from __future__ import annotations

from PyQt6.QtCore import Qt, QRectF
from PyQt6.QtGui import QColor, QPainter, QPainterPath, QPen


class RoundedDialogShellMixin:
    """供 ModalDialog / 独立 QDialog 混入。

    - 窗体透明，四角透出蒙版
    - paintEvent 绘制 radius(lg) 圆角底板、描边与轻投影
    - 子类可通过 shell_fill_token 覆盖底色 token（默认 surface-elevated）
    """

    rounded_shell_enabled = True
    shell_fill_token = "surface-elevated"
    shell_draw_border = True
    shell_shadow_token = "sm"
    # QMenu 等需在壳层绘制后再画子项时设为 True
    shell_call_super_paint = False

    def _init_rounded_shell(self) -> None:
        if not getattr(self, "rounded_shell_enabled", True):
            return
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
        self._shell_path_cache = None
        self._shell_cache_size = None
        self._shell_cache_radius = None
        self._shell_cache_pad = None
        self._sync_shell_content_margins()

    def invalidate_rounded_shell(self) -> None:
        self._shell_path_cache = None
        self._shell_cache_size = None
        self._shell_cache_radius = None
        self._shell_cache_pad = None
        self._sync_shell_content_margins()
        try:
            self.update()
        except RuntimeError:
            pass

    def shell_shadow_pad(self) -> int:
        if not getattr(self, "rounded_shell_enabled", True):
            return 0
        try:
            from utils.design_tokens import shadow_spec
            from utils.theme_palette import is_app_dark

            token = getattr(self, "shell_shadow_token", None) or "sm"
            return int(shadow_spec(token, dark=is_app_dark())["pad"])
        except Exception:
            return 8

    def shell_shadow_spec(self):
        try:
            from utils.design_tokens import shadow_spec
            from utils.theme_palette import is_app_dark

            token = getattr(self, "shell_shadow_token", None) or "sm"
            return shadow_spec(token, dark=is_app_dark())
        except Exception:
            return {"pad": 8, "blur_steps": 7, "offset_y": 2, "alpha": 50}

    def _sync_shell_content_margins(self) -> None:
        """用 widget contentsMargins 为阴影带留白，不覆盖子 layout 自身边距。"""
        pad = self.shell_shadow_pad()
        try:
            self.setContentsMargins(pad, pad, pad, pad)
        except Exception:
            pass

    @staticmethod
    def shell_corner_radius() -> int:
        from utils.design_tokens import radius

        return int(radius("lg"))

    def shell_fill_color(self) -> QColor:
        from utils.design_tokens import color
        from utils.theme_palette import is_app_dark

        token = getattr(self, "shell_fill_token", None) or "surface-elevated"
        return QColor(color(token, dark=is_app_dark()))

    def shell_border_color(self) -> QColor:
        from utils.design_tokens import color
        from utils.theme_palette import is_app_dark

        dark = is_app_dark()
        border = color("border", dark=dark)
        if not border or border == "transparent":
            border = color("border-subtle", dark=dark)
        return QColor(border)

    def paintEvent(self, event):  # noqa: N802 — Qt API
        if not getattr(self, "rounded_shell_enabled", True):
            super().paintEvent(event)
            return

        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        radius = self.shell_corner_radius()
        pad = self.shell_shadow_pad()
        size = self.size()
        cache = getattr(self, "_shell_path_cache", None)
        if (
            cache is None
            or getattr(self, "_shell_cache_size", None) != size
            or getattr(self, "_shell_cache_radius", None) != radius
            or getattr(self, "_shell_cache_pad", None) != pad
        ):
            path = QPainterPath()
            content = self.rect().adjusted(pad, pad, -pad, -pad)
            path.addRoundedRect(
                float(content.x()) + 0.5,
                float(content.y()) + 0.5,
                float(content.width()) - 1.0,
                float(content.height()) - 1.0,
                float(radius),
                float(radius),
            )
            self._shell_path_cache = path
            self._shell_cache_size = size
            self._shell_cache_radius = radius
            self._shell_cache_pad = pad
            cache = path

        if pad > 0:
            from utils.chrome_shadow import paint_rounded_drop_shadow

            content = self.rect().adjusted(pad, pad, -pad, -pad)
            paint_rounded_drop_shadow(
                painter,
                QRectF(content),
                float(radius),
                self.shell_shadow_spec(),
            )

        painter.fillPath(cache, self.shell_fill_color())
        if getattr(self, "shell_draw_border", True):
            pen = QPen(self.shell_border_color())
            pen.setWidth(1)
            painter.setPen(pen)
            painter.drawPath(cache)
        painter.end()
        if getattr(self, "shell_call_super_paint", False):
            super().paintEvent(event)
