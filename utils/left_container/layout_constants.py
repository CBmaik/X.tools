"""左侧栏（设备列表 / 自定义 MQTT 报文 / 发布控制）统一间距。"""

# 与 publish_control container 的 margin: 0 8px 8px 8px 对齐
LEFT_MARGIN_H = 8
LEFT_MARGIN_BOTTOM = 8

# 搜索栏与下方内容区之间的固定间隙
LEFT_GAP_BELOW_SEARCH = 10

# 卡片 / 发布控制内容区水平内边距
LEFT_CONTENT_PAD_H = 15

# 测点/事件/服务列表表格与侧栏内容区水平对齐
PAGE_TABLE_PAD_H = 12

# 表单区块内控件纵向间距
LEFT_SECTION_SPACING = 8

# 报文内容（JSON 编辑区）相对主题行的额外收窄（左右各少 5px）
LEFT_JSON_PAD_H = 10

# —— 各 Tab 左侧顶栏（与 MQTT X.tools 芯片行 / 右侧页签胶囊对齐）——
# 收起侧栏后展开钮约在 x=8、宽 24，顶栏左内边距 34 为其让位
# 上间距 4：与右侧 top_container.setContentsMargins(4, 4, 4, 4) 活动页签胶囊一致
LEFT_TOP_BAR_HEIGHT = 38
LEFT_TOP_BAR_MARGIN_LEFT = 34
LEFT_TOP_BAR_MARGIN_TOP = 4
LEFT_TOP_BAR_MARGIN_RIGHT = 4
LEFT_TOP_BAR_MARGIN_BOTTOM = 0
# 顶栏下方与内容区间隙（MQTT settings 行下 spacer）
LEFT_TOP_BAR_GAP_BELOW = 5
# 顶栏以下内容区默认水平边距（ALM/BI 卡片区）
LEFT_BODY_MARGIN_H = 18
LEFT_BODY_MARGIN_BOTTOM = 18


def left_top_bar_margins() -> tuple[int, int, int, int]:
    """MQTT / ALM / BI / Perf 左侧顶栏 contentsMargins。"""
    return (
        LEFT_TOP_BAR_MARGIN_LEFT,
        LEFT_TOP_BAR_MARGIN_TOP,
        LEFT_TOP_BAR_MARGIN_RIGHT,
        LEFT_TOP_BAR_MARGIN_BOTTOM,
    )
