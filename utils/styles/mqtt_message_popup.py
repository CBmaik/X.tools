"""QSS styles: mqtt_message_popup."""

from __future__ import annotations

from utils.design_tokens import color


def build_styles(*, down_arrow_path: str, calendar_path: str, dark: bool = True) -> dict[str, str]:
    del down_arrow_path, calendar_path
    bg = color("surface-elevated", dark=dark)
    fg = color("foreground", dark=dark)
    muted = color("muted", dark=dark)
    border = color("border", dark=dark)
    hover = "rgba(255, 255, 255, 0.1)" if dark else "rgba(0, 0, 0, 0.06)"
    return {
        "dialog": """QDialog {
                    background: transparent;
                    border: none;
                    border-radius: 12px;
                }""",
        "custom_title_bar": f"""background: {bg};
padding: 6px 10px;
border-top-left-radius: 12px;
border-top-right-radius: 12px;
border-bottom: 1px solid {border};
min-height: 24px;
max-height: 24px;""",
        "custom_title_label": f"""color: {fg};
font-size: 14px;
font-weight: bold;""",
        "custom_close_button": f"""QPushButton {{
background: transparent;
color: {muted};
border: none;
font-size: 16px;
padding: 0;
margin: 0;
text-align: center;
border-radius: 4px;
}}
QPushButton:hover {{
background: {hover};
color: {fg};
}}
QPushButton:pressed {{
background: rgba(255, 0, 0, 0.3);
}}""",
        "title": f"""color: {fg};
font-size: 16px;
font-weight: bold;
background: {bg};
padding: 10px;
border-radius: 4px;""",
        "title_bar": f"""background: {bg};
padding: 8px 0;
border-bottom: 1px solid {border};""",
        "content_area": f"""background: {bg};
border-radius: 4px;
padding: 10px;""",
        "message": f"""color: {fg};
font-size: 14px;
background: {bg};
padding: 8px;
border-radius: 4px;""",
        "meta_info": f"color: {muted}; font-size: 12px; background: transparent;",
        "countdown": f"color: {muted}; font-size: 12px; background: transparent;",
    }
