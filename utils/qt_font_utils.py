from PyQt6.QtGui import QFont


def ensure_positive_point_size(font: QFont, default_pt: int = 10) -> QFont:
    fixed = QFont(font)
    if fixed.pointSize() <= 0:
        fixed.setPointSize(default_pt)
    return fixed


def bold_header_font_for_widget(widget, default_pt: int = 10) -> QFont:
    font = ensure_positive_point_size(widget.font(), default_pt)
    font.setBold(True)
    return font

