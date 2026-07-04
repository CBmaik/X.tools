"""全项目综合分析与建议措施单元测试。"""

from __future__ import annotations

import unittest

from components.ai.alm_db_insights import build_recommended_actions, build_test_plan_insights
from components.ai.alm_query_intent import (
    wants_project_wide_analysis,
    wants_solution_recommendations,
)
from components.ai.alm_tool_registry import infer_tool_plan_from_prompt


class AlmProjectAnalysisTests(unittest.TestCase):
    def test_project_wide_intent(self) -> None:
        self.assertTrue(wants_project_wide_analysis("分析一下整个项目的综合情况"))
        self.assertTrue(wants_solution_recommendations("缺陷积压严重怎么办"))

    def test_project_wide_routes_to_deep_context(self) -> None:
        plan = infer_tool_plan_from_prompt("整个项目有什么风险，给出解决方案")
        self.assertIsNotNone(plan)
        tool = (plan.get("tools") or [{}])[0]
        self.assertEqual(tool.get("name"), "get_analysis_context")
        args = tool.get("args") or {}
        self.assertTrue(args.get("deep"))
        self.assertTrue(args.get("include_test_plans"))

    def test_recommended_actions_from_metrics(self) -> None:
        actions = build_recommended_actions(
            {
                "metrics": {
                    "defect_in_progress_ratio": 0.6,
                    "work_in_progress_ratio": 0.2,
                    "defect_to_work_ratio": 0.5,
                },
                "overview": {
                    "work_item_total": 100,
                    "defect_total": 50,
                },
                "insights": [],
            }
        )
        self.assertTrue(actions)
        self.assertTrue(any("缺陷" in a.get("area", "") for a in actions))

    def test_test_plan_insights(self) -> None:
        insights = build_test_plan_insights(
            {
                "overview": {"test_plan_total": 5, "test_plan_case_total": 200},
                "test_plan_summary": {
                    "top_failed_plans": [{"name": "回归计划", "count": 12}],
                },
            }
        )
        self.assertTrue(any("回归计划" in item for item in insights))


if __name__ == "__main__":
    unittest.main()
