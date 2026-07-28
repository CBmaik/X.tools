from PyQt6.QtWidgets import QLineEdit, QHBoxLayout, QLabel, QPushButton, QVBoxLayout
from PyQt6.QtCore import Qt, QDateTime, QTime, QTimer
from components.point_history_table import PointHistoryTable
from components.custom_button import IconButton
from components.custom_datetime_picker import CustomDateTimePicker
from utils.left_container.layout_constants import PAGE_TABLE_PAD_H
from utils.pages.common import PageCreatorCommon
from components.common.inline_search_field import setup_inline_search_field
from utils.theme_styles import apply_themed_style
from utils.logger import global_logger


class HistoryPageCreator:
    """历史数据页面创建器"""

    @staticmethod
    def build_history_content(container, file_name, points_data, point_key, point_name,
                               tooltip=None, on_back=None, tab_title=None, data_type="point"):
        """把历史视图（标题行 + 过滤器 + 历史表格）构建进指定容器的 layout。

        参数:
            container: 宿主控件，需具备可用的 `.layout`（QVBoxLayout）。
            file_name: 文件名（用于表格读取历史数据）。
            points_data: 测点数据列表。
            point_key: 当前测点 key。
            point_name: 当前测点名称（标题展示）。
            tooltip: 可选的 Tooltip 管理器。
            on_back: 返回按钮回调；为 None 时回退到 PointsPageCreator.show_points_list。
            tab_title: 表格 tab_title；为 None 时取 container.tab_title。
            data_type: 发布分区 'point'|'event'|'service'；事件/服务历史不得默认 point。

        返回:
            dict，包含 "history_table" 等控件引用，便于后续扩展。
        """
        layout = getattr(container, "layout", None)
        # QWidget.layout 是方法，需调用取真实例；代码库约定把 layout 也存为同名属性。
        if callable(layout) and not hasattr(layout, "addLayout"):
            layout = layout()
        if layout is None:
            layout = QVBoxLayout(container)
            layout.setContentsMargins(0, 0, 0, 0)
            layout.setSpacing(0)
            container.setLayout(layout)
            container.layout = layout

        # 标题区域布局（水平）
        title_layout = QHBoxLayout()
        title_layout.setContentsMargins(PAGE_TABLE_PAD_H, 4, PAGE_TABLE_PAD_H, 0)
        title_layout.setSpacing(8)

        # 关闭按钮（主题感知图标）
        from utils.theme_palette import is_app_dark
        close_icon = "creatives/close_icon.svg" if is_app_dark() else "creatives/close_icon_dark.svg"
        back_btn = IconButton(container, close_icon, "points_list", "back_button")
        back_btn.set_min_size(24, 24)
        back_btn.set_icon_size(16, 16)
        back_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        title_layout.addWidget(back_btn)

        def _default_back():
            from utils.pages.points_page_creator import PointsPageCreator
            PointsPageCreator.show_points_list(container, file_name, points_data, tooltip=tooltip)

        back_btn.clicked.connect(on_back if on_back is not None else _default_back)

        history_title = QLabel(f"{point_name}", container)
        history_title.setObjectName("HistoryPageTitle")
        apply_themed_style(history_title, "body_label")
        history_title.setAlignment(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter)
        title_layout.addWidget(history_title)

        title_layout.addStretch(1)

        # 开始日期/时间选择器
        start_datetime_picker = CustomDateTimePicker(container)
        current_datetime = QDateTime.currentDateTime()
        current_datetime.setTime(QTime(current_datetime.time().hour(), 0))
        start_datetime_picker.setDateTime(current_datetime)
        start_datetime_picker.setFixedHeight(25)
        start_datetime_picker.setMinimumWidth(160)
        title_layout.addWidget(start_datetime_picker)

        to_label = QLabel("至", container)
        to_label.setObjectName("HistoryFilterLabel")
        apply_themed_style(to_label, "caption_label")
        to_label.setAlignment(Qt.AlignmentFlag.AlignVCenter)
        title_layout.addWidget(to_label)

        # 结束日期/时间选择器
        end_datetime_picker = CustomDateTimePicker(container)
        end_datetime_picker.setDateTime(current_datetime)
        end_datetime_picker.setFixedHeight(25)
        end_datetime_picker.setMinimumWidth(160)
        title_layout.addWidget(end_datetime_picker)

        value_label = QLabel("数值:", container)
        value_label.setObjectName("HistoryFilterLabel")
        apply_themed_style(value_label, "caption_label")
        value_label.setAlignment(Qt.AlignmentFlag.AlignVCenter)
        title_layout.addWidget(value_label)

        search_input = QLineEdit(container)
        setup_inline_search_field(
            search_input,
            placeholder="搜索历史记录...",
            height=25,
            min_width=150,
        )
        title_layout.addWidget(search_input)

        reset_btn = QPushButton("重置", container)
        reset_btn.setFixedHeight(25)
        apply_themed_style(reset_btn, "compact_button")

        resolved_tab_title = tab_title if tab_title is not None else getattr(container, "tab_title", None)

        history_table = PointHistoryTable(
            container,
            tab_title=resolved_tab_title,
            file_name=file_name,
            point_key=point_key,
            point_name=point_name,
            data_type=data_type,
        )

        def handle_reset():
            reset_datetime = QDateTime.currentDateTime()
            reset_datetime.setTime(QTime(reset_datetime.time().hour(), 0))
            start_datetime_picker.setDateTime(reset_datetime)
            end_datetime_picker.setDateTime(reset_datetime)
            search_input.clear()
            history_table.set_search_text("")
            global_logger.debug("重置按钮被点击")

        reset_btn.clicked.connect(handle_reset)
        title_layout.addWidget(reset_btn)

        layout.addLayout(title_layout)

        # 标题与表格之间的分割线
        divider_layout = PageCreatorCommon.create_divider(container)
        layout.addLayout(divider_layout)

        def handle_time_changed():
            start_time = start_datetime_picker.dateTime().toSecsSinceEpoch()
            end_time = end_datetime_picker.dateTime().toSecsSinceEpoch()
            history_table.set_time_range(start_time, end_time)

        start_datetime_picker.dateTimeChanged.connect(handle_time_changed)
        end_datetime_picker.dateTimeChanged.connect(handle_time_changed)

        search_timer = QTimer(container)
        search_timer.setSingleShot(True)
        search_timer.setInterval(500)

        def handle_search():
            history_table.set_search_text(search_input.text())

        search_input.textChanged.connect(lambda: search_timer.start())
        search_timer.timeout.connect(handle_search)

        layout.addWidget(history_table)

        return {
            "history_table": history_table,
            "back_btn": back_btn,
            "start_datetime_picker": start_datetime_picker,
            "end_datetime_picker": end_datetime_picker,
            "search_input": search_input,
            "reset_btn": reset_btn,
        }

    @staticmethod
    def show_point_history(
        page, file_name, points_data, point_key, point_name, tooltip=None, data_type="point"
    ):
        """显示测点/事件历史数据（全屏替换式，保留旧调用兼容）。"""
        page.clear_content()
        HistoryPageCreator.build_history_content(
            page,
            file_name,
            points_data,
            point_key,
            point_name,
            tooltip=tooltip,
            on_back=None,
            data_type=data_type,
        )
