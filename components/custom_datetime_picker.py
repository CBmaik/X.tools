from PyQt6.QtWidgets import (QVBoxLayout, QHBoxLayout, QLabel, QPushButton, QFrame, 
                             QListWidget, QListWidgetItem, QCalendarWidget, QDialog)
from PyQt6.QtCore import Qt, QDateTime, QTime, pyqtSignal
from utils.style_manager import global_style_manager

class CustomDateTimePicker(QFrame):
    """自定义日期时间选择器组件"""
    
    # 信号：当日期时间发生变化时触发
    dateTimeChanged = pyqtSignal(QDateTime)
    
    def __init__(self, parent=None):
        super().__init__(parent)
        self.current_datetime = QDateTime.currentDateTime()
        # 将分钟设置为00
        self.current_datetime.setTime(QTime(self.current_datetime.time().hour(), 0))
        self.init_ui()
    
    def init_ui(self):
        """初始化UI组件"""
        # 创建主布局
        main_layout = QHBoxLayout(self)
        main_layout.setContentsMargins(8, 0, 8, 0)
        main_layout.setSpacing(0)
        
        # 设置组件样式
        self.setStyleSheet(global_style_manager.get_style('datetime_picker', 'container'))
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        
        # 创建日期时间显示标签
        self.datetime_label = QLabel(self.current_datetime.toString("yyyy-MM-dd HH:mm"), self)
        self.datetime_label.setStyleSheet(global_style_manager.get_style('datetime_picker', 'label'))
        # 设置标签可点击
        self.datetime_label.setCursor(Qt.CursorShape.PointingHandCursor)
        main_layout.addWidget(self.datetime_label)
        
        # 设置组件大小
        self.setFixedHeight(25)
        self.setMinimumWidth(160)
        
        # 创建弹窗
        self.popup = None
    
    def show_popup(self):
        """显示日期时间选择弹窗"""
        # 如果弹窗已存在，先关闭
        if self.popup and self.popup.isVisible():
            self.popup.close()
            return
        
        # 创建弹窗
        self.popup = DateTimePopup(self)
        self.popup.setDateTime(self.current_datetime)
        
        # 连接信号
        self.popup.dateTimeSelected.connect(self.on_datetime_selected)
        self.popup.rejected.connect(self.on_popup_rejected)
        
        # 计算弹窗位置 - 跟随选择框显示
        # 获取选择框在屏幕上的绝对位置
        global_pos = self.mapToGlobal(self.rect().bottomLeft())
        
        # 获取屏幕尺寸
        screen = self.screen()
        screen_geometry = screen.geometry()
        
        # 获取弹窗尺寸
        popup_size = self.popup.size()
        
        # 计算弹窗位置
        x = global_pos.x()
        y = global_pos.y() + 5  # 选择框底部下方5px
        
        # 确保弹窗不会超出屏幕边界
        x = max(screen_geometry.left(), min(x, screen_geometry.right() - popup_size.width()))
        y = max(screen_geometry.top(), y)
        
        # 如果弹窗超出底部边界，显示在选择框上方
        if y + popup_size.height() > screen_geometry.bottom():
            y = max(screen_geometry.top(), global_pos.y() - popup_size.height() - 5)
        
        # 设置弹窗位置
        self.popup.move(x, y)
        
        # 显示弹窗
        self.popup.exec()
    
    def on_datetime_selected(self, datetime):
        """日期时间选择完成后的处理"""
        self.current_datetime = datetime
        self.datetime_label.setText(datetime.toString("yyyy-MM-dd HH:mm"))
        self.dateTimeChanged.emit(datetime)
        self.popup.close()
    
    def on_popup_rejected(self):
        """弹窗被拒绝关闭时的处理"""
        if self.popup:
            self.popup.close()
    
    def setDateTime(self, datetime):
        """设置日期时间"""
        self.current_datetime = datetime
        self.datetime_label.setText(datetime.toString("yyyy-MM-dd HH:mm"))
    
    def dateTime(self):
        """获取当前日期时间"""
        return self.current_datetime
    
    def focusInEvent(self, event):
        """获取焦点事件"""
        self.setStyleSheet(global_style_manager.get_style('datetime_picker', 'focus_in'))
        super().focusInEvent(event)
    
    def focusOutEvent(self, event):
        """失去焦点事件"""
        self.setStyleSheet(global_style_manager.get_style('datetime_picker', 'focus_out'))
        super().focusOutEvent(event)
    
    def mousePressEvent(self, event):
        """鼠标点击事件，点击任何区域都显示弹窗"""
        self.show_popup()
        super().mousePressEvent(event)

class DateTimePopup(QDialog):
    """日期时间选择弹窗"""
    
    # 信号：当日期时间被选择时触发
    dateTimeSelected = pyqtSignal(QDateTime)
    
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWindowFlags(Qt.WindowType.Popup | Qt.WindowType.FramelessWindowHint)
        self.setStyleSheet(global_style_manager.get_style('datetime_picker', 'calendar'))
        self.current_datetime = QDateTime.currentDateTime()
        self.init_ui()
    
    def init_ui(self):
        """初始化弹窗UI"""
        # 创建主布局 - 水平布局
        main_layout = QHBoxLayout(self)
        main_layout.setContentsMargins(0, 0, 0, 0)
        main_layout.setSpacing(0)
        
        # 创建左侧日历区域
        self.calendar = QCalendarWidget(self)
        self.calendar.setStyleSheet(global_style_manager.get_style('datetime_picker', 'calendar'))
        from utils.calendar_widget_helpers import polish_calendar_navigation

        polish_calendar_navigation(self.calendar)
        # 隐藏星期几的显示
        self.calendar.setHorizontalHeaderFormat(QCalendarWidget.HorizontalHeaderFormat.NoHorizontalHeader)
        self.calendar.clicked.connect(self.on_date_changed)
        main_layout.addWidget(self.calendar)
        
        # 创建右侧时间选择区域
        time_layout = QVBoxLayout()
        time_layout.setContentsMargins(5, 5, 5, 5)
        time_layout.setSpacing(5)
        
        # 创建时分选择布局
        time_select_layout = QHBoxLayout()
        time_select_layout.setContentsMargins(0, 0, 0, 0)
        time_select_layout.setSpacing(5)
        
        # 创建小时选择
        self.hour_list = self._create_time_list(None, "时", 24, self.on_hour_changed)
        time_select_layout.addWidget(self.hour_list)
        
        # 创建分钟选择
        self.minute_list = self._create_time_list(None, "分", 60, self.on_minute_changed)
        time_select_layout.addWidget(self.minute_list)
        
        time_layout.addLayout(time_select_layout)
        
        # 添加按钮布局（水平排列保存和取消按钮）
        button_layout = QHBoxLayout()
        button_layout.setContentsMargins(0, 5, 0, 0)
        button_layout.setSpacing(5)
        
        # 创建保存按钮
        self.save_btn = QPushButton("保存")
        self.save_btn.setStyleSheet(global_style_manager.get_style('datetime_picker', 'save_button'))
        self.save_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.save_btn.clicked.connect(self.on_save_clicked)
        button_layout.addWidget(self.save_btn)
        
        # 创建取消按钮
        self.cancel_btn = QPushButton("取消")
        self.cancel_btn.setStyleSheet(global_style_manager.get_style('datetime_picker', 'cancel_button'))
        self.cancel_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.cancel_btn.clicked.connect(self.on_cancel_clicked)
        button_layout.addWidget(self.cancel_btn)
        
        # 添加按钮布局到时间布局
        time_layout.addLayout(button_layout)
        
        # 将时间布局添加到主布局
        main_layout.addLayout(time_layout)
        
        # 调整弹窗大小 - 适配按钮
        self.setFixedSize(350, 250)
    
    def setDateTime(self, datetime):
        """设置日期时间"""
        self.current_datetime = datetime
        
        # 设置日历日期
        self.calendar.setSelectedDate(datetime.date())
        
        # 设置小时选择
        hour = datetime.time().hour()
        self.hour_list.setCurrentRow(hour)
        self.hour_list.scrollToItem(self.hour_list.item(hour), QListWidget.ScrollHint.PositionAtCenter)
        
        # 设置分钟选择
        minute = datetime.time().minute()
        self.minute_list.setCurrentRow(minute)
        self.minute_list.scrollToItem(self.minute_list.item(minute), QListWidget.ScrollHint.PositionAtCenter)
    
    def on_date_changed(self, date):
        """日期改变时的处理"""
        self.current_datetime.setDate(date)
    
    def on_hour_changed(self, item):
        """小时改变时的处理"""
        hour = int(item.text())
        self.current_datetime.setTime(QTime(hour, self.current_datetime.time().minute()))
    
    def _create_time_list(self, parent, title, max_value, click_handler):
        """创建时间选择列表
        
        Args:
            parent: 父容器
            title: 列表标题（时/分）
            max_value: 最大值（小时为24，分钟为60）
            click_handler: 点击事件处理函数
            
        Returns:
            QListWidget: 时间选择列表
        """
        # 直接创建列表，不再需要容器
        time_list = QListWidget(parent)
        # 设置样式表，使用公共滚动条样式
        time_list.setStyleSheet(global_style_manager.get_style('datetime_picker', 'list') + global_style_manager.get_style('scrollbar', 'time_picker_scrollbar'))
        # 设置固定尺寸
        time_list.setFixedHeight(200)
        time_list.setFixedWidth(35)
        # 设置滚动模式
        time_list.setVerticalScrollMode(QListWidget.ScrollMode.ScrollPerPixel)
        # 去除横向滚动条
        time_list.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        
        # 填充列表
        for i in range(max_value):
            item = QListWidgetItem(f"{i:02d}")
            item.setTextAlignment(Qt.AlignmentFlag.AlignCenter)
            time_list.addItem(item)
        
        # 连接点击事件
        time_list.itemClicked.connect(click_handler)
        
        # 直接返回列表对象
        return time_list
    
    def on_minute_changed(self, item):
        """分钟改变时的处理"""
        minute = int(item.text())
        self.current_datetime.setTime(QTime(self.current_datetime.time().hour(), minute))
    
    def on_save_clicked(self):
        """保存按钮点击事件"""
        # 发送日期时间选择信号
        self.dateTimeSelected.emit(self.current_datetime)
        # 关闭弹窗
        self.close()
    
    def on_cancel_clicked(self):
        """取消按钮点击事件"""
        # 关闭弹窗，不发送信号
        self.close()
