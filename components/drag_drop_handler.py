from PyQt6.QtCore import QObject, pyqtSignal
from PyQt6.QtWidgets import QLabel
from utils.file_card_styles import FILE_CARD_HEIGHT_PX
from utils.logger import global_logger
import os
import time


class DragDropHandler(QObject):
    """拖拽排序处理器 - 负责卡片的拖拽重排功能"""

    order_changed = pyqtSignal(list)  # 排序变化信号

    def __init__(
        self, scroll_content, item_height=FILE_CARD_HEIGHT_PX, item_spacing=8, parent=None
    ):
        super().__init__(parent)
        self.scroll_content = scroll_content
        self.item_height = item_height
        self.item_spacing = item_spacing

        self.dragged_card = None
        self.drag_index = -1
        self.placeholder_widget = None
        self._drop_indicator_index = -1
        self._drop_indicator_type = None

        self.drop_indicator = QLabel(scroll_content)
        self.drop_indicator.setStyleSheet("""
            background: rgba(0, 255, 150, 0.8);
            min-height: 3px;
            max-height: 3px;
        """)
        self.drop_indicator.hide()

        self._last_drag_time = 0
        self._drag_threshold = 30

        self.file_handling = None

    def set_file_handling(self, file_handling):
        """设置文件处理抽象实例"""
        self.file_handling = file_handling

    def on_drag_start(self, card, pos, items):
        """
        拖拽开始事件处理

        Args:
            card: 拖拽的卡片widget
            pos: 鼠标位置
            items: 当前项目列表
        """
        try:
            self.dragged_card = card

            self.drag_index = getattr(card, '_item_index', -1)

            if self.drag_index == -1:
                for i, item in enumerate(items):
                    file_name = item[0]
                    file_name_without_ext = os.path.splitext(file_name)[0]
                    if card.file_name == file_name_without_ext:
                        self.drag_index = i
                        break

            if self.drag_index == -1:
                return

        except Exception as e:
            global_logger.error(f"拖拽开始失败: {e}")
            self.reset()

    def on_drag_move(self, card, pos, items):
        """
        拖拽移动事件处理

        Args:
            card: 拖拽的卡片widget
            pos: 鼠标位置
            items: 当前项目列表
        """
        if not self.dragged_card or self.drag_index == -1:
            return

        current_time = time.time() * 1000
        if current_time - self._last_drag_time < self._drag_threshold:
            return
        self._last_drag_time = current_time

        global_pos = card.mapTo(self.scroll_content, pos)

        target_index = -1
        drop_type = 'after'

        item_height_with_spacing = self.item_height + self.item_spacing
        rough_index = int(global_pos.y() / item_height_with_spacing)

        rough_index = max(0, min(rough_index, len(items) - 1))

        item_start = rough_index * item_height_with_spacing
        if global_pos.y() < item_start + self.item_height / 2:
            target_index = rough_index
            drop_type = 'before'
        else:
            target_index = rough_index
            drop_type = 'after'

        if global_pos.y() < 0:
            target_index = 0
            drop_type = 'before'
        elif global_pos.y() > (len(items) - 1) * item_height_with_spacing + self.item_height:
            target_index = len(items) - 1
            drop_type = 'after'

        target_index = max(0, min(target_index, len(items) - 1))

        if abs(target_index - self.drag_index) > 0 or drop_type != self._drop_indicator_type:
            self._drop_indicator_index = target_index
            self._drop_indicator_type = drop_type
            self._update_indicator_position(target_index, drop_type, items)

    def on_drag_end(self, card, items, tab_title=None, tooltip=None):
        """
        拖拽结束事件处理

        Args:
            card: 拖拽的卡片widget
            items: 当前项目列表（会被修改）
            tab_title: 当前页签标题（用于保存排序）
            tooltip: Tooltip组件引用（可选）

        Returns:
            list: 重排后的items列表，或None如果未变化
        """
        try:
            if not self.dragged_card or self.drag_index == -1:
                return None

            original_index = getattr(card, '_item_index', -1)

            if original_index == -1:
                for i, item in enumerate(items):
                    file_name = item[0]
                    file_name_without_ext = os.path.splitext(file_name)[0]
                    if card.file_name == file_name_without_ext:
                        original_index = i
                        break

            if original_index == -1:
                return None

            final_index = self._drop_indicator_index

            if self._drop_indicator_type == 'after':
                final_index += 1

            final_index = max(0, min(final_index, len(items)))

            if original_index != final_index:
                dragged_item = items.pop(original_index)
                items.insert(final_index, dragged_item)
                return items

            return None

        except Exception as e:
            global_logger.error(f"拖拽结束失败: {e}")
            if tooltip:
                try:
                    tooltip.show_tooltip(
                        text=f"排序失败: {str(e)}",
                        status="error",
                        duration=3000,
                    )
                except Exception:
                    pass
            return None
        finally:
            self.reset()

    def reset(self):
        """重置拖拽状态"""
        try:
            self.dragged_card = None
            self.drag_index = -1
            self.placeholder_widget = None
            self._drop_indicator_index = -1
            self._drop_indicator_type = None
            if hasattr(self, 'drop_indicator'):
                self.drop_indicator.hide()
        except Exception as e:
            global_logger.error(f"重置拖拽状态失败: {e}")

    def _update_indicator_position(self, target_index, drop_type, items=None):
        """更新拖拽指示器位置"""
        try:
            if not hasattr(self, 'drop_indicator') or target_index < 0:
                return

            item_height_with_spacing = self.item_height + self.item_spacing

            if drop_type == 'before':
                y_pos = target_index * item_height_with_spacing
            else:  # 'after'
                y_pos = (target_index + 1) * item_height_with_spacing - 3

            # 使用传入的items或默认为0
            max_y = len(items) * item_height_with_spacing if items else 0
            y_pos = max(0, min(y_pos, max_y))

            self.drop_indicator.setGeometry(0, y_pos, self.scroll_content.width(), 3)
            self.drop_indicator.show()
        except Exception as e:
            global_logger.error(f"更新拖拽指示器位置失败: {e}")

    def save_order(self, items, tab_title):
        """保存卡片排序顺序"""
        try:
            if not tab_title or not self.file_handling:
                return

            tab_folder = self.file_handling.get_tab_folder()

            card_order = []
            if tab_folder and os.path.exists(tab_folder):
                for item in items:
                    file_name = item[0]
                    card_order.append(file_name)

            self.file_handling.save_card_order(card_order)
        except Exception as e:
            global_logger.error(f"保存卡片排序失败: {e}")

    def cleanup(self):
        """清理资源"""
        try:
            self.reset()
            global_logger.info("DragDropHandler资源清理完成")
        except Exception as e:
            global_logger.error(f"DragDropHandler资源清理失败: {e}")
