"""QSS styles: other_page."""

from __future__ import annotations


def build_styles(*, down_arrow_path: str, calendar_path: str) -> dict[str, str]:
    down_arrow_path = down_arrow_path.replace("\\", "/")
    return {
            'page': """background: transparent;
border-top-left-radius: 4px;
border-top-right-radius: 4px;
border-bottom-left-radius: 0px;
border-bottom-right-radius: 0px;""",
            'title': """color: white;
font-size: 18px;
font-weight: bold;""",
            'content': """color: white;
font-size: 14px;""",
        }
