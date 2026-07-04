from PyQt6.QtWidgets import QWidget, QHBoxLayout, QPushButton, QLineEdit, QMenu
from PyQt6.QtCore import Qt, pyqtSignal
from PyQt6.QtGui import QCursor, QAction

from components.common.icon_button import IconButton
from utils.left_container.layout_constants import LEFT_MARGIN_H
from utils.theme_palette import surface_device_list
from utils.theme_styles import (
    apply_themed_style,
    device_list_menu_stylesheet,
    device_toolbar_icon_stylesheet,
    device_toolbar_menu_stylesheet,
)

class FileListContainer(QWidget):
    """文件列表功能容器，包含搜索框、三个点菜单和新增按钮"""
    
    search_text_changed = pyqtSignal(str)
    
    def __init__(self, parent=None, on_add_file_clicked=None, on_export_file_clicked=None,
                 on_import_file_clicked=None, on_search=None, on_send_toggle=None):
        super().__init__(parent)
        self.on_add_file_clicked = on_add_file_clicked
        self.on_export_file_clicked = on_export_file_clicked
        self.on_import_file_clicked = on_import_file_clicked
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
        self.search_input.setPlaceholderText("搜索设备名称或devKey")
        self.search_input.setFixedHeight(30)
        self.search_input.setProperty("_theme_style_key", "inline_search_field")
        self.search_input.textChanged.connect(self._on_search_text_changed)
        buttons_layout.addWidget(self.search_input, 1)

        self.search_clear_btn = QPushButton("×", self)
        self.search_clear_btn.setFixedSize(30, 30)
        self.search_clear_btn.setFlat(True)
        self.search_clear_btn.setCursor(QCursor(Qt.CursorShape.PointingHandCursor))
        self.search_clear_btn.setVisible(False)
        self.search_clear_btn.setToolTip("清空搜索")
        self.search_clear_btn.setProperty("_theme_style_key", "inline_search_clear")
        self.search_clear_btn.clicked.connect(self._on_clear_device_search)
        buttons_layout.addWidget(self.search_clear_btn)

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
        apply_themed_style(self.search_clear_btn, "inline_search_clear")
        apply_themed_style(self.menu_btn, "device_toolbar_menu")
        apply_themed_style(self.add_file_btn, "device_toolbar_add")

    def _on_search_text_changed(self, text):
        """搜索文本变化处理"""
        if text and text.strip():
            self.search_clear_btn.show()
        else:
            self.search_clear_btn.hide()
        if self.on_search:
            self.on_search(text)
        self.search_text_changed.emit(text)

    def _on_clear_device_search(self):
        """清空设备搜索：与测点搜索一致，避免 blockSignals 期间不触发 textChanged 导致列表未刷新"""
        self.search_input.blockSignals(True)
        self.search_input.clear()
        self.search_input.blockSignals(False)
        self.search_clear_btn.hide()
        if self.on_search:
            self.on_search("")
        self.search_text_changed.emit("")
    
    def show_menu(self):
        """显示下拉菜单"""
        self.menu = QMenu(self)
        self.menu.setStyleSheet(device_list_menu_stylesheet())
        
        export_action = QAction("导出文件", self)
        if self.on_export_file_clicked:
            export_action.triggered.connect(self.on_export_file_clicked)
        self.menu.addAction(export_action)
        
        import_action = QAction("导入文件", self)
        if self.on_import_file_clicked:
            import_action.triggered.connect(self.on_import_file_clicked)
        self.menu.addAction(import_action)
        
        button_rect = self.menu_btn.geometry()
        menu_pos = self.mapToGlobal(button_rect.bottomLeft())
        self.menu.exec(menu_pos)
    
    def update_file_count(self, count):
        """更新设备数量并刷新搜索框提示"""
        self.file_count = count
        if count > 0:
            self.search_input.setPlaceholderText(f"搜索{count}个设备 - 名称或devKey")
        else:
            self.search_input.setPlaceholderText("搜索设备名称或devKey")
    
    def clear_search(self):
        """清空搜索框"""
        self.search_input.clear()
