"""One-off: copy xiaotai UI components into xiaotaiAI/ with import rewrites."""
from __future__ import annotations

import shutil
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1] / "xiaotaiAI"
(ROOT / "components").mkdir(parents=True, exist_ok=True)
(ROOT / "support").mkdir(parents=True, exist_ok=True)
(ROOT / "assets").mkdir(parents=True, exist_ok=True)
(ROOT / "config").mkdir(parents=True, exist_ok=True)

src_mascot = Path(__file__).resolve().parents[1] / "creatives" / "xiaotai_mascot.png"
if src_mascot.exists():
    shutil.copy2(src_mascot, ROOT / "assets" / "xiaotai_mascot.png")

COMPONENT_MAP = {
    "components/common/xiaotai_floating_icon.py": "components/floating_icon.py",
    "components/common/xiaotai_mascot_avatar.py": "components/mascot_avatar.py",
    "components/common/xiaotai_speech_bubble.py": "components/speech_bubble.py",
    "components/common/xiaotai_bubble_timing.py": "components/bubble_timing.py",
    "components/common/xiaotai_floating_preferences.py": "components/floating_preferences.py",
    "components/common/ai_mascot.py": "components/ai_mascot.py",
    "components/ai/xiaotai_input_popup.py": "components/input_popup.py",
    "components/ai/xiaotai_reply_popup.py": "components/reply_popup.py",
    "components/ai/xiaotai_popup_base.py": "components/popup_base.py",
    "components/ai/xiaotai_chat_popups.py": "components/chat_popups.py",
    "components/ai/xiaotai_markdown.py": "components/markdown.py",
    "components/ai/xiaotai_mermaid_charts.py": "components/mermaid_charts.py",
}

SUPPORT_COPY = {
    "components/common/draggable_popup.py": "support/draggable_popup.py",
    "components/common/cursor_helper.py": "support/cursor_helper.py",
    "components/common/ui_debounce.py": "support/ui_debounce.py",
    "components/common/icon_paint_utils.py": "support/icon_paint_utils.py",
    "components/common_menu.py": "support/common_menu.py",
    "components/dialogs/dialog_overlay.py": "support/dialog_overlay.py",
    "utils/text_limits.py": "support/text_limits.py",
    "utils/qt_font_utils.py": "support/font_utils.py",
    "utils/win_no_taskbar.py": "support/win_no_taskbar.py",
    "utils/pointed_tooltip.py": "support/pointed_tooltip_core.py",
    "utils/xiaotai_pointed_tooltip.py": "support/pointed_tooltip.py",
}

REPLACEMENTS = [
    ("from components.common.xiaotai_floating_icon", "from xiaotaiAI.components.floating_icon"),
    ("from components.common.xiaotai_mascot_avatar", "from xiaotaiAI.components.mascot_avatar"),
    ("from components.common.xiaotai_speech_bubble", "from xiaotaiAI.components.speech_bubble"),
    ("from components.common.xiaotai_bubble_timing", "from xiaotaiAI.components.bubble_timing"),
    ("from components.common.xiaotai_floating_preferences", "from xiaotaiAI.components.floating_preferences"),
    ("from components.common.ai_mascot", "from xiaotaiAI.components.ai_mascot"),
    ("from components.ai.xiaotai_input_popup", "from xiaotaiAI.components.input_popup"),
    ("from components.ai.xiaotai_reply_popup", "from xiaotaiAI.components.reply_popup"),
    ("from components.ai.xiaotai_popup_base", "from xiaotaiAI.components.popup_base"),
    ("from components.ai.xiaotai_chat_popups", "from xiaotaiAI.components.chat_popups"),
    ("from components.ai.xiaotai_markdown", "from xiaotaiAI.components.markdown"),
    ("from components.ai.xiaotai_mermaid_charts", "from xiaotaiAI.components.mermaid_charts"),
    ("from components.common.draggable_popup", "from xiaotaiAI.support.draggable_popup"),
    ("from components.common.cursor_helper", "from xiaotaiAI.support.cursor_helper"),
    ("from components.common.ui_debounce", "from xiaotaiAI.support.ui_debounce"),
    ("from components.common.icon_paint_utils", "from xiaotaiAI.support.icon_paint_utils"),
    ("from components.common_menu", "from xiaotaiAI.support.common_menu"),
    ("from components.dialogs.dialog_overlay", "from xiaotaiAI.support.dialog_overlay"),
    ("from utils.theme_manager", "from xiaotaiAI.support.theme"),
    ("from utils.component_theme_styles", "from xiaotaiAI.support.styles"),
    ("from utils.xiaotai_pointed_tooltip", "from xiaotaiAI.support.pointed_tooltip"),
    ("from utils.pointed_tooltip", "from xiaotaiAI.support.pointed_tooltip_core"),
    ("from utils.text_limits", "from xiaotaiAI.support.text_limits"),
    ("from utils.qt_font_utils", "from xiaotaiAI.support.font_utils"),
    (
        "from utils.scrollbar_helper import install_custom_scrollbars",
        "from xiaotaiAI.support.scrollbar_helper import install_custom_scrollbars",
    ),
    ("from utils.win_no_taskbar", "from xiaotaiAI.support.win_no_taskbar"),
    ("from utils.path_manager import global_path_manager", "from xiaotaiAI.support import paths"),
    (
        "from utils.style_manager import global_style_manager",
        "from xiaotaiAI.support.styles import global_style_manager",
    ),
    (
        "from components.ai.xiaotai_chat_controller import XiaotaiChatController",
        "from xiaotaiAI.ui_controller import XiaotaiUiController",
    ),
    ("XiaotaiChatController", "XiaotaiUiController"),
    ("global_path_manager.get_config_path()", "paths.get_config_path()"),
    ("global_path_manager.get_icon_path", "paths.get_asset_path"),
]


def transform(content: str) -> str:
    for old, new in REPLACEMENTS:
        content = content.replace(old, new)
    return content


base = Path(__file__).resolve().parents[1]
for src, dst in {**COMPONENT_MAP, **SUPPORT_COPY}.items():
    text = (base / src).read_text(encoding="utf-8")
    text = transform(text)
    out = ROOT / dst
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(text, encoding="utf-8")
    print("wrote", out)

print("done")
