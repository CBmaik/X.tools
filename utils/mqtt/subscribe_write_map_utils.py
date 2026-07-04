"""订阅「写入映射」多行配置的归一化与兼容旧版平铺字段。"""


def normalize_subscribe_write_map_rows(config_data):
    """
    返回 list[dict]，每项含 src_tag, src_val, dst_tag, dst_val（字符串）。
    兼容旧版 subscribe_write_map_src_tag 等四个键合并为第一行。
    """
    if not isinstance(config_data, dict):
        config_data = {}
    rows = config_data.get('subscribe_write_map_rows')
    if isinstance(rows, list) and rows:
        out = []
        for r in rows:
            if not isinstance(r, dict):
                continue
            out.append({
                'src_tag': str(r.get('src_tag') or '').strip(),
                'src_val': str(r.get('src_val') or '').strip(),
                'dst_tag': str(r.get('dst_tag') or '').strip(),
                'dst_val': str(r.get('dst_val') or '').strip(),
            })
        if out:
            return out
    legacy = {
        'src_tag': str(config_data.get('subscribe_write_map_src_tag') or '').strip(),
        'src_val': str(config_data.get('subscribe_write_map_src_val') or '').strip(),
        'dst_tag': str(config_data.get('subscribe_write_map_dst_tag') or '').strip(),
        'dst_val': str(config_data.get('subscribe_write_map_dst_val') or '').strip(),
    }
    if any(legacy.values()):
        return [legacy]
    return [{'src_tag': '', 'src_val': '', 'dst_tag': '', 'dst_val': ''}]


def subscribe_config_from_dict(config_data=None):
    """从配置字典提取订阅相关字段，缺省键使用安全默认值。"""
    if not isinstance(config_data, dict):
        config_data = {}
    return {
        'subscribe_tip_enabled': config_data.get('subscribe_tip_enabled', False),
        'subscribe_tip_type': config_data.get('subscribe_tip_type', 'tooltip'),
        'subscribe_topic_config': config_data.get('subscribe_topic_config', []),
        'subscribe_write_map_rows': normalize_subscribe_write_map_rows(config_data),
    }
