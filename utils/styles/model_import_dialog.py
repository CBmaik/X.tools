"""QSS styles: model_import_dialog.

注意：以下为基础（深色）样式，浅色模式由 light_patches.py 自动补丁转换。
错误边框使用柔和红色 rgba(255, 107, 107) 与 danger_text_color() 保持一致。
"""

from __future__ import annotations


def build_styles(*, down_arrow_path: str, calendar_path: str) -> dict[str, str]:
    down_arrow_path = down_arrow_path.replace("\\", "/")
    return {
            'form_section_card': """QFrame#ModelImportFormCard {
    background: transparent;
    border: none;
    border-radius: 0px;
}""",
            'form_hint': """color: rgba(255, 255, 255, 0.5);
font-size: 12px;
background: transparent;
padding: 0 0 8px 0;""",
            'form_field_error': """QLineEdit, QComboBox {
    border: 1px solid rgba(255, 107, 107, 0.85) !important;
}
QLineEdit:focus, QComboBox:focus {
    border: 1px solid rgba(255, 107, 107, 0.95) !important;
}""",
            'action_separator': """QFrame#ModelImportActionSeparator {
    background: transparent;
    border: none;
    max-height: 0px;
    min-height: 0px;
}""",
        }
