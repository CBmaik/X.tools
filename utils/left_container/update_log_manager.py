from PyQt6.QtWidgets import QWidget, QVBoxLayout, QHBoxLayout, QLabel, QScrollArea, QTextEdit
from PyQt6.QtCore import Qt
from utils.path_manager import global_path_manager
from utils.logger import global_logger
from utils.tab_helper import get_active_tab_manager
from utils.left_container.layout_constants import PAGE_TABLE_PAD_H


class UpdateLogManager:
    """
    更新日志管理器，负责更新日志的显示和隐藏
    """
    
    def __init__(self, main_window):
        self.main_window = main_window
        self.is_update_log_showing = False
    
    def _build_update_log_shell(self, *, body_widget: QWidget) -> QWidget:
        """构建更新日志页面骨架（主题感知）。"""
        from utils.theme_styles import apply_themed_style

        update_log_content = QWidget()
        update_log_content.setObjectName("UpdateLogPage")
        apply_themed_style(update_log_content, "update_log_page")
        update_log_layout = QVBoxLayout(update_log_content)
        update_log_layout.setContentsMargins(0, 0, 0, 0)
        update_log_layout.setSpacing(0)

        title_layout = QHBoxLayout()
        title_layout.setContentsMargins(PAGE_TABLE_PAD_H + 3, 16, PAGE_TABLE_PAD_H + 3, 10)
        title_layout.setSpacing(10)

        title_label = QLabel("更新日志")
        title_label.setObjectName("UpdateLogTitle")
        apply_themed_style(title_label, "section_title")
        title_layout.addWidget(title_label)
        title_layout.addStretch()

        update_log_layout.addLayout(title_layout)

        scroll_area = QScrollArea()
        scroll_area.setObjectName("UpdateLogScrollArea")
        apply_themed_style(scroll_area, "embedded_scroll_area")
        scroll_area.setWidgetResizable(True)

        content_widget = QWidget()
        content_layout = QVBoxLayout(content_widget)
        content_layout.setContentsMargins(PAGE_TABLE_PAD_H + 3, 0, PAGE_TABLE_PAD_H + 3, 16)
        content_layout.setSpacing(10)
        content_layout.addWidget(body_widget)

        scroll_area.setWidget(content_widget)
        update_log_layout.addWidget(scroll_area, 1)

        return update_log_content

    def _build_markdown_body(self, markdown: str) -> QTextEdit:
        from utils.theme_styles import apply_themed_style

        content_edit = QTextEdit()
        content_edit.setObjectName("UpdateLogBody")
        apply_themed_style(content_edit, "markdown_reader")
        content_edit.setMarkdown(markdown)
        content_edit.setReadOnly(True)
        return content_edit

    def show_update_log(self):
        """
        显示更新日志
        """
        try:
            update_log_path = global_path_manager.get_resource_path('update_log.txt')
            with open(update_log_path, 'r', encoding='utf-8') as f:
                content = f.read()

            body = self._build_markdown_body(content)
            update_log_content = self._build_update_log_shell(body_widget=body)
            self._display_in_active_tab(update_log_content)
        except Exception as e:
            global_logger.error(f"读取更新日志失败: {e}")

            error_label = QLabel("无法读取更新日志文件")
            error_label.setObjectName("UpdateLogError")
            error_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
            from utils.theme_palette import is_app_dark
            error_color = "#ff6b6b" if is_app_dark() else "#dc2626"
            error_label.setStyleSheet(
                f"color: {error_color}; font-size: 16px; font-weight: bold; background: transparent;"
            )

            error_shell = self._build_update_log_shell(body_widget=error_label)
            self._display_in_active_tab(error_shell)
    
    def hide_update_log(self):
        """
        隐藏更新日志，恢复到默认页面
        """
        # 确定当前活跃的标签页管理器
        active_tab_manager = get_active_tab_manager(self.main_window)
        
        # 确保活跃的标签页管理器存在
        if not active_tab_manager:
            return
        
        if not active_tab_manager.tabs:
            return
        if not (0 <= active_tab_manager.active_tab_index < len(active_tab_manager.tab_pages)):
            return
        active_tab_data = active_tab_manager.tab_pages[active_tab_manager.active_tab_index]
        if not active_tab_data.get('pages_created', False):
            active_tab_manager.tab_page_creator.create_pages_for_tab(
                active_tab_manager.active_tab_index, active_tab_manager
            )

        if 'other_page' in active_tab_data and active_tab_data['other_page']:
            other_page = active_tab_data['other_page']
            other_page.clear_content()
            other_page.show_default_icon()
            if 'mqtt_page' in active_tab_data and active_tab_data['mqtt_page']:
                active_tab_data['mqtt_page'].hide()
            other_page.show()
            active_tab_data['is_mqtt_config_showing'] = False
    
    def _display_in_active_tab(self, content_widget):
        """
        在当前活动页签中显示内容
        """
        # 确定当前活跃的标签页管理器
        active_tab_manager = get_active_tab_manager(self.main_window)
        
        # 确保活跃的标签页管理器存在
        if not active_tab_manager:
            return
        
        if not active_tab_manager.tabs:
            return
        if not (0 <= active_tab_manager.active_tab_index < len(active_tab_manager.tab_pages)):
            return
        active_tab_data = active_tab_manager.tab_pages[active_tab_manager.active_tab_index]
        if not active_tab_data.get('pages_created', False):
            active_tab_manager.tab_page_creator.create_pages_for_tab(
                active_tab_manager.active_tab_index, active_tab_manager
            )

        if 'other_page' in active_tab_data and active_tab_data['other_page']:
            other_page = active_tab_data['other_page']
            other_page.clear_content()
            other_page.layout.addWidget(content_widget)
            if 'mqtt_page' in active_tab_data and active_tab_data['mqtt_page']:
                active_tab_data['mqtt_page'].hide()
            other_page.show()
            active_tab_data['is_mqtt_config_showing'] = False

    def cleanup(self):
        """
        清理资源
        """
        self.main_window = None
