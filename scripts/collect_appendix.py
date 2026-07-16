#!/usr/bin/env python3
"""按题目顺序将 Python 源文件整理为中文 LaTeX 附录。"""

from __future__ import annotations

import argparse
import re
from pathlib import Path


COMMON_HINTS = ("common", "utils", "solver", "model", "data", "geometry")
ASSET_HINTS = ("asset", "figure", "plot", "visual", "table")
CJK_PATTERN = re.compile(r"[\u3400-\u9fff]")


def infer_problem_number(path: Path) -> int | None:
    text = str(path).replace("\\", "/")
    for pattern in (r"problem[_-]?(\d+)", r"question[_-]?(\d+)", r"\bq[_-]?(\d+)", r"问题\s*(\d+)"):
        match = re.search(pattern, text, re.IGNORECASE)
        if match:
            return int(match.group(1))
    return None


def classify_file(path: Path) -> tuple[int, int, str]:
    lower = path.name.lower()
    problem_no = infer_problem_number(path)
    if any(hint in lower for hint in COMMON_HINTS) and problem_no is None:
        return (0, 0, str(path).lower())
    if problem_no is not None:
        return (1, problem_no, str(path).lower())
    if any(hint in lower for hint in ASSET_HINTS):
        return (2, 0, str(path).lower())
    return (3, 0, str(path).lower())


def appendix_title(path: Path, ordinal: int) -> tuple[str, str]:
    problem_no = infer_problem_number(path)
    lower = path.name.lower()
    slug = re.sub(r"[^a-zA-Z0-9]+", "-", path.stem).strip("-").lower() or f"file-{ordinal}"
    if problem_no is not None:
        return f"问题{problem_no}求解代码", f"appendix:p{problem_no}-{slug}"
    if any(hint in lower for hint in ASSET_HINTS):
        return "图表与辅助生成代码", f"appendix:asset-{slug}"
    if any(hint in lower for hint in COMMON_HINTS):
        return "公共求解函数代码", f"appendix:common-{slug}"
    return "其他复现代码", f"appendix:other-{slug}"


def collect_files(code_dir: Path) -> list[Path]:
    return sorted((path for path in code_dir.rglob("*.py") if path.is_file()), key=classify_file)


def has_chinese_comment(path: Path) -> bool:
    for line in path.read_text(encoding="utf-8-sig", errors="replace").splitlines():
        if "#" in line and CJK_PATTERN.search(line.split("#", 1)[1]):
            return True
    return False


def build_appendix(code_dir: Path, files: list[Path], wrap: bool, inline: bool) -> str:
    lines: list[str] = []
    if wrap:
        lines.extend([r"\begin{appendices}", ""])
    for ordinal, file_path in enumerate(files, start=1):
        title, label = appendix_title(file_path, ordinal)
        relative = file_path.relative_to(code_dir).as_posix()
        lines.extend([rf"\section{{{title}}}", rf"\label{{{label}}}"])
        if inline:
            source = file_path.read_text(encoding="utf-8-sig").replace(r"\end{lstlisting}", r"\string\end{lstlisting}")
            lines.extend([r"\begin{lstlisting}[language=Python]", source, r"\end{lstlisting}"])
        else:
            lines.append(
                rf"\lstinputlisting[language=Python,basicstyle=\scriptsize\ttfamily,breaklines=true]{{../code/{relative}}}"
            )
        lines.append("")
    if wrap:
        lines.extend([r"\end{appendices}", ""])
    return "\n".join(lines)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--code-dir", required=True, type=Path, help="代码根目录。")
    parser.add_argument("--output", required=True, type=Path, help="附录 TeX 输出路径。")
    parser.add_argument("--wrap-appendices", action="store_true", help="包裹 appendices 环境。")
    parser.add_argument("--inline", action="store_true", help="将源码直接写入附录，而非引用文件。")
    parser.add_argument("--require-chinese-comments", action="store_true", help="要求每个源码文件至少含一条中文建模注释。")
    args = parser.parse_args()

    code_dir = args.code_dir.resolve()
    if not code_dir.is_dir():
        raise SystemExit(f"代码目录不存在：{code_dir}")
    files = collect_files(code_dir)
    if not files:
        raise SystemExit(f"代码目录下没有 Python 文件：{code_dir}")
    if args.require_chinese_comments:
        missing = [path.relative_to(code_dir).as_posix() for path in files if not has_chinese_comment(path)]
        if missing:
            raise SystemExit("以下附录源码缺少中文建模注释：" + "、".join(missing))

    output = args.output.resolve()
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(build_appendix(code_dir, files, args.wrap_appendices, args.inline), encoding="utf-8")
    print(f"已由 {len(files)} 个 Python 文件生成：{output}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
