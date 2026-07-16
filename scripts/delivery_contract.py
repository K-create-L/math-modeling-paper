#!/usr/bin/env python3
"""核验竞赛论文交付契约：篇幅、摘要、模板、完整代码与高分审阅门槛。"""

from __future__ import annotations

import argparse
import json
import math
import sys
from pathlib import Path
from typing import Any


def 有限整数(value: Any, minimum: int = 0) -> bool:
    return isinstance(value, int) and not isinstance(value, bool) and value >= minimum


def 非空文本(value: Any) -> bool:
    return isinstance(value, str) and bool(value.strip())


def 检查(payload: dict[str, Any], root: Path | None = None) -> list[str]:
    errors: list[str] = []
    if payload.get("schema_version") != 1:
        errors.append("schema_version必须为1")
    if not 非空文本(payload.get("竞赛档案")):
        errors.append("缺少竞赛档案")

    pages = payload.get("篇幅")
    if not isinstance(pages, dict):
        errors.append("篇幅必须是对象")
    else:
        for key in ("正文页上限", "总页上限"):
            if not 有限整数(pages.get(key), 1):
                errors.append(f"篇幅.{key}必须是正整数")
        if not isinstance(pages.get("附录代码计入总页"), bool):
            errors.append("篇幅.附录代码计入总页必须为布尔值")
        if not 非空文本(pages.get("限制来源")):
            errors.append("缺少篇幅限制来源")

    abstract = payload.get("摘要")
    if not isinstance(abstract, dict):
        errors.append("摘要必须是对象")
    else:
        if not 有限整数(abstract.get("字数上限"), 1):
            errors.append("摘要.字数上限必须是正整数")
        for key in ("计数口径", "限制来源"):
            if not 非空文本(abstract.get(key)):
                errors.append(f"缺少摘要.{key}")

    template = payload.get("模板")
    if not isinstance(template, dict):
        errors.append("模板必须是对象")
    else:
        for key in ("来源", "文件", "SHA256"):
            if not 非空文本(template.get(key)):
                errors.append(f"缺少模板.{key}")
        if root is not None and 非空文本(template.get("文件")):
            candidate = root / str(template["文件"])
            if not candidate.is_file():
                errors.append(f"模板文件不存在：{candidate}")

    appendix = payload.get("代码附录")
    if not isinstance(appendix, dict):
        errors.append("代码附录必须是对象")
    else:
        if appendix.get("要求完整可运行源代码") is not True:
            errors.append("代码附录必须要求完整可运行源代码")
        for key in ("入口命令", "源文件"):
            values = appendix.get(key)
            if not isinstance(values, list) or not values or not all(非空文本(item) for item in values):
                errors.append(f"代码附录.{key}必须是非空字符串列表")
        if root is not None and isinstance(appendix.get("源文件"), list):
            for item in appendix["源文件"]:
                if 非空文本(item) and not (root / item).is_file():
                    errors.append(f"代码附录源文件不存在：{root / item}")

    audit = payload.get("国一等奖审计")
    if not isinstance(audit, dict):
        errors.append("国一等奖审计必须是对象")
    else:
        for key in ("必须执行", "可修复硬伤必须修复", "语言润色最后执行"):
            if audit.get(key) is not True:
                errors.append(f"国一等奖审计.{key}必须为true")

    reviews = payload.get("独立审阅")
    if not isinstance(reviews, dict):
        errors.append("独立审阅必须是对象")
    else:
        if not 有限整数(reviews.get("最少人数"), 3):
            errors.append("独立审阅.最少人数不得少于3")
        score = reviews.get("最低单人综合分")
        if isinstance(score, bool) or not isinstance(score, (int, float)) or not math.isfinite(float(score)) or float(score) < 90:
            errors.append("独立审阅.最低单人综合分不得低于90")
        roles = reviews.get("附加必需角色")
        if not isinstance(roles, list) or len(roles) < 1 or not all(非空文本(item) for item in roles):
            errors.append("独立审阅.附加必需角色必须至少含1个非空角色")
    return errors


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--contract", required=True, type=Path, help="delivery_contract.json")
    parser.add_argument("--project-root", type=Path, help="可选：核验模板和附录源文件的项目根目录")
    parser.add_argument("--report", required=True, type=Path, help="输出检查报告JSON")
    args = parser.parse_args()

    payload = json.loads(args.contract.read_text(encoding="utf-8"))
    if not isinstance(payload, dict):
        raise ValueError("交付契约根节点必须是对象")
    errors = 检查(payload, args.project_root.resolve() if args.project_root else None)
    report = {"状态": "通过" if not errors else "失败", "门禁类型": "交付契约", "错误": errors}
    args.report.parent.mkdir(parents=True, exist_ok=True)
    args.report.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(report, ensure_ascii=False, indent=2))
    return 1 if errors else 0


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    raise SystemExit(main())
