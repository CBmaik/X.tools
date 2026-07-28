from __future__ import annotations

import hashlib
import re

from PyQt6.QtCore import QRect, QRectF, Qt
from PyQt6.QtGui import QColor, QFontMetrics, QPainter

from components.alm.support.app_tooltip import text_is_elided
from utils.qt_font_utils import ensure_positive_point_size
from PyQt6.QtWidgets import QHBoxLayout, QLabel, QSizePolicy, QWidget

MEMBER_AVATAR_COLORS = (
    "#e74c3c",
    "#e67e22",
    "#f39c12",
    "#27ae60",
    "#16a085",
    "#2980b9",
    "#8e44ad",
    "#c0392b",
    "#d35400",
    "#2c3e50",
)


def member_display_name(raw_name: str) -> str:
    text = str(raw_name or "").strip()
    if not text:
        return ""
    return text.split("(", 1)[0].strip() or text


_UUID_SUFFIX_PATTERN = re.compile(r"\s*\(([A-Za-z0-9]{6,12})\)\s*$")


def _is_uuid_token(token: str) -> bool:
    normalized = str(token or "").strip()
    if not normalized or normalized.isdigit():
        return False
    return bool(re.fullmatch(r"[A-Za-z0-9]{6,12}", normalized) and re.search(r"[A-Za-z]", normalized))


def member_search_display_text(raw_name: str) -> str:
    """Drop trailing uuid parenthetical; keep name and numeric key if present."""
    text = str(raw_name or "").strip()
    if not text:
        return ""

    while True:
        match = _UUID_SUFFIX_PATTERN.search(text)
        if match is None or not _is_uuid_token(match.group(1)):
            break
        text = text[: match.start()].rstrip()
    return text


def format_member_search_row(name: str, key: str = "", uuid: str = "") -> str:
    normalized_name = str(name or "").strip()
    if not normalized_name:
        return ""
    normalized_key = str(key or "").strip()
    if normalized_key:
        return f"{normalized_name}({normalized_key})"
    return normalized_name


def member_search_selection_name(raw_name: str) -> str:
    return member_display_name(member_search_display_text(raw_name))


def member_name_initial(raw_name: str) -> str:
    name = member_display_name(raw_name)
    if not name:
        return "?"
    return name[-1]


def _is_cjk_name_char(ch: str) -> bool:
    if not ch:
        return False
    code = ord(ch)
    return (
        0x4E00 <= code <= 0x9FFF
        or 0x3400 <= code <= 0x4DBF
        or 0x3007 == code
    )


def member_avatar_initials(raw_name: str) -> str:
    """登录头像缩写：去括号工号后，1 字全显、2 字全显、3 字及以上取末 2 字（如 张小明→小明）。"""
    name = member_display_name(raw_name).replace(" ", "")
    if not name:
        return "?"
    compact = "".join(ch for ch in name if not ch.isspace())
    if not compact:
        return "?"
    if all(_is_cjk_name_char(ch) for ch in compact):
        if len(compact) <= 2:
            return compact
        return compact[-2:]
    tokens = [part for part in re.split(r"\s+", member_display_name(raw_name).strip()) if part]
    if len(tokens) >= 2:
        return "".join(token[0] for token in tokens[:2]).upper()[:2]
    if len(compact) <= 2:
        return compact.upper()
    return compact[:2].upper()


def member_avatar_color(raw_name: str) -> str:
    name = member_display_name(raw_name)
    if not name:
        return MEMBER_AVATAR_COLORS[0]
    digest = hashlib.md5(name.encode("utf-8")).hexdigest()
    index = int(digest[:8], 16) % len(MEMBER_AVATAR_COLORS)
    return MEMBER_AVATAR_COLORS[index]


def paint_member_avatar(painter: QPainter, avatar_rect: QRect, raw_name: str) -> None:
    """在 QPainter 上绘制圆形成员头像（与 MemberAvatarLabel 配色一致）。"""
    normalized = str(raw_name or "").strip()
    if not normalized:
        return
    from components.alm.ui.icon_paint_utils import apply_icon_render_hints

    painter.save()
    apply_icon_render_hints(painter)
    painter.setPen(Qt.PenStyle.NoPen)
    painter.setBrush(QColor(member_avatar_color(normalized)))
    painter.drawEllipse(QRectF(avatar_rect))
    painter.setPen(QColor("#ffffff"))
    painter.drawText(
        avatar_rect,
        int(Qt.AlignmentFlag.AlignCenter),
        member_name_initial(normalized),
    )
    painter.restore()


class MemberAvatarLabel(QLabel):
    def __init__(self, raw_name: str, *, size: int = 22, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("MemberAvatar")
        self.setFixedSize(size, size)
        self.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.setText(member_name_initial(raw_name))
        color = member_avatar_color(raw_name)
        radius = size // 2
        self.setStyleSheet(
            f"""
            QLabel#MemberAvatar {{
                background: {color};
                color: #ffffff;
                border-radius: {radius}px;
                font-size: {max(10, size // 2)}px;
                font-weight: 600;
            }}
            """
        )
        pt = max(8, size // 2)
        self.setFont(ensure_positive_point_size(self.font(), default_pt=pt))

    def set_member_name(self, raw_name: str) -> None:
        """更新显示姓名与配色（复用同一控件，避免布局 replace）。"""
        size = self.width() or 22
        self.setText(member_name_initial(raw_name))
        color = member_avatar_color(raw_name)
        radius = size // 2
        self.setStyleSheet(
            f"""
            QLabel#MemberAvatar {{
                background: {color};
                color: #ffffff;
                border-radius: {radius}px;
                font-size: {max(10, size // 2)}px;
                font-weight: 600;
            }}
            """
        )


class MemberNameWidget(QWidget):
    def __init__(
        self,
        raw_name: str,
        *,
        avatar_size: int = 22,
        text_style: str = "",
        cell_margins: tuple[int, int, int, int] | None = None,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        self.setAutoFillBackground(False)
        self.setStyleSheet("background: transparent;")
        self._full_text = ""
        self._tooltip_text = ""
        layout = QHBoxLayout(self)
        if cell_margins is not None:
            layout.setContentsMargins(*cell_margins)
        else:
            layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(8)

        full_name = member_search_display_text(str(raw_name or "").strip())
        display_name = member_display_name(full_name)
        self._full_text = display_name or str(raw_name or "").strip()
        self._tooltip_text = full_name if full_name and full_name != display_name else str(raw_name or "").strip()
        if display_name or raw_name:
            layout.addWidget(MemberAvatarLabel(raw_name, size=avatar_size))

        name_label = QLabel(display_name or str(raw_name or "").strip())
        name_label.setObjectName("MemberNameLabel")
        name_label.setWordWrap(False)
        name_label.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        if text_style:
            name_label.setStyleSheet(text_style)
        name_label.setFont(ensure_positive_point_size(name_label.font(), default_pt=12))
        name_label.setAlignment(
            Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft
        )
        self.name_label = name_label
        self._update_elided_text()
        layout.addWidget(name_label, 1)

    def _update_elided_text(self) -> None:
        if not hasattr(self, "name_label"):
            return

        metrics = QFontMetrics(self.name_label.font())
        available_width = max(0, self.name_label.contentsRect().width())
        if available_width <= 0:
            available_width = 240

        text = self._full_text
        elided_text = metrics.elidedText(text, Qt.TextElideMode.ElideRight, available_width)
        self.name_label.setText(elided_text)
        show_tip = self._tooltip_text and text_is_elided(
            metrics, text, available_width, inset=0
        )
        self.setToolTip(self._tooltip_text if show_tip else "")

    def resizeEvent(self, event) -> None:
        super().resizeEvent(event)
        self._update_elided_text()
