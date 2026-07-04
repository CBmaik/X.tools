"""JSON 编辑器样式（MQTT 日志/自定义消息等复用，与 HTTP 工作区无关）。"""

from __future__ import annotations

from utils.theme_palette import is_app_dark, text_primary


def _scrollbar_embedded_css() -> str:
    handle = "rgba(255, 255, 255, 0.22)" if is_app_dark() else "rgba(0, 0, 0, 0.18)"
    return f"""
            QScrollBar:vertical {{
                background: transparent;
                width: 6px;
                margin: 2px 0;
            }}
            QScrollBar::handle:vertical {{
                background: {handle};
                border-radius: 3px;
                min-height: 24px;
            }}
            QScrollBar::handle:vertical:hover {{
                background: rgba(13, 148, 136, 0.45);
            }}
            QScrollBar::add-line:vertical,
            QScrollBar::sub-line:vertical {{
                height: 0;
                background: transparent;
            }}
            QScrollBar::add-page:vertical,
            QScrollBar::sub-page:vertical {{
                background: transparent;
            }}
            QScrollBar:horizontal {{
                background: transparent;
                height: 6px;
                margin: 0 2px;
            }}
            QScrollBar::handle:horizontal {{
                background: {handle};
                border-radius: 3px;
                min-width: 24px;
            }}
            QScrollBar::handle:horizontal:hover {{
                background: rgba(13, 148, 136, 0.45);
            }}
            QScrollBar::add-line:horizontal,
            QScrollBar::sub-line:horizontal {{
                width: 0;
                background: transparent;
            }}
            QScrollBar::add-page:horizontal,
            QScrollBar::sub-page:horizontal {{
                background: transparent;
            }}
    """


def json_editor_stylesheet() -> str:
    """JSON 编辑/展示：无额外底板与边框，沿用页面背景。"""
    return f"""
        QTextEdit {{
            background: transparent;
            background-color: transparent;
            color: {text_primary()};
            border: none;
            border-radius: 0;
            padding: 10px 4px;
            font-family: 'Consolas', 'Courier New', monospace;
            font-size: 12px;
            line-height: 1.45;
            outline: none;
            selection-background-color: rgba(13, 148, 136, 0.35);
        }}
        QTextEdit:focus {{
            border: none;
            outline: none;
        }}
        {_scrollbar_embedded_css()}
    """
