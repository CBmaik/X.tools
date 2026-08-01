"""Tests for test_mgmt attachment extract + multimodal assembly."""

from __future__ import annotations

from pathlib import Path

from components.test_mgmt.test_mgmt_attachment_extract import (
    ExtractResult,
    build_attachment_text_block,
    build_multimodal_user_content,
    extract_attachment,
    extract_attachments,
    history_text_for_user_turn,
    summarize_extract_notes,
)


def _write_docx(path: Path, paragraphs: list[str]) -> None:
    from docx import Document

    doc = Document()
    for line in paragraphs:
        doc.add_paragraph(line)
    doc.save(str(path))


def test_extract_docx_paragraphs(tmp_path: Path):
    path = tmp_path / "spec.docx"
    _write_docx(path, ["模块A：登录", "功能点：密码重置"])
    result = extract_attachment(str(path))
    assert result.ok
    assert result.kind == "word"
    assert "登录" in result.text
    assert "密码重置" in result.text
    assert result.image_data_url is None


def test_extract_docx_skips_strikethrough(tmp_path: Path):
    from docx import Document

    path = tmp_path / "strike.docx"
    doc = Document()
    doc.add_paragraph("默认创建家庭终端盒分组")
    p = doc.add_paragraph()
    run = p.add_run("用途分组默认包括照明、空调、冰箱")
    run.font.strike = True
    p2 = doc.add_paragraph()
    p2.add_run("位置分组默认包括卧室、客厅、厨房、卫生间").font.strike = True
    doc.add_paragraph("筛选：终端盒、用途、位置、全部")
    doc.save(str(path))

    result = extract_attachment(str(path))
    assert result.ok
    assert "家庭终端盒" in result.text
    assert "筛选" in result.text
    assert "照明" not in result.text
    assert "卧室" not in result.text


def test_extract_docx_truncation(tmp_path: Path):
    path = tmp_path / "long.docx"
    _write_docx(path, ["字" * 500])
    result = extract_attachment(str(path), max_chars_per_file=50)
    assert result.ok
    assert result.truncated
    assert "已截断" in result.text
    assert len(result.text) < 120


def test_extract_text_strips_md_strikethrough(tmp_path: Path):
    path = tmp_path / "note.md"
    path.write_text("保留A ~~废止B~~ 保留C", encoding="utf-8")
    result = extract_attachment(str(path))
    assert result.ok
    assert "保留A" in result.text
    assert "保留C" in result.text
    assert "废止B" not in result.text


def test_extract_missing_path_fails():
    result = extract_attachment(str(Path("C:/definitely/missing/file_xyz.docx")))
    assert not result.ok
    assert result.error


def test_extract_legacy_doc_fails(tmp_path: Path):
    path = tmp_path / "old.doc"
    path.write_bytes(b"not a real doc")
    result = extract_attachment(str(path))
    assert not result.ok
    assert "docx" in result.error.lower() or "另存" in result.error


def test_extract_text_file(tmp_path: Path):
    path = tmp_path / "note.txt"
    path.write_text("用例标题：冒烟", encoding="utf-8")
    result = extract_attachment(str(path))
    assert result.ok
    assert "冒烟" in result.text


def test_build_multimodal_user_content_structure():
    results = [
        ExtractResult(
            path="a.png",
            name="a.png",
            ok=True,
            kind="image",
            text="OCR 文案",
            image_data_url="data:image/jpeg;base64,AAAA",
            ocr_ok=True,
        )
    ]
    content = build_multimodal_user_content("请编写用例", results)
    assert isinstance(content, list)
    assert content[0]["type"] == "text"
    assert "请编写用例" in content[0]["text"]
    assert content[1]["type"] == "image_url"
    assert content[1]["image_url"]["url"].startswith("data:image/jpeg;base64,")


def test_build_multimodal_text_only_when_no_images():
    results = [
        ExtractResult(
            path="a.docx",
            name="a.docx",
            ok=True,
            kind="word",
            text="正文",
        )
    ]
    content = build_multimodal_user_content("你好", results)
    assert content == "你好"


def test_summarize_and_history_helpers():
    results = [
        ExtractResult(
            path="spec.docx",
            name="spec.docx",
            ok=True,
            kind="word",
            text="模块登录",
        ),
        ExtractResult(
            path="ui.png",
            name="ui.png",
            ok=True,
            kind="image",
            text="按钮",
            image_data_url="data:image/jpeg;base64,BBBB",
            ocr_ok=True,
        ),
        ExtractResult(
            path="bad.pdf",
            name="bad.pdf",
            ok=False,
            kind="pdf",
            error="损坏",
        ),
    ]
    notes = summarize_extract_notes(results)
    assert any("文档" in n for n in notes)
    assert any("图片" in n for n in notes)
    assert any("读取失败" in n for n in notes)

    block = build_attachment_text_block(results)
    assert "# 附件正文" in block
    assert "spec.docx" in block
    assert "OCR" in block

    hist = history_text_for_user_turn("写用例", results)
    assert "写用例" in hist
    assert "spec.docx" in hist
    assert "data:image" not in hist


def test_extract_attachments_budget(tmp_path: Path):
    p1 = tmp_path / "a.txt"
    p2 = tmp_path / "b.txt"
    p1.write_text("AAA" * 100, encoding="utf-8")
    p2.write_text("BBB" * 100, encoding="utf-8")
    results = extract_attachments(
        [str(p1), str(p2)],
        max_chars_per_file=50,
        max_total_chars=60,
    )
    assert results[0].ok
    assert results[0].truncated or len(results[0].text) <= 60
    # second may fail or truncate depending on remaining budget
    assert len(results) == 2


def test_extract_xlsx(tmp_path: Path):
    from openpyxl import Workbook

    path = tmp_path / "cases.xlsx"
    wb = Workbook()
    ws = wb.active
    ws.title = "Sheet1"
    ws.append(["用例编号", "标题"])
    ws.append(["TC-1", "登录成功"])
    wb.save(str(path))
    result = extract_attachment(str(path))
    assert result.ok
    assert "登录成功" in result.text
