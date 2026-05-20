from __future__ import annotations


class StyleManager:
    def __init__(self) -> None:
        self.window_styles = {
            "main_window": "background: #000000; border-radius: 10px;",
            "sidebar": "background: #171717;",
            "left_container": "background: #222427;",
            "right_container": "background: rgba(255,255,255,0.05);",
        }
        self.button_styles = {
            "default": """
                QPushButton { background: rgba(255,255,255,0.08); color: white; border: none; border-radius: 6px; padding: 6px 10px; }
                QPushButton:hover { background: rgba(255,255,255,0.16); }
                QPushButton:pressed { background: rgba(255,255,255,0.22); }
            """,
            "sidebar_icon": """
                QPushButton { background: transparent; border: none; border-radius: 8px; }
                QPushButton:hover { background: rgba(255,255,255,0.10); }
                QPushButton:checked { background: rgba(0,122,204,0.28); }
            """,
            "publish": """
                QPushButton { background: rgba(255,255,255,0.08); border: none; border-radius: 8px; }
                QPushButton:hover { background: rgba(255,255,255,0.16); }
            """,
            "window_control": """
                QPushButton { background: transparent; border: none; border-radius: 3px; color: white; }
                QPushButton:hover { background: rgba(128,128,128,0.45); }
            """,
            "window_control_close": """
                QPushButton { background: transparent; border: none; border-radius: 3px; color: white; }
                QPushButton:hover { background: rgba(255,0,0,0.75); }
            """,
            "add_tab": """
                QPushButton { background: rgba(34,36,39,0.8); border: none; border-radius: 4px; color: white; font-size: 16px; }
                QPushButton:hover { background: rgba(128,128,128,0.5); }
            """,
            "settings": """
                QPushButton { background: transparent; border: none; color: white; }
                QPushButton:hover { background: rgba(128,128,128,0.35); border-radius: 4px; }
            """,
        }
        self.input_styles = {
            "default": "QLineEdit, QTextEdit, QComboBox { background: #191b1f; color: white; border: 1px solid #3a3d42; border-radius: 6px; padding: 6px; }"
        }
        self.table_styles = {
            "default": """
                QTableWidget { background: #15171a; color: #e7e7e7; border: 1px solid #30343a; gridline-color: #2b2f35; }
                QHeaderView::section { background: #24272c; color: white; border: none; padding: 6px; }
            """
        }

    def get_style(self, category: str, name: str = "default") -> str:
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
        return ""


global_style_manager = StyleManager()

