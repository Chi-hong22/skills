#!/usr/bin/env python3
"""Input: 热词文件路径（assets/hotwords.txt）与待解析/新增的热词字符串。
Output: 去重后的热词列表与增量写回结果。
Pos: funasr-transcribe 技能的热词库读写与去重同步工具模块。
一旦本文件被更新，务必更新开头注释与 scripts/README.md。
"""
from __future__ import annotations

import re
from pathlib import Path
from typing import Iterable


def dedupe_words(items: Iterable[str]) -> list[str]:
    """按大小写不敏感顺序去重并保留首次出现的写法。"""
    result: list[str] = []
    seen: set[str] = set()
    for raw in items:
        word = raw.strip()
        if not word:
            continue
        key = word.lower()
        if key not in seen:
            seen.add(key)
            result.append(word)
    return result


def parse_word_list(raw: str | None) -> list[str]:
    """解析以中英文逗号、分号或换行分隔的词条字符串。"""
    if not raw:
        return []
    return dedupe_words(re.split(r"[,，;；\r\n]+", raw))


def load_hotwords(path: Path) -> list[str]:
    """读取热词文件，跳过空行与 # 注释并去重。"""
    if not path.is_file():
        return []
    raw_lines = [
        line
        for line in path.read_text(encoding="utf-8").splitlines()
        if line.strip() and not line.strip().startswith("#")
    ]
    return dedupe_words(raw_lines)


def append_hotwords_to_file(path: Path, new_words: Iterable[str], group: str) -> list[str]:
    """将去重后的新热词追加到指定分组下（精确匹配分组标题行）。"""
    existing_keys = {w.lower() for w in load_hotwords(path)}
    to_add = [w for w in dedupe_words(new_words) if w.lower() not in existing_keys]
    if not to_add:
        return []

    path.parent.mkdir(parents=True, exist_ok=True)
    text = path.read_text(encoding="utf-8") if path.is_file() else ""
    group_header = f"# {group.strip()}"
    lines = text.splitlines()

    # 精确匹配整行分组标题，避免子串前缀误命中
    group_idx = next(
        (i for i, ln in enumerate(lines) if ln.strip() == group_header),
        None,
    )

    if group_idx is not None:
        insert_at = len(lines)
        for j in range(group_idx + 1, len(lines)):
            if lines[j].strip().startswith("#"):
                insert_at = j
                break
        while insert_at > group_idx + 1 and not lines[insert_at - 1].strip():
            insert_at -= 1
        lines[insert_at:insert_at] = to_add
        updated = "\n".join(lines).rstrip() + "\n"
    else:
        if lines and lines[-1].strip():
            lines.append("")
        lines.append(group_header)
        lines.extend(to_add)
        updated = "\n".join(lines).rstrip() + "\n"

    path.write_text(updated, encoding="utf-8")
    return to_add
