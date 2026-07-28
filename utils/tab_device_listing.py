"""Tab 设备文件列表与路径工具（单 DB）。"""

from __future__ import annotations

import os

from utils.tab_device_paths import get_logical_device_path
from utils.tab_device_service import TabDeviceService


def get_tab_folder(tab_title: str) -> str:
    from utils.path_manager import global_path_manager

    messagebody_dir = global_path_manager.get_messagebody_path()
    return os.path.join(messagebody_dir, tab_title)


def list_tab_device_entries(tab_title: str) -> list[tuple[str, str]]:
    """返回 Tab 下所有设备的 (file_name, logical_file_path)。"""
    tab_title = str(tab_title or "").strip()
    if not tab_title:
        return []

    TabDeviceService.ensure_tab_ready(tab_title)
    entries: list[tuple[str, str]] = []
    for item in TabDeviceService.list_devices(tab_title):
        file_name = str(item[0])
        entries.append((file_name, get_logical_device_path(tab_title, file_name)))
    return entries


def list_tab_device_file_names(tab_title: str) -> list[str]:
    return [name for name, _ in list_tab_device_entries(tab_title)]


def list_tab_device_add_dev_auto_info(tab_title: str) -> list[dict]:
    """
    收集 addDevAuto / opt=9 应答所需的设备信息（单 DB 模式兼容）。

    设备数据存于 Tab 级 devices.db，逻辑路径如「天玑/网关.db」；
    不可再依赖 os.listdir 扫描物理 .db 文件。
    """
    tab_title = str(tab_title or "").strip()
    if not tab_title:
        return []

    from utils.logger import global_logger
    from utils.tab_device_service import TabDeviceService

    TabDeviceService.ensure_tab_ready(tab_title)
    device_info_list: list[dict] = []

    for file_name, logical_path in list_tab_device_entries(tab_title):
        try:
            file_data = TabDeviceService.read_file(logical_path, table_name="param")
            dev_sn = str((file_data or {}).get("devSn") or "").strip()
            if not dev_sn:
                _, _, _, _, dev_sn, _ = TabDeviceService.get_file_info(tab_title, file_name)
                dev_sn = str(dev_sn or "").strip()
            if not dev_sn:
                continue
            device_info_list.append(
                {
                    "devSn": dev_sn,
                    "param": (file_data or {}).get("param") or {},
                }
            )
        except Exception as e:
            global_logger.warning(
                f"读取设备信息失败(addDevAuto): {tab_title}/{file_name}, 错误: {e}"
            )

    return device_info_list


def device_path_exists(file_path: str) -> bool:
    """主线程友好：走 fast path，不触发 schema 迁移。"""
    return TabDeviceService.device_exists_fast(file_path)
