#!/usr/bin/env python3
"""检查中文数学建模论文的正文、引用、图片、证据清单和真实编译日志。"""

from __future__ import annotations

import argparse
import json
import re
from pathlib import Path
from typing import Any


PLACEHOLDER_PATTERNS = {
    "未替换方括号占位符": re.compile(r"【[^】]+】"),
    "待办标记": re.compile(r"\b(?:TODO|FIXME|PENDING)\b|待填|待核验", re.IGNORECASE),
    "草稿批注": re.compile(r"\\draftnote\s*\{"),
    "未解析引用符": re.compile(r"\?\?"),
}
LOG_ERROR_PATTERNS = {
    "未定义交叉引用": re.compile(r"Reference .* undefined|There were undefined references", re.IGNORECASE),
    "未定义文献引用": re.compile(r"Citation .* undefined|There were undefined citations", re.IGNORECASE),
    "文件缺失": re.compile(r"LaTeX Error: File .* not found", re.IGNORECASE),
    "致命编译错误": re.compile(r"Fatal error|Emergency stop|! LaTeX Error", re.IGNORECASE),
    "字体形状缺失": re.compile(r"Font shape .* undefined|font.*substitut", re.IGNORECASE),
    "作者字段泄漏": re.compile(r"No author given", re.IGNORECASE),
}
LOG_WARNING_PATTERNS = {
    "内容越出版心": re.compile(r"Overfull \\[hv]box", re.IGNORECASE),
    "内容过度松散": re.compile(r"Underfull \\[hv]box", re.IGNORECASE),
    "需要再次编译": re.compile(r"Rerun to get cross-references right|Please \(re\)run", re.IGNORECASE),
    "书签字符串警告": re.compile(r"Token not allowed in a PDF string", re.IGNORECASE),
}
IMAGE_EXTENSIONS = (".pdf", ".png", ".jpg", ".jpeg", ".eps")


def cjk_present(text: str) -> bool:
    return bool(re.search(r"[\u3400-\u9fff]", text))


def add_issue(issues: list[dict[str, Any]], severity: str, code: str, message: str) -> None:
    issues.append({"级别": severity, "代码": code, "说明": message})


def parse_bib_keys(bib_path: Path | None) -> set[str]:
    if not bib_path or not bib_path.is_file():
        return set()
    text = bib_path.read_text(encoding="utf-8-sig", errors="replace")
    return set(re.findall(r"@[A-Za-z]+\s*\{\s*([^,\s]+)", text))


def image_exists(raw_name: str, tex_dir: Path, asset_roots: list[Path]) -> bool:
    raw = Path(raw_name)
    candidates: list[Path] = []
    for base in [tex_dir, *asset_roots]:
        candidate = base / raw
        candidates.append(candidate)
        if not raw.suffix:
            candidates.extend(candidate.with_suffix(extension) for extension in IMAGE_EXTENSIONS)
    return any(path.is_file() for path in candidates)


def audit_manifest(path: Path, issues: list[dict[str, Any]]) -> None:
    payload = json.loads(path.read_text(encoding="utf-8"))
    claims = payload.get("主张", payload.get("claims", []))
    for claim in claims:
        claim_id = claim.get("主张编号", claim.get("claim_id", ""))
        status = claim.get("核验状态", claim.get("verification_status", ""))
        if status not in {"已核验", "verified"}:
            add_issue(issues, "错误", "存在未核验主张", f"{claim_id}：{status}")
        extraction = claim.get("结果回提")
        if extraction is not None and not extraction.get("与报告值一致"):
            add_issue(issues, "错误", "结果回提失败", str(claim_id))
    manifest_errors = payload.get("错误", payload.get("errors", []))
    if manifest_errors:
        add_issue(issues, "错误", "证据清单构建错误", str(manifest_errors))


def lint_tex(
    tex_path: Path,
    bib_path: Path | None,
    log_path: Path | None,
    evidence_path: Path | None,
    asset_roots: list[Path],
    require_chinese_captions: bool,
    allow_missing_log: bool,
    allow_non_chinese_prose: bool,
) -> list[dict[str, Any]]:
    text = tex_path.read_text(encoding="utf-8-sig", errors="replace")
    issues: list[dict[str, Any]] = []

    for code, pattern in PLACEHOLDER_PATTERNS.items():
        count = len(pattern.findall(text))
        if count:
            add_issue(issues, "错误", code, f"发现 {count} 处")

    labels = re.findall(r"\\label\{([^}]+)\}", text)
    for label in sorted({item for item in labels if labels.count(item) > 1}):
        add_issue(issues, "错误", "标签重复", label)
    refs = set(re.findall(r"\\(?:ref|eqref|pageref|autoref)\{([^}]+)\}", text))
    for ref in sorted(refs - set(labels)):
        add_issue(issues, "错误", "引用标签不存在", ref)

    cite_keys: set[str] = set()
    for group in re.findall(r"\\(?:cite|parencite|textcite)\w*\{([^}]+)\}", text):
        cite_keys.update(item.strip() for item in group.split(",") if item.strip())
    bib_keys = parse_bib_keys(bib_path)
    if cite_keys and not bib_path:
        add_issue(issues, "错误", "缺少参考文献库", "正文存在引用命令，但未提供文献库")
    for key in sorted(cite_keys - bib_keys):
        add_issue(issues, "错误", "文献键不存在", key)

    captions = re.findall(r"\\caption(?:\[[^]]*\])?\{([^{}]*(?:\{[^{}]*\}[^{}]*)*)\}", text)
    if require_chinese_captions:
        for index, caption in enumerate(captions, start=1):
            if not cjk_present(caption):
                add_issue(issues, "错误", "图表标题非中文", f"第 {index} 个标题：{caption[:80]}")

    for image in re.findall(r"\\includegraphics(?:\[[^]]*\])?\{([^}]+)\}", text):
        if not image_exists(image, tex_path.parent, asset_roots):
            add_issue(issues, "错误", "图片文件不存在", image)

    if re.search(r"\\renewcommand\s*\{\\normalsize\}[^\n]*\\kai", text):
        add_issue(issues, "错误", "全局楷体覆盖", "正文不得通过 normalsize 全局切换楷体")
    if "\\maketitle" in text:
        add_issue(issues, "警告", "通用标题页命令", "竞赛模板通常需要专用标题结构，请按赛制核对")
    if re.search(r"\\date\s*\{[^}]+\}", text):
        add_issue(issues, "警告", "显式日期", "竞赛论文一般不应出现日期")
    floats = len(re.findall(r"\\begin\{(?:figure|table)\}", text))
    forced = len(re.findall(r"\\begin\{(?:figure|table)\}\[H\]", text))
    if floats >= 3 and forced / floats > 0.6:
        add_issue(issues, "警告", "浮动体过度固定", f"{forced}/{floats} 个图表使用 [H]")
    resize_count = len(re.findall(r"\\resizebox\s*\{\\(?:text|line)width\}", text))
    if resize_count:
        add_issue(issues, "警告", "整表强制缩放", f"发现 {resize_count} 处，需人工确认最终字号")

    if not log_path and not allow_missing_log:
        add_issue(issues, "错误", "未提供真实编译日志", "默认发布门禁要求检查 .log 文件")
    elif log_path:
        if not log_path.is_file():
            add_issue(issues, "错误", "编译日志不存在", str(log_path))
        else:
            log_text = log_path.read_text(encoding="utf-8", errors="replace")
            for code, pattern in LOG_ERROR_PATTERNS.items():
                if pattern.search(log_text):
                    add_issue(issues, "错误", code, "真实编译日志命中该模式")
            for code, pattern in LOG_WARNING_PATTERNS.items():
                count = len(pattern.findall(log_text))
                if count:
                    add_issue(issues, "警告", code, f"真实编译日志命中 {count} 次")

    if evidence_path:
        if evidence_path.is_file():
            audit_manifest(evidence_path, issues)
        else:
            add_issue(issues, "错误", "证据清单不存在", str(evidence_path))
    if not allow_non_chinese_prose and not cjk_present(text):
        add_issue(issues, "错误", "缺少中文正文", "正文中未检测到中文字符")
    return issues


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--tex", required=True, type=Path, help="主 TeX 文件。")
    parser.add_argument("--bib", type=Path, help="参考文献库。")
    parser.add_argument("--log", type=Path, help="真实编译产生的日志。")
    parser.add_argument("--evidence", type=Path, help="证据清单 JSON。")
    parser.add_argument("--asset-root", action="append", type=Path, default=[], help="附加图片查找目录，可重复。")
    parser.add_argument("--allow-non-chinese-captions", action="store_true", help="允许非中文图表标题，例如美赛英文交付。")
    parser.add_argument("--allow-non-chinese-prose", action="store_true", help="允许非中文正式正文，仅用于赛制要求英文的交付。")
    parser.add_argument("--allow-missing-log", action="store_true", help="仅限写作早期；跳过真实日志硬门禁。")
    parser.add_argument("--strict", action="store_true", help="将警告也视为失败。")
    parser.add_argument("--report", type=Path, help="输出 JSON 报告。")
    args = parser.parse_args()
    issues = lint_tex(
        args.tex.resolve(), args.bib.resolve() if args.bib else None,
        args.log.resolve() if args.log else None,
        args.evidence.resolve() if args.evidence else None,
        [item.resolve() for item in args.asset_root],
        not args.allow_non_chinese_captions, args.allow_missing_log, args.allow_non_chinese_prose,
    )
    summary = {
        "TeX文件": str(args.tex.resolve()),
        "错误数": sum(item["级别"] == "错误" for item in issues),
        "警告数": sum(item["级别"] == "警告" for item in issues),
        "问题": issues,
    }
    if args.report:
        args.report.parent.mkdir(parents=True, exist_ok=True)
        args.report.write_text(json.dumps(summary, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(summary, ensure_ascii=False, indent=2))
    return 1 if summary["错误数"] or (args.strict and summary["警告数"]) else 0


if __name__ == "__main__":
    raise SystemExit(main())
