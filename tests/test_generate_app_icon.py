"""App icon generation: crop padding and enlarge glyph for shell/taskbar."""
from __future__ import annotations

from PIL import Image

from scripts.generate_app_icon import CONTENT_MARGIN, MASTER_SIZE, fit_glyph_to_canvas


def test_fit_glyph_to_canvas_enlarges_padded_source():
    src = Image.new("RGBA", (128, 128), (0, 0, 0, 0))
    # Small green square in the center (~25% of canvas)
    src.paste((0, 200, 120, 255), (40, 40, 88, 88))

    out = fit_glyph_to_canvas(src, size=MASTER_SIZE, margin=CONTENT_MARGIN)
    assert out.size == (MASTER_SIZE, MASTER_SIZE)
    bbox = out.getbbox()
    assert bbox is not None
    left, top, right, bottom = bbox
    assert left <= MASTER_SIZE * CONTENT_MARGIN + 2
    assert top <= MASTER_SIZE * CONTENT_MARGIN + 2
    assert MASTER_SIZE - right <= MASTER_SIZE * CONTENT_MARGIN + 2
    assert MASTER_SIZE - bottom <= MASTER_SIZE * CONTENT_MARGIN + 2
    fill = (right - left) * (bottom - top) / (MASTER_SIZE * MASTER_SIZE)
    assert fill >= 0.70


def test_fit_glyph_idempotent_when_already_tight():
    src = Image.new("RGBA", (128, 128), (0, 0, 0, 0))
    src.paste((0, 200, 120, 255), (40, 40, 88, 88))
    once = fit_glyph_to_canvas(src)
    twice = fit_glyph_to_canvas(once)
    assert once.getbbox() == twice.getbbox()
