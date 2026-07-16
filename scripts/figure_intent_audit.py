#!/usr/bin/env python3
"""检查图形意图记录是否覆盖主张、单位、结果键、可访问性与正文解释。"""

from __future__ import annotations

import argparse
import csv
import json
import sys
from pathlib import Path


必需列 = ("图编号", "问题编号", "主张", "图层或编码", "单位与量纲", "不确定性", "结果键", "正文解释", "生成器", "灰度与色觉", "状态")


def 审计(path: Path, 要求通过: bool) -> tuple[list[dict[str, str]], list[str], list[str]]:
    with path.open("r", encoding="utf-8-sig", newline="") as handle:
        reader = csv.DictReader(handle)
        缺列 = [列 for 列 in 必需列 if 列 not in (reader.fieldnames or [])]
        if 缺列:
            raise ValueError("图形意图表缺少列：" + "、".join(缺列))
        rows = [{键: (值 or "").strip() for 键, 值 in 行.items()} for 行 in reader]

    错误: list[str] = []
    警告: list[str] = []
    已见: set[str] = set()
    for 行号, 行 in enumerate(rows, start=2):
        编号 = 行["图编号"]
        if not 编号:
            错误.append(f"第{行号}行缺少图编号")
        elif 编号 in 已见:
            错误.append(f"图编号重复：{编号}")
        已见.add(编号)
        for 列 in 必需列[1:-1]:
            if not 行[列]:
                错误.append(f"图{编号 or 行号}缺少{列}")
        if 要求通过 and 行["状态"] != "通过":
            错误.append(f"图{编号 or 行号}尚未通过：{行['状态']}")
        if "无量纲" in 行["单位与量纲"] and "m/s" in 行["单位与量纲"] and "双轴" not in 行["单位与量纲"]:
            错误.append(f"图{编号 or 行号}混合无量纲与m/s，却未说明双轴或分面处理")
        if 行["灰度与色觉"] in {"仅颜色", "未检查"}:
            警告.append(f"图{编号 or 行号}可能只靠颜色区分")
    if not rows:
        错误.append("图形意图表为空")
    return rows, 错误, 警告


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--intents", required=True, type=Path)
    parser.add_argument("--require-passed", action="store_true")
    parser.add_argument("--strict", action="store_true")
    parser.add_argument("--report", type=Path)
    args = parser.parse_args()
    rows, 错误, 警告 = 审计(args.intents.resolve(), args.require_passed)
    失败 = bool(错误 or (args.strict and 警告))
    报告 = {"状态": "失败" if 失败 else "通过", "图数": len(rows), "错误": 错误, "警告": 警告}
    if args.report:
        args.report.parent.mkdir(parents=True, exist_ok=True)
        args.report.write_text(json.dumps(报告, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(报告, ensure_ascii=False, indent=2))
    return 1 if 失败 else 0


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    raise SystemExit(main())
