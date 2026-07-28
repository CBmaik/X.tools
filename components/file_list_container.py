from PyQt6.QtWidgets import QWidget, QHBoxLayout, QPushButton, QLineEdit
from PyQt6.QtCore import Qt, QEvent, pyqtSignal
from PyQt6.QtGui import QCursor

from components.common.icon_button import IconButton
from components.common.inline_search_field import (
    refresh_inline_search_field,
    setup_inline_search_field,
)
from components.common_menu import CommonMenu
from utils.left_container.layout_constants import LEFT_MARGIN_H
from utils.qt_font_utils import ensure_positive_point_size
from utils.theme_palette import surface_device_list
from utils.theme_styles import (
    apply_themed_style,
    device_toolbar_icon_stylesheet,
)


class FileListContainer(QWidget):
    """文件列表功能容器，包含搜索框、三个点菜单和新增按钮"""
    
    search_text_changed = pyqtSignal(str)
    
    def __init__(
        self,
        parent=None,
        on_add_file_clicked=None,
        on_export_file_clicked=None,
        on_import_file_clicked=None,
        on_batch_update_points_clicked=None,
        on_search=None,
        on_send_toggle=None,
    ):
        super().__init__(parent)
        self.on_add_file_clicked = on_add_file_clicked
        self.on_export_file_clicked = on_export_file_clicked
        self.on_import_file_clicked = on_import_file_clicked
        self.on_batch_update_points_clicked = on_batch_update_points_clicked
        self.on_search = on_search
        self.on_send_toggle = on_send_toggle
        self.menu = None
        self.file_count = 0
        self._send_panel_active = False
        self.init_ui()
        self.apply_theme()
    
    def init_ui(self):
        """初始化文件列表功能容器UI"""
        layout = QHBoxLayout(self)
        layout.setSpacing(0)
        layout.setContentsMargins(LEFT_MARGIN_H, 4, LEFT_MARGIN_H, 4)
        
        buttons_layout = QHBoxLayout()
        buttons_layout.setSpacing(10)
        buttons_layout.setContentsMargins(0, 0, 0, 0)
        buttons_layout.setAlignment(Qt.AlignmentFlag.AlignVCenter)

        self.send_btn = IconButton(IconButton.ICON_PAPER_AIRPLANE, self)
        self.send_btn.setObjectName("DeviceMqttSendToggle")
        self.send_btn.setFixedSize(32, 32)
        self.send_btn.set_line_width(1.85)
        self.send_btn.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.send_btn.setCursor(QCursor(Qt.CursorShape.PointingHandCursor))
        self.send_btn.setToolTip("展开自定义 MQTT 报文发送")
        self.send_btn.clicked.connect(self._on_send_btn_clicked)
        buttons_layout.addWidget(self.send_btn)
        
        self.search_input = QLineEdit(self)
        self.search_input.textChanged.connect(self._on_search_text_changed)
        self.search_clear_btn = setup_inline_search_field(
            self.search_input,
            placeholder="搜索设备名称或devKey",
            height=30,
            min_width=None,
            on_clear=self._on_clear_device_search,
            block_text_changed=True,
        )

        buttons_layout.addWidget(self.search_input, 1)

        self.menu_btn = QPushButton("⋮", self)
        self.menu_btn.setFixedSize(32, 32)
        self.menu_btn.setCursor(QCursor(Qt.CursorShape.PointingHandCursor))
        self.menu_btn.clicked.connect(self.show_menu)
        buttons_layout.addWidget(self.menu_btn)
        
        self.add_file_btn = QPushButton("+", self)
        self.add_file_btn.setObjectName("DeviceAddButton")
        self.add_file_btn.setFixedSize(32, 32)
        self.add_file_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.add_file_btn.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.add_file_btn.setToolTip("新建设备")
        if self.on_add_file_clicked:
            self.add_file_btn.clicked.connect(self.on_add_file_clicked)
        buttons_layout.addWidget(self.add_file_btn)
        
        layout.addLayout(buttons_layout)
        
        self.setFixedHeight(40)
    
    def _on_send_btn_clicked(self):
        if self.on_send_toggle:
            self.on_send_toggle()

    def _refresh_send_btn_style(self) -> None:
        self.send_btn.setStyleSheet(
            device_toolbar_icon_stylesheet(active=self._send_panel_active)
        )
        if hasattr(self.send_btn, "set_accent_active"):
            self.send_btn.set_accent_active(self._send_panel_active)
        else:
            self.send_btn.update()

    def set_send_panel_active(self, active: bool):
        self._send_panel_active = active
        self._refresh_send_btn_style()
        self.send_btn.setToolTip(
            "收起自定义 MQTT 报文" if active else "展开自定义 MQTT 报文发送"
        )

    def apply_theme(self) -> None:
        """主题切换后刷新工具栏样式。"""
        self.setStyleSheet(f"background: {surface_device_list()};")
        self._refresh_send_btn_style()
        apply_themed_style(self.search_input, "inline_search_field")
        apply_themed_style(self.menu_btn, "device_toolbar_menu")
        apply_themed_style(self.add_file_btn, "device_toolbar_add")
        refresh_inline_search_field(self.search_input)

    def _on_search_text_changed(self, text):
        """搜索文本变化处理（清除按钮显隐由 attach_inline_clear 统一管理）"""
        if self.on_search:
            self.on_search(text)
        self.search_text_changed.emit(text)

    def _on_clear_device_search(self):
        """清空后的业务回调：clear 已由 helper 完成（block_text_changed）。"""
        if self.on_search:
            self.on_search("")
        self.search_text_changed.emit("")
    
    def show_menu(self):
        """显示下拉菜单（与设备卡片三点菜单同款）。"""
        self.menu = CommonMenu(self)
        if self.on_export_file_clicked:
            self.menu.add_option("导出文件", self.on_export_file_clicked)
        else:
            self.menu.add_option("导出文件")
        if self.on_import_file_clicked:
            self.menu.add_option("导入文件", self.on_import_file_clicked)
        else:
            self.menu.add_option("导入文件")
        self.menu.add_separator()
        if self.on_batch_update_points_clicked:
            self.menu.add_option("批量修改测点", self.on_batch_update_points_clicked)
        else:
            self.menu.add_option("批量修改测点")
        button_rect = self.menu_btn.geometry()
        menu_pos = self.mapToGlobal(button_rect.bottomLeft())
        self.menu.show_at(menu_pos)

    def eventFilter(self, source, event):
        menu = getattr(self, "menu", None)
        if menu is not None and source is menu:
            if event.type() == QEvent.Type.MouseMove:
                action = menu.actionAt(event.pos())
                if action is not None and not action.isSeparator():
                    menu.setCursor(QCursor(Qt.CursorShape.PointingHandCursor))
                else:
                    menu.setCursor(QCursor(Qt.CursorShape.ArrowCursor))
            elif event.type() == QEvent.Type.Enter:
                menu.setCursor(QCursor(Qt.CursorShape.PointingHandCursor))
            elif event.type() == QEvent.Type.Leave:
                menu.setCursor(QCursor(Qt.CursorShape.ArrowCursor))
        return super().eventFilter(source, event)
    
    def update_file_count(self, count):
        """更新设备数量并刷新搜索框提示"""
        self.file_count = count
        if count > 0:
            self.search_input.setPlaceholderText(f"搜索{count}个设备 - 名称或devKey")
        else:
            self.search_input.setPlaceholderText("搜索设备名称或devKey")

    def set_import_export_busy(self, busy: bool) -> None:
        """导入/导出进行中：禁用菜单与新建，避免重复操作。"""
        try:
            self.menu_btn.setEnabled(not busy)
            self.add_file_btn.setEnabled(not busy)
            self.search_input.setEnabled(not busy)
        except RuntimeError:
            pass
    
    def clear_search(self):
        """清空搜索框"""
        self.search_input.clear()
