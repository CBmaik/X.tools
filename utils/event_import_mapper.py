"""云端事件行 → 设备 DB 事件记录映射（模型导入 / EdgeSync 共用）。"""
from __future__ import annotations

from typing import Any, Dict, List, Optional


def _infer_event_type(identifier: str) -> str:
    ident_lower = (identifier or "").lower()
    if "alarm" in ident_lower:
        return "Alert"
    if "error" in ident_lower:
        return "Error"
    return "Info"


def _extract_expression(row: Dict[str, Any]) -> str:
    cond_raw = row.get("conditionValueList")
    if isinstance(cond_raw, list):
        return "\n".join(str(c).strip() for c in cond_raw if str(c).strip())
    raw_expr = (
        cond_raw
        or row.get("expression")
        or row.get("outputCondition")
        or row.get("condition")
        or row.get("triggerCondition")
        or row.get("rule")
        or ""
    )
    expression = str(raw_expr).strip() if raw_expr is not None else ""
    conditions = row.get("conditions")
    if not expression and isinstance(conditions, list) and conditions:
        first = conditions[0]
        if isinstance(first, dict):
            expression = str(first.get("expression") or "").strip()
    elif not expression and isinstance(conditions, dict):
        expression = str(conditions.get("expression") or "").strip()
    return expression


def _extract_out_id_list(row: Dict[str, Any]) -> List[Any]:
    out_id_list = row.get("outputPointIdentifierList")
    if isinstance(out_id_list, list):
        return out_id_list
    candidate = (
        row.get("outputParams")
        or row.get("outParams")
        or row.get("outputParam")
    )
    if isinstance(candidate, list):
        return candidate
    if isinstance(candidate, str) and candidate.strip():
        return [
            v.strip()
            for v in candidate.replace(",", "\n").split("\n")
            if v.strip()
        ]
    return []


def cloud_row_to_event(row: Dict[str, Any], ts_ms: int) -> Optional[Dict[str, Any]]:
    """将云端事件行映射为设备 DB 事件记录字段（键名对齐表格渲染器与 DB 写入）。"""
    if not isinstance(row, dict):
        return None
    raw_id = (
        row.get("modelEventIdentifier")
        or row.get("eventIdentifier")
        or row.get("identifier")
        or row.get("code")
        or row.get("key")
    )
    identifier = str(raw_id).strip() if raw_id is not None else ""
    if not identifier:
        return None
    raw_name = (
        row.get("modelEventName")
        or row.get("eventName")
        or row.get("name")
        or row.get("_name")
    )
    _name = str(raw_name).strip() if raw_name is not None else ""

    event_type = (
        str(row.get("eventType") or row.get("type") or "").strip()
        or _infer_event_type(identifier)
    )

    expression = _extract_expression(row)
    out_id_list = _extract_out_id_list(row)
    out_params: List[Dict[str, Any]] = []
    for pid in out_id_list:
        if isinstance(pid, dict):
            pid_str = str(
                pid.get("pointKey")
                or pid.get("pointIdentifier")
                or pid.get("key")
                or ""
            ).strip()
        else:
            pid_str = str(pid).strip() if pid is not None else ""
        if not pid_str:
            continue
        out_params.append({"key": pid_str, "val": pid_str, "ts": ts_ms})
    if not out_params:
        point_key = str(
            row.get("pointIdentifier") or row.get("pointKey") or ""
        ).strip()
        if point_key:
            out_params = [{"key": point_key, "val": point_key, "ts": ts_ms}]
        else:
            out_params = [{"key": "", "val": "", "ts": ts_ms}]

    return {
        "_name": _name or identifier,
        "type": event_type,
        "eventType": event_type,
        "code": identifier,
        "identifier": identifier,
        "ts": ts_ms,
        "expression": expression,
        "outParams": out_params,
    }


def event_record_is_incomplete(event: Dict[str, Any]) -> bool:
    """判断已有事件是否缺少类型/条件/输出测点等关键字段。"""
    if not isinstance(event, dict):
        return True
    if not str(event.get("type") or event.get("eventType") or "").strip():
        return True
    if not str(event.get("expression") or "").strip():
        return True
    out_params = event.get("outParams") or []
    if not isinstance(out_params, list) or not out_params:
        return True
    first = out_params[0] if out_params else {}
    if not isinstance(first, dict):
        return True
    return not str(first.get("key") or "").strip()
