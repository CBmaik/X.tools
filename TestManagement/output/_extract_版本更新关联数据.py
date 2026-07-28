# -*- coding: utf-8 -*-
"""提取《版本更新&关联数据.docx》结构化内容。"""
from docx import Document
import sys

PATH = "/Users/xitongruanjianceshi/Downloads/版本更新&关联数据.docx"
doc = Document(PATH)

print("==== 段落 ====")
for i, p in enumerate(doc.paragraphs):
    txt = p.text.strip()
    if not txt:
        continue
    style = p.style.name if p.style else ""
    # 检测删除线
    strike = False
    for r in p.runs:
        if r.font.strike:
            strike = True
            break
    mark = " [删除线]" if strike else ""
    print(f"[{i}] ({style}){mark} {txt}")

print("\n==== 表格 ====")
for ti, table in enumerate(doc.tables):
    print(f"\n--- 表格 {ti} ({len(table.rows)}行 x {len(table.columns)}列) ---")
    for ri, row in enumerate(table.rows):
        cells = [c.text.strip().replace("\n"," | ") for c in row.cells]
        # 删除线检测
        strike_cells = []
        for ci, c in enumerate(row.cells):
            for r in c.paragraphs:
                for rr in r.runs:
                    if rr.font.strike:
                        strike_cells.append(ci)
                        break
        mark = f" [删除线列:{strike_cells}]" if strike_cells else ""
        print(f"  R{ri}: {cells}{mark}")

print("\n==== 内嵌图片 ====")
rels = doc.part.rels
imgs = [r for r in rels.values() if "image" in r.reltype]
print(f"图片数量: {len(imgs)}")
for k, r in rels.items():
    if "image" in r.reltype:
        print(f"  {k} -> {r.target_ref}")
