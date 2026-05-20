"""批量工具栏：ValueEditWidget 与操作按钮区的间距/宽度联动。"""

from PyQt6.QtWidgets import QHBoxLayout, QSizePolicy, QWidget, QWIDGETSIZE_MAX

from components.common.edit_widget_styles import BATCH_TOOLBAR_VALUE_WRAP_INSET_PX
from components.common.value_edit_config import (
    BATCH_TOOLBAR_DUAL_MIN_WIDTH_PX,
    BATCH_TOOLBAR_DUAL_SPACING_PX,
    BATCH_TOOLBAR_HINT_CHROME_PX,
    BATCH_TOOLBAR_SOLO_SPACING_PX,
)
from components.value_edit_widget import ValueEditWidget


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
