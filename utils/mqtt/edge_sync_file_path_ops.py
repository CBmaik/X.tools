"""EdgeSync filePath model download, parse, and apply to device DB."""

import json

from utils.locust_http_client import LocustHttpClient
from utils.logger import global_logger
from utils.mqtt.chintm_parser import parse_chintm_file_format
from utils.mqtt.edge_sync_file_writer import (
    update_file_with_events,
    update_file_with_points,
    update_file_with_services,
)
from utils.mqtt_engine.serde import loads


def normalize_file_path_payload(data):
    """将 model JSON 解析结果归一化为 points/events/services。"""
    if not isinstance(data, dict):
        return None
    points = data.get('points') or []
    events = data.get('events') or []
    services = data.get('services') or []
    if points or events or services:
        return {'points': points, 'events': events, 'services': services}
    return None


def parse_file_path_content(content, client_id, device_key):
    """解析 filePath 模型正文：优先标准 JSON，回退 chintm 行格式。"""
    text = (content or '').strip()
    if not text:
        return None
    if text[0] in '{[':
        try:
            parsed = loads(text)
            if isinstance(parsed, dict):
                normalized = normalize_file_path_payload(parsed)
                if normalized:
                    global_logger.info(
                        f"filePath解析为JSON格式，设备: {device_key}，客户端ID: {client_id}"
                    )
                    return normalized
            global_logger.debug(
                f"filePath JSON 正文无 points/events/services，尝试 chintm，"
                f"设备: {device_key}，客户端ID: {client_id}"
            )
        except json.JSONDecodeError as parse_err:
            global_logger.debug(
                f"filePath JSON 解析失败: {parse_err}，尝试 chintm，"
                f"设备: {device_key}，客户端ID: {client_id}"
            )
    chintm_data = parse_chintm_file_format(content, client_id)
    if chintm_data:
        return {
            'points': chintm_data.get('points', []),
            'events': chintm_data.get('events', []),
            'services': chintm_data.get('services', []),
        }
    return None


def apply_file_path_payload(payload, device_key, client_id):
    """将解析后的 filePath 数据写入设备 DB。"""
    points = payload.get('points', [])
    events = payload.get('events', [])
    services = payload.get('services', [])

    if points:
        global_logger.info(
            f"发现 {len(points)} 个测点，开始更新文件，设备: {device_key}，客户端ID: {client_id}"
        )
        update_file_with_points(points, device_key, client_id)

    if events:
        global_logger.info(
            f"发现 {len(events)} 个事件，开始更新文件，设备: {device_key}，客户端ID: {client_id}"
        )
        update_file_with_events(events, device_key, client_id)

    if services:
        global_logger.info(
            f"发现 {len(services)} 个服务，开始更新文件，设备: {device_key}，客户端ID: {client_id}"
        )
        update_file_with_services(services, device_key, client_id)

    if not points and not events and not services:
        global_logger.warning(
            f"filePath响应中无points、events或services数据，跳过文件更新，"
            f"设备: {device_key}，客户端ID: {client_id}"
        )
        return

    try:
        from utils.data_change_notifier import global_data_change_notifier
        from utils.mqtt.edge_sync_device_index import find_file_by_dev_key
        from utils.mqtt.mqtt_manager import global_mqtt_manager
        from utils.tab_device_paths import resolve_file_name_from_path
        from utils.tab_device_service import TabDeviceService

        file_path = find_file_by_dev_key(device_key, client_id)
        if file_path:
            file_name = resolve_file_name_from_path(file_path)
            if file_name:
                points_count, events_count, services_count, _, _, _ = (
                    TabDeviceService.get_file_info(client_id, file_name)
                )
                global_data_change_notifier.notify_file_stats_absolute(
                    file_path, points_count, events_count, services_count
                )
            global_mqtt_manager.notify_device_source_changed(client_id, file_path, False)
    except Exception as e:
        global_logger.debug(
            f"filePath 写入后通知设备源变更失败: {e}，设备: {device_key}，客户端ID: {client_id}"
        )


def fetch_and_process_file_path(url, device_key, client_id):
    """发送 HTTP 请求获取 filePath 模型并写入设备 DB。"""
    try:
        http_client = LocustHttpClient()
        global_logger.info(f"发送filePath请求: {url}，设备: {device_key}，客户端ID: {client_id}")
        response = http_client.get(url, parse_json=False)

        if response['status_code'] == 200:
            content = response.get('content', '')
            if content:
                payload = parse_file_path_content(content, client_id, device_key)
                if payload:
                    apply_file_path_payload(payload, device_key, client_id)
                else:
                    global_logger.warning(
                        f"filePath请求成功，但响应不是JSON或chintm格式，"
                        f"状态码: {response['status_code']}，设备: {device_key}，客户端ID: {client_id}"
                    )
            else:
                global_logger.warning(
                    f"filePath请求成功，但响应正文为空，"
                    f"状态码: {response['status_code']}，设备: {device_key}，客户端ID: {client_id}"
                )
        else:
            global_logger.error(
                f"filePath请求失败，状态码: {response['status_code']}，"
                f"URL: {url}，设备: {device_key}，客户端ID: {client_id}"
            )
            if response.get('error'):
                global_logger.error(
                    f"错误信息: {response['error']}，设备: {device_key}，客户端ID: {client_id}"
                )
    except Exception as e:
        global_logger.error(
            f"发送filePath请求时发生异常: {e}，URL: {url}，"
            f"设备: {device_key}，客户端ID: {client_id}",
            exc_info=True,
        )


def process_edge_sync_device_file_paths(handler, device_info_list, client_id):
    """
    处理设备的 filePath 请求。

    Args:
        handler: MqttEdgeSyncHandler 实例（保留以兼容调用方）
        device_info_list: 设备信息列表，包含 device_key 和 file_path
        client_id: 客户端 ID
    """
    try:
        global_logger.info(
            f"开始处理 {len(device_info_list)} 个设备的filePath请求，客户端ID: {client_id}"
        )
        for device_info in device_info_list:
            device_key = device_info['device_key']
            file_path = device_info['file_path']
            global_logger.info(
                f"处理设备 {device_key} 的filePath: {file_path}，客户端ID: {client_id}"
            )
            fetch_and_process_file_path(file_path, device_key, client_id)
    except Exception as e:
        global_logger.error(
            f"处理设备filePath请求时发生异常: {e}，客户端ID: {client_id}",
            exc_info=True,
        )
