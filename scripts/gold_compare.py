#!/usr/bin/env python3
"""将候选论文的结构化特征与目标档位最低要求比较，不输出奖项预测。"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any


def 比较(候选: dict[str, Any], 目标: dict[str, Any]) -> tuple[list[str], list[str]]:
    不足: list[str] = []
    说明: list[str] = []
    for 键, 期望 in 目标.get("最低要求", {}).items():
        实际 = 候选.get(键)
        if isinstance(期望, bool):
            if 实际 is not 期望:
                不足.append(f"{键}：期望{期望}，实际{实际}")
        elif isinstance(期望, (int, float)):
            try:
                if float(实际) < float(期望):
                    不足.append(f"{键}：最低{期望}，实际{实际}")
            except (TypeError, ValueError):
                不足.append(f"{键}：缺少可比较数值")
        elif 实际 != 期望:
            不足.append(f"{键}：期望{期望!r}，实际{实际!r}")
    for 项 in 目标.get("仅人工判断", []):
        说明.append(f"需人工/盲审：{项}")
    return 不足, 说明


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--candidate", required=True, type=Path, help="候选论文结构特征JSON")
    parser.add_argument("--target", required=True, type=Path, help="目标档位特征JSON")
    parser.add_argument("--report", type=Path)
    args = parser.parse_args()
    候选 = json.loads(args.candidate.read_text(encoding="utf-8"))
    目标 = json.loads(args.target.read_text(encoding="utf-8"))
    不足, 说明 = 比较(候选, 目标)
    报告 = {
        "状态": "通过结构门槛" if not 不足 else "未通过结构门槛",
        "不足": 不足,
        "人工判断": 说明,
        "重要说明": "结构相似度和门槛通过不代表获奖概率，也不能替代方法与证据审查。",
    }
    if args.report:
        args.report.parent.mkdir(parents=True, exist_ok=True)
        args.report.write_text(json.dumps(报告, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(报告, ensure_ascii=False, indent=2))
    return 1 if 不足 else 0


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    raise SystemExit(main())
