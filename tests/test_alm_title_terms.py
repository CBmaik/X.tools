"""标题词频分析单元测试。"""

from __future__ import annotations

import unittest

from components.ai.alm_query_intent import extract_implicit_keyword, wants_title_term_analysis
from components.ai.alm_title_terms import aggregate_title_term_counts, tokenize_snapshot_title
from components.ai.alm_tool_registry import resolve_tool_plan


class AlmTitleTermsTests(unittest.TestCase):
    def test_wants_title_term_analysis(self) -> None:
        self.assertTrue(wants_title_term_analysis("缺陷的标题出现最多的词语是什么？"))
        self.assertFalse(wants_title_term_analysis("进行中的缺陷有多少"))

    def test_implicit_keyword_skips_title_term_query(self) -> None:
        self.assertIsNone(extract_implicit_keyword("缺陷的标题出现最多的词语是什么？"))

    def test_title_term_plan(self) -> None:
        plan = resolve_tool_plan("缺陷的标题出现最多的词语是什么？", {"dataset": "defects"})
        self.assertEqual((plan.get("tools") or [{}])[0].get("name"), "aggregate_by_title_terms")

    def test_tokenize_chinese_title(self) -> None:
        tokens = tokenize_snapshot_title("\u767b\u5f55\u5931\u8d25\u5bfc\u81f4\u9875\u9762\u65e0\u6cd5\u6253\u5f00")
        self.assertIn("\u767b\u5f55", tokens)

    def test_aggregate_counts(self) -> None:
        items, analyzed = aggregate_title_term_counts(
            [
                "\u767b\u5f55\u5931\u8d25",
                "\u767b\u5f55\u8d85\u65f6",
                "\u9875\u9762\u65e0\u6cd5\u6253\u5f00",
            ],
            top_n=5,
        )
        self.assertEqual(analyzed, 3)
        self.assertEqual(len(items), 3)


if __name__ == "__main__":
    unittest.main()
