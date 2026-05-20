"""从测点列表中筛选可作为服务入参/出参候选的 key（按 readWrite）。"""


def keys_for_service_input_params(points):
    """入参：只写、读写（可作为写入目标）。"""
    return _keys_by_readwrite(points, frozenset({"w", "rw"}))


def keys_for_service_output_params(points):
    """出参：只读、读写（可读出/回读）。"""
    return _keys_by_readwrite(points, frozenset({"r", "rw"}))


def _keys_by_readwrite(points_list, allowed):
    out = []
    for p in points_list or []:
        if not isinstance(p, dict):
            continue
        rw = str(p.get("readWrite", "r")).lower()
        if rw not in allowed:
            continue
        k = str(p.get("key", "")).strip()
        if k:
            out.append(k)
    return out
