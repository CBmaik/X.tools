"""小泰情境洞察：打招呼与巡检智能过滤。"""

from __future__ import annotations

import unittest

from components.ai.xiaotai_insight_engine import (
    AlertLevel,
    ChangeKind,
    SituationChange,
    XiaotaiSituation,
    _compose_priority_insights,
    compare_situations,
    generate_change_report,
    generate_smart_greeting,
    should_speak_periodic_patrol,
    situation_worth_speaking,
)


def _calm_situation(**overrides) -> XiaotaiSituation:
    base = dict(
        captured_at="2026-05-28T10:00:00",
        time_slot="上午好",
        weekday_label="周三",
        weekday=2,
        hour=10,
        db_ok=True,
        work_total=100,
        defect_total=50,
        work_in_progress=5,
        defect_in_progress=3,
        sync_brief="",
        sync_fresh=True,
        sync_age_hours=2.0,
        alm_online="在线",
        alm_connected=True,
        list_brief="",
        scope_tab="工作项",
        focused_member="",
        assignee_count=0,
        on_alm_page=True,
        has_api_key=True,
        top_busy_member="",
        top_busy_total=0,
        priority_insights=[],
        suggested_prompts=[],
        alert_level=AlertLevel.NONE,
    )
    base.update(overrides)
    return XiaotaiSituation(**base)


class XiaotaiInsightEngineTests(unittest.TestCase):
    def test_compose_skips_routine_inventory_noise(self) -> None:
        insights, prompts, alert = _compose_priority_insights(
            db_ok=True,
            work_total=100,
            defect_total=50,
            work_in_progress=5,
            defect_in_progress=3,
            sync_fresh=True,
            sync_age_hours=2.0,
            alm_connected=True,
            alm_online="在线",
            focused_member="",
            assignee_count=2,
            scope_tab="缺陷",
            on_alm_page=True,
            top_busy_member="",
            top_busy_total=0,
            has_api_key=True,
            weekday=2,
            hour=10,
        )
        self.assertEqual(alert, AlertLevel.NONE)
        self.assertEqual(insights, [])
        self.assertEqual(prompts, [])

    def test_compose_keeps_stale_data_alert(self) -> None:
        insights, _, alert = _compose_priority_insights(
            db_ok=True,
            work_total=10,
            defect_total=10,
            work_in_progress=0,
            defect_in_progress=0,
            sync_fresh=False,
            sync_age_hours=30.0,
            alm_connected=True,
            alm_online="在线",
            focused_member="",
            assignee_count=0,
            scope_tab="",
            on_alm_page=False,
            top_busy_member="",
            top_busy_total=0,
            has_api_key=False,
            weekday=2,
            hour=10,
        )
        self.assertEqual(alert, AlertLevel.NOTICE)
        self.assertTrue(any("24 小时" in item for item in insights))

    def test_calm_greeting_is_minimal(self) -> None:
        message = generate_smart_greeting(_calm_situation())
        self.assertIn("我是小泰", message)
        self.assertNotIn("工作项", message)
        self.assertNotIn("缺陷", message)

    def test_situation_not_worth_speaking_when_calm(self) -> None:
        self.assertFalse(situation_worth_speaking(_calm_situation()))

    def test_situation_worth_speaking_on_alert(self) -> None:
        situation = _calm_situation(
            alert_level=AlertLevel.ALERT,
            priority_insights=["本地库还没有数据"],
        )
        self.assertTrue(situation_worth_speaking(situation))

    def test_change_report_skips_minor(self) -> None:
        report = generate_change_report(
            _calm_situation(),
            SituationChange(kind=ChangeKind.MINOR, headlines=["切换页签"]),
        )
        self.assertEqual(report, "")

    def test_compare_ignores_sync_only_change(self) -> None:
        current = _calm_situation(sync_brief="工作项 2026-05-28 10:00 · 缺陷 2026-05-28 10:00")
        change = compare_situations(
            {
                "db_ok": True,
                "work_total": 100,
                "defect_total": 50,
                "work_in_progress": 5,
                "defect_in_progress": 3,
                "sync_brief": "工作项 2026-05-28 09:00 · 缺陷 2026-05-28 09:00",
                "alm_online": "在线",
                "scope_tab": "工作项",
                "focused_member": "",
                "assignee_count": 0,
                "list_brief": "",
            },
            current,
        )
        self.assertEqual(change.kind, ChangeKind.NONE)

    def test_patrol_silent_when_stable(self) -> None:
        should, message = should_speak_periodic_patrol(
            _calm_situation(),
            stable_cycles=2,
            last_spoken_at=None,
        )
        self.assertFalse(should)
        self.assertIsNone(message)

    def test_patrol_speaks_on_stale_data(self) -> None:
        should, message = should_speak_periodic_patrol(
            _calm_situation(sync_fresh=False, sync_age_hours=50.0),
            stable_cycles=4,
            last_spoken_at="2026-05-27T08:00:00",
        )
        self.assertTrue(should)
        self.assertIsNotNone(message)
        self.assertIn("小泰提醒", message or "")


if __name__ == "__main__":
    unittest.main()
