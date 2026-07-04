"""
设备管理对话框
符合项目整体风格的设备管理界面，支持设备的增删改查操作
"""
from __future__ import annotations

from typing import TYPE_CHECKING, Optional

from PyQt6.QtWidgets import (
    QDialog, QVBoxLayout, QHBoxLayout, QWidget,
    QTableWidget, QTableWidgetItem, QHeaderView,
    QPushButton, QLineEdit, QLabel, QFormLayout,
    QGroupBox, QSpinBox, QScrollArea, QMessageBox
)
from PyQt6.QtCore import Qt, QTimer, pyqtSignal
from PyQt6.QtGui import QIntValidator

from components.dialogs.base_dialog import ModalDialog
from utils.xiaotai.tools.device_crud_tools import device_crud_tools
from utils.logger import global_logger
from utils.tab_device_paths import display_device_file_name

if TYPE_CHECKING:
    from main_window import MainWindow


class DeviceFormBase(ModalDialog):
    """设备表单基类，提取 AddDeviceDialog 和 EditDeviceDialog 的公共逻辑"""
    
    def __init__(self, parent, tab_title: str, device: Optional[dict] = None):
        super().__init__(parent)
        self._tab_title = tab_title
        self._device = device
        self._name_input: QLineEdit | None = None
        self._key_input: QLineEdit | None = None
        self._sn_input: QLineEdit | None = None
        self._init_common_ui()
    
    def _init_common_ui(self) -> None:
        """初始化公共表单 UI"""
        self.setFixedSize(400, 200)
        
        layout = QVBoxLayout(self)
        layout.setContentsMargins(16, 16, 16, 16)
        layout.setSpacing(12)
        
        form_layout = QFormLayout()
        form_layout.setSpacing(8)
        
        self._name_input = QLineEdit()
        if self._device:
            self._name_input.setText(display_device_file_name(self._device.get("file_name", "")))
        else:
            self._name_input.setPlaceholderText("设备名称")
        form_layout.addRow("设备名称:", self._name_input)
        
        self._key_input = QLineEdit()
        if self._device:
            self._key_input.setText(self._device.get("dev_key", ""))
        else:
            self._key_input.setPlaceholderText("设备Key（唯一标识）")
        form_layout.addRow("设备Key:", self._key_input)
        
        self._sn_input = QLineEdit()
        if self._device:
            self._sn_input.setText(self._device.get("dev_sn", ""))
        else:
            self._sn_input.setPlaceholderText("设备序列号（可选）")
        form_layout.addRow("序列号:", self._sn_input)
        
        layout.addLayout(form_layout)
        
        btn_layout = QHBoxLayout()
        btn_layout.setSpacing(8)
        btn_layout.addStretch()
        
        cancel_btn = QPushButton("取消")
        cancel_btn.clicked.connect(self.reject)
        btn_layout.addWidget(cancel_btn)
        
        ok_btn = QPushButton("确定")
        ok_btn.clicked.connect(self._on_ok)
        btn_layout.addWidget(ok_btn)
        
        layout.addLayout(btn_layout)
    
    def _validate_inputs(self) -> Optional[tuple[str, str, str]]:
        """验证输入并返回 (name, dev_key, dev_sn)，验证失败返回 None"""
        name = self._name_input.text().strip() if self._name_input else ""
        dev_key = self._key_input.text().strip() if self._key_input else ""
        dev_sn = self._sn_input.text().strip() if self._sn_input else ""
        
        if not name:
            QMessageBox.warning(self, "警告", "请输入设备名称")
            return None
        
        return name, dev_key, dev_sn
    
    def _on_ok(self) -> None:
        """子类实现具体的确定按钮逻辑"""
        raise NotImplementedError("Subclasses must implement _on_ok")


class DeviceManagerDialog(ModalDialog):
    """设备管理对话框"""
    
    close_on_esc = True
    close_on_overlay_click = True
    
    def __init__(self, parent: MainWindow | None = None):
        super().__init__(parent)
        self._parent = parent
        self._tab_title = ""
        self._devices = []
        self._init_ui()
        
    def _init_ui(self):
        """初始化界面"""
        self.setWindowTitle("设备管理")
        self.setFixedSize(800, 600)
        
        main_layout = QVBoxLayout(self)
        main_layout.setContentsMargins(16, 16, 16, 16)
        main_layout.setSpacing(12)
        
        # 工具栏
        toolbar = QHBoxLayout()
        toolbar.setSpacing(8)
        
        self._search_input = QLineEdit()
        self._search_input.setPlaceholderText("搜索设备名称...")
        self._search_input.textChanged.connect(self._on_search)
        toolbar.addWidget(self._search_input)
        
        self._add_btn = QPushButton("新增设备")
        self._add_btn.clicked.connect(self._show_add_device_dialog)
        toolbar.addWidget(self._add_btn)
        
        self._batch_add_btn = QPushButton("批量新增")
        self._batch_add_btn.clicked.connect(self._show_batch_add_dialog)
        toolbar.addWidget(self._batch_add_btn)
        
        self._refresh_btn = QPushButton("刷新")
        self._refresh_btn.clicked.connect(self._refresh_devices)
        toolbar.addWidget(self._refresh_btn)
        
        main_layout.addLayout(toolbar)
        
        # 设备表格
        self._table = QTableWidget()
        self._table.setColumnCount(5)
        self._table.setHorizontalHeaderLabels(["设备名称", "设备Key", "序列号", "测点数", "操作"])
        self._table.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.Stretch)
        self._table.horizontalHeader().setSectionResizeMode(4, QHeaderView.ResizeMode.Fixed)
        self._table.horizontalHeader().resizeSection(4, 120)
        main_layout.addWidget(self._table)
        
        # 状态栏
        status_bar = QHBoxLayout()
        self._status_label = QLabel("共 0 台设备")
        status_bar.addWidget(self._status_label)
        status_bar.addStretch()
        main_layout.addLayout(status_bar)
        
        # 获取当前页签
        if self._parent:
            tab_manager = getattr(self._parent, "mqtt_tab_manager", None)
            if tab_manager:
                active_index = tab_manager.active_tab_index
                if 0 <= active_index < len(tab_manager.tab_labels):
                    self._tab_title = tab_manager.tab_labels[active_index].text()
        
        self._refresh_devices()
    
    def _refresh_devices(self):
        """刷新设备列表"""
        if not self._tab_title:
            QMessageBox.warning(self, "警告", "无法获取当前页签")
            return
        
        devices = device_crud_tools.query_devices(self._tab_title)
        self._devices = devices
        
        self._table.setRowCount(0)
        for device in devices:
            row = self._table.rowCount()
            self._table.insertRow(row)
            
            self._table.setItem(row, 0, QTableWidgetItem(display_device_file_name(device.get("file_name", ""))))
            self._table.setItem(row, 1, QTableWidgetItem(device.get("dev_key", "")))
            self._table.setItem(row, 2, QTableWidgetItem(device.get("dev_sn", "")))
            self._table.setItem(row, 3, QTableWidgetItem(str(device.get("points_count", 0))))
            
            # 操作按钮
            btn_widget = QWidget()
            btn_layout = QHBoxLayout(btn_widget)
            btn_layout.setContentsMargins(0, 0, 0, 0)
            btn_layout.setSpacing(4)
            
            edit_btn = QPushButton("编辑")
            edit_btn.setFixedSize(50, 24)
            edit_btn.clicked.connect(lambda checked, d=device: self._show_edit_device_dialog(d))
            btn_layout.addWidget(edit_btn)
            
            delete_btn = QPushButton("删除")
            delete_btn.setFixedSize(50, 24)
            delete_btn.clicked.connect(lambda checked, d=device: self._delete_device(d))
            btn_layout.addWidget(delete_btn)
            
            self._table.setCellWidget(row, 4, btn_widget)
        
        self._status_label.setText(f"共 {len(devices)} 台设备")
    
    def _on_search(self, text):
        """搜索设备"""
        if not text.strip():
            self._refresh_devices()
            return
        
        filtered = [d for d in self._devices if text.lower() in display_device_file_name(d.get("file_name", "")).lower()]
        
        self._table.setRowCount(0)
        for device in filtered:
            row = self._table.rowCount()
            self._table.insertRow(row)
            
            self._table.setItem(row, 0, QTableWidgetItem(display_device_file_name(device.get("file_name", ""))))
            self._table.setItem(row, 1, QTableWidgetItem(device.get("dev_key", "")))
            self._table.setItem(row, 2, QTableWidgetItem(device.get("dev_sn", "")))
            self._table.setItem(row, 3, QTableWidgetItem(str(device.get("points_count", 0))))
            
            btn_widget = QWidget()
            btn_layout = QHBoxLayout(btn_widget)
            btn_layout.setContentsMargins(0, 0, 0, 0)
            btn_layout.setSpacing(4)
            
            edit_btn = QPushButton("编辑")
            edit_btn.setFixedSize(50, 24)
            edit_btn.clicked.connect(lambda checked, d=device: self._show_edit_device_dialog(d))
            btn_layout.addWidget(edit_btn)
            
            delete_btn = QPushButton("删除")
            delete_btn.setFixedSize(50, 24)
            delete_btn.clicked.connect(lambda checked, d=device: self._delete_device(d))
            btn_layout.addWidget(delete_btn)
            
            self._table.setCellWidget(row, 4, btn_widget)
    
    def _show_add_device_dialog(self):
        """显示新增设备对话框"""
        dlg = AddDeviceDialog(self, self._tab_title)
        if dlg.exec() == QDialog.DialogCode.Accepted:
            self._refresh_devices()
    
    def _show_edit_device_dialog(self, device):
        """显示编辑设备对话框"""
        dlg = EditDeviceDialog(self, self._tab_title, device)
        if dlg.exec() == QDialog.DialogCode.Accepted:
            self._refresh_devices()
    
    def _show_batch_add_dialog(self):
        """显示批量新增设备对话框"""
        dlg = BatchAddDeviceDialog(self, self._tab_title)
        if dlg.exec() == QDialog.DialogCode.Accepted:
            self._refresh_devices()
    
    def _delete_device(self, device):
        """删除设备"""
        device_id = device.get("id")
        file_name = display_device_file_name(device.get("file_name", "未知设备"))
        
        reply = QMessageBox.question(
            self,
            "确认删除",
            f"确定要删除设备 \"{file_name}\" 吗？此操作无法撤销。",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No
        )
        
        if reply == QMessageBox.StandardButton.Yes:
            success, msg = device_crud_tools.delete_device(self._tab_title, device_id)
            if success:
                QMessageBox.information(self, "成功", "设备删除成功")
                self._refresh_devices()
            else:
                QMessageBox.warning(self, "失败", f"删除失败: {msg}")


class AddDeviceDialog(DeviceFormBase):
    """新增设备对话框"""
    
    def __init__(self, parent, tab_title):
        super().__init__(parent, tab_title)
        self.setWindowTitle("新增设备")
    
    def _on_ok(self):
        result = self._validate_inputs()
        if result is None:
            return
        name, dev_key, dev_sn = result
        
        success, msg = device_crud_tools.create_device(self._tab_title, name, dev_key, dev_sn)
        if success:
            QMessageBox.information(self, "成功", "设备创建成功")
            self.accept()
        else:
            QMessageBox.warning(self, "失败", f"创建失败: {msg}")


class EditDeviceDialog(DeviceFormBase):
    """编辑设备对话框"""
    
    def __init__(self, parent, tab_title, device):
        super().__init__(parent, tab_title, device)
        self.setWindowTitle("编辑设备")
    
    def _on_ok(self):
        result = self._validate_inputs()
        if result is None:
            return
        name, dev_key, dev_sn = result
        
        updates = {}
        if name != self._device.get("file_name"):
            updates["file_name"] = name
        if dev_key != self._device.get("dev_key"):
            updates["dev_key"] = dev_key
        if dev_sn != self._device.get("dev_sn"):
            updates["dev_sn"] = dev_sn
        
        if not updates:
            QMessageBox.information(self, "提示", "没有修改任何内容")
            return
        
        success, msg = device_crud_tools.update_device(self._tab_title, self._device["id"], updates)
        if success:
            QMessageBox.information(self, "成功", "设备更新成功")
            self.accept()
        else:
            QMessageBox.warning(self, "失败", f"更新失败: {msg}")


class BatchAddDeviceDialog(ModalDialog):
    """批量新增设备对话框"""
    
    def __init__(self, parent, tab_title):
        super().__init__(parent)
        self._tab_title = tab_title
        self._init_ui()
    
    def _init_ui(self):
        self.setWindowTitle("批量新增设备")
        self.setFixedSize(500, 350)
        
        layout = QVBoxLayout(self)
        layout.setContentsMargins(16, 16, 16, 16)
        layout.setSpacing(12)
        
        # 批量设置
        group_box = QGroupBox("批量设置")
        group_layout = QFormLayout(group_box)
        
        self._count_spin = QSpinBox()
        self._count_spin.setRange(1, 100)
        self._count_spin.setValue(10)
        group_layout.addRow("设备数量:", self._count_spin)
        
        self._prefix_input = QLineEdit("device_")
        group_layout.addRow("设备名称前缀:", self._prefix_input)
        
        layout.addWidget(group_box)
        
        # 设备Key前缀
        self._key_prefix_input = QLineEdit("dev_")
        layout.addWidget(QLabel("设备Key前缀:"))
        layout.addWidget(self._key_prefix_input)
        
        btn_layout = QHBoxLayout()
        btn_layout.setSpacing(8)
        btn_layout.addStretch()
        
        cancel_btn = QPushButton("取消")
        cancel_btn.clicked.connect(self.reject)
        btn_layout.addWidget(cancel_btn)
        
        ok_btn = QPushButton("确定")
        ok_btn.clicked.connect(self._on_ok)
        btn_layout.addWidget(ok_btn)
        
        layout.addLayout(btn_layout)
    
    def _on_ok(self):
        count = self._count_spin.value()
        name_prefix = self._prefix_input.text().strip()
        key_prefix = self._key_prefix_input.text().strip()
        
        if not name_prefix:
            QMessageBox.warning(self, "警告", "请输入设备名称前缀")
            return
        
        if not key_prefix:
            QMessageBox.warning(self, "警告", "请输入设备Key前缀")
            return
        
        devices = []
        for i in range(1, count + 1):
            devices.append({
                "name": f"{name_prefix}{i}",
                "dev_key": f"{key_prefix}{i}",
                "dev_sn": f"SN{i:06d}"
            })
        
        success_count, fail_count = device_crud_tools.batch_create_devices(self._tab_title, devices)
        
        if fail_count == 0:
            QMessageBox.information(self, "成功", f"成功创建 {success_count} 台设备")
        else:
            QMessageBox.information(self, "结果", f"成功创建 {success_count} 台设备，失败 {fail_count} 台")
        
        self.accept()