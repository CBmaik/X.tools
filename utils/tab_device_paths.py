"""Tab 设备路径与文件名工具（单 DB 模式）。"""

from __future__ import annotations

import os

TAB_DEVICES_DB_FILENAME = "devices.db"
LEGACY_BACKUP_DIRNAME = ".db.backup"

from utils.tab_publish_paths import TAB_PUBLISH_DB_FILENAME

RESERVED_TAB_DB_FILENAMES = frozenset(
    {TAB_DEVICES_DB_FILENAME, TAB_PUBLISH_DB_FILENAME}
)


def is_reserved_tab_db_filename(file_name: str) -> bool:
    name = os.path.basename(str(file_name or "").strip())
    return name in RESERVED_TAB_DB_FILENAMES


def is_legacy_device_file(file_name: str) -> bool:
    """物理 legacy 单设备 .db（排除 Tab 系统库 devices.db / publish.db）。"""
    if not file_name or str(file_name).startswith("~$"):
        return False
    if is_reserved_tab_db_filename(file_name):
        return False
    return str(file_name).lower().endswith(".db")


def get_tab_devices_db_path(tab_title: str) -> str:
    from utils.path_manager import global_path_manager

    messagebody_dir = global_path_manager.get_messagebody_path()
    tab_folder = os.path.join(messagebody_dir, tab_title)
    return os.path.join(tab_folder, TAB_DEVICES_DB_FILENAME)


def get_logical_device_path(tab_title: str, file_name: str) -> str:
    from utils.path_manager import global_path_manager

    messagebody_dir = global_path_manager.get_messagebody_path()
    return os.path.join(messagebody_dir, tab_title, file_name)


def is_tab_devices_db_path(file_path: str) -> bool:
    return os.path.basename(file_path) == TAB_DEVICES_DB_FILENAME


def resolve_file_name_from_path(file_path: str) -> str | None:
    if not file_path:
        return None
    name = os.path.basename(file_path)
    if not name or name.startswith("~$"):
        return None
    if is_reserved_tab_db_filename(name):
        return None
    return name


def normalize_device_file_name(file_name: str) -> str:
    """统一为带 .db 后缀的逻辑设备文件名。"""
    name = str(file_name or "").strip()
    if not name:
        return name
    if name.lower().endswith(".db"):
        return name
    return f"{name}.db"


def display_device_file_name(file_name: str) -> str:
    """获取用于显示的设备文件名（去除 .db 后缀）。"""
    name = str(file_name or "").strip()
    if name.lower().endswith(".db"):
        return name[:-3]
    return name
