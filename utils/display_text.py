"""显示宽度相关的文本截断。

卡片标题按「中文 13 / 英文 31」对齐：CJK 宽字符与 ASCII 使用互质权重，
使纯中文最多 13 字、纯英文最多 31 字，超出加省略号。
"""

from __future__ import annotations

from unicodedata import east_asian_width

# 中文 13 ↔ 英文 31：CJK 权重 31、ASCII 权重 13，上限 13*31
CARD_TITLE_MAX_CN = 13
CARD_TITLE_MAX_EN = 31
_CARD_TITLE_CJK_WEIGHT = CARD_TITLE_MAX_EN  # 31
_CARD_TITLE_EN_WEIGHT = CARD_TITLE_MAX_CN  # 13
CARD_TITLE_MAX_UNITS = CARD_TITLE_MAX_CN * CARD_TITLE_MAX_EN  # 403
CARD_TITLE_ELLIPSIS = "..."


def char_display_units(ch: str) -> int:
    """宽字符（中文等）按英文上限计权，窄字符按中文上限计权。"""
    if east_asian_width(ch) in ("W", "F"):
        return _CARD_TITLE_CJK_WEIGHT
    return _CARD_TITLE_EN_WEIGHT


def text_display_units(text: str) -> int:
    return sum(char_display_units(ch) for ch in text or "")


def truncate_by_display_units(
    text: str,
    max_units: int = CARD_TITLE_MAX_UNITS,
    *,
    ellipsis: str = CARD_TITLE_ELLIPSIS,
) -> str:
    """按显示宽度截断；超出则加省略号。"""
    raw = str(text or "")
    limit = max(0, int(max_units))
    if limit <= 0:
        return ""
    if text_display_units(raw) <= limit:
        return raw

    ellipsis_u = text_display_units(ellipsis)
    budget = limit - ellipsis_u
    if budget <= 0:
        return ellipsis[:limit] if ellipsis else ""

    used = 0
    out: list[str] = []
    for ch in raw:
        w = char_display_units(ch)
        if used + w > budget:
            break
        out.append(ch)
        used += w
    return "".join(out) + ellipsis


def truncate_card_title(text: str) -> str:
    """设备卡片标题：中文约 13 / 英文约 31，超出加 ..."""
    return truncate_by_display_units(text, CARD_TITLE_MAX_UNITS, ellipsis=CARD_TITLE_ELLIPSIS)
