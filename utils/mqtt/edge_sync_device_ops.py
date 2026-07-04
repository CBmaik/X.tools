"""EdgeSync device DB file create/update helpers."""

import os
from typing import Callable, Optional

from utils.async_utils import run_async
from utils.file_handler import global_file_handler
from utils.logger import global_logger
from utils.path_manager import global_path_manager


def extract_device_info(device):
    """
    从设备数据中提取关键信息

    Args:
        device: 设备信息字典

    Returns:
        tuple: (device_key, dev_sn, param_data)
    """
    cloud_info = device.get('cloud', {})
    hardware_info = device.get('hardware', {})

    device_key = cloud_info.get('deviceKey', '')
    dev_sn = hardware_info.get('sn', '')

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
            global_logger.info(f"创建目录: {tab_folder}，客户端ID: {client_id}")

        file_name = f"edge-sync-{device_key}"
        file_path = os.path.join(tab_folder, f"{file_name}.db")
        from utils.tab_device_service import TabDeviceService
        success = TabDeviceService.upsert_edge_device_at_path(
            client_id, file_path, device_key, dev_sn, param_data
        )
        if success:
            global_logger.info(f"创建DB格式文件成功: {file_path}，客户端ID: {client_id}")
            return True
        global_logger.error(f"创建DB格式文件失败: {file_path}，客户端ID: {client_id}")
        return False
    except Exception as e:
        global_logger.error(f"创建文件时发生异常: {e}，客户端ID: {client_id}", exc_info=True)
        return False


def create_file_from_device_async(device, client_id, callback: Optional[Callable[[bool], None]] = None) -> None:
    """
    异步根据设备信息创建文件
    
    Args:
        device: 设备信息
        client_id: 客户端ID
        callback: 回调函数，接收创建结果（bool）
    """
    run_async(create_file_from_device, device, client_id, callback=callback)


def update_file_from_device(file_path, device, client_id):
    """
    根据设备信息更新现有文件

    Args:
        file_path: 文件路径
        device: 设备信息
        client_id: 客户端ID

    Returns:
        bool: 更新是否成功
    """
    try:
        device_key, dev_sn, param_data = extract_device_info(device)

        if not device_key:
            global_logger.error(f"设备的deviceKey为空，跳过更新，客户端ID: {client_id}")
            return False

        success = global_file_handler.update_file_info(file_path, file_path, device_key, dev_sn, param_data)
        if success:
            global_logger.info(f"更新文件成功: {file_path}，客户端ID: {client_id}")
            return True
        global_logger.error(f"更新文件失败: {file_path}，客户端ID: {client_id}")
        return False
    except Exception as e:
        global_logger.error(f"更新文件时发生异常: {e}，文件: {file_path}，客户端ID: {client_id}", exc_info=True)
        return False


def update_file_from_device_async(file_path, device, client_id, callback: Optional[Callable[[bool], None]] = None) -> None:
    """
    异步根据设备信息更新现有文件
    
    Args:
        file_path: 文件路径
        device: 设备信息
        client_id: 客户端ID
        callback: 回调函数，接收更新结果（bool）
    """
    run_async(update_file_from_device, file_path, device, client_id, callback=callback)


def refresh_edge_sync_file_list(
    handler, client_id, *, force_reload=False, incremental=False
):
    """
    刷新文件列表

    Args:
        handler: MqttEdgeSyncHandler 实例（用于发射 file_list_updated）
        client_id: 客户端ID
        force_reload: True 时强制重新加载（最终刷新）
        incremental: True 时 debounce 合并刷新，不 reset 卡片池
    """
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

        global_logger.info(
            f"发射文件列表更新信号，客户端ID: {client_id}，"
            f"force_reload={force_reload}，incremental={incremental}"
        )
        handler.file_list_updated.emit(client_id, force_reload, incremental)
    except Exception as e:
        global_logger.error(f"刷新文件列表时发生异常: {e}，客户端ID: {client_id}", exc_info=True)
