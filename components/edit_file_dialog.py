from PyQt6.QtWidgets import QVBoxLayout, QHBoxLayout, QLabel, QPushButton, QLineEdit, QWidget, QSpacerItem, QSizePolicy
from components.custom_combo_box import CustomComboBox
from components.dialogs.base_dialog import ModalDialog
from components.dialogs.dialog_chrome import install_dialog_chrome
from PyQt6.QtCore import Qt
from utils.style_manager import global_style_manager
from utils.theme_styles import hint_text_style, error_hint_style, success_hint_style, text_primary_color
import time
import re

class EditFileDialog(ModalDialog):
    """
    编辑设备信息弹窗组件
    用于编辑设备名称和devKey字段
    """

    _TOOLTIP_MORE_SETTINGS = (
        "更多设置\n"
        "• 展开 ModbusRTU 串口参数：协议、端口、地址、波特率、数据位、校验位、停止位\n"
        "• 未展开时使用默认 param；确认后随设备一并保存\n"
        "• 展开后链接变为「收起设置」"
    )

    def __init__(self, parent=None, current_name="", current_dev_key="", current_dev_sn="", current_param=None, title="编辑设备信息"):
        super().__init__(parent)
        self.setWindowTitle("编辑设备")
        self.setModal(True)
        
        # 设置最小宽度，确保弹窗有足够的显示空间
        self.setMinimumWidth(400)
        
        # 初始化结果
        self.result = False
        self.new_name = current_name
        self.new_dev_key = current_dev_key
        self.new_dev_sn = current_dev_sn
        self.title = title
        
        timestamp = int(time.time() * 1000) % 100000  # 5位时间戳
        unique_address = f"{timestamp:05d}"  # 5位数字地址
        
        # 初始化param数据
        default_param = {
            "protocol": "ModbusRTU",
            "address": unique_address,
            "baudRate": 19200,
            "dataBits": 8,
            "parityBit": "Even",
            "stopBit": 1,
            "port": "/dev/ttyS4"
        }
        
        # 使用传入的param数据，如果没有则使用默认值
        if current_param:
            self.param_data = current_param
            # 确保所有必要的字段都存在
            for key, value in default_param.items():
                if key not in self.param_data:
                    self.param_data[key] = value
        else:
            self.param_data = default_param
        
        # 验证提示标签
        self.devsn_hint_label = None
        self.devkey_hint_label = None
        self.more_settings_btn = None
        self.param_edit_widget = None
        
        # 设置样式
        self.setStyleSheet(global_style_manager.get_style('file_dialog', 'dialog'))
        
        # 创建布局
        self.init_ui()
        
        # 连接信号
        self.devsn_input.textChanged.connect(self.validate_dev_sn)
        self.devkey_input.textChanged.connect(self.validate_dev_key)
        
        # 调整窗口大小以适应内容
        self.adjustSize()

    def _create_hint_icon(self, tooltip: str) -> QPushButton:
        btn = QPushButton("?", self)
        btn.setObjectName("EditFileMoreSettingsHintIcon")
        btn.setFlat(True)
        btn.setFixedSize(14, 14)
        btn.setCursor(Qt.CursorShape.PointingHandCursor)
        btn.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        btn.setToolTip(tooltip)
        btn.setStyleSheet(
            "QPushButton#EditFileMoreSettingsHintIcon {"
            "  background: transparent;"
            "  color: rgba(245, 197, 24, 0.92);"
            "  border: 1px solid rgba(245, 197, 24, 0.5);"
            "  border-radius: 7px;"
            "  font-size: 9px;"
            "  font-weight: 600;"
            "  padding: 0;"
            "  min-width: 14px; max-width: 14px;"
            "  min-height: 14px; max-height: 14px;"
            "}"
            "QPushButton#EditFileMoreSettingsHintIcon:hover {"
            "  background: rgba(245, 197, 24, 0.14);"
            "  color: rgba(255, 214, 102, 1);"
            "  border-color: rgba(245, 197, 24, 0.75);"
            "}"
        )
        return btn
    
    def init_ui(self):
        """初始化UI组件"""
        # 创建主布局
        main_layout = QVBoxLayout(self)
        main_layout.setSpacing(0)
        main_layout.setContentsMargins(0, 0, 0, 0)
        install_dialog_chrome(self, main_layout, self.title)

        content = QWidget(self)
        content_layout = QVBoxLayout(content)
        content_layout.setSpacing(15)
        content_layout.setContentsMargins(20, 16, 20, 20)
        
        # 创建标题标签
        self._title_label = QLabel(self.title, content)
        self._title_label.setStyleSheet(global_style_manager.get_style('file_dialog', 'title'))
        self._title_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        content_layout.addWidget(self._title_label)
        
        # 创建表单布局
        form_layout = QVBoxLayout()
        form_layout.setSpacing(12)
        
        # 文件名输入框
        name_layout = QHBoxLayout()
        name_layout.setSpacing(8)
        
        name_label = QLabel("设备名称：", self)
        name_label.setStyleSheet(global_style_manager.get_style('file_dialog', 'label'))
        name_label.setAlignment(Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignRight)
        name_layout.addWidget(name_label, 1)
        
        self.name_input = QLineEdit(self.new_name, self)
        self.name_input.setStyleSheet(global_style_manager.get_style('file_dialog', 'input'))
        self.name_input.setCursor(Qt.CursorShape.IBeamCursor)
        name_layout.addWidget(self.name_input, 2)
        
        form_layout.addLayout(name_layout)
        
        # devKey输入框
        devkey_layout = QVBoxLayout()
        devkey_layout.setSpacing(4)
        
        # 输入框布局
        devkey_input_layout = QHBoxLayout()
        devkey_input_layout.setSpacing(8)
        
        devkey_label = QLabel("devKey：", self)
        devkey_label.setStyleSheet(global_style_manager.get_style('file_dialog', 'label'))
        devkey_label.setAlignment(Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignRight)
        devkey_input_layout.addWidget(devkey_label, 1)
        
        self.devkey_input = QLineEdit(self.new_dev_key, self)
        self.devkey_input.setStyleSheet(global_style_manager.get_style('file_dialog', 'input'))
        self.devkey_input.setCursor(Qt.CursorShape.IBeamCursor)
        self.devkey_input.setMaxLength(15)  # 限制输入15位
        devkey_input_layout.addWidget(self.devkey_input, 2)
        
        devkey_layout.addLayout(devkey_input_layout)
        
        # 验证提示标签
        self.devkey_hint_label = QLabel("", self)
        self.devkey_hint_label.setStyleSheet(hint_text_style())
        self.devkey_hint_label.setAlignment(Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft)
        self.devkey_hint_label.setVisible(False)  # 初始隐藏
        devkey_layout.addWidget(self.devkey_hint_label)
        
        form_layout.addLayout(devkey_layout)
        
        # devSn输入框
        devsn_layout = QVBoxLayout()
        devsn_layout.setSpacing(4)
        
        # 输入框布局
        devsn_input_layout = QHBoxLayout()
        devsn_input_layout.setSpacing(8)
        
        devsn_label = QLabel("devSn：", self)
        devsn_label.setStyleSheet(global_style_manager.get_style('file_dialog', 'label'))
        devsn_label.setAlignment(Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignRight)
        devsn_input_layout.addWidget(devsn_label, 1)
        
        self.devsn_input = QLineEdit(self.new_dev_sn, self)
        self.devsn_input.setStyleSheet(global_style_manager.get_style('file_dialog', 'input'))
        self.devsn_input.setCursor(Qt.CursorShape.IBeamCursor)
        self.devsn_input.setMaxLength(20)  # 限制输入20位
        devsn_input_layout.addWidget(self.devsn_input, 2)
        
        devsn_layout.addLayout(devsn_input_layout)
        
        # 验证提示标签和更多设置按钮
        devsn_hint_layout = QHBoxLayout()
        devsn_hint_layout.setSpacing(8)
        
        # 左侧提示标签
        self.devsn_hint_label = QLabel("", self)
        self.devsn_hint_label.setStyleSheet(hint_text_style())
        self.devsn_hint_label.setAlignment(Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft)
        self.devsn_hint_label.setVisible(False)  # 初始隐藏
        devsn_hint_layout.addWidget(self.devsn_hint_label, 1)
        
        # 添加伸缩空间，推动更多设置按钮到右侧
        spacer = QSpacerItem(40, 20, QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Minimum)
        devsn_hint_layout.addItem(spacer)
        
        # 更多设置按钮
        self.more_settings_btn = QPushButton("更多设置", self)
        self.more_settings_btn.setStyleSheet(global_style_manager.get_style('file_dialog', 'hyperlink'))
        self.more_settings_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.more_settings_btn.clicked.connect(self.toggle_param_edit)
        devsn_hint_layout.addWidget(self.more_settings_btn)
        devsn_hint_layout.addWidget(
            self._create_hint_icon(self._TOOLTIP_MORE_SETTINGS),
            0,
            Qt.AlignmentFlag.AlignVCenter,
        )
        
        devsn_layout.addLayout(devsn_hint_layout)
        
        form_layout.addLayout(devsn_layout)
        
        # 添加form_layout到主布局（确保三个字段在最上面）
        content_layout.addLayout(form_layout)
        
        # Param编辑界面
        self.param_edit_widget = QWidget()
        self.param_edit_widget.setStyleSheet("background: transparent;")
        param_layout = QVBoxLayout(self.param_edit_widget)
        param_layout.setSpacing(8)
        
        # Param标题
        param_title = QLabel("参数设置", self)
        param_title.setStyleSheet(f"color: {text_primary_color()}; font-size: 14px; font-weight: bold;")
        param_layout.addWidget(param_title)
        
        # Protocol
        protocol_layout = QHBoxLayout()
        protocol_layout.setSpacing(8)
        protocol_label = QLabel("协议：", self)
        protocol_label.setStyleSheet(global_style_manager.get_style('file_dialog', 'label'))
        protocol_label.setAlignment(Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignRight)
        protocol_layout.addWidget(protocol_label, 1)
        self.protocol_input = QLineEdit(self.param_data["protocol"], self)
        self.protocol_input.setStyleSheet(global_style_manager.get_style('file_dialog', 'input'))
        protocol_layout.addWidget(self.protocol_input, 2)
        param_layout.addLayout(protocol_layout)
        
        # Port
        port_layout = QHBoxLayout()
        port_layout.setSpacing(8)
        port_label = QLabel("端口：", self)
        port_label.setStyleSheet(global_style_manager.get_style('file_dialog', 'label'))
        port_label.setAlignment(Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignRight)
        port_layout.addWidget(port_label, 1)
        self.port_input = QLineEdit(self.param_data["port"], self)
        self.port_input.setStyleSheet(global_style_manager.get_style('file_dialog', 'input'))
        port_layout.addWidget(self.port_input, 2)
        param_layout.addLayout(port_layout)
        
        # Address
        address_layout = QHBoxLayout()
        address_layout.setSpacing(8)
        address_label = QLabel("地址：", self)
        address_label.setStyleSheet(global_style_manager.get_style('file_dialog', 'label'))
        address_label.setAlignment(Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignRight)
        address_layout.addWidget(address_label, 1)
        self.address_input = QLineEdit(self.param_data["address"], self)
        self.address_input.setStyleSheet(global_style_manager.get_style('file_dialog', 'input'))
        self.address_input.setMaxLength(5)  # 限制输入5位
        address_layout.addWidget(self.address_input, 2)
        param_layout.addLayout(address_layout)
        
        # BaudRate
        baud_rate_layout = QHBoxLayout()
        baud_rate_layout.setSpacing(8)
        baud_rate_label = QLabel("波特率：", self)
        baud_rate_label.setStyleSheet(global_style_manager.get_style('file_dialog', 'label'))
        baud_rate_label.setAlignment(Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignRight)
        baud_rate_layout.addWidget(baud_rate_label, 1)
        self.baud_rate_input = CustomComboBox(self)
        baud_rates = ["2400", "4800", "9600", "19200", "38400", "57600", "115200", "230400"]
        self.baud_rate_input.addItems(baud_rates)
        self.baud_rate_input.setCurrentText(str(self.param_data["baudRate"]))
        baud_rate_layout.addWidget(self.baud_rate_input, 2)
        param_layout.addLayout(baud_rate_layout)
        
        # DataBits
        data_bits_layout = QHBoxLayout()
        data_bits_layout.setSpacing(8)
        data_bits_label = QLabel("数据位：", self)
        data_bits_label.setStyleSheet(global_style_manager.get_style('file_dialog', 'label'))
        data_bits_label.setAlignment(Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignRight)
        data_bits_layout.addWidget(data_bits_label, 1)
        self.data_bits_input = CustomComboBox(self)
        data_bits = ["6", "7", "8"]
        self.data_bits_input.addItems(data_bits)
        self.data_bits_input.setCurrentText(str(self.param_data["dataBits"]))
        data_bits_layout.addWidget(self.data_bits_input, 2)
        param_layout.addLayout(data_bits_layout)
        
        # ParityBit
        parity_layout = QHBoxLayout()
        parity_layout.setSpacing(8)
        parity_label = QLabel("校验位：", self)
        parity_label.setStyleSheet(global_style_manager.get_style('file_dialog', 'label'))
        parity_label.setAlignment(Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignRight)
        parity_layout.addWidget(parity_label, 1)
        self.parity_input = CustomComboBox(self)
        self.parity_input.addItems(["None", "Odd", "Even"])
        self.parity_input.setCurrentText(self.param_data["parityBit"])
        parity_layout.addWidget(self.parity_input, 2)
        param_layout.addLayout(parity_layout)
        
        # StopBit
        stop_bit_layout = QHBoxLayout()
        stop_bit_layout.setSpacing(8)
        stop_bit_label = QLabel("停止位：", self)
        stop_bit_label.setStyleSheet(global_style_manager.get_style('file_dialog', 'label'))
        stop_bit_label.setAlignment(Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignRight)
        stop_bit_layout.addWidget(stop_bit_label, 1)
        self.stop_bit_input = CustomComboBox(self)
        stop_bits = ["1", "1.5", "2"]
        self.stop_bit_input.addItems(stop_bits)
        self.stop_bit_input.setCurrentText(str(self.param_data["stopBit"]))
        stop_bit_layout.addWidget(self.stop_bit_input, 2)
        param_layout.addLayout(stop_bit_layout)
        
        self.param_edit_widget.setVisible(False)
        content_layout.addWidget(self.param_edit_widget)
        
        # 创建按钮区域
        button_layout = QHBoxLayout()
        button_layout.setSpacing(15)
        button_layout.setContentsMargins(0, 0, 0, 0)
        
        # 创建取消按钮
        self._cancel_btn = QPushButton("取消", self)
        self._cancel_btn.setStyleSheet(global_style_manager.get_style('file_dialog', 'cancel_button'))
        self._cancel_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self._cancel_btn.clicked.connect(self.on_cancel)
        button_layout.addWidget(self._cancel_btn)
        
        # 创建确认按钮
        self._confirm_btn = QPushButton("确认", self)
        self._confirm_btn.setStyleSheet(global_style_manager.get_style('file_dialog', 'confirm_button'))
        self._confirm_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self._confirm_btn.clicked.connect(self.on_confirm)
        self._confirm_btn.setDefault(True)  # 设置为默认按钮，支持Enter键确认
        button_layout.addWidget(self._confirm_btn)
        
        # 将按钮布局添加到主布局
        content_layout.addLayout(button_layout)
        main_layout.addWidget(content, 1)

    def apply_theme(self) -> None:
        """主题切换后刷新编辑设备弹窗样式。"""
        from PyQt6.QtWidgets import QLabel, QLineEdit

        sm = global_style_manager
        dialog_style = sm.get_style('file_dialog', 'dialog')
        if dialog_style:
            self.setStyleSheet(dialog_style)
        if hasattr(self, '_chrome_header'):
            self._chrome_header.apply_theme()
        title_style = sm.get_style('file_dialog', 'title')
        label_style = sm.get_style('file_dialog', 'label')
        input_style = sm.get_style('file_dialog', 'input')
        hyperlink_style = sm.get_style('file_dialog', 'hyperlink')
        cancel_style = sm.get_style('file_dialog', 'cancel_button')
        confirm_style = sm.get_style('file_dialog', 'confirm_button')
        if title_style and hasattr(self, '_title_label'):
            self._title_label.setStyleSheet(title_style)
        if label_style:
            for label in self.findChildren(QLabel):
                if label in (
                    getattr(self, '_title_label', None),
                    getattr(self, 'devsn_hint_label', None),
                    getattr(self, 'devkey_hint_label', None),
                ):
                    continue
                if label.styleSheet() and (
                    '#e74c3c' in label.styleSheet() or '#27ae60' in label.styleSheet()
                ):
                    continue
                label.setStyleSheet(label_style)
        if input_style:
            for edit in self.findChildren(QLineEdit):
                edit.setStyleSheet(input_style)
        for combo in (
            getattr(self, 'baud_rate_input', None),
            getattr(self, 'data_bits_input', None),
            getattr(self, 'parity_input', None),
            getattr(self, 'stop_bit_input', None),
        ):
            if combo is not None and input_style:
                combo.setStyleSheet(input_style)
        if hyperlink_style and getattr(self, 'more_settings_btn', None):
            self.more_settings_btn.setStyleSheet(hyperlink_style)
        if cancel_style and hasattr(self, '_cancel_btn'):
            self._cancel_btn.setStyleSheet(cancel_style)
        if confirm_style and hasattr(self, '_confirm_btn'):
            self._confirm_btn.setStyleSheet(confirm_style)
    
    def toggle_param_edit(self):
        """切换param编辑界面的显示/隐藏"""
        # 切换可见性
        is_visible = not self.param_edit_widget.isVisible()
        self.param_edit_widget.setVisible(is_visible)
        
        # 更新按钮文本
        if is_visible:
            self.more_settings_btn.setText("收起设置")
        else:
            self.more_settings_btn.setText("更多设置")
        
        # 调整大小并居中
        self.adjustSize()
        self.center_in_parent()
    
    def on_cancel(self):
        """取消按钮点击事件"""
        self.result = False
        self.accept()
    
    def validate_dev_sn(self, text):
        clean_text = text.strip()
        
        if not clean_text:
            # 空输入，隐藏提示语
            self.devsn_hint_label.setText("")
            self.devsn_hint_label.setVisible(False)
            return False
        
        # 显示提示语
        self.devsn_hint_label.setVisible(True)
        
        # 验证是否为20位字母或数字
        if len(clean_text) != 20:
            self.devsn_hint_label.setText(f"长度错误：请输入20位字符，当前{len(clean_text)}位")
            self.devsn_hint_label.setStyleSheet(error_hint_style())
            return False

        if not re.match(r'^[a-zA-Z0-9]{20}$', clean_text):
            self.devsn_hint_label.setText("格式错误：只能包含字母和数字")
            self.devsn_hint_label.setStyleSheet(error_hint_style())
            return False

        # 验证通过
        self.devsn_hint_label.setText("验证通过：格式正确")
        self.devsn_hint_label.setStyleSheet(success_hint_style())
        return True
    
    def validate_dev_key(self, text):
        clean_text = text.strip()
        
        if not clean_text:
            # 空输入，隐藏提示语
            self.devkey_hint_label.setText("")
            self.devkey_hint_label.setVisible(False)
            return True
        
        # 显示提示语
        self.devkey_hint_label.setVisible(True)
        
        # 验证是否为15位字母或数字
        if len(clean_text) != 15:
            self.devkey_hint_label.setText(f"长度错误：请输入15位字符，当前{len(clean_text)}位")
            self.devkey_hint_label.setStyleSheet(error_hint_style())
            return False

        if not re.match(r'^[a-zA-Z0-9]{15}$', clean_text):
            self.devkey_hint_label.setText("格式错误：只能包含字母和数字")
            self.devkey_hint_label.setStyleSheet(error_hint_style())
            return False

        # 验证通过
        self.devkey_hint_label.setText("验证通过：格式正确")
        self.devkey_hint_label.setStyleSheet(success_hint_style())
        return True
    
    def on_confirm(self):
        """确认按钮点击事件"""
        # 获取输入值
        self.new_name = self.name_input.text().strip()
        self.new_dev_key = self.devkey_input.text().strip()
        self.new_dev_sn = self.devsn_input.text().strip()
        
        # 验证设备名称必填
        if not self.new_name:
            # 显示提示信息
            self.devsn_hint_label.setText("设备名称为必填参数，请填写")
            self.devsn_hint_label.setStyleSheet(error_hint_style())
            self.devsn_hint_label.setVisible(True)
            return
        
        # 验证devKey格式（如果填写了devKey）
        if self.new_dev_key and not self.validate_dev_key(self.new_dev_key):
            return
        
        # 验证devSn格式（如果填写了devSn）
        if self.new_dev_sn and not self.validate_dev_sn(self.new_dev_sn):
            return
        
        # 更新param数据
        self.param_data["protocol"] = self.protocol_input.text().strip()
        self.param_data["address"] = self.address_input.text().strip()
        self.param_data["baudRate"] = int(self.baud_rate_input.currentText())
        self.param_data["dataBits"] = int(self.data_bits_input.currentText())
        self.param_data["parityBit"] = self.parity_input.currentText()
        # 停止位类型转换：1和2为整数，1.5为浮点数
        stop_bit_value = self.stop_bit_input.currentText()
        if stop_bit_value in ["1", "2"]:
            self.param_data["stopBit"] = int(stop_bit_value)
        else:
            self.param_data["stopBit"] = float(stop_bit_value)
        self.param_data["port"] = self.port_input.text().strip()
        
        # 隐藏提示信息
        self.devsn_hint_label.setVisible(False)
        
        self.result = True
        self.accept()
    
    @staticmethod
    def show_edit_dialog(parent=None, current_name="", current_dev_key="", current_dev_sn="", current_param=None, title="编辑文件信息"):
        """
        静态方法，显示编辑弹窗
        
        参数:
            parent: 父窗口
            current_name: 当前设备名称
            current_dev_key: 当前devKey
            current_dev_sn: 当前devSn
            current_param: 当前param数据
            title: 弹窗标题
            
        返回值:
            tuple: (bool, str, str, str, dict) - (是否确认, 新设备名称, 新devKey, 新devSn, param数据)
        """
        dialog = EditFileDialog(parent, current_name, current_dev_key, current_dev_sn, current_param, title)
        dialog.exec()
        return dialog.result, dialog.new_name, dialog.new_dev_key, dialog.new_dev_sn, dialog.param_data
