"""Write EdgeSync filePath payload into device DB files."""

import os
import time

from utils.file_handler import global_file_handler
from utils.logger import global_logger
from utils.mqtt.edge_sync_device_index import find_file_by_dev_key


def update_file_with_points(points, device_key, client_id):
    """
    更新文件，添加新测点
    
    Args:
        points: 测点数组
        device_key: 设备的deviceKey
        client_id: 客户端ID
    """
    try:
        from components.value_edit_widget import default_stored_val_for_import

        # 查找对应设备的文件
        file_path = find_file_by_dev_key(device_key, client_id)
        if not file_path:
            global_logger.error(f"未找到设备 {device_key} 对应的文件，跳过更新，客户端ID: {client_id}")
            return
        
        global_logger.info(f"找到设备 {device_key} 对应的文件: {file_path}，开始更新，客户端ID: {client_id}")
        
        # 检查文件类型
        ext = os.path.splitext(file_path)[1].lower()

        # 处理Excel或DB文件
        if ext == '.db':
            # 读取文件内容（使用统一的read_file方法）
            file_data = global_file_handler.read_file(file_path)
            existing_keys = set()
            if file_data:
                for point in file_data.get('points', []):
                    if 'key' in point:
                        existing_keys.add(point['key'])
            
            # 添加新测点（去重）
            new_points = []
            added_points = []  # 用于批量记录添加的测点
            updated_points = []  # 用于批量记录更新的测点
            added_count = 0
            current_ts = int(time.time() * 1000)
            
            # 保留现有测点
            new_points.extend(file_data.get('points', []))
            
            for point in points:
                point_key = point.get('key', '')
                if point_key and point_key not in existing_keys:
                    read_write = point.get('readWrite', '')
                    if not read_write:
                        north = point.get('north', {})
                        if isinstance(north, dict):
                            read_write = north.get('readWrite', '')
                    
                    unit = point.get('unit', '')
                    if not unit:
                        north = point.get('north', {})
                        if isinstance(north, dict):
                            unit = north.get('unit', '')
                    
                    sync_data = []
                    north = point.get('north', {})
                    if isinstance(north, dict):
                        sync_array = north.get('sync', [])
                        if isinstance(sync_array, list):
                            for sync_item in sync_array:
                                if isinstance(sync_item, dict) and 'strategy' in sync_item:
                                    sync_data.append({
                                        'strategy': sync_item.get('strategy', ''),
                                        'param': sync_item.get('param', 0)
                                    })
                    
                    new_point = {
                        "_name": point_key,
                        "key": point_key,
                        "val": default_stored_val_for_import(point_key, unit),
                        "readWrite": read_write,
                        "unit": unit,
                        "ts": current_ts,
                        "sync": sync_data
                    }
                    
                    new_points.append(new_point)
                    existing_keys.add(point_key)
                    added_count += 1
                    added_points.append(point_key)  # 记录添加的测点
                elif point_key in existing_keys:
                    # 测点已存在，更新其所有相关数据
                    # 查找并更新现有测点
                    for existing_point in new_points:
                        if existing_point.get('key') == point_key:
                            # 提取readWrite值
                            read_write = point.get('readWrite', '')
                            if not read_write:
                                north = point.get('north', {})
                                if isinstance(north, dict):
                                    read_write = north.get('readWrite', '')
                            
                            # 提取unit值
                            unit = point.get('unit', '')
                            if not unit:
                                north = point.get('north', {})
                                if isinstance(north, dict):
                                    unit = north.get('unit', '')
                            
                            # 提取sync数组
                            sync_data = []
                            north = point.get('north', {})
                            if isinstance(north, dict):
                                sync_array = north.get('sync', [])
                                if isinstance(sync_array, list):
                                    for sync_item in sync_array:
                                        if isinstance(sync_item, dict) and 'strategy' in sync_item:
                                            sync_data.append({
                                                'strategy': sync_item.get('strategy', ''),
                                                'param': sync_item.get('param', 0)
                                            })
                            
                            if read_write:
                                existing_point['readWrite'] = read_write
                            if unit:
                                existing_point['unit'] = unit
                            existing_point['sync'] = sync_data
                            added_count += 1
                            updated_points.append(point_key)  # 记录更新的测点
                            break
                    else:
                        pass  # 测点已存在且无变化，静默处理
                
                # 处理子测点（subPoints）
                south = point.get('south', {})
                if isinstance(south, dict):
                    south_point = south.get('point', {})
                    if isinstance(south_point, dict):
                        sub_points = south_point.get('subPoints', [])
                        if isinstance(sub_points, list):
                            for sub_point in sub_points:
                                sub_point_key = sub_point.get('key', '')
                                if sub_point_key:
                                    # 提取子测点的readWrite值
                                    sub_read_write = sub_point.get('readWrite', '')
                                    if not sub_read_write:
                                        sub_north = sub_point.get('north', {})
                                        if isinstance(sub_north, dict):
                                            sub_read_write = sub_north.get('readWrite', '')
                                    
                                    # 提取子测点的unit值
                                    sub_unit = sub_point.get('unit', '')
                                    if not sub_unit:
                                        sub_north = sub_point.get('north', {})
                                        if isinstance(sub_north, dict):
                                            sub_unit = sub_north.get('unit', '')
                                    
                                    # 提取子测点的sync数组
                                    sub_sync_data = []
                                    sub_north = sub_point.get('north', {})
                                    if isinstance(sub_north, dict):
                                        sub_sync_array = sub_north.get('sync', [])
                                        if isinstance(sub_sync_array, list):
                                            for sub_sync_item in sub_sync_array:
                                                if isinstance(sub_sync_item, dict) and 'strategy' in sub_sync_item:
                                                    sub_sync_data.append({
                                                        'strategy': sub_sync_item.get('strategy', ''),
                                                        'param': sub_sync_item.get('param', 0)
                                                    })
                                    
                                    if sub_point_key not in existing_keys:
                                        # 创建子测点对象
                                        sub_new_point = {
                                            "_name": sub_point_key,
                                            "key": sub_point_key,
                                            "val": default_stored_val_for_import(
                                                sub_point_key, sub_unit
                                            ),
                                            "readWrite": sub_read_write,
                                            "unit": sub_unit,
                                            "ts": current_ts,
                                            "sync": sub_sync_data
                                        }
                                        
                                        # 添加到数组
                                        new_points.append(sub_new_point)
                                        existing_keys.add(sub_point_key)
                                        added_count += 1
                                        global_logger.info(f"添加子测点: {sub_point_key}，设备: {device_key}，客户端ID: {client_id}")
                                    else:
                                        # 子测点已存在，更新其所有相关数据
                                        for existing_sub_point in new_points:
                                            if existing_sub_point.get('key') == sub_point_key:
                                                # 更新所有字段（仅当新数据有值时才更新）
                                                if sub_read_write:
                                                    existing_sub_point['readWrite'] = sub_read_write
                                                if sub_unit:
                                                    existing_sub_point['unit'] = sub_unit
                                                existing_sub_point['sync'] = sub_sync_data
                                                added_count += 1
                                                global_logger.info(f"更新子测点数据: {sub_point_key}，设备: {device_key}，客户端ID: {client_id}")
                                                break
            
            if added_count > 0:
                success = global_file_handler.update_points_data(file_path, new_points)
                if success:
                    log_msg = f"批量更新文件成功: +{len(added_points)}新增, ~{len(updated_points)}更新"
                    if len(added_points) <= 5:
                        log_msg += f" [{', '.join(added_points[:5])}]"
                    if len(updated_points) <= 5:
                        log_msg += f" [{', '.join(updated_points[:5])}]"
                    global_logger.info(f"{log_msg}，设备: {device_key}，客户端ID: {client_id}")
                else:
                    global_logger.error(f"更新文件失败: {file_path}，客户端ID: {client_id}")
            else:
                pass  # 无变化，静默处理
        else:
            # 只支持Excel文件，跳过其他类型文件
            global_logger.warning(f"不支持的文件类型: {ext}，跳过更新，文件: {file_path}，客户端ID: {client_id}")
            
    except Exception as e:
        global_logger.error(f"更新文件时发生异常: {e}，设备: {device_key}，客户端ID: {client_id}", exc_info=True)



def update_file_with_events(events, device_key, client_id):
    """
    更新文件，添加新事件
    
    Args:
        events: 事件数组
        device_key: 设备的deviceKey
        client_id: 客户端ID
    """
    try:
        # 查找对应设备的文件
        file_path = find_file_by_dev_key(device_key, client_id)
        if not file_path:
            global_logger.error(f"未找到设备 {device_key} 对应的文件，跳过更新，客户端ID: {client_id}")
            return
        
        global_logger.info(f"找到设备 {device_key} 对应的文件: {file_path}，开始更新事件，客户端ID: {client_id}")
        
        # 检查文件类型
        ext = os.path.splitext(file_path)[1].lower()

        # 处理Excel或DB文件
        if ext == '.db':
            # 读取文件内容（使用统一的read_file方法）
            file_data = global_file_handler.read_file(file_path)

            # 保留现有事件（按 identifier/code 建索引，支持 upsert）
            new_events = list(file_data.get("events", []))
            index_by_id = {}
            for i, ev in enumerate(new_events):
                if not isinstance(ev, dict):
                    continue
                eid = str(ev.get("identifier") or ev.get("code") or "").strip()
                if eid:
                    index_by_id[eid] = i
            existing_identifiers = set(index_by_id.keys())

            added_count = 0
            updated_count = 0
            current_ts = int(time.time() * 1000)

            from utils.event_import_mapper import cloud_row_to_event, event_record_is_incomplete

            for event in events:
                mapped = cloud_row_to_event(event, current_ts)
                if mapped:
                    event_identifier = mapped["identifier"]
                    new_event = mapped
                else:
                    event_identifier = str(event.get("identifier", "") or "").strip()
                    if not event_identifier:
                        continue
                    # 兼容 filePath/chintm 旧字段
                    out_params = []
                    output_params_val = event.get("outputParams", "")
                    if isinstance(output_params_val, list):
                        for item in output_params_val:
                            if isinstance(item, dict) and "pointKey" in item:
                                point_key_val = item["pointKey"]
                                out_params.append({
                                    "key": point_key_val,
                                    "val": point_key_val,
                                    "ts": current_ts,
                                })
                    elif isinstance(output_params_val, str):
                        values = [v.strip() for v in output_params_val.split("\n") if v.strip()]
                        for val in values:
                            out_params.append({
                                "key": event.get("pointIdentifier", event.get("pointKey", "")),
                                "val": val,
                                "ts": current_ts,
                            })
                    else:
                        out_params.append({
                            "key": event.get("pointIdentifier", event.get("pointKey", "")),
                            "val": output_params_val,
                            "ts": current_ts,
                        })
                    expression = event.get("expression", "")
                    conditions = event.get("conditions", {})
                    if isinstance(conditions, list):
                        if conditions and isinstance(conditions[0], dict):
                            expression = conditions[0].get("expression", expression)
                    elif isinstance(conditions, dict):
                        expression = conditions.get("expression", expression)
                    new_event = {
                        "_name": event.get("name", event_identifier),
                        "type": event.get("eventType", event.get("type", "")),
                        "eventType": event.get("eventType", event.get("type", "")),
                        "code": event_identifier,
                        "identifier": event_identifier,
                        "ts": current_ts,
                        "outParams": out_params,
                        "expression": expression,
                    }

                if event_identifier in index_by_id:
                    old = new_events[index_by_id[event_identifier]]
                    if old != new_event or event_record_is_incomplete(old):
                        new_events[index_by_id[event_identifier]] = new_event
                        updated_count += 1
                        global_logger.info(
                            f"更新事件: {event_identifier}，设备: {device_key}，客户端ID: {client_id}"
                        )
                    continue

                new_events.append(new_event)
                index_by_id[event_identifier] = len(new_events) - 1
                existing_identifiers.add(event_identifier)
                added_count += 1
                global_logger.info(
                    f"添加新事件: {event_identifier}，设备: {device_key}，客户端ID: {client_id}"
                )

            if added_count > 0 or updated_count > 0:
                success = global_file_handler.update_db_file(
                    file_path, new_events, "events"
                )
                if success:
                    global_logger.info(
                        f"成功更新文件，新增 {added_count} 个、更新 {updated_count} 个事件，"
                        f"文件: {file_path}，客户端ID: {client_id}"
                    )
                else:
                    global_logger.error(f"更新文件失败: {file_path}，客户端ID: {client_id}")
            else:
                global_logger.info(f"没有新事件需要添加，文件: {file_path}，客户端ID: {client_id}")
        else:
            # 只支持Excel文件，跳过其他类型文件
            global_logger.warning(f"不支持的文件类型: {ext}，跳过更新，文件: {file_path}，客户端ID: {client_id}")
            
    except Exception as e:
        global_logger.error(f"更新文件时发生异常: {e}，设备: {device_key}，客户端ID: {client_id}", exc_info=True)



def update_file_with_services(services, device_key, client_id):
    """
    更新文件，添加新服务
    
    Args:
        services: 服务数组
        device_key: 设备的deviceKey
        client_id: 客户端ID
    """
    try:
        # 查找对应设备的文件
        file_path = find_file_by_dev_key(device_key, client_id)
        if not file_path:
            global_logger.error(f"未找到设备 {device_key} 对应的文件，跳过更新，客户端ID: {client_id}")
            return
        
        global_logger.info(f"找到设备 {device_key} 对应的文件: {file_path}，开始更新服务，客户端ID: {client_id}")
        
        # 检查文件类型
        ext = os.path.splitext(file_path)[1].lower()

        # 处理Excel或DB文件
        if ext == '.db':
            # 读取文件内容（使用统一的read_file方法）
            file_data = global_file_handler.read_file(file_path)
            existing_identifiers = set()
            if file_data:
                for service in file_data.get('services', []):
                    if 'identifier' in service:
                        existing_identifiers.add(service['identifier'])
            
            # 添加新服务（去重）
            new_services = []
            added_count = 0
            current_ts = int(time.time() * 1000)
            
            # 保留现有服务
            new_services.extend(file_data.get('services', []))
            
            for service in services:
                service_identifier = service.get('identifier', '')
                if service_identifier and service_identifier not in existing_identifiers:
                    # 提取inputParams中的pointKey值
                    input_params = service.get('inputParams', [])
                    input_point_keys = []
                    for param in input_params:
                        if isinstance(param, dict) and 'pointKey' in param:
                            input_point_keys.append(param['pointKey'])
                    input_point_keys_str = '\n'.join(input_point_keys)
                    
                    # 提取outputParams中的pointKey值
                    output_params = service.get('outputParams', [])
                    output_point_keys = []
                    for param in output_params:
                        if isinstance(param, dict) and 'pointKey' in param:
                            output_point_keys.append(param['pointKey'])
                    output_point_keys_str = '\n'.join(output_point_keys)
                    
                    # 创建新服务对象
                    new_service = {
                        "identifier": service_identifier,  # 使用identifier作为identifier
                        "inputParams": input_params,
                        "outputParams": output_params,
                        "key": input_point_keys_str,  # 存储inputParams中的pointKey值（换行分隔）
                        "val": output_point_keys_str,  # 存储outputParams中的pointKey值（换行分隔）
                        "ts": current_ts  # 当前时间戳
                    }
                    
                    # 添加到数组
                    new_services.append(new_service)
                    existing_identifiers.add(service_identifier)
                    added_count += 1
                    global_logger.info(f"添加新服务: {service_identifier}，设备: {device_key}，客户端ID: {client_id}")
                elif service_identifier in existing_identifiers:
                    global_logger.info(f"服务 {service_identifier} 已存在，跳过添加，设备: {device_key}，客户端ID: {client_id}")
            
            if added_count > 0:
                success = global_file_handler.update_db_file(
                    file_path, new_services, "services"
                )
                if success:
                    global_logger.info(f"成功更新文件，添加了 {added_count} 个新服务，文件: {file_path}，客户端ID: {client_id}")
                else:
                    global_logger.error(f"更新文件失败: {file_path}，客户端ID: {client_id}")
            else:
                global_logger.info(f"没有新服务需要添加，文件: {file_path}，客户端ID: {client_id}")
        else:
            # 只支持Excel文件，跳过其他类型文件
            global_logger.warning(f"不支持的文件类型: {ext}，跳过更新，文件: {file_path}，客户端ID: {client_id}")
            
    except Exception as e:
        global_logger.error(f"更新文件时发生异常: {e}，设备: {device_key}，客户端ID: {client_id}", exc_info=True)

