#!/usr/bin/env python3
"""检查中文竞赛摘要的任务覆盖、实现细节、数字预算和30秒盲测状态。"""

from __future__ import annotations

import argparse
import hashlib
import json
import re
import sys
from pathlib import Path
from typing import Any


实现细节模式 = {
    "散列": re.compile(r"SHA-?256|哈希|散列值", re.I),
    "内部路径": re.compile(r"(?:[A-Za-z]:[\\/]|generated[\\/]|output[\\/]|deliverables[\\/])", re.I),
    "数据文件名": re.compile(r"\b[^\s，。；]+\.(?:json|csv|xlsx|xls|py)\b", re.I),
    "程序索引": re.compile(r"零基索引|0-based", re.I),
}


def 取摘要(path: Path) -> str:
    text = path.read_text(encoding="utf-8-sig", errors="replace")
    if path.suffix.lower() == ".tex":
        text = "\n".join(re.sub(r"(?<!\\)%.*$", "", 行) for 行 in text.splitlines())
        match = re.search(r"\\begin\{abstract\}(.*?)\\end\{abstract\}", text, re.S)
        if not match:
            raise ValueError("LaTeX文件中没有abstract环境")
        text = match.group(1)
        text = re.sub(r"\\keywords\{.*?\}", "", text, flags=re.S)
        text = re.sub(r"\\(?:textbf|emph)\{([^{}]*)\}", r"\1", text)
        text = re.sub(r"\\[A-Za-z@]+(?:\[[^]]*\])?", " ", text)
        text = text.replace("{", "").replace("}", "")
    return text.strip()


def 读取任务(path: Path) -> list[dict[str, Any]]:
    payload = json.loads(path.read_text(encoding="utf-8"))
    tasks = payload.get("任务", payload if isinstance(payload, list) else [])
    if not isinstance(tasks, list) or not tasks:
        raise ValueError("任务JSON必须包含非空的‘任务’列表")
    return tasks


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def 检查盲测(path: Path | None, 摘要文件: Path, 任务数: int) -> tuple[bool, str]:
    if path is None:
        return False, "未提供30秒盲测记录"
    payload = json.loads(path.read_text(encoding="utf-8"))
    审阅者 = str(payload.get("审阅者ID", "")).strip()
    起草者 = str(payload.get("起草者ID", "")).strip()
    类型 = str(payload.get("审阅者类型", "")).strip()
    if not 审阅者:
        return False, "盲测记录缺少审阅者ID"
    if not 起草者 or 起草者 == 审阅者:
        return False, "盲测没有证明审阅者与起草者分离"
    if 类型 not in {"无历史子代理", "独立模型", "人类"}:
        return False, "盲测审阅者类型无效"
    if 类型 in {"无历史子代理", "独立模型"}:
        if payload.get("上下文模式") != "无历史新上下文":
            return False, "模型盲测没有使用无历史新上下文"
        if not str(payload.get("任务ID", "")).strip():
            return False, "模型盲测缺少独立任务ID"
    elif not str(payload.get("签核来源", "")).strip():
        return False, "人类盲测缺少签核来源"
    if not str(payload.get("审阅时间", "")).strip():
        return False, "盲测缺少审阅时间"
    if payload.get("参与起草") is not False or payload.get("接收作者诊断") is not False:
        return False, "盲测审阅者未与起草和作者诊断隔离"
    if payload.get("被审摘要_SHA256") != sha256(摘要文件):
        return False, "盲测记录绑定的不是当前摘要文件"
    if payload.get("任务答案提取完整") is not True:
        return False, "盲测未能提取全部任务答案"
    if payload.get("与证据一致") is not True:
        return False, "盲测提取结果与证据不一致"
    提取 = payload.get("提取结果")
    if not isinstance(提取, dict):
        return False, "盲测缺少实际提取结果"
    答案 = 提取.get("任务答案")
    if not isinstance(答案, list) or len([item for item in 答案 if str(item).strip()]) < 任务数:
        return False, "盲测没有逐项写出全部任务答案"
    for 字段 in ("主方法", "关键数", "验证或边界", "主贡献"):
        if not 提取.get(字段):
            return False, f"盲测提取结果缺少{字段}"
    return True, "30秒盲测通过"


def 审计(摘要: str, 任务: list[dict[str, Any]], 数字预算: int) -> tuple[list[str], list[str], dict[str, Any]]:
    错误: list[str] = []
    警告: list[str] = []
    覆盖: list[dict[str, Any]] = []

    for 项 in 任务:
        编号 = str(项.get("编号", "")).strip()
        关键词 = [str(x) for x in 项.get("答案关键词", []) if str(x).strip()]
        标签候选 = [f"问题{编号}", f"任务{编号}", f"针对问题{编号}", f"针对任务{编号}"] if 编号 else []
        有标签 = any(标签 in 摘要 for 标签 in 标签候选)
        有答案 = any(词 in 摘要 for 词 in 关键词) if 关键词 else False
        if not 编号:
            错误.append("任务记录缺少编号")
        if not 关键词:
            错误.append(f"任务{编号 or '?'}缺少答案关键词，无法做30秒覆盖检查")
        if not 有标签:
            错误.append(f"摘要未形成任务{编号}的可扫描标签")
        if 关键词 and not 有答案:
            错误.append(f"摘要未出现任务{编号}的任何答案关键词：{关键词}")
        覆盖.append({"编号": 编号, "有任务标签": 有标签, "有答案关键词": 有答案})

    for 名称, 模式 in 实现细节模式.items():
        命中 = 模式.findall(摘要)
        if 命中:
            错误.append(f"摘要包含{名称}实现细节：{命中[:3]}")

    数字数 = len(re.findall(r"(?<![A-Za-z])[-+]?\d+(?:\.\d+)?%?", 摘要))
    段落数 = len([段 for 段 in re.split(r"\n\s*\n", 摘要) if 段.strip()])
    if 数字数 > 数字预算:
        警告.append(f"摘要含{数字数}个数字标记，超过软预算{数字预算}；请确认每个数字都改变决策")
    if len(任务) > 1 and 段落数 < len(任务):
        警告.append(f"摘要仅{段落数}个段落，少于{len(任务)}个主要任务，可能不利于扫描")
    if len(摘要) < 150:
        警告.append("摘要过短，可能未覆盖方法、答案和验证")
    return 错误, 警告, {"字符数": len(摘要), "数字标记数": 数字数, "段落数": 段落数, "任务覆盖": 覆盖}


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--text", required=True, type=Path, help="摘要纯文本或LaTeX文件")
    parser.add_argument("--tasks", required=True, type=Path, help="任务及答案关键词JSON")
    parser.add_argument("--number-budget", type=int, default=12, help="核心数字软预算")
    parser.add_argument("--blind-review", type=Path, help="30秒盲测JSON")
    parser.add_argument("--report", type=Path)
    args = parser.parse_args()

    摘要 = 取摘要(args.text.resolve())
    任务 = 读取任务(args.tasks.resolve())
    错误, 警告, 指标 = 审计(摘要, 任务, args.number_budget)
    盲测通过, 盲测说明 = 检查盲测(
        args.blind_review.resolve() if args.blind_review else None,
        args.text.resolve(),
        len(任务),
    )
    if 错误:
        状态, 返回码 = "失败", 1
    elif not 盲测通过:
        状态, 返回码 = "需要30秒盲测", 2
    else:
        状态, 返回码 = "通过", 0
    报告 = {"状态": 状态, "错误": 错误, "警告": 警告, "自动指标": 指标, "盲测": 盲测说明}
    if args.report:
        args.report.parent.mkdir(parents=True, exist_ok=True)
        args.report.write_text(json.dumps(报告, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(报告, ensure_ascii=False, indent=2))
    return 返回码


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    raise SystemExit(main())
