"""EdgeSync device DB file create/update helpers."""

import os
from typing import Callable, Optional, Tuple

from utils.async_utils import run_async
from utils.file_handler import global_file_handler
from utils.logger import global_logger
from utils.path_manager import global_path_manager

# 与 DataManager / list_devices 一致的 8 元组卡片
CardTuple = Tuple[str, int, int, int, str, str, bool, int]


def _first_nonempty_str(*candidates) -> str:
    for value in candidates:
        text = str(value or "").strip()
        if text:
            return text
    return ""


def extract_device_info(device):
    """
    从设备数据中提取关键信息

    Args:
        device: 设备信息字典

    Returns:
        tuple: (device_key, dev_sn, param_data)
    """
    if not isinstance(device, dict):
        device = {}
    cloud_info = device.get('cloud', {}) if isinstance(device.get('cloud'), dict) else {}
    hardware_info = (
        device.get('hardware', {}) if isinstance(device.get('hardware'), dict) else {}
    )

    device_key = str(cloud_info.get('deviceKey', '') or '').strip()
    # 兼容多种 SN 字段名，避免 opt=8 载荷字段差异导致未落库
    dev_sn = _first_nonempty_str(
        hardware_info.get('sn'),
        hardware_info.get('devSn'),
        hardware_info.get('serialNumber'),
        device.get('devSn'),
    )

    param_data = {
        "protocol": hardware_info.get('protocol', 'ModbusRTU'),
        "address": hardware_info.get('address', '000000241122'),
        "baudRate": hardware_info.get('baudRate', 19200),
        "dataBits": hardware_info.get('dataBits', 8),
        "parityBit": hardware_info.get('parityBit', 'Even'),
        "stopBit": hardware_info.get('stopBit', 1),
        "port": hardware_info.get('port', '/dev/ttyS4')
    }

    # 处理custom字段
    custom = hardware_info.get('custom', '')
    if custom:
        param_data["custom"] = custom
    elif dev_sn:
        mac_part = dev_sn[-12:]
        mac_address = ":".join([mac_part[i:i+2] for i in range(0, 12, 2)])
        param_data["custom"] = mac_address

    return device_key, dev_sn, param_data


def build_edge_sync_card_tuple(file_name: str, device_key: str, dev_sn: str = "") -> CardTuple:
    """构造新建设备的左侧卡片 8 元组（测点计数后续懒加载回填）。"""
    return (
        str(file_name or ""),
        0,
        0,
        0,
        str(device_key or ""),
        str(dev_sn or ""),
        False,
        1,
    )


def create_file_from_device(device, client_id):
    """
    根据设备信息创建文件

    Args:
        device: 设备信息
        client_id: 客户端ID

    Returns:
        bool: 创建是否成功
    """
    try:
        device_key, dev_sn, param_data = extract_device_info(device)

        if not device_key:
            global_logger.error(f"设备的deviceKey为空，跳过创建，客户端ID: {client_id}")
            return False

        messagebody_dir = global_path_manager.get_messagebody_path()
        tab_folder = os.path.join(messagebody_dir, client_id)

        if not os.path.exists(tab_folder):
            os.makedirs(tab_folder, exist_ok=True)
            global_logger.debug(f"创建目录: {tab_folder}，客户端ID: {client_id}")

        file_name = f"edge-sync-{device_key}"
        file_path = os.path.join(tab_folder, f"{file_name}.db")
        from utils.tab_device_service import TabDeviceService
        success = TabDeviceService.upsert_edge_device_at_path(
            client_id, file_path, device_key, dev_sn, param_data
        )
        if success:
            global_logger.debug(f"创建DB格式文件成功: {file_path}，客户端ID: {client_id}")
            return True
        global_logger.error(f"创建DB格式文件失败: {file_path}，客户端ID: {client_id}")
        return False
    except Exception as e:
        global_logger.error(f"创建文件时发生异常: {e}，客户端ID: {client_id}", exc_info=True)
        return False


def create_file_from_device_async(device, client_id, callback: Optional[Callable[[bool], None]] = None) -> None:
    """异步根据设备信息创建文件"""
    run_async(create_file_from_device, device, client_id, callback=callback)


def update_file_from_device(file_path, device, client_id):
    """根据设备信息更新现有文件"""
    try:
        device_key, dev_sn, param_data = extract_device_info(device)

        if not device_key:
            global_logger.error(f"设备的deviceKey为空，跳过更新，客户端ID: {client_id}")
            return False

        success = global_file_handler.update_file_info(file_path, file_path, device_key, dev_sn, param_data)
        if success:
            global_logger.debug(f"更新文件成功: {file_path}，客户端ID: {client_id}")
            return True
        global_logger.error(f"更新文件失败: {file_path}，客户端ID: {client_id}")
        return False
    except Exception as e:
        global_logger.error(f"更新文件时发生异常: {e}，文件: {file_path}，客户端ID: {client_id}", exc_info=True)
        return False


def update_file_from_device_async(file_path, device, client_id, callback: Optional[Callable[[bool], None]] = None) -> None:
    """异步根据设备信息更新现有文件"""
    run_async(update_file_from_device, file_path, device, client_id, callback=callback)


def emit_devices_created(handler, client_id, card_tuples, job_id: int = 0) -> None:
    """向主线程发射增量设备卡片（QueuedConnection）。"""
    if not card_tuples:
        return
    try:
        from utils.mqtt.opt8_bulk_sync import is_opt8_job_current

        if job_id and not is_opt8_job_current(client_id, job_id):
            return
        emit = getattr(handler, "devices_created", None)
        if emit is not None:
            emit.emit(client_id, list(card_tuples), int(job_id or 0))
    except Exception as e:
        global_logger.error(
            f"发射 devices_created 失败: {e}，客户端ID: {client_id}", exc_info=True
        )


def refresh_edge_sync_file_list(
    handler, client_id, *, force_reload=False, incremental=False
):
    """刷新文件列表（发射 file_list_updated）。"""
    try:
        from utils.file_info_cache import global_file_info_cache
        from utils.mqtt.opt8_bulk_sync import is_opt8_bulk_sync_active

        global_file_info_cache.clear_tab_cache(client_id)

        if not (incremental and is_opt8_bulk_sync_active(client_id)):
            try:
                from utils.mqtt import global_mqtt_manager
                global_mqtt_manager.notify_device_source_changed(client_id, None, True)
            except Exception as notify_e:
                global_logger.debug(f"Edge 同步后通知 MQTT 设备源变更失败: {notify_e}")

        global_logger.debug(
            f"发射文件列表更新信号，客户端ID: {client_id}，"
            f"force_reload={force_reload}，incremental={incremental}"
        )
        handler.file_list_updated.emit(client_id, force_reload, incremental)
    except Exception as e:
        global_logger.error(f"刷新文件列表时发生异常: {e}，客户端ID: {client_id}", exc_info=True)
