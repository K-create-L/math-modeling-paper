#!/usr/bin/env python3
"""建立并复核论文证据清单，覆盖题面语义、文件哈希与结果回提。"""

from __future__ import annotations

import argparse
import csv
import hashlib
import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Any


CHINESE_COLUMNS = {
    "主张编号": "claim_id",
    "论文位置": "manuscript_location",
    "主张文本": "claim_text",
    "报告值": "value",
    "单位": "unit",
    "方向": "direction",
    "分母": "denominator",
    "基线": "baseline",
    "容差": "tolerance",
    "题面来源": "problem_source",
    "题面页码": "problem_page",
    "题号": "problem_question",
    "源数据": "source_data",
    "生成器": "generator",
    "参数": "parameters",
    "输出产物": "output_artifact",
    "提取器": "extractor",
    "核验状态": "verification_status",
}
REQUIRED_CANONICAL = tuple(CHINESE_COLUMNS.values())
OLD_REQUIRED = (
    "claim_id", "manuscript_location", "claim_text", "value", "unit",
    "source_data", "generator", "parameters", "output_artifact",
    "verification_status",
)
PATH_FIELDS = ("problem_source", "source_data", "generator", "output_artifact")
VALID_STATUSES = {"已核验", "待核验", "核验失败", "verified", "pending", "failed"}
VERIFIED_STATUSES = {"已核验", "verified"}


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for block in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def split_paths(value: str) -> list[str]:
    return [item.strip() for item in value.split(";") if item.strip()]


def resolve_project_path(project_root: Path, raw_path: str, allow_external: bool) -> Path:
    candidate = Path(raw_path)
    resolved = candidate.resolve() if candidate.is_absolute() else (project_root / candidate).resolve()
    if not allow_external:
        try:
            resolved.relative_to(project_root)
        except ValueError as exc:
            raise ValueError(f"路径越出项目根目录：{raw_path}") from exc
    return resolved


def path_record(project_root: Path, raw_path: str, allow_external: bool) -> dict[str, Any]:
    resolved = resolve_project_path(project_root, raw_path, allow_external)
    exists = resolved.is_file()
    try:
        display_path = resolved.relative_to(project_root).as_posix()
    except ValueError:
        display_path = str(resolved)
    record: dict[str, Any] = {"路径": display_path, "存在": exists}
    if exists:
        record.update({"字节数": resolved.stat().st_size, "SHA256": sha256_file(resolved)})
    return record


def load_claims(csv_path: Path) -> list[dict[str, str]]:
    with csv_path.open("r", encoding="utf-8-sig", newline="") as handle:
        reader = csv.DictReader(handle)
        fields = reader.fieldnames or []
        if all(name in fields for name in CHINESE_COLUMNS):
            mapping = CHINESE_COLUMNS
        elif all(name in fields for name in OLD_REQUIRED):
            mapping = {name: name for name in fields}
        else:
            missing = [name for name in CHINESE_COLUMNS if name not in fields]
            raise ValueError("缺少中文列：" + "、".join(missing))
        rows: list[dict[str, str]] = []
        for raw in reader:
            canonical = {name: "" for name in REQUIRED_CANONICAL}
            for source_name, target_name in mapping.items():
                canonical[target_name] = (raw.get(source_name) or "").strip()
            rows.append(canonical)
        return rows


def nested_get(payload: Any, key_path: str) -> Any:
    current = payload
    for part in key_path.split("."):
        current = current[int(part)] if isinstance(current, list) else current[part]
    return current


def extract_value(spec_text: str, project_root: Path, allow_external: bool) -> tuple[Any, str]:
    """提取器是 JSON：支持 json键、csv单元和文本正则三种形式。"""
    spec = json.loads(spec_text)
    file_path = resolve_project_path(project_root, str(spec["文件"]), allow_external)
    kind = spec.get("类型")
    if kind == "json键":
        payload = json.loads(file_path.read_text(encoding="utf-8"))
        return nested_get(payload, str(spec["键"])), str(file_path)
    if kind == "csv单元":
        with file_path.open("r", encoding="utf-8-sig", newline="") as handle:
            rows = list(csv.DictReader(handle))
        return rows[int(spec.get("行", 0))][str(spec["列"])], str(file_path)
    if kind == "文本正则":
        import re
        match = re.search(str(spec["模式"]), file_path.read_text(encoding="utf-8"))
        if not match:
            raise ValueError("文本正则未匹配")
        return match.group(int(spec.get("组", 1))), str(file_path)
    raise ValueError(f"未知提取器类型：{kind}")


def values_match(reported: str, extracted: Any, tolerance_text: str) -> bool:
    try:
        tolerance = float(tolerance_text or 0)
        return abs(float(reported) - float(extracted)) <= tolerance
    except (TypeError, ValueError):
        return str(reported).strip() == str(extracted).strip()


def build_manifest(claims_csv: Path, project_root: Path, allow_external: bool) -> tuple[dict[str, Any], list[str]]:
    rows = load_claims(claims_csv)
    errors: list[str] = []
    seen: set[str] = set()
    claims: list[dict[str, Any]] = []

    for row_number, row in enumerate(rows, start=2):
        claim_id = row["claim_id"]
        if not claim_id:
            errors.append(f"第 {row_number} 行：主张编号为空")
        elif claim_id in seen:
            errors.append(f"第 {row_number} 行：主张编号重复：{claim_id}")
        seen.add(claim_id)

        status = row["verification_status"]
        if status not in VALID_STATUSES:
            errors.append(f"第 {row_number} 行：核验状态无效：{status!r}")
        for semantic in ("problem_source", "problem_page", "problem_question"):
            if not row[semantic]:
                errors.append(f"第 {row_number} 行：缺少题面语义字段 {semantic}")

        artifacts: dict[str, list[dict[str, Any]]] = {}
        for field in PATH_FIELDS:
            artifacts[field] = []
            for raw_path in split_paths(row[field]):
                try:
                    record = path_record(project_root, raw_path, allow_external)
                except ValueError as exc:
                    errors.append(f"第 {row_number} 行 {field}：{exc}")
                    continue
                artifacts[field].append(record)
                if not record["存在"]:
                    errors.append(f"第 {row_number} 行 {field}：文件不存在：{raw_path}")
            if not artifacts[field]:
                errors.append(f"第 {row_number} 行：{field} 为空")

        extraction: dict[str, Any] | None = None
        if row["extractor"]:
            try:
                extracted, source = extract_value(row["extractor"], project_root, allow_external)
                matched = values_match(row["value"], extracted, row["tolerance"])
                extraction = {"来源": source, "提取值": extracted, "与报告值一致": matched}
                if not matched:
                    errors.append(f"第 {row_number} 行：回提值 {extracted!r} 与报告值 {row['value']!r} 不一致")
            except Exception as exc:  # 将格式、文件和解析错误统一写入审计报告
                extraction = {"错误": str(exc), "与报告值一致": False}
                errors.append(f"第 {row_number} 行：提取器失败：{exc}")
        else:
            errors.append(f"第 {row_number} 行：缺少结果提取器，无法证明报告值来自产物")

        claims.append({
            "主张编号": claim_id,
            "论文位置": row["manuscript_location"],
            "主张文本": row["claim_text"],
            "报告值": row["value"],
            "单位": row["unit"],
            "方向": row["direction"],
            "分母": row["denominator"],
            "基线": row["baseline"],
            "容差": row["tolerance"],
            "题面定位": {"来源": row["problem_source"], "页码": row["problem_page"], "题号": row["problem_question"]},
            "参数": row["parameters"],
            "核验状态": status,
            "文件证据": artifacts,
            "结果回提": extraction,
        })

    manifest = {
        "模式版本": 2,
        "生成时间_UTC": datetime.now(timezone.utc).isoformat(),
        "项目根目录": str(project_root),
        "来源主张表": str(claims_csv),
        "主张": claims,
        "摘要": {
            "主张数": len(claims),
            "已核验": sum(item["核验状态"] in VERIFIED_STATUSES for item in claims),
            "待核验": sum(item["核验状态"] in {"待核验", "pending"} for item in claims),
            "核验失败": sum(item["核验状态"] in {"核验失败", "failed"} for item in claims),
            "构建错误数": len(errors),
        },
        "错误": errors,
    }
    return manifest, errors


def check_manifest(manifest_path: Path, project_root: Path | None) -> list[str]:
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    root = project_root.resolve() if project_root else Path(manifest["项目根目录"]).resolve()
    errors: list[str] = []
    seen: set[str] = set()
    for claim in manifest.get("主张", []):
        claim_id = claim.get("主张编号", "")
        if not claim_id or claim_id in seen:
            errors.append(f"主张编号无效或重复：{claim_id!r}")
        seen.add(claim_id)
        if claim.get("核验状态") not in VERIFIED_STATUSES:
            errors.append(f"主张 {claim_id}：尚未核验")
        if not claim.get("结果回提", {}).get("与报告值一致"):
            errors.append(f"主张 {claim_id}：结果回提未通过")
        for field in PATH_FIELDS:
            records = claim.get("文件证据", {}).get(field, [])
            if not records:
                errors.append(f"主张 {claim_id}：缺少 {field} 文件记录")
            for record in records:
                path = Path(record["路径"])
                resolved = path if path.is_absolute() else root / path
                if not resolved.is_file():
                    errors.append(f"主张 {claim_id}：文件不存在：{record['路径']}")
                elif record.get("SHA256") != sha256_file(resolved):
                    errors.append(f"主张 {claim_id}：文件哈希已变化：{record['路径']}")
    return errors


def write_json(path: Path, payload: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description=__doc__)
    subparsers = parser.add_subparsers(dest="command", required=True)
    build = subparsers.add_parser("build", help="从中文主张表建立证据清单。")
    build.add_argument("--claims", required=True, type=Path, help="UTF-8 CSV 主张表。")
    build.add_argument("--project-root", required=True, type=Path, help="项目根目录。")
    build.add_argument("--output", required=True, type=Path, help="输出 JSON。")
    build.add_argument("--allow-external", action="store_true", help="允许引用项目目录外文件。")
    build.add_argument("--require-verified", action="store_true", help="要求所有主张均已核验。")
    check = subparsers.add_parser("check", help="重新核对路径、哈希、状态与结果回提。")
    check.add_argument("--manifest", required=True, type=Path, help="证据清单 JSON。")
    check.add_argument("--project-root", type=Path, help="覆盖清单中的项目根目录。")
    return parser


def main() -> int:
    args = build_parser().parse_args()
    if args.command == "build":
        manifest, errors = build_manifest(args.claims.resolve(), args.project_root.resolve(), args.allow_external)
        if args.require_verified:
            for claim in manifest["主张"]:
                if claim["核验状态"] not in VERIFIED_STATUSES:
                    errors.append(f"主张 {claim['主张编号']}：未达到已核验状态")
        manifest["摘要"]["构建错误数"] = len(errors)
        manifest["错误"] = errors
        write_json(args.output.resolve(), manifest)
        print(json.dumps(manifest["摘要"], ensure_ascii=False))
        return 1 if errors else 0
    errors = check_manifest(args.manifest.resolve(), args.project_root)
    print(json.dumps({"清单": str(args.manifest), "错误": errors}, ensure_ascii=False, indent=2))
    return 1 if errors else 0


if __name__ == "__main__":
    raise SystemExit(main())
