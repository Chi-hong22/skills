#!/usr/bin/env python3
"""Input: 本地 pandoc CLI 与 Python 标准库（可选调用同目录 postprocess_cn_docx.py）。
Output: 统一文档转换入口，支持多模板按名调用、Obsidian 图片/链接预处理、去 frontmatter 与中文一键排版。
Pos: pandoc-converter 技能的主命令行入口。
一旦本文件被更新，务必更新开头注释、scripts/README.md 与 SKILL.md。
"""
from __future__ import annotations

import argparse
import os
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

from postprocess_cn_docx import patchCnDocx

ASSETS_DIR = Path(__file__).resolve().parent.parent / "assets"
DEFAULT_CN_TEMPLATE = "cn_paper_report"
DEFAULT_CN_IMAGE_WIDTH = "14.5cm"

SKIP_SEARCH_DIRS = {".git", ".obsidian", "node_modules", "__pycache__", ".venv", "venv"}
FRONTMATTER_RE = re.compile(
    r"\A---[ \t]*\r?\n(?:.*?\r?\n)?(?:---|\.\.\.)[ \t]*(?:\r?\n|\Z)",
    re.DOTALL,
)
OBSIDIAN_SIZE_RE = re.compile(r"^\d+(?:x\d+)?$")
STD_IMAGE_RE = re.compile(
    r"(!\[[^\]]*\]\((?:<[^>\r\n]+>|[^()\s\r\n]+(?:\s+\"[^\"\r\n]*\")?)\))(?!\{)"
)
FENCE_RE = re.compile(r"^[ \t]*(`{3,}|~{3,})")

FORMAT_MAP = {
    ".md": "markdown",
    ".markdown": "markdown",
    ".docx": "docx",
    ".html": "html",
    ".htm": "html",
    ".tex": "latex",
    ".ltx": "latex",
    ".pdf": "pdf",
    ".epub": "epub",
    ".rst": "rst",
    ".txt": "plain",
}


def infer_format(path: Path) -> str | None:
    return FORMAT_MAP.get(path.suffix.lower())


def resolve_pandoc(explicit: str | None) -> str | None:
    if explicit:
        return explicit if Path(explicit).exists() else shutil.which(explicit)
    return shutil.which("pandoc")


def looks_like_markdown(fmt: str | None, path: Path) -> bool:
    return (fmt == "markdown") or path.suffix.lower() in {".md", ".markdown"}


def listTemplates(assets_dir: Path = ASSETS_DIR) -> list[Path]:
    if not assets_dir.is_dir():
        return []
    return sorted(assets_dir.glob("*.docx"), key=lambda p: p.stem.lower())


def resolveTemplate(spec: str, assets_dir: Path = ASSETS_DIR) -> Path | None:
    direct = Path(spec).expanduser()
    if direct.is_file():
        return direct.resolve()
    candidates = [assets_dir / spec]
    if not spec.lower().endswith(".docx"):
        candidates.append(assets_dir / f"{spec}.docx")
    for candidate in candidates:
        if candidate.is_file():
            return candidate.resolve()
    return None


def stripYamlFrontmatter(text: str) -> str:
    return FRONTMATTER_RE.sub("", text, count=1)


def findResourceByName(file_name: str, search_root: Path) -> Path | None:
    matches: list[Path] = []
    for root, dirs, files in os.walk(search_root):
        dirs[:] = [d for d in dirs if d not in SKIP_SEARCH_DIRS]
        if file_name in files:
            matches.append(Path(root) / file_name)
    if len(matches) == 1:
        return matches[0]
    if len(matches) > 1:
        preview = ", ".join(str(p) for p in matches[:5])
        sys.stderr.write(
            f"Warning: ambiguous Obsidian asset '{file_name}' ({len(matches)} matches: {preview}); "
            "keeping original path.\n"
        )
    return None


def resolve_obsidian_target(target: str, input_path: Path, search_root: Path) -> str:
    candidate = Path(target)
    if candidate.is_absolute() and candidate.exists():
        return str(candidate)

    relative = input_path.parent / candidate
    if relative.exists():
        return target

    discovered = findResourceByName(candidate.name, search_root)
    if discovered:
        return discovered.as_posix()

    return target


def formatMarkdownTarget(target: str) -> str:
    if any(ch.isspace() or ch in "()" for ch in target):
        return f"<{target}>"
    return target


def parseObsidianImageInner(inner: str) -> tuple[str, str]:
    parts = [part.strip() for part in inner.split("|")]
    target = parts[0]
    extras = parts[1:]
    if extras and OBSIDIAN_SIZE_RE.match(extras[-1]):
        extras = extras[:-1]
    alt = " | ".join(part for part in extras if part)
    return target, alt


def transformMarkdownChunk(
    chunk: str,
    input_path: Path,
    search_root: Path,
    image_width: str | None,
) -> str:
    width_attr = f"{{width={image_width}}}" if image_width else ""

    def replaceImage(match: re.Match[str]) -> str:
        target, alt = parseObsidianImageInner(match.group(1).strip())
        resolved = resolve_obsidian_target(target, input_path, search_root)
        return f"![{alt}]({formatMarkdownTarget(resolved)}){width_attr}"

    def replaceLink(match: re.Match[str]) -> str:
        inner = match.group(1).strip()
        if "|" in inner:
            target, label = inner.split("|", 1)
            target = target.strip()
            label = label.strip()
        else:
            target = inner
            label = inner

        if any(sep in target for sep in ("/", "\\", ".")):
            resolved = resolve_obsidian_target(target, input_path, search_root)
            return f"[{label}]({formatMarkdownTarget(resolved)})"
        return label

    chunk = re.sub(r"!\[\[([^\]]+)\]\]", replaceImage, chunk)
    chunk = re.sub(r"(?<!!)\[\[([^\]]+)\]\]", replaceLink, chunk)
    if width_attr:
        chunk = STD_IMAGE_RE.sub(rf"\1{width_attr}", chunk)
    return chunk


def preprocessMarkdownText(
    text: str,
    input_path: Path,
    search_root: Path,
    strip_frontmatter: bool = False,
    image_width: str | None = None,
) -> str:
    if strip_frontmatter:
        text = stripYamlFrontmatter(text)

    out_lines: list[str] = []
    buffer: list[str] = []
    fence_marker: str | None = None

    def flushBuffer() -> None:
        if buffer:
            out_lines.append(
                transformMarkdownChunk("".join(buffer), input_path, search_root, image_width)
            )
            buffer.clear()

    for line in text.splitlines(keepends=True):
        fence_match = FENCE_RE.match(line)
        if fence_marker is None:
            if fence_match:
                marker = fence_match.group(1)
                rest = line[fence_match.end() :]
                # CommonMark §4.5: 反引号围栏开头行的信息串中不得再出现反引号
                if marker[0] == "~" or "`" not in rest:
                    flushBuffer()
                    fence_marker = marker
                    out_lines.append(line)
                    continue
            buffer.append(line)
        else:
            out_lines.append(line)
            stripped = line.strip()
            if stripped.startswith(fence_marker[0] * len(fence_marker)) and set(stripped) == {
                fence_marker[0]
            }:
                fence_marker = None

    flushBuffer()
    return "".join(out_lines)


def run_command(command: list[str], verbose: bool) -> int:
    if verbose:
        print("RUN:", subprocess.list2cmdline(command))
    completed = subprocess.run(command, check=False)
    return completed.returncode


def perform_check(pandoc_cmd: str) -> int:
    print(f"PYTHON={sys.executable}")
    print(f"PANDOC={pandoc_cmd}")
    version = subprocess.run([pandoc_cmd, "--version"], check=False, capture_output=True, text=True)
    if version.returncode != 0:
        sys.stderr.write(version.stderr or "Failed to run pandoc --version\n")
        return version.returncode
    first_line = version.stdout.splitlines()[0] if version.stdout else "pandoc available"
    print(first_line)
    print(f"ASSETS_DIR={ASSETS_DIR}")
    templates = [p.stem for p in listTemplates(ASSETS_DIR)]
    print(f"TEMPLATES={', '.join(templates) if templates else '(none)'}")
    print("STATUS=OK")
    return 0


def printTemplates() -> int:
    templates = listTemplates(ASSETS_DIR)
    print(f"ASSETS_DIR={ASSETS_DIR}")
    if not templates:
        print("(no .docx templates found)")
        return 0
    for path in templates:
        print(f"- {path.stem}\t{path}")
    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Minimal pandoc wrapper for single-file document conversion."
    )
    parser.add_argument("input", nargs="?", help="Input file path")
    parser.add_argument("output", nargs="?", help="Output file path")
    parser.add_argument("--check", action="store_true", help="Verify pandoc and template assets")
    parser.add_argument(
        "--list-templates",
        action="store_true",
        help="List all .docx templates available in assets/",
    )
    parser.add_argument("--pandoc", help="Explicit pandoc executable path or command name")
    parser.add_argument("--from-format", dest="from_format", help="Override inferred input format")
    parser.add_argument("--to-format", dest="to_format", help="Override inferred output format")
    parser.add_argument(
        "--template",
        "--reference-doc",
        dest="template",
        help="Word template name in assets/ (e.g. cn_paper_report) or explicit .docx path",
    )
    parser.add_argument(
        "--cn",
        action="store_true",
        help="Chinese report/paper shortcut: cn_paper_report template + strip frontmatter + 14.5cm images + docx postprocess",
    )
    parser.add_argument(
        "--strip-frontmatter",
        action="store_true",
        help="Remove leading YAML frontmatter from Markdown input",
    )
    parser.add_argument(
        "--image-width",
        default=None,
        help="Default image width attribute for Markdown images (e.g. 14.5cm; empty string disables)",
    )
    parser.add_argument(
        "--postprocess-cn",
        action="store_true",
        help="Run Chinese docx table/caption/image postprocessing after conversion",
    )
    parser.add_argument(
        "--center-time-range",
        action="store_true",
        help="With postprocessing, center paragraphs starting with '时间范围' (weekly reports)",
    )
    parser.add_argument("--toc", action="store_true", help="Include table of contents")
    parser.add_argument("--number-sections", action="store_true", help="Number headings")
    parser.add_argument("--title", help="Document title metadata")
    parser.add_argument("--author", help="Document author metadata")
    parser.add_argument("--resource-path", help="Pandoc resource path for linked assets")
    parser.add_argument("--verbose", action="store_true", help="Print generated pandoc command")
    return parser


def main() -> int:
    parser = build_parser()
    args = parser.parse_args()

    if args.list_templates:
        return printTemplates()

    pandoc_cmd = resolve_pandoc(args.pandoc)
    if not pandoc_cmd:
        sys.stderr.write("pandoc not found. Install pandoc or pass --pandoc.\n")
        return 2

    if args.check:
        return perform_check(pandoc_cmd)

    if not args.input or not args.output:
        parser.error("input and output are required unless --check or --list-templates is used")

    input_path = Path(args.input).expanduser()
    output_path = Path(args.output).expanduser()

    if not input_path.exists():
        sys.stderr.write(f"Input file not found: {input_path}\n")
        return 2

    from_format = args.from_format or infer_format(input_path)
    to_format = args.to_format or infer_format(output_path)

    template_spec = args.template or (
        DEFAULT_CN_TEMPLATE if (args.cn and to_format == "docx") else None
    )
    template_path: Path | None = None
    if template_spec:
        template_path = resolveTemplate(template_spec, ASSETS_DIR)
        if not template_path:
            available = ", ".join(p.stem for p in listTemplates(ASSETS_DIR)) or "(none)"
            sys.stderr.write(
                f"Template not found: {template_spec}\n"
                f"Available templates in {ASSETS_DIR}: {available}\n"
            )
            return 2

    strip_frontmatter = args.strip_frontmatter or args.cn
    image_width = (
        DEFAULT_CN_IMAGE_WIDTH
        if (args.cn and args.image_width is None)
        else (args.image_width or None)
    )
    should_postprocess = (args.postprocess_cn or args.cn) and to_format == "docx"

    output_path.parent.mkdir(parents=True, exist_ok=True)

    with tempfile.TemporaryDirectory(prefix="pandoc_converter_") as tmp_dir:
        actual_input = input_path
        if looks_like_markdown(from_format, input_path):
            raw_text = input_path.read_text(encoding="utf-8-sig")
            processed_text = preprocessMarkdownText(
                raw_text,
                input_path=input_path,
                search_root=Path.cwd(),
                strip_frontmatter=strip_frontmatter,
                image_width=image_width,
            )
            actual_input = Path(tmp_dir) / input_path.name
            actual_input.write_text(processed_text, encoding="utf-8")

        command = [pandoc_cmd, str(actual_input), "-o", str(output_path)]
        if from_format:
            command.extend(["-f", from_format])
        if to_format and to_format != "pdf":
            command.extend(["-t", to_format])
        if template_path:
            command.extend(["--reference-doc", str(template_path)])
        if args.toc:
            command.append("--toc")
        if args.number_sections:
            command.append("--number-sections")
        if args.title:
            command.extend(["-M", f"title={args.title}"])
        if args.author:
            command.extend(["-M", f"author={args.author}"])

        resource_parts: list[str] = []
        if args.resource_path:
            resource_parts.append(args.resource_path)
        input_parent = str(input_path.parent)
        if input_parent not in resource_parts:
            resource_parts.append(input_parent)
        if resource_parts:
            command.extend(["--resource-path", os.pathsep.join(resource_parts)])

        rc = run_command(command, args.verbose)
        if rc != 0:
            return rc

    if should_postprocess:
        patchCnDocx(output_path, center_time_range=args.center_time_range)
        if args.verbose:
            print(f"POSTPROCESSED: {output_path}")

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
