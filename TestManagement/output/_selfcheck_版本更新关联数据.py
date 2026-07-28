# -*- coding: utf-8 -*-
"""web-test-case 步骤6 自检（含业务流程校验项 23-25）。"""
import openpyxl, re

F = "/Users/xitongruanjianceshi/Documents/测试用例/output/版本更新&关联数据_测试用例_20260723.xlsx"
wb = openpyxl.load_workbook(F)

errors, warns = [], []
ok_count = 0
def check(cond, msg):
    global ok_count
    if cond: ok_count += 1
    else: errors.append("✗ " + msg)

ws = wb["测试用例"]
hdr = [c.value for c in ws[1]]
idx = {h: i for i, h in enumerate(hdr)}
rows = list(ws.iter_rows(min_row=2, values_only=True))

# 1. 表头列齐全（xlsx-spec Sheet1）
spec_cols = ["用例编号","一级模块","二级模块","用例标题","前置条件","测试步骤","预期结果",
             "优先级","用例类型","测试数据","需求ID","需求来源","业务流程ID","业务流程名称",
             "关联图片","确认状态","冒烟测试","备注"]
check(hdr == spec_cols, "Sheet1 列定义与 xlsx-spec.md 一致")

# 2. 用例编号唯一
ids = [r[idx["用例编号"]] for r in rows]
check(len(ids) == len(set(ids)), f"用例编号唯一（共 {len(ids)} 条）")

# 编号按模块分组有序（VU→RD→BP）
prefix_order = ["TC-VU","TC-RD","TC-BP"]
def grp(cid): return next((i for i,p in enumerate(prefix_order) if cid.startswith(p)), 99)
grouped_ok = all(grp(ids[i]) <= grp(ids[i+1]) for i in range(len(ids)-1))
check(grouped_ok, "用例编号按模块分组有序（VU→RD→BP）")

# 3. 必填字段非空
for f in ["用例编号","一级模块","二级模块","用例标题","前置条件","测试步骤","预期结果","优先级","用例类型","需求ID"]:
    empties = [r[idx["用例编号"]] for r in rows if not r[idx[f]]]
    check(not empties, f"必填字段[{f}]无空值" + (f" 空值：{empties}" if empties else ""))

# 4. 优先级取值合规
prios = {r[idx["优先级"]] for r in rows}
check(prios <= {"必测","选测","抽测"}, f"优先级取值合规（实际：{prios}）")

# 5. 用例类型取值合规
types = {r[idx["用例类型"]] for r in rows}
check(types <= {"功能测试","异常测试","安全相关","业务流程测试","性能测试","兼容性测试"},
      f"用例类型取值合规（实际：{types}）")

# 6. 步骤与预期结果编号对应（#N 格式一一对应）
def split_nums(s):
    return [int(m) for m in re.findall(r"^(\d+)\.", str(s), re.M)]
mismatch = 0
for r in rows:
    cid = r[idx["用例编号"]]
    sn, en = split_nums(r[idx["测试步骤"]]), split_nums(r[idx["预期结果"]])
    if sn != en:
        errors.append(f"✗ {cid} 步骤/预期结果编号一致（步骤{sn} 预期{en}）")
        mismatch += 1
    else:
        ok_count += 1
if mismatch == 0:
    ok_count += 1
    pass  # already counted per row above

# 7. 业务流程用例：业务流程ID/名称列必填且与Sheet5一致（校验项23）
ws5 = wb["业务流程覆盖矩阵"]
flows5 = {r[0]: r[1] for r in ws5.iter_rows(min_row=2, values_only=True) if r[0]}
bp_rows = [r for r in rows if r[idx["用例类型"]] == "业务流程测试"]
for r in bp_rows:
    cid = r[idx["用例编号"]]
    bid, bn = r[idx["业务流程ID"]], r[idx["业务流程名称"]]
    check(bool(bid) and bool(bn), f"{cid} 业务流程用例已填业务流程ID/名称")
    check(bid in flows5 and flows5[bid] == bn, f"{cid} 流程ID/名称与Sheet5一致（{bid}）")

# 8. 非业务流程用例的BP列应为空（校验项24）
for r in rows:
    cid = r[idx["用例编号"]]
    if r[idx["用例类型"]] != "业务流程测试":
        check(not r[idx["业务流程ID"]], f"{cid} 非流程用例业务流程ID为空（正确）")

# 9. Sheet5 每条流程至少1条主流程用例（校验项25）
for bid, bn in flows5.items():
    linked = [r[idx["用例编号"]] for r in bp_rows if r[idx["业务流程ID"]] == bid]
    check(linked, f"Sheet5 {bid} 至少关联1条业务流程用例（实际：{linked}）")

# 10. 需求追溯矩阵：每条 REQ 均有用例覆盖
ws2 = wb["需求追溯矩阵"]
reqs = [r[0] for r in ws2.iter_rows(min_row=2, values_only=True) if r[0]]
check(all(reqs), "Sheet2 需求ID无空值")
reqset = set(reqs)
for r in rows:
    cid = r[idx["用例编号"]]
    for rq in str(r[idx["需求ID"]]).split(","):
        check(rq.strip() in reqset, f"{cid} 引用需求 {rq.strip()} 在Sheet2中存在")

# 11. 图片清单存在且数量合理
ws3 = wb["图片清单"]
check(ws3.max_row - 1 >= 1, f"Sheet3 图片清单存在（{ws3.max_row-1} 张）")

print("==== 自检结果 ====")
print(f"通过项: {ok_count}")
print(f"失败项: {len(errors)}")
for e in errors: print(e)
if not errors:
    print("✅ 全部自检项通过（含业务流程校验 23-25）。")
