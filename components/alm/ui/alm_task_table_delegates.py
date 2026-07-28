from __future__ import annotations

from PyQt6.QtCore import QModelIndex, QRect, QRectF, QSize, Qt
from PyQt6.QtGui import QColor, QFontMetrics, QPainter, QPen
from PyQt6.QtWidgets import QStyle, QStyledItemDelegate, QStyleOptionViewItem

from components.alm.ui.alm_test_plan_actual_step_stats import paint_actual_step_stats_cell
from components.alm.ui.alm_test_plan_tested_cases_cell import paint_tested_cases_cell
from components.alm.ui.alm_test_plan_case_progress import paint_test_plan_case_progress_bar
from components.alm.ui.alm_table_column_defs import TABLE_KEY_TEST_PLAN_DETAIL, TABLE_KEY_TEST_PLANS
from components.alm.ui.alm_table_row_paint import (
    alm_link_text_color,
    alm_text_color_for_column,
    paint_alm_table_row_background,
)
from components.alm.ui.alm_task_table_model import AlmTaskTableModel
from components.alm.ui.member_avatar import member_display_name, paint_member_avatar
from components.alm.http.alm_list_styles import (
    ALM_MEMBER_AVATAR_SIZE,
    ALM_TABLE_ROW_HEIGHT,
    ALM_TABLE_STATUS_USE_CAPSULE,
    ALM_TABLE_TAG_HEIGHT,
    ALM_TABLE_TAG_HPADDING,
    ALM_TABLE_TAG_RADIUS,
)
from components.alm.ui.icon_paint_utils import apply_icon_render_hints
from components.alm.http.alm_table_helpers import (
    resolve_alm_option_field_colors,
    resolve_alm_priority_colors,
    resolve_alm_status_colors,
    resolve_test_plan_case_result_colors,
    resolve_work_item_deadline_label_colors,
    format_test_plan_case_result_label,
    work_item_deadline_label,
    work_item_rdm_project_needs_warning,
)
from components.alm.support.color_utils import qcolor_from_css
from utils.qt_font_utils import ensure_positive_point_size


def _paint_pill(
    painter: QPainter,
    rect: QRect,
    text: str,
    bg: str,
    fg: str,
    border: str,
    *,
    radius: int | None = None,
    capsule: bool = False,
    left_x: int | None = None,
) -> int:
    """绘制标签 pill，返回 pill 右边界 x（未绘制时返回 left_x 或 rect.left + 10）。"""
    default_left = rect.left() + 10
    if not text:
        return left_x if left_x is not None else default_left
    metrics = painter.fontMetrics()
    text_width = metrics.horizontalAdvance(text)
    horizontal_pad = ALM_TABLE_TAG_HPADDING * 2
    pill_width = min(rect.width() - 12, text_width + horizontal_pad)
    pill_height = min(rect.height() - 10, ALM_TABLE_TAG_HEIGHT)
    if radius is not None:
        corner = radius
    elif capsule:
        corner = max(4, min(pill_height // 2, pill_width // 2))
    else:
        corner = ALM_TABLE_TAG_RADIUS
        corner = max(2, min(corner, pill_height // 3, pill_width // 4))
    left = default_left if left_x is None else left_x
    top = rect.top() + max(0, (rect.height() - pill_height) // 2)
    pill_rect = QRectF(left, top, pill_width, pill_height)

    painter.save()
    apply_icon_render_hints(painter)
    border_color = qcolor_from_css(border)
    fg_color = qcolor_from_css(fg)

    fill_color = qcolor_from_css(bg)
    if str(bg).strip().lower() == "transparent" or not fill_color.isValid():
        fill_color = QColor(border_color)
        fill_color.setAlpha(max(18, border_color.alpha() // 3))

    pen = QPen(border_color)
    pen.setWidthF(1.0)
    pen.setCosmetic(True)
    painter.setPen(pen)
    painter.setBrush(fill_color)
    painter.drawRoundedRect(pill_rect, corner, corner)
    painter.setPen(fg_color)
    painter.drawText(
        pill_rect.toRect(),
        int(Qt.AlignmentFlag.AlignCenter),
        text,
    )
    painter.restore()
    return int(pill_rect.right())


_WORK_ITEM_RDM_WARNING_DOT_SIZE = 6
_WORK_ITEM_RDM_WARNING_DOT_LEFT = 10
_WORK_ITEM_RDM_WARNING_DOT_TOP = 10
_WORK_ITEM_RDM_WARNING_DOT_GAP = 6
_WORK_ITEM_RDM_WARNING_DOT_COLOR = "#e03131"


def _paint_work_item_rdm_warning_dot(painter: QPainter, rect: QRect) -> None:
    diameter = _WORK_ITEM_RDM_WARNING_DOT_SIZE
    left = rect.left() + _WORK_ITEM_RDM_WARNING_DOT_LEFT
    top = rect.top() + _WORK_ITEM_RDM_WARNING_DOT_TOP
    dot_rect = QRectF(left, top, diameter, diameter)
    painter.save()
    apply_icon_render_hints(painter)
    painter.setPen(Qt.PenStyle.NoPen)
    painter.setBrush(qcolor_from_css(_WORK_ITEM_RDM_WARNING_DOT_COLOR))
    painter.drawEllipse(dot_rect)
    painter.restore()


def _paint_member_cell(painter: QPainter, rect: QRect, raw_name: str) -> None:
    normalized = str(raw_name or "").strip()
    if not normalized:
        return
    display = member_display_name(normalized)
    metrics = painter.fontMetrics()
    avatar_size = ALM_MEMBER_AVATAR_SIZE
    left = rect.left() + 10
    top = rect.top() + max(0, (rect.height() - avatar_size) // 2)
    avatar_rect = QRect(left, top, avatar_size, avatar_size)

    painter.save()
    paint_member_avatar(painter, avatar_rect, normalized)

    text_left = avatar_rect.right() + 8
    text_rect = QRect(text_left, rect.top(), rect.right() - text_left - 10, rect.height())
    elided = metrics.elidedText(display, Qt.TextElideMode.ElideRight, max(0, text_rect.width()))
    painter.setPen(alm_text_color_for_column(7))
    painter.drawText(
        text_rect,
        int(Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft),
        elided,
    )
    painter.restore()


class _AlmRowDelegate(QStyledItemDelegate):
    def _task_row(self, index: QModelIndex, model: AlmTaskTableModel):
        if not index.isValid() or not isinstance(model, AlmTaskTableModel):
            return None
        return model.row_at(index.row())

    def _paint_row_background(self, painter: QPainter, option: QStyleOptionViewItem, index: QModelIndex) -> None:
        self.initStyleOption(option, index)
        model = index.model()
        column_count = model.columnCount() if model is not None else 0
        paint_alm_table_row_background(
            painter,
            option,
            index.row(),
            view_column=index.column(),
            column_count=column_count,
        )

    def initStyleOption(self, option: QStyleOptionViewItem, index: QModelIndex) -> None:  # noqa: N802
        super().initStyleOption(option, index)
        # 避免 Fusion/Windows 在选中/焦点行单元格左侧绘制多余彩色竖条
        option.showDecorationSelected = False
        option.state &= ~QStyle.StateFlag.State_HasFocus
        option.font = ensure_positive_point_size(option.font, default_pt=13)

    def sizeHint(self, option: QStyleOptionViewItem, index: QModelIndex) -> QSize:  # noqa: N802
        return QSize(option.rect.width(), ALM_TABLE_ROW_HEIGHT)


class AlmPriorityColumnDelegate(_AlmRowDelegate):
    def paint(self, painter: QPainter, option: QStyleOptionViewItem, index: QModelIndex) -> None:  # noqa: N802
        model = index.model()
        if not isinstance(model, AlmTaskTableModel):
            super().paint(painter, option, index)
            return
        row = self._task_row(index, model)
        self._paint_row_background(painter, option, index)
        if row is None:
            return
        value = str(row[8] if len(row) > 8 else "").strip()
        bg_color = str(row[9] if len(row) > 9 else "").strip()
        fg_color = str(row[10] if len(row) > 10 else "").strip()
        _paint_pill(
            painter,
            option.rect,
            value,
            *resolve_alm_priority_colors(value, bg_color, fg_color),
        )


class AlmDefectOptionTagColumnDelegate(_AlmRowDelegate):
    """缺陷自定义选项字段列：按行内 value/bg/fg 下标绘制 pill。"""

    def __init__(self, value_index: int, bg_index: int, fg_index: int, parent=None) -> None:
        super().__init__(parent)
        self._value_index = value_index
        self._bg_index = bg_index
        self._fg_index = fg_index

    def paint(self, painter: QPainter, option: QStyleOptionViewItem, index: QModelIndex) -> None:  # noqa: N802
        model = index.model()
        if not isinstance(model, AlmTaskTableModel):
            super().paint(painter, option, index)
            return
        row = self._task_row(index, model)
        self._paint_row_background(painter, option, index)
        if row is None:
            return
        value = str(row[self._value_index] if len(row) > self._value_index else "").strip()
        bg_color = str(row[self._bg_index] if len(row) > self._bg_index else "").strip()
        fg_color = str(row[self._fg_index] if len(row) > self._fg_index else "").strip()
        if not value:
            return
        _paint_pill(
            painter,
            option.rect,
            value,
            *resolve_alm_option_field_colors(value, bg_color, fg_color),
            capsule=ALM_TABLE_STATUS_USE_CAPSULE,
        )


class AlmStatusColumnDelegate(_AlmRowDelegate):
    def paint(self, painter: QPainter, option: QStyleOptionViewItem, index: QModelIndex) -> None:  # noqa: N802
        model = index.model()
        if not isinstance(model, AlmTaskTableModel):
            super().paint(painter, option, index)
            return
        row = self._task_row(index, model)
        self._paint_row_background(painter, option, index)
        if row is None:
            return
        status = str(row[4] if len(row) > 4 else "").strip()
        _paint_pill(
            painter,
            option.rect,
            status,
            *resolve_alm_status_colors(status),
            capsule=ALM_TABLE_STATUS_USE_CAPSULE,
        )


class AlmMemberColumnDelegate(_AlmRowDelegate):
    def __init__(self, member_column: int, parent=None) -> None:
        super().__init__(parent)
        self._member_column = member_column

    def paint(self, painter: QPainter, option: QStyleOptionViewItem, index: QModelIndex) -> None:  # noqa: N802
        model = index.model()
        if not isinstance(model, AlmTaskTableModel):
            super().paint(painter, option, index)
            return
        row = self._task_row(index, model)
        self._paint_row_background(painter, option, index)
        if row is None:
            return
        raw = model._member_raw_name(row, self._member_column)
        _paint_member_cell(painter, option.rect, raw)


class AlmTestPlanTestedCasesDelegate(_AlmRowDelegate):
    """测试计划「已测用例」：百分比 + 进度条，明细悬停展示。"""

    def paint(self, painter: QPainter, option: QStyleOptionViewItem, index: QModelIndex) -> None:  # noqa: N802
        model = index.model()
        if not isinstance(model, AlmTaskTableModel):
            super().paint(painter, option, index)
            return
        row = self._task_row(index, model)
        self._paint_row_background(painter, option, index)
        paint_tested_cases_cell(painter, option.rect, row)


class AlmActualStepStatsDelegate(_AlmRowDelegate):
    """测试计划「实际结果统计」：百分比 + 进度条，明细悬停展示。"""

    def __init__(self, table_key: str, parent=None) -> None:
        super().__init__(parent)
        self._test_plan_detail = table_key == TABLE_KEY_TEST_PLAN_DETAIL

    def paint(self, painter: QPainter, option: QStyleOptionViewItem, index: QModelIndex) -> None:  # noqa: N802
        model = index.model()
        if not isinstance(model, AlmTaskTableModel):
            super().paint(painter, option, index)
            return
        row = self._task_row(index, model)
        self._paint_row_background(painter, option, index)
        paint_actual_step_stats_cell(
            painter,
            option.rect,
            row,
            test_plan_detail=self._test_plan_detail,
        )


class AlmTestPlanCaseProgressDelegate(_AlmRowDelegate):
    """测试计划「用例进度」：分段彩色进度条。"""

    def paint(self, painter: QPainter, option: QStyleOptionViewItem, index: QModelIndex) -> None:  # noqa: N802
        model = index.model()
        if not isinstance(model, AlmTaskTableModel):
            super().paint(painter, option, index)
            return
        row = self._task_row(index, model)
        self._paint_row_background(painter, option, index)
        paint_test_plan_case_progress_bar(painter, option.rect, row)


class AlmTestPlanCaseResultDelegate(_AlmRowDelegate):
    """测试计划详情「执行结果」列。"""

    def paint(self, painter: QPainter, option: QStyleOptionViewItem, index: QModelIndex) -> None:  # noqa: N802
        model = index.model()
        if not isinstance(model, AlmTaskTableModel):
            super().paint(painter, option, index)
            return
        row = self._task_row(index, model)
        self._paint_row_background(painter, option, index)
        if row is None:
            return
        result_raw = str(row[14] if len(row) > 14 else "").strip()
        label = str(row[17] if len(row) > 17 else "").strip()
        if not label:
            label = format_test_plan_case_result_label(result_raw)
        if not label:
            return
        _paint_pill(
            painter,
            option.rect,
            label,
            *resolve_test_plan_case_result_colors(result_raw),
            capsule=ALM_TABLE_STATUS_USE_CAPSULE,
        )


class AlmTestPlanDetailClickableColumnDelegate(_AlmRowDelegate):
    """测试计划详情可点击列：ID 链接色，用例名称在行悬停时变链接色。"""

    def __init__(self, table_view, parent=None) -> None:
        super().__init__(parent)
        self._table_view = table_view

    def paint(self, painter: QPainter, option: QStyleOptionViewItem, index: QModelIndex) -> None:  # noqa: N802
        from components.alm.ui.alm_table_column_defs import COLUMN_KEY_NUMBER, COLUMN_KEY_PRIMARY

        model = index.model()
        self._paint_row_background(painter, option, index)
        if not isinstance(model, AlmTaskTableModel):
            super().paint(painter, option, index)
            return

        text = str(index.data(Qt.ItemDataRole.DisplayRole) or "").strip()
        if not text:
            return

        column_key = model.column_key_at(index.column())
        hover_row = getattr(self._table_view, "_test_plan_detail_hover_row", None)
        row_hovered = hover_row is not None and index.row() == hover_row
        if column_key == COLUMN_KEY_NUMBER:
            text_color = alm_link_text_color()
        elif column_key == COLUMN_KEY_PRIMARY:
            text_color = (
                alm_link_text_color()
                if row_hovered
                else alm_text_color_for_column(0)
            )
        else:
            text_color = alm_text_color_for_column(model.logical_column(index.column()))

        metrics = painter.fontMetrics()
        text_rect = option.rect.adjusted(10, 0, -10, 0)
        elided = metrics.elidedText(
            text,
            Qt.TextElideMode.ElideRight,
            max(0, text_rect.width()),
        )
        painter.save()
        painter.setPen(text_color)
        painter.drawText(
            text_rect,
            int(Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft),
            elided,
        )
        painter.restore()


class AlmTextColumnDelegate(_AlmRowDelegate):
    """文本列：斑马纹 + 悬停/选中 + 省略号。"""

    def paint(self, painter: QPainter, option: QStyleOptionViewItem, index: QModelIndex) -> None:  # noqa: N802
        text = str(index.data(Qt.ItemDataRole.DisplayRole) or "")
        self._paint_row_background(painter, option, index)
        if not text:
            return
        metrics = painter.fontMetrics()
        text_rect = option.rect.adjusted(10, 0, -10, 0)
        elided = metrics.elidedText(
            text,
            Qt.TextElideMode.ElideRight,
            max(0, text_rect.width()),
        )
        logical_column = index.column()
        model = index.model()
        if isinstance(model, AlmTaskTableModel):
            logical_column = model.logical_column(index.column())
        painter.save()
        painter.setPen(alm_text_color_for_column(logical_column))
        painter.drawText(
            text_rect,
            int(Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft),
            elided,
        )
        painter.restore()


class AlmTestPlanPrimaryColumnDelegate(_AlmRowDelegate):
    """测试计划名称列：悬停时仅变色，点击由表格视图处理。"""

    def paint(self, painter: QPainter, option: QStyleOptionViewItem, index: QModelIndex) -> None:  # noqa: N802
        model = index.model()
        self._paint_row_background(painter, option, index)
        if not isinstance(model, AlmTaskTableModel):
            super().paint(painter, option, index)
            return
        row = self._task_row(index, model)
        if row is None:
            return

        title = str(row[2] if len(row) > 2 else "").strip()
        if not title:
            return

        metrics = painter.fontMetrics()
        left = option.rect.left() + 10
        right = option.rect.right() - 10
        text_width = max(0, right - left)
        elided = metrics.elidedText(title, Qt.TextElideMode.ElideRight, text_width)

        hovered = bool(option.state & QStyle.StateFlag.State_MouseOver)
        text_color = alm_link_text_color() if hovered else alm_text_color_for_column(0)

        painter.save()
        painter.setPen(text_color)
        text_rect = QRect(left, option.rect.top(), text_width, option.rect.height())
        painter.drawText(
            text_rect,
            int(Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft),
            elided,
        )
        painter.restore()


class AlmWorkItemPrimaryColumnDelegate(_AlmRowDelegate):
    """工作项标题列：RDM 警示点 + 标题文本 + 截止日期过期标签；悬停时标题呈链接色。"""

    _TAG_GAP = 4
    _TAG_RIGHT_INSET = 4

    def paint(self, painter: QPainter, option: QStyleOptionViewItem, index: QModelIndex) -> None:  # noqa: N802
        model = index.model()
        self._paint_row_background(painter, option, index)
        if not isinstance(model, AlmTaskTableModel):
            super().paint(painter, option, index)
            return
        row = self._task_row(index, model)
        if row is None:
            return

        title = str(row[2] if len(row) > 2 else "").strip()
        project_name = str(row[6] if len(row) > 6 else "").strip()
        rdm_project_number = str(row[19] if len(row) > 19 else "").strip()
        deadline_raw = str(row[16] if len(row) > 16 else "").strip()
        tag_text = work_item_deadline_label(deadline_raw)
        show_rdm_warning = work_item_rdm_project_needs_warning(rdm_project_number, project_name)
        if not title and not tag_text and not show_rdm_warning:
            return

        metrics = painter.fontMetrics()
        left = option.rect.left() + 10
        if show_rdm_warning:
            left += _WORK_ITEM_RDM_WARNING_DOT_SIZE + _WORK_ITEM_RDM_WARNING_DOT_GAP
        right = option.rect.right() - self._TAG_RIGHT_INSET

        tag_left = right
        if tag_text:
            horizontal_pad = ALM_TABLE_TAG_HPADDING * 2
            tag_width = metrics.horizontalAdvance(tag_text) + horizontal_pad
            tag_left = max(left, right - tag_width)

        text_width = max(0, tag_left - left - (self._TAG_GAP if tag_text else 0))
        elided = metrics.elidedText(title, Qt.TextElideMode.ElideRight, text_width) if title else ""

        table_view = self.parent()
        hover_row = getattr(table_view, "_work_item_primary_hover_row", None)
        hovered = hover_row is not None and index.row() == hover_row
        if not hovered:
            hovered = bool(option.state & QStyle.StateFlag.State_MouseOver)
        text_color = alm_link_text_color() if hovered else alm_text_color_for_column(0)

        painter.save()
        if show_rdm_warning:
            _paint_work_item_rdm_warning_dot(painter, option.rect)
        if elided:
            painter.setPen(text_color)
            text_rect = QRect(left, option.rect.top(), text_width, option.rect.height())
            painter.drawText(
                text_rect,
                int(Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft),
                elided,
            )

        if tag_text:
            _paint_pill(
                painter,
                option.rect,
                tag_text,
                *resolve_work_item_deadline_label_colors(tag_text),
                left_x=tag_left,
            )
        painter.restore()
