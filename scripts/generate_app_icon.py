"""Generate creatives/X.tools.png + .ico with a larger glyph for taskbar/shell."""
from __future__ import annotations

import struct
import sys
from pathlib import Path

from PIL import Image

PROJECT_ROOT = Path(__file__).resolve().parents[1]
PNG_PATH = PROJECT_ROOT / "creatives" / "X.tools.png"
ICO_PATH = PROJECT_ROOT / "creatives" / "X.tools.ico"
ICO_SIZES = (256, 128, 64, 48, 32, 24, 16)
MASTER_SIZE = 256
# Per-side margin on the master canvas. Source art was ~15%+ empty; tighten so
# Windows taskbar / shell icons read larger without clipping anti-aliased edges.
CONTENT_MARGIN = 0.05


def _inspect_ico(path: Path) -> dict:
    raw = path.read_bytes()
    count = raw[4]
    entries: list[dict] = []
    png_count = 0
    bmp_count = 0
    for index in range(count):
        offset = 6 + index * 16
        width, height, _, _, _, _, size, image_offset = struct.unpack_from("<BBBBHHII", raw, offset)
        width = width or 256
        height = height or 256
        chunk = raw[image_offset : image_offset + size]
        if chunk[:8] == b"\x89PNG\r\n\x1a\n":
            kind = "PNG"
            png_count += 1
        else:
            kind = "BMP"
            bmp_count += 1
        entries.append({"size": [width, height], "bytes": size, "type": kind})
    return {
        "path": str(path),
        "bytes": path.stat().st_size,
        "entry_count": count,
        "png_count": png_count,
        "bmp_count": bmp_count,
        "entries": entries,
    }


def _content_bbox(image: Image.Image) -> tuple[int, int, int, int]:
    bbox = image.getbbox()
    if bbox is None:
        raise ValueError("Icon has no opaque pixels")
    return bbox


def _largest_ico_frame(path: Path) -> Image.Image:
    ico = Image.open(path)
    best: Image.Image | None = None
    for index in range(getattr(ico, "n_frames", 1)):
        ico.seek(index)
        frame = ico.convert("RGBA")
        if best is None or frame.size[0] * frame.size[1] > best.size[0] * best.size[1]:
            best = frame.copy()
    if best is None:
        raise ValueError(f"ICO has no frames: {path}")
    return best


def _load_source_image() -> Image.Image:
    """优先 PNG；若 PNG 缺失或全透明则从 ICO 恢复。"""
    if PNG_PATH.is_file():
        png = Image.open(PNG_PATH).convert("RGBA")
        if png.getbbox() is not None:
            return png
    if ICO_PATH.is_file():
        return _largest_ico_frame(ICO_PATH)
    raise FileNotFoundError(
        f"Missing usable icon source: {PNG_PATH} (empty/missing) and {ICO_PATH}"
    )


def fit_glyph_to_canvas(
    source: Image.Image,
    size: int = MASTER_SIZE,
    margin: float = CONTENT_MARGIN,
) -> Image.Image:
    """Crop transparent padding and scale the glyph to fill most of a square canvas."""
    rgba = source.convert("RGBA")
    cropped = rgba.crop(_content_bbox(rgba))
    canvas = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    inner = max(1, int(round(size * (1.0 - 2.0 * margin))))
    cw, ch = cropped.size
    scale = min(inner / cw, inner / ch)
    nw = max(1, int(round(cw * scale)))
    nh = max(1, int(round(ch * scale)))
    resized = cropped.resize((nw, nh), Image.Resampling.LANCZOS)
    canvas.paste(resized, ((size - nw) // 2, (size - nh) // 2), resized)
    if canvas.getbbox() is None:
        raise ValueError("Generated icon canvas is fully transparent")
    return canvas


def generate_app_icon() -> Path:
    master = fit_glyph_to_canvas(_load_source_image(), MASTER_SIZE, CONTENT_MARGIN)
    PNG_PATH.parent.mkdir(parents=True, exist_ok=True)
    master.save(PNG_PATH, format="PNG")
    master.save(
        ICO_PATH,
        format="ICO",
        sizes=[(size, size) for size in ICO_SIZES],
        bitmap_format="bmp",
    )
    return ICO_PATH


def main() -> int:
    try:
        path = generate_app_icon()
    except Exception as exc:
        print(f"[FAIL] {exc}", file=sys.stderr)
        return 1

    info = _inspect_ico(path)
    print(f"[OK] Generated icon: {path} ({info['entry_count']} sizes)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
