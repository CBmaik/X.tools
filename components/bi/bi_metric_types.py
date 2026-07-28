"""BI 指标卡片数据模型。"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Any, Literal

BiMetricFormat = Literal["integer", "percent", "days", "text"]
BiMetricSource = Literal["defect_count", "computed"]
BiMetricStatus = Literal["neutral", "good", "warning", "bad"]


@dataclass(frozen=True)
class BiMetricDefinition:
    """单张指标卡配置（可由 JSON 覆盖/扩展）。"""

    key: str
    title: str
    hint: str = ""
    format: BiMetricFormat = "text"
    source: BiMetricSource = "computed"
    placeholder: str = "—"
    threshold_hint: str = ""
    columns: int = 1

    @property
    def label_text(self) -> str:
        parts = [str(self.title or "").strip(), str(self.hint or "").strip()]
        return "".join(part for part in parts if part)

    @property
    def subtitle_text(self) -> str:
        threshold = str(self.threshold_hint or "").strip()
        if threshold:
            return threshold
        return str(self.hint or "").strip().strip("（）() ")


@dataclass(frozen=True)
class BiMetricValue:
    """指标展示值（由 resolver 产出）。"""

    display: str
    raw: Any = None
    status: BiMetricStatus = "neutral"
    pending: bool = False
    tooltip: str = ""


@dataclass
class BiMetricCatalog:
    """指标面板布局与条目列表。"""

    metrics: list[BiMetricDefinition] = field(default_factory=list)
    grid_columns: int = 3
    card_min_height: int = 96
    card_spacing: int = 12

    def metric_by_key(self, key: str) -> BiMetricDefinition | None:
        token = str(key or "").strip()
        for item in self.metrics:
            if item.key == token:
                return item
        return None


def evaluate_percent_threshold_status(
    definition: BiMetricDefinition,
    rate_percent: float,
) -> BiMetricStatus:
    """按指标 threshold_hint 判定达标状态（与看板/趋势图阈值线口径一致）。"""
    hint = str(definition.threshold_hint or "").strip()
    if not hint or definition.format != "percent":
        return "neutral"
    match = re.search(r"([<>])\s*([\d.]+)\s*%", hint)
    if not match:
        return "neutral"
    threshold = float(match.group(2))
    if match.group(1) == "<":
        return "good" if rate_percent < threshold else "bad"
    return "good" if rate_percent > threshold else "bad"
