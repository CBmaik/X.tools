from PyQt6.QtCore import QObject, pyqtSignal
from components.file_handling_abstract import FileHandlingAbstract
from components.edit_file_dialog import EditFileDialog
from components.confirm_dialog import ConfirmDialog
from utils.file_handler import global_file_handler
from utils.safe_logger import safe_info, safe_debug, safe_warning, safe_error
import os


class MenuActionHandler(QObject):
    """菜单操作处理器 - 负责文件卡片的右键菜单操作"""

    # action_type, primary_file_name（如旧完整文件名）, extra（编辑成功时为新完整文件名，其余为空串）
    action_completed = pyqtSignal(str, str, str)

    def __init__(self, main_window=None, tab_title=None, tooltip=None, parent=None):
        super().__init__(parent)
        self.main_window = main_window
        self.tab_title = tab_title
        self.tooltip = tooltip
        self.file_handling = FileHandlingAbstract(tab_title, tooltip) if tab_title else None

    def set_tab_title(self, tab_title):
        """
        设置当前页签标题

        Args:
            tab_title: 页签标题
        """
        if not tab_title:
            safe_warning("[MenuActionHandler] 尝试设置空的tab_title")
            return

        old_title = self.tab_title
        self.tab_title = tab_title

        # 确保 file_handling 已初始化或重新创建
        if not self.file_handling:
            self.file_handling = FileHandlingAbstract(tab_title, self.tooltip)
        else:
            self.file_handling.tab_title = tab_title

        safe_debug(f"[MenuActionHandler] tab_title已更新: {old_title} → {tab_title}")

    def handle_action(self, display_name, option, full_file_name):
        """
        处理菜单点击事件

        Args:
            display_name: 显示名称（无后缀）
            option: 菜单选项（编辑/复制/删除/禁用/启用）
            full_file_name: 完整文件名（有后缀）
        """
        safe_info(f"[菜单操作] 用户选择: {option}, 文件: {full_file_name}")

        if not self.tab_title:
            safe_error(f"[菜单操作] tab_title为空，无法执行文件操作")

            # 尝试从父组件获取 tab_title（最后的自救尝试）
            parent = self.parent()
            while parent:
                if hasattr(parent, 'data_manager') and parent.data_manager:
                    if parent.data_manager.tab_title:
                        safe_info(f"[菜单操作] 从父组件恢复tab_title: {parent.data_manager.tab_title}")
                        self.set_tab_title(parent.data_manager.tab_title)
                        break
                parent = parent.parent()

            # 如果仍然无法获取，返回错误
            if not self.tab_title:
                safe_error(f"[菜单操作] 无法恢复tab_title，操作取消")
                return

        if option == "编辑":
            self.edit_file(display_name, full_file_name)
        elif option == "复制":
            self.copy_file(full_file_name)
        elif option == "删除":
            self.delete_file(full_file_name)
        elif option == "禁用" or option == "启用":
            self.toggle_disable(full_file_name, option)

    def edit_file(self, display_name, full_file_name):
        """编辑文件信息"""
        if not self.file_handling or not self.tab_title:
            return

        tab_folder = self.file_handling.get_tab_folder()
        file_path = os.path.join(tab_folder, full_file_name)

        if not os.path.exists(file_path):
            safe_warning(f"编辑操作失败：文件不存在 {file_path}")
            return

        _, _, _, dev_key, dev_sn, _ = global_file_handler.get_file_info(file_path)

        current_param = None
        file_data = global_file_handler.read_file(file_path)
        current_param = file_data.get('param', None) if file_data else None

        confirmed, new_name, new_dev_key, new_dev_sn, param_data = EditFileDialog.show_edit_dialog(
            self.main_window or self.parent(),
            current_name=display_name,
            current_dev_key=dev_key,
            current_dev_sn=dev_sn,
            current_param=current_param,
            title="修改设备信息"
        )

        if confirmed:
            ok = self.update_file_info(
                full_file_name, new_name, new_dev_key, new_dev_sn, param_data
            )
            if ok:
                ext = os.path.splitext(full_file_name)[1]
                new_full = f"{new_name}{ext}"
                self.action_completed.emit("edit", full_file_name, new_full)

    def copy_file(self, full_file_name):
        """复制文件"""
        if not self.file_handling:
            return

        success = self.file_handling.copy_file(full_file_name)
        if success:
            self.action_completed.emit("copy", full_file_name, "")
        else:
            ConfirmDialog.show_confirm(
                self.parent(),
                title="复制失败",
                message=f"无法复制文件 '{full_file_name}'，请检查磁盘空间或权限"
            )

    def delete_file(self, full_file_name):
        """删除文件"""
        if not self.file_handling:
            return

        if ConfirmDialog.show_confirm(
            self.parent(),
            title="确认删除",
            message=f"您确定要删除文件 '{full_file_name}' 吗？"
        ):
            success = self.file_handling.delete_file(full_file_name)
            if success:
                self.check_right_container(full_file_name)
                self.action_completed.emit("delete", full_file_name, "")
            else:
                ConfirmDialog.show_confirm(
                    self.parent(),
                    title="删除失败",
                    message=f"无法删除文件 '{full_file_name}'，请检查文件是否被占用"
                )

    def toggle_disable(self, full_file_name, option):
        """切换文件禁用状态（增强版：检查返回值）"""
        if not self.file_handling:
            return

        disable = option == "禁用"

        success = self.file_handling.toggle_file_disable(full_file_name, disable)

        if success:
            self.action_completed.emit(
                "toggle_disable",
                full_file_name,
                "1" if disable else "0",
            )
        else:
            safe_error(f"切换禁用状态返回失败: {full_file_name}")
            from utils.disabled_files_store import is_file_disabled

            actual = is_file_disabled(self.tab_title, full_file_name)
            self.action_completed.emit(
                "toggle_disable",
                full_file_name,
                "1" if actual else "0",
            )
            ConfirmDialog.show_confirm(
                self.parent(),
                title="操作失败",
                message=f"无法{'禁用' if disable else '启用'}文件 '{full_file_name}'",
            )

    def update_file_info(self, old_file_name, new_file_name, new_dev_key, new_dev_sn="", param_data=None):
        """更新文件信息"""
        if not self.file_handling:
            return False

        success, message = self.file_handling.update_file_info(
            old_file_name, new_file_name, new_dev_key, new_dev_sn, param_data
        )

        if not success:
            ConfirmDialog.show_confirm(
                self.parent(),
                title="错误",
                message=message
            )
            return False

        return True

    def check_right_container(self, deleted_file_name):
        """
        检查被删除的文件是否是当前显示的文件，如果是，切换到默认页面

        Args:
            deleted_file_name: 被删除的完整文件名
        """
        try:
            safe_debug(f"开始检查并更新右侧容器，删除的文件: {deleted_file_name}")

            main_window = self.main_window
            if not main_window:
                safe_debug("主窗口引用为空，尝试从父组件获取")
                parent = self.parent()
                while parent and not (hasattr(parent, 'mqtt_tab_manager') or hasattr(parent, 'http_tab_manager')):
                    parent = parent.parent()
                if parent:
                    main_window = parent
                    safe_debug("从父组件获取主窗口引用成功")
                else:
                    safe_warning("无法获取主窗口引用")
                    return

            active_tab_manager = None
            if hasattr(main_window, 'mqtt_tab_manager') and main_window.mqtt_tab_manager and main_window.mqtt_tab_manager.isVisible():
                active_tab_manager = main_window.mqtt_tab_manager
                safe_debug("使用mqtt_tab_manager")
            elif hasattr(main_window, 'http_tab_manager') and main_window.http_tab_manager and main_window.http_tab_manager.isVisible():
                active_tab_manager = main_window.http_tab_manager
                safe_debug("使用http_tab_manager")

            if active_tab_manager:
                tab_manager = active_tab_manager
                safe_debug(f"获取到tab_manager: {tab_manager}")

                if not hasattr(tab_manager, 'active_tab_index'):
                    safe_warning("tab_manager没有active_tab_index属性")
                    return

                current_tab_index = tab_manager.active_tab_index
                safe_debug(f"当前活动页签索引: {current_tab_index}")

                if not hasattr(tab_manager, 'tab_pages'):
                    safe_warning("tab_manager没有tab_pages属性")
                    return

                if 0 <= current_tab_index < len(tab_manager.tab_pages):
                    current_tab_data = tab_manager.tab_pages[current_tab_index]
                    safe_debug(f"当前页签数据: {current_tab_data}")

                    if 'current_file' in current_tab_data and current_tab_data['current_file'] == deleted_file_name:
                        safe_info(f"删除的文件 {deleted_file_name} 是当前显示的文件，切换到默认页面")
                        current_tab_data['current_file'] = None
                        current_tab_data['focused_card'] = None

                        if 'other_page' in current_tab_data:
                            other_page = current_tab_data['other_page']
                            if hasattr(other_page, 'show_default_icon'):
                                other_page.show_default_icon()
                                safe_debug("显示默认图标成功")
                            if hasattr(tab_manager, 'show_other_page'):
                                tab_manager.show_other_page()
                                safe_debug("切换到其他页面成功")
                            else:
                                safe_warning("tab_manager没有show_other_page方法")
                        else:
                            safe_warning("当前页签数据中没有other_page")
                else:
                    safe_warning(f"当前页签索引 {current_tab_index} 超出范围")
            else:
                safe_warning("无法获取当前活动的tab_manager（可能所有tab_manager都不可见或未初始化）")
        except Exception as e:
            safe_error(f"检查并更新右侧容器失败: {e}")

    def cleanup(self):
        """清理资源"""
        safe_info("MenuActionHandler资源清理完成")
