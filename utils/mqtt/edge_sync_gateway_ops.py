"""opt=8 EdgeSync gateway.db creation and default template merge."""

import os
import time

from components.file_handling_abstract import FileHandlingAbstract
from utils.file_handler import global_file_handler
from utils.logger import global_logger
from utils.mqtt.edge_sync_device_index import find_file_by_dev_key
from utils.mqtt.edge_sync_device_ops import extract_device_info, refresh_edge_sync_file_list
from utils.mqtt.gateway_default_templates import (
    load_gateway_default_model_point_rows,
    load_gateway_default_service_rows,
)
from utils.path_manager import global_path_manager


def merge_gateway_default_template_points(gateway_path, client_id):
    """
    将网关默认模型测点合并进新建 网关.db（与测点导入共用 ModelImportDialog._row_to_point）。
    按 key 去重，不覆盖已有测点（保留 create_new_db_file 写入的 @online_status 等）。
    """
    try:
        rows = load_gateway_default_model_point_rows()
        if not rows:
            return
        from components.dialogs.model_import_dialog import ModelImportDialog

        file_data = global_file_handler.read_file(gateway_path) or {}
        existing = list(file_data.get("points") or [])
        existing_keys = {
            str(p.get("key"))
            for p in existing
            if isinstance(p, dict) and p.get("key")
        }
        ts_ms = int(time.time() * 1000)
        merged = list(existing)
        seen_new = set()
        added = 0
        for row in rows:
            pt = ModelImportDialog._row_to_point(row, ts_ms)
            if not pt:
                continue
            k = pt["key"]
            if k in seen_new:
                continue
            seen_new.add(k)
            if k in existing_keys:
                continue
            merged.append(pt)
            existing_keys.add(k)
            added += 1
        if added == 0:
            return
        ok = global_file_handler.update_points_data(gateway_path, merged)
        if ok:
            global_logger.info(
                f"opt=8 网关.db 已合并默认测点 {added} 条，客户端ID: {client_id}"
            )
        else:
            global_logger.error(
                f"opt=8 网关.db 合并默认测点失败: {gateway_path}，客户端ID: {client_id}"
            )
    except Exception as e:
        global_logger.error(
            f"opt=8 合并网关默认测点异常: {e}，客户端ID: {client_id}",
            exc_info=True,
        )


def merge_gateway_default_template_services(gateway_path, client_id):
    """
    将网关默认模型服务合并进 网关.db（与「服务导入」共用 ModelImportDialog._row_to_service）。
    按 identifier 去重，仅追加。
    """
    try:
        rows = load_gateway_default_service_rows()
        if not rows:
            return
        from components.dialogs.model_import_dialog import ModelImportDialog

        file_data = global_file_handler.read_file(gateway_path) or {}
        existing = list(file_data.get("services") or [])
        existing_ids = {
            str(s.get("identifier"))
            for s in existing
            if isinstance(s, dict) and s.get("identifier")
        }
        ts_ms = int(time.time() * 1000)
        merged = list(existing)
        seen_new = set()
        added = 0
        for row in rows:
            svc = ModelImportDialog._row_to_service(row, ts_ms)
            if not svc:
                continue
            sid = svc["identifier"]
            if sid in seen_new:
                continue
            seen_new.add(sid)
            if sid in existing_ids:
                continue
            merged.append(svc)
            existing_ids.add(sid)
            added += 1
        if added == 0:
            return
        ok = global_file_handler.update_db_file(gateway_path, merged, "services")
        if ok:
            global_logger.info(
                f"opt=8 网关.db 已合并默认服务 {added} 条，客户端ID: {client_id}"
            )
        else:
            global_logger.error(
                f"opt=8 网关.db 合并默认服务失败: {gateway_path}，客户端ID: {client_id}"
            )
    except Exception as e:
        global_logger.error(
            f"opt=8 合并网关默认服务异常: {e}，客户端ID: {client_id}",
            exc_info=True,
        )


def ensure_opt8_gateway_db(handler, client_id, devs):
    """
    opt=8 时确保存在名为「网关」的 DB 设备文件（仅处理 devs 中首个有效 devKey）。
    若 devKey 已在任意设备文件中、或 网关.db 已存在且 devKey 冲突，则不创建。
    """
    try:
        from utils.base_classes import BaseUtils
        from utils.config_manager import global_config_manager

        tab_config = global_config_manager.load_config(client_id)
        sync_cloud = tab_config.get('sync_cloud', True)
        if not sync_cloud:
            global_logger.info(
                f"sync_cloud 关闭，跳过 opt=8 网关.db 创建，客户端ID: {client_id}"
            )
            return

        first_dev_key = None
        first_index = None
        for idx, dev in enumerate(devs):
            if not isinstance(dev, dict):
                continue
            dk = dev.get('devKey')
            if dk is None or dk == '':
                continue
            dk = str(dk).strip()
            if not dk:
                continue
            first_dev_key = dk
            first_index = idx
            break

        if not first_dev_key:
            return

        for idx, dev in enumerate(devs):
            if idx <= first_index or not isinstance(dev, dict):
                continue
            dk = dev.get('devKey')
            if dk is None or dk == '':
                continue
            dk = str(dk).strip()
            if dk:
                global_logger.info(
                    f"opt=8 网关.db 仅处理首个 devKey，忽略 devs[{idx}] devKey={dk}，客户端ID: {client_id}"
                )

        valid, vmsg = BaseUtils.validate_dev_key(first_dev_key)
        if not valid:
            global_logger.warning(
                f"opt=8 网关.db 跳过：devKey 校验失败: {vmsg}，devKey={first_dev_key}，客户端ID: {client_id}"
            )
            return

        if find_file_by_dev_key(first_dev_key, client_id):
            global_logger.debug(
                f"opt=8 网关.db 跳过：devKey 已在设备文件中，devKey={first_dev_key}，客户端ID: {client_id}"
            )
            return

        messagebody_dir = global_path_manager.get_messagebody_path()
        tab_folder = os.path.join(messagebody_dir, client_id)
        gateway_path = os.path.join(tab_folder, "网关.db")

        if os.path.isfile(gateway_path):
            _, _, _, existing_dk, _, _ = global_file_handler.get_file_info(gateway_path)
            if existing_dk == first_dev_key:
                from utils.gateway_edgesync_format import set_gateway_device_file

                set_gateway_device_file(client_id, FileHandlingAbstract.GATEWAY_DB_FILENAME)
                global_logger.debug(
                    f"opt=8 网关.db 已存在且 devKey 一致，跳过创建，客户端ID: {client_id}"
                )
                return
            global_logger.warning(
                f"opt=8 网关.db 已存在但 devKey 与消息不一致（文件内={existing_dk!r} 消息={first_dev_key!r}），不覆盖，客户端ID: {client_id}"
            )
            return

        if not os.path.exists(tab_folder):
            os.makedirs(tab_folder, exist_ok=True)
            global_logger.info(f"创建目录: {tab_folder}，客户端ID: {client_id}")

        device = {'cloud': {'deviceKey': first_dev_key}, 'hardware': {}}
        device_key, dev_sn, param_data = extract_device_info(device)

        success = global_file_handler.create_new_db_file(
            gateway_path, device_key, dev_sn, param_data
        )
        if success:
            from utils.gateway_edgesync_format import set_gateway_device_file

            set_gateway_device_file(client_id, FileHandlingAbstract.GATEWAY_DB_FILENAME)
            global_logger.info(
                f"opt=8 已创建网关设备文件: {gateway_path}，devKey={device_key}，客户端ID: {client_id}"
            )
            merge_gateway_default_template_points(gateway_path, client_id)
            merge_gateway_default_template_services(gateway_path, client_id)
            FileHandlingAbstract(client_id).promote_gateway_to_first()
            refresh_edge_sync_file_list(handler, client_id, force_reload=True)
        else:
            global_logger.error(
                f"opt=8 创建网关.db 失败: {gateway_path}，客户端ID: {client_id}"
            )
    except Exception as e:
        global_logger.error(
            f"opt=8 确保网关.db 失败: {e}，客户端ID: {client_id}", exc_info=True
        )
