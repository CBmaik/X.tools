"""QSS styles: service_detail_dialog."""

from __future__ import annotations

from utils.styles.point_detail_dialog import build_styles as _build_point_detail


def build_styles(*, down_arrow_path: str, calendar_path: str) -> dict[str, str]:
    return dict(_build_point_detail(down_arrow_path=down_arrow_path, calendar_path=calendar_path))
