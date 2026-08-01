"""对话区共享 QSS / 文档样式：减少 message / thinking / plan / composer 重复。"""

from __future__ import annotations

from PyQt6.QtCore import Qt
from PyQt6.QtGui import QColor, QPalette
from PyQt6.QtWidgets import QTextBrowser

from utils import design_tokens as tokens
from utils.design_tokens import (
    CHAT_BODY_PX,
    CHAT_CODE_PX,
    CHAT_META_PX,
    CHAT_THINKING_PX,
    CHAT_TITLE_PX,
    font_stack,
)
from utils.theme_palette import is_app_dark, text_muted, text_primary, text_secondary

# 正文行高：中文长文更易扫读
CHAT_BODY_LH = 1.75
CHAT_META_LH = 1.5


def flatten_text_browser(browser: QTextBrowser) -> None:
    """去掉 QTextBrowser 默认白底，避免「灰井上叠白卡片」。"""
    browser.setAutoFillBackground(False)
    browser.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
    vp = browser.viewport()
    if vp is not None:
        vp.setAutoFillBackground(False)
        vp.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
    transparent = QColor(0, 0, 0, 0)
    for w in (browser, vp):
        if w is None:
            continue
        pal = w.palette()
        pal.setColor(QPalette.ColorRole.Base, transparent)
        pal.setColor(QPalette.ColorRole.Window, transparent)
        w.setPalette(pal)


def user_card_fill(*, dark: bool | None = None) -> str:
    """浅用户卡片底：略带 primary，不改 primary hex。"""
    resolved = is_app_dark() if dark is None else bool(dark)
    # 更淡底色，靠对比读字而非「灰卡片」
    alpha = 0.08 if resolved else 0.05
    return tokens.primary_rgba(alpha, dark=resolved)


def focus_ring_qss(selector: str, *, dark: bool | None = None) -> str:
    """1px focus ring（ring + focus-ring-bg）。"""
    resolved = is_app_dark() if dark is None else bool(dark)
    ring = tokens.color("ring", dark=resolved)
    focus_bg = tokens.color("focus-ring-bg", dark=resolved)
    return f"""
    {selector}:focus {{
        border: 1px solid {ring};
        background: {focus_bg};
        outline: none;
    }}
    """


def ghost_icon_btn_qss(
    *object_names: str,
    dark: bool | None = None,
    size_px: int = 28,
) -> str:
    """16px 字形的幽灵图标按钮 + focus ring。"""
    resolved = is_app_dark() if dark is None else bool(dark)
    muted = text_muted()
    accent = tokens.color("primary", dark=resolved)
    hover = tokens.state_layer_hover(dark=resolved)
    ui = font_stack("ui")
    parts: list[str] = []
    for name in object_names:
        sel = f"QPushButton#{name}"
        parts.append(
            f"""
            {sel} {{
                color: {muted};
                border: 1px solid transparent;
                background: transparent;
                font-family: {ui};
                font-size: 16px;
                font-weight: 400;
                padding: 0;
                margin: 0;
                min-width: {size_px}px;
                max-width: {size_px}px;
                min-height: {size_px}px;
                max-height: {size_px}px;
                border-radius: {tokens.radius("sm")}px;
            }}
            {sel}:hover {{
                color: {accent};
                background: {hover};
            }}
            {sel}:disabled {{
                color: {muted};
                background: transparent;
            }}
            """
        )
        parts.append(focus_ring_qss(sel, dark=resolved))
    return "\n".join(parts)


def assistant_doc_css(*, dark: bool | None = None) -> str:
    """助手正文：高对比正文 + 疏朗行高，装饰尽量少。"""
    resolved = is_app_dark() if dark is None else bool(dark)
    fg = text_primary()
    secondary = text_secondary()
    border = tokens.color("border-subtle", dark=resolved)
    inset = tokens.color("surface-inset", dark=resolved)
    ui = font_stack("ui")
    mono = font_stack("mono")
    return f"""
    .tm-assistant-doc {{
        color: {fg};
        font-size: {CHAT_BODY_PX}px;
        font-family: {ui};
        line-height: {CHAT_BODY_LH};
        background: transparent;
    }}
    .tm-assistant-result {{
        color: {fg};
        font-size: {CHAT_BODY_PX}px;
        font-family: {ui};
        line-height: {CHAT_BODY_LH};
        margin-top: 0;
        padding: 0 0 2px 0;
        background: transparent;
    }}
    .tm-assistant-result .xm-h1 {{
        color: {fg};
        font-size: {CHAT_TITLE_PX + 1}px;
        font-weight: 650;
        margin: 2px 0 10px 0;
        padding: 0;
        border: none;
        border-left: none;
        border-bottom: none;
        line-height: 1.35;
        letter-spacing: -0.01em;
    }}
    .tm-assistant-result .xm-h2 {{
        color: {fg};
        font-size: {CHAT_TITLE_PX}px;
        font-weight: 650;
        margin: 18px 0 8px 0;
        padding: 0;
        border: none;
        border-left: none;
        line-height: 1.4;
    }}
    .tm-assistant-result .xm-h3 {{
        color: {fg};
        font-size: {CHAT_BODY_PX}px;
        font-weight: 600;
        margin: 14px 0 6px 0;
        padding: 0;
        border: none;
        border-left: none;
        line-height: 1.4;
    }}
    .tm-assistant-result .xm-p {{
        color: {fg};
        font-size: {CHAT_BODY_PX}px;
        line-height: {CHAT_BODY_LH};
        margin: 0 0 12px 0;
    }}
    .tm-assistant-result ul, .tm-assistant-result ol {{
        margin: 0 0 12px 0;
        padding-left: 1.4em;
    }}
    .tm-assistant-result li {{
        margin: 0 0 4px 0;
        line-height: {CHAT_BODY_LH};
    }}
    .tm-assistant-result li > .xm-p {{
        margin: 0 0 4px 0;
    }}
    .tm-assistant-result blockquote, .tm-assistant-result .xm-quote {{
        margin: 0 0 12px 0;
        padding: 2px 0 2px 10px;
        border-left: 2px solid {border};
        background: transparent;
        color: {secondary};
        border-radius: 0;
    }}
    .tm-assistant-result hr {{
        border: none;
        border-top: 1px solid {border};
        margin: 16px 0;
    }}
    .tm-assistant-result code, .tm-assistant-result .xm-code {{
        font-family: {mono};
        font-size: {CHAT_CODE_PX}px;
        background: {inset};
        border: none;
        border-radius: 4px;
        padding: 1px 5px;
        color: {fg};
    }}
    .tm-assistant-result pre, .tm-assistant-result .xm-pre,
    .tm-assistant-result .xm-code-block {{
        background: {inset};
        border: none;
        border-radius: {tokens.radius("md")}px;
        padding: 12px 14px;
        font-family: {mono};
        font-size: {CHAT_CODE_PX}px;
        line-height: 1.6;
        margin: 0 0 14px 0;
        color: {fg};
    }}
    .tm-assistant-result table, .tm-assistant-result .xm-table {{
        border-collapse: collapse;
        width: 100%;
        font-size: {CHAT_BODY_PX - 1}px;
        margin: 0 0 14px 0;
        line-height: {CHAT_META_LH};
    }}
    .tm-assistant-result th, .tm-assistant-result td {{
        border: none;
        border-bottom: 1px solid {border};
        padding: 8px 10px;
        text-align: left;
        vertical-align: top;
    }}
    .tm-assistant-result th {{
        font-weight: 600;
        color: {secondary};
        background: transparent;
    }}
    .tm-streaming .tm-plain {{
        color: {secondary};
        font-size: {CHAT_BODY_PX}px;
        line-height: {CHAT_BODY_LH};
        font-family: {ui};
    }}
    .tm-streaming {{
        color: {secondary};
    }}
    .tm-plain {{
        color: {fg};
        line-height: {CHAT_BODY_LH};
        word-break: break-word;
        font-family: {ui};
        font-size: {CHAT_BODY_PX}px;
    }}
    """


def ghost_small_btn_qss(
    object_name: str,
    *,
    dark: bool | None = None,
) -> str:
    """Error Retry 等 ghost 小按钮。"""
    resolved = is_app_dark() if dark is None else bool(dark)
    muted = text_muted()
    fg = text_primary()
    hover = tokens.state_layer_hover(dark=resolved)
    ui = font_stack("ui")
    sel = f"QPushButton#{object_name}"
    return f"""
    {sel} {{
        background: transparent;
        color: {muted};
        border: 1px solid transparent;
        border-radius: {tokens.radius("sm")}px;
        padding: 2px 8px;
        font-family: {ui};
        font-size: {CHAT_META_PX}px;
        min-height: 22px;
    }}
    {sel}:hover {{
        color: {fg};
        background: {hover};
    }}
    """ + focus_ring_qss(sel, dark=resolved)


# 对话列内容宽度与 composer 对齐
CHAT_CONTENT_MAX = 1040
CHAT_CONTENT_MIN = 360
