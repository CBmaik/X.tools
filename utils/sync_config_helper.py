"""
上报策略工具函数

用于检测和补全测点的上报策略（sync字段）
"""

from utils.logger import global_logger

# 默认上报策略：周期(loop)策略 + 参数60000ms（用于只读/缺省或旧数据回退）
DEFAULT_SYNC_CONFIG = [{"strategy": "loop", "param": 60000}]

_DEFAULT_PERIOD_MS = 60000


def normalize_read_write(point):
    """
    返回测点的 readWrite 规范化值：'r' | 'w' | 'rw'。
    缺省或空字符串按只读 'r'（与测点详情弹窗一致）。
    """
    if not isinstance(point, dict):
        return 'r'
    rw = str(point.get('readWrite', 'r')).strip().lower()
    return rw if rw in ('r', 'w', 'rw') else 'r'


def default_sync_for_read_write(rw):
    """
    按读写权限返回默认 sync 列表（每项为独立 dict，可安全赋给测点）。

    - r：仅周期 60000ms
    - rw：周期 + 变位，均为 60000ms
    - w：不应调用本函数补全；若误传则返回空列表
    """
    if rw == 'rw':
        return [
            {'strategy': 'loop', 'param': _DEFAULT_PERIOD_MS},
            {'strategy': 'change', 'param': _DEFAULT_PERIOD_MS},
        ]
    if rw == 'w':
        return []
    return [{'strategy': 'loop', 'param': _DEFAULT_PERIOD_MS}]


def get_first_loop_period_ms(point):
    """
    返回测点 sync 中首个 loop 策略的周期（毫秒）。

    与 mqtt_publish_manager._collect_point_periods 的分组规则一致（命中第一个 loop 即停止），
    用于周期子集发布时判断系统测点是否属于当前周期组。

    只写且 sync 为空时不使用隐式默认周期，返回 None。
    """
    if not isinstance(point, dict):
        return None
    sync_configs = point.get('sync')
    if not sync_configs:
        if normalize_read_write(point) == 'w':
            return None
        sync_configs = DEFAULT_SYNC_CONFIG
    if not isinstance(sync_configs, list):
        return None
    for sync_item in sync_configs:
        if isinstance(sync_item, dict) and sync_item.get('strategy') == 'loop':
            param = sync_item.get('param', 60000)
            try:
                period_ms = int(param)
            except (ValueError, TypeError):
                period_ms = 60000
            return period_ms if period_ms > 0 else None
    return None


def ensure_sync_config(points_data):
    """
    对缺少上报策略（sync 为 None 或空列表）的测点按 readWrite 补全默认 sync。

    - 只写 (w)：不写入 sync，不计入 changed_count
    - 只读 (r)：周期 loop 60000ms
    - 读写 (rw)：周期 loop + 变位 change，均为 60000ms
    - 缺省 readWrite：视为只读 r

    Args:
        points_data: 测点数据列表

    Returns:
        tuple: (updated_points, has_changes, changed_count)
            - updated_points: 更新后的测点数据
            - has_changes: 是否有变更
            - changed_count: 实际写入了默认策略的测点数量
    """
    if not points_data or not isinstance(points_data, list):
        return points_data or [], False, 0

    has_changes = False
    changed_count = 0
    updated_points = []

    for point in points_data:
        if not isinstance(point, dict):
            updated_points.append(point)
            continue

        sync = point.get('sync')
        needs_sync = (
            sync is None or
            (isinstance(sync, list) and len(sync) == 0)
        )

        if not needs_sync:
            updated_points.append(point)
            continue

        rw = normalize_read_write(point)
        if rw == 'w':
            updated_points.append(point)
            continue

        new_point = point.copy()
        new_point['sync'] = default_sync_for_read_write(rw)
        updated_points.append(new_point)
        has_changes = True
        changed_count += 1

        global_logger.debug(
            f"已为测点 '{point.get('key', 'unknown')}' 添加默认上报策略 (readWrite={rw})"
        )

    return updated_points, has_changes, changed_count
