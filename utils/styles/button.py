"""QSS styles: button.

扁平商业化主题：Primary Teal #0D9488，Secondary 描边 ghost。
"""

from __future__ import annotations

from utils.design_tokens import color, primary_rgba, radius


def build_styles(*, down_arrow_path: str, calendar_path: str) -> dict[str, str]:
    down_arrow_path = down_arrow_path.replace("\\", "/")
    fg = color("foreground", dark=True)
    color("muted", dark=True)
    elevated = color("surface-elevated", dark=True)
    color("border", dark=True)
    color("primary", dark=True)
    color("primary-hover", dark=True)
    color("on-primary", dark=True)
    focus_bg = color("focus-ring-bg", dark=True)
    radius("sm")
    return {
            'settings': f"""QPushButton {{
            background: transparent;
            border: none;
            font-size: 12px;
            color: {fg};
            text-align: center;
        }}
        QPushButton:pressed {{
            background: {elevated};
            color: {fg};
        }}
        QPushButton:focus {{
            outline: none;
            background: transparent;
            color: {fg};
        }}
        QPushButton:focus-visible {{
            outline: none;
            background: {focus_bg};
            color: {fg};
            border-radius: 4px;
        }}
        QPushButton:hover {{
            background: {elevated};
            color: {fg};
        }}""",
            # 侧栏切换：紧凑命中区 + 悬停圆角，避免 40px 大方底
            'sidebar_menu': f"""QPushButton {{
            background: transparent;
            border: none;
            font-size: 14px;
            color: {fg};
            text-align: center;
            padding: 0px;
            border-radius: 4px;
        }}
        QPushButton:pressed {{
            background: {elevated};
            color: {fg};
            border-radius: 4px;
        }}
        QPushButton:focus {{
            outline: none;
            background: transparent;
            color: {fg};
        }}
        QPushButton:focus-visible {{
            outline: none;
            background: {focus_bg};
            color: {fg};
            border-radius: 4px;
        }}
        QPushButton:hover {{
            background: {elevated};
            color: {fg};
            border-radius: 4px;
        }}""",
            'settings_active': """QPushButton {
            background: rgba(255, 255, 255, 0.1);
            border: none;
            font-size: 12px;
            color: white;
            text-align: center;
            border-radius: 15px;
        }
        QPushButton:pressed {
            background: rgba(255, 255, 255, 0.3);
            color: white;
            border-radius: 15px;
        }
        QPushButton:focus {
            outline: none;
            background: rgba(255, 255, 255, 0.1);
            color: white;
            border-radius: 15px;
        }
        QPushButton:focus-visible {
            outline: none;
            background: rgba(255, 255, 255, 0.2);
            color: white;
            border-radius: 15px;
        }
        QPushButton:hover {
            background: rgba(255, 255, 255, 0.2);
            color: white;
            border-radius: 15px;
        }""",
            'settings_text_button': """QPushButton {
            background: rgba(80, 80, 80, 0.4);
            border: none;
            font-size: 11px;
            font-weight: 500;
            color: rgba(255, 255, 255, 0.9);
            text-align: center;
            border-radius: 6px;
            padding: 0px 6px;
            margin: 0px;
            min-height: 26px;
            max-height: 26px;
            height: 26px;
        }
        QPushButton:pressed {
            background: rgba(80, 80, 80, 0.6);
            color: white;
            border-radius: 6px;
        }
        QPushButton:focus {
            outline: none;
            background: rgba(80, 80, 80, 0.4);
            color: rgba(255, 255, 255, 0.9);
            border-radius: 6px;
        }
        QPushButton:focus-visible {
            outline: none;
            background: rgba(13, 148, 136, 0.4);
            color: white;
            border-radius: 6px;
        }
        QPushButton:hover {
            background: rgba(80, 80, 80, 0.55);
            color: white;
            border-radius: 6px;
        }""",
            'settings_text_button_active': """QPushButton {
            background: rgba(13, 148, 136, 0.5);
            border: none;
            font-size: 11px;
            font-weight: 500;
            color: white;
            text-align: center;
            border-radius: 6px;
            padding: 0px 6px;
            margin: 0px;
            min-height: 26px;
            max-height: 26px;
            height: 26px;
        }
        QPushButton:pressed {
            background: rgba(13, 148, 136, 0.6);
            color: white;
            border-radius: 6px;
        }
        QPushButton:focus {
            outline: none;
            background: rgba(13, 148, 136, 0.5);
            color: white;
            border-radius: 6px;
        }
        QPushButton:focus-visible {
            outline: none;
            background: rgba(13, 148, 136, 0.6);
            color: white;
            border-radius: 6px;
        }
        QPushButton:hover {
            background: rgba(13, 148, 136, 0.6);
            color: white;
            border-radius: 6px;
        }""", 
            'close': """QPushButton {
            background: transparent;
            border: none;
            font-size: 16px;
            color: rgba(255, 255, 255, 0.65);
            text-align: center;
        }
        QPushButton:pressed {
            background: rgba(255, 255, 255, 0.18);
            color: #ffffff;
        }
        QPushButton:focus {
            outline: none;
            background: transparent;
            color: rgba(255, 255, 255, 0.65);
        }
        QPushButton:focus-visible {
            outline: none;
            background: rgba(255, 255, 255, 0.08);
            color: #ffffff;
            border-radius: 4px;
        }
        QPushButton:hover {
            background: rgba(255, 255, 255, 0.12);
            color: #ffffff;
        }""",
            'add_tab': """QPushButton {
            background: #2e3033;
            border: 1px solid rgba(255, 255, 255, 0.12);
            border-radius: 6px;
            font-size: 16px;
            font-weight: 500;
            color: rgba(255, 255, 255, 0.92);
            text-align: center;
            padding: 0;
            outline: none;
        }
        QPushButton:pressed {
            background: rgba(255, 255, 255, 0.14);
            color: #ffffff;
        }
        QPushButton:focus {
            outline: none;
            border: 1px solid rgba(255, 255, 255, 0.12);
        }
        QPushButton:focus-visible {
            outline: none;
            border: 1px solid rgba(13, 148, 136, 0.55);
        }
        QPushButton:hover {
            background: #35383c;
            border-color: rgba(255, 255, 255, 0.2);
            color: #ffffff;
        }""",
            'window_control': """QPushButton {
            background: transparent;
            border: none;
            border-radius: 3px;
            padding: 0px;
            font-size: 16px;
            color: #e8e8e8;
            text-align: center;
        }
        QPushButton:pressed {
            background: rgba(96, 96, 96, 0.55);
            color: #e8e8e8;
        }
        QPushButton:focus {
            outline: none;
            background: transparent;
            color: #e8e8e8;
        }
        QPushButton:focus-visible {
            outline: none;
            background: transparent;
            color: #e8e8e8;
        }
        QPushButton:hover {
            background: rgba(128, 128, 128, 0.45);
            color: #e8e8e8;
        }""",
            'window_control_close': """QPushButton {
            background: transparent;
            border: none;
            border-radius: 3px;
            padding: 0;
            margin: 0;
            font-size: 16px;
            color: rgba(255, 255, 255, 0.65);
            text-align: center;
        }
        QPushButton:pressed {
            background: rgba(255, 255, 255, 0.18);
            color: #ffffff;
        }
        QPushButton:focus {
            outline: none;
            background: #E81123;
            color: #ffffff;
        }
        QPushButton:focus-visible {
            outline: none;
            background: #E81123;
            color: #ffffff;
        }
        QPushButton:hover {
            background: #E81123;
            color: #ffffff;
        }""",
            'dropdown_option': """QPushButton {
                background: transparent;
                color: white;
                border: none;
                text-align: left;
                padding: 10px 16px;
                font-size: 14px;
                border-radius: 4px;
                margin: 2px 0;
            }
            QPushButton:pressed {
                background: rgba(149, 165, 166, 0.3);
            }
            QPushButton:focus {
                outline: none;
            }
            QPushButton:focus-visible {
                outline: none;
                background: rgba(13, 148, 136, 0.3);
                color: white;
            }
            QPushButton:hover {
                background: rgba(149, 165, 166, 0.2);
            }""",
            'loop_interval': """QPushButton {
    background-color: #3a3d40;
    color: #f0f0f0;
    border: 1px solid #505358;
    border-radius: 4px;
    font-size: 20px;
    margin-top: 4px;
    margin-right: 10px;
}
QPushButton:!checked:hover {
    background-color: #484b50;
    color: #ffffff;
}
QPushButton:pressed {
    background-color: #35383b;
    color: #ffffff;
}
QPushButton:checked {
    background-color: #0D9488;
    color: #ffffff;
    border-color: #0D9488;
}
QPushButton:checked:hover {
    background-color: #14B8A6;
    color: #ffffff;
}
QPushButton:focus {
    outline: none;
}
QPushButton:focus-visible {
    outline: none;
    border: 1px solid rgba(13, 148, 136, 0.8);
}""",
            'loop_interval_left': """QPushButton {
    background-color: #3a3d40;
    color: #f0f0f0;
    border: 1px solid #505358;
    border-top-left-radius: 18px;
    border-bottom-left-radius: 18px;
    border-top-right-radius: 0px;
    border-bottom-right-radius: 0px;
    border-right: none;
    font-size: 20px;
    margin: 4px 0 0 0;
    padding: 0 15px;
}
QPushButton:!checked:hover {
    background-color: #484b50;
    color: #ffffff;
}
QPushButton:pressed {
    background-color: #35383b;
    color: #ffffff;
}
QPushButton:checked {
    background-color: #0D9488;
    color: #ffffff;
    border-color: #0D9488;
}
QPushButton:checked:hover {
    background-color: #14B8A6;
    color: #ffffff;
}
QPushButton:focus {
    outline: none;
}
QPushButton:focus-visible {
    outline: none;
    border: 1px solid rgba(13, 148, 136, 0.8);
}""",
            'loop_interval_right': """QPushButton {
    background-color: #3a3d40;
    color: #f0f0f0;
    border: 1px solid #505358;
    border-top-left-radius: 0px;
    border-bottom-left-radius: 0px;
    border-top-right-radius: 18px;
    border-bottom-right-radius: 18px;
    border-left: none;
    font-size: 20px;
    margin: 4px 0 0 0;
    padding: 0 15px;
}
QPushButton:!checked:hover {
    background-color: #484b50;
    color: #ffffff;
}
QPushButton:pressed {
    background-color: #35383b;
    color: #ffffff;
}
QPushButton:checked {
    background-color: #0D9488;
    color: #ffffff;
    border-color: #0D9488;
}
QPushButton:checked:hover {
    background-color: #14B8A6;
    color: #ffffff;
}
QPushButton:focus {
    outline: none;
}
QPushButton:focus-visible {
    outline: none;
    border: 1px solid rgba(13, 148, 136, 0.8);
}""",


            'publish': """QPushButton {
                border: none;
                background: transparent;
                color: white;
            }
            QPushButton:pressed {
                background: rgba(96, 96, 96, 0.5);
            }
            QPushButton:focus {
                outline: none;
            }
            QPushButton:focus-visible {
                outline: none;
                background: rgba(13, 148, 136, 0.3);
                border-radius: 4px;
            }
            QPushButton:hover {
                background: rgba(128, 128, 128, 0.3);
            }""",
            'sidebar_icon': f"""QPushButton {{
                border: none;
                background: transparent;
                color: {fg};
                border-radius: 8px;
            }}
            QPushButton:pressed {{
                background: {elevated};
            }}
            QPushButton:focus {{
                outline: none;
            }}
            QPushButton:focus-visible {{
                outline: none;
                background: {focus_bg};
                border-radius: 8px;
            }}
            QPushButton:hover {{
                background: {elevated};
            }}
            QPushButton:checked {{
                background: {primary_rgba(0.20, dark=True)};
                border: none;
            }}""",
            'sidebar_icon_active': f"""QPushButton {{
                border: none;
                background: {primary_rgba(0.20, dark=True)};
                color: {fg};
                border-radius: 8px;
            }}
            QPushButton:pressed {{
                background: {primary_rgba(0.30, dark=True)};
            }}
            QPushButton:focus {{
                outline: none;
            }}
            QPushButton:focus-visible {{
                outline: none;
                background: {primary_rgba(0.25, dark=True)};
                border-radius: 8px;
            }}
            QPushButton:hover {{
                background: {primary_rgba(0.25, dark=True)};
            }}""",
            'http_dropdown': """QPushButton {
                background: rgba(34, 36, 39, 0.8);
                color: white;
                border: 1px solid #333;
                border-left: none;
                border-top-right-radius: 4px;
                border-bottom-right-radius: 4px;
                font-size: 16px;
                text-align: center;
            }
            QPushButton:pressed {
                background: rgba(96, 96, 96, 0.6);
                color: white;
            }
            QPushButton:focus {
                outline: none;
            }
            QPushButton:focus-visible {
                outline: none;
                background: rgba(13, 148, 136, 0.3);
                color: white;
            }
            QPushButton:hover {
                background: rgba(128, 128, 128, 0.5);
                color: white;
            }""",


        }
