#!/usr/bin/env python3
"""检查规范项目状态源、目标档位和A至L阶段的一致性。"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any

from target_lock import 检查目标锁


允许条目状态 = {"待开始", "进行中", "通过", "失败", "受阻"}
允许总状态 = {"待开始", "进行中", "失败", "受阻", "完成"}
允许目标 = {"合规交付", "国奖目标", "O奖目标"}
阶段全集 = set("ABCDEFGHIJKL")


def 检查列表(项目: list[dict[str, Any]], 类别: str, 错误: list[str]) -> None:
    已见: set[str] = set()
    for 索引, 条目 in enumerate(项目, start=1):
        if not isinstance(条目, dict):
            错误.append(f"{类别}第{索引}项必须是对象")
            continue
        编号 = str(条目.get("编号", "")).strip()
        状态 = str(条目.get("状态", "")).strip()
        if not 编号:
            错误.append(f"{类别}第{索引}项缺少编号")
        elif 编号 in 已见:
            错误.append(f"{类别}编号重复：{编号}")
        已见.add(编号)
        if 状态 not in 允许条目状态:
            错误.append(f"{类别}{编号 or 索引}状态无效：{状态!r}")


def 检查状态(状态源: dict[str, Any], 要求完成: bool) -> list[str]:
    错误: list[str] = []
    if 状态源.get("schema_version") != 2:
        错误.append("状态源schema_version必须为2；旧版‘总体状态/完成/已核验’字段不可继续使用")
    if "总体状态" in 状态源:
        错误.append("请使用规范字段‘总状态’，不得使用‘总体状态’")
    目标 = str(状态源.get("目标档位", "")).strip()
    if 目标 not in 允许目标:
        错误.append(f"目标档位无效：{目标!r}")
    for 类别 in ("阶段", "任务", "事实"):
        列表 = 状态源.get(类别, [])
        if not isinstance(列表, list):
            错误.append(f"{类别}必须是列表")
            continue
        检查列表(列表, 类别, 错误)

    总状态 = str(状态源.get("总状态", "")).strip()
    if 总状态 not in 允许总状态:
        错误.append(f"总状态无效：{总状态!r}")
    全部条目 = [
        条目 for 类别 in ("阶段", "任务", "事实")
        for 条目 in 状态源.get(类别, []) if isinstance(条目, dict)
    ]
    未通过 = [f"{条目.get('编号')}:{条目.get('状态')}" for 条目 in 全部条目 if 条目.get("状态") != "通过"]
    if 总状态 == "完成" and 未通过:
        错误.append("总状态声称完成，但仍有未通过条目：" + "、".join(未通过))

    if 要求完成:
        if 总状态 != "完成" or 未通过:
            错误.append("发布门要求总状态为完成且全部条目通过")
        阶段 = {str(item.get("编号", "")).strip(): item.get("状态") for item in 状态源.get("阶段", []) if isinstance(item, dict)}
        缺阶段 = 阶段全集 - set(阶段)
        if 缺阶段:
            错误.append("发布门缺少阶段：" + "、".join(sorted(缺阶段)))
        未通过阶段 = [编号 for 编号 in sorted(阶段全集) if 阶段.get(编号) != "通过"]
        if 未通过阶段:
            错误.append("发布门仍有未通过阶段：" + "、".join(未通过阶段))
        if not 状态源.get("任务"):
            错误.append("发布门要求任务列表非空")
        if not 状态源.get("事实"):
            错误.append("发布门要求事实列表非空")
    return 错误


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--state", required=True, type=Path, help="项目状态JSON")
    parser.add_argument("--target-lock", type=Path, help="目标锁JSON")
    parser.add_argument("--require-complete", action="store_true")
    parser.add_argument("--report", type=Path)
    args = parser.parse_args()

    状态源 = json.loads(args.state.read_text(encoding="utf-8"))
    错误 = 检查状态(状态源, args.require_complete)
    if args.target_lock:
        lock = json.loads(args.target_lock.read_text(encoding="utf-8"))
        错误.extend(检查目标锁(lock))
        if 状态源.get("目标档位") != lock.get("当前目标档位"):
            错误.append("状态源目标档位与目标锁不一致")
    报告 = {"状态": "通过" if not 错误 else "失败", "错误": 错误, "状态源": str(args.state.resolve())}
    if args.report:
        args.report.parent.mkdir(parents=True, exist_ok=True)
        args.report.write_text(json.dumps(报告, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(报告, ensure_ascii=False, indent=2))
    return 1 if 错误 else 0


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    raise SystemExit(main())
