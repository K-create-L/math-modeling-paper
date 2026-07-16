#!/usr/bin/env python3
"""检查每个题目动词是否形成方法、结果、图表、验证、结论和交付闭环。"""

from __future__ import annotations

import argparse
import csv
import hashlib
import json
import sys
from pathlib import Path


必需列 = ("任务编号", "题目动词", "方法", "结果", "图表", "验证", "结论", "交付物", "状态")
高等级列 = ("答案等级", "核心难点", "充分性证据", "致命限制", "独立方法审阅")
允许状态 = {"待开始", "进行中", "通过", "失败", "受阻"}
允许答案等级 = {"已验证", "条件性已验证", "不可识别边界已证明"}


def 读取任务(path: Path, 要求国奖充分性: bool) -> list[dict[str, str]]:
    with path.open("r", encoding="utf-8-sig", newline="") as handle:
        reader = csv.DictReader(handle)
        缺列 = [列 for 列 in 必需列 if 列 not in (reader.fieldnames or [])]
        if 要求国奖充分性:
            缺列.extend(列 for 列 in 高等级列 if 列 not in (reader.fieldnames or []))
        if 缺列:
            raise ValueError("任务矩阵缺少列：" + "、".join(缺列))
        return [{键: (值 or "").strip() for 键, 值 in 行.items()} for 行 in reader]


def 检查任务(任务: list[dict[str, str]], 要求全部通过: bool, 要求国奖充分性: bool) -> list[str]:
    错误: list[str] = []
    已见: set[str] = set()
    if not 任务:
        return ["任务矩阵为空"]
    for 行号, 行 in enumerate(任务, start=2):
        编号 = 行["任务编号"]
        if not 编号:
            错误.append(f"第{行号}行任务编号为空")
        elif 编号 in 已见:
            错误.append(f"重复任务编号：{编号}")
        已见.add(编号)
        for 列 in 必需列[1:-1]:
            if not 行[列]:
                错误.append(f"任务{编号 or 行号}缺少{列}")
        状态 = 行["状态"]
        if 状态 not in 允许状态:
            错误.append(f"任务{编号 or 行号}状态无效：{状态!r}")
        if 要求全部通过 and 状态 != "通过":
            错误.append(f"任务{编号 or 行号}尚未通过：{状态}")
        if 行["图表"] == "不适用" and 行["结果"] == "不适用":
            错误.append(f"任务{编号 or 行号}同时缺少结果和图表，无法形成答案闭环")
        if 要求国奖充分性:
            if 行.get("答案等级") not in 允许答案等级:
                错误.append(f"任务{编号 or 行号}答案等级不足：{行.get('答案等级')!r}")
            for 列 in ("核心难点", "充分性证据"):
                if not 行.get(列):
                    错误.append(f"任务{编号 or 行号}缺少{列}")
            if 行.get("致命限制") != "无":
                错误.append(f"任务{编号 or 行号}仍有可推翻主结论的致命限制：{行.get('致命限制')!r}")
            if 行.get("独立方法审阅") != "通过":
                错误.append(f"任务{编号 or 行号}尚未通过独立方法审阅")
    return 错误


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--matrix", required=True, type=Path, help="UTF-8任务矩阵CSV")
    parser.add_argument("--require-passed", action="store_true", help="要求全部任务状态为通过")
    parser.add_argument("--award-readiness", action="store_true", help="要求国奖/O奖答案充分性字段和独立方法审阅")
    parser.add_argument("--report", type=Path)
    args = parser.parse_args()

    任务 = 读取任务(args.matrix.resolve(), args.award_readiness)
    错误 = 检查任务(任务, args.require_passed, args.award_readiness)
    报告 = {
        "状态": "通过" if not 错误 else "失败",
        "门禁类型": "任务覆盖",
        "严格完成": bool(args.require_passed),
        "国奖充分性门禁": bool(args.award_readiness and not 错误),
        "任务矩阵_SHA256": hashlib.sha256(args.matrix.read_bytes()).hexdigest(),
        "任务数": len(任务), "错误": 错误, "任务": 任务,
    }
    if args.report:
        args.report.parent.mkdir(parents=True, exist_ok=True)
        args.report.write_text(json.dumps(报告, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(报告, ensure_ascii=False, indent=2))
    return 1 if 错误 else 0


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    raise SystemExit(main())
