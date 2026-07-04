"""Tab 级 publish.db 路径工具。"""

from __future__ import annotations

import os

TAB_PUBLISH_DB_FILENAME = "publish.db"


def get_tab_publish_db_path(tab_title: str) -> str:
    from utils.path_manager import global_path_manager

    messagebody_dir = global_path_manager.get_messagebody_path()
    tab_folder = os.path.join(messagebody_dir, tab_title)
    return os.path.join(tab_folder, TAB_PUBLISH_DB_FILENAME)


def is_tab_publish_db_path(file_path: str) -> bool:
    return os.path.basename(file_path) == TAB_PUBLISH_DB_FILENAME
