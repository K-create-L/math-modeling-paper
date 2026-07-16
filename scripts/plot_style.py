#!/usr/bin/env python3
"""配置中文论文绘图字体与样式，并可生成示例图进行核验。"""

from __future__ import annotations

import argparse
import json
from pathlib import Path
from typing import Any


PREFERRED_CJK_FONTS = (
    "Microsoft YaHei",
    "Microsoft JhengHei",
    "Noto Sans CJK SC",
    "Source Han Sans SC",
    "SimHei",
    "PingFang SC",
    "Arial Unicode MS",
)


def choose_cjk_font(font_manager: Any) -> str:
    available = {item.name for item in font_manager.fontManager.ttflist}
    for name in PREFERRED_CJK_FONTS:
        if name in available:
            return name
    raise RuntimeError(
        "未找到受支持的中文字体。交付前请安装微软雅黑、思源黑体、Noto Sans CJK SC、黑体或其他已配置中文字体。"
    )


def configure(style_path: Path | None = None) -> tuple[str, str]:
    import matplotlib
    import matplotlib.pyplot as plt
    from matplotlib import font_manager

    if style_path:
        plt.style.use(str(style_path))
    font_name = choose_cjk_font(font_manager)
    matplotlib.rcParams.update(
        {
            "font.family": "sans-serif",
            "font.sans-serif": [font_name],
            "axes.unicode_minus": False,
            "pdf.fonttype": 42,
            "ps.fonttype": 42,
        }
    )
    return font_name, matplotlib.__version__


def generate_demo(output: Path) -> None:
    import matplotlib.pyplot as plt

    risk_weight = [0.0, 0.2, 0.4, 0.6, 0.8, 1.0]
    shortage_rate = [9.8, 8.1, 6.7, 6.1, 5.9, 5.8]
    cost_index = [100.0, 101.2, 103.1, 106.5, 111.4, 117.9]

    fig, ax_left = plt.subplots(figsize=(6.4, 3.8), constrained_layout=True)
    line_a = ax_left.plot(
        risk_weight,
        shortage_rate,
        color="#0072B2",
        marker="o",
        label="平均缺货率",
    )
    ax_left.set_xlabel("风险权重")
    ax_left.set_ylabel("平均缺货率（%）", color="#0072B2")
    ax_left.tick_params(axis="y", labelcolor="#0072B2")

    ax_right = ax_left.twinx()
    line_b = ax_right.plot(
        risk_weight,
        cost_index,
        color="#D55E00",
        marker="s",
        linestyle="--",
        label="成本指数",
    )
    ax_right.set_ylabel("成本指数（基准=100）", color="#D55E00")
    ax_right.tick_params(axis="y", labelcolor="#D55E00")
    ax_left.set_title("风险权重对缺货率与成本的影响")
    ax_left.grid(axis="y", alpha=0.22)
    handles = line_a + line_b
    ax_left.legend(handles, [item.get_label() for item in handles], loc="center right")
    output.parent.mkdir(parents=True, exist_ok=True)
    fig.savefig(output)
    plt.close(fig)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    default_style = Path(__file__).resolve().parents[1] / "assets" / "publication.mplstyle"
    parser.add_argument("--style", type=Path, default=default_style, help="Matplotlib 样式文件。")
    parser.add_argument("--demo-output", type=Path, help="可选示例图输出路径。")
    parser.add_argument("--report", type=Path, help="JSON 核验报告。")
    args = parser.parse_args()

    font_name, matplotlib_version = configure(args.style.resolve())
    if args.demo_output:
        generate_demo(args.demo_output.resolve())
    report = {
        "状态": "通过",
        "中文字体": font_name,
        "Matplotlib版本": matplotlib_version,
        "样式文件": str(args.style.resolve()),
        "示例图": str(args.demo_output.resolve()) if args.demo_output else None,
    }
    if args.report:
        args.report.parent.mkdir(parents=True, exist_ok=True)
        args.report.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(report, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
