"""只读 legacy 单设备 .db 文件解析（仅迁移/导入使用）。"""

from __future__ import annotations

from utils.logger import global_logger


def read_legacy_device_db(file_path: str, **kwargs) -> dict:
    """从物理 legacy .db 文件读取设备数据字典。"""
    from utils.db_file_handler import DBFileHandler

    handler = DBFileHandler()
    return handler.read_db_file(file_path, **kwargs)


def get_legacy_file_info(file_path: str) -> tuple:
    """读取 legacy .db 的统计与 devKey/devSn。"""
    from utils.db_file_handler import DBFileHandler

    return DBFileHandler.get_file_info(file_path)
