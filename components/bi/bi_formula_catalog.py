"""BI 计算公式说明：与 bi_metrics_resolver / load_bi_scope_metric_bundle 口径一致。"""

from __future__ import annotations

from components.bi.bi_metric_types import BiMetricCatalog
from components.alm.http.alm_task_db_load import (
    BI_DEFECT_LEVEL_SEVERE,
    BI_DEFECT_QUALITY_LOW,
    BI_TIMELY_FIX_THRESHOLD_HOURS,
)

# 仅展示需说明分子分母的比率类指标；key 与 bi_metric_catalog 一致。
_BI_FORMULA_BY_KEY: dict[str, str] = {
    "severe_defect_rate": (
        f"严重缺陷率 = 缺陷等级为{BI_DEFECT_LEVEL_SEVERE}数 / 缺陷总数"
    ),
    "regression_fail_rate": (
        "回归不通过率 = 回归不通过停留次数 ≥ 1 的数量 / 缺陷总数"
    ),
    "timely_fix_rate": (
        f"缺陷及时修复率 = 提出缺陷 {int(BI_TIMELY_FIX_THRESHOLD_HOURS)} 小时内切为待回归的数量 / 缺陷总数"
    ),
    "low_quality_defect_rate": (
        f"低质量缺陷率 = 缺陷质量{BI_DEFECT_QUALITY_LOW}（研发自测后明显能够发现的问题）数量 / 缺陷总数"
    ),
    "online_bug_escape_rate": (
        "线上BUG逃逸率 = 筛选出来的缺陷数 / 季度中缺陷总数"
        "（不含迭代「生产环境告警问题」）\n"
        "指标：严重等级缺陷逃逸率＜0.5%，其他等级缺陷逃逸率＜5%"
    ),
}


def formula_line_for_metric_key(key: str) -> str | None:
    token = str(key or "").strip()
    if not token:
        return None
    return _BI_FORMULA_BY_KEY.get(token)


def bi_formula_lines_for_catalog(catalog: BiMetricCatalog) -> list[str]:
    """按当前指标目录顺序返回应展示的计算公式（与卡片一一对应）。"""
    lines: list[str] = []
    seen: set[str] = set()
    for definition in catalog.metrics:
        raw = formula_line_for_metric_key(definition.key)
        if not raw:
            continue
        # 支持文案内换行：拆成多条，便于阈值等指标分行展示
        for part in str(raw).splitlines():
            line = part.strip()
            if not line or line in seen:
                continue
            seen.add(line)
            lines.append(line)
    return lines
