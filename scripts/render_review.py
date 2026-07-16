#!/usr/bin/env python3
"""将 PDF 全页渲染为 PNG，并生成“仍需人工视觉审查”的预检报告。"""

from __future__ import annotations

import argparse
import json
import re
import shutil
import subprocess
from pathlib import Path
from typing import Any


def find_tool(name: str) -> str:
    path = shutil.which(name)
    if not path:
        raise RuntimeError(f"系统 PATH 中找不到必需程序：{name}")
    return path


def run_command(command: list[str]) -> str:
    completed = subprocess.run(command, check=False, capture_output=True, text=True, encoding="utf-8", errors="replace")
    if completed.returncode:
        raise RuntimeError(f"命令失败（{completed.returncode}）：{' '.join(command)}\n{completed.stderr}")
    return completed.stdout


def parse_pdfinfo(text: str) -> dict[str, str]:
    info: dict[str, str] = {}
    for line in text.splitlines():
        if ":" in line:
            key, value = line.split(":", 1)
            info[key.strip()] = value.strip()
    return info


def page_metrics(image_path: Path) -> dict[str, Any]:
    try:
        from PIL import Image, ImageChops, ImageStat
    except ImportError:
        return {"图片": image_path.name, "度量状态": "未安装 Pillow"}
    with Image.open(image_path) as image:
        rgb = image.convert("RGB")
        width, height = rgb.size
        difference = ImageChops.difference(rgb, Image.new("RGB", rgb.size, "white")).convert("L")
        mean_difference = ImageStat.Stat(difference).mean[0]
        border = max(2, int(min(width, height) * 0.015))
        bands = (
            difference.crop((0, 0, width, border)), difference.crop((0, height - border, width, height)),
            difference.crop((0, 0, border, height)), difference.crop((width - border, 0, width, height)),
        )
        edge_mean = max(ImageStat.Stat(band).mean[0] for band in bands)
        flags: list[str] = []
        if mean_difference < 0.35:
            flags.append("疑似空白页")
        if edge_mean > 3.0:
            flags.append("内容靠近页边界")
        return {
            "图片": image_path.name, "宽度像素": width, "高度像素": height,
            "平均墨迹信号": round(mean_difference, 4), "最大边缘墨迹信号": round(edge_mean, 4), "候选问题": flags,
        }


def make_contact_sheet(images: list[Path], output: Path) -> str | None:
    try:
        from PIL import Image, ImageDraw
    except ImportError:
        return None
    opened = [Image.open(path).convert("RGB") for path in images]
    try:
        thumb_width = 360
        thumbs: list[Image.Image] = []
        for image in opened:
            height = max(1, int(image.height * thumb_width / image.width))
            copy = image.resize((thumb_width, height))
            canvas = Image.new("RGB", (thumb_width + 20, height + 44), "white")
            canvas.paste(copy, (10, 34))
            thumbs.append(canvas)
        columns = 3
        cell_width = max(item.width for item in thumbs)
        cell_height = max(item.height for item in thumbs)
        rows = (len(thumbs) + columns - 1) // columns
        sheet = Image.new("RGB", (columns * cell_width, rows * cell_height), (235, 235, 235))
        draw = ImageDraw.Draw(sheet)
        for index, item in enumerate(thumbs):
            x, y = (index % columns) * cell_width, (index // columns) * cell_height
            sheet.paste(item, (x, y))
            draw.text((x + 12, y + 10), f"Page {index + 1}", fill="black")
        sheet.save(output)
        return str(output)
    finally:
        for image in opened:
            image.close()


def render_with_pymupdf(pdf_path: Path, output_dir: Path, dpi: int) -> tuple[dict[str, str], list[Path]]:
    try:
        import fitz
    except ImportError as exc:
        raise RuntimeError("Poppler 不可用，且未安装 PyMuPDF") from exc
    scale = dpi / 72.0
    generated: list[Path] = []
    with fitz.open(pdf_path) as document:
        info = {"Pages": str(len(document)), "Renderer": "PyMuPDF"}
        for index, page in enumerate(document, start=1):
            target = output_dir / f"page-{index:03d}.png"
            page.get_pixmap(matrix=fitz.Matrix(scale, scale), alpha=False).save(target)
            generated.append(target)
    return info, generated


def render(pdf_path: Path, output_dir: Path, dpi: int, overwrite: bool) -> dict[str, Any]:
    output_dir.mkdir(parents=True, exist_ok=True)
    existing = list(output_dir.glob("page-*.png")) + list(output_dir.glob("rendered-*.png"))
    if existing and not overwrite:
        raise RuntimeError(f"渲染目录已有页面：{output_dir}；如需覆盖请使用 --overwrite")
    for path in existing:
        path.unlink()
    renderer = "poppler"
    fallback_reason: str | None = None
    try:
        info = parse_pdfinfo(run_command([find_tool("pdfinfo"), str(pdf_path)]))
        prefix = output_dir / "rendered"
        run_command([find_tool("pdftoppm"), "-png", "-r", str(dpi), str(pdf_path), str(prefix)])
        generated = sorted(output_dir.glob("rendered-*.png"), key=lambda path: int(re.search(r"(\d+)$", path.stem).group(1)))
        targets: list[Path] = []
        for index, source in enumerate(generated, start=1):
            target = output_dir / f"page-{index:03d}.png"
            source.replace(target)
            targets.append(target)
    except RuntimeError as exc:
        fallback_reason = str(exc)
        renderer = "pymupdf"
        for path in list(output_dir.glob("rendered-*.png")) + list(output_dir.glob("page-*.png")):
            path.unlink()
        info, targets = render_with_pymupdf(pdf_path, output_dir, dpi)
    pages = []
    for index, target in enumerate(targets, start=1):
        metrics = page_metrics(target)
        metrics["页码"] = index
        pages.append(metrics)
    expected_pages = int(info.get("Pages", "0") or 0)
    if expected_pages and expected_pages != len(pages):
        raise RuntimeError(f"实际渲染 {len(pages)} 页，但 PDF 信息报告 {expected_pages} 页")
    contact_sheet = make_contact_sheet(targets, output_dir / "全页缩略图.png")
    return {
        "状态": "已渲染_需要人工视觉审查",
        "PDF": str(pdf_path), "DPI": dpi, "PDF信息": info,
        "渲染器": renderer, "渲染器回退原因": fallback_reason,
        "渲染页数": len(pages), "全页缩略图": contact_sheet,
        "页面": pages, "需要人工视觉审查": True,
        "声明": "渲染成功不等于排版通过；必须逐页检查摘要、前三页、分页、图表可读性与页码。",
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--pdf", required=True, type=Path, help="待审查 PDF。")
    parser.add_argument("--output-dir", required=True, type=Path, help="逐页 PNG 输出目录。")
    parser.add_argument("--dpi", type=int, default=160, help="渲染分辨率，最低 72。")
    parser.add_argument("--report", type=Path, help="报告路径，默认写入渲染目录。")
    parser.add_argument("--overwrite", action="store_true", help="覆盖已有页面 PNG。")
    args = parser.parse_args()
    if args.dpi < 72:
        raise SystemExit("DPI 不得低于 72")
    report = render(args.pdf.resolve(), args.output_dir.resolve(), args.dpi, args.overwrite)
    report_path = args.report.resolve() if args.report else args.output_dir.resolve() / "渲染审查报告.json"
    report_path.parent.mkdir(parents=True, exist_ok=True)
    report_path.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({"状态": report["状态"], "页数": report["渲染页数"], "报告": str(report_path)}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
