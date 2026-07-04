"""Split xiaotai_chat_popups.py into base / input / reply modules."""
from __future__ import annotations

import ast
import pathlib
import textwrap

ROOT = pathlib.Path(__file__).resolve().parents[1]
SOURCE = ROOT / "components" / "ai" / "xiaotai_chat_popups.py"
OUT_DIR = ROOT / "components" / "ai"

CLASS_GROUPS: dict[str, list[str]] = {
    "xiaotai_popup_base": [
        "_DraggableHeader",
        "_XiaotaiHostWindowBridge",
        "_XiaotaiPopupBase",
    ],
    "xiaotai_input_popup": ["XiaotaiInputPopup"],
    "xiaotai_reply_popup": ["XiaotaiReplyPopup"],
}

BASE_HEADER = textwrap.dedent(
    '''\
    from __future__ import annotations

    from typing import TYPE_CHECKING

    from PyQt6.QtCore import QEvent, QObject, QPoint, Qt
    from PyQt6.QtGui import QColor, QMouseEvent
    from PyQt6.QtWidgets import (
        QApplication,
        QFrame,
        QGraphicsDropShadowEffect,
        QWidget,
    )

    from utils.component_theme_styles import (
        xiaotai_input_popup_stylesheet,
        xiaotai_reply_popup_stylesheet,
    )
    from utils.theme_manager import global_theme_manager

    if TYPE_CHECKING:
        from components.ai.xiaotai_chat_controller import XiaotaiChatController


    def _apply_popup_shadow(widget: QWidget) -> None:
        effect = QGraphicsDropShadowEffect(widget)
        effect.setBlurRadius(28)
        effect.setOffset(0, 8)
        alpha = 90 if global_theme_manager.is_dark else 50
        effect.setColor(QColor(0, 0, 0, alpha))
        widget.setGraphicsEffect(effect)


    '''
)

INPUT_HEADER = textwrap.dedent(
    '''\
    from __future__ import annotations

    from typing import TYPE_CHECKING

    from PyQt6.QtCore import Qt
    from PyQt6.QtWidgets import (
        QFrame,
        QHBoxLayout,
        QLineEdit,
        QMenu,
        QPushButton,
        QToolButton,
        QVBoxLayout,
        QWidget,
    )

    from components.ai.deepseek_config_store import (
        API_KEY_KEY,
        BASE_URL_KEY,
        DEFAULT_MODEL,
        MODEL_KEY,
        SYSTEM_PROMPT_KEY,
        load_deepseek_config,
        resolve_system_prompt,
        save_deepseek_config,
    )
    from components.ai.deepseek_stream import STREAM_ENABLED_KEY, THINKING_ENABLED_KEY
    from components.ai.xiaotai_popup_base import _DraggableHeader, _XiaotaiPopupBase
    from components.common.cursor_helper import apply_pointer_cursor
    from utils.component_theme_styles import (
        xiaotai_input_bar_style,
        xiaotai_input_surface_style,
        xiaotai_popup_chip_style,
        xiaotai_popup_close_btn_style,
        xiaotai_popup_line_input_style,
        xiaotai_popup_primary_btn_style,
        xiaotai_popup_quick_menu_style,
    )

    if TYPE_CHECKING:
        from components.ai.xiaotai_chat_controller import XiaotaiChatController


    '''
)

REPLY_HEADER = textwrap.dedent(
    '''\
    from __future__ import annotations

    import time
    from typing import TYPE_CHECKING

    from PyQt6.QtCore import Qt, QTimer
    from PyQt6.QtGui import QColor
    from PyQt6.QtWidgets import (
        QApplication,
        QFrame,
        QHBoxLayout,
        QLabel,
        QPushButton,
        QTextEdit,
        QVBoxLayout,
        QWidget,
    )

    from components.ai.xiaotai_markdown import (
        build_assistant_message_html,
        chat_plain_to_html,
        chat_prefix_to_html,
        compose_chat_html,
        text_needs_markdown_render,
        xiaotai_markdown_document_style,
    )
    from components.ai.xiaotai_popup_base import _DraggableHeader, _XiaotaiPopupBase
    from components.common.cursor_helper import apply_pointer_cursor
    from utils.qt_font_utils import configure_qtext_document_font, ensure_positive_point_size
    from utils.component_theme_styles import (
        xiaotai_popup_close_btn_style,
        xiaotai_popup_footer_frame_style,
        xiaotai_popup_ghost_btn_style,
        xiaotai_popup_header_divider_style,
        xiaotai_popup_outline_btn_style,
        xiaotai_popup_primary_btn_style,
        xiaotai_popup_status_chip_style,
        xiaotai_popup_stop_btn_style,
        xiaotai_popup_subtitle_style,
        xiaotai_popup_title_style,
        xiaotai_reply_surface_style,
    )
    from utils.scrollbar_helper import install_custom_scrollbars

    if TYPE_CHECKING:
        from components.ai.xiaotai_chat_controller import XiaotaiChatController


    '''
)

HEADERS = {
    "xiaotai_popup_base": BASE_HEADER,
    "xiaotai_input_popup": INPUT_HEADER,
    "xiaotai_reply_popup": REPLY_HEADER,
}


def main() -> None:
    source_text = SOURCE.read_text(encoding="utf-8")
    lines = source_text.splitlines(keepends=True)
    tree = ast.parse(source_text)

    classes_by_name: dict[str, ast.ClassDef] = {}
    for node in tree.body:
        if isinstance(node, ast.ClassDef):
            classes_by_name[node.name] = node
        elif isinstance(node, ast.FunctionDef) and node.name == "_apply_popup_shadow":
            # handled in BASE_HEADER
            pass

    assigned: set[str] = set()
    for names in CLASS_GROUPS.values():
        assigned.update(names)

    missing = set(classes_by_name) - assigned - {"_apply_popup_shadow"}  # noqa: not a class
    # _apply_popup_shadow is function not class
    func_nodes = [n for n in tree.body if isinstance(n, ast.FunctionDef)]
    if func_nodes:
        missing.discard("_apply_popup_shadow")  # not in classes_by_name anyway

    extra = assigned - set(classes_by_name)
    if extra:
        raise SystemExit(f"Unknown classes: {sorted(extra)}")

    for group, names in CLASS_GROUPS.items():
        body_parts: list[str] = []
        for name in names:
            node = classes_by_name[name]
            body_parts.append("".join(lines[node.lineno - 1 : node.end_lineno]))

        module = HEADERS[group] + "\n".join(body_parts)
        out_path = OUT_DIR / f"{group}.py"
        out_path.write_text(module, encoding="utf-8")
        print(f"wrote {out_path.name} ({len(names)} classes)")

    shim = textwrap.dedent(
        '''\
        """小泰对话弹窗：组合导出，保持既有 import 路径不变。"""
        from __future__ import annotations

        from components.ai.xiaotai_input_popup import XiaotaiInputPopup
        from components.ai.xiaotai_popup_base import (
            _DraggableHeader,
            _XiaotaiHostWindowBridge,
            _XiaotaiPopupBase,
            _apply_popup_shadow,
        )
        from components.ai.xiaotai_reply_popup import XiaotaiReplyPopup

        __all__ = [
            "XiaotaiInputPopup",
            "XiaotaiReplyPopup",
            "_DraggableHeader",
            "_XiaotaiHostWindowBridge",
            "_XiaotaiPopupBase",
            "_apply_popup_shadow",
        ]
        '''
    )
    SOURCE.write_text(shim, encoding="utf-8")
    print("wrote xiaotai_chat_popups.py (shim)")


if __name__ == "__main__":
    main()
