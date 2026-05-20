METHOD_COLORS = {
    "GET": "#39bd8b",
    "POST": "#4f8cff",
    "PUT": "#d6a23f",
    "DELETE": "#e84c3d",
}
RADIUS_MD = 6
BORDER_SUBTLE = "rgba(255,255,255,0.12)"
TEXT_SECONDARY = "rgba(255,255,255,0.58)"
BORDER_DIVIDER = "rgba(255,255,255,0.10)"


def combo_box_request_bar_stylesheet(no_left_border=False, right_rounded=False):
    return "QComboBox { background: #191b1f; color: white; border: 1px solid #3a3d42; padding: 4px; }"


def line_edit_request_bar_stylesheet(no_left_border=False, right_rounded=False):
    return "QLineEdit { background: #191b1f; color: white; border: 1px solid #3a3d42; padding: 4px; }"


def http_menu_stylesheet():
    return "QMenu { background: #2a2c2f; color: white; border: 1px solid #404346; } QMenu::item:selected { background: #3a3d40; }"


def search_add_button_stylesheet():
    return "QPushButton { background: #2b2e33; color: white; border: none; border-radius: 6px; padding: 6px; }"


def search_input_stylesheet():
    return "QLineEdit { background: #191b1f; color: white; border: 1px solid #3a3d42; border-radius: 6px; padding: 6px; }"


def line_edit_field_stylesheet():
    return line_edit_request_bar_stylesheet()


def ghost_button_stylesheet():
    return "QPushButton { background: transparent; color: white; border: 1px solid rgba(255,255,255,0.18); border-radius: 6px; padding: 6px; }"


def delete_row_button_stylesheet():
    return "QPushButton { background: transparent; color: #e84c3d; border: none; }"


def param_row_label_stylesheet():
    return f"QLabel {{ color: {TEXT_SECONDARY}; }}"


def param_row_placeholder_stylesheet():
    return f"QLabel {{ color: {TEXT_SECONDARY}; font-style: italic; }}"


def env_dropdown_combo_stylesheet():
    return combo_box_request_bar_stylesheet()


def env_dropdown_button_stylesheet():
    return ghost_button_stylesheet()
