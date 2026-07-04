"""本地 ALM 查询 — MQTT 模式设备命令支持。"""

from __future__ import annotations

from typing import Any

from components.ai.alm_query_slots import AlmQuerySlots, empty_slots

# 设备CRUD工具（延迟导入避免循环依赖）
_device_crud_tools = None

def _get_device_crud_tools():
    global _device_crud_tools
    if _device_crud_tools is None:
        from utils.xiaotai.tools.device_crud_tools import device_crud_tools
        _device_crud_tools = device_crud_tools
    return _device_crud_tools


def format_tool_runs_report(tool_runs: list[dict]) -> str:
    """格式化工具执行结果报告"""
    if not tool_runs:
        return ""
    
    parts = []
    for i, run in enumerate(tool_runs):
        tool_name = run.get("tool", "unknown")
        result = run.get("result", {})
        ok = result.get("ok", False)
        
        if ok:
            data = result.get("data", {})
            parts.append(f"工具 #{i+1}: {tool_name} - 成功")
            if data:
                parts.append(f"  结果: {str(data)[:200]}")
        else:
            error = result.get("error", "未知错误")
            parts.append(f"工具 #{i+1}: {tool_name} - 失败")
            parts.append(f"  错误: {error}")
    
    return "\n".join(parts)


def run_data_query(
    user_prompt: str,
    *,
    alm_scope: dict[str, Any] | None = None,
    slots: AlmQuerySlots | None = None,
) -> tuple[dict, list[dict], str, bool, AlmQuerySlots]:
    """
    执行数据查询（保持原有接口兼容）
    
    Returns:
        (plan, tool_runs, report, need_llm, updated_slots)
    """
    from utils.xiaotai.tools.intent_recognizer import intent_recognizer, IntentType
    
    plan = {"mode": "tool"}
    tool_runs = []
    report = ""
    need_llm = False
    
    parsed_intent = intent_recognizer.recognize(user_prompt)
    
    if parsed_intent["intent"] != IntentType.UNKNOWN and parsed_intent["confidence"] >= 0.3:
        tab_title = alm_scope.get("tab_label", "") if alm_scope else "MQTT"
        
        result = _execute_intent(parsed_intent, tab_title)
        
        tool_runs.append({
            "tool": "device_operation",
            "result": {"ok": True, "data": {"message": result}}
        })
        report = format_tool_runs_report(tool_runs)
    else:
        plan = {"mode": "chat"}
    
    return plan, tool_runs, report, need_llm, slots or empty_slots()


def try_local_tool_answer(
    user_prompt: str,
    *,
    allow_analysis_snapshot: bool = False,
    scope: dict[str, Any] | None = None,
    alm_scope: dict[str, Any] | None = None,
    slots: AlmQuerySlots | None = None,
) -> tuple[str | None, AlmQuerySlots]:
    """
    尝试使用本地工具回答用户请求
    
    Args:
        user_prompt: 用户输入
        allow_analysis_snapshot: 是否允许分析快照
        scope: 作用域
        alm_scope: ALM作用域
        slots: 查询槽位
        
    Returns:
        (回答内容, 槽位)
    """
    from utils.xiaotai.tools.intent_recognizer import intent_recognizer, IntentType
    
    # 识别用户意图
    parsed_intent = intent_recognizer.recognize(user_prompt)
    
    if parsed_intent["intent"] == IntentType.UNKNOWN or parsed_intent["confidence"] < 0.3:
        return None, slots or empty_slots()
    
    tab_title = scope.get("tab_label", "") if scope else "MQTT"
    
    result = _execute_intent(parsed_intent, tab_title)
    return result, slots or empty_slots()


def _execute_intent(parsed_intent: dict, tab_title: str) -> str:
    """
    执行用户意图
    
    Args:
        parsed_intent: 解析后的意图
        tab_title: 当前页签标题
        
    Returns:
        执行结果消息
    """
    from utils.xiaotai.tools.intent_recognizer import IntentType
    
    intent = parsed_intent["intent"]
    entities = parsed_intent.get("entities", {})
    confidence = parsed_intent["confidence"]
    
    if intent == IntentType.CREATE_DEVICE:
        return _handle_create_device(entities, tab_title)
    
    elif intent == IntentType.DELETE_DEVICE:
        return _handle_delete_device(entities, tab_title)
    
    elif intent == IntentType.QUERY_DEVICE:
        return _handle_query_device(entities, tab_title)
    
    elif intent == IntentType.UPDATE_DEVICE:
        return _handle_update_device(entities, tab_title)
    
    elif intent == IntentType.CREATE_POINT:
        return _handle_create_point(entities, tab_title)
    
    elif intent == IntentType.DELETE_POINT:
        return _handle_delete_point(entities, tab_title)
    
    elif intent == IntentType.UPDATE_POINT:
        return _handle_update_point(entities, tab_title)
    
    elif intent == IntentType.QUERY_POINT:
        return _handle_query_point(entities, tab_title)
    
    return "未识别的意图"


def _handle_create_device(entities: dict, tab_title: str) -> str:
    """处理创建设备意图"""
    count = entities.get("count", 1)
    device_name = entities.get("device_name")
    
    if count > 1:
        # 批量创建
        prefix = device_name or "device_"
        devices = []
        for i in range(1, count + 1):
            devices.append({
                "name": f"{prefix}{i}",
                "dev_key": f"dev_{prefix}{i}",
                "dev_sn": f"SN{i:06d}"
            })
        
        success_count, fail_count = _get_device_crud_tools().batch_create_devices(tab_title, devices)
        
        if fail_count == 0:
            return f"成功创建 {success_count} 台设备"
        else:
            return f"创建完成：成功 {success_count} 台，失败 {fail_count} 台"
    
    else:
        # 创建单个设备
        if not device_name:
            return "请告诉我要创建的设备名称，例如：创建设备 sensor_1"
        
        success, msg = _get_device_crud_tools().create_device(
            tab_title, device_name, f"dev_{device_name}"
        )
        
        if success:
            return f"成功创建设备：{device_name}"
        else:
            return f"创建设备失败：{msg}"


def _handle_delete_device(entities: dict, tab_title: str) -> str:
    """处理删除设备意图"""
    device_name = entities.get("device_name")
    
    if not device_name:
        return "请告诉我要删除的设备名称，例如：删除设备 sensor_1"
    
    devices = _get_device_crud_tools().query_devices(tab_title)
    target_device = next(
        (d for d in devices if d.get("file_name") == device_name),
        None
    )
    
    if not target_device:
        return f"未找到设备：{device_name}"
    
    success, msg = _get_device_crud_tools().delete_device(tab_title, target_device["id"])
    
    if success:
        return f"成功删除设备：{device_name}"
    else:
        return f"删除设备失败：{msg}"


def _handle_query_device(entities: dict, tab_title: str) -> str:
    """处理查询设备意图"""
    device_name = entities.get("device_name")
    count_only = 'count' in entities or '多少' in entities.get('raw_input', '')
    
    if device_name:
        # 查询单个设备详情
        devices = _get_device_crud_tools().query_devices(tab_title)
        target_device = next(
            (d for d in devices if d.get("file_name") == device_name),
            None
        )
        
        if not target_device:
            return f"未找到设备：{device_name}"
        
        points = _get_device_crud_tools().query_points(tab_title, target_device["id"])
        
        result = f"设备详情：\n"
        result += f"名称：{target_device.get('file_name', '')}\n"
        result += f"Key：{target_device.get('dev_key', '')}\n"
        result += f"序列号：{target_device.get('dev_sn', '')}\n"
        result += f"测点数：{len(points)}\n"
        
        if points:
            result += "测点列表：\n"
            for point in points[:5]:
                result += f"  - {point.get('key', '')}: {point.get('val', '')}\n"
            if len(points) > 5:
                result += f"  ... 还有 {len(points) - 5} 个测点"
        
        return result
    
    else:
        # 查询设备列表或数量
        devices = _get_device_crud_tools().query_devices(tab_title)
        
        if count_only:
            return f"当前页签共有 {len(devices)} 台设备"
        
        if not devices:
            return "当前页签暂无设备"
        
        result = f"设备列表（共 {len(devices)} 台）：\n"
        for device in devices[:10]:
            result += f"- {device.get('file_name', '未知')} "
            result += f"(Key: {device.get('dev_key', '')}, "
            result += f"测点数: {device.get('points_count', 0)})\n"
        
        if len(devices) > 10:
            result += f"... 还有 {len(devices) - 10} 台设备未显示"
        
        return result


def _handle_update_device(entities: dict, tab_title: str) -> str:
    """处理更新设备意图"""
    device_name = entities.get("device_name")
    new_name = entities.get("new_device_name")
    
    if not device_name:
        return "请告诉我要修改的设备名称，例如：修改设备 sensor_1 为 sensor_new"
    
    if not new_name:
        return "请告诉我新的设备名称，例如：修改设备 sensor_1 为 sensor_new"
    
    devices = _get_device_crud_tools().query_devices(tab_title)
    target_device = next(
        (d for d in devices if d.get("file_name") == device_name),
        None
    )
    
    if not target_device:
        return f"未找到设备：{device_name}"
    
    success, msg = _get_device_crud_tools().update_device(
        tab_title, target_device["id"], {"file_name": new_name}
    )
    
    if success:
        return f"成功将设备 {device_name} 重命名为 {new_name}"
    else:
        return f"更新设备失败：{msg}"


def _handle_create_point(entities: dict, tab_title: str) -> str:
    """处理新增测点意图"""
    device_name = entities.get("device_name")
    point_name = entities.get("point_name")
    count = entities.get("count", 1)
    
    if not device_name:
        return "请告诉我要在哪个设备上添加测点，例如：在 sensor_1 添加测点 temp"
    
    devices = _get_device_crud_tools().query_devices(tab_title)
    target_device = next(
        (d for d in devices if d.get("file_name") == device_name),
        None
    )
    
    if not target_device:
        return f"未找到设备：{device_name}"
    
    if count > 1:
        # 批量创建测点
        points = []
        prefix = point_name or "point_"
        for i in range(1, count + 1):
            points.append({
                "_name": f"{prefix}{i}",
                "key": f"{prefix}{i}",
                "val": "0",
                "data_type": "float"
            })
        
        success_count, fail_count = _get_device_crud_tools().batch_create_points(
            tab_title, target_device["id"], points
        )
        
        if fail_count == 0:
            return f"成功在设备 {device_name} 上创建 {success_count} 个测点"
        else:
            return f"创建完成：成功 {success_count} 个，失败 {fail_count} 个"
    
    else:
        # 创建单个测点
        if not point_name:
            return "请告诉我要创建的测点名称，例如：在 sensor_1 添加测点 temp"
        
        point_data = {
            "_name": point_name,
            "key": point_name,
            "val": "0",
            "data_type": "float"
        }
        
        success, msg = _get_device_crud_tools().create_point(
            tab_title, target_device["id"], point_data
        )
        
        if success:
            return f"成功在设备 {device_name} 上新增测点：{point_name}"
        else:
            return f"新增测点失败：{msg}"


def _handle_delete_point(entities: dict, tab_title: str) -> str:
    """处理删除测点意图"""
    device_name = entities.get("device_name")
    point_name = entities.get("point_name")
    
    if not device_name:
        return "请告诉我要在哪个设备上删除测点，例如：删除 sensor_1 的测点 temp"
    
    if not point_name:
        return "请告诉我要删除的测点名称，例如：删除 sensor_1 的测点 temp"
    
    devices = _get_device_crud_tools().query_devices(tab_title)
    target_device = next(
        (d for d in devices if d.get("file_name") == device_name),
        None
    )
    
    if not target_device:
        return f"未找到设备：{device_name}"
    
    success, msg = _get_device_crud_tools().delete_point(
        tab_title, target_device["id"], point_name
    )
    
    if success:
        return f"成功删除设备 {device_name} 的测点：{point_name}"
    else:
        return f"删除测点失败：{msg}"


def _handle_update_point(entities: dict, tab_title: str) -> str:
    """处理更新测点意图"""
    device_name = entities.get("device_name")
    point_name = entities.get("point_name")
    point_value = entities.get("point_value")
    
    if not device_name:
        return "请告诉我要更新哪个设备的测点，例如：设置 sensor_1 的测点 temp=25"
    
    if not point_name:
        return "请告诉我要更新的测点名称，例如：设置 sensor_1 的测点 temp=25"
    
    if point_value is None:
        return "请告诉我测点的新值，例如：设置 sensor_1 的测点 temp=25"
    
    devices = _get_device_crud_tools().query_devices(tab_title)
    target_device = next(
        (d for d in devices if d.get("file_name") == device_name),
        None
    )
    
    if not target_device:
        return f"未找到设备：{device_name}"
    
    success, msg = _get_device_crud_tools().update_point(
        tab_title, target_device["id"], point_name, {"val": str(point_value)}
    )
    
    if success:
        return f"成功更新设备 {device_name} 的测点 {point_name} 值为 {point_value}"
    else:
        return f"更新测点失败：{msg}"


def _handle_query_point(entities: dict, tab_title: str) -> str:
    """处理查询测点意图"""
    device_name = entities.get("device_name")
    
    if not device_name:
        return "请告诉我要查询哪个设备的测点，例如：查看 sensor_1 的测点"
    
    devices = _get_device_crud_tools().query_devices(tab_title)
    target_device = next(
        (d for d in devices if d.get("file_name") == device_name),
        None
    )
    
    if not target_device:
        return f"未找到设备：{device_name}"
    
    points = _get_device_crud_tools().query_points(tab_title, target_device["id"])
    
    if not points:
        return f"设备 {device_name} 暂无测点"
    
    result = f"设备 {device_name} 的测点列表（共 {len(points)} 个）：\n"
    for point in points:
        result += f"- {point.get('key', '')}: {point.get('val', '')} "
        result += f"({point.get('data_type', '')})\n"
    
    return result