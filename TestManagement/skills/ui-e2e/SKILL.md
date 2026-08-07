---
name: ui-e2e
description: >-
  用对话 Agent 驱动内嵌浏览器做 UI 冒烟探索，或用 Playwright 跑正式 E2E 回归。
  关键词：浏览器控制、UI 冒烟、Playwright、自动化测试、browser_navigate、e2e_run、
  e2e_from_trace、截图、Cookie、iframe。
license: MIT
compatibility: >-
  需要宿主 Agent Tools：browser_*（内嵌 QWebEngine）、e2e_from_trace / e2e_run /
  e2e_status（可选 Playwright）。工具参数与规则以系统提示 AGENT_TOOLS_SYSTEM_EXTRA 为准。
metadata:
  version: 1.2.0
  author: test-case-workflow
  last_updated: 2026-08-01
---

# UI / E2E 浏览器自动化

## 何时激活

- 需要**可见**的登录态交互 / 点选冒烟 → `browser_*`（右侧内嵌浏览器）
- 只读抓网页（无 Cookie）→ `fetch_url` / `web_search`（不要与 browser 混用同一目标）
- 正式可重复回归 → 探索轨迹固化后 `e2e_run`

## 三步闭环

1. **探索**：`browser_navigate` → `browser_snapshot`（text / elements）→ 必要时 `browser_click` / `browser_type` / `browser_fill` / `browser_press_key` / `browser_select_option` / `browser_scroll` / `browser_hover` / `browser_navigate_history` / `browser_wait`；截图与 Cookie 见宿主工具说明。
2. **固化**：`e2e_from_trace`（传 `steps` 或省略让宿主从时间线收集）→ `output/e2e/generated_*.py`。
3. **回归**：`e2e_status`（可选）→ `e2e_run`（`path` 或 `script`）；产物在 `output/e2e/`。

冒烟示例：`TestManagement/examples/e2e_smoke_example.py`。探索结论可 `write_workbook` 落盘（列建议对齐 web-test-case：`标题` / `步骤` / `预期结果`）。

## 边界

Ask 模式禁止交互类 `browser_*` 写操作与 `e2e_run` / `e2e_from_trace`。参数细节勿在本 Skill 复述，一律以 `AGENT_TOOLS_SYSTEM_EXTRA` 为准。

## Plan 进度绑定

- 执行步骤完成后，先确保真实执行工具成功回传，再 `todo_write` 将该步标 `done`；宿主会拒绝无证据的 done。
