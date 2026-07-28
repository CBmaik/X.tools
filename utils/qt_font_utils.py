"""Qt 字体辅助：避免 Windows 等平台默认 QFont pointSize=-1 触发 QFont::setPointSize 警告。"""

from __future__ import annotations

import re

from PyQt6.QtGui import QFont
from PyQt6.QtWidgets import QWidget


def ensure_positive_point_size(font: QFont, default_pt: int = 10) -> QFont:
    """返回带合法 pointSize 的字体副本。

    Windows 等平台默认 QFont 常为 pointSize=-1；QSS 的 font-size: Npx 也会留下
    pointSize=-1 + pixelSize>0。直接用于 QFontMetrics、setBold 等会触发
    「QFont::setPointSize: Point size <= 0 (-1)」。统一落到显式正 pointSize。
    """
    out = QFont(font)
    pt_f = float(out.pointSizeF())
    if pt_f > 0 and int(out.pixelSize()) <= 0:
        out.setPointSize(max(1, int(round(pt_f))))
        return out

    px = int(out.pixelSize())
    if px > 0:
        # px → pt（96dpi），并清掉仅 pixel 度量，避免后续 setBold 仍读到 -1
        out.setPointSize(max(1, int(round(px * 72.0 / 96.0))))
        return out

    pt_i = int(out.pointSize())
    if pt_i > 0:
        out.setPointSize(max(1, pt_i))
        return out

    out.setPointSize(max(1, default_pt))
    return out


def bold_header_font_for_widget(widget, min_pt: int = 11, fallback_pt: int = 15) -> QFont:
    """为 QHeaderView 构造粗体字体：先落到正 pointSize，再 setBold。"""
    base = ensure_positive_point_size(widget.font(), default_pt=fallback_pt)
    family = (base.family() or "").strip() or QFont().defaultFamily()
    header = QFont(family)
    pt = float(base.pointSizeF())
    if pt > 0:
        target = max(pt, float(min_pt)) + 2.0
        header.setPointSize(max(int(round(target)), 1))
    else:
        header.setPointSize(fallback_pt)
    header.setBold(True)
    return header


_PX_FONT_SIZE_RE = re.compile(r"font-size:\s*(\d+(?:\.\d+)?)px", re.IGNORECASE)


def normalize_stylesheet_fonts(stylesheet: str) -> str:
    """将 QSS 中 font-size: Npx 转为 pt，避免 Qt 内部 pointSize=-1 警告。"""

    def _replace(match: re.Match[str]) -> str:
        px = float(match.group(1))
        pt = max(1, round(px * 72.0 / 96.0))
        return f"font-size: {pt}pt"

    return _PX_FONT_SIZE_RE.sub(_replace, str(stylesheet or ""))


def configure_qtext_document_font(
    document, source: QWidget | QFont | None = None, *, default_pt: int = 13
) -> QFont:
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
