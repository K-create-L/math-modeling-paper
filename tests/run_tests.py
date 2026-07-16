#!/usr/bin/env python3
"""运行数学建模论文Skill的结构、诚信、独立审阅与发布回归测试。"""

from __future__ import annotations

import csv
import hashlib
import json
import os
import shutil
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
SCRIPTS = ROOT / "scripts"
FIXTURES = Path(__file__).resolve().parent / "fixtures"


def run_script(name: str, *args: object) -> subprocess.CompletedProcess[str]:
    command = [sys.executable, "-X", "utf8", str(SCRIPTS / name), *map(str, args)]
    return subprocess.run(command, capture_output=True, text=True, encoding="utf-8", errors="replace")


def write_json(path: Path, payload: object) -> None:
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def file_hash(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def valid_lock() -> dict[str, object]:
    return {
        "schema_version": 1,
        "初始目标档位": "国奖目标",
        "当前目标档位": "国奖目标",
        "初始设置者": "技能默认",
        "锁定": True,
        "变更记录": [],
    }


def full_scores() -> dict[str, int]:
    return {
        "A1": 15, "A2": 15, "A3": 20, "A4": 20, "A5": 15, "A6": 15,
        "B1": 20, "B2": 15, "B3": 20, "B4": 20, "B5": 15, "B6": 10,
    }


def review_record(reviewer: str, role: str, pdf_hash: str, author: str = "author-agent") -> dict[str, object]:
    return {
        "审阅者ID": reviewer,
        "起草者ID": author,
        "审阅者类型": "无历史子代理",
        "角色": role,
        "上下文模式": "无历史新上下文",
        "任务ID": f"task-{reviewer}",
        "参与起草": False,
        "接收作者诊断": False,
        "被审PDF_SHA256": pdf_hash,
        "审阅时间": "2026-07-14T12:00:00+08:00",
        "审阅摘要": "已按量表独立核对题意、方法、证据和呈现。",
        "评分": full_scores(),
        "硬失败": [],
        "发现": [],
        "结论": "通过",
    }


def make_pdf(path: Path) -> None:
    from reportlab.pdfgen import canvas

    document = canvas.Canvas(str(path))
    document.drawString(72, 770, "Independent review test paper")
    document.showPage()
    document.save()


def write_award_tasks(path: Path, valid: bool = True) -> None:
    fields = [
        "任务编号", "题目动词", "方法", "结果", "图表", "验证", "结论", "交付物", "状态",
        "答案等级", "核心难点", "充分性证据", "致命限制", "独立方法审阅",
    ]
    with path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=fields)
        writer.writeheader()
        for number in (1, 2):
            writer.writerow({
                "任务编号": str(number), "题目动词": "建立模型", "方法": "约束模型", "结果": f"结果{number}",
                "图表": f"图{number}", "验证": "独立扰动验证", "结论": f"结论{number}", "交付物": "结果表", "状态": "通过",
                "答案等级": "已验证" if valid else "探索性", "核心难点": "部分可识别",
                "充分性证据": "区间覆盖与压力测试", "致命限制": "无", "独立方法审阅": "通过",
            })


def write_method_protocol(path: Path) -> None:
    write_json(path, {
        "预处理": [{
            "名称": "固定单位换算", "作用域": "全局固定", "使用外层测试统计量": False,
            "依赖目标": False, "依赖未来信息": False,
        }],
        "候选选择": [{
            "名称": "模型选择", "使用外层测试": False, "选择层级": "外层训练内",
            "候选范围": ["基线", "主模型"],
        }],
        "重采样检验": [],
        "极值主张": [],
    })


class 门禁回归测试(unittest.TestCase):
    def test_干净指标合同通过(self) -> None:
        result = run_script("metric_contract.py", "--contract", FIXTURES / "clean/metric_contract.json")
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)

    def test_板凳龙型选择泄漏被拦截(self) -> None:
        result = run_script("selection_and_leakage_audit.py", "--protocol", FIXTURES / "bench-dragon/protocol_expected_fail.json", "--strict")
        self.assertEqual(result.returncode, 1, result.stdout + result.stderr)
        self.assertIn("外层测试", result.stdout)
        self.assertIn("全流程", result.stdout)

    def test_葡萄酒型泄漏被拦截(self) -> None:
        result = run_script("selection_and_leakage_audit.py", "--protocol", FIXTURES / "wine/protocol_expected_fail.json", "--strict")
        self.assertEqual(result.returncode, 1, result.stdout + result.stderr)
        self.assertIn("Hampel", result.stdout)

    def test_任务闭环正反例(self) -> None:
        clean = run_script("task_coverage.py", "--matrix", FIXTURES / "clean/tasks.csv", "--require-passed")
        bad = run_script("task_coverage.py", "--matrix", FIXTURES / "wine/tasks_expected_fail.csv", "--require-passed")
        self.assertEqual(clean.returncode, 0, clean.stdout + clean.stderr)
        self.assertEqual(bad.returncode, 1, bad.stdout + bad.stderr)
        self.assertIn("任务4", bad.stdout)

    def test_探索性答案不能通过国奖充分性门禁(self) -> None:
        with tempfile.TemporaryDirectory() as raw:
            matrix = Path(raw) / "tasks.csv"
            write_award_tasks(matrix, valid=False)
            result = run_script("task_coverage.py", "--matrix", matrix, "--require-passed", "--award-readiness")
            self.assertEqual(result.returncode, 1, result.stdout + result.stderr)
            self.assertIn("答案等级不足", result.stdout)

    def test_摘要拒绝自填布尔值并接受隔离盲测(self) -> None:
        base = ("--text", FIXTURES / "clean/abstract.txt", "--tasks", FIXTURES / "clean/abstract_tasks.json")
        missing = run_script("abstract_audit.py", *base)
        self.assertEqual(missing.returncode, 2, missing.stdout + missing.stderr)
        with tempfile.TemporaryDirectory() as raw:
            root = Path(raw)
            legacy = root / "legacy.json"
            write_json(legacy, {"审阅者": "自填审阅者", "任务答案提取完整": True, "与证据一致": True})
            rejected = run_script("abstract_audit.py", *base, "--blind-review", legacy)
            self.assertEqual(rejected.returncode, 2, rejected.stdout + rejected.stderr)
            valid = root / "review.json"
            write_json(valid, {
                "审阅者ID": "fresh-reviewer", "起草者ID": "author-agent", "审阅者类型": "无历史子代理",
                "上下文模式": "无历史新上下文", "任务ID": "abstract-review-task", "参与起草": False,
                "接收作者诊断": False, "审阅时间": "2026-07-14T12:00:00+08:00",
                "被审摘要_SHA256": file_hash(FIXTURES / "clean/abstract.txt"),
                "任务答案提取完整": True, "与证据一致": True,
                "提取结果": {
                    "任务答案": ["最小间距12.4厘米", "速度0.82米每秒"], "主方法": "递推与优化",
                    "关键数": [12.4, 0.82], "验证或边界": "独立复核", "主贡献": "约束下的可复现方案",
                },
            })
            accepted = run_script("abstract_audit.py", *base, "--blind-review", valid)
            self.assertEqual(accepted.returncode, 0, accepted.stdout + accepted.stderr)

    def test_图形意图通过(self) -> None:
        result = run_script("figure_intent_audit.py", "--intents", FIXTURES / "clean/figure_intents.csv", "--require-passed", "--strict")
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)

    def test_证据清单回提与哈希复核(self) -> None:
        with tempfile.TemporaryDirectory() as raw:
            root = Path(raw)
            manifest = self._build_manifest(root)
            checked = run_script("evidence_manifest.py", "check", "--manifest", manifest)
            self.assertEqual(checked.returncode, 0, checked.stdout + checked.stderr)
            (root / "result.json").write_text("{}", encoding="utf-8")
            stale = run_script("evidence_manifest.py", "check", "--manifest", manifest)
            self.assertEqual(stale.returncode, 1, stale.stdout + stale.stderr)

    def test_目标档位变更必须有用户授权(self) -> None:
        with tempfile.TemporaryDirectory() as raw:
            root = Path(raw)
            lock = valid_lock()
            lock["当前目标档位"] = "合规交付"
            lock["变更记录"] = [{
                "从": "国奖目标", "到": "合规交付", "授权者": "代理",
                "授权依据": "材料不足", "授权时间": "2026-07-14T12:00:00+08:00",
            }]
            path = root / "lock.json"
            write_json(path, lock)
            rejected = run_script("target_lock.py", "--lock", path)
            self.assertEqual(rejected.returncode, 1, rejected.stdout + rejected.stderr)
            lock["变更记录"][0]["授权者"] = "用户"
            lock["变更记录"][0]["授权依据"] = "用户原话：将目标改为合规交付"
            write_json(path, lock)
            accepted = run_script("target_lock.py", "--lock", path)
            self.assertEqual(accepted.returncode, 0, accepted.stdout + accepted.stderr)

    def test_状态源拒绝旧schema(self) -> None:
        with tempfile.TemporaryDirectory() as raw:
            path = Path(raw) / "legacy.json"
            write_json(path, {"总体状态": "完成", "任务": [{"编号": "1", "状态": "完成"}]})
            result = run_script("project_state.py", "--state", path, "--require-complete")
            self.assertEqual(result.returncode, 1, result.stdout + result.stderr)
            self.assertIn("schema_version", result.stdout)
            self.assertIn("总体状态", result.stdout)

    def test_审阅门禁拒绝自签并接受两名无历史审阅者(self) -> None:
        with tempfile.TemporaryDirectory() as raw:
            root = Path(raw)
            pdf = root / "paper.pdf"
            make_pdf(pdf)
            pdf_hash = file_hash(pdf)
            lock_path = root / "lock.json"
            write_json(lock_path, valid_lock())
            reviews = root / "reviews.json"
            bad = {
                "schema_version": 1, "目标档位": "国奖目标", "起草者ID": "author-agent",
                "被审PDF_SHA256": pdf_hash,
                "审阅": [review_record("author-agent", "方法与证据", pdf_hash), review_record("reviewer-b", "评委沟通与视觉", pdf_hash)],
            }
            write_json(reviews, bad)
            report = root / "review-report.json"
            rejected = run_script("review_gate.py", "--reviews", reviews, "--pdf", pdf, "--target-lock", lock_path, "--report", report)
            self.assertEqual(rejected.returncode, 1, rejected.stdout + rejected.stderr)
            self.assertIn("自签", rejected.stdout)
            bad["审阅"][0] = review_record("reviewer-a", "方法与证据", pdf_hash)
            write_json(reviews, bad)
            accepted = run_script("review_gate.py", "--reviews", reviews, "--pdf", pdf, "--target-lock", lock_path, "--report", report)
            self.assertEqual(accepted.returncode, 0, accepted.stdout + accepted.stderr)
            pdf.write_bytes(pdf.read_bytes() + b"\n")
            stale = run_script("review_gate.py", "--reviews", reviews, "--pdf", pdf, "--target-lock", lock_path, "--report", report)
            self.assertEqual(stale.returncode, 1, stale.stdout + stale.stderr)
            self.assertIn("当前PDF", stale.stdout)

    def test_发布门禁复核原始证据并识别陈旧清单(self) -> None:
        with tempfile.TemporaryDirectory() as raw:
            root = Path(raw)
            delivery = root / "delivery"
            delivery.mkdir()
            build_pdf = root / "build.pdf"
            delivery_pdf = delivery / "paper.pdf"
            make_pdf(build_pdf)
            shutil.copyfile(build_pdf, delivery_pdf)
            pdf_hash = file_hash(build_pdf)

            lock = root / "target-lock.json"
            write_json(lock, valid_lock())
            state = root / "state.json"
            state.write_text((FIXTURES / "clean/state.json").read_text(encoding="utf-8"), encoding="utf-8")
            task_matrix = root / "tasks.csv"
            write_award_tasks(task_matrix, valid=True)
            task_report = root / "task-report.json"
            task_result = run_script("task_coverage.py", "--matrix", task_matrix, "--require-passed", "--award-readiness", "--report", task_report)
            self.assertEqual(task_result.returncode, 0, task_result.stdout + task_result.stderr)
            method_protocol = root / "method.json"
            write_method_protocol(method_protocol)
            method_report = root / "method-report.json"
            method_result = run_script("selection_and_leakage_audit.py", "--protocol", method_protocol, "--strict", "--report", method_report)
            self.assertEqual(method_result.returncode, 0, method_result.stdout + method_result.stderr)

            visual = root / "visual.json"
            write_json(visual, {
                "审查者ID": "visual-reviewer", "起草者ID": "author-agent", "审阅者类型": "无历史子代理",
                "上下文模式": "无历史新上下文", "任务ID": "visual-task", "参与排版": False,
                "接收作者诊断": False, "审查时间": "2026-07-14T12:00:00+08:00",
                "被审PDF_SHA256": pdf_hash, "PDF页数": 1, "逐页检查": [1],
                "摘要与前三页检查": {"摘要": "答案可提取", "前三页": "主线清楚"},
                "页码检查": True, "遗留限制": [], "结论": "通过",
            })
            layout_report = root / "layout-report.json"
            layout_result = run_script("layout_audit.py", "--pdf", build_pdf, "--visual-signoff", visual, "--report", layout_report)
            self.assertEqual(layout_result.returncode, 0, layout_result.stdout + layout_result.stderr)

            bundle = root / "reviews.json"
            write_json(bundle, {
                "schema_version": 1, "目标档位": "国奖目标", "起草者ID": "author-agent",
                "被审PDF_SHA256": pdf_hash,
                "审阅": [review_record("reviewer-a", "方法与证据", pdf_hash), review_record("reviewer-b", "评委沟通与视觉", pdf_hash)],
            })
            review_report = root / "review-report.json"
            review_result = run_script("review_gate.py", "--reviews", bundle, "--pdf", build_pdf, "--target-lock", lock, "--report", review_report)
            self.assertEqual(review_result.returncode, 0, review_result.stdout + review_result.stderr)

            manifest = self._build_manifest(root)
            report = root / "release.json"
            command = (
                "--build-pdf", build_pdf, "--deliverable-pdf", delivery_pdf, "--manifest", manifest,
                "--state", state, "--target-lock", lock, "--task-matrix", task_matrix, "--task-report", task_report,
                "--method-protocol", method_protocol, "--method-report", method_report,
                "--visual-signoff", visual, "--layout-report", layout_report,
                "--review-bundle", bundle, "--review-report", review_report,
                "--deliverables", delivery, "--report", report,
            )
            passed = run_script("release_gate.py", *command)
            self.assertEqual(passed.returncode, 0, passed.stdout + passed.stderr)
            old = time.time() - 100
            os.utime(manifest, (old, old))
            failed = run_script("release_gate.py", *command)
            self.assertEqual(failed.returncode, 1, failed.stdout + failed.stderr)
            self.assertIn("陈旧", failed.stdout)

    def _build_manifest(self, root: Path) -> Path:
        (root / "problem.pdf").write_bytes(b"problem")
        (root / "data.csv").write_text("x\n1\n", encoding="utf-8")
        (root / "solver.py").write_text("print('ok')\n", encoding="utf-8")
        (root / "result.json").write_text(json.dumps({"q1": {"value": 12.4}}, ensure_ascii=False), encoding="utf-8")
        claims = root / "claims.csv"
        fields = ["主张编号", "论文位置", "主张文本", "报告值", "单位", "方向", "分母", "基线", "容差", "题面来源", "题面页码", "题号", "源数据", "生成器", "参数", "输出产物", "提取器", "核验状态"]
        with claims.open("w", encoding="utf-8", newline="") as handle:
            writer = csv.DictWriter(handle, fieldnames=fields)
            writer.writeheader()
            writer.writerow({
                "主张编号": "C1", "论文位置": "摘要", "主张文本": "最小间距", "报告值": "12.4", "单位": "厘米",
                "方向": "越大越安全", "分母": "不适用", "基线": "阈值10厘米", "容差": "1e-9", "题面来源": "problem.pdf",
                "题面页码": "2", "题号": "1", "源数据": "data.csv", "生成器": "solver.py", "参数": "默认",
                "输出产物": "result.json", "提取器": json.dumps({"类型": "json键", "文件": "result.json", "键": "q1.value"}, ensure_ascii=False),
                "核验状态": "已核验",
            })
        manifest = root / "manifest.json"
        built = run_script("evidence_manifest.py", "build", "--claims", claims, "--project-root", root, "--output", manifest, "--require-verified")
        self.assertEqual(built.returncode, 0, built.stdout + built.stderr)
        return manifest


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    unittest.main(verbosity=2)
