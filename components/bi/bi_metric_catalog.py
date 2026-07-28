"""BI 指标目录：内置默认 + 可选 bi_config.json metrics 节自定义。"""

from __future__ import annotations

from typing import Any

from components.bi.bi_config_store import (
    SECTION_METRICS,
    bi_config_mtime,
    load_bi_config_section,
)
from components.bi.bi_metric_types import BiMetricCatalog, BiMetricDefinition

BI_METRICS_CONFIG_FILE = "bi_config.json"  # legacy alias → unified config

_DEFAULT_METRICS: list[BiMetricDefinition] = [
    BiMetricDefinition(
        key="bug_count",
        title="缺陷数量",
        hint="（个）",
        format="integer",
        source="defect_count",
    ),
    BiMetricDefinition(
        key="defect_closed_loop_count",
        title="完成缺陷闭环",
        hint="（个）",
        format="integer",
        source="defect_count",
    ),
    BiMetricDefinition(
        key="defect_unclosed_count",
        title="未闭环缺陷",
        hint="（个）",
        format="integer",
        source="defect_count",
    ),
    BiMetricDefinition(
        key="severe_defect_rate",
        title="严重缺陷率",
        hint="（指标 < 5%）",
        format="percent",
        source="computed",
        threshold_hint="< 5%",
    ),
    BiMetricDefinition(
        key="regression_fail_rate",
        title="回归不通过率",
        hint="（指标 < 15%）",
        format="percent",
        source="computed",
        threshold_hint="< 15%",
    ),
    BiMetricDefinition(
        key="test_submit_delay_days",
        title="提测延期",
        hint="（天）",
        format="days",
        source="computed",
    ),
    BiMetricDefinition(
        key="timely_fix_rate",
        title="缺陷及时修复率",
        hint="（指标 > 80%）",
        format="percent",
        source="computed",
        threshold_hint="> 80%",
    ),
    BiMetricDefinition(
        key="low_quality_defect_rate",
        title="低质量缺陷率",
        hint="（指标 < 15%）",
        format="percent",
        source="computed",
        threshold_hint="< 15%",
    ),
]

_DEFAULT_CATALOG = BiMetricCatalog(
    metrics=list(_DEFAULT_METRICS),
    grid_columns=3,
    card_min_height=96,
    card_spacing=12,
)

_catalog_cache: BiMetricCatalog | None = None
_catalog_cache_mtime: float | None = None


def _parse_metric_entry(raw: dict[str, Any]) -> BiMetricDefinition | None:
    key = str(raw.get("key", "") or "").strip()
    title = str(raw.get("title", "") or "").strip()
    if not key or not title:
        return None
    fmt = str(raw.get("format", "text") or "text").strip().lower()
    if fmt not in {"integer", "percent", "days", "text"}:
        fmt = "text"
    source = str(raw.get("source", "computed") or "computed").strip().lower()
    if source not in {"defect_count", "computed"}:
        source = "computed"
    return BiMetricDefinition(
        key=key,
        title=title,
        hint=str(raw.get("hint", "") or ""),
        format=fmt,  # type: ignore[arg-type]
        source=source,  # type: ignore[arg-type]
        placeholder=str(raw.get("placeholder", "—") or "—"),
        threshold_hint=str(raw.get("threshold_hint", "") or ""),
    )


def invalidate_bi_metric_catalog_cache() -> None:
    global _catalog_cache, _catalog_cache_mtime
    _catalog_cache = None
    _catalog_cache_mtime = None


def _load_bi_metric_catalog_from_disk() -> BiMetricCatalog:
    data = load_bi_config_section(SECTION_METRICS)
    if not data:
        return _DEFAULT_CATALOG

    metrics_raw = data.get("metrics")
    if not isinstance(metrics_raw, list) or not metrics_raw:
        return _DEFAULT_CATALOG

    metrics: list[BiMetricDefinition] = []
    for entry in metrics_raw:
        if not isinstance(entry, dict):
            continue
        parsed = _parse_metric_entry(entry)
        if parsed is not None:
            metrics.append(parsed)

    if not metrics:
        return _DEFAULT_CATALOG

    columns = int(data.get("grid_columns", _DEFAULT_CATALOG.grid_columns) or 3)
    columns = max(1, min(columns, 6))
    card_min_height = int(data.get("card_min_height", _DEFAULT_CATALOG.card_min_height) or 96)
    card_spacing = int(data.get("card_spacing", _DEFAULT_CATALOG.card_spacing) or 12)

    return BiMetricCatalog(
        metrics=metrics,
        grid_columns=columns,
        card_min_height=max(72, card_min_height),
        card_spacing=max(4, card_spacing),
    )


def load_bi_metric_catalog() -> BiMetricCatalog:
    """加载指标目录；配置文件不存在时使用内置默认。"""
    global _catalog_cache, _catalog_cache_mtime
    mtime = bi_config_mtime()
    if _catalog_cache is not None and _catalog_cache_mtime == mtime:
        return _catalog_cache
    catalog = _load_bi_metric_catalog_from_disk()
    _catalog_cache = catalog
    _catalog_cache_mtime = mtime
    return catalog


WORK_ITEM_COUNT_METRIC_KEY = "work_item_count"

_WORK_ITEM_CATALOG = BiMetricCatalog(
    metrics=[
        BiMetricDefinition(
            key=WORK_ITEM_COUNT_METRIC_KEY,
            title="工作项数量",
            hint="（个）",
            format="integer",
            source="computed",
        )
    ],
    grid_columns=1,
    card_min_height=112,
    card_spacing=14,
)


def load_bi_work_item_metric_catalog() -> BiMetricCatalog:
    """工作项可视化页指标目录（单指标）。"""
    return _WORK_ITEM_CATALOG


ONLINE_BUG_ESCAPE_RATE_METRIC_KEY = "online_bug_escape_rate"

_ESCAPE_RATE_CATALOG = BiMetricCatalog(
    metrics=[
        BiMetricDefinition(
            key=ONLINE_BUG_ESCAPE_RATE_METRIC_KEY,
            title="线上BUG逃逸率",
            hint="（严重等级缺陷逃逸率＜0.5%；其他等级缺陷逃逸率＜5%）",
            format="percent",
            source="computed",
            threshold_hint="严重等级缺陷逃逸率＜0.5%；其他等级缺陷逃逸率＜5%",
        ),
    ],
    grid_columns=1,
    card_min_height=112,
    card_spacing=14,
)


def load_bi_escape_rate_metric_catalog() -> BiMetricCatalog:
    """线上 BUG 逃逸率页指标目录。"""
    return _ESCAPE_RATE_CATALOG
