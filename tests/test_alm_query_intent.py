"""P0：工作项 NL 查询意图解析单元测试。"""

from __future__ import annotations

import unittest

from components.ai.alm_query_intent import (
    assignee_field_label,
    detect_select_fields,
    extract_assignee_name,
    extract_deadline_mode,
    extract_implicit_keyword,
    extract_defect_level_values,
    extract_priority_values,
    extract_project_names,
    extract_search_fields,
    extract_search_keyword,
    extract_case_identifier,
    extract_actual_result_mode,
    mentions_actual_result,
    extract_case_result_values,
    extract_test_plan_name,
    mentions_test_plan,
    mentions_test_step,
    extract_self_assignee,
    extract_sprint_names,
    infer_dataset_from_prompt,
    infer_aggregate_dimension,
    infer_defect_person_role,
    infer_sample_table_columns,
    is_defect_focused_analysis,
    merge_snapshot_tool_args,
    mentions_defect,
    parse_snapshot_filters_from_prompt,
    resolve_query_dataset,
    wants_count_only,
    wants_dimension_rank_query,
)


class AlmQueryIntentTests(unittest.TestCase):
    def test_extract_project_names(self) -> None:
        names = extract_project_names("配电自动化项目进行中的工作项有哪些")
        self.assertTrue(names)
        self.assertTrue(any("配电" in name or "自动化" in name for name in names))

    def test_extract_sprint_names(self) -> None:
        names = extract_sprint_names("迭代 Sprint 12 里的任务")
        self.assertTrue(names)

    def test_extract_priority(self) -> None:
        values = extract_priority_values("查一下紧急的高优缺陷")
        self.assertTrue(any("紧急" in v or "高" in v for v in values))

    def test_extract_defect_level_severe(self) -> None:
        values = extract_defect_level_values("严重缺陷的有多少？占比多少？")
        self.assertIn("严重", values)

    def test_extract_deadline_overdue(self) -> None:
        self.assertEqual(extract_deadline_mode("有哪些逾期的工作项"), "overdue")

    def test_extract_search_fields_title(self) -> None:
        self.assertEqual(extract_search_fields("标题里包含登录的任务"), ["task_name"])

    def test_detect_select_fields_manhour_deadline(self) -> None:
        fields = detect_select_fields("进行中的任务，要带工时和截止时间")
        self.assertIn("manhour_summary", fields)
        self.assertIn("deadline", fields)

    def test_infer_sample_table_columns(self) -> None:
        columns = infer_sample_table_columns("列出工时和迭代", ["sprint"])
        headers = [header for header, _ in columns]
        self.assertIn("工时", headers)
        self.assertIn("迭代", headers)

    def test_merge_snapshot_tool_args(self) -> None:
        merged = merge_snapshot_tool_args(
            "项目配电平台进行中的工作项且已逾期",
            {"limit": 5},
        )
        self.assertEqual(merged.get("limit"), 5)
        self.assertEqual(merged.get("deadline_mode"), "overdue")
        self.assertTrue(merged.get("project_names"))

    def test_parse_snapshot_filters(self) -> None:
        parsed = parse_snapshot_filters_from_prompt("描述里含有 OOM 的缺陷")
        self.assertEqual(parsed.get("search_fields"), ["description_text"])
        self.assertEqual(parsed.get("dataset"), "defects")

    def test_implicit_keyword(self) -> None:
        self.assertEqual(extract_implicit_keyword("登录相关的问题"), "登录")

    def test_extract_assignee(self) -> None:
        self.assertEqual(extract_assignee_name("张三有多少进行中的任务"), "张三")

    def test_self_assignee(self) -> None:
        self.assertEqual(extract_self_assignee("我负责的工作项", "李明"), "李明")

    def test_wants_count_only(self) -> None:
        self.assertTrue(wants_count_only("进行中有多少"))
        self.assertFalse(wants_count_only("列出进行中的任务"))

    def test_infer_dataset(self) -> None:
        self.assertEqual(infer_dataset_from_prompt("查缺陷"), "defects")
        self.assertEqual(infer_dataset_from_prompt("查工作项"), "work_items")

    def test_deadline_due_soon(self) -> None:
        self.assertEqual(extract_deadline_mode("快到期的工作项"), "due_this_week")

    def test_merge_with_keyword(self) -> None:
        merged = merge_snapshot_tool_args("搜索包含登录的缺陷")
        self.assertTrue(merged.get("keyword"))
        self.assertEqual(merged.get("dataset"), "defects")

    def test_resolve_query_dataset_from_scope(self) -> None:
        scope = {"dataset": "defects", "on_alm_page": True}
        self.assertEqual(resolve_query_dataset("有多少进行中的", scope), "defects")
        self.assertEqual(resolve_query_dataset("有多少工作项", scope), "work_items")

    def test_defect_focused_analysis(self) -> None:
        self.assertTrue(is_defect_focused_analysis("分析一下缺陷质量风险"))
        self.assertFalse(is_defect_focused_analysis("分析一下整体数据"))

    def test_assignee_field_label(self) -> None:
        self.assertEqual(assignee_field_label("defects"), "创建人")
        self.assertEqual(assignee_field_label("defects", "assignee"), "负责人")

    def test_infer_defect_person_role(self) -> None:
        self.assertEqual(infer_defect_person_role("谁提交的bug最多"), "creator")
        self.assertEqual(infer_defect_person_role("谁负责的缺陷最多"), "assignee")
        self.assertEqual(infer_defect_person_role("缺陷按人分布"), "creator")

    def test_wants_dimension_rank(self) -> None:
        self.assertTrue(wants_dimension_rank_query("BUG什么类型的最多"))
        self.assertEqual(infer_aggregate_dimension("BUG什么类型的最多"), "defect_type")

    def test_dimension_rank_not_person_rank(self) -> None:
        from components.ai.alm_local_report import _wants_ranking_conclusion

        self.assertFalse(_wants_ranking_conclusion("BUG什么类型的最多"))

    def test_infer_test_plan_dataset(self) -> None:
        self.assertEqual(infer_dataset_from_prompt("有多少测试计划"), "test_plans")
        self.assertEqual(
            infer_dataset_from_prompt("XX计划里失败用例有哪些"),
            "test_plan_cases",
        )
        self.assertEqual(
            infer_dataset_from_prompt("用例 TC-1 的步骤实际结果"),
            "actual_results",
        )

    def test_extract_test_plan_filters(self) -> None:
        self.assertEqual(extract_test_plan_name("配电自动化测试计划里失败用例"), "配电自动化")
        self.assertIn("failed", extract_case_result_values("有哪些失败用例"))
        self.assertEqual(extract_case_identifier("用例 TC-88 的步骤"), "TC-88")
        self.assertEqual(extract_case_identifier("T67009的实际结果"), "T67009")

    def test_actual_result_intent(self) -> None:
        from components.ai.alm_query_intent import wants_actual_result_term_analysis

        self.assertTrue(mentions_actual_result("失败步骤的实际结果有哪些"))
        self.assertEqual(extract_actual_result_mode("哪些步骤实际结果未填"), "empty")
        self.assertEqual(extract_actual_result_mode("实际结果不是显示正确的"), "non_trivial")
        self.assertTrue(
            wants_actual_result_term_analysis("实际结果出现的词最多的是什么？")
        )


if __name__ == "__main__":
    unittest.main()
