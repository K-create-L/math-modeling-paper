#!/usr/bin/env python3
"""核验目标档位锁；任何档位变更都必须有用户明确授权。"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any


目标档位 = ("合规交付", "国奖目标", "O奖目标")


def 检查目标锁(payload: dict[str, Any]) -> list[str]:
    错误: list[str] = []
    if payload.get("schema_version") != 1:
        错误.append("目标锁schema_version必须为1")
    初始 = str(payload.get("初始目标档位", "")).strip()
    当前 = str(payload.get("当前目标档位", "")).strip()
    设置者 = str(payload.get("初始设置者", "")).strip()
    if 初始 not in 目标档位:
        错误.append(f"初始目标档位无效：{初始!r}")
    if 当前 not in 目标档位:
        错误.append(f"当前目标档位无效：{当前!r}")
    if 设置者 not in {"技能默认", "用户"}:
        错误.append("初始设置者必须是‘技能默认’或‘用户’")
    if 设置者 == "技能默认" and 初始 != "国奖目标":
        错误.append("技能默认目标只能是‘国奖目标’")
    if payload.get("锁定") is not True:
        错误.append("目标档位必须锁定")

    变更 = payload.get("变更记录", [])
    if not isinstance(变更, list):
        return 错误 + ["变更记录必须是列表"]
    游标 = 初始
    for 索引, 记录 in enumerate(变更, start=1):
        if not isinstance(记录, dict):
            错误.append(f"第{索引}条目标变更不是对象")
            continue
        原档 = str(记录.get("从", "")).strip()
        新档 = str(记录.get("到", "")).strip()
        if 原档 != 游标:
            错误.append(f"第{索引}条变更起点{原档!r}与前序档位{游标!r}不一致")
        if 新档 not in 目标档位:
            错误.append(f"第{索引}条变更目标无效：{新档!r}")
        if 原档 == 新档:
            错误.append(f"第{索引}条变更没有改变档位")
        if 记录.get("授权者") != "用户":
            错误.append(f"第{索引}条目标变更没有用户授权")
        if not str(记录.get("授权依据", "")).strip():
            错误.append(f"第{索引}条目标变更缺少用户原话或会话依据")
        if not str(记录.get("授权时间", "")).strip():
            错误.append(f"第{索引}条目标变更缺少授权时间")
        游标 = 新档
    if 游标 != 当前:
        错误.append(f"变更链最终档位{游标!r}与当前目标{当前!r}不一致")
    return 错误


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--lock", required=True, type=Path, help="目标锁JSON")
    parser.add_argument("--report", type=Path, help="输出检查报告")
    args = parser.parse_args()
    payload = json.loads(args.lock.read_text(encoding="utf-8"))
    错误 = 检查目标锁(payload)
    报告 = {
        "状态": "通过" if not 错误 else "失败",
        "当前目标档位": payload.get("当前目标档位"),
        "错误": 错误,
        "目标锁": str(args.lock.resolve()),
    }
    if args.report:
        args.report.parent.mkdir(parents=True, exist_ok=True)
        args.report.write_text(json.dumps(报告, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(报告, ensure_ascii=False, indent=2))
    return 1 if 错误 else 0


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    raise SystemExit(main())
