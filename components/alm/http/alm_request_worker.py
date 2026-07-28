from __future__ import annotations

import gzip
import http.client
import json
import re
import ssl
import zlib
from datetime import datetime
from typing import Any
from urllib.parse import urlsplit

from PyQt6.QtCore import QObject, QRunnable, pyqtSignal

from .alm_filter_store import (
    DEFAULT_CREATED_START,
    STATUS_CATEGORY_ORDER,
    STATUS_DONE,
    STATUS_IN_PROGRESS,
    STATUS_TO_DO,
)
from .alm_session_store import derive_authorization_from_cookie, normalize_cookie_header
ALM_POST_URL = "https://alm.chint.com/project/api/project/team/CRAtQDGm/items/graphql?t=group-task-data"
ALM_TEST_PLAN_POST_URL = (
    "https://alm.chint.com/project/api/project/team/CRAtQDGm/items/graphql?t=QUERY_TESTPLAN_LIST"
)
ALM_TEST_CASE_POST_URL = (
    "https://alm.chint.com/project/api/project/team/CRAtQDGm/items/graphql?t=library-testcase-list-paged"
)
ALM_USER_SEARCH_URL = "https://alm.chint.com/project/api/project/team/CRAtQDGm/users/search"
ALM_TEAM_UUID = "CRAtQDGm"
ALM_TASK_UPDATE_URL = (
    f"https://alm.chint.com/project/api/project/team/{ALM_TEAM_UUID}/tasks/update3"
)
ALM_STAMPS_URL = "https://alm.chint.com/project/api/project/team/CRAtQDGm/stamps/data?t=department,group,issue_type_config,task_link_type,project"
ALM_STAMPS_BODY = {
    "department": 1779325990716782,
    "group": 1779325990716782,
    "issue_type_config": 1778465063611134,
    "task_link_type": 1624438926049440,
    "project": 1779325702412586,
}
ALM_WORK_ITEM_ISSUE_TYPE_UUIDS = ("HRHZf2hJ", "Lr6qJkkf")
ALM_DEFECT_ISSUE_TYPE_UUIDS = ("2zxF8Qdh",)
ALM_DEFECT_SOFTWARE_TYPE_FIELD = "_8upwZicw"
ALM_DEFECT_SOFTWARE_PROBLEM_CATEGORY_FIELD = "_3rV6UkGg"
ALM_DEFECT_STAGE_FIELD = "_R7ngNKUk"
ALM_DEFECT_LEVEL_FIELD = "_EUBjqsvr"
ALM_DEFECT_QUALITY_FIELD = "_NAg97FqY"
ALM_DEFECT_PENDING_REGRESSION_TIME_FIELD = "_PKV2B3qQ"
ALM_DEFECT_REGRESSION_FAIL_STAY_COUNT_FIELD = "_P7UYyGAG"
ALM_DEFAULT_TEST_CASE_LIBRARY_UUIDS = ("3svirxtP",)
ALM_DEFAULT_OWNER_GROUP = "$*userGroup:BY8qzaBF"
ALM_TEST_PLAN_DEFAULT_ASSIGNS = ("$currentUser", ALM_DEFAULT_OWNER_GROUP)
ALM_TEST_PLAN_DATE_FIELD = "_X5cdKi4y"
ALM_TEST_PLAN_STATUS_UUID_BY_CATEGORY = {
    STATUS_TO_DO: "Y6MTSzRP",
    STATUS_IN_PROGRESS: "N3K5y1jk",
    STATUS_DONE: "3s81QT7u",
}

ALM_DEFECT_POST_QUERY = """{
    buckets (
      groupBy: $groupBy
      orderBy: $groupOrderBy
      pagination: $pagination
      filter: $groupFilter
    ) {
      key
      
      tasks (
        filterGroup: $filterGroup
        orderBy: $orderBy
        limit: 5000
        search: $search
        includeAncestors:{pathField:"path"}
      orderByPath: "path"
      ) {
        
    key
    name
    uuid
    serverUpdateStamp
    number
    path
    subTaskCount
    subTaskDoneCount
    position
    status {
      uuid
      name
      category
    }
    deadline(unit: ONESDATE)
    subTasks {
      uuid
    }
    issueType {
      uuid
      manhourStatisticMode
    }
    subIssueType {
      uuid
      manhourStatisticMode
    }
    project {
      uuid
    }
    parent {
      uuid
    }
    estimatedHours
    remainingManhour
    totalEstimatedHours
    totalRemainingHours

        
    sprint {
      key
      uuid
      name
    }
    project {
      key
      uuid
      name
    }
    priority {
      bgColor
      color
      uuid
      value
      position
    }
    assign {
      key
      uuid
      name
      avatar
    }
    owner {
      key
      uuid
      name
      avatar
    }
    createTime
    _8upwZicw {
      bgColor
      color
      uuid
      value
      position
    }
    _EUBjqsvr {
      bgColor
      color
      uuid
      value
      position
    }
    _NAg97FqY {
      bgColor
      color
      uuid
      value
      position
    }
    _3rV6UkGg {
      bgColor
      color
      uuid
      value
      position
    }
    _R7ngNKUk {
      bgColor
      color
      uuid
      value
      position
    }
    _PKV2B3qQ
    _P7UYyGAG
      importantField{
        bgColor
        color
        name
        value
        fieldUUID
      }
      issueTypeScope {
        uuid
        currentLayout {
          uuid
          hasViewManhourTab
        }
      }
    
      }
      pageInfo {
        count
        totalCount
        startPos
        startCursor
        endPos
        endCursor
        hasNextPage
        preciseCount
      }
    }
    __extensions
  }"""

ALM_WORK_ITEM_POST_QUERY = """{
    buckets (
      groupBy: $groupBy
      orderBy: $groupOrderBy
      pagination: $pagination
      filter: $groupFilter
    ) {
      key
      
      tasks (
        filterGroup: $filterGroup
        orderBy: $orderBy
        limit: 5000
        search: $search
      ) {
        
    key
    name
    uuid
    serverUpdateStamp
    number
    path
    subTaskCount
    subTaskDoneCount
    position
    status {
      uuid
      name
      category
    }
    deadline(unit: ONESDATE)
    subTasks {
      uuid
    }
    issueType {
      uuid
      manhourStatisticMode
    }
    subIssueType {
      uuid
      manhourStatisticMode
    }
    project {
      uuid
    }
    parent {
      uuid
    }
    estimatedHours
    remainingManhour
    totalEstimatedHours
    totalRemainingHours
    issueTypeScope {
      uuid
    }

        
        
    sprint {
      key
      uuid
      name
    }
  
      
        
    project {
      key
      uuid
      name
    }
  
      
        
    priority {
      bgColor
      color
      uuid
      value
      position
    }
  
      
        
    status {
      uuid
      name
    }
  
      
        
    assign {
      key
      uuid
      name
      avatar
    }
  
      
        
    owner {
      key
      uuid
      name
      avatar
    }
  
      
      importantField{
        bgColor
        color
        name
        value
        fieldUUID
      }
      
        createTime
      deadline(unit: ONESDATE)
        totalManhour
      
        _LLQqmDX7
        _3o75KFma
      
        serverUpdateStamp
      
        descriptionText
        description
      
      }
      pageInfo {
        count
        totalCount
        startPos
        startCursor
        endPos
        endCursor
        hasNextPage
        preciseCount
      }
    }
    __extensions
  }"""

ALM_POST_BODY = {
    "query": ALM_WORK_ITEM_POST_QUERY,
    "variables": {
        "groupBy": {"tasks": {}},
        "groupOrderBy": None,
        "orderBy": {"createTime": "DESC"},
        "filterGroup": [
            {
                "issueType_in": list(ALM_WORK_ITEM_ISSUE_TYPE_UUIDS),
                "statusCategory_in": ["to_do", "in_progress"],
                "assign_in": [ALM_DEFAULT_OWNER_GROUP],
                "createTime_range": {"gte": "2026-01-01"},
            }
        ],
        "pagination": {"limit": 50},
    },
}

ALM_DEFECT_POST_BODY = {
    "query": ALM_DEFECT_POST_QUERY,
    "variables": {
        "groupBy": {"tasks": {}},
        "groupOrderBy": None,
        "orderBy": {"position": "ASC", "createTime": "DESC"},
        "filterGroup": [
            {
                "issueType_in": list(ALM_DEFECT_ISSUE_TYPE_UUIDS),
                "owner_in": [ALM_DEFAULT_OWNER_GROUP],
                "createTime_range": {"gte": "2025-01-01"},
            }
        ],
        "pagination": {"limit": 50, "preciseCount": False},
    },
}

ALM_TEST_PLAN_QUERY = """
    query QUERY_TESTPLAN_LIST {
      buckets (
        pagination: $pagination,
        groupBy: $groupBy,
        orderBy: $bucketOrderBy
      ) {
        pageInfo {
          count
          totalCount
          startPos
          startCursor
          endPos
          endCursor
          hasNextPage
        }
        testcasePlans(
          filterGroup: $filterGroup
          orderBy: $orderBy
          limit: 1000
          search: $search
        ){
          key,
          uuid,
          owner{
            uuid,
            name
          },
          planReports {
            uuid
            name
          },
          name,
          namePinyin,
          createTime,
          status{
            name
            uuid
            category
          },
          members {
            type,
            param
          },
          planStage {
            value
          },
          relatedProject{
            key,
            uuid,
            name,
            namePinyin,
          },
          relatedSprint{
            key,
            uuid,
            name,
            namePinyin,
          },
          relatedIssueType{
            key,
            uuid,
            name,
            namePinyin
          },
          todoCaseCount,
          passedCaseCount,
          blockedCaseCount,
          skippedCaseCount,
          failedCaseCount,
          assigns {
            uuid,
            name
          },
          checkPoints
          isSample
          _X5cdKi4y(unit: ONESDATE)
        }
      }
    }
  """

ALM_TEST_PLAN_POST_BODY = {
    "query": ALM_TEST_PLAN_QUERY,
    "variables": {
        "pagination": {"limit": 50, "preciseCount": True},
        "orderBy": {"statusCategory": "ASC", "namePinyin": "ASC"},
        "groupBy": {"testcasePlans": {}},
        "filterGroup": [
            {
                "assigns_in": list(ALM_TEST_PLAN_DEFAULT_ASSIGNS),
                "status_in": list(ALM_TEST_PLAN_STATUS_UUID_BY_CATEGORY.values()),
                f"{ALM_TEST_PLAN_DATE_FIELD}_range": {"gte": DEFAULT_CREATED_START},
            }
        ],
        "search": {"keyword": ""},
        "bucketOrderBy": {},
    },
}

_ALM_POST_BODY_JSON = json.dumps(ALM_POST_BODY, ensure_ascii=False, separators=(",", ":"))
_ALM_DEFECT_POST_BODY_JSON = json.dumps(ALM_DEFECT_POST_BODY, ensure_ascii=False, separators=(",", ":"))
_ALM_TEST_PLAN_POST_BODY_JSON = json.dumps(
    ALM_TEST_PLAN_POST_BODY,
    ensure_ascii=False,
    separators=(",", ":"),
)

ALM_TEST_CASE_QUERY = """
query PAGED_LIBRARY_TESTCASE_LIST(
  $libraryFilter: Filter,
  $testCaseFilter: Filter,
  $orderByFilter: Filter,
  $pagination: Pagination
) {
  buckets(groupBy: {testcaseCases: {}}, pagination: $pagination) {
    testcaseCases(filterGroup: $testCaseFilter, orderBy: $orderByFilter, limit: 10000) {
      uuid
      name
      key
      id
      assign {
        uuid
        name
      }
      priority {
        uuid
        value
        bgColor
        color
      }
      type {
        uuid
        value
      }
      createTime
      updateTime
      testcaseLibrary {
        uuid
        name
      }
    }
    key
    pageInfo {
      count
      preciseCount
      totalCount
      startPos
      startCursor
      endPos
      endCursor
      hasNextPage
      unstable
    }
  }
  testcaseLibraries(filter: $libraryFilter) {
    key
    name
    uuid
    testcaseCaseCount
    testcaseFieldConfig {
      key
      uuid
      name
    }
  }
}
"""

ALM_TEST_CASE_POST_BODY = {
    "query": ALM_TEST_CASE_QUERY,
    "variables": {
        "testCaseFilter": [
            {
                "testcaseLibrary_in": list(ALM_DEFAULT_TEST_CASE_LIBRARY_UUIDS),
                "createTime_range": {"gte": DEFAULT_CREATED_START},
            }
        ],
        "libraryFilter": {"uuid_in": list(ALM_DEFAULT_TEST_CASE_LIBRARY_UUIDS)},
        "moduleFilter": {"uuid_in": [None]},
        "orderByFilter": {"createTime": "DESC"},
        "pagination": {"limit": 50, "preciseCount": False},
    },
}

_ALM_TEST_CASE_POST_BODY_JSON = json.dumps(
    ALM_TEST_CASE_POST_BODY,
    ensure_ascii=False,
    separators=(",", ":"),
)

ALM_GRAPHQL_ITEMS_URL = (
    "https://alm.chint.com/project/api/project/team/CRAtQDGm/items/graphql"
)

ALM_TEST_PLAN_CASE_LIST_QUERY = """
query PAGED_TESTCASE_PLAN_CASE_LIST($testCaseFilter: Filter, $planFilter: Filter, $moduleFilter: Filter, $orderByFilter: Filter, $configFilter: Filter, $pagination: Pagination) {
  buckets(groupBy: {testcasePlanCases: {}}, pagination: $pagination) {
    key
    testcasePlanCases(filterGroup: $testCaseFilter, orderBy: $orderByFilter, limit: 10000) {
      inCaseUUID
      testcaseCase {
        uuid
        name
        namePinyin
        key
        condition
        createTime
        desc
        id
        path
        updateTime
        assign {
          uuid
          name
        }
        testcaseLibrary {
          uuid
          testcaseFieldConfig {
            uuid
            name
          }
        }
        testcaseModule {
          uuid
          path
        }
        priority {
          uuid
          value
          bgColor
          color
        }
        type {
          uuid
          value
        }
        relatedWikiPage
      }
      key
      note
      result
      executedTime
      executor {
        uuid
        name
      }
    }
    key
    pageInfo {
      count
      preciseCount
      totalCount
      startPos
      startCursor
      endPos
      endCursor
      hasNextPage
      unstable
    }
  }
  testcasePlans(filter: $planFilter) {
    key
    uuid
    owner {
      uuid
      name
    }
    name
    namePinyin
    createTime
    status {
      name
      uuid
      category
    }
    members {
      type
      param
    }
    planStage {
      value
    }
    relatedProject {
      key
      uuid
      name
      namePinyin
    }
    relatedSprint {
      key
      uuid
      name
      namePinyin
    }
    relatedIssueType {
      key
      uuid
      name
      namePinyin
      detailType
    }
    assigns {
      uuid
      name
    }
    todoCaseCount
    passedCaseCount
    blockedCaseCount
    skippedCaseCount
    failedCaseCount
    planReports {
      uuid
      name
    }
    checkPoints
  }
  fields(filter: {hidden_in: [false], pool_in: ["testcase"], context: {type_in: ["team"]}}, orderBy: {builtIn: DESC, createTime: ASC}) {
    aliases
    pool
    name
    uuid
    namePinyin
    fieldType
    key
    defaultValue
    createTime
    hidden
    required
    canUpdate
    builtIn
    allowEmpty
    options {
      uuid
      value
      color
      bgColor
    }
    testcaseFieldConfigs(filter: $configFilter, orderBy: {namePinyin: ASC}) {
      key
      uuid
      name
      namePinyin
    }
  }
}
"""


ALM_TEST_PLAN_CASE_DETAIL_QUERY = """
query QUERY_PLAN_TESTCASE_DETAIL($testCaseFilter:Filter,$libraryStepFilter:Filter,$planStepFilter:Filter,$lastCaseFilter:Filter){
    testcasePlanCases(filter:$testCaseFilter){
      inCaseUUID,
      testcaseCase{
        uuid, name, key, condition, createTime, desc, id, path,
        updateTime
        assign{
          uuid
          name
        },
        testcaseLibrary{
          uuid,
        },
        testcaseModule{
          uuid,
        },
        priority{
          uuid,
          value,
        },
        type{
          uuid,
          value,
        }
        pathModules{
          name
        }
        relatedWikiPage
        relatedTasks{
  uuid,
  name,
  namePinyin,
  number,
  status{
    name,
    namePinyin,
    category,
    uuid,
  },
  issueType{
    icon,
    name,
    namePinyin,
    uuid,
    detailType
  },
  subIssueType{
    icon,
    name,
    namePinyin,
    uuid
  }
  project{
    uuid,
    name,
  },
  sprint{
    uuid,
    name,
  },
  statusCategory
}
        _AHnjfs3S{uuid,value},_2q6f3Kfo
      }
      relatedTasks{
    uuid,
    name,
    namePinyin,
    number,
    status{
      name
      namePinyin
    },
    issueType{
      icon,
      name,
      uuid
    },
    subIssueType{
      icon,
      name,
      uuid
    }
    project{
      uuid,
      name,
    },
    sprint{
      uuid,
      name,
    },
    statusCategory
}
      key,
note,
result,
executedTime,
executor{
  uuid,
  name,
},
      testcasePlan{
  checkPoints
  owner{
    uuid,
    name
  },
  name, key, uuid,
  status {
    name
    uuid
    category
  }
  planStage {
    value
  }
  relatedProject{
    key,
    uuid,
    name,
  },
  relatedSprint{
    key,
    uuid,
    name
  },
  relatedIssueType{
    key,
    uuid,
    name,
    namePinyin
  },
}
      testcaseCaseSteps(
  filter:$libraryStepFilter,
  orderBy:{
    index:ASC
  }
){
  key,
  uuid,
  testcaseCase{
    uuid,
  },
  desc,
  result,
  index
}
    }
    testcasePlanCaseSteps(filter:$planStepFilter){
  key, stepResult, actualResult,
  testcasePlan{
    key,
    uuid,
  },
  testcaseCase{
    key,
    uuid,
  },
  testcaseCaseStep{
    key,
    uuid,
    desc,
    result
  }
}
    testcaseCases(filter:$lastCaseFilter){
  key,
  uuid,
  name,
}
  }
"""


ALM_TEST_PLAN_MODULE_TREE_QUERY = """{
  testcasePlans(filter: $planFilter) {
    testcaseModules {
      uuid
      name
      position
      testcaseLibrary {
        uuid
        name
      }
      parent {
        uuid
        name
      }
    }
  }
}"""


def build_alm_test_plan_module_tree_url(plan_uuid: str) -> str:
    token = str(plan_uuid or "").strip()
    return f"{ALM_GRAPHQL_ITEMS_URL}?t=testcase_module_tree_of_plan_{token}"


def build_alm_test_plan_module_tree_body(plan_uuid: str) -> dict[str, Any]:
    token = str(plan_uuid or "").strip()
    return {
        "query": ALM_TEST_PLAN_MODULE_TREE_QUERY,
        "variables": {"planFilter": {"uuid_equal": token}},
    }


def build_alm_test_plan_case_detail_url(case_uuid: str) -> str:
    token = str(case_uuid or "").strip()
    return f"{ALM_GRAPHQL_ITEMS_URL}?t=plancase-detail-{token}"


def build_alm_test_plan_case_detail_body(
    plan_uuid: str,
    case_uuid: str,
    *,
    last_case_uuid: str = "",
    nav_case_uuids: list[str] | None = None,
) -> dict[str, Any]:
    plan_token = str(plan_uuid or "").strip()
    case_token = str(case_uuid or "").strip()
    last_token = str(last_case_uuid or "").strip() or case_token
    nav_tokens = [
        str(value).strip()
        for value in (nav_case_uuids or [])
        if str(value).strip()
    ]
    if last_token and last_token not in nav_tokens:
        nav_tokens.append(last_token)
    if case_token and case_token not in nav_tokens:
        nav_tokens.insert(0, case_token)
    if not nav_tokens:
        nav_tokens = [case_token] if case_token else []
    return {
        "query": ALM_TEST_PLAN_CASE_DETAIL_QUERY,
        "variables": {
            "testCaseFilter": {
                "testcaseCase_in": [case_token],
                "testcasePlan_in": [plan_token],
            },
            "libraryStepFilter": {"testcaseCase_in": [case_token]},
            "planStepFilter": {
                "testcaseCase_in": [case_token],
                "testcasePlan_in": [plan_token],
            },
            "lastCaseFilter": {"uuid_in": nav_tokens or [case_token]},
        },
    }


def build_alm_test_plan_case_list_url(plan_uuid: str) -> str:
    token = str(plan_uuid or "").strip()
    return f"{ALM_GRAPHQL_ITEMS_URL}?t=plan-testcase-list-{token}-allLib-all"


def build_alm_test_plan_case_list_body(
    plan_uuid: str,
    *,
    page_after: str = "",
    module_filter_uuids: list[str] | None = None,
) -> dict[str, Any]:
    token = str(plan_uuid or "").strip()
    module_tokens = [str(value).strip() for value in (module_filter_uuids or []) if str(value).strip()]
    body = {
        "query": ALM_TEST_PLAN_CASE_LIST_QUERY,
        "variables": {
            "testCaseFilter": [{"testcasePlan_in": [token], "testcaseCase": {}}],
            "planFilter": {"uuid_in": [token]},
            "moduleFilter": {"uuid_in": module_tokens} if module_tokens else {"uuid_in": [None]},
            "orderByFilter": {"testcaseCase": {"id": "ASC"}},
            "configFilter": {},
            "pagination": {"limit": 50, "preciseCount": False},
        },
    }
    _apply_pagination_cursor(body, page_after=page_after, preserve_precise_count=False)
    return body


def _clone_alm_post_body(template_json: str) -> dict[str, Any]:
    return json.loads(template_json)


_GRAPHQL_SEARCH_ARG = "search: $search"
_TASKS_SEARCH_INSERT_AFTER = "        limit: 5000\n"
_TASKS_SEARCH_LINE = "        search: $search"
_TEST_PLAN_SEARCH_INSERT_AFTER = "          limit: 1000\n"
_TEST_PLAN_SEARCH_LINE = "          search: $search"
_TEST_CASE_LIMIT_WITHOUT_SEARCH = "limit: 10000) {"
_TEST_CASE_LIMIT_WITH_SEARCH = "limit: 10000, search: $search) {"
_TEST_CASE_SEARCH_DECL_WITH = "$orderByFilter: Filter,\n  $search: Filter,\n  $pagination: Pagination"
_TEST_CASE_SEARCH_DECL_WITHOUT = "$orderByFilter: Filter,\n  $pagination: Pagination"


def build_alm_search_variable(keyword: str) -> dict[str, str]:
    """非空关键词对应的 search 变量（工作项/缺陷/测试计划）。"""
    return {"keyword": str(keyword or "").strip(), "aliases": []}


def build_alm_test_case_search_variable(keyword: str) -> dict[str, str]:
    """测试用例库列表 search 变量（示例仅含 keyword）。"""
    return {"keyword": str(keyword or "").strip()}


def _strip_graphql_search_arg(query: str) -> str:
    return re.sub(r"\s*search: \$search\s*\n", "\n", str(query or ""))


def _insert_graphql_search_arg(query: str, *, insert_after: str, search_line: str) -> str:
    normalized = _strip_graphql_search_arg(query)
    anchor = str(insert_after or "")
    line = str(search_line or _GRAPHQL_SEARCH_ARG)
    if not anchor or line in normalized:
        return normalized
    if anchor not in normalized:
        return normalized
    return normalized.replace(anchor, f"{anchor}{line}\n", 1)


def _apply_tasks_search_variable(body: dict[str, Any], keyword: str) -> None:
    """工作项/缺陷：无关键词时不传 search（避免 null 导致 GraphQL 报错）。"""
    variables = body.get("variables")
    if not isinstance(variables, dict):
        return
    token = str(keyword or "").strip()
    query = str(body.get("query") or "")
    if token:
        body["query"] = _insert_graphql_search_arg(
            query,
            insert_after=_TASKS_SEARCH_INSERT_AFTER,
            search_line=_TASKS_SEARCH_LINE,
        )
        variables["search"] = build_alm_search_variable(token)
    else:
        body["query"] = _strip_graphql_search_arg(query)
        variables.pop("search", None)


def _apply_test_plan_search_variable(body: dict[str, Any], keyword: str) -> None:
    """测试计划：空 keyword 的 search 会触发 empty get search keyword，故无词时省略 search。"""
    variables = body.get("variables")
    if not isinstance(variables, dict):
        return
    token = str(keyword or "").strip()
    query = str(body.get("query") or "")
    if token:
        body["query"] = _insert_graphql_search_arg(
            query,
            insert_after=_TEST_PLAN_SEARCH_INSERT_AFTER,
            search_line=_TEST_PLAN_SEARCH_LINE,
        )
        variables["search"] = build_alm_search_variable(token)
    else:
        body["query"] = _strip_graphql_search_arg(query)
        variables.pop("search", None)


def _strip_test_case_search_arg(query: str) -> str:
    normalized = str(query or "").replace(_TEST_CASE_LIMIT_WITH_SEARCH, _TEST_CASE_LIMIT_WITHOUT_SEARCH)
    return normalized.replace(_TEST_CASE_SEARCH_DECL_WITH, _TEST_CASE_SEARCH_DECL_WITHOUT, 1)


def _ensure_test_case_search_arg(query: str) -> str:
    normalized = _strip_test_case_search_arg(query)
    if _TEST_CASE_LIMIT_WITH_SEARCH not in normalized:
        normalized = normalized.replace(
            _TEST_CASE_LIMIT_WITHOUT_SEARCH,
            _TEST_CASE_LIMIT_WITH_SEARCH,
            1,
        )
    return normalized.replace(
        _TEST_CASE_SEARCH_DECL_WITHOUT,
        _TEST_CASE_SEARCH_DECL_WITH,
        1,
    )


def _apply_test_case_search_variable(body: dict[str, Any], keyword: str) -> None:
    """测试用例：有关键词时在 testcaseCases 上附带 search，并设置 moduleFilter=all。"""
    variables = body.get("variables")
    if not isinstance(variables, dict):
        return
    token = str(keyword or "").strip()
    query = str(body.get("query") or "")
    if token:
        body["query"] = _ensure_test_case_search_arg(query)
        variables["search"] = build_alm_test_case_search_variable(token)
        variables["moduleFilter"] = {"uuid_in": ["all"]}
    else:
        body["query"] = _strip_test_case_search_arg(query)
        variables.pop("search", None)


def build_alm_task_request_body(
    assign_uuids: list[str] | None = None,
    status_categories: list[str] | None = None,
    *,
    create_time_start: str = "",
    create_time_end: str = "",
    page_after: str = "",
    issue_type_uuids: tuple[str, ...] | list[str] | None = None,
    search_keyword: str = "",
) -> dict[str, Any]:
    body = _clone_alm_post_body(_ALM_POST_BODY_JSON)
    _apply_task_request_filters(
        body,
        assign_uuids=assign_uuids,
        status_categories=status_categories,
        create_time_start=create_time_start,
        create_time_end=create_time_end,
        page_after=page_after,
        issue_type_uuids=issue_type_uuids,
        search_keyword=search_keyword,
    )
    return body


def build_alm_test_plan_request_body(
    assign_uuids: list[str] | None = None,
    status_categories: list[str] | None = None,
    *,
    create_time_start: str = "",
    create_time_end: str = "",
    page_after: str = "",
    search_keyword: str = "",
) -> dict[str, Any]:
    body = _clone_alm_post_body(_ALM_TEST_PLAN_POST_BODY_JSON)
    _apply_test_plan_request_filters(
        body,
        assign_uuids=assign_uuids,
        status_categories=status_categories,
        create_time_start=create_time_start,
        create_time_end=create_time_end,
        page_after=page_after,
        search_keyword=search_keyword,
    )
    return body


def _test_plan_status_uuids(status_categories: list[str] | None) -> list[str]:
    selected = {str(value).strip() for value in (status_categories or []) if str(value).strip()}
    uuids: list[str] = []
    seen: set[str] = set()
    for category in STATUS_CATEGORY_ORDER:
        if category not in selected:
            continue
        status_uuid = ALM_TEST_PLAN_STATUS_UUID_BY_CATEGORY.get(category)
        if status_uuid and status_uuid not in seen:
            seen.add(status_uuid)
            uuids.append(status_uuid)
    return uuids


def _apply_test_plan_request_filters(
    body: dict[str, Any],
    *,
    assign_uuids: list[str] | None = None,
    status_categories: list[str] | None = None,
    create_time_start: str = "",
    create_time_end: str = "",
    page_after: str = "",
    search_keyword: str = "",
) -> None:
    filter_group = body.get("variables", {}).get("filterGroup")
    if isinstance(filter_group, list) and filter_group and isinstance(filter_group[0], dict):
        filter_entry = filter_group[0]

        uuids = [str(value).strip() for value in (assign_uuids or []) if str(value).strip()]
        if uuids:
            filter_entry["assigns_in"] = uuids
        else:
            filter_entry["assigns_in"] = list(ALM_TEST_PLAN_DEFAULT_ASSIGNS)

        status_uuids = _test_plan_status_uuids(status_categories)
        if status_uuids:
            filter_entry["status_in"] = status_uuids
        else:
            filter_entry.pop("status_in", None)

        date_range_key = f"{ALM_TEST_PLAN_DATE_FIELD}_range"
        created_time_start = str(create_time_start or "").strip()
        created_time_end = str(create_time_end or "").strip()
        if created_time_start or created_time_end:
            date_range: dict[str, str] = {}
            if created_time_start:
                date_range["gte"] = created_time_start
            if created_time_end:
                date_range["lte"] = created_time_end
            filter_entry[date_range_key] = date_range
        else:
            filter_entry.pop(date_range_key, None)

    _apply_test_plan_search_variable(body, search_keyword)
    _apply_pagination_cursor(body, page_after=page_after, preserve_precise_count=True)


def build_alm_test_case_request_body(
    assign_uuids: list[str] | None = None,
    status_categories: list[str] | None = None,
    *,
    create_time_start: str = "",
    create_time_end: str = "",
    page_after: str = "",
    library_uuids: list[str] | None = None,
    search_keyword: str = "",
) -> dict[str, Any]:
    del status_categories
    body = _clone_alm_post_body(_ALM_TEST_CASE_POST_BODY_JSON)
    _apply_test_case_request_filters(
        body,
        assign_uuids=assign_uuids,
        create_time_start=create_time_start,
        create_time_end=create_time_end,
        page_after=page_after,
        library_uuids=library_uuids,
        search_keyword=search_keyword,
    )
    return body


def _apply_test_case_request_filters(
    body: dict[str, Any],
    *,
    assign_uuids: list[str] | None = None,
    create_time_start: str = "",
    create_time_end: str = "",
    page_after: str = "",
    library_uuids: list[str] | None = None,
    search_keyword: str = "",
) -> None:
    variables = body.get("variables")
    if not isinstance(variables, dict):
        return

    libraries = [
        str(value).strip()
        for value in (library_uuids or ALM_DEFAULT_TEST_CASE_LIBRARY_UUIDS)
        if str(value).strip()
    ]
    if not libraries:
        libraries = list(ALM_DEFAULT_TEST_CASE_LIBRARY_UUIDS)

    filter_entry: dict[str, Any] = {"testcaseLibrary_in": libraries}

    uuids = [str(value).strip() for value in (assign_uuids or []) if str(value).strip()]
    if uuids:
        filter_entry["assign_in"] = uuids

    created_time_start = str(create_time_start or "").strip()
    created_time_end = str(create_time_end or "").strip()
    if created_time_start or created_time_end:
        create_time_range: dict[str, str] = {}
        if created_time_start:
            create_time_range["gte"] = created_time_start
        if created_time_end:
            create_time_range["lte"] = created_time_end
        filter_entry["createTime_range"] = create_time_range

    variables["testCaseFilter"] = [filter_entry]
    variables["libraryFilter"] = {"uuid_in": libraries}
    if not str(search_keyword or "").strip():
        variables["moduleFilter"] = {"uuid_in": [None]}
    variables.setdefault("orderByFilter", {"createTime": "DESC"})

    _apply_test_case_search_variable(body, search_keyword)
    _apply_pagination_cursor(body, page_after=page_after, preserve_precise_count=False)


def build_alm_defect_request_body(
    owner_uuids: list[str] | None = None,
    status_categories: list[str] | None = None,
    *,
    create_time_start: str = "",
    create_time_end: str = "",
    page_after: str = "",
    search_keyword: str = "",
) -> dict[str, Any]:
    body = _clone_alm_post_body(_ALM_DEFECT_POST_BODY_JSON)
    _apply_defect_request_filters(
        body,
        owner_uuids=owner_uuids,
        status_categories=status_categories,
        create_time_start=create_time_start,
        create_time_end=create_time_end,
        page_after=page_after,
        search_keyword=search_keyword,
    )
    return body


def _apply_task_request_filters(
    body: dict[str, Any],
    *,
    assign_uuids: list[str] | None = None,
    status_categories: list[str] | None = None,
    create_time_start: str = "",
    create_time_end: str = "",
    page_after: str = "",
    issue_type_uuids: tuple[str, ...] | list[str] | None = None,
    search_keyword: str = "",
) -> None:
    filter_group = body.get("variables", {}).get("filterGroup")
    if isinstance(filter_group, list) and filter_group and isinstance(filter_group[0], dict):
        filter_entry = filter_group[0]
        selected_issue_types = [
            str(value).strip()
            for value in (issue_type_uuids or ALM_WORK_ITEM_ISSUE_TYPE_UUIDS)
            if str(value).strip()
        ]
        if selected_issue_types:
            filter_entry["issueType_in"] = selected_issue_types

        uuids = [str(value).strip() for value in (assign_uuids or []) if str(value).strip()]
        if uuids:
            filter_entry["assign_in"] = uuids
        else:
            filter_entry.pop("assign_in", None)

        selected = {str(value).strip() for value in (status_categories or []) if str(value).strip()}
        categories = [category for category in STATUS_CATEGORY_ORDER if category in selected]
        if categories:
            filter_entry["statusCategory_in"] = categories
        else:
            filter_entry.pop("statusCategory_in", None)

        created_time_start = str(create_time_start or "").strip()
        created_time_end = str(create_time_end or "").strip()
        if created_time_start or created_time_end:
            create_time_range: dict[str, str] = {}
            if created_time_start:
                create_time_range["gte"] = created_time_start
            if created_time_end:
                create_time_range["lte"] = created_time_end
            filter_entry["createTime_range"] = create_time_range
        else:
            filter_entry.pop("createTime_range", None)

    _apply_tasks_search_variable(body, search_keyword)
    _apply_pagination_cursor(body, page_after=page_after, preserve_precise_count=False)


def _apply_defect_request_filters(
    body: dict[str, Any],
    *,
    owner_uuids: list[str] | None = None,
    status_categories: list[str] | None = None,
    create_time_start: str = "",
    create_time_end: str = "",
    page_after: str = "",
    search_keyword: str = "",
) -> None:
    filter_group = body.get("variables", {}).get("filterGroup")
    if isinstance(filter_group, list) and filter_group and isinstance(filter_group[0], dict):
        filter_entry = filter_group[0]
        filter_entry["issueType_in"] = list(ALM_DEFECT_ISSUE_TYPE_UUIDS)
        filter_entry.pop("assign_in", None)

        uuids = [str(value).strip() for value in (owner_uuids or []) if str(value).strip()]
        if uuids:
            filter_entry["owner_in"] = uuids
        else:
            filter_entry.pop("owner_in", None)

        selected = {str(value).strip() for value in (status_categories or []) if str(value).strip()}
        categories = [category for category in STATUS_CATEGORY_ORDER if category in selected]
        if categories:
            filter_entry["statusCategory_in"] = categories
        else:
            filter_entry.pop("statusCategory_in", None)

        created_time_start = str(create_time_start or "").strip()
        created_time_end = str(create_time_end or "").strip()
        if created_time_start or created_time_end:
            create_time_range: dict[str, str] = {}
            if created_time_start:
                create_time_range["gte"] = created_time_start
            if created_time_end:
                create_time_range["lte"] = created_time_end
            filter_entry["createTime_range"] = create_time_range
        else:
            filter_entry.pop("createTime_range", None)

    _apply_tasks_search_variable(body, search_keyword)
    _apply_pagination_cursor(body, page_after=page_after, preserve_precise_count=True)


def _apply_pagination_cursor(
    body: dict[str, Any],
    *,
    page_after: str = "",
    preserve_precise_count: bool,
) -> None:
    pagination = body.get("variables", {}).get("pagination")
    if not isinstance(pagination, dict):
        return
    if not preserve_precise_count:
        pagination.pop("preciseCount", None)
    after = str(page_after or "").strip()
    if after:
        pagination["after"] = after
    else:
        pagination.pop("after", None)


def build_alm_user_search_body(keyword: str) -> dict[str, Any]:
    return {
        "keyword": keyword,
        "status": [1],
        "team_member_status": [1, 4],
        "types": [1, 10],
    }


def build_alm_task_update_assign_body(task_uuid: str, assign_key: str) -> dict[str, Any]:
    token = str(task_uuid or "").strip()
    assign = str(assign_key or "").strip()
    if not token or not assign:
        return {"tasks": []}
    return {"tasks": [{"uuid": token, "assign": assign}]}


def normalize_authorization_header(value: str | None) -> str | None:
    if value is None:
        return None

    normalized = value.strip()
    if not normalized:
        return None

    if normalized.lower().startswith("authorization:"):
        normalized = normalized.split(":", 1)[1].strip()

    if normalized.startswith("Bearer "):
        return normalized

    if normalized.startswith("Bearer"):
        token = normalized[len("Bearer"):].strip()
        return f"Bearer {token}" if token else "Bearer"

    if " " not in normalized and "\t" not in normalized:
        return f"Bearer {normalized}"

    return normalized


class AlmRequestSignals(QObject):
    finished = pyqtSignal(dict)
    error = pyqtSignal(str)


class AlmRequestTask(QRunnable):
    def __init__(
        self,
        url: str = ALM_POST_URL,
        payload: dict[str, Any] | None = None,
        authorization: str | None = None,
        cookie: str | None = None,
    ):
        super().__init__()
        self.url = url
        self.payload = payload if payload is not None else ALM_POST_BODY
        self.authorization = authorization
        self.cookie = cookie
        self.credential_type = "cookie" if cookie else "authorization"
        self.signals = AlmRequestSignals()

    def run(self) -> None:
        from components.alm.http.alm_http_inflight import alm_http_request_scope

        with alm_http_request_scope("alm-request"):
            self._run_http_request()

    def _run_http_request(self) -> None:
        conn = None
        try:
            request_time = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
            parsed = urlsplit(self.url)
            if parsed.scheme != "https" or not parsed.hostname:
                raise ValueError(f"Unsupported URL: {self.url}")

            conn = http.client.HTTPSConnection(
                parsed.hostname,
                parsed.port or 443,
                timeout=30,
                context=ssl.create_default_context(),
            )

            body_bytes = json.dumps(self.payload, ensure_ascii=False).encode("utf-8")
            headers = {
                "Content-Type": "application/json;charset=UTF-8",
            }
            cookie_header = normalize_cookie_header(self.cookie)
            if cookie_header:
                headers["Cookie"] = cookie_header
            auth_header = normalize_authorization_header(self.authorization)
            if not auth_header and cookie_header:
                auth_header = normalize_authorization_header(derive_authorization_from_cookie(cookie_header))
            if auth_header:
                headers["Authorization"] = auth_header

            path = parsed.path or "/"
            if parsed.query:
                path = f"{path}?{parsed.query}"

            conn.request("POST", path, body=body_bytes, headers=headers)
            response = conn.getresponse()
            response_body = response.read()
            self.signals.finished.emit(self._build_result(response, response_body, request_time))
        except Exception as exc:
            self.signals.error.emit(str(exc))
        finally:
            if conn is not None:
                conn.close()

    def _build_result(
        self,
        response: http.client.HTTPResponse,
        response_body: bytes,
        request_time: str,
    ) -> dict[str, str]:
        response_preview = self._format_response_preview(response, response_body)
        return {
            "method": "POST",
            "url": self.url,
            "request_body": json.dumps(self.payload, ensure_ascii=False, indent=2),
            "status": str(response.status),
            "request_time": request_time,
            "response_preview": response_preview,
            "credential_type": self.credential_type,
        }

    def _format_response_preview(self, response: http.client.HTTPResponse, response_body: bytes) -> str:
        raw = self._decode_response_body(response, response_body)
        try:
            data = json.loads(raw)
            return json.dumps(data, ensure_ascii=False, indent=2)
        except Exception:
            text = raw.strip()
            return text if text else "(empty response)"

    def _decode_response_body(self, response: http.client.HTTPResponse, response_body: bytes) -> str:
        encoding = (response.getheader("Content-Encoding") or "").lower().strip()
        data = response_body
        try:
            if encoding == "gzip":
                data = gzip.decompress(response_body)
            elif encoding == "deflate":
                data = zlib.decompress(response_body)
            elif encoding == "br":
                try:
                    import brotli  # type: ignore

                    data = brotli.decompress(response_body)
                except Exception:
                    data = response_body
            elif encoding == "zstd":
                try:
                    import zstandard  # type: ignore

                    data = zstandard.ZstdDecompressor().decompress(response_body)
                except Exception:
                    data = response_body
        except Exception:
            data = response_body

        charset = "utf-8"
        content_type = response.getheader("Content-Type") or ""
        if "charset=" in content_type:
            charset = content_type.split("charset=", 1)[1].split(";", 1)[0].strip() or "utf-8"

        try:
            return data.decode(charset, errors="replace")
        except Exception:
            return data.decode("utf-8", errors="replace")
