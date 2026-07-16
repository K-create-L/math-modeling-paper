#!/usr/bin/env python3
"""检测PDF与TeX的高风险排版候选项，并要求未参与排版者独立签核。"""

from __future__ import annotations

import argparse
import hashlib
import json
import re
from pathlib import Path
from typing import Any


def add(items: list[dict[str, Any]], level: str, code: str, detail: str, page: int | None = None) -> None:
    record: dict[str, Any] = {"级别": level, "代码": code, "说明": detail}
    if page is not None:
        record["页码"] = page
    items.append(record)


def extract_pages(pdf_path: Path) -> list[dict[str, Any]]:
    try:
        import fitz
    except ImportError:
        fitz = None
    pages: list[dict[str, Any]] = []
    if fitz is not None:
        with fitz.open(pdf_path) as document:
            for page_number, page in enumerate(document, start=1):
                height = page.rect.height
                words = page.get_text("words")
                bottom_words = [word for word in words if word[1] >= height * 0.86]
                pages.append({
                    "页码": page_number,
                    "正文": page.get_text("text"),
                    "行": [line.strip() for line in page.get_text("text").splitlines() if line.strip()],
                    "页脚词": [str(word[4]) for word in bottom_words],
                })
        return pages
    try:
        from pypdf import PdfReader
    except ImportError as exc:
        raise RuntimeError("排版审计需要PyMuPDF（fitz）或pypdf") from exc
    reader = PdfReader(str(pdf_path))
    for page_number, page in enumerate(reader.pages, start=1):
        text = page.extract_text() or ""
        pages.append({
            "页码": page_number,
            "正文": text,
            "行": [line.strip() for line in text.splitlines() if line.strip()],
            "页脚词": [],
        })
    return pages


def audit_pdf(pdf_path: Path, protected_terms: list[str]) -> list[dict[str, Any]]:
    issues: list[dict[str, Any]] = []
    pages = extract_pages(pdf_path)
    footer_occurrences: dict[str, list[int]] = {}
    for page in pages:
        numeric_footer = [word for word in page["页脚词"] if re.fullmatch(r"[-—–]?\s*\d+\s*[-—–]?", word)]
        if len(numeric_footer) > 1:
            add(issues, "错误", "疑似双重页码", "、".join(numeric_footer), page["页码"])
        for raw in numeric_footer:
            normalized = re.sub(r"\D", "", raw)
            footer_occurrences.setdefault(normalized, []).append(page["页码"])
        if not page["正文"].strip():
            add(issues, "警告", "疑似空白页", "本页未提取到正文", page["页码"])
        joined = "".join(page["行"])
        for term in protected_terms:
            if term not in joined:
                continue
            if not any(term in line for line in page["行"]):
                add(issues, "错误", "保护术语跨行断裂", term, page["页码"])
    for printed, physical_pages in footer_occurrences.items():
        if printed and len(physical_pages) > 1:
            add(issues, "错误", "重复印刷页码", f"印刷页码 {printed} 出现在物理页 {physical_pages}")
    return issues


def audit_tex(tex_path: Path) -> list[dict[str, Any]]:
    text = tex_path.read_text(encoding="utf-8-sig", errors="replace")
    issues: list[dict[str, Any]] = []
    if re.search(r"\\renewcommand\s*\{\\normalsize\}[^\n]*\\kai", text):
        add(issues, "错误", "全局楷体覆盖", "正文 normalsize 被全局改为楷体")
    floats = len(re.findall(r"\\begin\{(?:figure|table)\}", text))
    forced = len(re.findall(r"\\begin\{(?:figure|table)\}\[H\]", text))
    if floats >= 3 and forced / floats > 0.6:
        add(issues, "警告", "浮动体过度固定", f"{forced}/{floats} 个图表使用 [H]")
    resize_count = len(re.findall(r"\\resizebox\s*\{\\(?:text|line)width\}", text))
    if resize_count:
        add(issues, "警告", "整表强制缩放", f"发现 {resize_count} 处")
    if "\\maketitle" in text:
        add(issues, "警告", "通用标题页", "请确认赛制允许通用 maketitle")
    if re.search(r"\\date\s*\{[^}]+\}", text):
        add(issues, "警告", "标题日期", "竞赛交付通常不应出现日期")
    return issues


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def check_signoff(path: Path | None, pdf_path: Path, page_count: int) -> tuple[bool, str]:
    if path is None:
        return False, "未提供独立视觉签核文件"
    if not path.is_file():
        return False, f"签核文件不存在：{path}"
    payload = json.loads(path.read_text(encoding="utf-8"))
    required = ("审查者ID", "起草者ID", "审阅者类型", "审查时间", "逐页检查", "摘要与前三页检查", "页码检查", "结论")
    missing = [key for key in required if payload.get(key) in (None, "", [])]
    if missing:
        return False, "签核字段缺失：" + "、".join(missing)
    if payload.get("审查者ID") == payload.get("起草者ID"):
        return False, "视觉签核由起草者自签"
    类型 = payload.get("审阅者类型")
    if 类型 not in {"无历史子代理", "独立模型", "人类"}:
        return False, "视觉签核审阅者类型无效"
    if 类型 in {"无历史子代理", "独立模型"}:
        if payload.get("上下文模式") != "无历史新上下文":
            return False, "模型视觉签核没有使用无历史新上下文"
        if not str(payload.get("任务ID", "")).strip():
            return False, "模型视觉签核缺少独立任务ID"
    elif not str(payload.get("签核来源", "")).strip():
        return False, "人类视觉签核缺少签核来源"
    if payload.get("参与排版") is not False or payload.get("接收作者诊断") is not False:
        return False, "视觉审阅者未与排版和作者诊断隔离"
    if payload.get("被审PDF_SHA256") != sha256(pdf_path):
        return False, "视觉签核绑定的不是当前PDF"
    if payload.get("PDF页数") != page_count:
        return False, "视觉签核页数与当前PDF不一致"
    checked = payload.get("逐页检查")
    if not isinstance(checked, list) or sorted(set(checked)) != list(range(1, page_count + 1)):
        return False, "视觉签核没有逐页覆盖当前PDF"
    if not isinstance(payload.get("摘要与前三页检查"), dict):
        return False, "摘要与前三页检查必须记录实际提取结果"
    if not isinstance(payload.get("遗留限制", []), list):
        return False, "遗留限制必须是列表"
    if payload.get("结论") != "通过":
        return False, f"独立签核结论为：{payload.get('结论')}"
    return True, "独立视觉签核通过"


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--pdf", required=True, type=Path, help="最终 PDF。")
    parser.add_argument("--tex", type=Path, help="主 TeX 文件。")
    parser.add_argument("--protected-term", action="append", default=[], help="不允许跨行断裂的术语，可重复。")
    parser.add_argument("--visual-signoff", type=Path, help="未参与排版者的独立视觉签核JSON。")
    parser.add_argument("--report", required=True, type=Path, help="输出审计报告。")
    args = parser.parse_args()
    issues = audit_pdf(args.pdf.resolve(), args.protected_term)
    if args.tex:
        issues.extend(audit_tex(args.tex.resolve()))
    pdf_path = args.pdf.resolve()
    page_count = len(extract_pages(pdf_path))
    signed, signoff_message = check_signoff(
        args.visual_signoff.resolve() if args.visual_signoff else None,
        pdf_path,
        page_count,
    )
    errors = sum(item["级别"] == "错误" for item in issues)
    warnings = sum(item["级别"] == "警告" for item in issues)
    report = {
        "状态": "通过" if not errors and signed else "候选检查完成_需要独立签核" if not errors else "失败",
        "门禁类型": "独立视觉",
        "PDF": str(pdf_path), "PDF_SHA256": sha256(pdf_path), "PDF页数": page_count,
        "错误数": errors, "警告数": warnings,
        "候选问题": issues, "独立视觉签核": signoff_message,
        "说明": "自动检测只负责暴露候选风险，不能替代逐页视觉审查。",
    }
    args.report.parent.mkdir(parents=True, exist_ok=True)
    args.report.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(report, ensure_ascii=False, indent=2))
    return 1 if errors else (0 if signed else 2)


if __name__ == "__main__":
    raise SystemExit(main())
