"""小泰 AI 数据分析 brief 与 LLM 路由单元测试。"""

from __future__ import annotations

import unittest

from components.ai.alm_analysis_brief import (
    build_analysis_brief,
    synthesize_offline_analysis,
)
from components.ai.alm_tool_registry import needs_llm_summary


class AlmAnalysisBriefTests(unittest.TestCase):
    def test_needs_llm_summary_always_for_successful_tools(self) -> None:
        runs = [
            {
                "name": "aggregate_by_status",
                "result": {"ok": True, "total": 10},
            }
        ]
        self.assertTrue(needs_llm_summary("进行中的有多少", runs))

    def test_needs_llm_summary_false_when_no_tools(self) -> None:
        self.assertFalse(needs_llm_summary("你好", []))

    def test_build_analysis_brief_includes_report_and_json(self) -> None:
        brief = build_analysis_brief(
            "整个项目有什么风险",
            [
                {
                    "name": "get_analysis_context",
                    "args": {"deep": True},
                    "result": {
                        "ok": True,
                        "analysis_depth": "deep",
                        "insights": ["缺陷进行中占比偏高"],
                        "recommended_actions": [
                            {
                                "priority": "高",
                                "action": "优先关闭高优缺陷",
                                "area": "缺陷",
                                "basis": "占比",
                            }
                        ],
                    },
                }
            ],
            "【本地 ALM 深度分析快照】缺陷 50 条",
        )
        self.assertIn("本地预分析报告", brief)
        self.assertIn("缺陷进行中", brief)
        self.assertIn("结构化查询结果 JSON", brief)

    def test_offline_analysis_not_empty(self) -> None:
        text = synthesize_offline_analysis(
            "有多少缺陷",
            [
                {
                    "name": "aggregate_by_status",
                    "result": {
                        "ok": True,
                        "total": 42,
                        "items": [{"name": "进行中", "count": 10}],
                        "insights": ["进行中占比 24%"],
                    },
                }
            ],
            "【状态分布】合计 42",
        )
        self.assertIsNotNone(text)
        assert text is not None
        self.assertIn("API Key", text)
        self.assertIn("42", text)


if __name__ == "__main__":
    unittest.main()
