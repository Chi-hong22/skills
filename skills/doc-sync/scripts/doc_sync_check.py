#!/usr/bin/env python3
"""
Input: 项目根目录路径（--project-root），只读扫描根级 AGENTS.md / CLAUDE.md 及活跃 Markdown 文档（Git 仓库优先按 git ls-files 过滤忽略目录）。
Output: 面向人类或 JSON（--json）的体检报告与退出码（0=通过或仅警告，1=存在硬错误）。
Pos: doc-sync 技能的零依赖只读快检脚本，在文档同步前后核验字节预算、双根契约、托管块完整性、死链、私有盘符与相对时间词。

更新提醒：一旦本文件被更新，务必更新开头注释及所属文件夹的 README.md。
"""

from __future__ import annotations

import argparse
import json
import os
import re
import subprocess
import sys
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Iterable, List, Optional, Set, Tuple
from urllib.parse import unquote

AGENTS_WARN_BYTES = 16384
AGENTS_ERROR_BYTES = 24000
CLAUDE_SHELL_MAX_LINES = 20
CLAUDE_SHELL_MAX_BYTES = 1500

SKIP_DIRS = {
    ".git",
    ".hg",
    ".svn",
    ".venv",
    "venv",
    "node_modules",
    "__pycache__",
    ".pytest_cache",
    ".mypy_cache",
    ".ruff_cache",
    ".tox",
    "dist",
    "build",
    "target",
    ".idea",
    ".vscode",
    "graphify-out",
    ".log",
    ".scratch",
    ".stfolder",
    ".stversions",
    "archive",
    "plans",
}

FENCE_OPEN_RE = re.compile(r"^[ ]{0,3}(`{3,}|~{3,})")

PROJECT_LOG_ANY_START_RE = re.compile(r"<!--\s*project-log:(?:begin|end)\b")
PROJECT_LOG_MARKER_RE = re.compile(
    r"<!--\s*project-log:(begin(?:\s+schema=\d+)?|end)\s*-->"
)
PROJECT_LOG_BLOCK_RE = re.compile(
    r"<!--\s*project-log:begin(?:\s+schema=\d+)?\s*-->.*?<!--\s*project-log:end\s*-->",
    re.DOTALL,
)

# Markdown links and images: [text](target) or ![alt](target)
MD_LINK_RE = re.compile(r"!?\[[^\]]*\]\(([^)\r\n]+)\)")
URL_SCHEME_RE = re.compile(r"^[a-zA-Z][a-zA-Z0-9+.-]*:")

WIN_DRIVE_TOKEN_RE = re.compile(
    r"(?:file:///[A-Za-z]:/[^\s`\"')>\]，。；、]*|"
    r"(?<![A-Za-z0-9_])[A-Za-z]:\\[^\s`\"')>\]，。；、]*)",
    re.IGNORECASE,
)
GENERIC_DRIVE_PLACEHOLDER_RE = re.compile(
    r"^(?:file:///)?[A-Za-z]:[/\\](?:(?:path[/\\]to|your[_-][^\s/\\]*|examples?)(?:[/\\]|$)|\.\.\.$)",
    re.IGNORECASE,
)

RELATIVE_TIME_RE = re.compile(
    r"(?:今天|昨天|前天|刚刚|最近(?!邻)|上周|本月|"
    r"(?<![A-Za-z])(?:today|yesterday|recently|last\s+week)(?![A-Za-z]))",
    re.IGNORECASE,
)

IGNORE_DIRECTIVE = "doc-sync:ignore"


@dataclass
class Finding:
    check: str
    file: str
    line: Optional[int]
    message: str


def _rel_path(path: Path, root: Path) -> str:
    try:
        return path.relative_to(root).as_posix()
    except ValueError:
        return path.as_posix()


def _has_skipped_dir(rel_path: Path) -> bool:
    return any(part.lower() in SKIP_DIRS for part in rel_path.parts[:-1])


def _read_text_and_bytes(path: Path) -> Tuple[Optional[str], int, Optional[str]]:
    """Return (decoded_text, raw_byte_len, decode_error)."""
    raw = path.read_bytes()
    try:
        text = raw.decode("utf-8-sig")
        return text, len(raw), None
    except UnicodeDecodeError as exc:
        return None, len(raw), f"非 UTF-8 编码，无法安全读取：{exc}"


def _iter_non_fenced_lines(text: str) -> Iterable[Tuple[int, str]]:
    """Yield (1-based line_no, line) for lines outside Markdown fenced code blocks."""
    in_fence = False
    fence_char = ""
    fence_len = 0

    for idx, line in enumerate(text.splitlines(), start=1):
        if not in_fence:
            match = FENCE_OPEN_RE.match(line)
            if match:
                fence = match.group(1)
                rest = line[match.end() :]
                # CommonMark 4.5: backtick fence info strings cannot contain backticks.
                if fence[0] == "`" and "`" in rest:
                    yield idx, line
                    continue
                in_fence = True
                fence_char = fence[0]
                fence_len = len(fence)
                continue
            yield idx, line
        else:
            stripped = line.lstrip(" ")
            leading_spaces = len(line) - len(stripped)
            if (
                leading_spaces <= 3
                and stripped.startswith(fence_char * fence_len)
                and stripped.lstrip(fence_char).strip(" \t") == ""
            ):
                in_fence = False
                fence_char = ""
                fence_len = 0


def _strip_fenced_blocks(text: str) -> str:
    return "\n".join(line for _, line in _iter_non_fenced_lines(text))


def _strip_inline_code(line: str) -> str:
    """Replace inline code spans with spaces while keeping line structure."""
    result: List[str] = []
    i = 0
    n = len(line)
    while i < n:
        if line[i] == "`":
            j = i
            while j < n and line[j] == "`":
                j += 1
            ticks = line[i:j]
            end = line.find(ticks, j)
            if end != -1:
                result.append(" ")
                i = end + len(ticks)
                continue
            result.append(ticks)
            i = j
        else:
            result.append(line[i])
            i += 1
    return "".join(result)


def _check_project_log_markers(
    text: str, rel_file: str, errors: List[Finding]
) -> bool:
    """Validate project-log managed block markers outside fenced/inline code.

    Returns True if markers are valid (0 or 1 well-formed block), False if errors found.
    """
    depth = 0
    block_count = 0
    has_error = False

    for line_no, line in _iter_non_fenced_lines(text):
        cleaned = _strip_inline_code(line)
        for start_match in PROJECT_LOG_ANY_START_RE.finditer(cleaned):
            valid_match = PROJECT_LOG_MARKER_RE.match(cleaned, start_match.start())
            if valid_match is None:
                errors.append(
                    Finding(
                        check="project_log_marker",
                        file=rel_file,
                        line=line_no,
                        message="检测到残缺或格式异常的 project-log 托管块标记（可能缺少闭合 --> 或参数非法）。",
                    )
                )
                has_error = True
                continue

            token = valid_match.group(1)
            if token.startswith("begin"):
                if depth > 0:
                    errors.append(
                        Finding(
                            check="project_log_marker",
                            file=rel_file,
                            line=line_no,
                            message="检测到嵌套的 project-log 托管块 begin 标记。",
                        )
                    )
                    has_error = True
                depth += 1
                block_count += 1
            else:
                if depth == 0:
                    errors.append(
                        Finding(
                            check="project_log_marker",
                            file=rel_file,
                            line=line_no,
                            message="检测到未配对的 project-log 托管块 end 标记。",
                        )
                    )
                    has_error = True
                else:
                    depth -= 1

    if depth > 0:
        errors.append(
            Finding(
                check="project_log_marker",
                file=rel_file,
                line=None,
                message="检测到未闭合的 project-log 托管块 begin 标记（缺少 end）。",
            )
        )
        has_error = True

    if block_count > 1:
        errors.append(
            Finding(
                check="project_log_marker",
                file=rel_file,
                line=None,
                message=f"检测到 {block_count} 个重复的 project-log 托管块，只允许存在 1 个。",
            )
        )
        has_error = True

    return not has_error


def _check_agents_and_claude(
    project_root: Path, errors: List[Finding], warnings: List[Finding]
) -> Tuple[Optional[int], str]:
    agents_path = project_root / "AGENTS.md"
    claude_path = project_root / "CLAUDE.md"

    agents_bytes: Optional[int] = None
    if agents_path.is_file():
        text, size_bytes, decode_err = _read_text_and_bytes(agents_path)
        agents_bytes = size_bytes
        if decode_err:
            errors.append(
                Finding(
                    check="file_encoding",
                    file="AGENTS.md",
                    line=None,
                    message=decode_err,
                )
            )
        else:
            assert text is not None
            if size_bytes > AGENTS_ERROR_BYTES:
                errors.append(
                    Finding(
                        check="agents_size",
                        file="AGENTS.md",
                        line=None,
                        message=(
                            f"AGENTS.md 大小 {size_bytes} 字节超过硬上限 {AGENTS_ERROR_BYTES} 字节，"
                            "可能导致末尾 project-log 托管块被静默截断，请立即瘦身（建议调用 doc-slim）。"
                        ),
                    )
                )
            elif size_bytes > AGENTS_WARN_BYTES:
                warnings.append(
                    Finding(
                        check="agents_size",
                        file="AGENTS.md",
                        line=None,
                        message=(
                            f"AGENTS.md 大小 {size_bytes} 字节超过安全预算 {AGENTS_WARN_BYTES} 字节，"
                            "建议下沉专题细节至 Docs/docs 并保持精简。"
                        ),
                    )
                )
            _check_project_log_markers(text, "AGENTS.md", errors)

    claude_status = "missing"
    if claude_path.is_file():
        text, size_bytes, decode_err = _read_text_and_bytes(claude_path)
        if decode_err:
            claude_status = "unreadable"
            errors.append(
                Finding(
                    check="file_encoding",
                    file="CLAUDE.md",
                    line=None,
                    message=decode_err,
                )
            )
        else:
            assert text is not None
            markers_ok = _check_project_log_markers(text, "CLAUDE.md", errors)
            non_fenced = _strip_fenced_blocks(text)
            shell_body = (
                PROJECT_LOG_BLOCK_RE.sub("", non_fenced) if markers_ok else non_fenced
            )
            non_empty_lines = [ln for ln in shell_body.splitlines() if ln.strip()]
            shell_bytes = len(shell_body.encode("utf-8"))
            has_pointer = bool(re.search(r"AGENTS\.md", shell_body, re.IGNORECASE))

            if agents_path.is_file():
                if (
                    has_pointer
                    and len(non_empty_lines) <= CLAUDE_SHELL_MAX_LINES
                    and shell_bytes <= CLAUDE_SHELL_MAX_BYTES
                ):
                    claude_status = "pointer-shell"
                else:
                    claude_status = "full-duplication"
                    warnings.append(
                        Finding(
                            check="claude_duplication",
                            file="CLAUDE.md",
                            line=None,
                            message=(
                                "根级 CLAUDE.md 不是极简指针壳（存在重复内容或未指向 AGENTS.md）；"
                                "日常同步请勿擅自重写，建议后续使用 doc-slim 收口为指针壳。"
                            ),
                        )
                    )
            else:
                claude_status = "standalone"
                warnings.append(
                    Finding(
                        check="claude_standalone",
                        file="CLAUDE.md",
                        line=None,
                        message=(
                            "仓库仅有 CLAUDE.md 而无根级 AGENTS.md；"
                            "若需跨 Agent 协作，建议由 doc-slim 迁移为 AGENTS.md 主文件 + CLAUDE.md 指针壳。"
                        ),
                    )
                )
                if size_bytes > AGENTS_ERROR_BYTES:
                    errors.append(
                        Finding(
                            check="claude_size",
                            file="CLAUDE.md",
                            line=None,
                            message=(
                                f"CLAUDE.md 大小 {size_bytes} 字节超过硬上限 {AGENTS_ERROR_BYTES} 字节。"
                            ),
                        )
                    )
                elif size_bytes > AGENTS_WARN_BYTES:
                    warnings.append(
                        Finding(
                            check="claude_size",
                            file="CLAUDE.md",
                            line=None,
                            message=(
                                f"CLAUDE.md 大小 {size_bytes} 字节超过安全预算 {AGENTS_WARN_BYTES} 字节。"
                            ),
                        )
                    )

    return agents_bytes, claude_status


def _is_git_repo_root(project_root: Path) -> bool:
    try:
        proc = subprocess.run(
            ["git", "-C", str(project_root), "rev-parse", "--show-toplevel"],
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            check=False,
        )
    except OSError:
        return False
    if proc.returncode != 0:
        return False
    toplevel = proc.stdout.strip()
    if not toplevel:
        return False
    try:
        return Path(toplevel).resolve() == project_root.resolve()
    except OSError:
        return False


def _walk_markdown_under(base_dir: Path, project_root: Path) -> List[Path]:
    found: List[Path] = []
    if not base_dir.is_dir():
        return found
    for current_dir, dirnames, filenames in os.walk(base_dir):
        dirnames[:] = sorted(d for d in dirnames if d.lower() not in SKIP_DIRS)
        for fname in sorted(filenames):
            if fname.lower().endswith(".md"):
                path = Path(current_dir) / fname
                try:
                    rel = path.relative_to(project_root)
                except ValueError:
                    continue
                if not _has_skipped_dir(rel):
                    found.append(path)
    return found


def _discover_active_markdown_files(project_root: Path) -> List[Path]:
    if _is_git_repo_root(project_root):
        discovered: Set[Path] = set()
        try:
            proc = subprocess.run(
                [
                    "git",
                    "-C",
                    str(project_root),
                    "ls-files",
                    "-z",
                    "--cached",
                    "--others",
                    "--exclude-standard",
                    "--",
                    "*.md",
                    "*.MD",
                ],
                capture_output=True,
                check=False,
            )
            if proc.returncode == 0:
                for raw_item in proc.stdout.split(b"\x00"):
                    if not raw_item:
                        continue
                    rel_str = raw_item.decode("utf-8", errors="surrogateescape")
                    rel = Path(rel_str)
                    if _has_skipped_dir(rel):
                        continue
                    candidate = project_root / rel
                    if candidate.is_file():
                        discovered.add(candidate.resolve())
        except OSError:
            pass

        # Explicitly include root *.md and docs/ / Docs/ even if locally gitignored
        try:
            for entry in project_root.iterdir():
                if entry.is_file() and entry.name.lower().endswith(".md"):
                    discovered.add(entry.resolve())
                elif entry.is_dir() and entry.name.lower() == "docs":
                    for doc_path in _walk_markdown_under(entry, project_root):
                        discovered.add(doc_path.resolve())
        except OSError:
            pass

        return sorted(discovered)

    return _walk_markdown_under(project_root, project_root)


def _extract_link_target(raw_target: str) -> str:
    target = raw_target.strip()
    if not target:
        return ""
    if target.startswith("<") and ">" in target:
        return target[1 : target.index(">")].strip()
    # Strip optional title: path "title" or path 'title'
    match = re.match(r'^(\S+)(?:\s+(?:"[^"]*"|\'[^\']*\'))?$', target)
    if match:
        return match.group(1)
    return target


def _safe_path_exists(path: Path) -> bool:
    try:
        return path.resolve().exists()
    except (OSError, ValueError):
        return False


def _check_dead_links(
    md_path: Path, text: str, project_root: Path, errors: List[Finding]
) -> None:
    rel_file = _rel_path(md_path, project_root)
    for line_no, line in _iter_non_fenced_lines(text):
        if IGNORE_DIRECTIVE in line:
            continue
        cleaned = _strip_inline_code(line)
        for match in MD_LINK_RE.finditer(cleaned):
            raw_target = match.group(1)
            target = _extract_link_target(raw_target)
            if not target or target.startswith("#"):
                continue
            if URL_SCHEME_RE.match(target):
                continue
            # Skip obvious placeholder templates like docs/<name>.md or {{path}}
            if any(tok in target for tok in ("<", ">", "{{", "}}")):
                continue

            path_part = target.split("#", 1)[0].split("?", 1)[0]
            if not path_part:
                continue
            decoded = unquote(path_part)
            if decoded.startswith("/"):
                candidate = project_root / decoded.lstrip("/")
            else:
                candidate = md_path.parent / decoded

            if not _safe_path_exists(candidate):
                errors.append(
                    Finding(
                        check="dead_local_link",
                        file=rel_file,
                        line=line_no,
                        message=f"本地相对链接失效：{target}",
                    )
                )


def _check_windows_drive_paths(
    md_path: Path, text: str, project_root: Path, errors: List[Finding]
) -> None:
    rel_file = _rel_path(md_path, project_root)
    for line_no, line in enumerate(text.splitlines(), start=1):
        if IGNORE_DIRECTIVE in line:
            continue
        for match in WIN_DRIVE_TOKEN_RE.finditer(line):
            token = match.group(0).rstrip(",;:")
            if GENERIC_DRIVE_PLACEHOLDER_RE.match(token):
                continue
            errors.append(
                Finding(
                    check="hardcoded_windows_path",
                    file=rel_file,
                    line=line_no,
                    message=(
                        f"发现硬编码本机 Windows 盘符路径（{token}），"
                        "跨机 Syncthing 同步会失效；请改用相对路径、~/ 或 <project-root>。"
                    ),
                )
            )
            break


def _check_relative_time_words(
    md_path: Path, text: str, project_root: Path, warnings: List[Finding]
) -> None:
    rel_file = _rel_path(md_path, project_root)
    for line_no, line in _iter_non_fenced_lines(text):
        if IGNORE_DIRECTIVE in line:
            continue
        cleaned = _strip_inline_code(line)
        hits = [m.group(0) for m in RELATIVE_TIME_RE.finditer(cleaned)]
        if hits:
            unique_hits = "、".join(dict.fromkeys(hits))
            warnings.append(
                Finding(
                    check="relative_time_word",
                    file=rel_file,
                    line=line_no,
                    message=f"发现相对时间表述（{unique_hits}），建议改为绝对日期 YYYY-MM-DD。",
                )
            )


def run_check(project_root: Path) -> dict:
    errors: List[Finding] = []
    warnings: List[Finding] = []

    if not project_root.exists() or not project_root.is_dir():
        errors.append(
            Finding(
                check="project_root",
                file=project_root.as_posix(),
                line=None,
                message="指定的 --project-root 不存在或不是目录。",
            )
        )
        return {
            "project_root": project_root.as_posix(),
            "status": "fail",
            "exit_code": 1,
            "summary": {
                "scanned_files": 0,
                "agents_md_bytes": None,
                "claude_md_status": "missing",
                "error_count": len(errors),
                "warning_count": 0,
            },
            "errors": [asdict(item) for item in errors],
            "warnings": [],
        }

    resolved_root = project_root.resolve()
    agents_bytes, claude_status = _check_agents_and_claude(
        resolved_root, errors, warnings
    )

    active_md_files = _discover_active_markdown_files(resolved_root)
    for md_path in active_md_files:
        text, _, decode_err = _read_text_and_bytes(md_path)
        if decode_err:
            # Root AGENTS.md / CLAUDE.md encoding error already reported above
            rel = _rel_path(md_path, resolved_root)
            if rel not in ("AGENTS.md", "CLAUDE.md"):
                errors.append(
                    Finding(
                        check="file_encoding",
                        file=rel,
                        line=None,
                        message=decode_err,
                    )
                )
            continue
        assert text is not None
        _check_dead_links(md_path, text, resolved_root, errors)
        _check_windows_drive_paths(md_path, text, resolved_root, errors)
        _check_relative_time_words(md_path, text, resolved_root, warnings)

    if errors:
        status = "fail"
        exit_code = 1
    elif warnings:
        status = "warn"
        exit_code = 0
    else:
        status = "pass"
        exit_code = 0

    return {
        "project_root": resolved_root.as_posix(),
        "status": status,
        "exit_code": exit_code,
        "summary": {
            "scanned_files": len(active_md_files),
            "agents_md_bytes": agents_bytes,
            "claude_md_status": claude_status,
            "error_count": len(errors),
            "warning_count": len(warnings),
        },
        "errors": [asdict(item) for item in errors],
        "warnings": [asdict(item) for item in warnings],
    }


def _format_human_report(report: dict) -> str:
    summary = report["summary"]
    lines = [
        f"doc-sync 体检报告 | 根目录: {report['project_root']}",
        (
            f"活跃 Markdown: {summary['scanned_files']} | "
            f"AGENTS.md: {summary['agents_md_bytes'] if summary['agents_md_bytes'] is not None else '缺失'} bytes | "
            f"CLAUDE.md: {summary['claude_md_status']}"
        ),
        f"结果: {report['status'].upper()} (errors={summary['error_count']}, warnings={summary['warning_count']})",
    ]
    if report["errors"]:
        lines.append("\n[ERROR]")
        for item in report["errors"]:
            loc = f"{item['file']}:{item['line']}" if item["line"] else item["file"]
            lines.append(f"  - ({item['check']}) {loc} — {item['message']}")
    if report["warnings"]:
        lines.append("\n[WARN]")
        for item in report["warnings"]:
            loc = f"{item['file']}:{item['line']}" if item["line"] else item["file"]
            lines.append(f"  - ({item['check']}) {loc} — {item['message']}")
    return "\n".join(lines)


def main(argv: Optional[List[str]] = None) -> int:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")

    parser = argparse.ArgumentParser(
        description="Read-only post-session documentation sync checker for doc-sync."
    )
    parser.add_argument(
        "--project-root",
        default=".",
        help="Target project root directory to inspect (default: current directory).",
    )
    parser.add_argument(
        "--json",
        action="store_true",
        dest="as_json",
        help="Emit machine-readable JSON output.",
    )
    args = parser.parse_args(argv)

    report = run_check(Path(args.project_root))
    if args.as_json:
        print(json.dumps(report, ensure_ascii=False, indent=2))
    else:
        print(_format_human_report(report))
    return int(report["exit_code"])


if __name__ == "__main__":
    raise SystemExit(main())
