#!/usr/bin/env python3
"""Zero-dependency documentation slimming audit and CLAUDE.md convergence tool.

- Input: Target project root directory (Markdown docs, optional Git metadata, read-only .scratch/ & untracked workspace clues) and assets/claude-pointer.md.tpl.
- Output: Structured inspect/check reports (human-readable or JSON, with read-only workspace_clues in inspect) and idempotent CLAUDE.md pointer-shell rewrites.
- Pos: Deterministic CLI backbone for the doc-slim skill under skills/doc-slim/scripts/.
- Notice: 一旦本文件被更新，务必更新开头注释及所属文件夹的 README.md。
"""

from __future__ import annotations

import argparse
import codecs
import difflib
import hashlib
import json
import os
import re
import subprocess
import sys
import tempfile
from collections import defaultdict
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Sequence
from urllib.parse import unquote


ROOT_WARN_BYTES = 16384
ROOT_ERROR_BYTES = 24000
UNTRACKED_CLUES_LIMIT = 25
SCRATCH_ENTRIES_LIMIT = 25
SCRATCH_WORKBENCH_NOTICE = "protected workbench (check ticket status before action — never auto-delete)"

PROMPT_BEGIN_RE = re.compile(r"<!--\s*project-log:begin(?:\s+schema=(\d+))?\s*-->")
PROMPT_END_RE = re.compile(r"<!--\s*project-log:end\s*-->")
RAW_BEGIN_RE = re.compile(r"<!--\s*project-log:begin\b")
RAW_END_RE = re.compile(r"<!--\s*project-log:end\b")

FENCE_OPEN_RE = re.compile(r"^ {0,3}(`{3,}|~{3,})(.*)$")
SUPERSEDED_HEADER_RE = re.compile(r"\[SUPERSEDED\b", re.IGNORECASE)
MD_LINK_RE = re.compile(r"!?\[[^\]]*\]\(([^)\n]+)\)")
INLINE_CODE_RE = re.compile(r"`([^`\n]+)`")
WINDOWS_DRIVE_RE = re.compile(r"(?<![A-Za-z0-9_])([A-Za-z]):\\[^\s`'\"<>|)\]]+")
FILE_URI_DRIVE_RE = re.compile(r"file:///[A-Za-z]:/[^\s`'\"<>|)\]]+", re.IGNORECASE)
GENERIC_DRIVE_PLACEHOLDER_RE = re.compile(
    r"^(?:file:///)?[A-Za-z]:[/\\](?:(?:path[/\\]to|your[_-]|example)[/\\]|\.\.\.$)",
    re.IGNORECASE,
)

DEFAULT_CLAUDE_POINTER = """# CLAUDE.md

See [AGENTS.md](AGENTS.md) for all project instructions, architecture boundaries, workflows, and conventions.

Do not duplicate project rules in this file; keep `AGENTS.md` as the single source of truth.
"""

IGNORED_SCAN_DIRS = {
    ".git",
    "node_modules",
    ".venv",
    "venv",
    "env",
    ".pytest_cache",
    ".mypy_cache",
    ".ruff_cache",
    ".tox",
    "__pycache__",
    "dist",
    "build",
    "out",
    ".next",
    ".nuxt",
    "coverage",
    ".cache",
    ".turbo",
    ".vite",
    "vendor",
    "generated",
    ".stfolder",
    ".stversions",
    ".scratch",
    "graphify-out",
}

PROTECTED_FILENAMES = {
    "context.md",
    "glossary.md",
    "project_control_panel.md",
}

STANDARD_REPO_TOP_DIRS = {
    "src",
    "scripts",
    "docs",
    "skills",
    "test",
    "tests",
    "config",
    "assets",
    "references",
    ".log",
    ".github",
    "plans",
    "archive",
}

KNOWN_FILE_EXTS = {
    ".py",
    ".md",
    ".yaml",
    ".yml",
    ".json",
    ".toml",
    ".sh",
    ".ps1",
    ".bat",
    ".cmd",
    ".txt",
    ".tpl",
    ".sql",
    ".ts",
    ".tsx",
    ".js",
    ".jsx",
    ".rs",
    ".go",
    ".cpp",
    ".cc",
    ".cxx",
    ".c",
    ".h",
    ".hpp",
    ".cmake",
    ".ini",
    ".cfg",
    ".csv",
    ".jsonl",
    ".tex",
    ".bib",
}

EXTERNAL_SCHEMES = (
    "http://",
    "https://",
    "mailto:",
    "tel:",
    "data:",
    "javascript:",
    "vscode:",
    "conversation://",
    "file://",
    "ftp://",
)

PLACEHOLDER_SEGMENTS = (
    "path/to/",
    "your/",
    "your_",
    "my_",
    "example/",
    "foo/",
    "bar/",
    "baz/",
    "p_xxx",
    "xxx",
    "yyy",
    "zzz",
    "yyyy",
    "paper_id",
    "storage_id",
    "chunk_id",
)


class DocSlimError(RuntimeError):
    """Expected user-facing validation or safety refusal error."""


@dataclass(frozen=True)
class TextFile:
    text: str
    newline: str = "\n"
    bom: bool = False
    raw_bytes: int = 0
    encoding_warning: str | None = None


@dataclass(frozen=True)
class MarkerStatus:
    state: str  # "valid" | "absent" | "invalid"
    schema: str | None
    block: str | None
    reason: str | None
    start: int | None = None
    end: int | None = None


def _configure_stdio() -> None:
    for stream in (sys.stdout, sys.stderr):
        reconfigure = getattr(stream, "reconfigure", None)
        if callable(reconfigure):
            try:
                reconfigure(encoding="utf-8", errors="replace")
            except OSError:
                pass


def _is_link_or_junction(path: Path) -> bool:
    if path.is_symlink():
        return True
    isjunction = getattr(os.path, "isjunction", None)
    return bool(isjunction and isjunction(path))


def _run_git(
    root: Path,
    args: Sequence[str],
    *,
    input_bytes: bytes | None = None,
) -> subprocess.CompletedProcess[bytes]:
    return subprocess.run(
        ["git", "-C", str(root), *args],
        input=input_bytes,
        capture_output=True,
        check=False,
    )


def _is_git_repo_root(root: Path) -> bool:
    result = _run_git(root, ["rev-parse", "--show-toplevel"])
    if result.returncode != 0:
        return False
    toplevel = result.stdout.decode("utf-8", errors="replace").strip()
    if not toplevel:
        return False
    try:
        return Path(toplevel).resolve() == root.resolve()
    except OSError:
        return False


def resolve_project_root(explicit: str | None) -> Path:
    if explicit:
        root = Path(explicit).expanduser().resolve()
        if not root.is_dir():
            raise DocSlimError(f"项目根目录不存在：{root}")
        return root
    result = subprocess.run(
        ["git", "rev-parse", "--show-toplevel"],
        capture_output=True,
        check=False,
    )
    if result.returncode != 0:
        raise DocSlimError("当前目录不在 Git 仓库中；请显式提供 --project-root。")
    return Path(result.stdout.decode("utf-8", errors="replace").strip()).resolve()


def _read_text(path: Path, *, strict: bool = True) -> TextFile:
    raw = path.read_bytes()
    raw_bytes = len(raw)
    bom = raw.startswith(codecs.BOM_UTF8)
    body = raw[len(codecs.BOM_UTF8) :] if bom else raw
    encoding_warning: str | None = None
    try:
        text = body.decode("utf-8")
    except UnicodeDecodeError as exc:
        if strict:
            raise DocSlimError(f"文件不是有效 UTF-8，拒绝修改：{path}") from exc
        text = body.decode("utf-8", errors="replace")
        encoding_warning = "非标准 UTF-8 编码，巡检已使用替换字符解码"
    newline = "\r\n" if b"\r\n" in body else "\n"
    return TextFile(
        text=text.replace("\r\n", "\n"),
        newline=newline,
        bom=bom,
        raw_bytes=raw_bytes,
        encoding_warning=encoding_warning,
    )


def _atomic_write(path: Path, text: str, newline: str = "\n", bom: bool = False) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    rendered = text.replace("\r\n", "\n").replace("\n", newline)
    payload = rendered.encode("utf-8")
    if bom:
        payload = codecs.BOM_UTF8 + payload
    fd, temp_name = tempfile.mkstemp(prefix=f".{path.name}.", suffix=".tmp", dir=path.parent)
    try:
        with os.fdopen(fd, "wb") as handle:
            handle.write(payload)
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(temp_name, path)
    except BaseException:
        try:
            os.unlink(temp_name)
        except FileNotFoundError:
            pass
        raise


def _load_claude_pointer_template() -> str:
    tpl_path = Path(__file__).resolve().parent.parent / "assets" / "claude-pointer.md.tpl"
    if tpl_path.is_file():
        return _read_text(tpl_path, strict=True).text
    return DEFAULT_CLAUDE_POINTER


def _safe_resolve(path: Path) -> Path | None:
    try:
        return path.resolve()
    except (OSError, ValueError):
        return None


def _safe_exists(path: Path | None) -> bool:
    if path is None:
        return False
    try:
        return path.exists()
    except (OSError, ValueError):
        return False


def _match_fence_open(line: str) -> tuple[str, int] | None:
    """CommonMark fence opener: backtick info strings cannot contain backticks."""
    m = FENCE_OPEN_RE.match(line)
    if not m:
        return None
    fence, info = m.group(1), m.group(2)
    if fence[0] == "`" and "`" in info:
        return None
    return fence[0], len(fence)


def _make_fence_close_re(fence_char: str, fence_len: int) -> re.Pattern[str]:
    return re.compile(rf"^ {{0,3}}{re.escape(fence_char)}{{{fence_len},}}\s*$")


def _mask_inline_code_line(line: str) -> str:
    """Replace inline code spans on a single line with spaces, preserving exact character offsets."""
    if "`" not in line:
        return line
    chars = list(line)
    n = len(chars)
    i = 0
    while i < n:
        if chars[i] != "`":
            i += 1
            continue
        j = i
        while j < n and chars[j] == "`":
            j += 1
        ticks = j - i
        k = j
        matched_end = -1
        while k < n:
            if chars[k] == "`":
                m = k
                while m < n and chars[m] == "`":
                    m += 1
                if m - k == ticks:
                    matched_end = m
                    break
                k = m
            else:
                k += 1
        if matched_end != -1:
            for pos in range(i, matched_end):
                chars[pos] = " "
            i = matched_end
        else:
            i = j
    return "".join(chars)


def _mask_code_preserve_offsets(text: str) -> str:
    """Replace fenced code blocks and inline code spans with spaces while keeping exact offsets."""
    out: list[str] = []
    in_fence = False
    close_re: re.Pattern[str] | None = None
    for raw_line in text.splitlines(keepends=True):
        line_body = raw_line.rstrip("\r\n")
        eol = raw_line[len(line_body) :]
        if not in_fence:
            opened = _match_fence_open(line_body)
            if opened is not None:
                in_fence = True
                close_re = _make_fence_close_re(*opened)
                out.append(" " * len(line_body) + eol)
            else:
                out.append(_mask_inline_code_line(line_body) + eol)
        else:
            out.append(" " * len(line_body) + eol)
            assert close_re is not None
            if close_re.match(line_body):
                in_fence = False
                close_re = None
    return "".join(out)


def inspect_project_log_markers(text: str) -> MarkerStatus:
    """Validate project-log managed block markers without modifying content.

    Ignores markers inside fenced code blocks or inline code spans while keeping
    exact offsets into the original text for verbatim extraction.
    """
    scannable = _mask_code_preserve_offsets(text)
    begins = list(PROMPT_BEGIN_RE.finditer(scannable))
    ends = list(PROMPT_END_RE.finditer(scannable))
    raw_begins = len(RAW_BEGIN_RE.findall(scannable))
    raw_ends = len(RAW_END_RE.findall(scannable))

    if raw_begins == 0 and raw_ends == 0:
        return MarkerStatus(state="absent", schema=None, block=None, reason=None)

    if len(begins) != raw_begins or len(ends) != raw_ends:
        return MarkerStatus(
            state="invalid",
            schema=None,
            block=None,
            reason="检测到语法残缺或未闭合的 project-log 托管标记",
        )
    if len(begins) != 1 or len(ends) != 1:
        return MarkerStatus(
            state="invalid",
            schema=None,
            block=None,
            reason=f"project-log 托管标记数量异常（begin={len(begins)}, end={len(ends)}，存在残缺、重复或嵌套）",
        )
    if begins[0].end() > ends[0].start():
        return MarkerStatus(
            state="invalid",
            schema=None,
            block=None,
            reason="project-log 托管标记顺序错乱（end 出现在 begin 之前）",
        )

    start = begins[0].start()
    end = ends[0].end()
    return MarkerStatus(
        state="valid",
        schema=begins[0].group(1),
        block=text[start:end],
        reason=None,
        start=start,
        end=end,
    )


def _strip_project_log_block_preserve_lines(text: str, status: MarkerStatus) -> str:
    if status.state != "valid" or status.start is None or status.end is None:
        return text
    segment = text[status.start : status.end]
    blanked = "\n" * segment.count("\n")
    return text[: status.start] + blanked + text[status.end :]


def _walk_markdown_dir(base_dir: Path, root: Path, found: set[str]) -> None:
    if not base_dir.is_dir() or _is_link_or_junction(base_dir):
        return
    for current, dirnames, filenames in os.walk(base_dir, followlinks=False):
        cur_path = Path(current)
        dirnames[:] = [
            d
            for d in dirnames
            if d not in IGNORED_SCAN_DIRS and not _is_link_or_junction(cur_path / d)
        ]
        for fname in filenames:
            if not fname.lower().endswith(".md"):
                continue
            fpath = cur_path / fname
            if fpath.is_file():
                try:
                    rel = fpath.relative_to(root).as_posix()
                except ValueError:
                    continue
                found.add(rel)


def discover_markdown_files(root: Path) -> tuple[list[str], bool]:
    """Discover project Markdown files while skipping ignored runtime/data corpora."""
    is_git = _is_git_repo_root(root)
    found: set[str] = set()

    if is_git:
        res = _run_git(
            root,
            ["ls-files", "-z", "--cached", "--others", "--exclude-standard", "--", "*.md", "*.MD"],
        )
        if res.returncode == 0:
            for item in res.stdout.split(b"\x00"):
                if not item:
                    continue
                rel = item.decode("utf-8", errors="replace").replace("\\", "/")
                parts = Path(rel).parts
                if any(p in IGNORED_SCAN_DIRS for p in parts[:-1]):
                    continue
                if (root / rel).is_file():
                    found.add(rel)

        # Always include local-only root docs and key project-doc directories even when gitignored.
        for child in root.iterdir():
            if child.is_file() and child.name.lower().endswith(".md"):
                found.add(child.name)
            elif child.is_dir() and child.name.lower() in {".log", "docs", "archive", "plans"}:
                _walk_markdown_dir(child, root, found)
    else:
        _walk_markdown_dir(root, root, found)

    return sorted(found), is_git


def classify_doc(rel_posix: str, text: str) -> str:
    """Classify a Markdown path into active, protected, log, archive, or plans."""
    parts = Path(rel_posix).parts
    lower_parts = [p.lower() for p in parts]
    name_lower = lower_parts[-1]

    if lower_parts[0] == ".log":
        return "log"
    if "archive" in lower_parts[:-1]:
        return "archive"
    head = "\n".join(text.splitlines()[:10])
    if SUPERSEDED_HEADER_RE.search(head):
        return "archive"
    if "plans" in lower_parts[:-1] or (
        len(lower_parts) >= 2 and lower_parts[0] == "docs" and lower_parts[1] == "superpowers"
    ):
        return "plans"
    if name_lower in PROTECTED_FILENAMES or "adr" in lower_parts[:-1]:
        return "protected"
    return "active"


def _budget_status(byte_count: int) -> str:
    if byte_count > ROOT_ERROR_BYTES:
        return "error"
    if byte_count > ROOT_WARN_BYTES:
        return "warn"
    return "ok"


def _is_claude_pointer_shell(text: str, marker: MarkerStatus) -> bool:
    stripped = _strip_project_log_block_preserve_lines(text, marker)
    non_empty = [line.strip() for line in stripped.splitlines() if line.strip()]
    body = "\n".join(non_empty)
    return (
        len(non_empty) <= 6
        and len(body.encode("utf-8")) <= 512
        and "agents.md" in body.lower()
    )


def _compute_overlap_ratio(text_a: str, text_b: str) -> float:
    def norm_lines(t: str) -> set[str]:
        out: set[str] = set()
        for raw in t.splitlines():
            s = re.sub(r"^[#>*\-+\d.\s]+", "", raw.strip()).strip("` ")
            s = re.sub(r"\s+", " ", s).lower()
            if len(s) >= 10:
                out.add(s)
        return out

    def token_bigrams(t: str) -> set[tuple[str, str]]:
        tokens = re.findall(r"[a-z0-9_./-]{3,}|[\u4e00-\u9fff]{2,}", t.lower())
        if len(tokens) < 2:
            return set()
        return {(tokens[i], tokens[i + 1]) for i in range(len(tokens) - 1)}

    lines_a, lines_b = norm_lines(text_a), norm_lines(text_b)
    line_ratio = (
        len(lines_a & lines_b) / min(len(lines_a), len(lines_b))
        if lines_a and lines_b
        else 0.0
    )

    bg_a, bg_b = token_bigrams(text_a), token_bigrams(text_b)
    bg_ratio = (
        len(bg_a & bg_b) / min(len(bg_a), len(bg_b))
        if bg_a and bg_b
        else 0.0
    )
    return round(max(line_ratio, bg_ratio), 3)


def _extract_blocks(rel_posix: str, text: str) -> list[dict[str, Any]]:
    """Extract normalized fenced code blocks and multi-line paragraphs for duplicate detection."""
    blocks: list[dict[str, Any]] = []
    lines = text.splitlines()
    in_fence = False
    fence_start = 0
    fence_lines: list[str] = []

    para_start = 0
    para_lines: list[str] = []

    def flush_para() -> None:
        nonlocal para_start, para_lines
        if not para_lines:
            return
        norm_lines = [re.sub(r"\s+", " ", ln.strip()) for ln in para_lines if ln.strip()]
        # Skip pure separator/rule blocks
        meaningful = [ln for ln in norm_lines if not re.fullmatch(r"[-:|=\s]+", ln)]
        joined = "\n".join(meaningful)
        byte_len = len(joined.encode("utf-8"))
        if (len(meaningful) >= 3 and byte_len >= 120) or byte_len >= 160:
            digest = hashlib.sha256(f"paragraph:{joined}".encode("utf-8")).hexdigest()[:12]
            blocks.append(
                {
                    "hash": digest,
                    "kind": "paragraph",
                    "file": rel_posix,
                    "line": para_start,
                    "line_count": len(meaningful),
                    "char_count": len(joined),
                    "preview": joined.replace("\n", " ")[:100],
                }
            )
        para_start = 0
        para_lines = []

    close_re: re.Pattern[str] | None = None
    for idx, line in enumerate(lines, start=1):
        if not in_fence:
            opened = _match_fence_open(line)
            if opened is not None:
                flush_para()
                in_fence = True
                close_re = _make_fence_close_re(*opened)
                fence_start = idx
                fence_lines = []
                continue
            stripped = line.strip()
            if not stripped or stripped.startswith("#"):
                flush_para()
            else:
                if not para_lines:
                    para_start = idx
                para_lines.append(line)
        else:
            assert close_re is not None
            if close_re.match(line):
                norm_lines = [re.sub(r"[ \t]+", " ", ln.strip()) for ln in fence_lines if ln.strip()]
                joined = "\n".join(norm_lines)
                if (len(norm_lines) >= 2 and len(joined) >= 60) or (
                    len(norm_lines) >= 3 and len(joined) >= 40
                ):
                    digest = hashlib.sha256(f"code_block:{joined}".encode("utf-8")).hexdigest()[:12]
                    blocks.append(
                        {
                            "hash": digest,
                            "kind": "code_block",
                            "file": rel_posix,
                            "line": fence_start,
                            "line_count": len(norm_lines),
                            "char_count": len(joined),
                            "preview": joined.replace("\n", " ")[:100],
                        }
                    )
                in_fence = False
                close_re = None
                fence_lines = []
            else:
                fence_lines.append(line)

    flush_para()
    return blocks


def _iter_non_fenced_lines(text: str) -> list[tuple[int, str]]:
    """Return (1-based line_no, line_text) pairs outside fenced code blocks."""
    out: list[tuple[int, str]] = []
    in_fence = False
    close_re: re.Pattern[str] | None = None
    for idx, line in enumerate(text.splitlines(), start=1):
        if not in_fence:
            opened = _match_fence_open(line)
            if opened is not None:
                in_fence = True
                close_re = _make_fence_close_re(*opened)
                continue
            out.append((idx, line))
        else:
            assert close_re is not None
            if close_re.match(line):
                in_fence = False
                close_re = None
    return out


def _clean_md_target(raw: str) -> str | None:
    target = raw.strip()
    if not target:
        return None
    if target.startswith("<") and ">" in target:
        target = target[1 : target.index(">")].strip()
    else:
        target = target.split()[0].strip()
    lower = target.lower()
    if not target or target.startswith("#") or lower.startswith(EXTERNAL_SCHEMES):
        return None
    target = target.split("#", 1)[0].split("?", 1)[0]
    target = unquote(target).strip()
    if not target:
        return None
    if any(ch in target for ch in ("<", ">", "{", "}", "*", "$", "|", ":")):
        return None
    if "..." in target:
        return None
    return target


def _is_candidate_repo_path(token: str, existing_top_dirs: set[str]) -> bool:
    if not token or any(ch.isspace() for ch in token):
        return False
    if "://" in token or "@" in token:
        return False
    if re.match(r"^[A-Za-z]:[/\\]", token):
        return False
    norm = token.replace("\\", "/")
    if norm.startswith(("/", "~", "-")):
        return False
    if "/" not in norm:
        return False
    if any(ch in norm for ch in ("*", "?", "<", ">", "{", "}", "$", "|", "\"", "'", "=", ",", ";", "(", ")")):
        return False
    if "..." in norm:
        return False
    lower = norm.lower()
    if any(ph in lower for ph in PLACEHOLDER_SEGMENTS):
        return False
    suffix = Path(norm).suffix.lower()
    if suffix not in KNOWN_FILE_EXTS:
        return False
    if norm.startswith(("./", "../")):
        return True
    first = norm.split("/", 1)[0]
    return first in existing_top_dirs or first in STANDARD_REPO_TOP_DIRS


def _git_ignored_paths(root: Path, rel_paths: Sequence[str]) -> set[str]:
    if not rel_paths:
        return set()
    payload = ("\n".join(rel_paths) + "\n").encode("utf-8")
    res = _run_git(root, ["check-ignore", "--stdin"], input_bytes=payload)
    if res.returncode not in (0, 1):
        return set()
    return {
        line.strip().replace("\\", "/")
        for line in res.stdout.decode("utf-8", errors="replace").splitlines()
        if line.strip()
    }


def _inspect_scratch_workbench(root: Path) -> dict[str, Any]:
    """Read-only inspection of .scratch/ as a protected local engineering workbench."""
    scratch_dir = root / ".scratch"
    if not scratch_dir.is_dir() or _is_link_or_junction(scratch_dir):
        return {
            "exists": False,
            "path": ".scratch",
            "status": "absent",
            "notice": SCRATCH_WORKBENCH_NOTICE,
            "has_index_md": False,
            "entries": [],
            "total_entries": 0,
            "truncated": False,
        }

    has_index_md = (scratch_dir / "INDEX.md").is_file()
    children = sorted(scratch_dir.iterdir(), key=lambda p: p.name.lower())
    entries: list[dict[str, Any]] = []
    for child in children[:SCRATCH_ENTRIES_LIMIT]:
        is_link = _is_link_or_junction(child)
        is_dir = child.is_dir() and not is_link
        hints: list[str] = []
        if is_dir:
            if (child / "issues").is_dir():
                hints.append("issues/")
            if (child / "spec.md").is_file():
                hints.append("spec.md")
            if (child / "evidence").is_dir():
                hints.append("evidence/")
            if (child / "fixtures").is_dir():
                hints.append("fixtures/")
        entries.append(
            {
                "name": child.name,
                "kind": "dir" if is_dir else "file",
                "hints": hints,
            }
        )

    return {
        "exists": True,
        "path": ".scratch",
        "status": "protected_workbench",
        "notice": SCRATCH_WORKBENCH_NOTICE,
        "has_index_md": has_index_md,
        "entries": entries,
        "total_entries": len(children),
        "truncated": len(children) > SCRATCH_ENTRIES_LIMIT,
    }


def _collect_untracked_clues(root: Path, is_git: bool) -> dict[str, Any]:
    """Read-only list of non-ignored Git untracked paths (excluding .log/ and .scratch/)."""
    if not is_git:
        return {
            "available": False,
            "entries": [],
            "total_count": 0,
            "truncated": False,
            "limit": UNTRACKED_CLUES_LIMIT,
        }

    res = _run_git(root, ["status", "--porcelain", "-z"])
    if res.returncode != 0:
        return {
            "available": False,
            "entries": [],
            "total_count": 0,
            "truncated": False,
            "limit": UNTRACKED_CLUES_LIMIT,
        }

    untracked: list[str] = []
    tokens = res.stdout.split(b"\x00")
    i = 0
    while i < len(tokens):
        tok = tokens[i]
        i += 1
        if not tok:
            continue
        # In porcelain -z, rename/copy entries carry an extra NUL-terminated original path.
        if len(tok) >= 3 and (tok[0:1] in (b"R", b"C") or tok[1:2] in (b"R", b"C")):
            i += 1
            continue
        if tok.startswith(b"?? "):
            rel = tok[3:].decode("utf-8", errors="replace").replace("\\", "/")
            top = rel.rstrip("/").split("/", 1)[0].lower()
            if top in {".log", ".scratch"}:
                continue
            untracked.append(rel)

    untracked.sort()
    return {
        "available": True,
        "entries": untracked[:UNTRACKED_CLUES_LIMIT],
        "total_count": len(untracked),
        "truncated": len(untracked) > UNTRACKED_CLUES_LIMIT,
        "limit": UNTRACKED_CLUES_LIMIT,
    }


def _collect_workspace_clues(root: Path, is_git: bool) -> dict[str, Any]:
    return {
        "scratch_workbench": _inspect_scratch_workbench(root),
        "untracked_clues": _collect_untracked_clues(root, is_git),
    }


def analyze_project(root: Path) -> dict[str, Any]:
    """Run read-only project documentation audit and return structured report."""
    rel_files, is_git = discover_markdown_files(root)
    existing_top_dirs = {
        child.name for child in root.iterdir() if child.is_dir() and child.name not in IGNORED_SCAN_DIRS
    }

    docs: list[dict[str, Any]] = []
    doc_texts: dict[str, str] = {}
    doc_categories: dict[str, str] = {}
    encoding_warnings: list[dict[str, str]] = []

    for rel in rel_files:
        fpath = root / rel
        tf = _read_text(fpath, strict=False)
        cat = classify_doc(rel, tf.text)
        is_root_agent = len(Path(rel).parts) == 1 and Path(rel).name.lower() in {"agents.md", "claude.md"}
        doc_texts[rel] = tf.text
        doc_categories[rel] = cat
        if tf.encoding_warning:
            encoding_warnings.append({"file": rel, "message": tf.encoding_warning})

        entry: dict[str, Any] = {
            "file": rel,
            "category": cat,
            "is_root_agent": is_root_agent,
            "bytes": tf.raw_bytes,
            "lines": len(tf.text.splitlines()),
        }
        if is_root_agent:
            entry["budget_status"] = _budget_status(tf.raw_bytes)
        docs.append(entry)

    # Root AGENTS.md vs CLAUDE.md inspection
    root_files_info: dict[str, dict[str, Any]] = {}
    for fname in ("AGENTS.md", "CLAUDE.md"):
        fpath = root / fname
        if fpath.exists() or _is_link_or_junction(fpath):
            is_link = _is_link_or_junction(fpath)
            link_target = None
            if is_link:
                try:
                    link_target = os.readlink(fpath)
                except OSError:
                    link_target = "<unreadable>"
            tf = _read_text(fpath, strict=False) if fpath.is_file() else TextFile("")
            marker = inspect_project_log_markers(tf.text)
            info: dict[str, Any] = {
                "exists": True,
                "is_symlink": is_link,
                "symlink_target": link_target,
                "bytes": tf.raw_bytes,
                "lines": len(tf.text.splitlines()),
                "budget_status": _budget_status(tf.raw_bytes),
                "project_log_state": marker.state,
                "project_log_schema": marker.schema,
                "project_log_reason": marker.reason,
            }
            if fname == "CLAUDE.md":
                info["is_pointer_shell"] = _is_claude_pointer_shell(tf.text, marker)
            root_files_info[fname] = info
        else:
            root_files_info[fname] = {
                "exists": False,
                "is_symlink": False,
                "symlink_target": None,
                "bytes": 0,
                "lines": 0,
                "budget_status": "ok",
                "project_log_state": "absent",
                "project_log_schema": None,
                "project_log_reason": None,
            }

    agents_vs_claude: dict[str, Any] = {
        "claude_is_pointer_shell": root_files_info["CLAUDE.md"].get("is_pointer_shell", False),
        "overlap_ratio": None,
        "duplication_warning": None,
    }
    if root_files_info["AGENTS.md"]["exists"] and root_files_info["CLAUDE.md"]["exists"]:
        if not agents_vs_claude["claude_is_pointer_shell"]:
            a_text = doc_texts.get("AGENTS.md") or _read_text(root / "AGENTS.md", strict=False).text
            c_text = doc_texts.get("CLAUDE.md") or _read_text(root / "CLAUDE.md", strict=False).text
            a_clean = _strip_project_log_block_preserve_lines(a_text, inspect_project_log_markers(a_text))
            c_clean = _strip_project_log_block_preserve_lines(c_text, inspect_project_log_markers(c_text))
            ratio = _compute_overlap_ratio(a_clean, c_clean)
            agents_vs_claude["overlap_ratio"] = ratio
            if ratio >= 0.20 or len(c_clean.strip().encode("utf-8")) > 600:
                agents_vs_claude["duplication_warning"] = (
                    f"CLAUDE.md 尚未收敛为 AGENTS.md 指针壳（重叠率 {ratio:.1%}，正文约 {len(c_clean.strip().encode('utf-8'))} B），建议运行 slim-claude 收敛。"
                )

    # Cross-file duplicate blocks, dead links, dead backticked paths, private drives, stale nav refs
    block_groups: dict[str, list[dict[str, Any]]] = defaultdict(list)
    dead_links: list[dict[str, Any]] = []
    candidate_dead_backticks: list[dict[str, Any]] = []
    private_drive_paths: list[dict[str, Any]] = []
    stale_nav_references: list[dict[str, Any]] = []

    active_docs = [d["file"] for d in docs if d["category"] == "active"]

    for rel in active_docs:
        raw_text = doc_texts[rel]
        doc_path = root / rel
        marker = inspect_project_log_markers(raw_text)
        clean_text = _strip_project_log_block_preserve_lines(raw_text, marker)

        # 1. Cross-file repeated paragraphs / fenced code blocks
        for blk in _extract_blocks(rel, clean_text):
            block_groups[blk["hash"]].append(blk)

        # 2. Private Windows drive letters across all lines of active docs
        for line_no, line in enumerate(raw_text.splitlines(), start=1):
            seen_on_line: set[str] = set()
            for pattern in (FILE_URI_DRIVE_RE, WINDOWS_DRIVE_RE):
                for m in pattern.finditer(line):
                    hit = m.group(0)
                    if GENERIC_DRIVE_PLACEHOLDER_RE.match(hit):
                        continue
                    if hit not in seen_on_line:
                        seen_on_line.add(hit)
                        private_drive_paths.append(
                            {"file": rel, "line": line_no, "match": hit}
                        )

        # 3. Dead relative Markdown links & stale nav refs & backticked local paths
        for line_no, line in _iter_non_fenced_lines(clean_text):
            line_no_code = INLINE_CODE_RE.sub("", line)
            for m in MD_LINK_RE.finditer(line_no_code):
                target = _clean_md_target(m.group(1))
                if target is None:
                    continue
                resolved = _safe_resolve(
                    root / target.lstrip("/")
                    if target.startswith("/")
                    else doc_path.parent / target
                )
                if not _safe_exists(resolved):
                    dead_links.append(
                        {"file": rel, "line": line_no, "target": target, "kind": "markdown_link"}
                    )
                else:
                    assert resolved is not None
                    try:
                        rel_target = resolved.relative_to(root).as_posix()
                    except ValueError:
                        rel_target = None
                    if rel_target and rel_target in doc_categories:
                        tcat = doc_categories[rel_target]
                        if tcat in {"plans", "archive"}:
                            stale_nav_references.append(
                                {
                                    "file": rel,
                                    "line": line_no,
                                    "target": target,
                                    "resolved": rel_target,
                                    "target_category": tcat,
                                }
                            )

            for m in INLINE_CODE_RE.finditer(line):
                token = m.group(1).strip()
                if not _is_candidate_repo_path(token, existing_top_dirs):
                    continue
                norm = token.replace("\\", "/")
                if norm.startswith(("./", "../")):
                    candidates = [
                        _safe_resolve(doc_path.parent / norm),
                        _safe_resolve(root / norm),
                    ]
                    rel_for_ignore = norm.lstrip("./")
                else:
                    candidates = [
                        _safe_resolve(root / norm),
                        _safe_resolve(doc_path.parent / norm),
                    ]
                    if (
                        doc_path.parent != root
                        and doc_path.parent.name.lower() in {"references", "scripts", "assets"}
                    ):
                        candidates.append(_safe_resolve(doc_path.parent.parent / norm))
                    rel_for_ignore = norm
                resolved_ok = next((c for c in candidates if _safe_exists(c)), None)
                if resolved_ok is None:
                    candidate_dead_backticks.append(
                        {
                            "file": rel,
                            "line": line_no,
                            "target": token,
                            "rel_for_ignore": rel_for_ignore,
                        }
                    )
                else:
                    try:
                        rel_target = resolved_ok.relative_to(root).as_posix()
                    except ValueError:
                        rel_target = None
                    if rel_target and rel_target in doc_categories:
                        tcat = doc_categories[rel_target]
                        if tcat in {"plans", "archive"}:
                            stale_nav_references.append(
                                {
                                    "file": rel,
                                    "line": line_no,
                                    "target": token,
                                    "resolved": rel_target,
                                    "target_category": tcat,
                                }
                            )

    # Filter out gitignored runtime/generated paths from backtick dead-path candidates
    dead_backtick_paths: list[dict[str, Any]] = []
    if candidate_dead_backticks:
        ignored = (
            _git_ignored_paths(root, [c["rel_for_ignore"] for c in candidate_dead_backticks])
            if is_git
            else set()
        )
        for item in candidate_dead_backticks:
            if item["rel_for_ignore"] not in ignored:
                dead_backtick_paths.append(
                    {"file": item["file"], "line": item["line"], "target": item["target"]}
                )

    duplicate_blocks: list[dict[str, Any]] = []
    for digest, items in block_groups.items():
        distinct_files = sorted({it["file"] for it in items})
        if len(distinct_files) >= 2:
            sample = items[0]
            duplicate_blocks.append(
                {
                    "hash": digest,
                    "kind": sample["kind"],
                    "file_count": len(distinct_files),
                    "line_count": sample["line_count"],
                    "char_count": sample["char_count"],
                    "preview": sample["preview"],
                    "occurrences": [{"file": it["file"], "line": it["line"]} for it in items],
                }
            )
    duplicate_blocks.sort(key=lambda x: (-x["file_count"], -x["char_count"], x["hash"]))

    # Hard errors & warnings summary
    hard_errors: list[dict[str, Any]] = []
    warnings: list[dict[str, Any]] = []

    for fname in ("AGENTS.md", "CLAUDE.md"):
        info = root_files_info[fname]
        if not info["exists"]:
            continue
        if info["budget_status"] == "error":
            hard_errors.append(
                {
                    "code": "root_budget_exceeded",
                    "file": fname,
                    "message": f"{fname} 体积 {info['bytes']} B 超过硬上限 {ROOT_ERROR_BYTES} B",
                }
            )
        elif info["budget_status"] == "warn":
            warnings.append(
                {
                    "code": "root_budget_warn",
                    "file": fname,
                    "message": f"{fname} 体积 {info['bytes']} B 超过建议上限 {ROOT_WARN_BYTES} B",
                }
            )
        if info["project_log_state"] == "invalid":
            hard_errors.append(
                {
                    "code": "broken_project_log_markers",
                    "file": fname,
                    "message": f"{fname}：{info['project_log_reason']}",
                }
            )

    if agents_vs_claude["duplication_warning"]:
        warnings.append(
            {
                "code": "claude_not_converged",
                "file": "CLAUDE.md",
                "message": agents_vs_claude["duplication_warning"],
            }
        )

    for dl in dead_links:
        hard_errors.append(
            {
                "code": "dead_markdown_link",
                "file": dl["file"],
                "line": dl["line"],
                "message": f"死链：{dl['target']}",
            }
        )

    for pd in private_drive_paths:
        hard_errors.append(
            {
                "code": "private_windows_drive",
                "file": pd["file"],
                "line": pd["line"],
                "message": f"私有盘符路径：{pd['match']}",
            }
        )

    for db in dead_backtick_paths:
        warnings.append(
            {
                "code": "dead_backtick_path",
                "file": db["file"],
                "line": db["line"],
                "message": f"疑似失效反引号路径：{db['target']}",
            }
        )

    for sn in stale_nav_references:
        warnings.append(
            {
                "code": "stale_nav_reference",
                "file": sn["file"],
                "line": sn["line"],
                "message": f"活跃文档引用了 {sn['target_category']} 文档：{sn['resolved']}",
            }
        )

    for ew in encoding_warnings:
        warnings.append(
            {
                "code": "encoding_warning",
                "file": ew["file"],
                "message": ew["message"],
            }
        )

    category_counts: dict[str, int] = defaultdict(int)
    for d in docs:
        category_counts[d["category"]] += 1

    workspace_clues = _collect_workspace_clues(root, is_git)

    return {
        "project_root": str(root),
        "is_git_repo": is_git,
        "thresholds": {
            "root_warn_bytes": ROOT_WARN_BYTES,
            "root_error_bytes": ROOT_ERROR_BYTES,
        },
        "summary": {
            "total_docs": len(docs),
            "by_category": dict(sorted(category_counts.items())),
            "hard_error_count": len(hard_errors),
            "warning_count": len(warnings),
            "duplicate_block_groups": len(duplicate_blocks),
            "dead_link_count": len(dead_links),
            "dead_backtick_path_count": len(dead_backtick_paths),
            "private_drive_count": len(private_drive_paths),
            "stale_nav_reference_count": len(stale_nav_references),
        },
        "root_agent_files": root_files_info,
        "agents_vs_claude": agents_vs_claude,
        "docs": docs,
        "duplicate_blocks": duplicate_blocks,
        "dead_links": dead_links,
        "dead_backtick_paths": dead_backtick_paths,
        "private_drive_paths": private_drive_paths,
        "stale_nav_references": stale_nav_references,
        "workspace_clues": workspace_clues,
        "hard_errors": hard_errors,
        "warnings": warnings,
    }


def _format_inspect_report(report: dict[str, Any]) -> str:
    s = report["summary"]
    lines: list[str] = []
    lines.append(f"=== Doc Slim Inspect: {report['project_root']} ===")
    cat_str = ", ".join(f"{k}={v}" for k, v in s["by_category"].items()) or "none"
    lines.append(
        f"Docs: {s['total_docs']} ({cat_str}) | Hard errors: {s['hard_error_count']} | Warnings: {s['warning_count']}"
    )
    lines.append("")

    lines.append("[1] Root Agent Files & project-log Managed Blocks")
    for fname in ("AGENTS.md", "CLAUDE.md"):
        info = report["root_agent_files"][fname]
        if not info["exists"]:
            lines.append(f"  - {fname}: (absent)")
            continue
        flag = info["budget_status"].upper()
        extra = ""
        if fname == "CLAUDE.md":
            extra = " | pointer_shell=yes" if info.get("is_pointer_shell") else " | pointer_shell=no"
        if info["is_symlink"]:
            extra += f" | SYMLINK->{info['symlink_target']}"
        pl_schema = f" (schema={info['project_log_schema']})" if info["project_log_schema"] else ""
        lines.append(
            f"  - {fname}: {info['bytes']} B, {info['lines']} lines [{flag}] | project-log={info['project_log_state']}{pl_schema}{extra}"
        )
        if info["project_log_reason"]:
            lines.append(f"    ! {info['project_log_reason']}")
    avc = report["agents_vs_claude"]
    if avc["duplication_warning"]:
        lines.append(f"  * {avc['duplication_warning']}")
    lines.append("")

    lines.append("[2] Markdown Inventory (grouped by category)")
    by_cat: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for d in report["docs"]:
        by_cat[d["category"]].append(d)
    for cat in ("active", "protected", "log", "plans", "archive"):
        items = by_cat.get(cat, [])
        if not items:
            continue
        items_sorted = sorted(items, key=lambda x: (-x["bytes"], x["file"]))
        lines.append(f"  <{cat}> ({len(items_sorted)} files)")
        for item in items_sorted[:20]:
            bflag = f" [{item['budget_status'].upper()}]" if item.get("budget_status") in {"warn", "error"} else ""
            lines.append(f"    - {item['file']}: {item['bytes']} B, {item['lines']} lines{bflag}")
        if len(items_sorted) > 20:
            lines.append(f"    ... (+{len(items_sorted) - 20} more; use --json for full list)")
    lines.append("")

    lines.append(f"[3] Cross-File Duplicate Blocks ({len(report['duplicate_blocks'])} groups)")
    if not report["duplicate_blocks"]:
        lines.append("  (none)")
    else:
        for grp in report["duplicate_blocks"][:12]:
            locs = ", ".join(f"{o['file']}:{o['line']}" for o in grp["occurrences"][:5])
            if len(grp["occurrences"]) > 5:
                locs += f" (+{len(grp['occurrences']) - 5})"
            lines.append(
                f"  - [{grp['kind']}] {grp['hash']} ({grp['file_count']} files, {grp['line_count']} lines): {locs}"
            )
            lines.append(f"    preview: {grp['preview']}")
        if len(report["duplicate_blocks"]) > 12:
            lines.append(f"  ... (+{len(report['duplicate_blocks']) - 12} more groups)")
    lines.append("")

    lines.append(f"[4] Dead Links ({len(report['dead_links'])}) & Suspicious Backtick Paths ({len(report['dead_backtick_paths'])})")
    if not report["dead_links"] and not report["dead_backtick_paths"]:
        lines.append("  (none)")
    else:
        for dl in report["dead_links"][:20]:
            lines.append(f"  - [ERROR link] {dl['file']}:{dl['line']} -> {dl['target']}")
        if len(report["dead_links"]) > 20:
            lines.append(f"  ... (+{len(report['dead_links']) - 20} more dead links)")
        for db in report["dead_backtick_paths"][:20]:
            lines.append(f"  - [WARN path]  {db['file']}:{db['line']} -> `{db['target']}`")
        if len(report["dead_backtick_paths"]) > 20:
            lines.append(f"  ... (+{len(report['dead_backtick_paths']) - 20} more backtick paths)")
    lines.append("")

    lines.append(f"[5] Hardcoded Private Windows Drive Paths ({len(report['private_drive_paths'])})")
    if not report["private_drive_paths"]:
        lines.append("  (none)")
    else:
        for pd in report["private_drive_paths"][:20]:
            lines.append(f"  - [ERROR] {pd['file']}:{pd['line']} -> {pd['match']}")
        if len(report["private_drive_paths"]) > 20:
            lines.append(f"  ... (+{len(report['private_drive_paths']) - 20} more)")
    lines.append("")

    lines.append(f"[6] Active Navigation Referencing plans/ or archive/ ({len(report['stale_nav_references'])})")
    if not report["stale_nav_references"]:
        lines.append("  (none)")
    else:
        for sn in report["stale_nav_references"][:20]:
            lines.append(
                f"  - [WARN] {sn['file']}:{sn['line']} -> {sn['resolved']} ({sn['target_category']})"
            )
        if len(report["stale_nav_references"]) > 20:
            lines.append(f"  ... (+{len(report['stale_nav_references']) - 20} more)")

    lines.append("")
    lines.append("[7] Workspace Clues (read-only; non-blocking)")
    clues = report.get("workspace_clues", {})
    scratch = clues.get("scratch_workbench", {})
    if not scratch.get("exists"):
        lines.append("  - .scratch/ workbench: (absent)")
    else:
        idx_flag = "yes" if scratch.get("has_index_md") else "no"
        lines.append(
            f"  - .scratch/ workbench: PRESENT — {scratch['notice']} "
            f"(INDEX.md={idx_flag}, entries={scratch['total_entries']})"
        )
        for entry in scratch.get("entries", []):
            suffix = "/" if entry["kind"] == "dir" else ""
            hints_str = f" [{', '.join(entry['hints'])}]" if entry.get("hints") else ""
            lines.append(f"    * {entry['name']}{suffix}{hints_str}")
        if scratch.get("truncated"):
            extra = scratch["total_entries"] - len(scratch["entries"])
            lines.append(f"    ... (+{extra} more entries)")

    untracked = clues.get("untracked_clues", {})
    if not untracked.get("available"):
        lines.append("  - Git untracked clues: (not a git repo)")
    elif not untracked.get("entries"):
        lines.append("  - Git untracked clues (excludes .log/ and .scratch/): (none)")
    else:
        shown = len(untracked["entries"])
        total = untracked["total_count"]
        lines.append(
            f"  - Git untracked clues ({shown} shown / {total} total; excludes .log/ and .scratch/):"
        )
        for rel in untracked["entries"]:
            lines.append(f"    * {rel}")
        if untracked.get("truncated"):
            lines.append(f"    ... (+{total - shown} more; capped at {untracked['limit']})")

    return "\n".join(lines)


def _format_check_report(report: dict[str, Any]) -> str:
    passed = report["summary"]["hard_error_count"] == 0
    status = "PASS" if passed else "FAIL"
    lines = [
        f"Doc Slim Check [{status}]: {report['project_root']}",
        f"Hard errors: {report['summary']['hard_error_count']} | Warnings: {report['summary']['warning_count']}",
    ]
    if report["hard_errors"]:
        lines.append("Errors:")
        for err in report["hard_errors"][:30]:
            loc = f"{err['file']}:{err['line']}" if "line" in err else err["file"]
            lines.append(f"  - [{err['code']}] {loc}: {err['message']}")
        if len(report["hard_errors"]) > 30:
            lines.append(f"  ... (+{len(report['hard_errors']) - 30} more errors)")
    if report["warnings"]:
        lines.append("Warnings:")
        for warn in report["warnings"][:15]:
            loc = f"{warn['file']}:{warn['line']}" if "line" in warn else warn["file"]
            lines.append(f"  - [{warn['code']}] {loc}: {warn['message']}")
        if len(report["warnings"]) > 15:
            lines.append(f"  ... (+{len(report['warnings']) - 15} more warnings)")
    return "\n".join(lines)


def slim_claude(root: Path, *, dry_run: bool = False) -> dict[str, Any]:
    """Idempotently converge root CLAUDE.md into a pointer shell preserving project-log block."""
    agents_path = root / "AGENTS.md"
    claude_path = root / "CLAUDE.md"

    if not agents_path.is_file():
        raise DocSlimError("根目录缺少 AGENTS.md，拒绝收敛 CLAUDE.md。")

    if _is_link_or_junction(claude_path):
        raise DocSlimError(
            "CLAUDE.md 是符号链接或目录联接，拒绝修改以避免覆写链接目标（尤其是 AGENTS.md）。"
        )

    if claude_path.exists():
        if not claude_path.is_file():
            raise DocSlimError("CLAUDE.md 已存在但不是常规文件，拒绝修改。")
        try:
            if os.path.samefile(agents_path, claude_path):
                raise DocSlimError("CLAUDE.md 与 AGENTS.md 指向同一底层文件，拒绝修改。")
        except OSError:
            pass
        original = _read_text(claude_path, strict=True)
        marker = inspect_project_log_markers(original.text)
        if marker.state == "invalid":
            raise DocSlimError(f"CLAUDE.md 中 {marker.reason}，拒绝修改。")
        newline = original.newline
        bom = original.bom
        old_text = original.text
        existed = True
    else:
        marker = MarkerStatus(state="absent", schema=None, block=None, reason=None)
        newline = "\n"
        bom = False
        old_text = ""
        existed = False

    template = _load_claude_pointer_template().rstrip("\n")
    if marker.state == "valid" and marker.block is not None:
        new_text = f"{template}\n\n{marker.block.rstrip(chr(10))}\n"
    else:
        new_text = f"{template}\n"

    changed = (not existed) or (new_text != old_text)
    diff_lines = list(
        difflib.unified_diff(
            old_text.splitlines(keepends=True),
            new_text.splitlines(keepends=True),
            fromfile="CLAUDE.md (before)",
            tofile="CLAUDE.md (after)",
        )
    )

    if changed and not dry_run:
        _atomic_write(claude_path, new_text, newline=newline, bom=bom)

    return {
        "project_root": str(root),
        "claude_path": str(claude_path),
        "dry_run": dry_run,
        "existed": existed,
        "changed": changed,
        "preserved_project_log": marker.state == "valid",
        "project_log_schema": marker.schema,
        "bom": bom,
        "newline": "CRLF" if newline == "\r\n" else "LF",
        "before_bytes": len(old_text.encode("utf-8")),
        "after_bytes": len(new_text.encode("utf-8")),
        "diff": "".join(diff_lines),
    }


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="doc_slim.py",
        description="科研与工程仓库文档瘦身巡检、硬红线检查与 CLAUDE.md 单源收敛脚本（零第三方依赖）。",
    )
    parser.add_argument(
        "--project-root",
        default=None,
        help="目标项目根目录（缺省时自动取当前 Git 仓库根目录）",
    )

    subparsers = parser.add_subparsers(dest="command", required=True)

    p_inspect = subparsers.add_parser("inspect", help="只读巡检文档体量、重复块、死链、私有盘符、托管块与工作区线索")
    p_inspect.add_argument("--project-root", dest="sub_project_root", default=None, help="目标项目根目录")
    p_inspect.add_argument("--json", action="store_true", help="输出完整 JSON 报告")

    p_check = subparsers.add_parser("check", help="快速验收闸门（硬错误返回退出码 1，通过/仅警告返回 0）")
    p_check.add_argument("--project-root", dest="sub_project_root", default=None, help="目标项目根目录")
    p_check.add_argument("--json", action="store_true", help="输出 JSON 格式检查结果")

    p_slim = subparsers.add_parser("slim-claude", help="将根级 CLAUDE.md 幂等收敛为 AGENTS.md 指针壳并保留 project-log 块")
    p_slim.add_argument("--project-root", dest="sub_project_root", default=None, help="目标项目根目录")
    p_slim.add_argument("--dry-run", action="store_true", help="仅预览变更，不写入文件")
    p_slim.add_argument("--json", action="store_true", help="输出 JSON 格式结果")

    return parser


def main(argv: Sequence[str] | None = None) -> int:
    _configure_stdio()
    parser = _build_parser()
    args = parser.parse_args(argv)
    explicit_root = getattr(args, "sub_project_root", None) or args.project_root

    try:
        root = resolve_project_root(explicit_root)
        if args.command == "inspect":
            report = analyze_project(root)
            if args.json:
                print(json.dumps(report, ensure_ascii=False, indent=2))
            else:
                print(_format_inspect_report(report))
            return 0

        if args.command == "check":
            report = analyze_project(root)
            passed = report["summary"]["hard_error_count"] == 0
            if args.json:
                payload = {
                    "passed": passed,
                    "project_root": report["project_root"],
                    "summary": report["summary"],
                    "hard_errors": report["hard_errors"],
                    "warnings": report["warnings"],
                }
                print(json.dumps(payload, ensure_ascii=False, indent=2))
            else:
                print(_format_check_report(report))
            return 0 if passed else 1

        if args.command == "slim-claude":
            result = slim_claude(root, dry_run=args.dry_run)
            if args.json:
                print(json.dumps(result, ensure_ascii=False, indent=2))
            else:
                mode = "[DRY-RUN] " if result["dry_run"] else ""
                if not result["changed"]:
                    print(
                        f"{mode}CLAUDE.md 已是最新指针壳（无 diff，newline={result['newline']}, bom={result['bom']}）。"
                    )
                else:
                    action = "预计更新" if result["dry_run"] else "已更新"
                    pl_note = (
                        f"已原样保留 project-log 块（schema={result['project_log_schema'] or 'none'}）"
                        if result["preserved_project_log"]
                        else "未检测到 project-log 块"
                    )
                    print(
                        f"{mode}{action} CLAUDE.md（{result['before_bytes']} B -> {result['after_bytes']} B，"
                        f"newline={result['newline']}, bom={result['bom']}，{pl_note}）。"
                    )
                    if result["diff"]:
                        print(result["diff"].rstrip("\n"))
            return 0

        raise DocSlimError(f"未知子命令：{args.command}")
    except DocSlimError as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
