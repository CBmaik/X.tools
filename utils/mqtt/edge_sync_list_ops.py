"""EdgeSync device list download, parse, and response processing."""

import json
import threading
import time
from typing import Callable, Optional

from utils.async_utils import run_async
from utils.gateway_edgesync_format import set_gateway_list_format
from utils.locust_http_client import LocustHttpClient
from utils.logger import global_logger
from utils.mqtt.chintm_parser import parse_chintm_device_list_format
from utils.mqtt.edge_sync_device_index import find_file_by_dev_key, find_file_by_dev_sn
from utils.mqtt.edge_sync_device_ops import (
    create_file_from_device,
    create_file_from_device_async,
    refresh_edge_sync_file_list,
    update_file_from_device,
    update_file_from_device_async,
)
from utils.mqtt.edge_sync_file_path_ops import fetch_and_process_file_path
from utils.mqtt_engine.serde import dumps, loads
from utils.runtime_tuning import (
    opt8_device_create_interval_ms,
    opt8_progress_refresh_interval_ms,
)


# per-tab 串行锁：防止并发 opt=8 任务在同页签 devices.db 上重复创建设备。
_OPT8_TAB_LOCKS: dict[str, threading.Lock] = {}
_OPT8_TAB_LOCKS_GUARD = threading.Lock()


def opt8_tab_lock(client_id: str) -> threading.Lock:
    """获取（或创建）指定页签的 opt=8 串行锁。"""
    with _OPT8_TAB_LOCKS_GUARD:
        lock = _OPT8_TAB_LOCKS.get(client_id)
        if lock is None:
            lock = threading.Lock()
            _OPT8_TAB_LOCKS[client_id] = lock
        return lock


def normalize_edge_sync_list_payload(data):
    """将 list-*.json 解析结果归一化为含 devices 的结构。"""
    if isinstance(data, list):
        return {
            'encoding': 'UTF-8',
            'file': 'unknown',
            'gateway': None,
            'devices': data,
        }
    if isinstance(data, dict):
        devices = data.get('devices')
        if isinstance(devices, list):
            return {
                'encoding': data.get('encoding', 'UTF-8'),
                'file': data.get('file', 'unknown'),
                'gateway': data.get('gateway'),
                'devices': devices,
            }
    return None


def parse_edge_sync_list_content(content, client_id):
    """
    解析 EdgeSync 设备列表正文：优先标准 JSON（list-*.json），回退 chintd/chintm 行格式。

    Returns:
        tuple: (payload, list_format) 其中 list_format 为 'json' 或 'chintm'；
            解析失败时为 (None, None)。
    """
    text = (content or '').strip()
    if not text:
        return None, None
    if text[0] in '{[':
        try:
            parsed = loads(text)
            normalized = normalize_edge_sync_list_payload(parsed)
            if normalized:
                global_logger.info(
                    f"EdgeSync列表解析为JSON格式，设备数: {len(normalized['devices'])}，"
                    f"客户端ID: {client_id}"
                )
                return normalized, 'json'
            global_logger.debug(
                f"EdgeSync JSON 正文无 devices 数组，尝试 chintm，客户端ID: {client_id}"
            )
        except json.JSONDecodeError as parse_err:
            global_logger.debug(
                f"EdgeSync JSON 解析失败: {parse_err}，尝试 chintm，客户端ID: {client_id}"
            )
    chintm_payload = parse_chintm_device_list_format(content, client_id)
    if chintm_payload:
        return chintm_payload, 'chintm'
    return None, None


def _process_single_edge_sync_device(handler, device, index, client_id):
    """
    处理单个 EdgeSync 设备：创/更新 DB、拉取 filePath。

    注意：本函数不再触发 UI 刷新与 time.sleep。UI 刷新由调用方
    `process_edge_sync_list_response` 按时间分批渐进发射 file_list_updated，
    避免每台设备都引发一次主线程 widget 重建。

    Returns:
        bool: 是否成功处理（创建或更新成功）
    """
    cloud_info = device.get('cloud', {})
    hardware_info = device.get('hardware', {})

    device_key = cloud_info.get('deviceKey', '')
    dev_sn = hardware_info.get('sn', '')
    file_path = cloud_info.get('filePath', '')

    if not device_key:
        global_logger.warning(
            f"第 {index + 1} 个设备的deviceKey为空，跳过处理，客户端ID: {client_id}"
        )
        return False

    matched_file = find_file_by_dev_key(device_key, client_id)
    if not matched_file and dev_sn:
        matched_file = find_file_by_dev_sn(dev_sn, client_id)

    if matched_file:
        global_logger.info(
            f"找到匹配的文件: {matched_file}，开始更新，客户端ID: {client_id}"
        )
        success = update_file_from_device(matched_file, device, client_id)
        if success:
            global_logger.info(f"成功更新文件: {matched_file}，客户端ID: {client_id}")
        else:
            global_logger.error(f"更新文件失败: {matched_file}，客户端ID: {client_id}")
            return False
    else:
        global_logger.info(f"未找到匹配的文件，开始创建新文件，客户端ID: {client_id}")
        success = create_file_from_device(device, client_id)
        if success:
            global_logger.info(f"成功为设备 {device_key} 创建文件，客户端ID: {client_id}")
        else:
            global_logger.error(f"为设备 {device_key} 创建文件失败，客户端ID: {client_id}")
            return False

    if file_path:
        fetch_and_process_file_path(file_path, device_key, client_id)

    return True


def process_edge_sync_list_response(handler, response_json, client_id):
    """
    处理 EdgeSync 设备列表响应：逐台创/更新设备 DB，渐进 debounce 刷新 UI。
    """
    from utils.mqtt.opt8_bulk_sync import set_opt8_bulk_sync_active

    try:
        from utils.config_manager import global_config_manager
        tab_config = global_config_manager.load_config(client_id)
        sync_cloud = tab_config.get('sync_cloud', True)

        if not sync_cloud:
            global_logger.info(f"同步开关为关闭状态，跳过文件处理，客户端ID: {client_id}")
            return

        devices = response_json.get('devices', [])
        if not devices:
            global_logger.warning(f"EdgeSync响应中无devices数组，跳过文件处理，客户端ID: {client_id}")
            return

        device_count = len(devices)
        global_logger.info(
            f"发现 {device_count} 个设备，开始逐台处理，客户端ID: {client_id}"
        )

        set_opt8_bulk_sync_active(client_id, True)
        try:
            progress_ms = opt8_progress_refresh_interval_ms(device_count)
            progress_s = progress_ms / 1000.0
            create_interval_s = opt8_device_create_interval_ms() / 1000.0
            last_emit = 0.0
            processed_since_emit = 0

            for index, device in enumerate(devices):
                ok = _process_single_edge_sync_device(handler, device, index, client_id)
                if ok and create_interval_s > 0:
                    time.sleep(create_interval_s)
                if ok:
                    processed_since_emit += 1
                if (
                    progress_s > 0
                    and processed_since_emit > 0
                    and (time.perf_counter() - last_emit) >= progress_s
                ):
                    refresh_edge_sync_file_list(
                        handler, client_id, force_reload=False, incremental=True
                    )
                    last_emit = time.perf_counter()
                    processed_since_emit = 0

            refresh_edge_sync_file_list(handler, client_id, force_reload=True, incremental=False)
        finally:
            set_opt8_bulk_sync_active(client_id, False)
    except Exception as e:
        set_opt8_bulk_sync_active(client_id, False)
        global_logger.error(
            f"处理EdgeSync响应数据时发生异常: {e}，客户端ID: {client_id}",
            exc_info=True,
        )


def download_edge_sync_list_file(handler, url, file_info, client_id):
    """
    下载 EdgeSync 设备列表文件并处理响应。

    Args:
        handler: MqttEdgeSyncHandler 实例（保留以兼容调用方）
        url: 文件 URL
        file_info: 文件信息
        client_id: 客户端 ID
    """
    try:
        http_client = LocustHttpClient()
        global_logger.info(f"发送EdgeSync文件请求: {url}，客户端ID: {client_id}")
        response = http_client.get(url, parse_json=False)

        if response['status_code'] == 200:
            content = response.get('content', '')
            if content:
                payload, list_format = parse_edge_sync_list_content(content, client_id)
                if payload:
                    set_gateway_list_format(client_id, list_format)
                    global_logger.info(
                        f"EdgeSync文件下载成功，文件: {file_info.get('name', 'unknown')}，"
                        f"格式: {list_format}，客户端ID: {client_id}"
                    )
                    global_logger.debug(
                        f"EdgeSync文件响应数据: {dumps(payload, indent=2, ensure_ascii=False)}，"
                        f"客户端ID: {client_id}"
                    )
                    process_edge_sync_list_response(handler, payload, client_id)
                else:
                    global_logger.warning(
                        f"EdgeSync文件下载成功，但响应不是JSON或chintm格式，"
                        f"状态码: {response['status_code']}，客户端ID: {client_id}"
                    )
            else:
                global_logger.warning(
                    f"EdgeSync文件下载成功，但响应正文为空，"
                    f"状态码: {response['status_code']}，客户端ID: {client_id}"
                )
        else:
            global_logger.error(
                f"EdgeSync文件下载失败，状态码: {response['status_code']}，"
                f"URL: {url}，客户端ID: {client_id}"
            )
            if response.get('error'):
                global_logger.error(f"错误信息: {response['error']}，客户端ID: {client_id}")
    except Exception as e:
        global_logger.error(
            f"下载EdgeSync文件时发生异常: {e}，URL: {url}，客户端ID: {client_id}",
            exc_info=True,
        )


def process_edge_sync_list_response_async(handler, response_json, client_id, callback: Optional[Callable[[bool], None]] = None) -> None:
    """
    异步处理 EdgeSync 设备列表响应：逐台创/更新设备 DB。
    
    Args:
        handler: MqttEdgeSyncHandler 实例
        response_json: 解析后的 JSON 响应数据
        client_id: 客户端 ID
        callback: 回调函数，接收处理结果（bool）
    """
    run_async(process_edge_sync_list_response, handler, response_json, client_id, callback=callback)


def download_edge_sync_list_file_async(handler, url, file_info, client_id, callback: Optional[Callable[[bool], None]] = None) -> None:
    """
    异步下载 EdgeSync 设备列表文件并处理响应。
    
    Args:
        handler: MqttEdgeSyncHandler 实例
        url: 文件 URL
        file_info: 文件信息
        client_id: 客户端 ID
        callback: 回调函数，接收下载结果（bool）
    """
    def on_download_complete(result):
        success = result.get('success', False) if isinstance(result, dict) else False
        if callback:
            callback(success)
    
    run_async(download_edge_sync_list_file, handler, url, file_info, client_id, callback=on_download_complete)
