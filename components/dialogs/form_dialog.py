"""
表单弹窗基类

提供带有表单布局的弹窗基础类，适用于需要用户输入的弹窗场景。
"""

from PyQt6.QtWidgets import (
    QVBoxLayout, QHBoxLayout, QLabel, QPushButton, 
    QWidget, QLineEdit, QScrollArea, QFrame
)
from PyQt6.QtCore import Qt

from .base_dialog import EnhancedDialogBase


class FormDialog(EnhancedDialogBase):
    """
    表单弹窗基类
    
    提供标准化的表单弹窗，包含：
    - 标题区域
    - 表单内容区域（支持滚动）
    - 按钮区域（确认/取消）
    - 表单验证支持
    
    使用示例：
        class MyFormDialog(FormDialog):
            def __init__(self, parent=None):
                super().__init__(parent, title="编辑信息")
                self._add_form_field("name", "名称：", "请输入名称")
                self._add_form_field("email", "邮箱：", "请输入邮箱")
    
    属性:
        title: 弹窗标题
        confirm_text: 确认按钮文本
        cancel_text: 取消按钮文本
        
    信号:
        confirmed: 用户点击确认按钮时触发
        cancelled: 用户点击取消按钮时触发
    """
    
    def __init__(self, parent=None, title="表单", 
                 confirm_text="确认", cancel_text="取消",
                 width=400, height=None):
        """
        初始化表单弹窗
        
        Args:
            parent: 父窗口
            title: 弹窗标题
            confirm_text: 确认按钮文本
            cancel_text: 取消按钮文本
            width: 弹窗宽度
            height: 弹窗高度（None表示自适应）
        """
        super().__init__(parent, modal=True)
        
        self.title = title
        self.confirm_text = confirm_text
        self.cancel_text = cancel_text
        self._dialog_width = width
        self._dialog_height = height
        
        # 表单字段字典
        self._form_fields = {}
        
        # 验证错误标签字典
        self._error_labels = {}
        
        # 初始化UI
        self._init_ui()
    
    def _init_ui(self):
        """初始化UI"""
        self.setStyleSheet("background-color: #121316; border-radius: 8px;")

        # 设置弹窗大小
        if self._dialog_height:
            self.setFixedSize(self._dialog_width, self._dialog_height)
        else:
            self.setFixedWidth(self._dialog_width)
        
        # 创建主布局
        main_layout = QVBoxLayout(self)
        main_layout.setSpacing(15)
        main_layout.setContentsMargins(20, 20, 20, 20)
        
        # 创建标题
        self._create_title(main_layout)
        
        # 创建表单区域
        self._create_form_area(main_layout)
        
        # 创建按钮区域
        self._create_button_area(main_layout)
    
    def _create_title(self, parent_layout: QVBoxLayout):
        """
        创建标题
        
        Args:
            parent_layout: 父布局
        """
        self._title_label = QLabel(self.title)
        self._title_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self._title_label.setStyleSheet("""
            QLabel {
                color: #ffffff;
                font-size: 16px;
                font-weight: bold;
                background: transparent;
            }
        """)
        parent_layout.addWidget(self._title_label)
    
    def _create_form_area(self, parent_layout: QVBoxLayout):
        """
        创建表单区域
        
        Args:
            parent_layout: 父布局
        """
        # 创建滚动区域
        scroll_area = QScrollArea()
        scroll_area.setWidgetResizable(True)
        scroll_area.setFrameShape(QFrame.Shape.NoFrame)
        scroll_area.setStyleSheet("""
            QScrollArea {
                background: transparent;
                border: none;
            }
            QScrollArea > QWidget > QWidget {
                background: transparent;
            }
        """)
        
        # 创建表单容器
        form_container = QWidget()
        self._form_layout = QVBoxLayout(form_container)
        self._form_layout.setSpacing(12)
        self._form_layout.setContentsMargins(0, 0, 0, 0)
        self._form_layout.setAlignment(Qt.AlignmentFlag.AlignTop)
        
        scroll_area.setWidget(form_container)
        parent_layout.addWidget(scroll_area, 1)
        
        self._form_container = form_container
        self._scroll_area = scroll_area
    
    def _create_button_area(self, parent_layout: QVBoxLayout):
        """
        创建按钮区域
        
        Args:
            parent_layout: 父布局
        """
        button_layout = QHBoxLayout()
        button_layout.setSpacing(15)
        button_layout.setAlignment(Qt.AlignmentFlag.AlignCenter)
        
        # 取消按钮
        self._cancel_btn = QPushButton(self.cancel_text)
        self._cancel_btn.setStyleSheet("""
            QPushButton {
                background: rgba(100, 100, 100, 0.5);
                color: white;
                border: none;
                border-radius: 4px;
                padding: 6px 16px;
                font-size: 14px;
                min-width: 80px;
            }
            QPushButton:hover {
                background: rgba(120, 120, 120, 0.6);
            }
            QPushButton:pressed {
                background: rgba(80, 80, 80, 0.7);
            }
        """)
        self._cancel_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self._cancel_btn.clicked.connect(self._on_cancel)
        button_layout.addWidget(self._cancel_btn)
        
        # 确认按钮
        self._confirm_btn = QPushButton(self.confirm_text)
        self._confirm_btn.setStyleSheet("""
            QPushButton {
                background: rgba(252, 92, 101, 0.8);
                color: white;
                border: none;
                border-radius: 4px;
                padding: 6px 16px;
                font-size: 14px;
                min-width: 80px;
            }
            QPushButton:hover {
                background: rgba(252, 92, 101, 1);
            }
            QPushButton:pressed {
                background: rgba(220, 70, 80, 1);
            }
        """)
        self._confirm_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self._confirm_btn.clicked.connect(self._on_confirm)
        self._confirm_btn.setDefault(True)
        button_layout.addWidget(self._confirm_btn)
        
        parent_layout.addLayout(button_layout)
    
    def _add_form_field(self, field_id: str, label_text: str, 
                        placeholder: str = "", default_value: str = ""):
        """
        添加表单字段
        
        Args:
            field_id: 字段唯一标识
            label_text: 标签文本
            placeholder: 输入框占位文本
            default_value: 默认值
        """
        # 创建字段容器
        field_container = QWidget()
        field_layout = QVBoxLayout(field_container)
        field_layout.setSpacing(4)
        field_layout.setContentsMargins(0, 0, 0, 0)
        
        # 创建标签和输入框布局
        input_layout = QHBoxLayout()
        input_layout.setSpacing(8)
        
        # 标签
        label = QLabel(label_text)
        label.setStyleSheet("""
            QLabel {
                color: #ffffff;
                font-size: 14px;
                background: transparent;
                min-width: 80px;
            }
        """)
        label.setAlignment(Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignRight)
        input_layout.addWidget(label, 1)
        
        # 输入框
        line_edit = QLineEdit()
        line_edit.setPlaceholderText(placeholder)
        line_edit.setText(default_value)
        line_edit.setStyleSheet("""
            QLineEdit {
                background: rgba(255, 255, 255, 0.1);
                border: 1px solid rgba(255, 255, 255, 0.2);
                border-radius: 4px;
                color: white;
                font-size: 14px;
                padding: 6px 8px;
            }
            QLineEdit:focus {
                border-color: rgba(0, 120, 212, 0.8);
            }
        """)
        input_layout.addWidget(line_edit, 2)
        
        field_layout.addLayout(input_layout)
        
        # 错误提示标签
        error_label = QLabel()
        error_label.setStyleSheet("""
            QLabel {
                color: #e74c3c;
                font-size: 12px;
                background: transparent;
            }
        """)
        error_label.setVisible(False)
        field_layout.addWidget(error_label)
        
        # 保存引用
        self._form_fields[field_id] = line_edit
        self._error_labels[field_id] = error_label
        
        # 添加到表单布局
        self._form_layout.addWidget(field_container)
    
    def _add_custom_widget(self, widget: QWidget):
        """
        添加自定义部件到表单
        
        Args:
            widget: 自定义部件
        """
        self._form_layout.addWidget(widget)
    
    def _set_field_value(self, field_id: str, value: str):
        """
        设置字段值
        
        Args:
            field_id: 字段标识
            value: 字段值
        """
        if field_id in self._form_fields:
            self._form_fields[field_id].setText(value)
    
    def _get_field_value(self, field_id: str) -> str:
        """
        获取字段值
        
        Args:
            field_id: 字段标识
            
        Returns:
            str: 字段值
        """
        if field_id in self._form_fields:
            return self._form_fields[field_id].text().strip()
        return ""
    
    def _show_field_error(self, field_id: str, error_message: str):
        """
        显示字段错误
        
        Args:
            field_id: 字段标识
            error_message: 错误信息
        """
        if field_id in self._error_labels:
            self._error_labels[field_id].setText(error_message)
            self._error_labels[field_id].setVisible(True)
    
    def _hide_field_error(self, field_id: str):
        """
        隐藏字段错误
        
        Args:
            field_id: 字段标识
        """
        if field_id in self._error_labels:
            self._error_labels[field_id].setVisible(False)
    
    def _hide_all_errors(self):
        """隐藏所有字段错误"""
        for error_label in self._error_labels.values():
            error_label.setVisible(False)
    
    def _validate_form(self) -> bool:
        """
        验证表单
        
        子类可以重写此方法实现自定义验证逻辑。
        
        Returns:
            bool: 验证是否通过
        """
        self._hide_all_errors()
        return True
    
    def _on_confirm(self):
        """确认按钮点击处理"""
        if self._validate_form():
            self._on_accept()
    
    def _on_cancel(self):
        """取消按钮点击处理"""
        self._on_reject()
    
    def _on_accept(self):
        """
        接受处理
        
        子类可以重写此方法自定义接受逻辑。
        """
        self.accept()
        self.close_dialog()
    
    def _on_reject(self):
        """
        拒绝处理
        
        子类可以重写此方法自定义拒绝逻辑。
        """
        self.reject()
        self.close_dialog()
    
    def get_form_data(self) -> dict:
        """
        获取表单数据
        
        Returns:
            dict: 表单数据字典
        """
        data = {}
        for field_id, line_edit in self._form_fields.items():
            data[field_id] = line_edit.text().strip()
        return data
    
    def set_form_data(self, data: dict):
        """
        设置表单数据
        
        Args:
            data: 表单数据字典
        """
        for field_id, value in data.items():
            self._set_field_value(field_id, str(value))
