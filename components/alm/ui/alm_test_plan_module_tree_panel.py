from __future__ import annotations

from PyQt6.QtCore import Qt, QSize, pyqtSignal
from PyQt6.QtGui import QBrush, QColor
from PyQt6.QtWidgets import (
    QAbstractItemView,
    QApplication,
    QFrame,
    QLabel,
    QStyle,
    QTreeWidget,
    QTreeWidgetItem,
    QVBoxLayout,
    QWidget,
)

from components.alm.ui.cursor_helper import apply_pointer_cursor
from components.alm.http.alm_surface_styles import alm_test_plan_module_tree_panel_style
from components.alm.http.alm_test_plan_module_tree import (
    TestPlanModuleSelection,
    TestPlanModuleTreeNode,
    build_test_plan_module_tree,
    selection_for_node,
)
from utils.qt_font_utils import ensure_positive_point_size
from components.alm.theme_bridge import global_theme_manager


class AlmTestPlanModuleTreePanel(QWidget):
    """测试计划详情左侧「功能模块」树。"""

    selection_changed = pyqtSignal(object)

    _ROLE_NODE_ID = int(Qt.ItemDataRole.UserRole)
    _ROLE_KIND = int(Qt.ItemDataRole.UserRole) + 1
    _ROLE_FULL_LABEL = int(Qt.ItemDataRole.UserRole) + 2

    _MIN_WIDTH = 236
    _INDENTATION = 18
    _ROW_HEIGHT = 28

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("AlmTestPlanModuleTreePanel")
        self.setMinimumWidth(self._MIN_WIDTH)
        self._root_node: TestPlanModuleTreeNode | None = None
        self._suppress_signal = False

        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)

        self._title = QLabel("功能模块", self)
        self._title.setObjectName("AlmTestPlanModuleTreeTitle")
        layout.addWidget(self._title)

        self._tree = QTreeWidget(self)
        self._tree.setObjectName("AlmTestPlanModuleTree")
        self._tree.setHeaderHidden(True)
        self._tree.setRootIsDecorated(True)
        self._tree.setIndentation(self._INDENTATION)
        self._tree.setAnimated(False)
        self._tree.setUniformRowHeights(True)
        self._tree.setTextElideMode(Qt.TextElideMode.ElideNone)
        self._tree.setHorizontalScrollMode(QAbstractItemView.ScrollMode.ScrollPerPixel)
        self._tree.setVerticalScrollMode(QAbstractItemView.ScrollMode.ScrollPerPixel)
        self._tree.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAsNeeded)
        self._tree.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAsNeeded)
        self._tree.setFrameShape(QFrame.Shape.NoFrame)
        self._tree.setIconSize(QSize(14, 14))
        self._tree.itemSelectionChanged.connect(self._on_item_selection_changed)
        apply_pointer_cursor(self._tree)
        from components.scrollbar_helper import install_custom_scrollbars

        install_custom_scrollbars(self._tree)
        layout.addWidget(self._tree, 1)

        self.apply_theme()

    def apply_theme(self) -> None:
        self.setStyleSheet(alm_test_plan_module_tree_panel_style())
        font = ensure_positive_point_size(self._tree.font(), default_pt=12)
        self._tree.setFont(font)
        self._tree.style().unpolish(self._tree)
        self._tree.style().polish(self._tree)
        self._tree.viewport().update()
        self._apply_tree_item_colors()

    def _style(self) -> QStyle | None:
        app = QApplication.instance()
        if app is None:
            return None
        return app.style()

    def _apply_tree_item_colors(self) -> None:
        try:
            accent = QColor(str(global_theme_manager.tokens.accent))
            text = QColor(str(global_theme_manager.tokens.text_primary))
        except Exception:
            accent = QColor(24, 144, 255)
            text = QColor(26, 29, 33)
        for index in range(self._tree.topLevelItemCount()):
            self._paint_item_recursive(self._tree.topLevelItem(index), text, accent)

    def _paint_item_recursive(
        self,
        item: QTreeWidgetItem | None,
        text: QColor,
        accent: QColor,
    ) -> None:
        if item is None:
            return
        kind = str(item.data(0, self._ROLE_KIND) or "")
        selected = item.isSelected()
        if kind == "all" and not selected:
            item.setForeground(0, QBrush(accent))
            font = item.font(0)
            font.setBold(True)
            item.setFont(0, font)
        elif not selected:
            item.setForeground(0, QBrush(text))
            font = item.font(0)
            font.setBold(False)
            item.setFont(0, font)
        for index in range(item.childCount()):
            self._paint_item_recursive(item.child(index), text, accent)

    def set_loading(self, loading: bool) -> None:
        if loading:
            self._suppress_signal = True
            self._tree.clear()
            loading_item = QTreeWidgetItem(["加载中…"])
            loading_item.setFlags(Qt.ItemFlag.NoItemFlags)
            self._tree.addTopLevelItem(loading_item)
            self._suppress_signal = False
            return
        if self._root_node is None:
            self.clear()

    def clear(self) -> None:
        self._root_node = None
        self._suppress_signal = True
        self._tree.clear()
        self._suppress_signal = False

    def set_modules(self, modules: list[dict]) -> None:
        self._root_node = build_test_plan_module_tree(modules)
        self._suppress_signal = True
        self._tree.clear()
        root_item = self._add_node_item(self._root_node)
        if root_item is not None:
            self._tree.addTopLevelItem(root_item)
            self._expand_item_recursive(root_item)
            self._tree.setCurrentItem(root_item)
            self._tree.scrollToItem(root_item, QAbstractItemView.ScrollHint.PositionAtTop)
            self._resize_tree_column()
        self._apply_tree_item_colors()
        self._suppress_signal = False
        self._emit_selection_for_current()

    def _resize_tree_column(self) -> None:
        self._tree.resizeColumnToContents(0)
        width = max(self._MIN_WIDTH - 24, self._tree.columnWidth(0) + 12)
        self._tree.setColumnWidth(0, width)

    def _expand_item_recursive(self, item: QTreeWidgetItem | None) -> None:
        if item is None:
            return
        self._tree.expandItem(item)
        for index in range(item.childCount()):
            self._expand_item_recursive(item.child(index))

    def _apply_item_icon(self, item: QTreeWidgetItem, kind: str) -> None:
        style = self._style()
        if style is None:
            return
        if kind == "all":
            item.setIcon(0, style.standardIcon(QStyle.StandardPixmap.SP_DirHomeIcon))
        elif kind == "library" or (kind == "module" and item.childCount() > 0):
            item.setIcon(0, style.standardIcon(QStyle.StandardPixmap.SP_DirIcon))
        else:
            item.setIcon(0, style.standardIcon(QStyle.StandardPixmap.SP_FileIcon))

    def _add_node_item(self, node: TestPlanModuleTreeNode) -> QTreeWidgetItem | None:
        item = QTreeWidgetItem([node.label])
        item.setData(0, self._ROLE_NODE_ID, node.node_id)
        item.setData(0, self._ROLE_KIND, node.kind)
        item.setData(0, self._ROLE_FULL_LABEL, node.label)
        item.setToolTip(0, node.label)
        item.setSizeHint(0, QSize(0, self._ROW_HEIGHT))
        for child in node.children:
            child_item = self._add_node_item(child)
            if child_item is not None:
                item.addChild(child_item)
        self._apply_item_icon(item, node.kind)
        return item

    def _node_for_item(self, item: QTreeWidgetItem | None) -> TestPlanModuleTreeNode | None:
        if item is None or self._root_node is None:
            return None
        node_id = str(item.data(0, self._ROLE_NODE_ID) or "")
        if not node_id:
            return None
        return self._find_node(self._root_node, node_id)

    def _find_node(self, node: TestPlanModuleTreeNode, node_id: str) -> TestPlanModuleTreeNode | None:
        if node.node_id == node_id:
            return node
        for child in node.children:
            found = self._find_node(child, node_id)
            if found is not None:
                return found
        return None

    def _on_item_selection_changed(self) -> None:
        if self._suppress_signal:
            return
        self._apply_tree_item_colors()
        self._emit_selection_for_current()

    def _emit_selection_for_current(self) -> None:
        items = self._tree.selectedItems()
        item = items[0] if items else None
        node = self._node_for_item(item)
        if node is None:
            self.selection_changed.emit(None)
            return
        self.selection_changed.emit(selection_for_node(node))
