import importlib
import random

from PyQt6.QtCore import Qt
from PyQt6.QtWidgets import QPushButton

from utils.workspace_tab_manager_base import WorkspaceTabManagerBase


class MqttTabManager(WorkspaceTabManagerBase):
    page_type = "mqtt"

    def __init__(self, parent=None, tooltip=None, main_window=None):
        super().__init__(parent)
        self._init_workspace_state(parent, tooltip, main_window)

        self._init_workspace_managers()
        self._finish_workspace_setup()

    def init_tab_container(self):
        self._create_tab_bar_container()

        self.add_tab_btn = QPushButton("+", self.tab_container)
        self.add_tab_btn.setObjectName("MqttAddTabButton")
        self.add_tab_btn.setFixedSize(28, 28)
        from utils.theme_styles import apply_themed_style

        apply_themed_style(self.add_tab_btn, "tab_add_button")
        self.add_tab_btn.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.add_tab_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.add_tab_btn.setToolTip("新建页签")
        self.add_tab_btn.clicked.connect(self.on_add_tab_clicked)
        self.tab_layout.addWidget(self.add_tab_btn)
        self.update_tab_widths()

    def on_add_tab_clicked(self):
        if len(self.tabs) >= self.tab_ui_manager.max_tabs:
            global_logger = importlib.import_module("utils.logger").global_logger
            global_logger.warning(f"添加页签失败：已达到最大页签数量 {self.tab_ui_manager.max_tabs}")
            if self.tooltip:
                self.tooltip.show_tooltip(
                    f"已达到最大页签数量 {self.tab_ui_manager.max_tabs}", status="error"
                )
            return

        tab_names = [
            "翠微", "望舒", "灵泽", "纤凝", "扶摇", "寒酥", "碧落", "青冥",
            "紫宸", "玄渊", "赤霄", "银汉", "玉衡", "天玑", "天枢", "摇光",
        ]
        available_names = [
            name for name in tab_names
            if not self.tab_ui_manager.is_tab_title_exists(self.tab_pages, name)
        ]
        if available_names:
            new_title = random.choice(available_names)
        else:
            tab_count = 1
            while True:
                new_title = f"页签{tab_count}"
                if not self.tab_ui_manager.is_tab_title_exists(self.tab_pages, new_title):
                    break
                tab_count += 1
        self.add_new_tab(new_title)

    def cleanup(self):
        self.cleanup_workspace_tab_manager(
            manager_label="MqttTabManager",
            page_widget_keys=("mqtt_page",),
        )
