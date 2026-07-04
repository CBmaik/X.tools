"""chintm 文本格式解析（EdgeSync / filePath 响应）。"""

from utils.logger import global_logger
from utils.mqtt_engine.serde import loads


def parse_chintm_device_list_format(content, client_id):
    """解析 EdgeSync 设备列表 chintm 格式。"""
    try:
        lines = content.strip().split("\n")
        encoding = None
        file_name = None
        devices = []

        for line in lines:
            line = line.strip()
            if line.startswith("encoding:"):
                encoding = line.split(":", 1)[1].strip()
            elif line.startswith("file:"):
                file_name = line.split(":", 1)[1].strip()
            elif line.startswith("-{"):
                device_str = line[1:].rstrip(";")
                devices.append(loads(device_str))

        if devices:
            return {
                "encoding": encoding or "UTF-8",
                "file": file_name or "unknown",
                "gateway": None,
                "devices": devices,
            }
        global_logger.warning(f"chintm格式解析失败，未找到设备信息，客户端ID: {client_id}")
        return None
    except Exception as exc:
        global_logger.error(f"解析chintm格式时发生异常: {exc}，客户端ID: {client_id}", exc_info=True)
        return None


def parse_chintm_file_format(content, client_id):
    """解析 filePath 响应的 chintm 文件格式（含 point/service/event 段）。"""
    try:
        lines = content.strip().split("\n")
        encoding = file_name = version = sver = hver = type_code = protl = None
        points, services, events = [], [], []
        current_section = None

        for line in lines:
            line = line.strip()
            if not line:
                continue
            if line.startswith("encoding:"):
                encoding = line.split(":", 1)[1].strip()
            elif line.startswith("file:"):
                file_name = line.split(":", 1)[1].strip()
            elif line.startswith("version:"):
                version = line.split(":", 1)[1].strip()
            elif line.startswith("sver:"):
                sver = line.split(":", 1)[1].strip()
            elif line.startswith("hver:"):
                hver = line.split(":", 1)[1].strip()
            elif line.startswith("typeCode:"):
                type_code = line.split(":", 1)[1].strip()
            elif line.startswith("protl:"):
                protl = line.split(":", 1)[1].strip()
            elif line == "point":
                current_section = "point"
            elif line == "service":
                current_section = "service"
            elif line == "event":
                current_section = "event"
            elif line.startswith("-") and current_section:
                if current_section == "point":
                    point_data = parse_chintm_point(line)
                    if point_data:
                        points.append(point_data)
                elif current_section == "service":
                    service_data = parse_chintm_service(line)
                    if service_data:
                        services.append(service_data)
                elif current_section == "event":
                    event_data = parse_chintm_event(line)
                    if event_data:
                        events.append(event_data)

        return {
            "encoding": encoding or "UTF-8",
            "file": file_name or "unknown",
            "version": version,
            "sver": sver,
            "hver": hver,
            "typeCode": type_code,
            "protl": protl,
            "points": points,
            "services": services,
            "events": events,
        }
    except Exception as exc:
        global_logger.error(
            f"解析chintm文件格式时发生异常: {exc}，客户端ID: {client_id}", exc_info=True
        )
        return None


def parse_chintm_point(line):
    try:
        line = line[1:].rstrip(";").strip()
        parts = line.split(",[", 1)
        if len(parts) < 2:
            return None

        point_name = parts[0].strip()
        attr_parts = parts[1].split("],[", 1)
        if len(attr_parts) < 2:
            return None

        attr_str = attr_parts[0]
        attr_list = [item.strip() for item in attr_str.split(",")]
        read_write = "r"
        for item in attr_list:
            if item in ("r", "w", "rw"):
                read_write = item
                break

        unit = ""
        for item in attr_list:
            if item and not item.startswith("(") and not item.endswith(")") and item not in (
                "f64", "r", "w", "rw",
            ):
                if not (item.isdigit() or (item.replace(".", "", 1).isdigit() and item.count(".") <= 1)):
                    unit = item
                    break

        return {"key": point_name, "readWrite": read_write, "unit": unit}
    except Exception as exc:
        global_logger.error(f"解析chintm测点数据时发生异常: {exc}")
        return None


def _split_bracket_aware(line):
    parts, current, in_brackets = [], "", False
    for char in line:
        if char == "[":
            in_brackets = True
            current += char
        elif char == "]":
            in_brackets = False
            current += char
        elif char == "," and not in_brackets:
            parts.append(current.strip())
            current = ""
        else:
            current += char
    if current:
        parts.append(current.strip())
    return parts


def parse_chintm_service(line):
    try:
        line = line[1:].rstrip(";").strip()
        parts = _split_bracket_aware(line)
        if not parts:
            return None

        service_name = parts[0]
        input_params, output_params = [], []
        bracket_index = 0
        for part in parts[1:]:
            if not (part.startswith("[") and part.endswith("]")):
                continue
            bracket_index += 1
            params = [p.strip() for p in part[1:-1].split(",")]
            filtered = [
                p for p in params
                if p and not (p.isdigit() or (p.replace(".", "", 1).isdigit() and p.count(".") <= 1))
            ]
            if not filtered:
                continue
            if bracket_index == 1:
                input_params.extend(filtered)
            elif bracket_index == 2:
                input_params.append(filtered[0])
                if len(filtered) > 1:
                    output_params.extend(filtered[1:])
            else:
                output_params.extend(filtered)

        return {
            "identifier": service_name,
            "inputParams": input_params,
            "outputParams": output_params,
        }
    except Exception as exc:
        global_logger.error(f"解析chintm服务数据时发生异常: {exc}")
        return None


def parse_chintm_event(line):
    try:
        line = line[1:].rstrip(";").strip()
        parts = _split_bracket_aware(line)
        if len(parts) < 4:
            return None

        event_name, event_type, expression, out_param = parts[0], parts[1], parts[2], parts[3]
        original_expression = expression
        if expression.startswith("[") and expression.endswith("]"):
            expression = expression[1:-1]

        point_identifier = ""
        if original_expression.startswith("[") and original_expression.endswith("]"):
            bracket_content = original_expression[1:-1]
            comma_index = bracket_content.find(",")
            point_identifier = (
                bracket_content[:comma_index].strip()
                if comma_index != -1
                else bracket_content.strip()
            )

        return {
            "identifier": event_name,
            "eventType": event_type,
            "expression": expression,
            "outputParams": out_param,
            "pointIdentifier": point_identifier,
        }
    except Exception as exc:
        global_logger.error(f"解析chintm事件数据时发生异常: {exc}")
        return None
