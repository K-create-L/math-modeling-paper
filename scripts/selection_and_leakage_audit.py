#!/usr/bin/env python3
"""审计预处理作用域、候选选择嵌套、重采样全流程和极值主张责任。"""

from __future__ import annotations

import argparse
import hashlib
import json
import sys
from pathlib import Path
from typing import Any


允许作用域 = {"全局固定", "训练折拟合", "禁止"}
极值字段 = ("搜索域来源", "覆盖或连续性", "全局性证据", "限制对象", "适用边界")


def 是真(value: Any) -> bool:
    return value is True or str(value).strip().lower() in {"true", "是", "1"}


def 审计(payload: dict[str, Any]) -> tuple[list[str], list[str]]:
    错误: list[str] = []
    警告: list[str] = []

    for 步骤 in payload.get("预处理", []):
        名称 = 步骤.get("名称", "未命名预处理")
        作用域 = 步骤.get("作用域", "")
        if 作用域 not in 允许作用域:
            错误.append(f"{名称}作用域无效：{作用域!r}")
        if 是真(步骤.get("使用外层测试统计量")):
            错误.append(f"{名称}使用了外层测试统计量")
        if 是真(步骤.get("依赖目标")) and 作用域 != "训练折拟合":
            错误.append(f"{名称}依赖目标，却未限定在训练折拟合")
        if 是真(步骤.get("依赖未来信息")):
            错误.append(f"{名称}使用未来信息")

    for 选择 in payload.get("候选选择", []):
        名称 = 选择.get("名称", "未命名选择")
        if 是真(选择.get("使用外层测试")):
            错误.append(f"{名称}使用外层测试数据进行选择")
        if 选择.get("选择层级") != "外层训练内":
            错误.append(f"{名称}未在外层训练内完成：{选择.get('选择层级')!r}")
        if not 选择.get("候选范围"):
            警告.append(f"{名称}未声明候选范围")

    for 检验 in payload.get("重采样检验", []):
        名称 = 检验.get("名称", "未命名重采样")
        主张 = str(检验.get("主张范围", ""))
        if "全流程" in 主张 and not 是真(检验.get("重跑全部选择")):
            错误.append(f"{名称}声称全流程检验，但没有重跑全部选择")
        if "固定流程" in 主张 and 是真(检验.get("重跑全部选择")):
            警告.append(f"{名称}标为固定流程，但记录为重跑全部选择，请核对口径")

    for 主张 in payload.get("极值主张", []):
        编号 = 主张.get("编号", "未命名极值")
        for 字段 in 极值字段:
            if not str(主张.get(字段, "")).strip():
                错误.append(f"{编号}缺少{字段}")
        if 主张.get("结论等级") == "全局" and "局部" in str(主张.get("全局性证据", "")):
            错误.append(f"{编号}以局部证据支撑全局结论")

    if not payload.get("预处理"):
        警告.append("未提供预处理作用域清单")
    if not payload.get("候选选择"):
        警告.append("未提供候选选择清单；若不存在数据依赖选择，应明确记录为空的理由")
    return 错误, 警告


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--protocol", required=True, type=Path, help="方法协议JSON")
    parser.add_argument("--report", type=Path)
    parser.add_argument("--strict", action="store_true")
    args = parser.parse_args()

    payload = json.loads(args.protocol.read_text(encoding="utf-8"))
    错误, 警告 = 审计(payload)
    失败 = bool(错误 or (args.strict and 警告))
    报告 = {
        "状态": "失败" if 失败 else "通过",
        "门禁类型": "方法与泄漏",
        "严格模式": bool(args.strict),
        "协议_SHA256": hashlib.sha256(args.protocol.read_bytes()).hexdigest(),
        "错误": 错误,
        "警告": 警告,
    }
    if args.report:
        args.report.parent.mkdir(parents=True, exist_ok=True)
        args.report.write_text(json.dumps(报告, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(报告, ensure_ascii=False, indent=2))
    return 1 if 失败 else 0


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    raise SystemExit(main())
