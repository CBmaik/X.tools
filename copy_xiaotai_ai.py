"""复制小泰AI前后端逻辑到 xiaotaiAI/ 目录"""
from __future__ import annotations

import shutil
from pathlib import Path

BASE = Path(__file__).resolve().parent
ROOT = BASE / "xiaotaiAI"

# 文件映射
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

CONTROLLER_MAP = {
    "components/ai/xiaotai_chat_controller.py": "controller/chat_controller.py",
    "components/ai/xiaotai_autonomous.py": "controller/autonomous_controller.py",
}

ENGINE_MAP = {
    "components/ai/xiaotai_insight_engine.py": "engine/insight_engine.py",
    "components/ai/xiaotai_greeting.py": "engine/greeting_engine.py",
}

LLM_MAP = {
    "components/ai/deepseek_completion.py": "llm/deepseek_completion.py",
    "components/ai/deepseek_stream.py": "llm/deepseek_stream.py",
    "components/ai/deepseek_config_store.py": "llm/config_store.py",
    "components/ai/deepseek_alm_query_task.py": "llm/query_task.py",
    "components/ai/conversation_history.py": "llm/conversation.py",
}

SUPPORT_MAP = {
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

# 导入路径替换规则
REPLACEMENTS = [
    # 组件导入替换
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
    
    # 控制器导入替换
    ("from components.ai.xiaotai_chat_controller", "from xiaotaiAI.controller.chat_controller"),
    ("from components.ai.xiaotai_autonomous", "from xiaotaiAI.controller.autonomous_controller"),
    
    # 引擎导入替换
    ("from components.ai.xiaotai_insight_engine", "from xiaotaiAI.engine.insight_engine"),
    ("from components.ai.xiaotai_greeting", "from xiaotaiAI.engine.greeting_engine"),
    
    # LLM导入替换
    ("from components.ai.deepseek_completion", "from xiaotaiAI.llm.deepseek_completion"),
    ("from components.ai.deepseek_stream", "from xiaotaiAI.llm.deepseek_stream"),
    ("from components.ai.deepseek_config_store", "from xiaotaiAI.llm.config_store"),
    ("from components.ai.deepseek_alm_query_task", "from xiaotaiAI.llm.query_task"),
    ("from components.ai.conversation_history", "from xiaotaiAI.llm.conversation"),
    
    # 支持模块导入替换
    ("from components.common.draggable_popup", "from xiaotaiAI.support.draggable_popup"),
    ("from components.common.cursor_helper", "from xiaotaiAI.support.cursor_helper"),
    ("from components.common.ui_debounce", "from xiaotaiAI.support.ui_debounce"),
    ("from components.common.icon_paint_utils", "from xiaotaiAI.support.icon_paint_utils"),
    ("from components.common_menu", "from xiaotaiAI.support.common_menu"),
    ("from components.dialogs.dialog_overlay", "from xiaotaiAI.support.dialog_overlay"),
    ("from utils.text_limits", "from xiaotaiAI.support.text_limits"),
    ("from utils.qt_font_utils", "from xiaotaiAI.support.font_utils"),
    ("from utils.win_no_taskbar", "from xiaotaiAI.support.win_no_taskbar"),
    ("from utils.pointed_tooltip", "from xiaotaiAI.support.pointed_tooltip_core"),
    ("from utils.xiaotai_pointed_tooltip", "from xiaotaiAI.support.pointed_tooltip"),
    
    # 路径管理器替换
    ("from utils.path_manager import global_path_manager", "from xiaotaiAI.support import paths"),
    ("global_path_manager.get_config_path()", "paths.get_config_path()"),
    ("global_path_manager.get_icon_path", "paths.get_asset_path"),
    
    # 主题/样式替换
    ("from utils.theme_manager", "from xiaotaiAI.support.theme"),
    ("from utils.component_theme_styles", "from xiaotaiAI.support.styles"),
    ("from utils.style_manager import global_style_manager", "from xiaotaiAI.support.styles import global_style_manager"),
    
    # 控制器类名替换
    ("XiaotaiChatController", "XiaotaiUiController"),
]


def transform(content: str) -> str:
    """应用所有导入路径替换"""
    for old, new in REPLACEMENTS:
        content = content.replace(old, new)
    return content


def copy_files(file_map: dict[str, str], label: str) -> None:
    """复制文件并应用转换"""
    for src, dst in file_map.items():
        src_path = BASE / src
        if not src_path.exists():
            print(f"警告: 源文件不存在 {src_path}")
            continue
        
        text = src_path.read_text(encoding="utf-8")
        text = transform(text)
        
        dst_path = ROOT / dst
        dst_path.parent.mkdir(parents=True, exist_ok=True)
        dst_path.write_text(text, encoding="utf-8")
        print(f"复制 {label}: {src} -> {dst}")


def create_support_modules() -> None:
    """创建封装模块"""
    # paths.py - 路径管理
    paths_content = '''"""路径管理模块"""
from __future__ import annotations

import os
from pathlib import Path

_CONFIG_PATH = os.path.join(os.path.dirname(__file__), "..", "config")
_ASSET_PATH = os.path.join(os.path.dirname(__file__), "..", "assets")


def get_config_path() -> str:
    """获取配置目录路径"""
    os.makedirs(_CONFIG_PATH, exist_ok=True)
    return _CONFIG_PATH


def get_asset_path(name: str) -> str:
    """获取资源文件路径"""
    return os.path.join(_ASSET_PATH, name)
'''
    (ROOT / "support/paths.py").write_text(paths_content, encoding="utf-8")
    print("创建 support/paths.py")

    # theme.py - 主题管理封装
    theme_content = '''"""主题管理模块（空实现，保持API兼容）"""
from __future__ import annotations

from PyQt6.QtCore import pyqtSignal, QObject


class GlobalThemeManager(QObject):
    theme_changed = pyqtSignal(str)
    
    def __init__(self) -> None:
        super().__init__()


global_theme_manager = GlobalThemeManager()
'''
    (ROOT / "support/theme.py").write_text(theme_content, encoding="utf-8")
    print("创建 support/theme.py")

    # styles.py - 样式管理封装
    styles_content = '''"""样式管理模块（空实现，保持API兼容）"""
from __future__ import annotations


class GlobalStyleManager:
    pass


global_style_manager = GlobalStyleManager()
'''
    (ROOT / "support/styles.py").write_text(styles_content, encoding="utf-8")
    print("创建 support/styles.py")


def create_init_file() -> None:
    """创建包的 __init__.py"""
    init_content = '''"""小泰AI模块 - AI形象的前端与后端逻辑"""
from __future__ import annotations

# 导出主要组件
from xiaotaiAI.components.floating_icon import XiaotaiFloatingIcon
from xiaotaiAI.components.mascot_avatar import XiaotaiMascotAvatar, MascotVisualState
from xiaotaiAI.components.speech_bubble import (
    hide_xiaotai_hover_bubble,
    hide_xiaotai_speech,
    show_xiaotai_hover_bubble,
    show_xiaotai_speech,
)
from xiaotaiAI.components.chat_popups import XiaotaiInputPopup, XiaotaiReplyPopup
from xiaotaiAI.controller.chat_controller import XiaotaiUiController
from xiaotaiAI.controller.autonomous_controller import XiaotaiAutonomousController

__all__ = [
    "XiaotaiFloatingIcon",
    "XiaotaiMascotAvatar",
    "MascotVisualState",
    "hide_xiaotai_hover_bubble",
    "hide_xiaotai_speech",
    "show_xiaotai_hover_bubble",
    "show_xiaotai_speech",
    "XiaotaiInputPopup",
    "XiaotaiReplyPopup",
    "XiaotaiUiController",
    "XiaotaiAutonomousController",
]
'''
    (ROOT / "__init__.py").write_text(init_content, encoding="utf-8")
    print("创建 __init__.py")


def copy_assets() -> None:
    """复制资源文件"""
    src_mascot = BASE / "creatives" / "xiaotai_mascot.png"
    if src_mascot.exists():
        shutil.copy2(src_mascot, ROOT / "assets" / "xiaotai_mascot.png")
        print("复制资源: xiaotai_mascot.png")


def main():
    print("开始复制小泰AI前后端逻辑...")
    
    # 创建目录
    dirs = ["components", "controller", "engine", "llm", "support", "assets"]
    for d in dirs:
        (ROOT / d).mkdir(parents=True, exist_ok=True)
    
    # 复制各类文件
    copy_files(COMPONENT_MAP, "组件")
    copy_files(CONTROLLER_MAP, "控制器")
    copy_files(ENGINE_MAP, "引擎")
    copy_files(LLM_MAP, "LLM模块")
    copy_files(SUPPORT_MAP, "支持模块")
    
    # 创建封装模块
    create_support_modules()
    
    # 创建入口文件
    create_init_file()
    
    # 复制资源
    copy_assets()
    
    print("复制完成!")


if __name__ == "__main__":
    main()
