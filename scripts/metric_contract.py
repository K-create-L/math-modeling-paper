#!/usr/bin/env python3
"""用确定性小样例检查论文指标定义、代码口径和报告值是否一致。"""

from __future__ import annotations

import argparse
import json
import math
import sys
from pathlib import Path
from typing import Any


def 转浮点列表(value: Any, 名称: str) -> list[float]:
    if not isinstance(value, list) or not value:
        raise ValueError(f"{名称}必须是非空列表")
    return [float(x) for x in value]


def 计算指标(合同: dict[str, Any]) -> float:
    类型 = str(合同.get("类型", ""))
    真实 = 转浮点列表(合同.get("真实值"), "真实值")
    预测 = 转浮点列表(合同.get("预测值"), "预测值")
    if len(真实) != len(预测):
        raise ValueError("真实值与预测值长度不同")
    误差平方和 = sum((a - b) ** 2 for a, b in zip(真实, 预测))

    if 类型 == "均方根误差":
        return math.sqrt(误差平方和 / len(真实))
    if 类型 == "平均绝对误差":
        return sum(abs(a - b) for a, b in zip(真实, 预测)) / len(真实)
    if 类型 == "准确率":
        return sum(a == b for a, b in zip(真实, 预测)) / len(真实)
    if 类型 == "决定系数_全样本均值":
        均值 = sum(真实) / len(真实)
        分母 = sum((a - 均值) ** 2 for a in 真实)
        if 分母 == 0:
            raise ValueError("决定系数分母为零")
        return 1.0 - 误差平方和 / 分母
    if 类型 == "预测平方和_外层基线":
        基线 = 转浮点列表(合同.get("基线预测"), "基线预测")
        if len(基线) != len(真实):
            raise ValueError("基线预测与真实值长度不同")
        分母 = sum((a - b) ** 2 for a, b in zip(真实, 基线))
        if 分母 == 0:
            raise ValueError("预测平方和指标分母为零")
        return 1.0 - 误差平方和 / 分母
    raise ValueError(f"不支持的指标类型：{类型!r}")


def 检查合同(path: Path) -> tuple[list[dict[str, Any]], list[str]]:
    payload = json.loads(path.read_text(encoding="utf-8"))
    合同列表 = payload.get("指标合同", [])
    if not isinstance(合同列表, list) or not 合同列表:
        return [], ["指标合同列表为空"]
    结果: list[dict[str, Any]] = []
    错误: list[str] = []
    已见: set[str] = set()
    for 序号, 合同 in enumerate(合同列表, start=1):
        编号 = str(合同.get("编号", f"合同{序号}"))
        if 编号 in 已见:
            错误.append(f"指标合同编号重复：{编号}")
        已见.add(编号)
        try:
            计算值 = 计算指标(合同)
            报告值 = float(合同["报告值"])
            容差 = float(合同.get("容差", 1e-9))
            差值 = abs(计算值 - 报告值)
            通过 = 差值 <= 容差
            if not 通过:
                错误.append(f"{编号}不一致：计算值={计算值:.12g}，报告值={报告值:.12g}，差值={差值:.3g}")
            结果.append({"编号": 编号, "类型": 合同.get("类型"), "计算值": 计算值, "报告值": 报告值, "容差": 容差, "通过": 通过})
        except (KeyError, TypeError, ValueError) as exc:
            错误.append(f"{编号}无法计算：{exc}")
            结果.append({"编号": 编号, "通过": False, "错误": str(exc)})
    return 结果, 错误


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--contract", required=True, type=Path, help="指标合同JSON")
    parser.add_argument("--report", type=Path)
    args = parser.parse_args()

    结果, 错误 = 检查合同(args.contract.resolve())
    报告 = {"状态": "通过" if not 错误 else "失败", "结果": 结果, "错误": 错误}
    if args.report:
        args.report.parent.mkdir(parents=True, exist_ok=True)
        args.report.write_text(json.dumps(报告, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(报告, ensure_ascii=False, indent=2))
    return 1 if 错误 else 0


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    raise SystemExit(main())
