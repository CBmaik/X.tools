"""BI 指标可见性悬浮菜单：拖拽排序 + 复选框 + 指标名称。"""

from __future__ import annotations

from collections.abc import Callable

from PyQt6.QtCore import QPoint, Qt
from PyQt6.QtWidgets import QFrame, QLabel, QVBoxLayout, QWidget

from components.bi.bi_metric_styles import bi_metric_visibility_popup_stylesheet
from components.bi.bi_metric_types import BiMetricDefinition
from components.common.checkbox_reorder_popup import ROW_HEIGHT, CheckboxReorderList
from components.common.rounded_popup_shell import RoundedPopupShellMixin


class BiMetricVisibilityPopup(RoundedPopupShellMixin, QFrame):
    ROW_HEIGHT = ROW_HEIGHT
    HEADER_HEIGHT = 28
    MAX_VISIBLE_ROWS = 8
    _active_instances: list["BiMetricVisibilityPopup"] = []

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent, Qt.WindowType.Popup | Qt.WindowType.FramelessWindowHint)
        self.setObjectName("BiMetricVisibilityPopup")
        self._init_rounded_shell()
        self._anchor: QWidget | None = None
        self._metrics_by_key: dict[str, BiMetricDefinition] = {}
        self._on_toggle: Callable[[str, bool], bool] | None = None
        self._on_reorder: Callable[[list[str]], None] | None = None
        BiMetricVisibilityPopup._active_instances.append(self)
        self.destroyed.connect(self._on_destroyed)

        outer = QVBoxLayout(self)
        outer.setContentsMargins(8, 8, 8, 8)
        outer.setSpacing(6)

        self._header_label = QLabel("指标显示", self)
        self._header_label.setObjectName("BiMetricVisibilityHeader")
        outer.addWidget(self._header_label, 0)

        self._list = CheckboxReorderList(self)
        self._list.setObjectName("BiMetricVisibilityListHost")
        self._list.scroll_area().setObjectName("BiMetricVisibilityScroll")
        self._list.item_toggled.connect(self._handle_toggle)
        self._list.order_changed.connect(self._handle_reorder)
        outer.addWidget(self._list, 1)
        self.apply_theme()

    @classmethod
    def instances(cls) -> list["BiMetricVisibilityPopup"]:
        return [item for item in cls._active_instances if item is not None]

    def _on_destroyed(self, *_args) -> None:
        try:
            BiMetricVisibilityPopup._active_instances.remove(self)
        except ValueError:
            pass

    def apply_theme(self) -> None:
        self.setStyleSheet(bi_metric_visibility_popup_stylesheet())
        self.invalidate_rounded_shell()
        self._list.apply_theme()

    def open_with_metrics(
        self,
        anchor: QWidget,
        metrics: list[BiMetricDefinition],
        visible_keys: set[str],
        *,
        on_toggle: Callable[[str, bool], bool],
        on_reorder: Callable[[list[str]], None] | None = None,
    ) -> None:
        self._anchor = anchor
        self._on_toggle = on_toggle
        self._on_reorder = on_reorder
        self._metrics_by_key = {metric.key: metric for metric in metrics}
        items = [(metric.key, metric.title) for metric in metrics]
        self._list.set_items(items, checked_keys=set(visible_keys))
        self._resize_to_content(len(metrics))
        self._show_below_anchor()
        self.show()

    def set_metric_checked(self, metric_key: str, checked: bool) -> None:
        self._list.set_item_checked(metric_key, checked)

    def _handle_toggle(self, metric_key: str, checked: bool) -> None:
        if self._on_toggle is None:
            return
        accepted = self._on_toggle(metric_key, checked)
        if accepted:
            return
        self._list.set_item_checked(metric_key, not checked)

    def _handle_reorder(self, keys: list[str]) -> None:
        if self._on_reorder is not None:
            self._on_reorder(list(keys))

    def _resize_to_content(self, row_count: int) -> None:
        visible_rows = max(1, min(row_count, self.MAX_VISIBLE_ROWS))
        checked = self._list.checked_map()
        # Prefer fixed row height for stable popup size.
        row_height = self.ROW_HEIGHT
        self._list.scroll_area().setFixedHeight(visible_rows * row_height + 4)

        max_width = 260
        for key in self._list.ordered_keys():
            metric = self._metrics_by_key.get(key)
            if metric is not None:
                max_width = max(max_width, len(metric.title) * 8 + 80)
        del checked
        anchor_width = self._anchor.width() if self._anchor is not None else 0
        pad = self.shell_shadow_pad()
        content_w = max(260, min(max(max_width, anchor_width + 40), 380))
        self.setFixedWidth(content_w + pad * 2)

    def _show_below_anchor(self) -> None:
        if self._anchor is None:
            return
        pad = self.shell_shadow_pad()
        anchor_rect = self._anchor.rect()
        global_top_right = self._anchor.mapToGlobal(
            QPoint(anchor_rect.width() + pad, anchor_rect.height() + 6 - pad)
        )
        self.move(global_top_right.x() - self.width(), global_top_right.y())
