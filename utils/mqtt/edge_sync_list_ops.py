"""EdgeSync device list download, parse, and response processing."""

import json
import threading
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from typing import Callable, Optional

from utils.async_utils import run_async
from utils.gateway_edgesync_format import set_gateway_list_format
from utils.locust_http_client import LocustHttpClient
from utils.logger import global_logger
from utils.mqtt.chintm_parser import parse_chintm_device_list_format
from utils.mqtt.edge_sync_device_index import find_file_by_dev_key, find_file_by_dev_sn
from utils.mqtt.edge_sync_device_ops import (
    build_edge_sync_card_tuple,
    create_file_from_device,
    emit_devices_created,
    extract_device_info,
    refresh_edge_sync_file_list,
    update_file_from_device,
)
from utils.mqtt.edge_sync_file_path_ops import fetch_and_process_file_path
from utils.mqtt_engine.serde import dumps, loads
from utils.runtime_tuning import (
    opt8_create_batch_size,
    opt8_device_create_interval_ms,
    opt8_filepath_concurrency,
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


def _process_single_edge_sync_device_a1(device, index, client_id):
    """
    A1：仅创/更新设备元数据，不拉取 filePath。

    Returns:
        tuple: (ok, created, card_tuple|None, pending_model|None)
            pending_model = (url, device_key) 供 A2 使用
    """
    cloud_info = device.get('cloud', {}) if isinstance(device, dict) else {}
    device_key, dev_sn, _param = extract_device_info(device)
    model_url = (
        str(cloud_info.get('filePath', '') or '').strip()
        if isinstance(cloud_info, dict)
        else ''
    )

    if not device_key:
        global_logger.warning(
            f"第 {index + 1} 个设备的deviceKey为空，跳过处理，客户端ID: {client_id}"
        )
        return False, False, None, None

    pending_model = (model_url, device_key) if model_url else None

    matched_file = find_file_by_dev_key(device_key, client_id)
    if not matched_file and dev_sn:
        matched_file = find_file_by_dev_sn(dev_sn, client_id)

    if matched_file:
        global_logger.debug(
            f"找到匹配的文件: {matched_file}，开始更新，客户端ID: {client_id}"
        )
        success = update_file_from_device(matched_file, device, client_id)
        if not success:
            global_logger.error(f"更新文件失败: {matched_file}，客户端ID: {client_id}")
            return False, False, None, None
        return True, False, None, pending_model

    global_logger.debug(f"未找到匹配的文件，开始创建新文件，客户端ID: {client_id}")
    success = create_file_from_device(device, client_id)
    if not success:
        global_logger.error(f"为设备 {device_key} 创建文件失败，客户端ID: {client_id}")
        return False, False, None, None

    file_name = f"edge-sync-{device_key}.db"
    card = build_edge_sync_card_tuple(file_name, device_key, str(dev_sn or ""))
    return True, True, card, pending_model


def _run_opt8_a2_models(client_id: str, job_id: int, pending_models: list) -> None:
    """A2：延后串行/小并发灌 filePath 模型；过期 job 直接退出。"""
    from utils.mqtt.opt8_bulk_sync import is_opt8_job_current

    if not pending_models:
        return
    t0 = time.perf_counter()
    concurrency = opt8_filepath_concurrency()
    ok_n = 0
    fail_n = 0

    def _one(item):
        url, device_key = item
        if not is_opt8_job_current(client_id, job_id):
            return False
        try:
            fetch_and_process_file_path(url, device_key, client_id)
            return True
        except Exception as e:
            global_logger.error(
                f"opt=8 A2 灌模型失败: device={device_key}, err={e}，客户端ID: {client_id}",
                exc_info=True,
            )
            return False

    try:
        if concurrency <= 1:
            for item in pending_models:
                if not is_opt8_job_current(client_id, job_id):
                    global_logger.info(
                        f"opt=8 A2 已取消(job过期)，客户端ID: {client_id}, job_id={job_id}"
                    )
                    return
                if _one(item):
                    ok_n += 1
                else:
                    fail_n += 1
        else:
            with ThreadPoolExecutor(max_workers=concurrency) as pool:
                futures = []
                for item in pending_models:
                    if not is_opt8_job_current(client_id, job_id):
                        break
                    futures.append(pool.submit(_one, item))
                for fut in as_completed(futures):
                    if not is_opt8_job_current(client_id, job_id):
                        break
                    try:
                        if fut.result():
                            ok_n += 1
                        else:
                            fail_n += 1
                    except Exception:
                        fail_n += 1
    finally:
        elapsed_ms = (time.perf_counter() - t0) * 1000.0
        global_logger.info(
            f"opt8_a2_ms={elapsed_ms:.0f} ok={ok_n} fail={fail_n} "
            f"total={len(pending_models)} 客户端ID: {client_id} job_id={job_id}"
        )


def _validate_device_count(client_id: str, expected_min: int) -> bool:
    """结束校验：DB 设备数是否达到预期下限；不足则返回 False 触发 force_reload。"""
    try:
        from utils.tab_device_service import TabDeviceService

        items = TabDeviceService.list_devices_for_tab(client_id)
        actual = len(items or [])
        if actual < expected_min:
            global_logger.warning(
                f"opt=8 结束校验失败: db={actual} < expected_min={expected_min}，"
                f"将 force_reload，客户端ID: {client_id}"
            )
            return False
        return True
    except Exception as e:
        global_logger.debug(f"opt=8 结束校验异常（将 force_reload）: {e}")
        return False


def process_edge_sync_list_response(handler, response_json, client_id):
    """
    处理 EdgeSync 设备列表：A1 仅建库 + delta UI；A2 延后灌 filePath。
    """
    from utils.mqtt.opt8_bulk_sync import begin_opt8_job, end_opt8_job, is_opt8_job_current

    job_id = 0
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
            f"发现 {device_count} 个设备，开始 A1 建库，客户端ID: {client_id}"
        )

        job_id = begin_opt8_job(client_id)
        t0 = time.perf_counter()
        batch_size = opt8_create_batch_size()
        create_interval_s = opt8_device_create_interval_ms() / 1000.0

        start_count = 0
        try:
            from utils.tab_device_service import TabDeviceService

            start_count = len(TabDeviceService.list_devices_for_tab(client_id) or [])
        except Exception:
            start_count = 0

        pending_models: list = []
        pending_cards: list = []
        created_n = 0
        updated_n = 0
        failed_n = 0

        try:
            for index, device in enumerate(devices):
                if not is_opt8_job_current(client_id, job_id):
                    global_logger.info(
                        f"opt=8 A1 被新任务取代，中止，客户端ID: {client_id}"
                    )
                    return

                try:
                    ok, created, card, pending_model = _process_single_edge_sync_device_a1(
                        device, index, client_id
                    )
                except Exception as one_e:
                    failed_n += 1
                    global_logger.error(
                        f"opt=8 A1 单台失败 index={index}: {one_e}，客户端ID: {client_id}",
                        exc_info=True,
                    )
                    continue

                if pending_model:
                    pending_models.append(pending_model)

                if not ok:
                    failed_n += 1
                    continue

                if created:
                    created_n += 1
                    if card is not None:
                        pending_cards.append(card)
                else:
                    updated_n += 1

                if create_interval_s > 0:
                    time.sleep(create_interval_s)

                if len(pending_cards) >= batch_size:
                    emit_devices_created(handler, client_id, pending_cards, job_id)
                    pending_cards = []

            if pending_cards and is_opt8_job_current(client_id, job_id):
                emit_devices_created(handler, client_id, pending_cards, job_id)

            elapsed_ms = (time.perf_counter() - t0) * 1000.0
            global_logger.info(
                f"opt8_a1_ms={elapsed_ms:.0f} created={created_n} updated={updated_n} "
                f"failed={failed_n} 客户端ID: {client_id} job_id={job_id}"
            )

            if is_opt8_job_current(client_id, job_id):
                expected_min = start_count + created_n
                need_force = not _validate_device_count(client_id, expected_min)
                if need_force:
                    refresh_edge_sync_file_list(
                        handler, client_id, force_reload=True, incremental=False
                    )
                elif updated_n > 0 and created_n == 0:
                    refresh_edge_sync_file_list(
                        handler, client_id, force_reload=False, incremental=True
                    )

            # A2 延后灌模型（不占用 A1 主路径；generation 过期则退出）
            if pending_models and is_opt8_job_current(client_id, job_id):
                models = list(pending_models)
                jid = job_id
                cid = client_id
                run_async(_run_opt8_a2_models, cid, jid, models)
        finally:
            end_opt8_job(client_id, job_id)
    except Exception as e:
        if job_id:
            end_opt8_job(client_id, job_id)
        else:
            from utils.mqtt.opt8_bulk_sync import set_opt8_bulk_sync_active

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
