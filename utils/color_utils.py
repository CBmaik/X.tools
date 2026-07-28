from __future__ import annotations

from PyQt6.QtGui import QColor


def qcolor_from_css(css: str) -> QColor:
    """Parse #hex or rgba(r,g,b,a) theme token strings for QPainter."""
    normalized = str(css or "").strip()
    if not normalized:
        return QColor()
    if normalized.startswith("#"):
        color = QColor(normalized)
        return color if color.isValid() else QColor()
    if normalized.startswith("rgba(") and normalized.endswith(")"):
        parts = [part.strip() for part in normalized[5:-1].split(",")]
        if len(parts) == 4:
            try:
                red = int(parts[0])
                green = int(parts[1])
                blue = int(parts[2])
                alpha = int(float(parts[3]) * 255)
                return QColor(red, green, blue, alpha)
            except ValueError:
                return QColor()
    color = QColor(normalized)
    return color if color.isValid() else QColor()


def qss_color(css: str) -> str:
    """主题 token 转 QSS 颜色（#AARRGGBB），避免 rgba() 在样式表中失效。"""
    color = qcolor_from_css(css)
    if not color.isValid():
        return str(css or "transparent")
    return color.name(QColor.NameFormat.HexArgb)
