"""主窗口 / 弹窗壳层自绘投影：tokens 与绘制烟雾测试。"""

from __future__ import annotations

from PyQt6.QtCore import QRectF
from PyQt6.QtGui import QImage, QPainter

from utils.chrome_shadow import paint_rounded_drop_shadow
from utils.design_tokens import shadow_spec


def test_shadow_spec_window_dark_converged():
    spec = shadow_spec("window", dark=True)
    assert spec["pad"] == 8
    assert spec["blur_steps"] == 6
    assert spec["offset_y"] == 2
    assert 50 <= spec["alpha"] <= 90


def test_shadow_spec_sm_light_weaker_than_dark():
    light = shadow_spec("sm", dark=False)
    dark = shadow_spec("sm", dark=True)
    assert light["pad"] == 5
    assert dark["alpha"] > light["alpha"]


def test_shadow_spec_unknown_raises():
    try:
        shadow_spec("nope")  # type: ignore[arg-type]
        assert False, "expected KeyError"
    except KeyError:
        pass


def test_paint_rounded_drop_shadow_layers():
    img = QImage(120, 80, QImage.Format.Format_ARGB32_Premultiplied)
    img.fill(0)
    painter = QPainter(img)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing)
    spec = shadow_spec("sm", dark=True)
    content = QRectF(spec["pad"], spec["pad"], 120 - 2 * spec["pad"], 80 - 2 * spec["pad"])
    layers = paint_rounded_drop_shadow(painter, content, 12.0, spec)
    painter.end()
    assert layers >= 3


def test_paint_rounded_drop_shadow_stays_in_outer_bounds():
    """offset_y 不得把阴影画到 content 外扩 pad 之外。"""
    img = QImage(100, 80, QImage.Format.Format_ARGB32_Premultiplied)
    img.fill(0)
    painter = QPainter(img)
    spec = {"pad": 8, "blur_steps": 6, "offset_y": 20, "alpha": 120}
    content = QRectF(8, 8, 84, 64)
    paint_rounded_drop_shadow(painter, content, 10.0, spec)
    painter.end()
    # 底边外 1 行应仍为透明（outer.bottom = 72）
    for x in range(100):
        assert img.pixelColor(x, 79).alpha() == 0


def test_paint_rounded_drop_shadow_zero_pad():
    img = QImage(40, 40, QImage.Format.Format_ARGB32_Premultiplied)
    img.fill(0)
    painter = QPainter(img)
    layers = paint_rounded_drop_shadow(
        painter,
        QRectF(0, 0, 40, 40),
        8.0,
        {"pad": 0, "blur_steps": 8, "offset_y": 2, "alpha": 100},
    )
    painter.end()
    assert layers == 0


def test_window_base_shadow_pad_maximized(monkeypatch):
    from window_base import WindowBase

    wb = WindowBase.__new__(WindowBase)
    monkeypatch.setattr(wb, "_fixed_resize_blocked", lambda: True)
    assert wb._chrome_shadow_pad() == 0


def test_window_base_shadow_pad_normal(monkeypatch):
    from window_base import WindowBase

    wb = WindowBase.__new__(WindowBase)
    monkeypatch.setattr(wb, "_fixed_resize_blocked", lambda: False)
    monkeypatch.setattr(
        "utils.design_tokens.shadow_spec",
        lambda name, *, dark=None: {"pad": 8, "blur_steps": 6, "offset_y": 2, "alpha": 70},
    )
    monkeypatch.setattr("utils.theme_palette.is_app_dark", lambda: True)
    assert wb._chrome_shadow_pad() == 8


def test_collapsed_window_width_includes_shadow_pad():
    from utils.right_panel_collapse_manager import RightPanelCollapseManager

    rpc = RightPanelCollapseManager.__new__(RightPanelCollapseManager)
    rpc.main_window = type("MW", (), {"_chrome_shadow_pad": lambda self: 8})()
    rpc._sidebar_width = lambda: 0
    assert rpc._collapsed_window_width(360) == 376
