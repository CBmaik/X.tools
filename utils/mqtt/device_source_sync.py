"""
设备文件路径与 MQTT 页签（tab）解析，供保存/同步后通知发布层使用。
"""
import os

from utils.path_manager import global_path_manager


def resolve_tab_title_from_device_path(file_path):
    """
    从 messagebody 下的设备文件绝对路径解析页签标题（目录名）。

    Args:
        file_path: 设备 .db 等文件的完整路径

    Returns:
        str | None: 页签标题，无法解析时返回 None
    """
    if not file_path:
        return None
    try:
        base = os.path.normpath(global_path_manager.get_messagebody_path())
        norm_file = os.path.normpath(file_path)
        if not base:
            return None
        prefix = base + os.sep
        if not (norm_file == base or norm_file.startswith(prefix)):
            return None
        rel = os.path.relpath(norm_file, base)
        parts = rel.split(os.sep)
        if len(parts) >= 2 and parts[0] and parts[0] != '..':
            return parts[0]
    except (ValueError, OSError):
        return None
    return None
