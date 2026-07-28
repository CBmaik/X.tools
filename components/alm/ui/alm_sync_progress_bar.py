from __future__ import annotations

import math
import time

from PyQt6.QtCore import Qt, QRectF, QTimer
from PyQt6.QtGui import (
    QBrush,
    QColor,
    QFont,
    QFontMetrics,
    QPainter,
    QPainterPath,
    QPaintEvent,
    QPen,
)
from PyQt6.QtWidgets import QWidget

from components.alm.support.color_utils import qcolor_from_css
from utils.qt_font_utils import ensure_positive_point_size
from components.alm.theme_bridge import global_theme_manager


class AlmSyncProgressCapsule(QWidget):
    """ALM 同步页头胶囊：中性底 · 细轨道 · 左百分比 · 右状态。"""

    WIDTH = 232
    HEIGHT = 20

    _PAD_H = 8
    _PCT_SLOT = 32
    _DETAIL_SLOT = 68
    _BAR_H = 3.0
    _GAP = 6

    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        self._target_ratio = 0.0
        self._display_ratio = 0.0
        self._title = ""
        self._detail = ""
        self._busy = False
        self._fade = 0.0
        self._fade_target = 0.0

        self.setFixedSize(self.WIDTH, self.HEIGHT)
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)
        self.hide()

        self._anim_timer = QTimer(self)
        self._anim_timer.setInterval(16)
        self._anim_timer.timeout.connect(self._tick_animation)

    def set_progress(
        self,
        ratio: float,
        *,
        title: str = "",
        detail: str = "",
        busy: bool = False,
    ) -> None:
        self._target_ratio = max(0.0, min(1.0, float(ratio)))
        self._title = str(title or "").strip()
        self._detail = str(detail or "").strip()
        self._busy = bool(busy)
        self._fade_target = 1.0
        if not self.isVisible():
            self.show()
        self.raise_()
        if not self._anim_timer.isActive():
            self._anim_timer.start()

    def reset(self) -> None:
        self._target_ratio = 0.0
        self._display_ratio = 0.0
        self._title = ""
        self._detail = ""
        self._busy = False
        self._fade_target = 0.0
        if not self._anim_timer.isActive():
            self._anim_timer.start()

    def apply_theme(self) -> None:
        self.update()

    def _tick_animation(self) -> None:
        ratio_diff = self._target_ratio - self._display_ratio
        fade_diff = self._fade_target - self._fade

        if abs(ratio_diff) >= 0.001:
            self._display_ratio += ratio_diff * 0.2
        else:
            self._display_ratio = self._target_ratio

        if abs(fade_diff) >= 0.02:
            self._fade += fade_diff * 0.22
        else:
            self._fade = self._fade_target

        needs_repaint = self._busy or abs(ratio_diff) >= 0.001 or abs(fade_diff) >= 0.02
        if needs_repaint:
            self.update()

        if (
            abs(self._target_ratio - self._display_ratio) < 0.001
            and abs(self._fade - self._fade_target) < 0.02
            and not self._busy
        ):
            self._anim_timer.stop()
            if self._fade_target <= 0.0:
                self.hide()
                self._fade = 0.0

        if self._busy and not self._anim_timer.isActive():
            self._anim_timer.start()

    def _palette(self) -> dict[str, QColor]:
        t = global_theme_manager.tokens
        is_dark = global_theme_manager.is_dark
        accent = qcolor_from_css(t.accent)
        text_primary = qcolor_from_css(t.text_primary)
        text_muted = qcolor_from_css(t.text_muted)
        card_border = qcolor_from_css(t.alm_member_card_border)

        if not accent.isValid():
            accent = QColor(24, 144, 255)
        if not text_primary.isValid():
            text_primary = QColor(230, 230, 230)
        if not text_muted.isValid():
            text_muted = QColor(140, 146, 156)
        if not card_border.isValid():
            card_border = QColor(70, 76, 86)

        shell = QColor(255, 255, 255, 10 if is_dark else 36)
        shell_border = QColor(card_border)
        shell_border.setAlpha(72 if is_dark else 96)
        track = QColor(text_muted)
        track.setAlpha(44 if is_dark else 56)

        fill = QColor(accent)
        if self._busy:
            pulse = 0.9 + 0.1 * math.sin(time.monotonic() * 3.6)
            fill.setAlpha(int(255 * pulse))

        return {
            "accent": accent,
            "fill": fill,
            "text_primary": text_primary,
            "text_muted": text_muted,
            "shell": shell,
            "shell_border": shell_border,
            "track": track,
        }

    def _elide(self, text: str, font: QFont, max_width: int) -> str:
        if not text or max_width <= 0:
            return text
        return QFontMetrics(font).elidedText(text, Qt.TextElideMode.ElideMiddle, max_width)

    def _rounded_path(self, rect: QRectF, radius: float) -> QPainterPath:
        path = QPainterPath()
        path.addRoundedRect(rect, radius, radius)
        return path

    def paintEvent(self, event: QPaintEvent) -> None:  # noqa: N802
        del event
        if self._fade <= 0.01 and self._fade_target <= 0.0:
            return

        colors = self._palette()
        accent = colors["accent"]
        text_primary = colors["text_primary"]
        text_muted = colors["text_muted"]

        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        painter.setOpacity(self._fade)

        outer = QRectF(self.rect()).adjusted(0.5, 0.5, -0.5, -0.5)
        radius = outer.height() / 2.0

        painter.setPen(QPen(colors["shell_border"], 1.0))
        painter.setBrush(QBrush(colors["shell"]))
        painter.drawRoundedRect(outer, radius, radius)

        title = self._title or f"{int(round(self._display_ratio * 100))}%"
        detail = self._detail
        complete = title == "完成"

        font_pct = ensure_positive_point_size(QFont(self.font()), default_pt=8)
        font_pct.setPointSize(8)
        font_pct.setWeight(QFont.Weight.Medium)

        font_detail = ensure_positive_point_size(QFont(self.font()), default_pt=8)
        font_detail.setPointSize(8)
        font_detail.setWeight(QFont.Weight.Normal)

        detail_text = self._elide(detail, font_detail, self._DETAIL_SLOT)
        has_detail = bool(detail_text) and not complete

        bar_left = outer.x() + self._PAD_H + self._PCT_SLOT + self._GAP
        bar_right = outer.right() - self._PAD_H
        if has_detail:
            bar_right -= self._DETAIL_SLOT + self._GAP
        bar_width = max(28.0, bar_right - bar_left)
        track_rect = QRectF(bar_left, outer.center().y() - self._BAR_H / 2.0, bar_width, self._BAR_H)
        track_radius = self._BAR_H / 2.0
        track_path = self._rounded_path(track_rect, track_radius)

        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(QBrush(colors["track"]))
        painter.drawPath(track_path)

        fill_w = track_rect.width() * self._display_ratio
        if fill_w >= 0.75:
            fill_rect = QRectF(track_rect.x(), track_rect.y(), fill_w, track_rect.height())
            painter.save()
            painter.setClipPath(track_path)
            painter.setBrush(QBrush(colors["fill"]))
            painter.drawRect(fill_rect)
            painter.restore()

        painter.setFont(font_pct)
        painter.setPen(accent if not complete else text_primary)
        painter.drawText(
            QRectF(outer.x() + self._PAD_H, outer.y(), self._PCT_SLOT, outer.height()),
            int(Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft),
            title,
        )

        if has_detail:
            muted = QColor(text_muted)
            muted.setAlpha(190 if global_theme_manager.is_dark else 210)
            painter.setFont(font_detail)
            painter.setPen(muted)
            painter.drawText(
                QRectF(
                    outer.right() - self._PAD_H - self._DETAIL_SLOT,
                    outer.y(),
                    self._DETAIL_SLOT,
                    outer.height(),
                ),
                int(Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignRight),
                detail_text,
            )

        painter.end()
