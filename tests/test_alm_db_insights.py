"""缺陷洞察规则单元测试。"""

from __future__ import annotations

import unittest

from components.ai.alm_db_insights import build_defect_analysis_insights


class AlmDbInsightsTests(unittest.TestCase):
    def test_urgent_priority_insight_does_not_crash(self) -> None:
        data = {
            "overview": {"defect_total": 10, "defect_status": {}},
            "metrics": {
                "defect_in_progress": 3,
                "defect_in_progress_ratio": 0.3,
            },
            "priority_breakdown": {
                "defects": [
                    {"name": "普通", "count": 5},
                    {"name": "高", "count": 2},
                ],
            },
        }
        insights = build_defect_analysis_insights(data)
        self.assertTrue(any("高优/紧急" in item for item in insights))


if __name__ == "__main__":
    unittest.main()
