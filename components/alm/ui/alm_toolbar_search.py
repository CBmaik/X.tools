"""ALM 工具栏搜索：图标 ⇄ 输入框切换，与筛选区搜索共用同一套提交逻辑。"""

from __future__ import annotations

from PyQt6.QtCore import QSize, Qt, pyqtSignal
from PyQt6.QtWidgets import QFrame, QHBoxLayout, QSizePolicy, QWidget

from .cursor_helper import apply_pointer_cursor
from components.alm.ui.line_icon_button import IconButton as LineIconButton
from components.common.close_x_button import CloseXButton, close_x_centering_qss
from .searchable_filter_combo import _CompositionAwareLineEdit

# 与工具栏同步/筛选图标按钮高度一致（icon_button 默认 28px）
TOOLBAR_CONTROL_HEIGHT = 28
# 内框略矮于外层，预留 1px 空间避免底边框被父级裁切
TOOLBAR_SEARCH_BOX_HEIGHT = 26


class AlmToolbarSearchWidget(QWidget):
    """默认显示搜索图标；展开后为输入框 + 关闭按钮。"""

    search_committed = pyqtSignal(str)

    _COLLAPSED_WIDTH = 32
    _EXPANDED_WIDTH = 168

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("AlmToolbarSearch")
        self._expanded = False
        self._suppress_commit = False
        self.setSizePolicy(QSizePolicy.Policy.Fixed, QSizePolicy.Policy.Fixed)
        self._apply_outer_size(collapsed=True)

        root = QHBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)

        self._toggle_btn = LineIconButton(LineIconButton.ICON_SEARCH, self)
        self._toggle_btn.setFixedSize(32, TOOLBAR_CONTROL_HEIGHT)
        self._toggle_btn.set_icon_size(15)
        self._toggle_btn.set_line_width(1.45)
        self._toggle_btn.setToolTip("搜索")
        apply_pointer_cursor(self._toggle_btn)
        self._toggle_btn.clicked.connect(self._expand)
        root.addWidget(self._toggle_btn, 0, Qt.AlignmentFlag.AlignVCenter)

        self._expanded_box = QFrame(self)
        self._expanded_box.setObjectName("AlmToolbarSearchBox")
        self._expanded_box.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        self._expanded_box.setFixedSize(self._EXPANDED_WIDTH, TOOLBAR_SEARCH_BOX_HEIGHT)
        self._expanded_box.hide()
        expanded_layout = QHBoxLayout(self._expanded_box)
        expanded_layout.setContentsMargins(6, 3, 2, 3)
        expanded_layout.setSpacing(2)

        self._search_input = _CompositionAwareLineEdit(self._expanded_box)
        self._search_input.setObjectName("AlmToolbarSearchInput")
        self._search_input.setPlaceholderText("关键词搜索")
        self._search_input.setClearButtonEnabled(True)
        self._search_input.setFixedHeight(18)
        self._search_input.setSizePolicy(
            QSizePolicy.Policy.Expanding,
            QSizePolicy.Policy.Fixed,
        )
        self._search_input.committed_text_changed.connect(self._on_input_committed)
        expanded_layout.addWidget(self._search_input, 1, Qt.AlignmentFlag.AlignVCenter)

        self._close_btn = CloseXButton(self._expanded_box)
        self._close_btn.setObjectName("AlmToolbarSearchClose")
        self._close_btn.setFixedSize(18, 18)
        self._close_btn.setToolTip("清除并收起")
        apply_pointer_cursor(self._close_btn)
        self._close_btn.clicked.connect(self._on_clear_clicked)
        expanded_layout.addWidget(self._close_btn, 0, Qt.AlignmentFlag.AlignVCenter)

        root.addWidget(self._expanded_box, 0, Qt.AlignmentFlag.AlignVCenter)

    def apply_theme(self) -> None:
        from components.alm.http.alm_list_styles import build_alm_toolbar_search_style
        from components.alm.http.alm_surface_styles import alm_sync_btn_style
        from components.alm.theme_bridge import global_theme_manager

        btn_style = alm_sync_btn_style()
        self._toggle_btn.setStyleSheet(btn_style)
        self._toggle_btn.refresh_theme()
        self._close_btn.setStyleSheet(f"{btn_style}\n{close_x_centering_qss()}")
        self.setStyleSheet(
            build_alm_toolbar_search_style(
                global_theme_manager.tokens,
                is_dark=global_theme_manager.is_dark,
            )
        )
        self.raise_()

    def is_expanded(self) -> bool:
        return bool(self._expanded)

    def sizeHint(self) -> QSize:  # noqa: N802 — Qt API
        width = self._EXPANDED_WIDTH if self._expanded else self._COLLAPSED_WIDTH
        return QSize(width, TOOLBAR_CONTROL_HEIGHT)

    def minimumSizeHint(self) -> QSize:  # noqa: N802
        return self.sizeHint()

    def _apply_outer_size(self, *, collapsed: bool) -> None:
        width = self._COLLAPSED_WIDTH if collapsed else self._EXPANDED_WIDTH
        self.setFixedSize(width, TOOLBAR_CONTROL_HEIGHT)

    def search_text(self) -> str:
        return self._search_input.text().strip()

    def set_search_text(self, text: str) -> None:
        normalized = str(text or "").strip()
        self._suppress_commit = True
        try:
            self._search_input.setText(normalized)
        finally:
            self._suppress_commit = False

    def collapse(self) -> None:
        if not self._expanded:
            return
        self._expanded = False
        self._expanded_box.hide()
        self._toggle_btn.show()
        self._apply_outer_size(collapsed=True)

    def expand(self) -> None:
        self._expand()

    def _expand(self) -> None:
        self._expanded = True
        self._apply_outer_size(collapsed=False)
        self._toggle_btn.hide()
        self._expanded_box.show()
        self._search_input.setFocus()

    def _collapse(self) -> None:
        self.collapse()

    def _clear_search_and_commit(self) -> None:
        had_query = bool(self.search_text())
        self._suppress_commit = True
        try:
            self._search_input.clear()
        finally:
            self._suppress_commit = False
        if had_query:
            self.search_committed.emit("")

    def _on_clear_clicked(self) -> None:
        self._clear_search_and_commit()
        self.collapse()

    def _on_input_committed(self, text: str) -> None:
        if self._suppress_commit:
            return
        self.search_committed.emit(str(text or "").strip())
