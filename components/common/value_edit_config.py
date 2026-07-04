"""ValueEditWidget 类型常量、映射与文案（逻辑与存储格式单一来源）。"""

STANDARD_VALUE_TYPES = ("固定", "增量", "增量倍率", "随机区间", "时间戳")
TYPES_WITH_INPUT = frozenset({"固定", "增量倍率", "随机区间", "CPUtop10"})
TYPES_RANGE_INPUT = frozenset({"随机区间", "CPUtop10"})

BASE_TYPE_MAPPING = {
    "固定": "${fixed}",
    "增量": "${increment}",
    "增量倍率": "${incrementalmultiplier}",
    "随机区间": "${randominterval}",
    "时间戳": "${Timestamp}",
}

STRING_LIKE_DATA_TYPES = frozenset(
    {"STRING", "ENUM", "JSON", "TEXT", "BOOL", "BOOLEAN", "DATE", "DATETIME"}
)

TOOLTIP_BY_VALUE_TYPE = {
    "固定": (
        "固定\n"
        "• 每次发布使用右侧输入的恒定数值\n"
        "• 存储格式：${fixed}:数值"
    ),
    "增量": (
        "增量\n"
        "• 每次发布在上次值基础上按「发布控制」步长递增\n"
        "• 存储格式：${increment}（无需参数）"
    ),
    "增量倍率": (
        "增量倍率\n"
        "• 每次发布为当前递增值 × 右侧倍率\n"
        "• 存储格式：${incrementalmultiplier}*倍率"
    ),
    "随机区间": (
        "随机区间\n"
        "• 每次发布在右侧 min-max 范围内随机取值\n"
        "• 存储格式：${randominterval}(最小-最大)"
    ),
    "时间戳": (
        "时间戳\n"
        "• 每次发布替换为当前时间戳\n"
        "• 存储格式：${Timestamp}（无需参数）"
    ),
    "CPUtop10": (
        "CPUtop10\n"
        "• CPUProcessTop10 测点专用，在区间内生成固定 key 列表 JSON\n"
        "• 存储格式：${cputop10}(最小-最大)"
    ),
}

PLACEHOLDER_BY_VALUE_TYPE = {
    "固定": "数值",
    "增量倍率": "倍率",
    "随机区间": "最小-最大",
    "CPUtop10": "最小-最大",
}

BATCH_TOOLBAR_DUAL_MIN_WIDTH_PX = 200
BATCH_TOOLBAR_SOLO_SPACING_PX = 4
BATCH_TOOLBAR_DUAL_SPACING_PX = 8
BATCH_TOOLBAR_HINT_CHROME_PX = 20


def build_type_mappings(point_key: str = "") -> tuple[dict[str, str], dict[str, str]]:
    """返回 (display→token, token→display)。"""
    forward = dict(BASE_TYPE_MAPPING)
    reverse = {v: k for k, v in forward.items()}
    if point_key == "CPUProcessTop10":  # 与 value_edit_widget.CPU_PROCESS_TOP10_POINT_KEY 一致
        forward["CPUtop10"] = "${cputop10}"
        reverse["${cputop10}"] = "CPUtop10"
    return forward, reverse


def value_type_needs_input(value_type: str) -> bool:
    return (value_type or "").strip() in TYPES_WITH_INPUT
