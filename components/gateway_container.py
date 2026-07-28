from html import escape
import re

from PyQt6.QtWidgets import (
    QVBoxLayout, QHBoxLayout, QPushButton, QLabel,
    QTextEdit, QSizePolicy, QWidget, QFrame,
)
from PyQt6.QtCore import Qt, QSize
from PyQt6.QtGui import QIcon, QShowEvent
from components.form_widget import FormWidget
from components.toggle_switch import ToggleSwitch
from components.mqtt.mqtt_action_button import MqttActionButton

from components.confirm_dialog import ConfirmDialog
from components.gateway import (
    GatewayRegisterSignal,
    GatewayRegisterTask,
    GatewayAutoDiscoverTask,
    GatewayConfigManager,
)
from components.gateway.edge_auto_discover import (
    DEFAULT_MODEL,
    GATEWAY_MODEL_OPTIONS,
    GATEWAY_PLATFORM_ADDRESS_OPTIONS,
    manual_register_credentials_complete,
)
from components.dialogs.base_dialog import ModalDialog
from components.dialogs.dialog_chrome import install_dialog_chrome
from utils.style_manager import global_style_manager
from utils.logger import global_logger
from utils.theme_palette import gateway_result_html_colors

class GatewayContainer(ModalDialog):
    """
    网关容器弹窗，用于显示和管理网关连接配置
    - 包含DeviceKey、ProductKey、ProdSecret、平台地址输入框
    - 包含连接按钮
    """

    _TOOLTIP_SYNC_CONFIG = (
        "同步配置\n"
        "• 点击右侧按钮，将下方连接详情解析后写入当前页签 MQTT 配置\n"
        "• 可同步：host→服务器、port、username、password、ReportTopic→主题、SetTopic→订阅主题\n"
        "• 同步前会二次确认，成功后关闭本窗口\n"
        "• 左侧「同步云端」开关控制连接后是否自动创建网关.db 等资源，与本按钮无关"
    )

    def __init__(self, parent=None):
        """
        初始化网关容器弹窗
        
        Args:
            parent: 父窗口
        """
        super().__init__(parent)
        self._parent_widget = parent
        
        # 设置弹窗标题
        self.setWindowTitle("网关注册认证")
        
        # 设置弹窗大小
        self.setFixedSize(550, 650)
        
        # 设置弹窗为模态
        self.setModal(True)
        
        self.center_in_parent()
        
        # 设置弹窗样式
        self.setStyleSheet(global_style_manager.get_style('window', 'gateway_container'))
        
        # 初始化异步任务相关
        from utils.async_task import global_task_manager
        self.task_manager = global_task_manager
        self.register_signal = GatewayRegisterSignal()
        self.register_signal.register_result.connect(self.on_register_result)
        self._connect_tab = 'manual'
        
        # 初始化管理器
        self.config_manager = GatewayConfigManager(self)
        
        # 初始化表单控件
        self.form_widget = FormWidget(self)
        self.auto_form_widget = FormWidget(self)
        self.form_widget.configure_gateway_layout()
        self.auto_form_widget.configure_gateway_layout()
        
        # 初始化布局
        self.init_layout()
        
        self.init_form_fields()
        
        self.load_cached_config()
        
        self.finished.connect(self.on_dialog_finished)

    def showEvent(self, event: QShowEvent):
        """弹窗显示时从当前页签配置刷新 Gateway SN 与同步开关。"""
        self.apply_theme()
        super().showEvent(event)
        self.update_gateway_sn()

    def apply_theme(self) -> None:
        """主题切换后刷新弹窗各区域样式。"""
        try:
            sm = global_style_manager
            self.setStyleSheet(sm.get_style('window', 'gateway_container'))
            self.invalidate_rounded_shell()
            if hasattr(self, '_chrome_header'):
                self._chrome_header.apply_theme()
            section_bg = "background: transparent;"
            self.title_label.setStyleSheet(sm.get_style('gateway_dialog', 'dialog_title'))
            self._update_tab_button_styles(getattr(self, '_connect_tab', 'manual'))
            self.cancel_btn.setStyleSheet(sm.get_style('gateway_dialog', 'btn_link'))
            if hasattr(self, 'close_btn') and self.close_btn:
                from components.dialogs.dialog_chrome import apply_gateway_close_button_theme

                apply_gateway_close_button_theme(self.close_btn)
            self.display_area.setStyleSheet(sm.get_style('gateway_dialog', 'result_panel'))
            self.top_container.setStyleSheet(sm.get_style('gateway_dialog', 'result_top_bar'))
            self.sync_button.setStyleSheet(sm.get_style('gateway_dialog', 'sync_icon_btn'))
            from utils.path_manager import global_path_manager
            from utils.theme_palette import is_app_dark
            icon_name = "Synchronize_dark.svg" if is_app_dark() is False else "Synchronize.svg"
            self.sync_button.setIcon(QIcon(global_path_manager.get_icon_path(icon_name)))
            self.sync_config_hint.setStyleSheet(sm.get_style('gateway_dialog', 'sync_hint_icon'))
            self.result_text.setStyleSheet(sm.get_style('gateway_dialog', 'result_text'))
            for container in (
                self.title_button_container,
                self.form_container,
                self.manual_form_container,
                self.auto_form_container,
                self.button_container,
                self.display_container,
            ):
                if container is not None:
                    container.setStyleSheet(section_bg)
            if self.form_widget:
                self.form_widget.setStyleSheet(section_bg)
            if self.auto_form_widget:
                self.auto_form_widget.setStyleSheet(section_bg)
            if self.form_widget:
                self.form_widget.apply_theme()
            if self.auto_form_widget:
                self.auto_form_widget.apply_theme()
            plain = self.result_text.toPlainText()
            if plain.strip():
                self._set_result_display(plain)
        except Exception:
            from utils.logger import global_logger
            global_logger.exception("刷新网关弹窗主题失败")
    
    def init_layout(self):
        """
        初始化网关容器布局
        """
        # 创建垂直布局
        self.layout = QVBoxLayout(self)# 设置垂直布局的间距和边距
        self.layout.setSpacing(15)
        self.layout.setContentsMargins(0, 0, 0, 15)
        install_dialog_chrome(self, self.layout, "网关注册认证")
        
        # 创建标题和按钮的水平布局容器
        self.title_button_container = QWidget(self)
        title_button_layout = QHBoxLayout(self.title_button_container)
        title_button_layout.setContentsMargins(15, 12, 15, 0)  # 左右边距为15，上边距12
        title_button_layout.setSpacing(0)  # 控件之间的间距
        
        # 添加主题标签
        self.title_label = QLabel("网关注册认证")
        self.title_label.setStyleSheet(
            global_style_manager.get_style('gateway_dialog', 'dialog_title')
        )
        # 将标题标签添加到水平布局，垂直居中对齐
        title_button_layout.addWidget(self.title_label, 0, Qt.AlignmentFlag.AlignVCenter)
        
        # 添加拉伸空间，使按钮居中
        title_button_layout.addStretch()
        
        self.manual_connect_btn = QPushButton("手动连接")
        self.manual_connect_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        
        self.auto_connect_btn = QPushButton("自动连接")
        self.auto_connect_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self._update_tab_button_styles('manual')
        
        # 添加按钮到水平布局，垂直居中对齐
        title_button_layout.addWidget(self.manual_connect_btn, 0, Qt.AlignmentFlag.AlignVCenter)
        title_button_layout.addWidget(self.auto_connect_btn, 0, Qt.AlignmentFlag.AlignVCenter)
        
        # 添加拉伸空间
        title_button_layout.addStretch()
        
        # 添加关闭按钮（图标按钮）
        from components.dialogs.dialog_chrome import make_gateway_close_button

        self.close_btn = make_gateway_close_button(self.reject, parent=self)
        title_button_layout.addWidget(self.close_btn, 0, Qt.AlignmentFlag.AlignVCenter)
        
        # 将标题按钮容器添加到主布局
        self.layout.addWidget(self.title_button_container)
        
        # 创建表单容器
        self.form_container = QWidget(self)
        form_container_layout = QVBoxLayout(self.form_container)
        form_container_layout.setContentsMargins(15, 0, 15, 0)  # 左右边距为15
        form_container_layout.setSpacing(0)
        
        # 创建手动连接表单容器
        self.manual_form_container = QWidget(self.form_container)
        manual_form_layout = QVBoxLayout(self.manual_form_container)
        manual_form_layout.setSpacing(12)
        manual_form_layout.setContentsMargins(0, 0, 0, 0)
        # 将手动连接表单添加到容器
        manual_form_layout.addWidget(self.form_widget)
        
        # 创建自动连接表单容器
        self.auto_form_container = QWidget(self.form_container)
        auto_form_layout = QVBoxLayout(self.auto_form_container)
        auto_form_layout.setSpacing(12)
        auto_form_layout.setContentsMargins(0, 0, 0, 0)
        # 将自动连接表单添加到容器
        auto_form_layout.addWidget(self.auto_form_widget)
        
        # 添加表单容器到布局
        form_container_layout.addWidget(self.manual_form_container)
        form_container_layout.addWidget(self.auto_form_container)
        
        # 默认显示手动连接表单，隐藏自动连接表单
        self.manual_form_container.show()
        self.auto_form_container.hide()
        
        # 将表单容器添加到主布局
        self.layout.addWidget(self.form_container)
        
        # 连接按钮点击事件
        self.manual_connect_btn.clicked.connect(self.on_manual_connect_clicked)
        self.auto_connect_btn.clicked.connect(self.on_auto_connect_clicked)
        
        # 创建按钮容器，用于控制按钮的左右边距
        self.button_container = QWidget(self)
        button_container_layout = QHBoxLayout(self.button_container)
        button_container_layout.setContentsMargins(15, 0, 15, 0)  # 按钮左右边距为15
        button_container_layout.setSpacing(10)
        
        self.cancel_btn = QPushButton("取消")
        self.cancel_btn.setFixedHeight(38)
        self.cancel_btn.setStyleSheet(
            global_style_manager.get_style('gateway_dialog', 'btn_link')
        )
        self.cancel_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.cancel_btn.clicked.connect(self.reject)
        
        self.activate_btn = MqttActionButton(
            self,
            text="激活",
            icon_path="creatives/Connect.svg",
            variant="primary",
        )
        
        # 激活按钮点击事件
        self.activate_btn.clicked.connect(self.on_activate_clicked)
        
        # 将按钮添加到按钮容器，取消按钮在左，激活按钮在右
        button_container_layout.addStretch()  # 添加拉伸空间，使按钮靠右
        button_container_layout.addWidget(self.cancel_btn)
        button_container_layout.addWidget(self.activate_btn)
        
        # 将按钮容器添加到主布局
        self.layout.addWidget(self.button_container)
        
        # 创建展示区域容器，用于控制左右边距为6px
        self.display_container = QWidget(self)
        display_container_layout = QVBoxLayout(self.display_container)
        display_container_layout.setContentsMargins(6, 0, 6, 0)  # 左右间距为6px，上下间距为0px
        display_container_layout.setSpacing(0)
        
        # 创建展示区域
        self.display_area = QWidget(self.display_container)
        self.display_area.setObjectName("GatewayResultPanel")
        # 设置大小策略，使其能够垂直扩展
        self.display_area.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)
        self.display_area.setStyleSheet(
            global_style_manager.get_style('gateway_dialog', 'result_panel')
        )
        
        # 创建垂直布局用于展示区域
        display_area_layout = QVBoxLayout(self.display_area)
        display_area_layout.setContentsMargins(0, 0, 0, 0)  # 上下左右间距为0px
        display_area_layout.setSpacing(10)
        
        self.top_container = QWidget(self.display_area)
        self.top_container.setObjectName('GatewayResultTopBar')
        self.top_container.setStyleSheet(
            global_style_manager.get_style('gateway_dialog', 'result_top_bar')
        )
        top_layout = QHBoxLayout(self.top_container)
        top_layout.setContentsMargins(12, 8, 12, 8)
        top_layout.setSpacing(10)
        
        self.sync_cloud_label = QLabel("同步云端")
        self.sync_cloud_label.setObjectName('GatewaySyncLabel')
        
        # 添加开关按钮
        self.sync_cloud_switch = ToggleSwitch(self.top_container)
        # 连接开关状态变化信号
        self.sync_cloud_switch.state_changed.connect(self.on_sync_switch_changed)
        
        # 创建同步图标按钮
        self.sync_button = QPushButton(self.top_container)
        self.sync_button.setObjectName('GatewaySyncIconBtn')
        self.sync_button.setFixedSize(32, 32)
        from utils.path_manager import global_path_manager
        from utils.theme_palette import is_app_dark
        icon_name = "Synchronize_dark.svg" if is_app_dark() is False else "Synchronize.svg"
        icon_path = global_path_manager.get_icon_path(icon_name)
        self.sync_button.setIcon(QIcon(icon_path))
        self.sync_button.setIconSize(QSize(18, 18))
        self.sync_button.setStyleSheet(
            global_style_manager.get_style('gateway_dialog', 'sync_icon_btn')
        )
        self.sync_button.setCursor(Qt.CursorShape.PointingHandCursor)
        self.sync_button.setToolTip("将下方连接详情同步到当前页签 MQTT 配置")

        self.sync_config_label = QLabel("同步配置", self.top_container)
        self.sync_config_label.setObjectName("GatewaySyncConfigLabel")

        self.sync_config_hint = self._create_hint_icon(self._TOOLTIP_SYNC_CONFIG)

        top_layout.addWidget(self.sync_cloud_label, 0, Qt.AlignmentFlag.AlignVCenter)
        top_layout.addWidget(self.sync_cloud_switch, 0, Qt.AlignmentFlag.AlignVCenter)
        top_layout.addStretch()
        top_layout.addWidget(self.sync_config_label, 0, Qt.AlignmentFlag.AlignVCenter)
        top_layout.addWidget(self.sync_config_hint, 0, Qt.AlignmentFlag.AlignVCenter)
        top_layout.addWidget(self.sync_button, 0, Qt.AlignmentFlag.AlignVCenter)
        
        # 连接同步按钮点击事件
        self.sync_button.clicked.connect(self.on_sync_clicked)
        
        # 添加顶部容器到展示区域布局
        display_area_layout.addWidget(self.top_container)
        
        # 创建文本编辑组件用于显示解密结果
        self.result_text = QTextEdit(self.display_area)
        self.result_text.setObjectName('GatewayResultText')
        self.result_text.setReadOnly(True)
        self.result_text.setFrameShape(QFrame.Shape.NoFrame)
        self.result_text.setStyleSheet(
            global_style_manager.get_style('gateway_dialog', 'result_text')
        )
        from components.scrollbar_helper import install_custom_scrollbars

        install_custom_scrollbars(self.result_text)
        # 设置大小策略，使其能够垂直扩展
        self.result_text.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)
        
        # 直接将QTextEdit添加到展示区域布局
        display_area_layout.addWidget(self.result_text, 1)
        
        # 添加展示区域到容器布局
        display_container_layout.addWidget(self.display_area)
        
        # 添加展示区域容器到主布局，并设置拉伸权重，使其占据更多空间
        self.layout.addWidget(self.display_container, 1)
    
    def _create_hint_icon(self, tooltip: str) -> QPushButton:
        btn = QPushButton("?", self)
        btn.setObjectName("GatewaySyncConfigHintIcon")
        btn.setFlat(True)
        btn.setFixedSize(14, 14)
        btn.setCursor(Qt.CursorShape.PointingHandCursor)
        btn.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        btn.setToolTip(tooltip)
        btn.setStyleSheet(
            global_style_manager.get_style('gateway_dialog', 'sync_hint_icon')
        )
        return btn

    def _tab_btn_style(self, active: bool, tl: int, bl: int, tr: int, br: int) -> str:
        base = global_style_manager.get_style(
            'gateway_dialog', 'tab_active' if active else 'tab_inactive'
        )
        return base + (
            f"\nQPushButton {{ border-top-left-radius: {tl}px;"
            f" border-bottom-left-radius: {bl}px;"
            f" border-top-right-radius: {tr}px;"
            f" border-bottom-right-radius: {br}px; }}"
        )

    def _update_tab_button_styles(self, active_button):
        """更新手动/自动连接 Tab 按钮样式。"""
        if active_button == 'manual':
            self.manual_connect_btn.setStyleSheet(self._tab_btn_style(True, 8, 8, 0, 0))
            self.auto_connect_btn.setStyleSheet(self._tab_btn_style(False, 0, 0, 8, 8))
        else:
            self.manual_connect_btn.setStyleSheet(self._tab_btn_style(False, 8, 8, 0, 0))
            self.auto_connect_btn.setStyleSheet(self._tab_btn_style(True, 0, 0, 8, 8))

    def _format_result_html(self, plain_text: str) -> str:
        """将连接详情格式化为易读的键值 HTML（不改变底层纯文本存储）。"""
        if not plain_text or not plain_text.strip():
            return ''
        colors = gateway_result_html_colors()
        lines = []
        for raw_line in plain_text.strip().split('\n'):
            line = raw_line.strip()
            if not line:
                continue
            sep = '：' if '：' in line else (':' if ':' in line else None)
            if sep:
                key, val = line.split(sep, 1)
                lines.append(
                    '<div style="margin:0 0 6px 0;">'
                    f'<span style="color:{colors["key"]};font-weight:600;">{escape(key.strip())}</span>'
                    f'<span style="color:{colors["sep"]};">{sep}</span>'
                    f'<span style="color:{colors["val"]};">{escape(val.strip())}</span>'
                    '</div>'
                )
            else:
                lines.append(
                    f'<div style="color:{colors["plain"]};">{escape(line)}</div>'
                )
        body = ''.join(lines)
        return (
            '<div style="font-family:Consolas,\'Cascadia Mono\',monospace;'
            'font-size:13px;line-height:1.55;">'
            f'{body}</div>'
        )

    def _set_result_display(self, plain_text: str):
        """设置下方连接详情展示（HTML 增强可读性）。"""
        if plain_text:
            self.result_text.setHtml(self._format_result_html(plain_text))
        else:
            self.result_text.clear()
    
    def _sync_platform_address_to(self, target_form) -> None:
        """将另一套表单当前平台地址同步到目标表单（Tab 切换时保持一致）。"""
        source = (
            self.form_widget
            if target_form is self.auto_form_widget
            else self.auto_form_widget
        )
        address = source.get_value('platform_address')
        if address:
            target_form.set_value('platform_address', address)

    def _apply_connect_tab(self, tab: str):
        """切换手动/自动连接 Tab 并更新表单可见性与样式。"""
        next_tab = 'auto' if tab == 'auto' else 'manual'
        if next_tab == 'auto':
            self._sync_platform_address_to(self.auto_form_widget)
            self._connect_tab = 'auto'
            self.auto_form_container.show()
            self.manual_form_container.hide()
            self._update_tab_button_styles('auto')
            self.update_gateway_sn()
            cached_config = self.config_manager.load_config() or {}
            if cached_config.get('gateway_model') in GATEWAY_MODEL_OPTIONS:
                self.auto_form_widget.set_value(
                    'gateway_model', cached_config['gateway_model']
                )
        else:
            self._sync_platform_address_to(self.form_widget)
            self._connect_tab = 'manual'
            self.manual_form_container.show()
            self.auto_form_container.hide()
            self._update_tab_button_styles('manual')

    def on_manual_connect_clicked(self):
        """手动连接 Tab 切换。"""
        self._apply_connect_tab('manual')
        self.save_config()

    def on_auto_connect_clicked(self):
        """自动连接 Tab 切换。"""
        self._apply_connect_tab('auto')
        self.save_config()
    
    def init_form_fields(self):
        """
        初始化表单字段
        """
        # 手动连接表单字段
        # 添加DeviceKey输入框
        self.form_widget.add_field(
            field_name='device_key',
            field_type='line_edit',
            label_text='DeviceKey',
            required=True,
            placeholder='请输入DeviceKey'
        )
        
        # 添加ProductKey输入框
        self.form_widget.add_field(
            field_name='product_key',
            field_type='line_edit',
            label_text='ProductKey',
            required=True,
            placeholder='请输入ProductKey'
        )
        
        # 添加ProdSecret输入框（非脱敏显示）
        self.form_widget.add_field(
            field_name='prod_secret',
            field_type='line_edit',
            label_text='ProdSecret',
            required=True,
            placeholder='请输入ProdSecret',
            password=False
        )
        
        # 添加平台地址输入框
        self.form_widget.add_field(
            field_name='platform_address',
            field_type='combo_box',
            label_text='平台地址',
            required=True,
            editable=True,
            placeholder='请输入平台地址',
            options=GATEWAY_PLATFORM_ADDRESS_OPTIONS,
        )
        
        # 自动连接表单字段
        # 添加gateway_sn展示字段（双击或右侧按钮复制，左侧按钮编辑）
        self.auto_form_widget.add_field(
            field_name='gateway_sn',
            field_type='copyable_line_edit',
            label_text='Gateway SN',
            required=False,
            placeholder='自动获取网关SN',
            readonly=True,
            show_edit_button=True,
        )
        gateway_sn_field = self.auto_form_widget.fields.get('gateway_sn')
        if gateway_sn_field is not None:
            gateway_sn_field.copied.connect(self._on_gateway_sn_copied)
            gateway_sn_field.editCommitted.connect(self._on_gateway_sn_edit_committed)

        self.auto_form_widget.add_field(
            field_name='gateway_model',
            field_type='combo_box',
            label_text='Model',
            required=True,
            editable=False,
            options=list(GATEWAY_MODEL_OPTIONS),
            initial_value=DEFAULT_MODEL,
        )
        
        # 添加平台地址输入框
        self.auto_form_widget.add_field(
            field_name='platform_address',
            field_type='combo_box',
            label_text='平台地址',
            required=True,
            editable=True,
            placeholder='请输入平台地址',
            options=GATEWAY_PLATFORM_ADDRESS_OPTIONS,
        )
    
    def on_activate_clicked(self):
        """
        激活按钮：手动 Tab 或已有完整三要素时走 register/triadAuth；
        仅自动 Tab 且缺少三要素时才调用 edge/autoDiscover（非自组网）。
        """
        manual_values = self.form_widget.get_all_values()

        if self._connect_tab == 'manual':
            self._start_manual_register_task(manual_values)
            return

        if manual_register_credentials_complete(manual_values):
            global_logger.info(
                "激活（自动连接）：已缓存完整 DeviceKey/ProductKey/ProdSecret，"
                "但用户选择自动连接tab，继续执行自动发现流程"
            )

        auto_form_values = self.auto_form_widget.get_all_values()
        platform_address = (auto_form_values.get('platform_address') or '').strip()
        dev_sn = (auto_form_values.get('gateway_sn') or '').strip()
        gateway_model = (auto_form_values.get('gateway_model') or DEFAULT_MODEL).strip()
        if not dev_sn:
            dev_sn = (self.config_manager.get_current_tab_gateway_sn() or '').strip()

        if not platform_address or not dev_sn:
            ConfirmDialog.show_warning(
                self,
                "警告",
                "请填写平台地址，并确保当前页签已配置 Gateway SN！",
            )
            return

        if gateway_model not in GATEWAY_MODEL_OPTIONS:
            ConfirmDialog.show_warning(self, "警告", "请选择有效的网关 Model！")
            return

        self.activate_btn.set_loading(True, loading_text='发现中')

        global_logger.info(
            f"激活（自动发现）：devSn={dev_sn}, model={gateway_model}, "
            f"PlatformAddress={platform_address}"
        )

        auto_discover_task = GatewayAutoDiscoverTask(
            self.register_signal,
            dev_sn,
            platform_address,
            gateway_model,
        )
        self.task_manager.submit_task(auto_discover_task)

    def _start_manual_register_task(
        self,
        credentials: dict,
        loading_text: str = '激活中',
    ):
        """提交手动连接 register + triadAuth 异步任务。"""
        device_key = (credentials.get('device_key') or '').strip()
        product_key = (credentials.get('product_key') or '').strip()
        prod_secret = (credentials.get('prod_secret') or '').strip()
        platform_address = (credentials.get('platform_address') or '').strip()

        if not all([device_key, product_key, prod_secret, platform_address]):
            ConfirmDialog.show_warning(self, "警告", "请填写完整的网关信息！")
            return

        self.activate_btn.set_loading(True, loading_text=loading_text)
        print(
            f"开始激活网关：DeviceKey={device_key}, ProductKey={product_key}, "
            f"PlatformAddress={platform_address}"
        )
        self.task_manager.submit_task(
            GatewayRegisterTask(
                self.register_signal,
                device_key,
                product_key,
                prod_secret,
                platform_address,
            )
        )
    
    def on_register_result(self, success, message, display_content, prefill=None):
        """
        处理网关注册异步任务结果
        
        Args:
            success (bool): 注册是否成功
            message (str): 结果消息
            display_content (str): 要显示的内容
            prefill (dict): 自动发现成功后写入手动表单并链式注册的字段
        """
        prefill = prefill or {}

        if success and prefill:
            self.set_form_values(prefill)
            if display_content:
                self._set_result_display(display_content)
            self._start_manual_register_task(prefill, loading_text='注册认证中')
            return

        self.activate_btn.set_loading(False)
        
        dialog_message = (message or "").strip()
        if len(dialog_message) > 500:
            dialog_message = dialog_message[:500] + "..."

        if success:
            ConfirmDialog.show_info(self, "认证注册成功", dialog_message or "认证注册成功")
        else:
            ConfirmDialog.show_error(
                self,
                "认证注册失败",
                dialog_message or "认证注册失败：请检查设备信息和平台地址后重试。",
            )

        if display_content:
            self._set_result_display(display_content)
            self.save_config()
        elif success:
            self._set_result_display("")
        
        # 打印结果
        print(f"网关注册结果：{'成功' if success else '失败'} - {message}")
    
    def get_form_values(self):
        """
        获取表单所有字段的值
        
        Returns:
            dict: 包含所有字段名和值的字典
        """
        return self.form_widget.get_all_values()
    
    def set_form_values(self, values):
        """
        设置表单字段的值
        
        Args:
            values: 包含字段名和值的字典
        """
        for field_name, value in values.items():
            self.form_widget.set_value(field_name, value)
    
    def load_cached_config(self):
        """
        加载缓存的配置和展示内容
        同时读取当前页签的同步开关状态
        """
        try:
            # 从配置文件加载缓存的配置
            cached_config = self.config_manager.load_config()
            
            # 如果有缓存的配置，设置展示内容和表单值
            if cached_config:
                connect_tab = cached_config.pop('connect_tab', 'manual')
                if connect_tab not in ('manual', 'auto'):
                    connect_tab = 'manual'
                if connect_tab == 'auto' and manual_register_credentials_complete(cached_config):
                    connect_tab = 'manual'
                    global_logger.info(
                        "网关配置已含完整注册三要素，默认打开「手动连接」页签"
                    )

                display_content = cached_config.pop('display_content', '')
                if display_content:
                    self._set_result_display(display_content)

                self.set_form_values(cached_config)
                if cached_config.get('platform_address'):
                    self.auto_form_widget.set_value(
                        'platform_address', cached_config['platform_address']
                    )
                if cached_config.get('gateway_model') in GATEWAY_MODEL_OPTIONS:
                    self.auto_form_widget.set_value(
                        'gateway_model', cached_config['gateway_model']
                    )

                self._apply_connect_tab(connect_tab)
                print(f"加载缓存的配置: 加载展示内容和表单值，连接 Tab={connect_tab}")
            
            # 读取并设置当前页签的同步开关状态
            sync_state = self.config_manager.get_current_tab_sync_state()
            self.sync_cloud_switch.is_on = sync_state
        except Exception as e:
            print(f"加载缓存配置或同步开关状态失败: {str(e)}")
    
    def save_config(self):
        """
        保存表单配置和展示内容到缓存
        不保存默认值（空值）的字段
        """
        try:
            form_values = self.get_form_values()
            auto_values = self.auto_form_widget.get_all_values()
            connect_tab = getattr(self, '_connect_tab', 'manual')
            # 平台地址以当前可见 Tab 为准，避免自动表单旧值覆盖手动修改
            if connect_tab == 'auto':
                address = auto_values.get('platform_address')
                if address:
                    form_values['platform_address'] = address
            # gateway_model 仅存在于自动表单
            if auto_values.get('gateway_model'):
                form_values['gateway_model'] = auto_values['gateway_model']

            form_values['connect_tab'] = connect_tab
            
            # 获取展示内容
            display_content = self.result_text.toPlainText()
            
            # 保存配置到文件
            self.config_manager.save_config(form_values, display_content)
        except Exception as e:
            print(f"保存配置失败: {str(e)}")
    
    def parse_display_content(self, content):
        """
        解析展示区域的内容，提取需要同步的字段值
        
        Args:
            content (str): 展示区域的文本内容
            
        Returns:
            dict: 包含解析出的字段值的字典
        """
        fields = {}
        lines = content.strip().split('\n')
        
        for line in lines:
            line = line.strip()
            if '：' in line:
                key, value = line.split('：', 1)
                key = key.strip()
                value = value.strip()
                
                # 映射字段名
                if key == 'username':
                    fields['username'] = value
                elif key == 'host':
                    fields['server'] = value
                elif key == 'port':
                    fields['port'] = value
                elif key == 'password':
                    fields['password'] = value
                elif key == 'ReportTopic':
                    fields['topic'] = value
                elif key == 'SetTopic':
                    fields['sub_topics'] = value
        
        return fields
    
    def update_gateway_sn(self):
        """
        更新自动连接表单中的gateway_sn字段
        
        该方法会获取当前活动页签的gateway_sn并更新到自动连接表单中
        同时读取并设置当前页签的同步开关状态
        """
        try:
            # 检查自动连接表单容器是否存在
            if not self.auto_form_container:
                return
            
            gateway_sn = self.config_manager.get_current_tab_gateway_sn()

            if 'gateway_sn' in self.auto_form_widget.fields:
                field = self.auto_form_widget.fields['gateway_sn']
                field.setText(gateway_sn or '')
                field.setPlaceholderText('自动获取网关SN')
            
            # 读取并设置当前页签的同步开关状态（无论当前显示的是哪个表单）
            sync_state = self.config_manager.get_current_tab_sync_state()
            self.sync_cloud_switch.is_on = sync_state
        except Exception as e:
            print(f"更新gateway_sn或同步开关状态失败：{str(e)}")
    
    def on_dialog_finished(self, result):
        """
        弹窗关闭事件处理
        
        Args:
            result: 关闭结果
        """
        # 保存配置
        self.save_config()
        # 清理资源
        self.cleanup()

    def _on_gateway_sn_copied(self, _text: str = '') -> None:
        tooltip = self._get_tooltip()
        if tooltip:
            tooltip.show_tooltip('已复制 Gateway SN', status='success')

    @staticmethod
    def _validate_gateway_sn(text: str) -> tuple[bool, str]:
        clean_text = (text or '').strip()
        if not clean_text:
            return False, 'Gateway SN 不能为空'
        if len(clean_text) != 20:
            return False, f'长度错误：请输入 20 位字符，当前 {len(clean_text)} 位'
        if not re.match(r'^[a-zA-Z0-9]{20}$', clean_text):
            return False, '格式错误：只能包含字母和数字'
        return True, ''

    def _on_gateway_sn_edit_committed(self, new_sn: str) -> None:
        valid, message = self._validate_gateway_sn(new_sn)
        gateway_sn_field = self.auto_form_widget.fields.get('gateway_sn')

        if not valid:
            ConfirmDialog.show_warning(self, '警告', message)
            if gateway_sn_field is not None:
                gateway_sn_field.enter_edit_mode()
            return

        current_sn = (self.config_manager.get_current_tab_gateway_sn() or '').strip()
        if new_sn == current_sn:
            return

        if not self.config_manager.save_current_tab_gateway_sn(new_sn):
            ConfirmDialog.show_warning(self, '警告', 'Gateway SN 保存失败，请重试')
            if gateway_sn_field is not None:
                gateway_sn_field.setText(current_sn)
            return

        tooltip = self._get_tooltip()
        if tooltip:
            tooltip.show_tooltip('Gateway SN 已保存', status='success')

    def _get_tooltip(self):
        from utils.app_tooltip import resolve_tooltip
        return resolve_tooltip(self)

    def cleanup(self):
        """
        清理资源
        """
        try:
            # 断开信号连接
            if self.register_signal:
                try:
                    self.register_signal.register_result.disconnect(self.on_register_result)
                except TypeError:
                    pass
                self.register_signal = None
            
            # 清理管理器
            self.config_manager = None
            
            # 清理引用
            self._parent_widget = None
            self.form_widget = None
            self.auto_form_widget = None
            self.tooltip_ref = None
        except Exception as e:
            print(f"清理资源失败: {e}")

    def on_sync_switch_changed(self, is_on):
        """
        同步开关状态变化处理
        
        Args:
            is_on (bool): 开关状态
        """
        # 保存同步开关状态
        self.config_manager.save_current_tab_sync_state(is_on)
    
    def on_sync_clicked(self):
        try:
            display_content = self.result_text.toPlainText()
            if not display_content:
                tooltip = self._get_tooltip()
                if tooltip:
                    tooltip.show_tooltip("展示区域无内容，无法同步！", status="warning")
                return
            
            fields = self.parse_display_content(display_content)
            if not fields:
                tooltip = self._get_tooltip()
                if tooltip:
                    tooltip.show_tooltip("展示区域内容格式不正确，无法解析！", status="error")
                return
            
            main_window = self._parent_widget
            if not main_window:
                tooltip = self._get_tooltip()
                if tooltip:
                    tooltip.show_tooltip("无法获取主窗口！", status="error")
                return
            
            from utils.tab_helper import get_active_tab_manager, get_active_tab_title
            tab_manager = get_active_tab_manager(main_window)
            
            if not tab_manager:
                tooltip = self._get_tooltip()
                if tooltip:
                    tooltip.show_tooltip("无法获取页签管理器！", status="error")
                return
            
            current_tab_title = get_active_tab_title(tab_manager)
            if not current_tab_title:
                tooltip = self._get_tooltip()
                if tooltip:
                    tooltip.show_tooltip("无法获取当前页签标题！", status="error")
                return
            
            from components.confirm_dialog import ConfirmDialog
            confirmed = ConfirmDialog.show_confirm(
                self,
                "确认同步",
                f"确定要将展示区域的字段值同步到当前页签 '{current_tab_title}' 的MQTT配置中吗？"
            )
            
            if not confirmed:
                return
            
            mqtt_config_form = None
            for page_data in tab_manager.tab_pages:
                if page_data.get('title') == current_tab_title and 'mqtt_form' in page_data:
                    mqtt_config_form = page_data['mqtt_form']
                    break
            
            if not mqtt_config_form:
                tooltip = self._get_tooltip()
                if tooltip:
                    tooltip.show_tooltip("无法获取当前页签的MQTT配置表单！", status="error")
                return
            
            if 'name' not in fields:
                fields['name'] = current_tab_title
            
            for field_name, value in fields.items():
                mqtt_config_form.form_widget.set_value(field_name, value)
            
            tooltip = self._get_tooltip()
            if tooltip:
                tooltip.show_tooltip("同步到MQTT配置成功！", status="success")
            
            try:
                self.accept()
            except Exception as e:
                error_msg = f"关闭网关容器失败：{str(e)}"
                global_logger.error(error_msg, exc_info=True)
            
        except Exception as e:
            error_msg = f"同步到MQTT配置失败：{str(e)}"
            global_logger.error(error_msg, exc_info=True)
            tooltip = self._get_tooltip()
            if tooltip:
                tooltip.show_tooltip(error_msg, status="error")
