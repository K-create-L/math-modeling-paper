#!/usr/bin/env python3
"""校验竞赛档案元数据及其与LaTeX模板的一致性。"""

from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path
from typing import Any


必需字段 = {
    "profile_id",
    "profile_name",
    "formal_language",
    "paper_size",
    "summary_first_page",
    "toc_policy",
    "page_limit",
    "official_rule_status",
}


def 解析标量(原文: str) -> Any:
    原文 = 原文.strip()
    if not 原文:
        return ""
    try:
        return json.loads(原文)
    except json.JSONDecodeError:
        if 原文.lower() == "true":
            return True
        if 原文.lower() == "false":
            return False
        return 原文


def 读取档案(path: Path) -> dict[str, Any]:
    档案: dict[str, Any] = {}
    for 行号, 行 in enumerate(path.read_text(encoding="utf-8").splitlines(), start=1):
        去空 = 行.strip()
        if not 去空 or 去空.startswith("#"):
            continue
        if ":" not in 行:
            raise ValueError(f"第{行号}行缺少冒号：{行}")
        键, 值 = 行.split(":", 1)
        档案[键.strip()] = 解析标量(值)
    return 档案


def 去除注释(tex: str) -> str:
    return "\n".join(re.sub(r"(?<!\\)%.*$", "", 行) for 行 in tex.splitlines())


def 检查档案(档案: dict[str, Any], tex_path: Path | None) -> tuple[list[str], list[str]]:
    错误: list[str] = []
    警告: list[str] = []
    for 字段 in sorted(必需字段 - set(档案)):
        错误.append(f"档案缺少字段：{字段}")

    档案编号 = str(档案.get("profile_id", ""))
    if 档案编号 not in {"cumcm-current", "cn-multitask-custom", "mcm-current"}:
        错误.append(f"未知竞赛档案：{档案编号!r}")
    if "核验" not in str(档案.get("official_rule_status", "")):
        警告.append("档案未明确要求重新核验当届官方规则")

    if tex_path is None:
        return 错误, 警告
    if not tex_path.is_file():
        错误.append(f"LaTeX模板不存在：{tex_path}")
        return 错误, 警告

    tex = 去除注释(tex_path.read_text(encoding="utf-8-sig", errors="replace"))
    if 档案.get("summary_first_page") and not re.search(r"\\begin\{abstract\}|Summary", tex, re.I):
        错误.append("档案要求摘要首页，但模板未发现摘要或Summary")

    if 档案编号 == "cumcm-current":
        if "禁止" in str(档案.get("toc_policy")) and r"\tableofcontents" in tex:
            错误.append("国赛档案禁止目录，但模板启用了\\tableofcontents")
        if r"\maketitle" in tex or re.search(r"\\date\s*\{", tex):
            错误.append("国赛模板不得使用普通学术标题日期")
        if "a4" not in tex.lower() and "cumcmthesis" not in tex:
            警告.append("模板中未能确认A4文档类")

    if 档案编号 == "mcm-current":
        类声明 = re.search(r"\\documentclass(?:\[([^]]+)\])?\{([^}]+)\}", tex)
        if not 类声明:
            错误.append("MCM模板缺少文档类")
        else:
            选项 = 类声明.group(1) or ""
            if "letterpaper" not in 选项.lower() and "mcmthesis" not in 类声明.group(2).lower():
                错误.append("MCM模板未声明Letter纸或官方mcmthesis类")
            if "12pt" not in 选项.lower() and "mcmthesis" not in 类声明.group(2).lower():
                错误.append("MCM模板未确认至少12pt正文")
        if not re.search(r"Summary", tex, re.I):
            错误.append("MCM模板缺少Summary Sheet结构")
        if not re.search(r"team|control", tex, re.I):
            错误.append("MCM模板缺少队伍控制号结构")

    return 错误, 警告


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--profile", required=True, type=Path, help="profile.yaml路径")
    parser.add_argument("--tex", type=Path, help="需要核对的LaTeX模板")
    parser.add_argument("--report", type=Path, help="JSON报告路径")
    parser.add_argument("--strict", action="store_true", help="将警告视为失败")
    args = parser.parse_args()

    档案 = 读取档案(args.profile.resolve())
    错误, 警告 = 检查档案(档案, args.tex.resolve() if args.tex else None)
    报告 = {
        "状态": "通过" if not 错误 and not (args.strict and 警告) else "失败",
        "竞赛档案": 档案,
        "模板": str(args.tex.resolve()) if args.tex else None,
        "错误": 错误,
        "警告": 警告,
        "说明": "档案通过不代表当届规则已联网核验；official_rule_status要求每次任务重新核验。",
    }
    if args.report:
        args.report.parent.mkdir(parents=True, exist_ok=True)
        args.report.write_text(json.dumps(报告, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(报告, ensure_ascii=False, indent=2))
    return 1 if 报告["状态"] == "失败" else 0


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    raise SystemExit(main())
