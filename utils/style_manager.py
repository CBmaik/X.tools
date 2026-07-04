from __future__ import annotations

from window_base import WINDOW_CORNER_RADIUS
from utils.scrollbar_styles import PUBLIC_SCROLL_AREA_STYLE, get_public_scrollbar_style
from utils.theme_tokens import ThemeTokens, tokens_for_theme


def _build_main_window_background_style(t: ThemeTokens, *, theme: str) -> str:
    """主窗口外层渐变背景（斜向浅深过渡，增强层次感）。"""
    if theme == "light":
        grad_start = "#e8edf5"
        grad_mid = t.main_window_bg
        grad_end = "#f7f7fa"
        border = "rgba(29, 29, 31, 0.08)"
    else:
        grad_start = "#0d0d0f"
        grad_mid = t.main_window_bg
        grad_end = "#1a1a1e"
        border = "rgba(255, 255, 255, 0.06)"
    return f"""
        #AppMainWindow {{
            background-color: {grad_mid};
            background: qlineargradient(
                x1:0, y1:0, x2:1, y2:1,
                stop:0 {grad_start},
                stop:0.42 {grad_mid},
                stop:1 {grad_end}
            );
            border: 1px solid {border};
            border-radius: {WINDOW_CORNER_RADIUS}px;
        }}
    """


class StyleManager:
    def __init__(self) -> None:
        self._theme = "dark"
        self._tokens = tokens_for_theme(self._theme)
        self.window_styles: dict[str, str] = {}
        self.button_styles: dict[str, str] = {}
        self.input_styles: dict[str, str] = {}
        self.table_styles: dict[str, str] = {}
        self.scrollbar_styles: dict[str, str] = {}
        self.rebuild(self._theme)

    def rebuild(self, theme: str) -> None:
        self._theme = theme
        self._tokens = tokens_for_theme(theme)
        t = self._tokens
        self.window_styles = {
            "main_window": _build_main_window_background_style(t, theme=theme),
            "sidebar": f"background: {t.sidebar_bg};",
            "left_container": f"background: {t.left_container_bg};",
            "right_container": f"background: {t.right_container_bg};",
        }
        self.button_styles = {
            "default": f"""
                QPushButton {{
                    background: {t.btn_bg};
                    color: {t.btn_text};
                    border: none;
                    border-radius: 8px;
                    padding: 6px 10px;
                }}
                QPushButton:hover {{ background: {t.btn_bg_hover}; }}
                QPushButton:pressed {{ background: {t.btn_bg_pressed}; }}
            """,
            "sidebar_icon": f"""
                QPushButton {{
                    background: transparent;
                    border: none;
                    border-radius: 8px;
                    outline: none;
                    padding: 0;
                }}
                QPushButton:hover {{ background: {t.sidebar_icon_hover}; }}
                QPushButton:checked {{ background: {t.sidebar_icon_checked}; }}
                QPushButton:focus {{ outline: none; border: none; }}
            """,
            "publish": f"""
                QPushButton {{ background: transparent; border: none; border-radius: 8px; }}
                QPushButton:hover {{ background: {t.btn_bg_hover}; }}
            """,
            "window_control": f"""
                QPushButton {{
                    background: transparent;
                    border: none;
                    border-radius: 3px;
                    color: {t.btn_text};
                }}
                QPushButton:hover {{ background: {t.btn_bg_hover}; }}
            """,
            "window_control_close": f"""
                QPushButton {{
                    background: transparent;
                    border: none;
                    border-radius: 3px;
                    color: {t.btn_text};
                }}
                QPushButton:hover {{ background: rgba(255,0,0,0.75); color: white; }}
            """,
            "add_tab": f"""
                QPushButton {{
                    background: {t.btn_bg};
                    border: none;
                    border-radius: 4px;
                    color: {t.btn_text};
                    font-size: 16px;
                }}
                QPushButton:hover {{ background: {t.btn_bg_hover}; }}
            """,
            "settings": f"""
                QPushButton {{
                    background: transparent;
                    border: none;
                    color: {t.btn_text};
                }}
                QPushButton:hover {{
                    background: {t.btn_bg_hover};
                    border-radius: 4px;
                }}
            """,
            "sidebar_log": f"""
                QPushButton {{
                    background: {t.sidebar_log_btn_bg};
                    border: none;
                    border-radius: 18px;
                }}
                QPushButton:hover {{ background: {t.sidebar_log_btn_hover}; }}
                QPushButton:pressed {{ background: {t.sidebar_log_btn_pressed}; }}
            """,
        }
        self.input_styles = {
            "default": (
                f"QLineEdit, QTextEdit, QComboBox {{ "
                f"background: {t.input_bg}; color: {t.input_text}; "
                f"border: 1px solid {t.input_border}; border-radius: 8px; padding: 6px; }}"
                f"QComboBox::drop-down {{ border: none; width: 20px; }}"
                f"QComboBox QAbstractItemView {{ "
                f"background: {t.popup_bg}; color: {t.input_text}; "
                f"border: 1px solid {t.input_border}; "
                f"selection-background-color: {t.alm_table_selection_bg}; "
                f"selection-color: {t.text_primary}; outline: none; padding: 4px; }}"
            )
        }
        self.table_styles = {
            "default": f"""
                QTableWidget {{
                    background: {t.table_bg};
                    color: {t.table_text};
                    border: 1px solid {t.table_border};
                    gridline-color: {t.table_grid};
                }}
                QHeaderView::section {{
                    background: {t.table_header_bg};
                    color: {t.table_header_text};
                    border: none;
                    padding: 6px;
                }}
            """
        }
        self.scrollbar_styles = {
            "custom_scrollbar": get_public_scrollbar_style(t),
            "custom_scroll_area": PUBLIC_SCROLL_AREA_STYLE,
        }

    @property
    def tokens(self) -> ThemeTokens:
        return self._tokens

    def get_style(self, category: str, name: str = "default") -> str:
        if category == "datetime_picker":
            from utils import component_theme_styles as cts

            mapping = {
                "container": cts.datetime_picker_container_style,
                "label": cts.datetime_picker_label_style,
                "focus_in": cts.datetime_picker_focus_in_style,
                "focus_out": cts.datetime_picker_focus_out_style,
                "calendar": cts.datetime_picker_calendar_style,
                "list": cts.datetime_picker_list_style,
                "save_button": cts.datetime_picker_save_button_style,
                "cancel_button": cts.datetime_picker_cancel_button_style,
            }
            builder = mapping.get(name, cts.datetime_picker_container_style)
            return builder()
        if category == "dialog":
            from utils.component_theme_styles import dialog_stylesheet

            return dialog_stylesheet()
        if category == "confirm_dialog":
            from utils import component_theme_styles as cts

            mapping = {
                "dialog": cts.confirm_dialog_shell_style,
                "title": cts.confirm_dialog_title_style,
                "message": cts.confirm_dialog_message_style,
                "cancel_button": cts.confirm_dialog_cancel_button_style,
                "confirm_button": cts.confirm_dialog_confirm_button_style,
            }
            builder = mapping.get(name, cts.confirm_dialog_shell_style)
            return builder()
        if category == "form_dialog":
            from utils.component_theme_styles import form_dialog_shell_style

            return form_dialog_shell_style()
        if category == "menu":
            from utils.component_theme_styles import context_menu_stylesheet

            return context_menu_stylesheet()
        if category == "popup":
            from utils import component_theme_styles as cts

            mapping = {
                "member_dropdown": cts.member_dropdown_stylesheet,
                "http_log": cts.http_log_popup_stylesheet,
                "calendar": cts.calendar_popup_stylesheet,
            }
            builder = mapping.get(name, cts.http_log_popup_stylesheet)
            return builder()
        styles = getattr(self, f"{category}_styles", None)
        if isinstance(styles, dict):
            return styles.get(name) or styles.get("default") or ""
        if category == "window":
            return self.window_styles.get(name, "")
        if category == "button":
            return self.button_styles.get(name, self.button_styles["default"])
        if category in {"input", "line_edit", "combo_box"}:
            return self.input_styles["default"]
        if category == "table":
            return self.table_styles["default"]
        if category == "scrollbar":
            return self.scrollbar_styles.get(name, self.scrollbar_styles["custom_scrollbar"])
        return ""

    def splitter_handle_style(self) -> str:
        t = self._tokens
        return f"QSplitter::handle {{ background: {t.splitter_handle}; width: 4px; }}"


global_style_manager = StyleManager()
