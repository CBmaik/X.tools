from PyQt6.QtWidgets import (QWidget, QVBoxLayout, QHBoxLayout, QLabel, QTreeWidget, QTreeWidgetItem, QFrame)
from PyQt6.QtCore import Qt, pyqtSignal
from utils.style_manager import global_style_manager


class TreeSelector(QWidget):
    """
    树形选择器组件
    复用HTTP左侧容器的树节点样式，用于在弹窗等场景中显示目录树
    """

    # 信号：选中项改变时发出
    selection_changed = pyqtSignal(str, object)  # (显示文本, 数据)

    def __init__(self, parent=None, placeholder="请选择..."):
        """
        初始化树形选择器

        Args:
            parent: 父窗口
            placeholder: 占位符文本
        """
        super().__init__(parent)
        self.placeholder = placeholder
        self._current_text = placeholder
        self._current_data = None
        self._tree_popup = None
        self._items_data = {}  # 存储文本到数据的映射

        self.init_ui()

    def init_ui(self):
        """初始化UI组件"""
        # 主布局
        self.main_layout = QVBoxLayout(self)
        self.main_layout.setSpacing(0)
        self.main_layout.setContentsMargins(0, 0, 0, 0)

        # 创建显示区域（模拟下拉框的显示部分）
        self.display_widget = QFrame(self)
        self.display_widget.setStyleSheet(global_style_manager.get_style('file_dialog', 'input'))
        self.display_widget.setCursor(Qt.CursorShape.PointingHandCursor)
        self.display_widget.setFrameShape(QFrame.Shape.StyledPanel)
        self.display_widget.setFixedHeight(32)

        display_layout = QHBoxLayout(self.display_widget)
        display_layout.setSpacing(5)
        display_layout.setContentsMargins(8, 0, 8, 0)

        # 显示文本标签
        self.display_label = QLabel(self.placeholder, self.display_widget)
        self.display_label.setStyleSheet("""
            QLabel {
                color: rgba(255, 255, 255, 0.8);
                font-size: 13px;
                background: transparent;
                border: none;
            }
        """)
        display_layout.addWidget(self.display_label, 1)

        # 下拉箭头
        self.arrow_label = QLabel("▼", self.display_widget)
        self.arrow_label.setStyleSheet("""
            QLabel {
                color: rgba(255, 255, 255, 0.5);
                font-size: 10px;
                background: transparent;
                border: none;
            }
        """)
        self.arrow_label.setFixedWidth(15)
        display_layout.addWidget(self.arrow_label)

        self.main_layout.addWidget(self.display_widget)

        # 连接点击事件
        self.display_widget.mousePressEvent = self._on_display_clicked

    def _on_display_clicked(self, event):
        """显示区域点击事件"""
        self._show_tree_popup()

    def _show_tree_popup(self):
        """显示树形弹出窗口"""
        if self._tree_popup is not None:
            self._close_popup()
            return

        # 创建弹出窗口
        self._tree_popup = QFrame(self.window())
        self._tree_popup.setWindowFlags(Qt.WindowType.Popup)
        self._tree_popup.setFrameShape(QFrame.Shape.StyledPanel)
        self._tree_popup.setStyleSheet("""
            QFrame {
                background-color: #2d2d30;
                border: 1px solid #3e3e42;
                border-radius: 4px;
            }
        """)

        # 弹出窗口布局
        popup_layout = QVBoxLayout(self._tree_popup)
        popup_layout.setSpacing(0)
        popup_layout.setContentsMargins(1, 1, 1, 1)

        # 创建树形控件
        self.tree_widget = QTreeWidget()
        self.tree_widget.setHeaderHidden(True)
        self._apply_tree_style()

        # 设置树形控件大小
        self.tree_widget.setFixedWidth(self.width())
        self.tree_widget.setMinimumHeight(150)
        self.tree_widget.setMaximumHeight(300)

        # 连接树形控件事件
        self.tree_widget.itemClicked.connect(self._on_item_selected)

        popup_layout.addWidget(self.tree_widget)

        # 计算弹出位置
        global_pos = self.mapToGlobal(self.rect().bottomLeft())
        self._tree_popup.move(global_pos)

        # 显示弹出窗口
        self._tree_popup.show()

        # 加载树数据
        self._load_tree_data()

        # 更新箭头方向
        self.arrow_label.setText("▲")

    def _close_popup(self):
        """关闭弹出窗口"""
        if self._tree_popup is not None:
            self._tree_popup.close()
            self._tree_popup = None
            self.arrow_label.setText("▼")

    def _apply_tree_style(self):
        """应用树形控件样式（复用HTTP左侧容器的样式）"""
        self.tree_widget.setStyleSheet("""
            QTreeWidget {
                background: transparent;
                color: rgba(255, 255, 255, 0.8);
                font-size: 14px;
                outline: none;
                border: none;
            }
            QTreeWidget::item {
                height: 30px;
                padding-left: 6px;
                padding-right: 6px;
                border: none;
                border-bottom: 1px solid rgba(255, 255, 255, 0.05);
            }
            QTreeWidget::item:hover {
                background: rgba(255, 255, 255, 0.1);
                border: none;
                border-bottom: 1px solid rgba(255, 255, 255, 0.05);
                border-radius: 6px;
            }
            QTreeWidget::item:selected {
                background: rgba(255, 255, 255, 0.15);
                border: none;
                border-bottom: 1px solid rgba(255, 255, 255, 0.05);
                border-radius: 6px;
            }
            QTreeWidget::item:selected:active {
                background: rgba(255, 255, 255, 0.15);
                border: none;
                border-bottom: 1px solid rgba(255, 255, 255, 0.05);
                border-radius: 6px;
            }
            QScrollBar:vertical {
                background: rgba(34, 36, 39, 0.8);
                width: 8px;
                border-radius: 4px;
            }
            QScrollBar::handle:vertical {
                background: rgba(128, 128, 128, 0.5);
                border-radius: 4px;
            }
            QScrollBar::handle:vertical:hover {
                background: rgba(128, 128, 128, 0.8);
            }
            QScrollBar::sub-line:vertical, QScrollBar::add-line:vertical {
                background: none;
            }
        """)

    def _load_tree_data(self):
        """加载树形数据"""
        self.tree_widget.clear()
        self._items_data = {}

        # 创建根节点
        root_item = QTreeWidgetItem(self.tree_widget, ["📁 根目录"])
        root_item.setExpanded(True)
        self._items_data["根目录"] = None

        try:
            from utils.http_db_manager import get_http_db_manager
            db_manager = get_http_db_manager()

            # 获取所有目录
            directories = db_manager.get_all_directories()

            if directories:
                # 创建目录ID到树节点的映射
                item_map = {None: root_item}

                # 首先创建所有节点
                for directory in directories:
                    # 处理不同长度的目录元组
                    if len(directory) == 4:
                        directory_id, name, parent_id, created_at = directory
                        sort_order = 0  # 默认排序顺序
                    elif len(directory) == 5:
                        directory_id, name, parent_id, sort_order, created_at = directory
                    else:
                        continue  # 跳过格式不正确的目录
                    
                    item = QTreeWidgetItem([f"📁 {name}"])
                    item.setData(0, Qt.ItemDataRole.UserRole, directory_id)
                    item_map[directory_id] = item

                    # 获取完整路径
                    directory_path = db_manager.get_directory_path(directory_id)
                    self._items_data[directory_path] = directory_id

                # 然后构建父子关系
                for directory in directories:
                    # 处理不同长度的目录元组
                    if len(directory) == 4:
                        directory_id, name, parent_id, created_at = directory
                    elif len(directory) == 5:
                        directory_id, name, parent_id, sort_order, created_at = directory
                    else:
                        continue  # 跳过格式不正确的目录
                    
                    parent_item = item_map.get(parent_id, root_item)
                    parent_item.addChild(item_map[directory_id])
                    parent_item.setExpanded(True)

        except Exception:
            # 处理异常
            pass

    def _on_item_selected(self, item, column):
        """树节点选中事件"""
        text = item.text(0)
        # 移除图标前缀
        if text.startswith("📁 "):
            text = text[2:]

        # 查找完整路径
        full_path = self._get_full_path(item)

        # 获取数据
        data = item.data(0, Qt.ItemDataRole.UserRole)

        # 更新显示
        self._current_text = full_path
        self._current_data = data
        self.display_label.setText(full_path)
        self.display_label.setStyleSheet("""
            QLabel {
                color: rgba(255, 255, 255, 1.0);
                font-size: 13px;
                background: transparent;
                border: none;
            }
        """)

        # 关闭弹出窗口
        self._close_popup()

        # 发送信号
        self.selection_changed.emit(full_path, data)

    def _get_full_path(self, item):
        """获取节点的完整路径"""
        parts = []
        current = item

        while current:
            text = current.text(0)
            if text.startswith("📁 "):
                text = text[2:]
            parts.insert(0, text)
            current = current.parent()

        return "/".join(parts)

    def current_text(self):
        """获取当前选中的文本"""
        return self._current_text

    def current_data(self):
        """获取当前选中的数据"""
        return self._current_data

    def set_current_text(self, text):
        """设置当前选中的文本"""
        self._current_text = text
        self.display_label.setText(text)
        self.display_label.setStyleSheet("""
            QLabel {
                color: rgba(255, 255, 255, 1.0);
                font-size: 13px;
                background: transparent;
                border: none;
            }
        """)

    def refresh(self):
        """刷新树形数据"""
        if self._tree_popup is not None:
            self._load_tree_data()

    def hide_popup(self):
        """隐藏弹出窗口（供外部调用）"""
        self._close_popup()

    def resizeEvent(self, event):
        """重写大小改变事件，更新弹出窗口宽度"""
        super().resizeEvent(event)
        if self._tree_popup is not None and self.tree_widget is not None:
            self.tree_widget.setFixedWidth(self.width())
            self._tree_popup.adjustSize()
