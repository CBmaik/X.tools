"""事件「是否发布」开关：开启时同步测点配置值；关闭/开启状态落库并门禁 opt=2。"""
from __future__ import annotations

from typing import Any, Optional, Tuple

from utils.logger import global_logger
from utils.mqtt.event_condition_parser import parse_expression


def _notify(table, message: str, *, status: str = "error") -> None:
    tip = getattr(table, "tooltip", None) if table is not None else None
    if tip is not None and hasattr(tip, "show_tooltip"):
        try:
            tip.show_tooltip(message, status=status)
            return
        except Exception:
            pass
    try:
        from utils.app_tooltip import notify_error, notify_success

        if status == "success":
            notify_success(message)
        else:
            notify_error(message)
    except Exception:
        global_logger.warning(f"事件发布开关提示失败: {message}")


def _resolve_page(event_table) -> Any:
    return getattr(event_table, "parent", None) if event_table is not None else None


def _resolve_points_table(event_table) -> Any:
    page = _resolve_page(event_table)
    if page is None:
        return None
    ctx = getattr(page, "_points_list_ctx", None)
    if not isinstance(ctx, dict):
        return None
    cache = ctx.get("tab_table_cache")
    if not isinstance(cache, dict):
        return None
    return cache.get(0)


def _find_point_in_table(points_table, point_key: str) -> Optional[dict]:
    key = str(point_key or "").strip()
    if not key or points_table is None:
        return None
    try:
        from utils.pages.points_page_creator import PointsPageCreator

        row = PointsPageCreator._find_display_row_by_point_key(points_table, key)
        if row >= 0:
            getter = getattr(points_table, "get_point_for_display_row", None)
            if callable(getter):
                point = getter(row)
                if isinstance(point, dict):
                    return point
    except Exception:
        pass
    data = getattr(points_table, "points_data", None) or []
    for point in data:
        if not isinstance(point, dict):
            continue
        pk = str(point.get("key", "") or point.get("identifier", "") or "").strip()
        if pk == key:
            return point
    return None


def _find_point_in_db(event_table, point_key: str) -> Optional[dict]:
    key = str(point_key or "").strip()
    if not key or event_table is None:
        return None
    tab_title = getattr(event_table, "tab_title", None)
    file_name = getattr(event_table, "file_name", None)
    if not tab_title or not file_name:
        return None
    try:
        from utils.tab_device_service import TabDeviceService

        data = TabDeviceService.read_device(tab_title, file_name, table_name="points")
        for point in data.get("points") or []:
            if not isinstance(point, dict):
                continue
            pk = str(point.get("key", "") or point.get("identifier", "") or "").strip()
            if pk == key:
                return point
    except Exception as e:
        global_logger.debug(f"按 key 读测点失败: {e}")
    return None


def find_device_point(event_table, point_key: str) -> Optional[dict]:
    """当前设备下按 key 查找测点（优先已打开测点表，否则读库）。"""
    pt = _find_point_in_table(_resolve_points_table(event_table), point_key)
    if pt is not None:
        return pt
    return _find_point_in_db(event_table, point_key)


def _event_file_path(event_table) -> str:
    if event_table is None:
        return ""
    tab = getattr(event_table, "tab_title", "") or ""
    name = getattr(event_table, "file_name", "") or ""
    base = getattr(event_table, "messagebody_dir", "") or ""
    if base and tab and name:
        return f"{base}/{tab}/{name}"
    fp = getattr(event_table, "file_path", None)
    return str(fp or "")


def _persist_row(event_table, row_data: dict) -> bool:
    """同步落库单行（避免同文件 queue_single_save 互相覆盖导致测点 val 未写入）。

    注意：不要调用 notify_device_source_changed —— 它会
    on_device_file_data_changed → 销毁事件/服务子 Tab 表格，
    在「是否发布」开关回调里触发会导致当前事件表白屏。
    """
    fp = _event_file_path(event_table)
    if not fp or not isinstance(row_data, dict):
        return False
    try:
        from utils.file_handler import global_file_handler

        ok = bool(global_file_handler.update_single_point(fp, row_data))
        if not ok:
            return False
        # 仅失效发布读缓存，不重建右侧详情 UI
        try:
            from utils.mqtt_processing.file_reader import FileReader

            tab = getattr(event_table, "tab_title", None)
            FileReader.invalidate_cache(fp, tab_title=tab)
        except Exception:
            pass
        try:
            from utils.mqtt_engine.device_file_index import DeviceFileIndex

            tab = getattr(event_table, "tab_title", None)
            if tab:
                DeviceFileIndex.invalidate_tab(tab, fp)
        except Exception:
            pass
        return True
    except Exception as e:
        global_logger.debug(f"事件/测点单行同步保存失败: {e}")
        return False


def _refresh_point_val_ui(points_table, point_key: str, new_val: str) -> None:
    if points_table is None:
        return
    key = str(point_key or "").strip()
    data = getattr(points_table, "points_data", None)
    if not isinstance(data, list):
        return
    changed = False
    for point in data:
        if not isinstance(point, dict):
            continue
        if str(point.get("key", "") or "").strip() != key:
            continue
        point["val"] = new_val
        changed = True
    if not changed:
        return
    original = getattr(points_table, "original_data", None)
    if isinstance(original, list):
        for point in original:
            if isinstance(point, dict) and str(point.get("key", "") or "").strip() == key:
                point["val"] = new_val
    model = getattr(points_table, "points_model", None)
    if model is not None and hasattr(model, "notify_data_changed"):
        try:
            model.notify_data_changed()
            return
        except Exception:
            pass
    if hasattr(points_table, "viewport") and callable(getattr(points_table, "viewport", None)):
        try:
            points_table.viewport().update()
        except Exception:
            pass


def apply_expression_point_val(event_table, event_row: dict) -> Tuple[bool, str]:
    """开启发布：把 expression LHS 测点配置值设为 ${fixed}:RHS。

    Returns:
        (ok, error_message) — ok=False 时应回退开关。
    """
    if not isinstance(event_row, dict):
        return False, "事件数据无效"
    expression = str(event_row.get("expression", "") or "").strip()
    parsed = parse_expression(expression)
    if not parsed:
        return False, "输出条件无法解析，请检查表达式"
    lhs, _op, rhs = parsed
    if not lhs:
        return False, "输出条件缺少测点标识符"
    if rhs is None or str(rhs).strip() == "":
        return False, "输出条件缺少右侧取值"

    point = find_device_point(event_table, lhs)
    if point is None:
        return False, f"测点列表中不存在测点：{lhs}"

    new_val = f"${{fixed}}:{str(rhs).strip()}"
    point["val"] = new_val
    points_table = _resolve_points_table(event_table)
    _refresh_point_val_ui(points_table, lhs, new_val)

    if not _persist_row(event_table, point):
        global_logger.warning(f"测点配置值落库失败: key={lhs}")
    return True, ""


def persist_event_started(event_table, event_row: dict, started: bool) -> bool:
    """写入事件 started 并落库，失效事件索引缓存。"""
    if not isinstance(event_row, dict):
        return False
    event_row["started"] = bool(started)
    # 同步 original_data 备份（若为独立副本）
    try:
        code = str(event_row.get("code", "") or "")
        original = getattr(event_table, "original_data", None)
        if isinstance(original, list) and code:
            for item in original:
                if isinstance(item, dict) and str(item.get("code", "") or "") == code:
                    item["started"] = bool(started)
                    break
    except Exception:
        pass
    ok = _persist_row(event_table, event_row)
    fp = _event_file_path(event_table)
    if fp:
        try:
            from utils.mqtt.event_report_manager import global_event_report_manager

            global_event_report_manager.invalidate(fp)
        except Exception:
            pass
    return ok


def handle_event_publish_toggled(event_table, event_row: dict, is_on: bool) -> bool:
    """开关回调入口。返回最终是否应为开启状态。"""
    if is_on:
        ok, err = apply_expression_point_val(event_table, event_row)
        if not ok:
            _notify(event_table, err or "开启失败", status="error")
            if isinstance(event_row, dict):
                event_row["started"] = False
            return False
        persist_event_started(event_table, event_row, True)
        return True

    persist_event_started(event_table, event_row, False)
    return False
