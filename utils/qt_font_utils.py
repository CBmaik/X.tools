from __future__ import annotations

import re

from PyQt6.QtCore import QEvent, QObject
from PyQt6.QtGui import QFont
from PyQt6.QtWidgets import QApplication, QWidget

_PX_FONT_SIZE_RE = re.compile(r"font-size:\s*(\d+(?:\.\d+)?)px", re.IGNORECASE)


def normalize_stylesheet_fonts(stylesheet: str) -> str:
    """将 QSS 中 font-size: Npx 转为 pt，避免 Qt 内部 pointSize=-1 警告。"""

    def _replace(match: re.Match[str]) -> str:
        px = float(match.group(1))
        pt = max(1, round(px * 72.0 / 96.0))
        return f"font-size: {pt}pt"

    return _PX_FONT_SIZE_RE.sub(_replace, str(stylesheet or ""))


def font_needs_point_size_fix(font: QFont) -> bool:
    """QSS px 字号会使 pointSize() 为 -1 或仅保留 pixelSize()。"""
    return font.pointSize() <= 0 or font.pixelSize() > 0


def ensure_positive_point_size(font: QFont, default_pt: int = 10) -> QFont:
    """QSS 的 px 字号会使 pointSize() 为 -1，后续 setBold/setPointSize 会触发 Qt 警告。"""
    fixed = QFont(font)
    if fixed.pointSize() > 0 and fixed.pixelSize() <= 0:
        return fixed

    pixel = fixed.pixelSize()
    if pixel > 0:
        point = max(1, int(round(pixel * 72.0 / 96.0)))
    elif fixed.pointSize() > 0:
        point = fixed.pointSize()
    else:
        point = max(1, default_pt)
    fixed.setPointSize(point)
    return fixed


def fix_widget_font_if_needed(widget: QWidget, default_pt: int | None = None) -> None:
    """在 setStyleSheet 后同步修正 widget 字体，避免 pointSize=-1。"""
    if not font_needs_point_size_fix(widget.font()):
        return
    pt = default_pt if default_pt is not None else _default_pt_for_widget(widget)
    widget.setFont(ensure_positive_point_size(widget.font(), default_pt=pt))


def _default_pt_for_widget(widget: QWidget) -> int:
    app = QApplication.instance()
    if app is not None:
        pt = app.font().pointSize()
        if pt > 0:
            return pt
    return 10


class _FontPointSizeGuard(QObject):
    """StyleChange / Polish 兜底：父级 QSS 命中子控件时同步修正字体。"""

    def eventFilter(self, watched, event) -> bool:  # noqa: N802
        if (
            isinstance(watched, QWidget)
            and event.type() in (QEvent.Type.Polish, QEvent.Type.StyleChange)
            and font_needs_point_size_fix(watched.font())
        ):
            fix_widget_font_if_needed(watched)
        return False


def _patch_set_stylesheet() -> None:
    """每次 setStyleSheet 后立即修正字体，赶在 Qt 样式引擎 setBold 之前。"""
    if getattr(QWidget, "_font_guard_stylesheet_patched", False):
        return

    _orig_widget = QWidget.setStyleSheet

    def _widget_set_stylesheet(self, style: str) -> None:
        _orig_widget(self, normalize_stylesheet_fonts(style))
        fix_widget_font_if_needed(self)

    QWidget.setStyleSheet = _widget_set_stylesheet  # type: ignore[assignment]

    app_cls = QApplication
    _orig_app = app_cls.setStyleSheet

    def _app_set_stylesheet(self, style: str) -> None:
        _orig_app(self, normalize_stylesheet_fonts(style))
        for widget in self.allWidgets():
            if widget is not None and font_needs_point_size_fix(widget.font()):
                fix_widget_font_if_needed(widget)

    app_cls.setStyleSheet = _app_set_stylesheet  # type: ignore[assignment]
    QWidget._font_guard_stylesheet_patched = True


def install_font_point_size_guard(app: QApplication) -> None:
    if getattr(app, "_font_point_size_guard_installed", False):
        return
    _patch_set_stylesheet()
    app.installEventFilter(_FontPointSizeGuard(app))
    app._font_point_size_guard_installed = True


def configure_qtext_document_font(document, source: QWidget | QFont | None = None, *, default_pt: int = 13) -> QFont:
    """为 QTextDocument 设置合法默认字体，避免 setHtml + QSS px 触发 pointSize=-1 警告。"""
    if isinstance(source, QWidget):
        font = ensure_positive_point_size(source.font(), default_pt=default_pt)
    elif isinstance(source, QFont):
        font = ensure_positive_point_size(source, default_pt=default_pt)
    else:
        font = QFont()
        font.setPointSize(max(1, default_pt))
    document.setDefaultFont(font)
    return font


def apply_document_stylesheet(document, stylesheet: str) -> None:
    document.setDefaultStyleSheet(normalize_stylesheet_fonts(stylesheet))
