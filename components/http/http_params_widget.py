from PyQt6.QtWidgets import QWidget, QVBoxLayout, QHBoxLayout, QLineEdit, QPushButton, QLabel, QFrame
from PyQt6.QtCore import Qt
from utils.logger import global_logger
from components.custom_scroll_area import CustomScrollArea
from utils.components.http.http_styles import (
    line_edit_field_stylesheet,
    ghost_button_stylesheet,
    delete_row_button_stylesheet,
    param_row_label_stylesheet,
    param_row_placeholder_stylesheet,
    TEXT_SECONDARY,
    BORDER_DIVIDER,
)


class HttpParamsWidget(QWidget):
    """HTTP请求参数管理组件"""
    
    def __init__(self, parent=None, show_buttons=True, parse_key_value_format=True):
        super().__init__(parent)
        self.parent = parent
        self.show_buttons = show_buttons
        self.parse_key_value_format = parse_key_value_format
        
        # 存储参数列表
        self.params = []
        
        # 初始化UI
        self.init_ui()
    
    def init_ui(self):
        """初始化UI组件"""
        # 创建主布局
        self.main_layout = QVBoxLayout(self)
        self.main_layout.setSpacing(0)
        self.main_layout.setContentsMargins(0, 12, 0, 12)
        
        # 创建表头区域
        header_container = QWidget()
        header_container.setStyleSheet("background: transparent;")
        header_layout = QHBoxLayout(header_container)
        header_layout.setSpacing(12)
        header_layout.setContentsMargins(0, 0, 0, 0)
        
        # 添加参数名表头
        param_name_header = QLabel("参数名")
        param_name_header.setStyleSheet(
            f"color: {TEXT_SECONDARY}; font-size: 13px; font-weight: 500; padding: 0 8px;"
        )
        param_name_header.setFixedHeight(28)
        param_name_header.setMinimumWidth(200)
        param_name_header.setAlignment(Qt.AlignmentFlag.AlignLeft)
        header_layout.addWidget(param_name_header, 1)
        
        # 添加参数值表头
        param_value_header = QLabel("参数值")
        param_value_header.setStyleSheet(
            f"color: {TEXT_SECONDARY}; font-size: 13px; font-weight: 500; padding: 0 8px;"
        )
        param_value_header.setFixedHeight(28)
        param_value_header.setMinimumWidth(200)
        param_value_header.setAlignment(Qt.AlignmentFlag.AlignLeft)
        header_layout.addWidget(param_value_header, 1)
        
        # 添加伸缩项
        header_layout.addStretch(1)
        
        self.main_layout.addWidget(header_container)
        
        # 添加分割线
        header_divider = QFrame()
        header_divider.setFrameShape(QFrame.Shape.HLine)
        header_divider.setFrameShadow(QFrame.Shadow.Sunken)
        header_divider.setStyleSheet(f"background-color: {BORDER_DIVIDER}; height: 1px;")
        header_divider.setFixedHeight(1)
        divider_layout = QHBoxLayout()
        divider_layout.setContentsMargins(0, 0, 0, 0)
        divider_layout.addWidget(header_divider)
        divider_container = QWidget()
        divider_container.setStyleSheet("background: transparent;")
        divider_container.setLayout(divider_layout)
        self.main_layout.addWidget(divider_container)
        
        # 创建滚动区域
        self.scroll_area = CustomScrollArea()
        self.scroll_area.setStyleSheet("background: transparent;")
        
        # 创建滚动区域的内容widget
        scroll_content = QWidget()
        scroll_content.setStyleSheet("background: transparent;")
        scroll_layout = QVBoxLayout(scroll_content)
        scroll_layout.setSpacing(0)
        scroll_layout.setContentsMargins(0, 0, 0, 0)
        
        # 创建参数列表容器
        self.params_container = QWidget()
        self.params_container.setStyleSheet("background: transparent;")
        self.params_layout = QVBoxLayout(self.params_container)
        self.params_layout.setSpacing(0)
        self.params_layout.setContentsMargins(0, 2, 0, 0)
        
        # 添加参数列表容器到滚动布局
        scroll_layout.addWidget(self.params_container)
        
        # 添加默认参数行
        self.add_param_row()
        
        # 添加操作按钮区域（如果需要）
        if self.show_buttons:
            action_container = QWidget()
            action_container.setStyleSheet("background: transparent;")
            action_layout = QHBoxLayout(action_container)
            action_layout.setSpacing(10)
            action_layout.setContentsMargins(0, 10, 0, 0)
            
            # 添加清除按钮
            clear_button = QPushButton("清除")
            clear_button.setCursor(Qt.CursorShape.PointingHandCursor)
            clear_button.setStyleSheet(ghost_button_stylesheet())
            clear_button.clicked.connect(self.clear_params)
            
            # 添加粘贴按钮
            paste_button = QPushButton("粘贴")
            paste_button.setCursor(Qt.CursorShape.PointingHandCursor)
            paste_button.setStyleSheet(ghost_button_stylesheet())
            
            # 实现粘贴功能
            def on_paste_clicked():
                import json
                from PyQt6.QtWidgets import QApplication
                
                # 获取剪贴板内容
                clipboard = QApplication.clipboard()
                clipboard_text = clipboard.text()
                
                try:
                    # 尝试解析JSON格式的参数
                    params = json.loads(clipboard_text)
                    if isinstance(params, dict):
                        self.set_params(params)
                        global_logger.debug("粘贴参数成功")
                        return
                except Exception as e:
                    global_logger.debug(f"JSON解析失败: {str(e)}")
                
                # 尝试解析key=value格式（如 pageNum=1&pageSize=10）
                # 仅在parse_key_value_format为True时启用（Params页签）
                if self.parse_key_value_format:
                    try:
                        params = {}
                        # 检查是否包含=和&，这是key=value格式的特征
                        if '=' in clipboard_text:
                            # 按&分割多个参数
                            pairs = clipboard_text.strip().split('&')
                            for pair in pairs:
                                pair = pair.strip()
                                if not pair:
                                    continue
                                # 按=分割键值对
                                if '=' in pair:
                                    key, value = pair.split('=', 1)
                                    key = key.strip()
                                    value = value.strip()
                                    if key:
                                        params[key] = value
                            
                            if params:
                                self.set_params(params)
                                global_logger.debug("粘贴key=value格式参数成功")
                                return
                    except Exception as e:
                        global_logger.debug(f"key=value格式解析失败: {str(e)}")
                
                # 尝试解析HTTP头格式
                try:
                    params = {}
                    # 按行分割剪贴板内容
                    lines = clipboard_text.strip().split('\n')
                    
                    # 跳过第一行（通常是HTTP请求行）
                    for line in lines[1:]:
                        line = line.strip()
                        # 跳过空行
                        if not line:
                            continue
                        # 查找冒号分隔符
                        if ':' in line:
                            key, value = line.split(':', 1)
                            key = key.strip()
                            value = value.strip()
                            if key:
                                params[key] = value
                    
                    if params:
                        self.set_params(params)
                        global_logger.debug("粘贴HTTP头成功")
                    else:
                        global_logger.debug("剪贴板内容不是有效的参数格式")
                except Exception as e:
                    global_logger.debug(f"HTTP头解析失败: {str(e)}")
            
            paste_button.clicked.connect(on_paste_clicked)
            
            # 添加按钮到布局
            action_layout.addWidget(clear_button)
            action_layout.addWidget(paste_button)
            action_layout.addStretch(1)
            
            # 添加操作按钮区域到滚动布局
            scroll_layout.addWidget(action_container)
        
        # 添加伸缩项到滚动布局，确保内容不会被拉伸
        scroll_layout.addStretch(1)
        
        # 设置滚动区域的内容
        self.scroll_area.setWidget(scroll_content)
        
        # 添加滚动区域到主布局
        self.main_layout.addWidget(self.scroll_area)
    
    def add_param_row(self):
        """添加参数行"""
        # 如果不是第一行，添加分割线
        divider = None
        if self.params:
            divider = QFrame()
            divider.setFrameShape(QFrame.Shape.HLine)
            divider.setFrameShadow(QFrame.Shadow.Sunken)
            divider.setStyleSheet(f"background-color: {BORDER_DIVIDER}; height: 1px;")
            divider.setFixedHeight(1)
            self.params_layout.addWidget(divider)
        
        # 创建参数行容器
        row_container = QWidget()
        row_container.setStyleSheet("background: transparent;")
        row_layout = QHBoxLayout(row_container)
        row_layout.setSpacing(12)
        row_layout.setContentsMargins(0, 0, 0, 0)
        
        # 创建参数名标签（非编辑状态显示）
        param_name_label = QLabel()
        param_name_label.setFixedHeight(28)
        param_name_label.setMinimumWidth(200)
        param_name_label.setStyleSheet(param_row_label_stylesheet())
        param_name_label.setCursor(Qt.CursorShape.PointingHandCursor)
        
        # 创建参数名输入框（编辑状态显示）
        param_name_input = QLineEdit()
        param_name_input.setPlaceholderText("输入参数名")
        param_name_input.setFixedHeight(28)
        param_name_input.setMinimumWidth(200)
        param_name_input.setStyleSheet(line_edit_field_stylesheet())
        param_name_input.hide()  # 初始隐藏输入框
        
        # 创建参数值标签（非编辑状态显示）
        param_value_label = QLabel()
        param_value_label.setFixedHeight(28)
        param_value_label.setMinimumWidth(200)
        param_value_label.setStyleSheet(param_row_label_stylesheet())
        param_value_label.setCursor(Qt.CursorShape.PointingHandCursor)
        
        # 创建参数值输入框（编辑状态显示）
        param_value_input = QLineEdit()
        param_value_input.setPlaceholderText("输入参数值")
        param_value_input.setFixedHeight(28)
        param_value_input.setMinimumWidth(200)
        param_value_input.setStyleSheet(line_edit_field_stylesheet())
        param_value_input.hide()  # 初始隐藏输入框
        
        # 添加到布局
        row_layout.addWidget(param_name_label, 1)
        row_layout.addWidget(param_name_input, 1)
        row_layout.addWidget(param_value_label, 1)
        row_layout.addWidget(param_value_input, 1)
        
        # 添加伸缩项
        row_layout.addStretch(1)
        
        # 添加删除按钮
        delete_button = QPushButton("-")
        delete_button.setFixedSize(18, 18)
        delete_button.setCursor(Qt.CursorShape.PointingHandCursor)
        delete_button.setStyleSheet(delete_row_button_stylesheet())
        
        # 实现删除行的逻辑
        def on_delete_clicked():
            # 确保至少保留一行
            if len(self.params) > 1:
                # 找到当前行在列表中的索引
                for i, (widget, name_label, name_input, value_label, value_input, delete_button, divider) in enumerate(self.params):
                    if name_input == param_name_input and value_input == param_value_input:
                        # 从列表中移除
                        self.params.pop(i)
                        # 从布局中移除并删除行容器
                        row_container.hide()
                        row_container.deleteLater()
                        # 删除关联的分割线（如果有）
                        if divider:
                            divider.hide()
                            divider.deleteLater()
                        # 如果是第一个行被删除，需要删除下一行的分割线
                        if i == 0 and self.params:
                            next_widget, next_name_label, next_name, next_value_label, next_value, next_delete_button, next_divider = self.params[0]
                            if next_divider:
                                next_divider.hide()
                                next_divider.deleteLater()
                                # 更新列表中的分割线为None
                                self.params[0] = (next_widget, next_name_label, next_name, next_value_label, next_value, next_delete_button, None)
                        # 更新删除按钮可见性
                        self.update_delete_buttons_visibility()
                        break
        
        delete_button.clicked.connect(on_delete_clicked)
        row_layout.addWidget(delete_button)
        
        # 添加到输入布局
        self.params_layout.addWidget(row_container)
        
        # 存储到参数行列表（包含标签、输入框、删除按钮、分割线）
        self.params.append((row_container, param_name_label, param_name_input, param_value_label, param_value_input, delete_button, divider))
        
        # 更新删除按钮可见性
        self.update_delete_buttons_visibility()
        
        # 切换到编辑模式的函数
        def enter_edit_mode(focus_name_input=True):
            param_name_label.hide()
            param_name_input.show()
            param_value_label.hide()
            param_value_input.show()
            if focus_name_input:
                param_name_input.setFocus()
            else:
                param_value_input.setFocus()
        
        # 切换到查看模式的函数
        def exit_edit_mode():
            # 更新标签文本
            name_text = param_name_input.text()
            value_text = param_value_input.text()
            
            # 显示占位符文本如果输入为空
            if not name_text:
                param_name_label.setText("输入参数名")
                param_name_label.setStyleSheet(param_row_placeholder_stylesheet())
            else:
                param_name_label.setText(name_text)
                param_name_label.setStyleSheet(param_row_label_stylesheet())
            
            if not value_text:
                param_value_label.setText("输入参数值")
                param_value_label.setStyleSheet(param_row_placeholder_stylesheet())
            else:
                param_value_label.setText(value_text)
                param_value_label.setStyleSheet(param_row_label_stylesheet())
            
            # 显示标签，隐藏输入框
            param_name_label.show()
            param_name_input.hide()
            param_value_label.show()
            param_value_input.hide()
        
        # 标签点击事件
        def on_name_label_clicked(event):
            enter_edit_mode(focus_name_input=True)
        
        def on_value_label_clicked(event):
            enter_edit_mode(focus_name_input=False)
        
        param_name_label.mousePressEvent = on_name_label_clicked
        param_value_label.mousePressEvent = on_value_label_clicked
        
        # 输入框失去焦点事件
        def on_input_focus_out(event):
            # 检查是否另一个输入框获得焦点
            if not param_name_input.hasFocus() and not param_value_input.hasFocus():
                exit_edit_mode()
        
        param_name_input.focusOutEvent = lambda event: on_input_focus_out(event)
        param_value_input.focusOutEvent = lambda event: on_input_focus_out(event)
        
        # 输入框回车事件
        def on_input_return_pressed():
            exit_edit_mode()
        
        param_name_input.returnPressed.connect(on_input_return_pressed)
        param_value_input.returnPressed.connect(on_input_return_pressed)
        
        # 连接信号
        def on_row_input_changed():
            # 参数输入变化时的处理逻辑
            param_name = param_name_input.text()
            param_value = param_value_input.text()
            global_logger.debug(f"Params输入变化: 名称={param_name}, 值={param_value}")
            
            # 当参数名输入框有内容时，检查是否需要添加新行
            if param_name and len(self.params) == 1 or (len(self.params) > 1 and param_name and self.params[-1][2].text()):
                # 检查最后一行是否为空
                last_widget, last_name_label, last_name, last_value_label, last_value, delete_button, _ = self.params[-1]
                if not last_name.text() and not last_value.text():
                    return
                # 添加新行
                self.add_param_row()
        
        param_name_input.textChanged.connect(on_row_input_changed)
        param_value_input.textChanged.connect(on_row_input_changed)
        
        exit_edit_mode()
    
    def remove_param_row(self, row_widget):
        """删除参数行"""
        # 找到要删除的行
        for i, (widget, name_label, name_input, value_label, value_input, delete_button, divider) in enumerate(self.params):
            if widget == row_widget:
                # 从列表中移除
                self.params.pop(i)
                # 从布局中移除
                self.params_layout.removeWidget(widget)
                # 删除组件
                widget.deleteLater()
                # 删除关联的分割线（如果有）
                if divider:
                    divider.hide()
                    divider.deleteLater()
                # 如果是第一个行被删除，需要删除下一行的分割线
                if i == 0 and self.params:
                    next_widget, next_name_label, next_name, next_value_label, next_value, next_delete_button, next_divider = self.params[0]
                    if next_divider:
                        next_divider.hide()
                        next_divider.deleteLater()
                        # 更新列表中的分割线为None
                        self.params[0] = (next_widget, next_name_label, next_name, next_value_label, next_value, next_delete_button, None)
                # 更新删除按钮可见性
                self.update_delete_buttons_visibility()
                break
        
        global_logger.debug("删除参数行")
    
    def get_params(self):
        """获取所有参数"""
        params = {}
        for _, name_label, name_input, value_label, value_input, delete_button, _ in self.params:
            name = name_input.text().strip()
            value = value_input.text().strip()
            if name:
                params[name] = value
        return params
    
    def set_params(self, params):
        """设置参数"""
        # 清空现有参数
        for widget, name_label, name_input, value_label, value_input, delete_button, divider in self.params:
            self.params_layout.removeWidget(widget)
            widget.deleteLater()
            if divider:
                divider.hide()
                divider.deleteLater()
        self.params.clear()
        
        # 添加新参数
        for name, value in params.items():
            self.add_param_row()
            # 设置参数值
            if self.params:
                _, name_label, name_input, value_label, value_input, delete_button, _ = self.params[-1]
                # 暂时断开信号连接，避免触发on_row_input_changed
                name_input.blockSignals(True)
                value_input.blockSignals(True)
                # 设置输入框值
                name_input.setText(name)
                value_input.setText(value)
                # 重新连接信号
                name_input.blockSignals(False)
                value_input.blockSignals(False)
                # 手动调用exit_edit_mode以更新标签样式
                # 定义一个临时的exit_edit_mode函数来更新样式
                def update_label_style():
                    # 更新标签文本
                    name_text = name_input.text()
                    value_text = value_input.text()
                    
                    # 显示文本（非占位符）
                    name_label.setText(name_text)
                    name_label.setStyleSheet(param_row_label_stylesheet())
                    
                    value_label.setText(value_text)
                    value_label.setStyleSheet(param_row_label_stylesheet())
                
                update_label_style()
        
        # 如果没有参数，添加一个空行
        if not self.params:
            self.add_param_row()
        # 添加一个空行作为最后一行
        else:
            # 检查最后一行是否为空
            last_widget, last_name_label, last_name, last_value_label, last_value, delete_button, _ = self.params[-1]
            if last_name.text() or last_value.text():
                self.add_param_row()
    
    def clear_params(self):
        """清空参数"""
        self.set_params({})
    
    def update_delete_buttons_visibility(self):
        """更新删除按钮可见性，隐藏最后一行的删除按钮"""
        for i, (widget, name_label, name_input, value_label, value_input, delete_button, divider) in enumerate(self.params):
            if i == len(self.params) - 1:
                # 隐藏最后一行的删除按钮
                delete_button.hide()
            else:
                # 显示其他行的删除按钮
                delete_button.show()
