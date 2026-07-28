"""Full-window first-run usage guide overlay (static annotated pages)."""
from __future__ import annotations

import logging
from typing import Optional

from PyQt6.QtCore import QSize, Qt, pyqtSignal
from PyQt6.QtGui import QPixmap, QResizeEvent, QShowEvent
from PyQt6.QtWidgets import QApplication, QLabel, QPushButton, QWidget

from utils.onboarding_pref import mark_onboarding_completed, resolve_onboarding_page_paths

_logger = logging.getLogger(__name__)

_BUTTON_GAP = 16
_BUTTON_BOTTOM_INSET = 36
_BUTTON_MIN_W = 96
_BUTTON_MIN_H = 36


def scale_onboarding_pixmap(source: QPixmap, avail: QSize, dpr: float) -> QPixmap:
    """Scale guide art to physical pixels (contain) and tag devicePixelRatio."""
    if source is None or source.isNull():
        return QPixmap()
    dpr = max(1.0, float(dpr) if dpr else 1.0)
    if avail.width() < 8 or avail.height() < 8:
        return QPixmap()
    target = QSize(
        max(1, int(round(avail.width() * dpr))),
        max(1, int(round(avail.height() * dpr))),
    )
    scaled = source.scaled(
        target,
        Qt.AspectRatioMode.KeepAspectRatio,
        Qt.TransformationMode.SmoothTransformation,
    )
    scaled.setDevicePixelRatio(dpr)
    return scaled


class OnboardingOverlay(QWidget):
    """Guide covering the main window; image fills the client area, buttons overlay it."""

    finished = pyqtSignal()

    def __init__(self, parent: QWidget, *, page_paths: Optional[list[str]] = None) -> None:
        super().__init__(parent)
        self._page_paths = list(page_paths) if page_paths is not None else resolve_onboarding_page_paths()
        self._index = 0
        self._closing = False
        self._pixmaps: list[QPixmap] = []
        for path in self._page_paths:
            pix = QPixmap(path)
            if pix.isNull():
                _logger.warning("Onboarding page failed to load: %s", path)
            else:
                self._pixmaps.append(pix)

        self.setObjectName("OnboardingOverlay")
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, False)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)

        self._image_label = QLabel(self)
        self._image_label.setObjectName("OnboardingImage")
        self._image_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self._image_label.setScaledContents(False)

        self._left_btn = QPushButton(self)
        self._left_btn.setObjectName("OnboardingLeftBtn")
        self._left_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self._left_btn.setMinimumWidth(_BUTTON_MIN_W)
        self._left_btn.setMinimumHeight(_BUTTON_MIN_H)
        self._left_btn.clicked.connect(self._on_left)

        self._right_btn = QPushButton(self)
        self._right_btn.setObjectName("OnboardingRightBtn")
        self._right_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self._right_btn.setMinimumWidth(_BUTTON_MIN_W)
        self._right_btn.setMinimumHeight(_BUTTON_MIN_H)
        self._right_btn.setDefault(True)
        self._right_btn.clicked.connect(self._on_right)

        self._apply_styles()
        self._refresh_page()
        self._reposition_to_parent()
        self.show()
        self.raise_()
        self.setFocus()

    @property
    def page_index(self) -> int:
        return self._index

    @property
    def page_count(self) -> int:
        return max(1, len(self._pixmaps))

    def _apply_styles(self) -> None:
        try:
            from utils.design_tokens import color
            from utils.theme_palette import is_app_dark

            dark = is_app_dark()
            bg = color("background", dark=dark)
            fg = color("foreground", dark=dark)
            muted = color("muted", dark=dark)
            primary = color("primary", dark=dark)
            primary_hover = color("primary-hover", dark=dark)
            on_primary = color("on-primary", dark=dark)
            border = color("border", dark=dark)
            surface_elevated = color("surface-elevated", dark=dark)
        except Exception:
            bg, fg, muted = "#0F1419", "#e6e6e6", "#9ca3af"
            primary, primary_hover, on_primary = "#0D9488", "#0F766E", "#ffffff"
            border, surface_elevated = "#333333", "#242930"

        self.setStyleSheet(
            f"""
            QWidget#OnboardingOverlay {{
                background-color: {bg};
            }}
            QLabel#OnboardingImage {{
                background: transparent;
                border: none;
            }}
            """
        )

        # 左按钮（跳过/上一步）：灰色背景
        self._left_btn.setStyleSheet(
            f"""
            QPushButton {{
                background: {surface_elevated};
                color: {fg};
                border: 1px solid {border};
                border-radius: 8px;
                padding: 8px 20px;
                font-size: 14px;
            }}
            QPushButton:hover {{ color: {muted}; }}
            """
        )

        # 右按钮（下一步/完成）：绿色背景
        self._right_btn.setStyleSheet(
            f"""
            QPushButton {{
                background: {primary};
                color: {on_primary};
                border: none;
                border-radius: 8px;
                padding: 8px 20px;
                font-size: 14px;
            }}
            QPushButton:hover {{ background: {primary_hover}; }}
            """
        )

    def _is_last_page(self) -> bool:
        return self._index >= self.page_count - 1

    def _refresh_page(self) -> None:
        if self._pixmaps:
            self._index = max(0, min(self._index, len(self._pixmaps) - 1))
            self._update_scaled_pixmap()
        else:
            self._image_label.setText("引导图片缺失")
            self._image_label.setPixmap(QPixmap())

        if self._is_last_page():
            self._left_btn.setText("上一步")
            self._right_btn.setText("完成")
            self._left_btn.setEnabled(self.page_count > 1)
        else:
            self._left_btn.setText("跳过")
            self._right_btn.setText("下一步")
            self._left_btn.setEnabled(True)
        self._layout_children()

    def _display_dpr(self) -> float:
        """Device pixel ratio for crisp pixmap scaling on HiDPI displays."""
        try:
            dpr = float(self.devicePixelRatioF())
            if dpr > 0:
                return max(1.0, dpr)
        except Exception:
            pass
        try:
            screen = self.screen()
            if screen is None:
                app = QApplication.instance()
                screen = app.primaryScreen() if app is not None else None
            if screen is not None:
                dpr = float(screen.devicePixelRatio())
                if dpr > 0:
                    return max(1.0, dpr)
        except Exception:
            pass
        return 1.0

    def _update_scaled_pixmap(self) -> None:
        if not self._pixmaps:
            return
        pix = self._pixmaps[self._index]
        avail = self.size()
        if avail.width() < 8 or avail.height() < 8:
            return
        # 物理像素缩放 + contain：高清完整显示，不裁切
        scaled = scale_onboarding_pixmap(pix, avail, self._display_dpr())
        if scaled.isNull():
            return
        self._image_label.setPixmap(scaled)

    def _layout_children(self) -> None:
        """Image fills overlay; buttons sit inside the image near the bottom center."""
        geo = self.rect()
        self._image_label.setGeometry(geo)
        self._image_label.lower()

        self._left_btn.adjustSize()
        self._right_btn.adjustSize()
        lw = max(_BUTTON_MIN_W, self._left_btn.sizeHint().width())
        rw = max(_BUTTON_MIN_W, self._right_btn.sizeHint().width())
        bh = max(_BUTTON_MIN_H, self._left_btn.sizeHint().height(), self._right_btn.sizeHint().height())
        total_w = lw + _BUTTON_GAP + rw
        x0 = max(0, (geo.width() - total_w) // 2)
        y = max(0, geo.height() - _BUTTON_BOTTOM_INSET - bh)
        self._left_btn.setGeometry(x0, y, lw, bh)
        self._right_btn.setGeometry(x0 + lw + _BUTTON_GAP, y, rw, bh)
        self._left_btn.raise_()
        self._right_btn.raise_()

    def _on_left(self) -> None:
        if self._is_last_page():
            if self._index > 0:
                self._index -= 1
                self._refresh_page()
            return
        self._complete()

    def _on_right(self) -> None:
        if self._is_last_page():
            self._complete()
            return
        self._index += 1
        self._refresh_page()

    def _complete(self) -> None:
        if self._closing:
            return
        self._closing = True
        try:
            mark_onboarding_completed()
        except Exception as exc:
            _logger.debug("Failed to persist onboarding preference: %s", exc)
        try:
            self.finished.emit()
        except Exception:
            pass
        self.hide()
        self.deleteLater()

    def _reposition_to_parent(self) -> None:
        parent = self.parent()
        if parent is None:
            return
        try:
            self.setGeometry(parent.rect())
            self._apply_chrome_mask()
            self._update_scaled_pixmap()
            self._layout_children()
        except Exception:
            pass

    def _apply_chrome_mask(self) -> None:
        parent = self.parent()
        if parent is None:
            return
        try:
            from utils.chrome_shape import chrome_content_region, chrome_shadow_pad

            if chrome_shadow_pad(parent) > 0 or callable(
                getattr(parent, "_window_corner_radius", None)
            ):
                self.setMask(chrome_content_region(parent))
            else:
                self.clearMask()
        except Exception:
            try:
                self.clearMask()
            except Exception:
                pass

    def resizeEvent(self, event: QResizeEvent) -> None:
        self._reposition_to_parent()
        self.raise_()
        super().resizeEvent(event)

    def showEvent(self, event: QShowEvent) -> None:
        super().showEvent(event)
        self._reposition_to_parent()
        self.raise_()
