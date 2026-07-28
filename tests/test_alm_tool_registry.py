"""小泰本地库工具路由单元测试。"""

from __future__ import annotations

import unittest

from components.ai.alm_query_slots import empty_slots, merge_prompt_with_slots
from components.ai.alm_tool_registry import (
    infer_tool_plan_from_prompt,
    is_data_related_query,
    resolve_tool_plan,
)


class AlmToolRegistryTests(unittest.TestCase):
    def test_data_query_colloquial(self) -> None:
        self.assertTrue(is_data_related_query("本地库里还剩多少"))
        self.assertTrue(is_data_related_query("登录相关的问题有哪些"))

    def test_implicit_keyword_routes_to_search(self) -> None:
        plan = infer_tool_plan_from_prompt("配电项目里登录相关的缺陷")
        self.assertIsNotNone(plan)
        tools = plan.get("tools") or []
        self.assertTrue(tools)
        first = tools[0]
        self.assertIn(first.get("name"), {"search_items", "query_defects"})
        keyword = (first.get("args") or {}).get("keyword", "")
        self.assertTrue(keyword)

    def test_count_only_uses_zero_limit(self) -> None:
        plan = infer_tool_plan_from_prompt("进行中的缺陷有多少")
        self.assertIsNotNone(plan)
        args = (plan.get("tools") or [{}])[0].get("args") or {}
        self.assertEqual(args.get("limit"), 0)

    def test_slot_followup_inherits_project(self) -> None:
        slots = empty_slots()
        slots.project_names = ["配电自动化"]
        slots.dataset = "work_items"
        slot_base, _ = merge_prompt_with_slots("只要逾期的", slots)
        plan = resolve_tool_plan("只要逾期的", slot_base=slot_base)
        self.assertEqual(plan.get("mode"), "tools")
        args = (plan.get("tools") or [{}])[0].get("args") or {}
        self.assertEqual(args.get("deadline_mode"), "overdue")
        self.assertTrue(args.get("project_names"))

    def test_dataset_switch_followup(self) -> None:
        slots = empty_slots()
        slots.dataset = "work_items"
        slots.status_categories = ["in_progress"]
        slot_base, updated = merge_prompt_with_slots("缺陷呢", slots)
        self.assertEqual(updated.dataset, "defects")
        plan = resolve_tool_plan("缺陷呢", slot_base=slot_base)
        self.assertIsNotNone(plan)
        args = (plan.get("tools") or [{}])[0].get("args") or {}
        self.assertEqual(args.get("dataset"), "defects")

    def test_defect_tab_ambiguous_count(self) -> None:
        scope = {"dataset": "defects", "on_alm_page": True, "tab_label": "缺陷"}
        plan = infer_tool_plan_from_prompt("进行中的有多少", scope)
        self.assertIsNotNone(plan)
        tool = (plan.get("tools") or [{}])[0]
        self.assertEqual(tool.get("name"), "query_defects")
        self.assertEqual((tool.get("args") or {}).get("limit"), 0)

    def test_defect_rank_uses_creator_role(self) -> None:
        plan = infer_tool_plan_from_prompt("谁提的缺陷最多")
        args = (plan.get("tools") or [{}])[0].get("args") or {}
        self.assertEqual(args.get("person_role"), "creator")

    def test_defect_assignee_rank(self) -> None:
        plan = infer_tool_plan_from_prompt("谁负责的缺陷最多")
        args = (plan.get("tools") or [{}])[0].get("args") or {}
        self.assertEqual(args.get("person_role"), "assignee")

    def test_defect_type_rank_plan(self) -> None:
        plan = infer_tool_plan_from_prompt("BUG什么类型的最多")
        self.assertIsNotNone(plan)
        tool = (plan.get("tools") or [{}])[0]
        self.assertEqual(tool.get("name"), "aggregate_by_dimension")
        self.assertEqual((tool.get("args") or {}).get("dimension"), "defect_type")

    def test_defect_quality_analysis_plan(self) -> None:
        plan = infer_tool_plan_from_prompt("请深度分析缺陷质量风险")
        self.assertIsNotNone(plan)
        args = (plan.get("tools") or [{}])[0].get("args") or {}
        self.assertEqual(args.get("focus_dataset"), "defects")
        self.assertTrue(args.get("deep"))

    def test_defect_commonality_analysis_plan(self) -> None:
        plan = infer_tool_plan_from_prompt("分析现有缺陷存在的共同点")
        self.assertIsNotNone(plan)
        tool = (plan.get("tools") or [{}])[0]
        self.assertEqual(tool.get("name"), "get_analysis_context")
        args = tool.get("args") or {}
        self.assertEqual(args.get("focus_dataset"), "defects")
        self.assertTrue(args.get("deep"))

    def test_severe_defect_count_ratio_plan(self) -> None:
        plan = infer_tool_plan_from_prompt("严重缺陷的有多少？占比多少？")
        self.assertIsNotNone(plan)
        tool = (plan.get("tools") or [{}])[0]
        self.assertEqual(tool.get("name"), "count_defect_filter_share")
        args = tool.get("args") or {}
        self.assertIn("严重", args.get("defect_level_values") or [])

    def test_weekly_report_analysis_context(self) -> None:
        from components.ai.alm_tool_registry import execute_tool_plan

        plan = infer_tool_plan_from_prompt("写一个本周周报")
        self.assertEqual((plan.get("tools") or [{}])[0].get("name"), "get_analysis_context")
        runs = execute_tool_plan(plan.get("tools") or [])
        result = (runs[0].get("result") or {}) if runs else {}
        self.assertTrue(result.get("ok"), result.get("error"))
        self.assertIsInstance(result.get("insights"), list)

    def test_compact_analysis_uses_defect_creators_not_assignees(self) -> None:
        from components.ai.alm_tool_registry import _shrink_tool_result

        shrunk = _shrink_tool_result(
            "get_analysis_context",
            {
                "ok": True,
                "overview": {},
                "defect_creators": [{"name": "李乐", "count": 10}],
                "defect_assignees": [{"name": "李乐", "count": 10}],
                "defect_person_role": "creator",
                "analysis_depth": "deep",
                "insights": ["缺陷创建人 TOP 为「李乐」"],
            },
        )
        self.assertIn("defect_creators", shrunk)
        self.assertNotIn("defect_assignees", shrunk)
        self.assertEqual(shrunk.get("defect_person_role"), "creator")

    def test_scope_sanitize_allows_relaxation_deepcopy(self) -> None:
        import sys
        from copy import deepcopy
        from PyQt6.QtWidgets import QApplication, QMainWindow

        from components.ai.alm_query_relax import build_relaxation_attempts
        from components.ai.alm_ui_context import sanitize_scope

        app = QApplication(sys.argv)
        win = QMainWindow()
        kwargs = {
            "keyword": "test",
            "scope": sanitize_scope({"dataset": "defects", "_live_host": win}),
        }
        attempts = build_relaxation_attempts(kwargs)
        deepcopy(attempts[0][1])
        app.quit()

    def test_test_plan_count_routes(self) -> None:
        plan = infer_tool_plan_from_prompt("有多少进行中的测试计划")
        self.assertIsNotNone(plan)
        tool = (plan.get("tools") or [{}])[0]
        self.assertEqual(tool.get("name"), "query_test_plans")
        self.assertEqual((tool.get("args") or {}).get("limit"), 0)

    def test_test_plan_failed_cases_in_plan(self) -> None:
        plan = infer_tool_plan_from_prompt("配电自动化计划里有哪些失败用例")
        self.assertIsNotNone(plan)
        tool = (plan.get("tools") or [{}])[0]
        self.assertEqual(tool.get("name"), "query_test_plan_cases")
        args = tool.get("args") or {}
        self.assertIn("failed", args.get("result_values") or [])

    def test_test_plan_failed_rank(self) -> None:
        plan = infer_tool_plan_from_prompt("哪个测试计划失败用例最多")
        self.assertIsNotNone(plan)
        self.assertEqual(
            (plan.get("tools") or [{}])[0].get("name"),
            "aggregate_test_plans_by_metric",
        )

    def test_test_plan_steps_query(self) -> None:
        scope = {
            "detail_plan_uuid": "plan-1",
            "detail_plan_name": "回归计划",
        }
        plan = infer_tool_plan_from_prompt("用例 TC-100 的步骤实际结果填完了吗", scope)
        self.assertIsNotNone(plan)
        tool = (plan.get("tools") or [{}])[0]
        self.assertEqual(tool.get("name"), "query_test_plan_steps")
        self.assertEqual((tool.get("args") or {}).get("case_identifier"), "TC-100")

    def test_actual_result_query_t67009(self) -> None:
        scope = {
            "detail_plan_uuid": "plan-1",
            "detail_plan_name": "HEMS功能测试",
        }
        plan = infer_tool_plan_from_prompt("T67009的实际结果是什么", scope)
        self.assertIsNotNone(plan)
        tool = (plan.get("tools") or [{}])[0]
        self.assertEqual(tool.get("name"), "query_actual_results")
        self.assertEqual((tool.get("args") or {}).get("case_identifier"), "T67009")

    def test_actual_result_failed_analysis(self) -> None:
        scope = {"detail_plan_uuid": "plan-1", "detail_plan_name": "回归计划"}
        plan = infer_tool_plan_from_prompt("分析当前计划失败步骤的实际结果", scope)
        self.assertIsNotNone(plan)
        self.assertEqual(
            (plan.get("tools") or [{}])[0].get("name"),
            "analyze_actual_results",
        )

    def test_actual_result_empty_filter(self) -> None:
        plan = infer_tool_plan_from_prompt("哪些步骤实际结果未填", scope={"detail_plan_uuid": "p1"})
        args = (plan.get("tools") or [{}])[0].get("args") or {}
        self.assertEqual(args.get("actual_mode"), "empty")

    def test_actual_result_term_followup_with_slots(self) -> None:
        from components.ai.alm_query_slots import AlmQuerySlots, merge_prompt_with_slots
        from components.ai.alm_tool_registry import apply_tool_runs_to_slots

        slots = AlmQuerySlots(
            dataset="actual_results",
            plan_uuid="plan-abc",
            plan_name="HEMS功能测试",
        )
        slots = apply_tool_runs_to_slots(
            slots,
            prompt="分析实际结果",
            tool_runs=[
                {
                    "name": "analyze_actual_results",
                    "args": {},
                    "result": {
                        "ok": True,
                        "dataset": "actual_results",
                        "plan_uuid": "plan-abc",
                        "plan_name": "HEMS功能测试",
                        "total": 100,
                    },
                }
            ],
        )
        self.assertEqual(slots.plan_uuid, "plan-abc")
        slot_base, _ = merge_prompt_with_slots(
            "实际结果出现的词最多的是什么？",
            slots,
        )
        self.assertEqual(slot_base.get("plan_uuid"), "plan-abc")
        plan = infer_tool_plan_from_prompt(
            "实际结果出现的词最多的是什么？",
            slot_base=slot_base,
        )
        self.assertIsNotNone(plan)
        tool = (plan.get("tools") or [{}])[0]
        self.assertEqual(tool.get("name"), "aggregate_actual_result_terms")
        self.assertEqual((tool.get("args") or {}).get("plan_uuid"), "plan-abc")

    def test_test_plan_tab_scope_query(self) -> None:
        scope = {"dataset": "test_plans", "on_alm_page": True, "supports_db_query": True}
        plan = infer_tool_plan_from_prompt("进行中的有多少", scope)
        self.assertIsNotNone(plan)
        self.assertEqual((plan.get("tools") or [{}])[0].get("name"), "query_test_plans")


if __name__ == "__main__":
    unittest.main()
