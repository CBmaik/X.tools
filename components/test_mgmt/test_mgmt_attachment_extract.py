"""测试管理附件提取：文档正文 + 图片 OCR/多模态载荷。"""

from __future__ import annotations

import base64
import io
import re
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from components.test_mgmt.test_mgmt_file_cards import kind_for_ext

MAX_FILE_BYTES = 20 * 1024 * 1024
DEFAULT_MAX_CHARS_PER_FILE = 20_000
DEFAULT_MAX_TOTAL_CHARS = 60_000
DEFAULT_MAX_IMAGES = 4
VISION_MAX_SIDE = 1280
VISION_JPEG_QUALITY = 85

_OCR_ENGINE = None
_OCR_FAILED = False


@dataclass
class ExtractResult:
    path: str
    name: str
    ok: bool
    kind: str
    text: str = ""
    error: str = ""
    truncated: bool = False
    image_data_url: str | None = None
    ocr_ok: bool = False


def truncate_text(text: str, max_chars: int) -> tuple[str, bool]:
    """截断文本到 max_chars；返回 (text, truncated)。"""
    body = str(text or "")
    limit = max(0, int(max_chars))
    if limit <= 0:
        return "", bool(body)
    if len(body) <= limit:
        return body, False
    return body[:limit].rstrip() + "\n…（已截断）", True


def _kind_for_ext(ext: str) -> str:
    return kind_for_ext(ext, for_extract=True)


def _truncate(text: str, max_chars: int) -> tuple[str, bool]:
    return truncate_text(text, max_chars)


def _validate_path(path: str) -> tuple[Path | None, str]:
    raw = str(path or "").strip()
    if not raw:
        return None, "路径为空"
    try:
        p = Path(raw).expanduser().resolve()
    except OSError as exc:
        return None, f"路径无效: {exc}"
    if not p.is_file():
        return None, "文件不存在或不是普通文件"
    try:
        size = p.stat().st_size
    except OSError as exc:
        return None, f"无法读取文件信息: {exc}"
    if size <= 0:
        return None, "文件为空"
    if size > MAX_FILE_BYTES:
        return None, f"文件过大（>{MAX_FILE_BYTES // (1024 * 1024)}MB）"
    try:
        with p.open("rb") as fh:
            fh.read(1)
    except OSError as exc:
        return None, f"无读取权限: {exc}"
    return p, ""


def _run_has_strike(run) -> bool:
    """判断 Word run 是否带删除线（含 XML strike/dstrike）。"""
    try:
        if run.font.strike is True:
            return True
    except Exception:
        pass
    try:
        from docx.oxml.ns import qn

        r_pr = run._element.rPr
        if r_pr is None:
            return False
        for tag in ("w:strike", "w:dstrike"):
            node = r_pr.find(qn(tag))
            if node is None:
                continue
            val = node.get(qn("w:val"))
            if val in ("0", "false", "off"):
                continue
            return True
    except Exception:
        pass
    return False


def _paragraph_text_skip_strike(para) -> str:
    """段落可见文本：跳过删除线 run，不进入识别上下文。"""
    chunks: list[str] = []
    for run in para.runs:
        if _run_has_strike(run):
            continue
        text = run.text or ""
        if text:
            chunks.append(text)
    return "".join(chunks).strip()


def _cell_text_skip_strike(cell) -> str:
    parts: list[str] = []
    for para in cell.paragraphs:
        t = _paragraph_text_skip_strike(para)
        if t:
            parts.append(t)
    return "\n".join(parts).strip()


def _strip_md_strikethrough(text: str) -> str:
    """剔除 Markdown ~~删除线~~（飞书导出等）。"""
    return re.sub(r"~~.+?~~", "", text, flags=re.DOTALL)


def _extract_docx(path: Path) -> str:
    from docx import Document

    doc = Document(str(path))
    parts: list[str] = []
    for para in doc.paragraphs:
        t = _paragraph_text_skip_strike(para)
        if t:
            parts.append(t)
    for table in doc.tables:
        for row in table.rows:
            cells = [_cell_text_skip_strike(c) for c in row.cells]
            line = " | ".join(c for c in cells if c)
            if line:
                parts.append(line)
    return _strip_md_strikethrough("\n".join(parts)).strip()


def _extract_pdf(path: Path) -> str:
    from pypdf import PdfReader

    reader = PdfReader(str(path))
    parts: list[str] = []
    for page in reader.pages:
        t = (page.extract_text() or "").strip()
        if t:
            parts.append(t)
    return "\n\n".join(parts).strip()


def _extract_excel(path: Path) -> str:
    from openpyxl import load_workbook

    if path.suffix.lower() == ".xls":
        raise ValueError("暂不支持 .xls，请另存为 .xlsx")
    max_rows = 200
    max_cols = 40
    wb = load_workbook(str(path), read_only=True, data_only=True)
    parts: list[str] = []
    try:
        for sheet in wb.worksheets:
            parts.append(f"[Sheet] {sheet.title}")
            row_count = 0
            for row in sheet.iter_rows(values_only=True):
                cells = [
                    str(c).strip()
                    for c in (row[:max_cols] if row else ())
                    if c is not None and str(c).strip()
                ]
                if cells:
                    parts.append("\t".join(cells))
                    row_count += 1
                    if row_count >= max_rows:
                        parts.append(f"…已截断（最多 {max_rows} 行）")
                        break
    finally:
        wb.close()
    return "\n".join(parts).strip()


def _extract_text_file(path: Path) -> str:
    data = path.read_bytes()
    for enc in ("utf-8", "utf-8-sig", "gbk", "gb18030"):
        try:
            return _strip_md_strikethrough(data.decode(enc)).strip()
        except UnicodeDecodeError:
            continue
    return _strip_md_strikethrough(data.decode("utf-8", errors="replace")).strip()


def _get_ocr_engine():
    global _OCR_ENGINE, _OCR_FAILED
    if _OCR_FAILED:
        return None
    if _OCR_ENGINE is not None:
        return _OCR_ENGINE
    try:
        from rapidocr_onnxruntime import RapidOCR

        _OCR_ENGINE = RapidOCR()
        return _OCR_ENGINE
    except Exception:
        _OCR_FAILED = True
        return None


def _ocr_image(path: Path) -> tuple[str, str]:
    """返回 (ocr_text, error)。"""
    engine = _get_ocr_engine()
    if engine is None:
        return "", "OCR 引擎不可用（请安装 rapidocr-onnxruntime）"
    try:
        result, _ = engine(str(path))
    except Exception as exc:
        return "", f"OCR 失败: {exc}"
    if not result:
        return "", ""
    lines: list[str] = []
    for item in result:
        # RapidOCR: [box, text, score]
        if isinstance(item, (list, tuple)) and len(item) >= 2:
            text = str(item[1] or "").strip()
            if text:
                lines.append(text)
    return "\n".join(lines).strip(), ""


def prepare_image_for_vision(
    path: Path,
    *,
    max_side: int = VISION_MAX_SIDE,
    quality: int = VISION_JPEG_QUALITY,
) -> tuple[str | None, str, str]:
    """返回 (data_url, ocr_text, error)。OCR 失败不阻断 data_url。"""
    ocr_text, ocr_err = _ocr_image(path)
    try:
        from PIL import Image

        with Image.open(path) as img:
            image = img.convert("RGB")
            w, h = image.size
            longest = max(w, h)
            if longest > max_side and longest > 0:
                scale = max_side / float(longest)
                image = image.resize(
                    (max(1, int(w * scale)), max(1, int(h * scale))),
                    Image.Resampling.LANCZOS,
                )
            buf = io.BytesIO()
            image.save(buf, format="JPEG", quality=int(quality), optimize=True)
            b64 = base64.b64encode(buf.getvalue()).decode("ascii")
            data_url = f"data:image/jpeg;base64,{b64}"
    except Exception as exc:
        return None, ocr_text, f"图片处理失败: {exc}"
    err = ""
    if ocr_err and not ocr_text:
        err = ocr_err
    return data_url, ocr_text, err


def extract_attachment(
    path: str,
    *,
    max_chars_per_file: int = DEFAULT_MAX_CHARS_PER_FILE,
    include_vision: bool = True,
) -> ExtractResult:
    p, err = _validate_path(path)
    name = Path(path).name if path else ""
    if p is None:
        return ExtractResult(
            path=str(path or ""),
            name=name,
            ok=False,
            kind="unknown",
            error=err,
        )
    ext = p.suffix.lower()
    kind = _kind_for_ext(ext)
    name = p.name

    try:
        if kind == "word_legacy":
            return ExtractResult(
                path=str(p),
                name=name,
                ok=False,
                kind=kind,
                error="暂不支持 .doc，请另存为 .docx 后重试",
            )
        if kind == "word":
            text = _extract_docx(p)
            text, truncated = _truncate(text, max_chars_per_file)
            if not text:
                return ExtractResult(
                    path=str(p),
                    name=name,
                    ok=False,
                    kind=kind,
                    error="文档无可提取文本",
                )
            return ExtractResult(
                path=str(p),
                name=name,
                ok=True,
                kind=kind,
                text=text,
                truncated=truncated,
            )
        if kind == "pdf":
            text = _extract_pdf(p)
            text, truncated = _truncate(text, max_chars_per_file)
            if not text:
                return ExtractResult(
                    path=str(p),
                    name=name,
                    ok=False,
                    kind=kind,
                    error="PDF 无可提取文本（可能是扫描件）",
                )
            return ExtractResult(
                path=str(p),
                name=name,
                ok=True,
                kind=kind,
                text=text,
                truncated=truncated,
            )
        if kind == "excel":
            text = _extract_excel(p)
            text, truncated = _truncate(text, max_chars_per_file)
            if not text:
                return ExtractResult(
                    path=str(p),
                    name=name,
                    ok=False,
                    kind=kind,
                    error="表格无可提取内容",
                )
            return ExtractResult(
                path=str(p),
                name=name,
                ok=True,
                kind=kind,
                text=text,
                truncated=truncated,
            )
        if kind == "text":
            text = _extract_text_file(p)
            text, truncated = _truncate(text, max_chars_per_file)
            if not text:
                return ExtractResult(
                    path=str(p),
                    name=name,
                    ok=False,
                    kind=kind,
                    error="文本文件为空",
                )
            return ExtractResult(
                path=str(p),
                name=name,
                ok=True,
                kind=kind,
                text=text,
                truncated=truncated,
            )
        if kind == "image":
            data_url = None
            ocr_text = ""
            img_err = ""
            if include_vision:
                data_url, ocr_text, img_err = prepare_image_for_vision(p)
            else:
                ocr_text, img_err = _ocr_image(p)
            ocr_text, truncated = _truncate(ocr_text, max_chars_per_file)
            if data_url is None and not ocr_text:
                return ExtractResult(
                    path=str(p),
                    name=name,
                    ok=False,
                    kind=kind,
                    error=img_err or "图片无法处理",
                )
            note = ""
            if img_err and data_url and not ocr_text:
                note = f"（OCR 失败：{img_err}，已附原图供识图）"
            elif not ocr_text and data_url:
                note = "（无 OCR 文本，已附原图供识图）"
            body = ocr_text
            if note:
                body = f"{ocr_text}\n{note}".strip() if ocr_text else note
            return ExtractResult(
                path=str(p),
                name=name,
                ok=True,
                kind=kind,
                text=body,
                truncated=truncated,
                image_data_url=data_url,
                ocr_ok=bool(ocr_text),
            )
        return ExtractResult(
            path=str(p),
            name=name,
            ok=False,
            kind=kind,
            error=f"不支持的文件类型: {ext or '(无扩展名)'}",
        )
    except Exception as exc:
        return ExtractResult(
            path=str(p),
            name=name,
            ok=False,
            kind=kind,
            error=str(exc),
        )


def extract_attachments(
    paths: list[str],
    *,
    max_chars_per_file: int = DEFAULT_MAX_CHARS_PER_FILE,
    max_total_chars: int = DEFAULT_MAX_TOTAL_CHARS,
    max_images: int = DEFAULT_MAX_IMAGES,
) -> list[ExtractResult]:
    results: list[ExtractResult] = []
    used_chars = 0
    used_images = 0
    for raw in paths:
        name = Path(raw).name
        ext = Path(raw).suffix.lower()
        kind = _kind_for_ext(ext)
        remaining = max(0, int(max_total_chars) - used_chars)
        per_file = min(int(max_chars_per_file), remaining) if remaining else 0

        if kind == "image":
            allow_vision = used_images < int(max_images)
            if remaining <= 0 and not allow_vision:
                results.append(
                    ExtractResult(
                        path=str(raw),
                        name=name,
                        ok=False,
                        kind="image",
                        error="图片数量已达上限，且文本预算已用尽",
                    )
                )
                continue
            item = extract_attachment(
                raw,
                max_chars_per_file=max(per_file, 500) if remaining else max_chars_per_file,
                include_vision=allow_vision,
            )
            if item.ok and not allow_vision and item.text:
                item.text = f"{item.text}\n（未附原图：超过单次识图张数上限）"
                item.truncated = True
            results.append(item)
            if item.ok:
                if allow_vision and item.image_data_url:
                    used_images += 1
                used_chars += len(item.text or "")
            continue

        if remaining <= 0:
            results.append(
                ExtractResult(
                    path=str(raw),
                    name=name,
                    ok=False,
                    kind=kind,
                    error="附件文本预算已用尽",
                )
            )
            continue

        item = extract_attachment(
            raw,
            max_chars_per_file=per_file or max_chars_per_file,
            include_vision=False,
        )
        results.append(item)
        if item.ok:
            used_chars += len(item.text or "")
    return results


def build_attachment_text_block(results: list[ExtractResult]) -> str:
    if not results:
        return ""
    parts: list[str] = ["# 附件正文"]
    for item in results:
        if item.kind == "image":
            header = f"## 图片: {item.name}"
            if item.ocr_ok:
                header += "（OCR）"
            elif item.ok and item.image_data_url:
                header += "（识图）"
        else:
            header = f"## 文件: {item.name}"
        parts.append(header)
        if not item.ok:
            parts.append(f"错误: {item.error or '读取失败'}")
        else:
            body = (item.text or "").strip()
            parts.append(body if body else "（无文本）")
            if item.truncated:
                parts.append("（内容已截断）")
        parts.append("")
    return "\n".join(parts).strip()


def build_multimodal_user_content(
    text: str,
    results: list[ExtractResult],
) -> str | list[dict]:
    """组装 user content：纯文本或 text + image_url 列表。"""
    images = [
        r.image_data_url
        for r in results
        if r.ok and r.image_data_url
    ]
    body = str(text or "").strip()
    if not images:
        return body
    content: list[dict] = [{"type": "text", "text": body or "请结合附件进行分析。"}]
    for url in images:
        content.append(
            {
                "type": "image_url",
                "image_url": {"url": url},
            }
        )
    return content


def collect_browser_screenshot_paths(
    results: list[dict[str, Any]] | None,
    *,
    max_images: int = 2,
) -> list[str]:
    """从本轮工具结果收集成功的 browser_screenshot 路径（最近优先）。"""
    paths: list[str] = []
    for item in reversed(list(results or [])):
        if not isinstance(item, dict) or not item.get("ok"):
            continue
        if str(item.get("tool") or "") != "browser_screenshot":
            continue
        path = str(item.get("path") or "").strip()
        if not path or path in paths:
            continue
        paths.append(path)
        if len(paths) >= max(1, int(max_images)):
            break
    return list(reversed(paths))


def build_tool_feedback_content(
    text: str,
    results: list[dict[str, Any]] | None,
    *,
    max_images: int = 2,
) -> str | list[dict[str, Any]]:
    """工具回传内容：纯文本，或附带截图 data URL 的多模态列表。"""
    body = str(text or "").strip()
    paths = collect_browser_screenshot_paths(results, max_images=max_images)
    if not paths:
        return body
    images: list[str] = []
    for path in paths:
        data_url, _ocr, _err = prepare_image_for_vision(Path(path))
        if data_url:
            images.append(data_url)
    if not images:
        return body
    content: list[dict[str, Any]] = [
        {"type": "text", "text": body or "请结合浏览器截图继续操作。"}
    ]
    for url in images:
        content.append({"type": "image_url", "image_url": {"url": url}})
    return content


def summarize_extract_notes(results: list[ExtractResult]) -> list[str]:
    notes: list[str] = []
    docs_ok = sum(1 for r in results if r.ok and r.kind != "image")
    imgs_ok = sum(1 for r in results if r.ok and r.kind == "image")
    ocr_ok = sum(1 for r in results if r.ok and r.kind == "image" and r.ocr_ok)
    vision_ok = sum(1 for r in results if r.ok and r.image_data_url)
    fails = [r for r in results if not r.ok]
    if docs_ok:
        notes.append(f"已读入文档 {docs_ok} 个")
    if imgs_ok:
        detail = []
        if ocr_ok:
            detail.append("OCR")
        if vision_ok:
            detail.append("识图")
        suffix = f"（{'+'.join(detail)}）" if detail else ""
        notes.append(f"已读入图片 {imgs_ok} 个{suffix}")
    for r in fails:
        notes.append(f"读取失败：{r.name or r.path}（{r.error or '未知错误'}）")
    return notes


def history_text_for_user_turn(display_prompt: str, results: list[ExtractResult]) -> str:
    """写入多轮历史的纯文本摘要（不含 base64）。"""
    parts: list[str] = []
    prompt = str(display_prompt or "").strip()
    if prompt:
        parts.append(prompt)
    names = [r.name for r in results if r.name]
    if names:
        parts.append(f"[附件: {', '.join(names)}]")
    # 精简正文摘要，避免历史膨胀
    brief_bits: list[str] = []
    for r in results:
        if not r.ok:
            brief_bits.append(f"{r.name}: 读取失败")
            continue
        snippet = (r.text or "").strip().replace("\n", " ")
        if len(snippet) > 240:
            snippet = snippet[:240] + "…"
        if snippet:
            brief_bits.append(f"{r.name}: {snippet}")
        elif r.image_data_url:
            brief_bits.append(f"{r.name}: [图片已识图]")
    if brief_bits:
        parts.append("# 附件摘要\n" + "\n".join(brief_bits))
    return "\n".join(parts).strip()
