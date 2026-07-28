"""表格单元格委托：绘制时按当前主题取色，避免深浅色切换后文字残留旧 palette。"""
from __future__ import annotations

from PyQt6.QtCore import Qt, QRectF
from PyQt6.QtGui import QBrush, QColor, QPalette
from PyQt6.QtWidgets import QApplication, QStyle, QStyledItemDelegate, QStyleOptionViewItem


class ThemeAwareTableDelegate(QStyledItemDelegate):
    """无 ForegroundRole 的单元格使用 ``text_primary()``；有则写入 palette（链接色等）。"""

    def initStyleOption(self, option: QStyleOptionViewItem, index) -> None:
        super().initStyleOption(option, index)
        if not index.isValid():
            return
        role_fg = index.data(Qt.ItemDataRole.ForegroundRole)
        is_hyperlink = index.data(Qt.ItemDataRole.UserRole) == "hyperlink"
        if self._has_foreground(role_fg):
            color = self._as_color(role_fg)
        elif is_hyperlink:
            from utils.theme_palette import is_app_dark

            color = QColor(0, 152, 255) if is_app_dark() else QColor(0, 90, 158)
        else:
            from utils.theme_palette import text_primary

            color = QColor(text_primary())
        option.palette.setColor(QPalette.ColorRole.Text, color)
        option.palette.setColor(QPalette.ColorRole.WindowText, color)
        option.palette.setColor(QPalette.ColorRole.HighlightedText, color)
        # 选中不改变底色（与 QSS transparent 一致）
        option.palette.setColor(QPalette.ColorRole.Highlight, QColor(0, 0, 0, 0))

    def paint(self, painter, option: QStyleOptionViewItem, index) -> None:
        from components.table.points_table_model import PointsTableModel

        dot_data = index.data(PointsTableModel.FRESHNESS_DOT_ROLE)
        if dot_data is not None:
            self._paint_freshness_dot(painter, option, index, dot_data)
            return

        sync_tags = index.data(PointsTableModel.SYNC_TAGS_ROLE)
        if sync_tags:
            self._paint_sync_tags(painter, option, index, sync_tags)
            return

        read_write_tag = index.data(PointsTableModel.READ_WRITE_ROLE)
        if read_write_tag:
            self._paint_read_write_tag(painter, option, index, read_write_tag)
            return

        opt = QStyleOptionViewItem(option)
        opt.state &= ~QStyle.StateFlag.State_Selected
        opt.state &= ~QStyle.StateFlag.State_HasFocus
        super().paint(painter, opt, index)

    def _paint_freshness_dot(self, painter, option: QStyleOptionViewItem, index, dot_data) -> None:
        """绘制双色单元格：圆点用新鲜度色，时间文本用 ForegroundRole 色。"""
        painter.save()

        # 取数据
        text = str(index.data(Qt.ItemDataRole.DisplayRole) or "")
        dot_symbol = str(dot_data.get("symbol", "●"))
        dot_color = QColor(dot_data.get("color"))

        role_fg = index.data(Qt.ItemDataRole.ForegroundRole)
        text_color = self._as_color(role_fg) if self._has_foreground(role_fg) else self._default_text_color()

        # 字体与度量
        painter.setFont(option.font)
        fm = painter.fontMetrics()
        dot_prefix = dot_symbol + " "
        dot_width = fm.horizontalAdvance(dot_prefix)

        # 水平边距：与 QStyle 默认一致（PM_FocusFrameHMargin + 1）
        style = option.widget.style() if option.widget else QApplication.style()
        margin = style.pixelMetric(QStyle.PixelMetric.PM_FocusFrameHMargin, option, option.widget) + 1
        rect = option.rect.adjusted(margin, 0, -margin, 0)

        # 绘制圆点（新鲜度色）
        painter.setPen(dot_color)
        painter.drawText(rect, Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft, dot_prefix)

        # 绘制时间文本（默认色）
        painter.setPen(text_color)
        time_rect = rect.adjusted(dot_width, 0, 0, 0)
        painter.drawText(time_rect, Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft, text)

        painter.restore()

    @staticmethod
    def _default_text_color() -> QColor:
        from utils.theme_palette import text_primary
        return QColor(text_primary())

    @staticmethod
    def _has_foreground(role_fg) -> bool:
        if role_fg is None:
            return False
        if isinstance(role_fg, QBrush):
            if role_fg.style() == Qt.BrushStyle.NoBrush:
                return False
            return role_fg.color().isValid()
        if isinstance(role_fg, QColor):
            return role_fg.isValid()
        return True

    @staticmethod
    def _as_color(role_fg) -> QColor:
        if isinstance(role_fg, QBrush):
            return role_fg.color()
        if isinstance(role_fg, QColor):
            return role_fg
        return QColor(role_fg)

    def _paint_sync_tags(self, painter, option, index, tags) -> None:
        from utils.design_tokens import color
        from utils.theme_palette import is_app_dark, text_primary, text_secondary

        painter.save()

        font = option.font
        font.setPointSize(max(1, font.pointSize() - 1))
        painter.setFont(font)
        fm = painter.fontMetrics()

        style = option.widget.style() if option.widget else QApplication.style()
        margin = style.pixelMetric(QStyle.PixelMetric.PM_FocusFrameHMargin, option, option.widget) + 1
        tag_spacing = 4
        tag_suffix_gap = 4
        pad_x = 8
        pad_y = 4
        radius = 4

        rect = option.rect.adjusted(margin, 0, -margin, 0)
        x = rect.left()
        y_center = rect.center().y()
        is_dark = is_app_dark()

        suffix_color = QColor(text_primary())

        for tag in tags:
            tag_text = str(tag.get("tag", ""))
            color_key = str(tag.get("color_key", ""))
            suffix = str(tag.get("suffix", ""))
            if not tag_text or not color_key:
                continue

            bg_color = QColor(color(f"{color_key}_bg", dark=is_dark))
            fg_color = QColor(color(f"{color_key}_fg", dark=is_dark))

            tag_text_width = fm.horizontalAdvance(tag_text)
            tag_w = tag_text_width + pad_x * 2
            tag_h = fm.height() + pad_y * 2

            suffix_w = fm.horizontalAdvance(suffix) if suffix else 0

            total_w = tag_w + (tag_suffix_gap + suffix_w if suffix else 0)
            if x + total_w > rect.right():
                break

            tag_rect = QRectF(x, y_center - tag_h / 2, tag_w, tag_h)

            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(bg_color)
            painter.drawRoundedRect(tag_rect, radius, radius)

            painter.setPen(fg_color)
            tag_text_rect = tag_rect.adjusted(pad_x, 0, -pad_x, 0)
            painter.drawText(
                tag_text_rect,
                Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignHCenter,
                tag_text,
            )

            if suffix:
                x += tag_w + tag_suffix_gap
                suffix_rect = QRectF(
                    x, y_center - tag_h / 2,
                    suffix_w, tag_h,
                )
                painter.setPen(suffix_color)
                painter.drawText(
                    suffix_rect,
                    Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft,
                    suffix,
                )
                x += suffix_w
            else:
                x += tag_w

            x += tag_spacing

        painter.restore()

    def _paint_read_write_tag(self, painter, option, index, tag_data) -> None:
        from utils.design_tokens import color
        from utils.theme_palette import is_app_dark

        painter.save()

        font = option.font
        font.setPointSize(max(1, font.pointSize() - 1))
        painter.setFont(font)
        fm = painter.fontMetrics()

        style = option.widget.style() if option.widget else QApplication.style()
        margin = style.pixelMetric(QStyle.PixelMetric.PM_FocusFrameHMargin, option, option.widget) + 1
        pad_x = 8
        pad_y = 4
        radius = 4

        rect = option.rect.adjusted(margin, 0, -margin, 0)
        y_center = rect.center().y()
        is_dark = is_app_dark()

        tag_text = str(tag_data.get("tag", ""))
        color_key = str(tag_data.get("color_key", ""))
        if not tag_text or not color_key:
            painter.restore()
            return

        bg_color = QColor(color(f"{color_key}_bg", dark=is_dark))
        fg_color = QColor(color(f"{color_key}_fg", dark=is_dark))

        tag_text_width = fm.horizontalAdvance(tag_text)
        tag_w = tag_text_width + pad_x * 2
        tag_h = fm.height() + pad_y * 2

        tag_rect = QRectF(rect.left(), y_center - tag_h / 2, tag_w, tag_h)

        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(bg_color)
        painter.drawRoundedRect(tag_rect, radius, radius)

        painter.setPen(fg_color)
        tag_text_rect = tag_rect.adjusted(pad_x, 0, -pad_x, 0)
        painter.drawText(
            tag_text_rect,
            Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignHCenter,
            tag_text,
        )

        painter.restore()
