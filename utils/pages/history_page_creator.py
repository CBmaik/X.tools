from PyQt6.QtWidgets import QHBoxLayout, QLabel, QPushButton
from PyQt6.QtCore import Qt, QDateTime, QTime, QTimer
from components.point_history_table import PointHistoryTable
from components.custom_button import IconButton
from components.custom_datetime_picker import CustomDateTimePicker
from components.trimmed_line_edit import TrimmedLineEdit
from utils.left_container.layout_constants import PAGE_TABLE_PAD_H
from utils.pages.common import PageCreatorCommon
from utils.theme_styles import apply_themed_style

class HistoryPageCreator:
    """历史数据页面创建器"""
    
    @staticmethod
    def show_point_history(page, file_name, points_data, point_key, point_name, tooltip=None):
        """显示测点历史数据"""
        # 清空现有内容，确保布局干净
        page.clear_content()
        
        # 创建标题区域布局（水平布局）
        title_layout = QHBoxLayout()
        title_layout.setContentsMargins(PAGE_TABLE_PAD_H, 4, PAGE_TABLE_PAD_H, 0)
        title_layout.setSpacing(8)
        
        # 添加返回按钮
        back_btn = IconButton(page, "creatives/Back.svg", "points_list", "back_button")
        back_btn.set_min_size(24, 24)  # 设置按钮尺寸
        back_btn.set_icon_size(16, 16)  # 设置图标大小
        back_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        title_layout.addWidget(back_btn)
        
        # 返回按钮点击事件
        def go_back():
            from utils.pages.points_page_creator import PointsPageCreator
            PointsPageCreator.show_points_list(page, file_name, points_data, tooltip=tooltip)
        
        back_btn.clicked.connect(go_back)
        
        # 创建历史数据标题
        history_title = QLabel(f"{point_name} - 历史数据", page)
        history_title.setObjectName("HistoryPageTitle")
        apply_themed_style(history_title, "body_label")
        history_title.setAlignment(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter)
        title_layout.addWidget(history_title)
        
        # 添加右侧伸缩项，将新增的输入框和按钮推到右侧
        title_layout.addStretch(1)
        
        # 添加开始日期/时间选择器（自定义组件）
        start_datetime_picker = CustomDateTimePicker(page)
        # 设置默认时间，分钟为00
        current_datetime = QDateTime.currentDateTime()
        current_datetime.setTime(QTime(current_datetime.time().hour(), 0))
        start_datetime_picker.setDateTime(current_datetime)
        start_datetime_picker.setFixedHeight(25)
        start_datetime_picker.setMinimumWidth(160)
        title_layout.addWidget(start_datetime_picker)
        
        # 添加"至"文本
        to_label = QLabel("至", page)
        to_label.setObjectName("HistoryFilterLabel")
        apply_themed_style(to_label, "caption_label")
        to_label.setAlignment(Qt.AlignmentFlag.AlignVCenter)
        title_layout.addWidget(to_label)
        
        # 添加结束日期/时间选择器（自定义组件）
        end_datetime_picker = CustomDateTimePicker(page)
        # 设置默认时间，分钟为00
        end_datetime_picker.setDateTime(current_datetime)
        end_datetime_picker.setFixedHeight(25)
        end_datetime_picker.setMinimumWidth(160)
        title_layout.addWidget(end_datetime_picker)
        
        # 添加数值标签
        value_label = QLabel("数值:", page)
        value_label.setObjectName("HistoryFilterLabel")
        apply_themed_style(value_label, "caption_label")
        value_label.setAlignment(Qt.AlignmentFlag.AlignVCenter)
        title_layout.addWidget(value_label)
        
        # 添加搜索输入框
        search_input = TrimmedLineEdit(page)
        search_input.setPlaceholderText("搜索历史记录...")
        search_input.setFixedHeight(25)
        search_input.setMinimumWidth(150)
        apply_themed_style(search_input, "compact_field")
        title_layout.addWidget(search_input)
        
        # 添加重置按钮
        reset_btn = QPushButton("重置", page)
        reset_btn.setFixedHeight(25)
        apply_themed_style(reset_btn, "compact_button")
        
        # 重置按钮点击事件处理
        def handle_reset():
            # 重置开始和结束日期/时间选择器为当前日期时间，分钟为00
            reset_datetime = QDateTime.currentDateTime()
            reset_datetime.setTime(QTime(reset_datetime.time().hour(), 0))
            start_datetime_picker.setDateTime(reset_datetime)
            end_datetime_picker.setDateTime(reset_datetime)
            # 清空搜索输入框
            search_input.clear()
            # 重置搜索文本
            history_table.set_search_text("")
            from utils.logger import global_logger
            global_logger.debug("重置按钮被点击")
        
        reset_btn.clicked.connect(handle_reset)
        title_layout.addWidget(reset_btn)
        
        # 将标题布局添加到主布局
        page.layout.addLayout(title_layout)
        
        # 添加标题与表格之间的分割线
        divider_layout = PageCreatorCommon.create_divider(page)
        page.layout.addLayout(divider_layout)
        
        # 创建测点历史数据表格组件
        history_table = PointHistoryTable(
            page, 
            tab_title=page.tab_title, 
            file_name=file_name, 
            point_key=point_key, 
            point_name=point_name
        )
        
        # 时间变化时的处理函数
        def handle_time_changed():
            # 获取开始时间和结束时间的时间戳（秒）
            start_time = start_datetime_picker.dateTime().toSecsSinceEpoch()
            end_time = end_datetime_picker.dateTime().toSecsSinceEpoch()
            # 设置时间范围并重新加载数据
            history_table.set_time_range(start_time, end_time)
        
        # 为时间选择器添加信号连接
        start_datetime_picker.dateTimeChanged.connect(handle_time_changed)
        end_datetime_picker.dateTimeChanged.connect(handle_time_changed)
        
        # 防抖处理：创建QTimer用于延迟搜索
        search_timer = QTimer(page)
        search_timer.setSingleShot(True)  # 单次触发
        search_timer.setInterval(500)  # 500ms延迟
        
        # 搜索处理函数
        def handle_search():
            search_text = search_input.text()
            history_table.set_search_text(search_text)
        
        # 连接搜索框的textChanged信号到防抖定时器
        search_input.textChanged.connect(lambda: search_timer.start())
        # 连接定时器超时信号到搜索处理函数
        search_timer.timeout.connect(handle_search)

        # 添加表格到布局
        page.layout.addWidget(history_table)