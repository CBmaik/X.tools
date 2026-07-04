"""ALM 工作项详情 GraphQL（与 Web 端 Task 详情字段对齐）。"""

from __future__ import annotations

from typing import Any

ALM_TASK_DETAIL_URL = (
    "https://alm.chint.com/project/api/project/team/CRAtQDGm/items/graphql?t=Task"
)

# 与 ALM Web「Task」详情请求字段等价（合并 fragment，便于维护）。
ALM_TASK_DETAIL_QUERY = """
query Task($key: Key) {
  task(key: $key) {
    key
    uuid
    number
    name
    path
    description
    descriptionText
    createTime
    serverUpdateStamp
    deadline(unit: ONESDATE)
    subTaskCount
    subTaskDoneCount
    relatedCasesCount
    allRelatedCasesCount: stubRelatedCasesCount
    relatedTestcasePlanCasesCount
    allRelatedTestcasePlanCasesCount: stubRelatedTestcasePlanCasesCount
    relatedTestcasePlansCount
    allRelatedTestcasePlansCount: stubRelatedTestcasePlansCount
    relatedTasksCount
    allRelatedTasksCount: stubRelatedTasksCount
    relatedActivitiesCount
    attachmentCount
    assign {
      uuid
      name
      namePinyin
      avatar
    }
    owner {
      uuid
      name
      namePinyin
      avatar
    }
    watchers {
      uuid
      name
      namePinyin
      avatar
    }
    status {
      uuid
      name
      namePinyin
      category
      builtIn
      detailType
    }
    priority {
      bgColor
      color
      defaultSelected
      position
      uuid
      value
    }
    sprint {
      description
      name
      namePinyin
      uuid
      project {
        name
        uuid
      }
    }
    project {
      uuid
      name
      namePinyin
      isSample
      isArchive
    }
    issueType {
      key
      uuid
      name
      builtIn
      namePinyin
      detailType
    }
    subIssueType {
      key
      uuid
      name
      builtIn
      namePinyin
      detailType
    }
    _BKiEajbQ {
      bgColor
      color
      defaultSelected
      position
      uuid
      value
    }
    _KBs6jeW8 {
      bgColor
      color
      defaultSelected
      position
      uuid
      value
    }
    _P6a7Y1gj {
      bgColor
      color
      defaultSelected
      position
      uuid
      value
    }
    _LLQqmDX7
    _2zqeWAgS
    _3o75KFma
  }
}
""".strip()


def build_alm_task_detail_body(task_key: str) -> dict[str, Any]:
    key = str(task_key or "").strip()
    if not key:
        raise ValueError("task_key is required")
    return {"query": ALM_TASK_DETAIL_QUERY, "variables": {"key": key}}
