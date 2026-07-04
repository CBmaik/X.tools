"""批量工具栏：ValueEditWidget 与操作按钮区的间距/宽度联动。"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Callable, Optional

from PyQt6.QtCore import Qt
from PyQt6.QtWidgets import (
    QHBoxLayout,
    QLabel,
    QPushButton,
    QSizePolicy,
    QWidget,
    QWIDGETSIZE_MAX,
)

from components.common.edit_widget_styles import (
    BATCH_TOOLBAR_LAYOUT_V_MARGIN_PX,
    BATCH_TOOLBAR_ROW_HEIGHT_PX,
    BATCH_TOOLBAR_VALUE_WRAP_HEIGHT_PX,
    BATCH_TOOLBAR_VALUE_WRAP_INSET_PX,
)
from components.common.value_edit_config import (
    BATCH_TOOLBAR_DUAL_MIN_WIDTH_PX,
    BATCH_TOOLBAR_DUAL_SPACING_PX,
    BATCH_TOOLBAR_HINT_CHROME_PX,
    BATCH_TOOLBAR_SOLO_SPACING_PX,
)
from components.value_edit_widget import ValueEditWidget


@dataclass(frozen=True)
class BatchToolbarLeftWidgets:
    batch_toolbar_left: QWidget
    batch_toolbar_left_layout: QHBoxLayout
    points_value_wrap: QWidget
    value_edit_widget: ValueEditWidget
    common_actions_wrap: QWidget
    save_btn: QPushButton
    delete_btn: QPushButton
    cancel_btn: QPushButton
    count_label: Optional[QLabel] = None


def create_batch_toolbar_left(
    parent: QWidget,
    *,
    horizontal_padding: int,
    include_count_label: bool = False,
) -> BatchToolbarLeftWidgets:
    """构建批量工具栏左侧：值编辑区 + 保存/删除/取消。"""
    batch_toolbar_left = QWidget(parent)
    batch_toolbar_left.setFixedHeight(BATCH_TOOLBAR_ROW_HEIGHT_PX)
    batch_toolbar_left_layout = QHBoxLayout(batch_toolbar_left)
    batch_toolbar_left_layout.setContentsMargins(
        horizontal_padding,
        BATCH_TOOLBAR_LAYOUT_V_MARGIN_PX,
        horizontal_padding,
        BATCH_TOOLBAR_LAYOUT_V_MARGIN_PX,
    )
    batch_toolbar_left_layout.setSpacing(8)
    batch_toolbar_left_layout.setAlignment(
        Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter
    )

    points_value_wrap = QWidget(batch_toolbar_left)
    points_value_wrap.setFixedHeight(BATCH_TOOLBAR_VALUE_WRAP_HEIGHT_PX)
    points_value_layout = QHBoxLayout(points_value_wrap)
    inset = BATCH_TOOLBAR_VALUE_WRAP_INSET_PX
    points_value_layout.setContentsMargins(inset, inset, inset, inset)
    points_value_layout.setSpacing(0)
    points_value_layout.setAlignment(
        Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter
    )

    value_edit_widget = ValueEditWidget(points_value_wrap, value_type='固定', value='')
    points_value_layout.addWidget(value_edit_widget)
    wire_batch_value_edit_layout(
        value_edit_widget, points_value_wrap, batch_toolbar_left_layout
    )

    common_actions_wrap = QWidget(batch_toolbar_left)
    common_actions_wrap.setFixedHeight(BATCH_TOOLBAR_VALUE_WRAP_HEIGHT_PX)
    common_actions_layout = QHBoxLayout(common_actions_wrap)
    common_actions_layout.setContentsMargins(0, 0, 0, 0)
    common_actions_layout.setSpacing(0)

    from utils.theme_styles import apply_themed_style

    count_label = None
    edit_buttons_container = QWidget(common_actions_wrap)
    edit_buttons_layout = QHBoxLayout(edit_buttons_container)
    edit_buttons_layout.setContentsMargins(0, 0, 0, 0)
    edit_buttons_layout.setSpacing(6)

    save_btn = QPushButton('保存')
    save_btn.setFixedHeight(30)
    apply_themed_style(save_btn, "primary_action")
    save_btn.setEnabled(False)

    delete_btn = QPushButton('删除')
    delete_btn.setFixedHeight(30)
    apply_themed_style(delete_btn, "danger_action")
    delete_btn.setEnabled(False)

    cancel_btn = QPushButton('取消')
    cancel_btn.setFixedHeight(30)
    apply_themed_style(cancel_btn, "neutral_action")
    cancel_btn.setEnabled(False)

    edit_buttons_layout.addWidget(save_btn)
    edit_buttons_layout.addWidget(delete_btn)
    edit_buttons_layout.addWidget(cancel_btn)

    if include_count_label:
        count_label = QLabel("已选中 0 项")
        count_label.setObjectName("BatchSelectionCount")
        count_label.setFixedHeight(30)
        count_label.setMinimumWidth(118)
        count_label.setSizePolicy(QSizePolicy.Policy.Minimum, QSizePolicy.Policy.Fixed)
        apply_themed_style(count_label, "count_label")
        count_label.setVisible(False)
        edit_buttons_layout.addWidget(count_label)

    common_actions_layout.addWidget(edit_buttons_container)
    batch_toolbar_left_layout.addWidget(points_value_wrap)
    batch_toolbar_left_layout.addWidget(common_actions_wrap)

    return BatchToolbarLeftWidgets(
        batch_toolbar_left=batch_toolbar_left,
        batch_toolbar_left_layout=batch_toolbar_left_layout,
        points_value_wrap=points_value_wrap,
        value_edit_widget=value_edit_widget,
        common_actions_wrap=common_actions_wrap,
        save_btn=save_btn,
        delete_btn=delete_btn,
        cancel_btn=cancel_btn,
        count_label=count_label,
    )


def connect_batch_toolbar_visibility(
    table,
    points_value_wrap: QWidget,
    common_actions_wrap: QWidget,
    *,
    show_value_wrap: Callable[[], bool],
    reconnect: bool = False,
) -> None:
    """按勾选状态与子 Tab 条件联动批量工具栏显隐。"""
    if reconnect:
        try:
            table.checkbox_state_changed.disconnect()
        except TypeError:
            pass

    def update_batch_toolbar_visibility(has_checked: bool) -> None:
        points_value_wrap.setVisible(has_checked and show_value_wrap())
        common_actions_wrap.setVisible(has_checked)

    table.checkbox_state_changed.connect(update_batch_toolbar_visibility)

    initial_has_checked = (
        any(table.checkbox_states.values())
        if hasattr(table, 'checkbox_states')
        else False
    )
    update_batch_toolbar_visibility(initial_has_checked)


def wire_batch_value_edit_layout(
    value_edit_widget: ValueEditWidget,
    points_value_wrap: QWidget,
    batch_toolbar_left_layout: QHBoxLayout,
) -> None:
    """solo（仅下拉）时收窄包裹区并缩小与保存/删除/取消的间距。"""
    value_edit_widget.set_batch_toolbar_mode(True)
    wrap_inset = 2 * BATCH_TOOLBAR_VALUE_WRAP_INSET_PX

    def _apply(solo: bool) -> None:
        batch_toolbar_left_layout.setSpacing(
            BATCH_TOOLBAR_SOLO_SPACING_PX if solo else BATCH_TOOLBAR_DUAL_SPACING_PX
        )
        if solo:
            points_value_wrap.setSizePolicy(
                QSizePolicy.Policy.Maximum, QSizePolicy.Policy.Fixed
            )
            points_value_wrap.setMinimumWidth(0)
        else:
            points_value_wrap.setSizePolicy(
                QSizePolicy.Policy.Preferred, QSizePolicy.Policy.Fixed
            )
            points_value_wrap.setMinimumWidth(
                BATCH_TOOLBAR_DUAL_MIN_WIDTH_PX + wrap_inset + BATCH_TOOLBAR_HINT_CHROME_PX
            )
        points_value_wrap.setMaximumWidth(QWIDGETSIZE_MAX)
        points_value_wrap.updateGeometry()
        parent = batch_toolbar_left_layout.parentWidget()
        if parent is not None:
            parent.updateGeometry()

    value_edit_widget.solo_mode_changed.connect(_apply)
    _apply(value_edit_widget._is_solo_value_type())
