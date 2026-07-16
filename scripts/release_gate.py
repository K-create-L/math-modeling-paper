#!/usr/bin/env python3
"""执行最终发布门禁：目标锁、状态、任务、方法、盲审、视觉、PDF与交付卫生。"""

from __future__ import annotations

import argparse
import hashlib
import json
import re
import sys
from pathlib import Path
from typing import Any

from evidence_manifest import check_manifest
from layout_audit import check_signoff, extract_pages
from project_state import 检查状态
from review_gate import 检查审阅包
from selection_and_leakage_audit import 审计 as 审计方法
from task_coverage import 检查任务, 读取任务
from target_lock import 检查目标锁


DISALLOWED_NAMES = {".env", "credentials.json", "secrets.json", "id_rsa", "id_ed25519"}
DIAGNOSTIC_SUFFIXES = {".log", ".aux", ".out", ".toc", ".synctex.gz", ".fls", ".fdb_latexmk"}


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def scan_delivery(root: Path, max_diagnostic_bytes: int) -> list[str]:
    errors: list[str] = []
    windows_absolute = re.compile(r"[A-Za-z]:\\(?:Users|Documents|Desktop)\\")
    for path in root.rglob("*"):
        if not path.is_file():
            continue
        if path.name.lower() in DISALLOWED_NAMES:
            errors.append(f"交付目录包含敏感文件名：{path}")
        suffix = "".join(path.suffixes[-2:]) if len(path.suffixes) >= 2 else path.suffix
        if suffix.lower() in DIAGNOSTIC_SUFFIXES and path.stat().st_size > max_diagnostic_bytes:
            errors.append(f"诊断文件过大：{path}（{path.stat().st_size}字节）")
        if path.suffix.lower() in {".tex", ".md", ".txt", ".json", ".csv", ".py"}:
            text = path.read_text(encoding="utf-8-sig", errors="replace")
            if windows_absolute.search(text):
                errors.append(f"交付文本疑似泄漏本机绝对路径：{path}")
    return errors


def 读取通过报告(path: Path, 名称: str, errors: list[str]) -> dict[str, Any]:
    if not path.is_file():
        errors.append(f"{名称}不存在：{path}")
        return {}
    payload = json.loads(path.read_text(encoding="utf-8"))
    if payload.get("状态") != "通过":
        errors.append(f"{名称}没有通过：{payload.get('状态')!r}")
    return payload


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--build-pdf", required=True, type=Path, help="构建目录中的PDF")
    parser.add_argument("--deliverable-pdf", required=True, type=Path, help="交付目录中的PDF")
    parser.add_argument("--manifest", required=True, type=Path, help="最终证据清单")
    parser.add_argument("--state", required=True, type=Path, help="规范项目状态源")
    parser.add_argument("--target-lock", required=True, type=Path, help="目标锁JSON")
    parser.add_argument("--task-matrix", required=True, type=Path, help="任务覆盖矩阵CSV")
    parser.add_argument("--task-report", required=True, type=Path, help="任务覆盖门禁报告")
    parser.add_argument("--method-protocol", required=True, type=Path, help="方法与泄漏协议JSON")
    parser.add_argument("--method-report", required=True, type=Path, help="方法硬门禁报告")
    parser.add_argument("--visual-signoff", required=True, type=Path, help="独立视觉签核原始记录")
    parser.add_argument("--layout-report", required=True, type=Path, help="独立视觉门禁报告")
    parser.add_argument("--review-bundle", required=True, type=Path, help="独立盲审原始记录")
    parser.add_argument("--review-report", required=True, type=Path, help="独立盲审门禁报告")
    parser.add_argument("--deliverables", required=True, type=Path, help="待交付目录")
    parser.add_argument("--max-diagnostic-mb", type=float, default=2.0)
    parser.add_argument("--report", required=True, type=Path, help="输出发布报告")
    args = parser.parse_args()

    paths = {
        "构建PDF": args.build_pdf.resolve(),
        "交付PDF": args.deliverable_pdf.resolve(),
        "证据清单": args.manifest.resolve(),
        "状态源": args.state.resolve(),
        "目标锁": args.target_lock.resolve(),
        "任务矩阵": args.task_matrix.resolve(),
        "方法协议": args.method_protocol.resolve(),
        "视觉签核": args.visual_signoff.resolve(),
        "审阅包": args.review_bundle.resolve(),
    }
    errors: list[str] = []
    checks: dict[str, Any] = {}
    for label, path in paths.items():
        if not path.is_file():
            errors.append(f"{label}不存在：{path}")

    build_hash = ""
    target = ""
    if not errors:
        build_hash = sha256(paths["构建PDF"])
        delivery_hash = sha256(paths["交付PDF"])
        checks["构建PDF_SHA256"] = build_hash
        checks["交付PDF_SHA256"] = delivery_hash
        if build_hash != delivery_hash:
            errors.append("构建PDF与交付PDF不是同一字节版本")
        if paths["证据清单"].stat().st_mtime < max(paths["构建PDF"].stat().st_mtime, paths["交付PDF"].stat().st_mtime):
            errors.append("证据清单早于最终PDF，可能是陈旧清单")
        errors.extend("证据清单：" + item for item in check_manifest(paths["证据清单"], None))

        lock = json.loads(paths["目标锁"].read_text(encoding="utf-8"))
        errors.extend(检查目标锁(lock))
        target = str(lock.get("当前目标档位", ""))
        state = json.loads(paths["状态源"].read_text(encoding="utf-8"))
        errors.extend(检查状态(state, True))
        if state.get("目标档位") != target:
            errors.append("状态源目标档位与目标锁不一致")

        要求国奖 = target in {"国奖目标", "O奖目标"}
        tasks = 读取任务(paths["任务矩阵"], 要求国奖)
        errors.extend(检查任务(tasks, True, 要求国奖))
        method_payload = json.loads(paths["方法协议"].read_text(encoding="utf-8"))
        方法错误, 方法警告 = 审计方法(method_payload)
        errors.extend(方法错误)
        errors.extend("方法严格门禁警告：" + item for item in 方法警告)
        review_payload = json.loads(paths["审阅包"].read_text(encoding="utf-8"))
        审阅错误, _ = 检查审阅包(review_payload, build_hash, target)
        errors.extend(审阅错误)
        page_count = len(extract_pages(paths["构建PDF"]))
        signed, signoff_message = check_signoff(paths["视觉签核"], paths["构建PDF"], page_count)
        checks["原始视觉签核"] = signoff_message
        if not signed:
            errors.append(signoff_message)

    task = 读取通过报告(args.task_report.resolve(), "任务覆盖报告", errors)
    method = 读取通过报告(args.method_report.resolve(), "方法硬门禁报告", errors)
    layout = 读取通过报告(args.layout_report.resolve(), "独立视觉报告", errors)
    review = 读取通过报告(args.review_report.resolve(), "独立盲审报告", errors)
    if build_hash:
        if layout.get("PDF_SHA256") != build_hash:
            errors.append("独立视觉报告未绑定当前PDF")
        if review.get("PDF_SHA256") != build_hash:
            errors.append("独立盲审报告未绑定当前PDF")
    if target and review.get("目标档位") != target:
        errors.append("独立盲审报告目标档位与目标锁不一致")
    if target in {"国奖目标", "O奖目标"} and task.get("国奖充分性门禁") is not True:
        errors.append("高等级目标的任务报告未执行国奖充分性门禁")
    if task.get("门禁类型") != "任务覆盖" or task.get("严格完成") is not True:
        errors.append("任务报告不是由严格任务覆盖门禁生成")
    if method.get("门禁类型") != "方法与泄漏" or method.get("严格模式") is not True:
        errors.append("方法报告不是由严格方法与泄漏门禁生成")
    if layout.get("门禁类型") != "独立视觉":
        errors.append("视觉报告不是由独立视觉门禁生成")
    if review.get("门禁类型") != "独立盲审":
        errors.append("审阅报告不是由独立盲审门禁生成")
    if task.get("任务矩阵_SHA256") != sha256(args.task_matrix.resolve()):
        errors.append("任务报告未绑定当前任务矩阵")
    if method.get("协议_SHA256") != sha256(args.method_protocol.resolve()):
        errors.append("方法报告未绑定当前方法协议")
    checks.update({
        "目标档位": target,
        "任务覆盖": task.get("状态"),
        "方法门禁": method.get("状态"),
        "独立视觉": layout.get("状态"),
        "独立盲审": review.get("状态"),
    })

    delivery_root = args.deliverables.resolve()
    if not delivery_root.is_dir():
        errors.append(f"交付目录不存在：{delivery_root}")
    else:
        errors.extend(scan_delivery(delivery_root, int(args.max_diagnostic_mb * 1024 * 1024)))
    report = {"状态": "通过" if not errors else "失败", "检查": checks, "错误": errors, "交付目录": str(delivery_root)}
    args.report.parent.mkdir(parents=True, exist_ok=True)
    args.report.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(report, ensure_ascii=False, indent=2))
    return 1 if errors else 0


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    raise SystemExit(main())
