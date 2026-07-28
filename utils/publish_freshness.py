"""发布时间新鲜度：测点表、事件表、服务表与设备卡片共用。

等级规则（测点 / 服务 / 事件统一）：
- Δt 相对上报策略周期 T（默认 60s）
  - NORMAL：Δt < T + 5s
  - DELAYED：T + 5s ≤ Δt < 3T
  - ABNORMAL：Δt ≥ 3T

事件行的 T 取输出测点的 loop 周期（由调用方传入 period_ms）。
服务入参/出参时间的 T 取关联测点的 loop 周期。
"""
from __future__ import annotations

import time

FRESHNESS_NORMAL = 0
FRESHNESS_DELAYED = 1
FRESHNESS_ABNORMAL = 2
FRESHNESS_NODATA = 3
FRESHNESS_OFF = 4

DEFAULT_PERIOD_MS = 60_000
NORMAL_GRACE_SECONDS = 5
ABNORMAL_PERIOD_RATIO = 3.0


def freshness_level_from_ts(
    ts,
    *,
    period_ms=None,
    now=None,
    is_event: bool = False,
) -> int:
    """根据发布时间戳计算新鲜度等级。

    is_event 保留兼容旧调用，不再改变阈值；事件与测点共用 T+5 / 3T。
    """
    del is_event
    try:
        ts_val = float(ts or 0)
    except (TypeError, ValueError):
        return FRESHNESS_NODATA
    if ts_val <= 0:
        return FRESHNESS_NODATA

    if ts_val > 10**12:
        ts_val = ts_val / 1000.0
    now_s = float(now if now is not None else time.time())
    delta_seconds = max(0.0, now_s - ts_val)

    pm = int(period_ms or 0)
    if pm <= 0:
        pm = DEFAULT_PERIOD_MS
    period_seconds = pm / 1000.0
    if period_seconds <= 0:
        return FRESHNESS_NORMAL
    normal_limit = period_seconds + NORMAL_GRACE_SECONDS
    abnormal_limit = period_seconds * ABNORMAL_PERIOD_RATIO
    if delta_seconds < normal_limit:
        return FRESHNESS_NORMAL
    if delta_seconds < abnormal_limit:
        return FRESHNESS_DELAYED
    return FRESHNESS_ABNORMAL


def freshness_color_token(level: int):
    """返回 design_tokens 色名；NODATA/OFF 用 muted。"""
    if level == FRESHNESS_NORMAL:
        return "primary"
    if level == FRESHNESS_DELAYED:
        return "muted"
    if level == FRESHNESS_ABNORMAL:
        return "destructive"
    if level == FRESHNESS_NODATA:
        return "muted"
    return None


def freshness_dot_hex(level: int, *, dark=None) -> str:
    """圆点 CSS/QColor 用的 hex 色。"""
    from utils.design_tokens import color
    from utils.theme_palette import is_app_dark

    token = freshness_color_token(level) or "muted"
    if dark is None:
        dark = is_app_dark()
    return str(color(token, dark=dark))
