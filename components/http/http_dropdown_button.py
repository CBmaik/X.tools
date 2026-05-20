from PyQt6.QtWidgets import QWidget, QHBoxLayout, QComboBox, QPushButton, QSizePolicy, QSizePolicy
from PyQt6.QtGui import QFontMetrics
from PyQt6.QtCore import Qt, pyqtSignal
from utils.logger import global_logger
from utils.components.http.http_styles import env_dropdown_combo_stylesheet, env_dropdown_button_stylesheet

class HttpDropdownButton(QWidget):
    """HTTP页面的下拉选择框与按钮组合组件"""
    
    # 自定义信号
    option_changed = pyqtSignal(str)
    button_clicked = pyqtSignal()
    
    def __init__(self, parent=None):
        super().__init__(parent)
        self.parent = parent
        
        # 组件状态
        self.is_expanded = False
        self.current_option = ""
        
        # 初始化UI
        self.init_ui()
        # 连接信号
        self.connect_signals()
    
    def init_ui(self):
        """初始化UI组件"""
        # 创建水平布局
        layout = QHBoxLayout(self)
        layout.setSpacing(0)
        layout.setContentsMargins(0, 0, 0, 0)
        
        self._bar_height = 32
        self.setFixedHeight(self._bar_height)
        self.setSizePolicy(QSizePolicy.Policy.Maximum, QSizePolicy.Policy.Fixed)
        self.setMinimumWidth(108)
        self.setMaximumWidth(148)

        # 创建下拉选择框
        self.comboBox = QComboBox(self)
        self.comboBox.setFixedHeight(self._bar_height)
        self.comboBox.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        # 直接设置样式，确保文本颜色为白色
        self.comboBox.setStyleSheet(env_dropdown_combo_stylesheet(left_side=True))
        # 添加光标小手样式
        self.comboBox.setCursor(Qt.CursorShape.PointingHandCursor)
        
        # 添加默认选项
        self.comboBox.addItem("选项1")
        self.comboBox.addItem("选项2")
        self.comboBox.addItem("选项3")
        
        # 初始化当前选项
        self.current_option = self.comboBox.currentText()
        
        # 创建按钮
        self.button = QPushButton(self)
        self.button.setFixedSize(30, self._bar_height)
        # 直接设置样式，确保与下拉框风格一致
        self.button.setStyleSheet(env_dropdown_button_stylesheet())
        # 添加光标小手样式
        self.button.setCursor(Qt.CursorShape.PointingHandCursor)
        
        # 设置按钮文本为三条横线
        self.button.setText("≡")
        
        # 将组件添加到布局
        layout.addWidget(self.comboBox)
        layout.addWidget(self.button)
    
    def connect_signals(self):
        """连接信号"""
        # 下拉选择框选项变化信号
        self.comboBox.currentTextChanged.connect(self.on_option_changed)
        self.comboBox.currentTextChanged.connect(self._sync_combo_width)
        self._sync_combo_width(self.comboBox.currentText())
        # 按钮点击信号
        self.button.clicked.connect(self.on_button_clicked)
    
    def _sync_combo_width(self, text: str):
        metrics = QFontMetrics(self.comboBox.font())
        label = text.strip() or "选项"
        combo_w = min(max(metrics.horizontalAdvance(label) + 36, 72), 108)
        self.comboBox.setFixedWidth(combo_w)
        self.setFixedWidth(combo_w + self.button.width())

    def on_option_changed(self, text):
        """下拉选择框选项变化处理"""
        self.current_option = text
        global_logger.debug(f"HTTP下拉选择框选项变化: {text}")
        # 发射选项变化信号
        self.option_changed.emit(text)
    
    def on_button_clicked(self):
        """按钮点击处理"""
        self.is_expanded = not self.is_expanded
        global_logger.debug(f"HTTP下拉按钮点击, 展开状态: {self.is_expanded}")
        
        # 发射按钮点击信号
        self.button_clicked.emit()
    
    def get_comboBox(self):
        """获取下拉选择框"""
        return self.comboBox
    
    def get_button(self):
        """获取按钮"""
        return self.button
    
    def set_options(self, options):
        """设置下拉选择框选项"""
        self.comboBox.clear()
        for option in options:
            self.comboBox.addItem(option)
        # 更新当前选项
        if options:
            self.current_option = options[0]
            self._sync_combo_width(self.current_option)
    
    def get_selected_option(self):
        """获取当前选择的选项"""
        return self.current_option
    
    def set_selected_option(self, option):
        """设置当前选择的选项"""
        index = self.comboBox.findText(option)
        if index != -1:
            self.comboBox.setCurrentIndex(index)
            self.current_option = option
            self._sync_combo_width(option)
    
    def get_expanded_state(self):
        """获取展开状态"""
        return self.is_expanded
    
    def set_expanded_state(self, state):
        """设置展开状态"""
        self.is_expanded = state
    
    def reset_state(self):
        """重置组件状态"""
        self.is_expanded = False
        if self.comboBox.count() > 0:
            self.comboBox.setCurrentIndex(0)
            self.current_option = self.comboBox.currentText()