#!/usr/bin/env python3
"""核验独立盲审的隔离性、人数、角色、PDF版本和双轴质量门槛。"""

from __future__ import annotations

import argparse
import hashlib
import json
import math
import sys
from pathlib import Path
from typing import Any

from target_lock import 检查目标锁


分项满分 = {
    "A1": 15, "A2": 15, "A3": 20, "A4": 20, "A5": 15, "A6": 15,
    "B1": 20, "B2": 15, "B3": 20, "B4": 20, "B5": 15, "B6": 10,
}
档位要求 = {
    "合规交付": {"人数": 1, "轴门槛": 75, "角色": {"综合独立审阅"}},
    "国奖目标": {"人数": 2, "轴门槛": 85, "角色": {"方法与证据", "评委沟通与视觉"}},
    "O奖目标": {"人数": 3, "轴门槛": 90, "角色": {"方法与证据", "评委沟通与视觉", "英文专业与COMAP呈现"}},
}
审阅者类型 = {"无历史子代理", "独立模型", "人类"}


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def 数值(value: Any) -> float | None:
    if isinstance(value, bool):
        return None
    try:
        result = float(value)
    except (TypeError, ValueError):
        return None
    return result if math.isfinite(result) else None


def 检查审阅包(
    payload: dict[str, Any],
    pdf_hash: str,
    target: str,
    minimum_score: float | None = None,
    minimum_reviewers: int | None = None,
) -> tuple[list[str], list[dict[str, Any]]]:
    错误: list[str] = []
    摘要: list[dict[str, Any]] = []
    if payload.get("schema_version") != 1:
        错误.append("审阅包schema_version必须为1")
    if payload.get("目标档位") != target:
        错误.append("审阅包目标档位与目标锁不一致")
    if payload.get("被审PDF_SHA256") != pdf_hash:
        错误.append("审阅包绑定的PDF不是当前PDF")
    起草者 = str(payload.get("起草者ID", "")).strip()
    if not 起草者:
        错误.append("审阅包缺少起草者ID")
    记录列表 = payload.get("审阅", [])
    if not isinstance(记录列表, list):
        return 错误 + ["审阅必须是列表"], 摘要

    要求 = 档位要求[target]
    契约人数 = payload.get("最少独立审阅人数")
    if 契约人数 is not None and (not isinstance(契约人数, int) or isinstance(契约人数, bool) or 契约人数 < 1):
        错误.append("最少独立审阅人数必须为正整数")
        契约人数 = None
    最少人数 = max(int(要求["人数"]), int(契约人数 or 0), int(minimum_reviewers or 0))
    if len(记录列表) < 最少人数:
        错误.append(f"{target}至少需要{最少人数}名独立审阅者")
    契约分数 = 数值(payload.get("最低单人综合分")) if "最低单人综合分" in payload else None
    if "最低单人综合分" in payload and (契约分数 is None or not 0 <= 契约分数 <= 100):
        错误.append("最低单人综合分必须在0到100之间")
        契约分数 = None
    最低综合分 = max(float(要求["轴门槛"]), float(契约分数 or 0), float(minimum_score or 0))
    附加角色 = payload.get("附加必需角色", [])
    if not isinstance(附加角色, list) or not all(isinstance(role, str) and role.strip() for role in 附加角色):
        错误.append("附加必需角色必须是非空字符串列表")
        附加角色 = []
    已见ID: set[str] = set()
    已见角色: set[str] = set()
    for 序号, 记录 in enumerate(记录列表, start=1):
        if not isinstance(记录, dict):
            错误.append(f"第{序号}条审阅不是对象")
            continue
        前缀 = f"审阅{序号}"
        审阅者 = str(记录.get("审阅者ID", "")).strip()
        类型 = str(记录.get("审阅者类型", "")).strip()
        角色 = str(记录.get("角色", "")).strip()
        if not 审阅者:
            错误.append(f"{前缀}缺少审阅者ID")
        elif 审阅者 in 已见ID:
            错误.append(f"审阅者ID重复：{审阅者}")
        已见ID.add(审阅者)
        if 审阅者 and 审阅者 == 起草者:
            错误.append(f"{前缀}由起草者自签")
        if 记录.get("起草者ID") != 起草者:
            错误.append(f"{前缀}记录的起草者ID与审阅包不一致")
        if 类型 not in 审阅者类型:
            错误.append(f"{前缀}审阅者类型无效：{类型!r}")
        if 类型 in {"无历史子代理", "独立模型"}:
            if 记录.get("上下文模式") != "无历史新上下文":
                错误.append(f"{前缀}模型审阅没有使用无历史新上下文")
            if not str(记录.get("任务ID", "")).strip():
                错误.append(f"{前缀}缺少独立模型任务ID")
        elif 类型 == "人类" and not str(记录.get("签核来源", "")).strip():
            错误.append(f"{前缀}缺少人类签核来源")
        if 记录.get("参与起草") is not False:
            错误.append(f"{前缀}未声明未参与起草")
        if 记录.get("接收作者诊断") is not False:
            错误.append(f"{前缀}接收了作者诊断或未明确隔离")
        if 记录.get("被审PDF_SHA256") != pdf_hash:
            错误.append(f"{前缀}绑定的PDF不是当前PDF")
        if not str(记录.get("审阅时间", "")).strip():
            错误.append(f"{前缀}缺少审阅时间")
        if not 角色:
            错误.append(f"{前缀}缺少角色")
        已见角色.add(角色)
        if 记录.get("结论") != "通过":
            错误.append(f"{前缀}结论不是通过：{记录.get('结论')!r}")
        硬失败 = 记录.get("硬失败")
        if not isinstance(硬失败, list):
            错误.append(f"{前缀}硬失败必须是列表")
        elif 硬失败:
            错误.append(f"{前缀}仍有硬失败：{硬失败}")
        if not str(记录.get("审阅摘要", "")).strip():
            错误.append(f"{前缀}缺少审阅摘要")
        发现 = 记录.get("发现")
        if not isinstance(发现, list):
            错误.append(f"{前缀}发现必须是列表")
        else:
            for finding_index, finding in enumerate(发现, start=1):
                if not isinstance(finding, dict) or any(not str(finding.get(key, "")).strip() for key in ("严重度", "位置", "证据", "建议")):
                    错误.append(f"{前缀}第{finding_index}条发现缺少严重度、位置、证据或建议")

        评分 = 记录.get("评分", {})
        if not isinstance(评分, dict):
            错误.append(f"{前缀}评分必须是对象")
            评分 = {}
        有效分: dict[str, float] = {}
        for 分项, 满分 in 分项满分.items():
            分数 = 数值(评分.get(分项))
            if 分数 is None or not 0 <= 分数 <= 满分:
                错误.append(f"{前缀}{分项}分数无效：{评分.get(分项)!r}")
                continue
            有效分[分项] = 分数
            if target in {"国奖目标", "O奖目标"} and 分数 < 0.7 * 满分:
                错误.append(f"{前缀}{分项}低于满分70%：{分数}/{满分}")
        A轴 = sum(有效分.get(f"A{i}", 0) for i in range(1, 7))
        B轴 = sum(有效分.get(f"B{i}", 0) for i in range(1, 7))
        if A轴 < 最低综合分:
            错误.append(f"{前缀}A轴{A轴:g}低于{最低综合分:g}")
        if B轴 < 最低综合分:
            错误.append(f"{前缀}B轴{B轴:g}低于{最低综合分:g}")
        摘要.append({"审阅者ID": 审阅者, "角色": 角色, "A轴": A轴, "B轴": B轴, "单人综合分": min(A轴, B轴)})

    缺角色 = (set(要求["角色"]) | set(附加角色)) - 已见角色
    if 缺角色:
        错误.append("缺少必须审阅角色：" + "、".join(sorted(缺角色)))
    if target == "O奖目标" and payload.get("官方O奖语料校准") is not True:
        错误.append("O奖目标缺少官方O奖语料校准")
    return 错误, 摘要


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--reviews", required=True, type=Path, help="独立审阅包JSON")
    parser.add_argument("--pdf", required=True, type=Path, help="当前候选PDF")
    parser.add_argument("--target-lock", required=True, type=Path, help="目标锁JSON")
    parser.add_argument("--report", required=True, type=Path, help="输出审阅门禁报告")
    parser.add_argument("--minimum-score", type=float, help="可选：覆盖档位的单人双轴最低分")
    parser.add_argument("--minimum-reviewers", type=int, help="可选：覆盖档位的最少独立审阅人数")
    args = parser.parse_args()

    lock = json.loads(args.target_lock.read_text(encoding="utf-8"))
    错误 = 检查目标锁(lock)
    target = str(lock.get("当前目标档位", ""))
    pdf_path = args.pdf.resolve()
    if not pdf_path.is_file():
        错误.append(f"PDF不存在：{pdf_path}")
        pdf_hash = ""
        摘要: list[dict[str, Any]] = []
    else:
        pdf_hash = sha256(pdf_path)
        reviews = json.loads(args.reviews.read_text(encoding="utf-8"))
        审阅错误, 摘要 = 检查审阅包(
            reviews,
            pdf_hash,
            target,
            minimum_score=args.minimum_score,
            minimum_reviewers=args.minimum_reviewers,
        )
        错误.extend(审阅错误)
    报告 = {
        "状态": "通过" if not 错误 else "失败",
        "门禁类型": "独立盲审",
        "目标档位": target,
        "PDF_SHA256": pdf_hash,
        "审阅摘要": 摘要,
        "错误": 错误,
    }
    args.report.parent.mkdir(parents=True, exist_ok=True)
    args.report.write_text(json.dumps(报告, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(报告, ensure_ascii=False, indent=2))
    return 1 if 错误 else 0


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    raise SystemExit(main())
