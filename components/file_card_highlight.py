"""设备卡片高亮与 opt3 闪烁（由 FileCard 混入）。"""

from __future__ import annotations

from PyQt6.QtCore import QElapsedTimer, QTimer

from utils import file_card_styles as fcs
from utils.safe_logger import safe_debug, safe_error


class FileCardHighlightMixin:
    _active_highlights: set = set()

    def _apply_opt3_blink_visuals(self):
        if not getattr(self, "_is_cleanup_scheduled", False) and self.background_widget is not None:
            self.setStyleSheet(fcs.success_highlight_outer_qss())
            self.background_widget.setStyleSheet(fcs.success_highlight_surface_qss())

    def _restore_opt3_saved_styles(self):
        if getattr(self, "_is_cleanup_scheduled", False) or self.background_widget is None:
            return
        card = getattr(self, "_opt3_saved_card", None)
        bg = getattr(self, "_opt3_saved_bg", None)
        if card is not None:
            self.setStyleSheet(card if str(card).strip() else "")
        if bg is not None and str(bg).strip():
            self.background_widget.setStyleSheet(bg)
        else:
            self.update_background_color()

    def _cancel_opt3_blink(self, force=False):
        if not force and not getattr(self, "_opt3_blink_active", False):
            return
        self._opt3_blink_active = False
        try:
            if self._opt3_blink_timer is not None:
                self._opt3_blink_timer.stop()
                try:
                    self._opt3_blink_timer.timeout.disconnect()
                except TypeError:
                    pass
                self._opt3_blink_timer = None
        except Exception:
            self._opt3_blink_timer = None
        try:
            self._restore_opt3_saved_styles()
        except Exception:
            try:
                self.update_background_color()
            except Exception:
                pass
        fn = getattr(self, "file_name", None)
        if fn:
            FileCardHighlightMixin._active_highlights.discard(fn)
        for attr in (
            "_opt3_saved_bg",
            "_opt3_saved_card",
            "_opt3_blink_elapsed",
            "_opt3_blink_total_ms",
            "_opt3_blink_phase_ms",
        ):
            if hasattr(self, attr):
                try:
                    delattr(self, attr)
                except Exception:
                    setattr(self, attr, None)
        self._opt3_blink_showing = False

    def _on_opt3_blink_tick(self):
        try:
            et = getattr(self, "_opt3_blink_elapsed", None)
            if et is None:
                self._cancel_opt3_blink(force=True)
                return
            elapsed = et.elapsed()
            if elapsed >= self._opt3_blink_total_ms:
                self._cancel_opt3_blink()
                return
            if self._opt3_blink_showing:
                self._restore_opt3_saved_styles()
                self._opt3_blink_showing = False
            else:
                self._apply_opt3_blink_visuals()
                self._opt3_blink_showing = True
        except Exception as e:
            safe_error(f"opt3 闪烁 tick 失败: {e}")
            self._cancel_opt3_blink(force=True)

    def highlight_opt3_blink(self, total_ms=10000, phase_ms=500, restart_if_active=True):
        file_name = getattr(self, "file_name", None)
        try:
            if (
                file_name
                and file_name in FileCardHighlightMixin._active_highlights
                and not restart_if_active
            ):
                safe_debug(f"FileCard {file_name} opt3 闪烁跳过（已有活跃高亮）")
                return
            if self._is_cleanup_scheduled:
                safe_debug(f"FileCard {file_name} opt3 闪烁跳过（widget待销毁）")
                return

            self._cancel_opt3_blink()

            if self._highlight_timer is not None:
                try:
                    self._highlight_timer.stop()
                    if file_name:
                        FileCardHighlightMixin._active_highlights.discard(file_name)
                except Exception:
                    pass
                self._highlight_timer = None

            if file_name:
                FileCardHighlightMixin._active_highlights.add(file_name)

            self._opt3_saved_bg = self.background_widget.styleSheet() or ""
            self._opt3_saved_card = self.styleSheet() or ""
            self._opt3_blink_total_ms = max(phase_ms * 2, int(total_ms))
            self._opt3_blink_phase_ms = max(1, int(phase_ms))
            self._opt3_blink_showing = True
            self._opt3_blink_elapsed = QElapsedTimer()
            self._opt3_blink_elapsed.start()
            self._opt3_blink_active = True

            self._apply_opt3_blink_visuals()

            self._opt3_blink_timer = QTimer(self)
            self._opt3_blink_timer.setSingleShot(False)
            self._opt3_blink_timer.setInterval(self._opt3_blink_phase_ms)
            self._opt3_blink_timer.timeout.connect(self._on_opt3_blink_tick)
            self._opt3_blink_timer.start()

            safe_debug(
                f"FileCard {file_name} opt3 闪烁开始 total={self._opt3_blink_total_ms}ms "
                f"phase={self._opt3_blink_phase_ms}ms"
            )
        except Exception as e:
            safe_error(f"opt3 闪烁失败: {e}")
            self._cancel_opt3_blink(force=True)

    def highlight_temporarily(self, duration_ms=1500, restart_if_active=False):
        file_name = getattr(self, "file_name", None)

        try:
            self._cancel_opt3_blink()

            if (
                file_name
                and file_name in FileCardHighlightMixin._active_highlights
                and not restart_if_active
            ):
                safe_debug(f"FileCard {file_name} 高亮跳过（已有活跃高亮）")
                return

            if self._is_cleanup_scheduled:
                safe_debug(f"FileCard {file_name} 高亮跳过（widget待销毁）")
                return

            if self._highlight_timer is not None:
                try:
                    self._highlight_timer.stop()
                    if file_name:
                        FileCardHighlightMixin._active_highlights.discard(file_name)
                except Exception:
                    pass

            if file_name:
                FileCardHighlightMixin._active_highlights.add(file_name)

            original_bg_style = self.background_widget.styleSheet() or ""
            original_card_style = self.styleSheet() or ""

            self._apply_opt3_blink_visuals()

            def restore_with_cleanup():
                self._highlight_timer = None
                if file_name:
                    FileCardHighlightMixin._active_highlights.discard(file_name)
                self.setStyleSheet(
                    original_card_style if original_card_style.strip() else ""
                )
                self._restore_original_style(original_bg_style)

            self._highlight_timer = QTimer.singleShot(duration_ms, restore_with_cleanup)

            safe_debug(
                f"FileCard {file_name} 开始短暂高亮 {duration_ms}ms "
                f"（restart_if_active={restart_if_active}）"
            )
        except Exception as e:
            safe_error(f"短暂高亮失败: {e}")
            self._highlight_timer = None
            if file_name:
                FileCardHighlightMixin._active_highlights.discard(file_name)

    def _restore_original_style(self, original_style):
        try:
            if getattr(self, "_is_cleanup_scheduled", False) or self.background_widget is None:
                return
            if original_style:
                self.background_widget.setStyleSheet(original_style)
            else:
                self.update_background_color()
        except Exception as e:
            safe_error(f"恢复样式失败: {e}")
