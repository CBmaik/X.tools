"""BI 左侧预览卡片面板（从 ST WorkspaceLeftPanel 精简迁入）。"""

from __future__ import annotations

from PyQt6.QtCore import Qt, pyqtSignal
from PyQt6.QtGui import QMouseEvent
from PyQt6.QtWidgets import QFrame, QHBoxLayout, QLabel, QLineEdit, QVBoxLayout, QWidget

from components.alm.http.alm_surface_styles import (
    alm_heading_style,
    http_preview_card_style,
    http_preview_card_subtitle_style,
    http_preview_card_title_style,
)
from components.alm.http.alm_ui_constants import (
    LEFT_SIDEBAR_CARD_MARGIN_H,
    LEFT_SIDEBAR_CARD_MARGIN_V,
    LEFT_SIDEBAR_CARD_MIN_HEIGHT,
)
from components.alm.ui.cursor_helper import apply_pointer_cursor
from utils.style_manager import global_style_manager

BI_PREVIEW_ITEMS = (
    "系统测试反馈邮件",
    "缺陷可视化数据",
    "工作项可视化数据",
    "线上BUG逃逸率",
)


class _HttpPreviewCard(QFrame):
    clicked = pyqtSignal()

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("HttpPreviewCard")
        apply_pointer_cursor(self)
        self._corner_host = QWidget(self)
        self._corner_host.setObjectName("HttpPreviewCardCornerHost")
        corner_layout = QHBoxLayout(self._corner_host)
        corner_layout.setContentsMargins(0, 0, 0, 0)
        corner_layout.setSpacing(0)
        self._apply_card_style()

    def set_corner_button(self, button: QWidget | None) -> None:
        layout = self._corner_host.layout()
        if layout is None:
            return
        while layout.count():
            item = layout.takeAt(0)
            widget = item.widget()
            if widget is not None:
                widget.setParent(None)
        if button is not None:
            layout.addWidget(button, 0, Qt.AlignmentFlag.AlignTop | Qt.AlignmentFlag.AlignRight)

    def set_selected(self, selected: bool) -> None:
        self.setProperty("selected", bool(selected))
        self._apply_card_style()

    def _apply_card_style(self) -> None:
        self.setStyleSheet(http_preview_card_style(selected=bool(self.property("selected"))))

    def mousePressEvent(self, event: QMouseEvent | None) -> None:  # noqa: N802
        if event is not None and event.button() == Qt.MouseButton.LeftButton:
            self.clicked.emit()
        super().mousePressEvent(event)


class BiLeftPanel(QWidget):
    """左侧预览卡片列表；选中后通知右侧切换子页。"""

    preview_item_selected = pyqtSignal(int, str)

    def __init__(
        self,
        parent: QWidget | None = None,
        *,
        title: str = "BI",
        items: list[str] | tuple[str, ...] | None = None,
        default_index: int = 0,
    ) -> None:
        super().__init__(parent)
        self.setObjectName("BiLeftPanel")
        self._items = list(items or BI_PREVIEW_ITEMS)
        self._cards: list[_HttpPreviewCard] = []
        self._subtitles: list[QLabel] = []
        self._card_body_widgets: dict[int, QWidget] = {}
        self._selected_index = -1

        self.setStyleSheet(global_style_manager.get_style("window", "left_container"))
        from utils.left_container.layout_constants import (
            LEFT_BODY_MARGIN_BOTTOM,
            LEFT_BODY_MARGIN_H,
            LEFT_TOP_BAR_GAP_BELOW,
            LEFT_TOP_BAR_HEIGHT,
            left_top_bar_margins,
        )

        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)

        top_bar = QWidget(self)
        top_bar.setObjectName("BiLeftTopBar")
        top_bar.setFixedHeight(LEFT_TOP_BAR_HEIGHT)
        title_bar = QHBoxLayout(top_bar)
        title_bar.setContentsMargins(*left_top_bar_margins())
        title_bar.setSpacing(8)
        heading = QLabel(title)
        heading.setObjectName("HttpPreviewHeading")
        heading.setStyleSheet(alm_heading_style())
        title_bar.addWidget(heading)
        title_bar.addStretch(1)
        layout.addWidget(top_bar)

        gap = QWidget(self)
        gap.setFixedHeight(LEFT_TOP_BAR_GAP_BELOW)
        gap.setStyleSheet("background: transparent;")
        layout.addWidget(gap)

        body = QWidget(self)
        body.setObjectName("BiLeftBody")
        body_layout = QVBoxLayout(body)
        body_layout.setContentsMargins(
            LEFT_BODY_MARGIN_H, 0, LEFT_BODY_MARGIN_H, LEFT_BODY_MARGIN_BOTTOM
        )
        body_layout.setSpacing(12)

        search = QLineEdit()
        search.setObjectName("HttpPreviewSearch")
        search.setPlaceholderText("Search UI preview")
        search.setStyleSheet(global_style_manager.get_style("input", "default"))
        body_layout.addWidget(search)

        for index, item in enumerate(self._items):
            card = _HttpPreviewCard(self)
            card.setMinimumHeight(LEFT_SIDEBAR_CARD_MIN_HEIGHT)
            card_layout = QVBoxLayout(card)
            card_layout.setContentsMargins(
                LEFT_SIDEBAR_CARD_MARGIN_H,
                LEFT_SIDEBAR_CARD_MARGIN_V,
                LEFT_SIDEBAR_CARD_MARGIN_H,
                LEFT_SIDEBAR_CARD_MARGIN_V,
            )
            card_layout.setSpacing(4)

            header_row = QHBoxLayout()
            header_row.setContentsMargins(0, 0, 0, 0)
            header_row.setSpacing(6)
            name = QLabel(item)
            name.setObjectName("HttpPreviewCardTitle")
            name.setStyleSheet(http_preview_card_title_style())
            header_row.addWidget(name, 1, Qt.AlignmentFlag.AlignVCenter)
            header_row.addWidget(
                card._corner_host,
                0,
                Qt.AlignmentFlag.AlignTop | Qt.AlignmentFlag.AlignRight,
            )
            card_layout.addLayout(header_row)

            state = QLabel("Pure UI preview")
            state.setObjectName("HttpPreviewCardSubtitle")
            state.setStyleSheet(http_preview_card_subtitle_style())
            card_layout.addWidget(state)
            self._subtitles.append(state)
            body_layout.addWidget(card)
            self._cards.append(card)
            card.clicked.connect(lambda _checked=False, i=index: self._on_card_clicked(i))

        body_layout.addStretch(1)
        layout.addWidget(body, 1)

        if self._cards:
            bounded_default = max(0, min(default_index, len(self._cards) - 1))
            self.set_selected_preview_index(bounded_default, emit_signal=False)

    def set_selected_preview_index(self, index: int, *, emit_signal: bool = True) -> None:
        if not self._cards:
            return
        bounded = max(0, min(int(index), len(self._cards) - 1))
        self._selected_index = bounded
        for card_index, card in enumerate(self._cards):
            card.set_selected(card_index == bounded)
        if emit_signal:
            self.preview_item_selected.emit(bounded, self._items[bounded])

    def set_card_corner_button(self, index: int, button: QWidget | None) -> None:
        if index < 0 or index >= len(self._cards):
            return
        self._cards[index].set_corner_button(button)

    def set_card_body_widget(self, index: int, widget: QWidget | None) -> None:
        if index < 0 or index >= len(self._cards):
            return
        card = self._cards[index]
        layout = card.layout()
        if layout is None:
            return

        previous = self._card_body_widgets.pop(index, None)
        if previous is not None:
            layout.removeWidget(previous)
            previous.setParent(None)

        if index < len(self._subtitles):
            subtitle = self._subtitles[index]
            if widget is None:
                subtitle.show()
            else:
                subtitle.hide()

        if widget is None:
            return

        self._card_body_widgets[index] = widget
        layout.addWidget(widget)

    def _on_card_clicked(self, index: int) -> None:
        self.set_selected_preview_index(index)

    def apply_theme(self) -> None:
        apply_bi_left_panel_theme(self)


def apply_bi_left_panel_theme(panel: QWidget | None) -> None:
    if panel is None:
        return
    panel.setStyleSheet(global_style_manager.get_style("window", "left_container"))
    heading = panel.findChild(QLabel, "HttpPreviewHeading")
    if heading is not None:
        heading.setStyleSheet(alm_heading_style())
    search = panel.findChild(QLineEdit, "HttpPreviewSearch")
    if search is not None:
        search.setStyleSheet(global_style_manager.get_style("input", "default"))
    for card in panel.findChildren(QFrame, "HttpPreviewCard"):
        if isinstance(card, _HttpPreviewCard):
            card._apply_card_style()
        else:
            card.setStyleSheet(http_preview_card_style())
        title_lbl = card.findChild(QLabel, "HttpPreviewCardTitle")
        if title_lbl is not None:
            title_lbl.setStyleSheet(http_preview_card_title_style())
        sub_lbl = card.findChild(QLabel, "HttpPreviewCardSubtitle")
        if sub_lbl is not None:
            sub_lbl.setStyleSheet(http_preview_card_subtitle_style())
    from components.alm.ui.line_icon_button import IconButton

    for button in panel.findChildren(IconButton, "BiMetricVisibilityButton"):
        button.refresh_theme()
    from components.bi.bi_metric_ai_summary_card import BiMetricAiSummaryCard

    for summary in panel.findChildren(BiMetricAiSummaryCard):
        summary.apply_theme()
