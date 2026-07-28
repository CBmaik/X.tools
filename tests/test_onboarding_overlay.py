"""Onboarding overlay page buttons and finished signal."""
from __future__ import annotations

import sys
from pathlib import Path

from PyQt6.QtGui import QColor, QImage
from PyQt6.QtWidgets import QApplication, QWidget

_APP = None


def _qapp() -> QApplication:
    global _APP
    _APP = QApplication.instance() or QApplication(sys.argv)
    return _APP


def _make_png(path: Path, color: str = "#0D9488", *, w: int = 64, h: int = 64) -> None:
    img = QImage(w, h, QImage.Format.Format_ARGB32)
    img.fill(QColor(color))
    assert img.save(str(path), "PNG")


def test_first_page_skip_next_and_finish_emits(tmp_path: Path, monkeypatch):
    _qapp()
    from components.onboarding.onboarding_overlay import OnboardingOverlay
    from utils import onboarding_pref as pref

    p1 = tmp_path / "01.png"
    p2 = tmp_path / "02.png"
    _make_png(p1, "#112233")
    _make_png(p2, "#334455")
    pref_path = tmp_path / "app_preferences.json"
    monkeypatch.setattr(pref, "_config_path", lambda: str(pref_path))
    pref.invalidate_onboarding_pref_cache()

    host = QWidget()
    host.resize(800, 600)
    overlay = OnboardingOverlay(host, page_paths=[str(p1), str(p2)])
    finished = {"n": 0}
    overlay.finished.connect(lambda: finished.__setitem__("n", finished["n"] + 1))

    try:
        assert overlay.page_index == 0
        assert overlay._left_btn.text() == "跳过"
        assert overlay._right_btn.text() == "下一步"
        # 图片铺满；按钮叠在图片内（仍在 overlay 几何内）
        assert overlay._image_label.geometry() == overlay.rect()
        assert overlay.rect().contains(overlay._left_btn.geometry())
        assert overlay.rect().contains(overlay._right_btn.geometry())
        assert overlay._left_btn.geometry().bottom() <= overlay.height()
        assert overlay._left_btn.y() > overlay.height() // 2

        overlay._on_right()
        assert overlay.page_index == 1
        assert overlay._left_btn.text() == "上一步"
        assert overlay._right_btn.text() == "完成"

        overlay._on_left()
        assert overlay.page_index == 0
        assert overlay._left_btn.text() == "跳过"

        overlay._on_left()  # skip
        assert finished["n"] == 1
        assert pref.is_onboarding_completed() is True
    finally:
        try:
            overlay.close()
            overlay.deleteLater()
        except RuntimeError:
            pass
        host.close()
        host.deleteLater()


def test_complete_on_last_page(tmp_path: Path, monkeypatch):
    _qapp()
    from components.onboarding.onboarding_overlay import OnboardingOverlay
    from utils import onboarding_pref as pref

    p1 = tmp_path / "01.png"
    p2 = tmp_path / "02.png"
    _make_png(p1)
    _make_png(p2)
    pref_path = tmp_path / "prefs.json"
    monkeypatch.setattr(pref, "_config_path", lambda: str(pref_path))
    pref.invalidate_onboarding_pref_cache()

    host = QWidget()
    host.resize(640, 480)
    overlay = OnboardingOverlay(host, page_paths=[str(p1), str(p2)])
    done = []
    overlay.finished.connect(lambda: done.append(True))
    try:
        overlay._on_right()
        overlay._on_right()
        assert done == [True]
        assert pref.is_onboarding_completed() is True
    finally:
        try:
            overlay.close()
            overlay.deleteLater()
        except RuntimeError:
            pass
        host.close()
        host.deleteLater()


def test_scale_onboarding_pixmap_dpr_and_contain(tmp_path: Path):
    _qapp()
    from PyQt6.QtCore import QSize
    from PyQt6.QtGui import QPixmap

    from components.onboarding.onboarding_overlay import scale_onboarding_pixmap

    src_path = tmp_path / "wide.png"
    _make_png(src_path, "#112233", w=400, h=100)
    source = QPixmap(str(src_path))
    assert not source.isNull()

    # Wide 4:1 into 400x400 at 2x DPR → physical 800x200, logical 400x100
    scaled = scale_onboarding_pixmap(source, QSize(400, 400), 2.0)
    assert not scaled.isNull()
    assert abs(scaled.devicePixelRatio() - 2.0) < 1e-6
    # PyQt6: width()/height() are buffer pixels; logical size via deviceIndependentSize
    assert abs(scaled.width() - 800) <= 1
    assert abs(scaled.height() - 200) <= 1
    logical = scaled.deviceIndependentSize()
    assert abs(logical.width() - 400.0) < 1.0
    assert abs(logical.height() - 100.0) < 1.0
    assert abs((logical.width() / logical.height()) - 4.0) < 0.05


def test_overlay_image_contain_letterbox(tmp_path: Path, monkeypatch):
    _qapp()
    from components.onboarding.onboarding_overlay import OnboardingOverlay
    from utils import onboarding_pref as pref

    src = tmp_path / "wide.png"
    _make_png(src, "#112233", w=400, h=100)
    pref_path = tmp_path / "prefs.json"
    monkeypatch.setattr(pref, "_config_path", lambda: str(pref_path))
    pref.invalidate_onboarding_pref_cache()

    host = QWidget()
    host.resize(400, 400)
    overlay = OnboardingOverlay(host, page_paths=[str(src)])
    try:
        pm = overlay._image_label.pixmap()
        assert pm is not None and not pm.isNull()
        logical = pm.deviceIndependentSize()
        assert logical.width() <= overlay.width() + 1
        assert logical.height() < overlay.height() - 1
        assert abs((logical.width() / logical.height()) - 4.0) < 0.05
    finally:
        try:
            overlay.close()
            overlay.deleteLater()
        except RuntimeError:
            pass
        host.close()
        host.deleteLater()
