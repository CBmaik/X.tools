from PyQt6.QtWidgets import QVBoxLayout, QHBoxLayout, QLabel, QPushButton, QLineEdit
from components.tree_selector import TreeSelector
from components.dialogs.base_dialog import ModalDialog
from PyQt6.QtCore import Qt
from utils.style_manager import global_style_manager

class GenericFormDialog(ModalDialog):
    """
    通用表单弹窗组件
    用于输入名称和选择父目录
    """
    
    def __init__(self, parent=None, title="新建", name_label="名称", name_value="", parent_label="父目录", parent_value="根目录"):
        super().__init__(parent)
        self.setWindowTitle(title)
        self.setModal(True)
        self.setWindowFlag(Qt.WindowType.FramelessWindowHint)  # 无边框
        
        # 设置最小宽度，确保弹窗有足够的显示空间
        self.setMinimumWidth(400)
        
        # 初始化结果
        self.result = False
        self.name = ""
        self.parent_dir = ""
        self.title = title
        self.name_label = name_label
        self.name_value = name_value
        self.parent_label = parent_label
        self.parent_value = parent_value
        
        # 设置样式
        self.setStyleSheet(global_style_manager.get_style('file_dialog', 'dialog'))
        
        # 创建布局
        self.init_ui()
        
        # 调整窗口大小以适应内容
        self.adjustSize()
    
    def init_ui(self):
        """初始化UI组件"""
        # 创建主布局
        main_layout = QVBoxLayout(self)
        main_layout.setSpacing(15)
        main_layout.setContentsMargins(20, 20, 20, 20)
        
        # 创建标题标签
        title_label = QLabel(self.title, self)
        title_label.setStyleSheet(global_style_manager.get_style('file_dialog', 'title'))
        title_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        main_layout.addWidget(title_label)
        
        # 创建表单布局
        form_layout = QVBoxLayout()
        form_layout.setSpacing(12)
        
        # 名称输入框
        name_layout = QHBoxLayout()
        name_layout.setSpacing(8)
        
        name_label = QLabel(f"{self.name_label}：", self)
        name_label.setStyleSheet(global_style_manager.get_style('file_dialog', 'label'))
        name_label.setAlignment(Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignRight)
        name_layout.addWidget(name_label, 1)
        
        self.name_input = QLineEdit(self.name_value, self)
        self.name_input.setStyleSheet(global_style_manager.get_style('file_dialog', 'input'))
        self.name_input.setCursor(Qt.CursorShape.IBeamCursor)
        name_layout.addWidget(self.name_input, 2)
        
        form_layout.addLayout(name_layout)
        
        # 父目录选择器（使用树形选择器）
        parent_layout = QHBoxLayout()
        parent_layout.setSpacing(8)

        parent_label = QLabel(f"{self.parent_label}：", self)
        parent_label.setStyleSheet(global_style_manager.get_style('file_dialog', 'label'))
        parent_label.setAlignment(Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignRight)
        parent_layout.addWidget(parent_label, 1)

        self.parent_selector = TreeSelector(self, placeholder="请选择父目录...")
        self.parent_selector.set_current_text(self.parent_value)

        parent_layout.addWidget(self.parent_selector, 2)

        form_layout.addLayout(parent_layout)
        
        # 添加form_layout到主布局
        main_layout.addLayout(form_layout)
        
        # 创建按钮区域
        button_layout = QHBoxLayout()
        button_layout.setSpacing(15)
        button_layout.setContentsMargins(0, 0, 0, 0)
        
        # 创建取消按钮
        cancel_btn = QPushButton("取消", self)
        cancel_btn.setStyleSheet(global_style_manager.get_style('file_dialog', 'cancel_button'))
        cancel_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        cancel_btn.clicked.connect(self.on_cancel)
        button_layout.addWidget(cancel_btn)
        
        # 创建确认按钮
        confirm_btn = QPushButton("确认", self)
        confirm_btn.setStyleSheet(global_style_manager.get_style('file_dialog', 'confirm_button'))
        confirm_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        confirm_btn.clicked.connect(self.on_confirm)
        confirm_btn.setDefault(True)  # 设置为默认按钮，支持Enter键确认
        button_layout.addWidget(confirm_btn)
        
        # 将按钮布局添加到主布局
        main_layout.addLayout(button_layout)
    

    
    def on_cancel(self):
        """取消按钮点击事件"""
        self.result = False
        self.accept()
    
    def on_confirm(self):
        """确认按钮点击事件"""
        # 获取输入值
        self.name = self.name_input.text().strip()
        self.parent_dir = self.parent_selector.current_text()

        # 验证名称必填
        if not self.name:
            # 可以添加错误提示
            return

        self.result = True
        self.accept()
    
    @staticmethod
    def show_dialog(parent=None, title="新建", name_label="名称", name_value="", parent_label="父目录", parent_value="根目录"):
        """
        静态方法，显示通用表单弹窗
        
        参数:
            parent: 父窗口
            title: 弹窗标题
            name_label: 名称标签
            name_value: 名称默认值
            parent_label: 父目录标签
            parent_value: 父目录默认值
            
        返回值:
            tuple: (bool, str, str) - (是否确认, 名称, 父目录)
        """
        dialog = GenericFormDialog(parent, title, name_label, name_value, parent_label, parent_value)
        dialog.exec()
        return dialog.result, dialog.name, dialog.parent_dir