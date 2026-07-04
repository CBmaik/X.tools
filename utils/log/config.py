"""
日志容器配置常量

集中管理所有日志容器相关的配置参数，避免魔法数字散落在代码各处。
便于统一调整和维护。

创建日期：2026-04-16
用途：LOG日志容器全面审查与修复
"""


class LogConfig:
    """日志容器配置常量类"""

    # ==================== 日志数量限制 ====================
    # 显示层 MAX_LOGS 仅用于 update_log_display 切片；数据层以 MAX_LOGS_PER_TAB 为准，
    # 故实际单页可展示条数不超过 min(MAX_LOGS, MAX_LOGS_PER_TAB)（当前均为 1000）。
    MAX_LOGS = 600
    MAX_LOGS_PER_TAB = 600
    MAX_TOTAL_LOGS = 3000

    # ==================== 缓存配置 ====================
    CACHE_MAX_SIZE = 384
    CACHE_HASH_LENGTH = 12  # MD5 hash取前N位作为缓存key的一部分
    # TabLogsManager 单条 message 最大存储字符数（防大 JSON 占满内存）
    LOG_STORE_MAX_MESSAGE_CHARS = 8192
    # PlainText 日志展示截断（_logs 仍保留全文；复制/tooltip 读原文）
    LOG_PLAIN_DISPLAY_MAX_CHARS = 2048
    LOG_HIGHLIGHT_COALESCE_MS = 120
    LOG_HIGHLIGHT_BURST_COALESCE_MS = 300
    LOG_HIGHLIGHT_FULL_MAX_CHARS = 300000
    LOG_SCROLL_USER_IDLE_MS = 1500
    LOG_TOOLTIP_HOVER_MS = 300
    LOG_TOOLTIP_MAX_WIDTH_PX = 480
    LOG_TOOLTIP_MAX_HEIGHT_PX = 360
    # 高并发 MQTT 爆发背压（2026-06-16 调优：略增合帧、降低单 tick 主线程工作量）
    LOG_BURST_INGEST_DELTA_THRESHOLD = 20
    LOG_BURST_TTL_SEC = 2.5
    LOG_BURST_COALESCE_MS = 700
    LOG_BURST_APPEND_MAX_PER_TICK = 5

    # Tab 日志区始终使用 VirtualLogList（Plain 固定行高）
    ALWAYS_VIRTUAL_TAB_LOG = True
    # True：TabLogsManager 写入后 emit + 低频 watchdog；False：仅 EWMA 定时轮询
    LOG_REFRESH_SIGNAL_ENABLED = True
    # 信号模式下定时器仅作兜底（可见性/版本遗漏等），宜 ≥2s
    LOG_WATCHDOG_INTERVAL_MS = 3000
    # 日志变更信号合帧（毫秒）：>0 时 trailing debounce，burst 下合并为更少次 update_log_display；0=每条立即刷新
    LOG_REFRESH_COALESCE_MS = 240
    # VirtualLogList：append/set_items 后可见区刷新合帧（毫秒），避免每条 MQTT 日志同步创建 QLabel
    VLOG_VISIBLE_REFRESH_COALESCE_MS = 32
    # 单次 update_log_display 最多 append 到虚拟列表的条数，余量下一事件循环 drain（逻辑闭环）
    LOG_UI_MAX_APPEND_PER_TICK = 28
    # 纯增量贴底用 light 滚底时，每 N 次追加后做一次完整 scroll_to_bottom；0=从不
    VLOG_LIGHT_BOTTOM_FULL_EVERY_N = 12
    # 全量 set_items 后贴底：超过此条数优先 light 滚底
    VLOG_FULL_SYNC_LIGHT_BOTTOM_THRESHOLD = 120

    # ==================== 更新频率配置 ====================
    UPDATE_INTERVAL_DEFAULT = 1000  # 默认更新间隔（毫秒）
    UPDATE_INTERVAL_MIN = 100  # 最小更新间隔（毫秒）
    UPDATE_INTERVAL_MAX = 3000  # 最大更新间隔（毫秒）

    # 高频日志阈值和对应间隔
    LOG_RATE_HIGH_THRESHOLD = 20  # 高频日志阈值（条/秒）
    LOG_RATE_HIGH_INTERVAL = 300  # 高频时更新间隔（毫秒）
    LOG_RATE_MEDIUM_THRESHOLD = 10  # 中频日志阈值（条/秒）
    LOG_RATE_MEDIUM_INTERVAL = 500  # 中频时更新间隔（毫秒）
    LOG_RATE_LOW_THRESHOLD = 1  # 低频日志阈值（条/秒）
    LOG_RATE_LOW_INTERVAL = 800  # 低频时更新间隔（毫秒）
    LOG_RATE_DEFAULT_INTERVAL = 1000  # 默认/低频时更新间隔（毫秒）
    
    # ✅ 任务2.2新增：极端高频日志保护（防止UI完全冻结）
    LOG_RATE_EXTREME_THRESHOLD = 50   # 极高频阈值（条/秒），超过此值视为极端情况
    LOG_RATE_EXTREME_INTERVAL = 850   # 极高频时更新间隔（毫秒），更保守的更新频率

    # 频率调整平滑因子（0-1，越大越平滑）
    FREQUENCY_SMOOTH_FACTOR_OLD = 0.7  # 旧值权重
    FREQUENCY_SMOOTH_FACTOR_NEW = 0.3  # 新值权重
    FREQUENCY_ADJUSTMENT_THRESHOLD = 50  # 触发频率调整的最小变化量（毫秒）

    # ==================== 滚动条配置 ====================
    AUTO_SCROLL_DELAY = 10000  # 自动滚动延迟（毫秒），用户停止滚动后多久自动回到底部
    SCROLLBAR_HIDE_DELAY = 1000  # 滚动条自动隐藏延迟（毫秒），鼠标离开后多久隐藏
    # 与 UnifiedScrollManager / LogEventManager「贴底」判定一致，避免 value 比 maximum 小 1～2px 误判为用户上滑
    SCROLL_BOTTOM_SLACK_PX = 5

    # ==================== JSON 编辑器配置（HTTP 报文编辑等，非 Tab 日志区）====================
    SEARCH_DEBOUNCE_MS = 350  # 搜索防抖延迟（毫秒）
    HIGHLIGHT_DEBOUNCE_MS = 300
    HIGHLIGHT_INCREMENTAL_DEBOUNCE_MS = 48
    LARGE_TEXT_THRESHOLD = 100000
    MEDIUM_TEXT_THRESHOLD = 10000
    VALIDATION_DEBOUNCE_MS = 300

    # ✅ 阶段1优化：分片渲染配置
    HIGHLIGHT_TIME_SLICE_MS = 6  # 分片渲染每帧时间预算（毫秒），8ms=半帧（60FPS下16ms/帧）
    HIGHLIGHT_LARGE_DOC_THRESHOLD = 5000  # 超大规模文档阈值（块数），超过此值启用分片渲染
    # 块数超过此值即走分片可见高亮路径，避免 _compute_dirty_blocks_fast 对数千块全文档 O(n) 扫描
    # （可与 HIGHLIGHT_LARGE_DOC_THRESHOLD 解耦：默认 2200 覆盖 2k～5k 区间 CPU 峰值）
    HIGHLIGHT_TIME_SLICE_ENTRY_BLOCK_THRESHOLD = 2200

    # ==================== 错误处理配置 ====================
    ERROR_MAX_RETRIES = 3  # 最大自动重试次数
    ERROR_RETRY_BASE_DELAY = 1000  # 重试基础延迟（毫秒）
    ERROR_RETRY_BACKOFF_MULTIPLIER = 2  # 指数退避乘数

    # ==================== 性能基线（文档/验收参考，代码内未引用） ====================
    # 保留在注释中供性能验收对照，避免未使用类常量触发静态分析误报。

    # ==================== 日志类型定义 ====================
    LOG_TYPE_ALL = "全部日志"

    # ==================== 颜色主题 ====================
    COLOR_PUBLISH = "#4CAF50"  # 发布消息颜色（绿色）
    COLOR_SUBSCRIBE = "#32afbb"  # 订阅消息颜色（青色）
    COLOR_TEXT = "#c7c7c7"  # 文本颜色（深色默认；运行时请用 color_text()）

    @staticmethod
    def color_text() -> str:
        """日志正文主色（浅色模式用深灰以保证白底可读性）。"""
        from utils.theme_palette import is_app_dark, text_primary

        return "#c7c7c7" if is_app_dark() else text_primary()

    @staticmethod
    def log_timestamp_color() -> str:
        from utils.theme_palette import is_app_dark

        return "#8a8a8a" if is_app_dark() else "#595959"

    @staticmethod
    def log_publish_color() -> str:
        from utils.theme_palette import is_app_dark

        return LogConfig.COLOR_PUBLISH if is_app_dark() else "#2E7D32"

    @staticmethod
    def log_subscribe_color() -> str:
        from utils.theme_palette import is_app_dark

        return LogConfig.COLOR_SUBSCRIBE if is_app_dark() else "#00695C"

    @staticmethod
    def log_type_color(log_type: str) -> str:
        return (
            LogConfig.log_publish_color()
            if log_type == "publish"
            else LogConfig.log_subscribe_color()
        )

    @staticmethod
    def log_json_syntax_colors() -> dict[str, str]:
        """VirtualLogList / JSON 行内联语法高亮色（随主题切换）。"""
        from utils.theme_palette import is_app_dark

        if is_app_dark():
            return {
                "punct": "#FFFFFF",
                "key": "#6495ED",
                "string": "#90EE90",
                "number": "#FFA500",
                "bool": "#EE82EE",
                "null": "#D3D3D3",
                "empty": "#D3D3D3",
                "meta": "#8a8a8a",
            }
        return {
            "punct": "#262626",
            "key": "#0451A5",
            "string": "#0A7C42",
            "number": "#B45309",
            "bool": "#8128A8",
            "null": "#6B7280",
            "empty": "#9CA3AF",
            "meta": "#737373",
        }

    @staticmethod
    def log_line_border_color() -> str:
        from utils.design_tokens import color
        from utils.theme_palette import is_app_dark

        if is_app_dark():
            return "#2c3034"
        return color("border-subtle", dark=False)

    @staticmethod
    def log_line_hover_bg() -> str:
        from utils.theme_palette import is_app_dark
        return "#282b2f" if is_app_dark() else "#f5f5f5"

    @staticmethod
    def log_line_focus_bg() -> str:
        """日志行选中/焦点背景（须不透明，避免 Qt 默认深色 selection 透出）。"""
        from utils.theme_palette import is_app_dark
        return "#353a3f" if is_app_dark() else "#e8f3ec"

    @staticmethod
    def log_selection_bg() -> str:
        """文本拖选背景色（黄色亮色模式，提高可见性）。"""
        return "rgba(255, 213, 79, 0.30)"

    @staticmethod
    def log_selection_fg() -> str:
        """文本拖选前景色（适配亮色背景）。"""
        return "#000000"

    # 虚拟日志行：统一紧凑行距（测高探针与 LogLineWidget 须一致）
    LOG_LINE_FONT_PX = 12
    LOG_LINE_HEIGHT_PX = 16
    LOG_LINE_LAYOUT_MARGIN_LEFT = 6
    LOG_LINE_LAYOUT_MARGIN_TOP = 1
    LOG_LINE_LAYOUT_MARGIN_RIGHT = 6
    LOG_LINE_LAYOUT_MARGIN_BOTTOM = 1
    LOG_LINE_LABEL_PADDING_V = 1
    LOG_LINE_BORDER_PX = 1
    LOG_LINE_MEASURE_WIDTH_MARGIN = 16
    LOG_LINE_MIN_ROW_HEIGHT_PX = 24
    LOG_LINE_JSON_PRE_INDENT_PX = 10

    @staticmethod
    def log_line_chrome_px() -> int:
        """LogLineWidget 布局上下边距 + 标签 padding + 底部分隔线。"""
        return (
            LogConfig.LOG_LINE_LAYOUT_MARGIN_TOP
            + LogConfig.LOG_LINE_LAYOUT_MARGIN_BOTTOM
            + 2 * LogConfig.LOG_LINE_LABEL_PADDING_V
            + LogConfig.LOG_LINE_BORDER_PX
        )

    @staticmethod
    def log_line_height_css() -> str:
        return f"{LogConfig.LOG_LINE_HEIGHT_PX}px"

    @staticmethod
    def log_content_label_stylesheet(color_text: str | None = None) -> str:
        c = color_text or LogConfig.color_text()
        pv = LogConfig.LOG_LINE_LABEL_PADDING_V
        return (
            "QLabel { background-color: transparent; "
            f"color: {c}; "
            "font-family: 'Consolas', 'Monaco', monospace; "
            f"font-size: {LogConfig.LOG_LINE_FONT_PX}px; "
            f"line-height: {LogConfig.log_line_height_css()}; "
            f"padding: {pv}px 0; " + "}"
        )


# 便捷访问别名
config = LogConfig()
