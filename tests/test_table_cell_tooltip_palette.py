"""悬停提示全局配色测试。"""

from unittest.mock import patch

from utils.hover_tooltip_palette import hover_tooltip_palette
from utils.rounded_tooltip import table_cell_tooltip_palette


def test_dark_mode_uses_light_background():
    with patch("utils.theme_palette.is_app_dark", return_value=True):
        bg, border, text = hover_tooltip_palette()
    assert bg.red() > 200 and bg.green() > 200
    assert "28" in text
    assert border.alpha() > 0


def test_light_mode_uses_dark_background():
    with patch("utils.theme_palette.is_app_dark", return_value=False):
        bg, border, text = hover_tooltip_palette()
    assert bg.red() < 50 and bg.green() < 50
    assert "242" in text or "247" in text


def test_table_cell_alias_matches_global_palette():
    with patch("utils.theme_palette.is_app_dark", return_value=True):
        assert table_cell_tooltip_palette() == hover_tooltip_palette()
