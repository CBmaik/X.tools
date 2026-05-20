"""服务入参测点 key 字段：解析、拼接、表格展示（与 MQTT/文件 \\n 分隔约定一致）。"""


def parse_service_input_keys(raw):
    """将存储字符串拆成测点 key 列表（顺序保留、去空）。

    支持换行分隔；兼容英文逗号分隔的单行（仅解析，保存仍用 join）。
    """
    def _tok(s):
        t = (s or '').strip().lstrip('\ufeff').strip()
        t = t.lstrip('，,、').strip()
        return t

    if raw is None:
        return []
    s = str(raw).strip().lstrip('\ufeff').strip()
    if not s:
        return []
    text = s.replace('\r\n', '\n').replace('\r', '\n')
    if '\n' in text:
        out_ln = []
        for p in text.split('\n'):
            x = _tok(p)
            if x:
                out_ln.append(x)
        return out_ln
    if ',' in text or '，' in text:
        parts = []
        for chunk in text.replace('，', ',').split(','):
            x = _tok(chunk)
            if x:
                parts.append(x)
        return parts
        parts = []
        for chunk in text.replace('，', ',').split(','):
            x = _tok(chunk)
            if x:
                parts.append(x)
        return parts
    x = _tok(text)
    return [x] if x else []


def join_service_input_keys(keys):
    """将测点 key 列表写回存储格式（\\n 连接）。"""
    if not keys:
        return ''
    cleaned = []
    seen = set()
    for k in keys:
        if k is None:
            continue
        t = str(k).strip()
        if not t or t in seen:
            continue
        seen.add(t)
        cleaned.append(t)
    return '\n'.join(cleaned)


def format_service_input_keys_for_table(raw):
    """表格非编辑态展示：中点分隔（紧凑）；与内部换行存储区分。"""
    keys = [str(k).strip() for k in parse_service_input_keys(raw) if str(k).strip()]
    if not keys:
        return ''
    return ' · '.join(keys)
