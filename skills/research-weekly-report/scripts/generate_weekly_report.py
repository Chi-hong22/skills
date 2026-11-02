#!/usr/bin/env python3
"""
科研周报生成辅助脚本

功能：
- 自动定位上一份周报并解析其时间范围
- 基于历史周报与当前日志确定本次候选覆盖范围
- 输出候选范围摘要，并在交互环境中要求用户确认
- 从候选日志中提取 tags
- 生成周报模板骨架；主题清单确认和正文撰写由上层 AI 按 skill 执行

Input: 日报文件或文件夹路径，可选历史周报路径或周报根目录
Output: 周报模板 Markdown 文件
Pos: 辅助 AI 生成周报的工具脚本，负责确定性范围判定与模板骨架生成
"""

import argparse
import re
import sys
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from pathlib import Path
from typing import List, Optional, Set, Tuple

import frontmatter
import yaml


TIME_RANGE_PATTERN = re.compile(
    r"(?:\*\*)?时间范围(?:\*\*)?[:：]\s*(\d{4}-\d{2}-\d{2})\s*至\s*(\d{4}-\d{2}-\d{2})"
)
DATE_TOKEN_PATTERN = re.compile(r"(?<!\d)(\d{8}|\d{6})(?!\d)")


@dataclass
class LogInfo:
    path: Path
    date: datetime


@dataclass
class WeeklyReportInfo:
    path: Path
    start_date: datetime
    end_date: datetime


def configureConsoleEncoding() -> None:
    """
    在 Windows 终端中显式使用 UTF-8，避免中文输出乱码。
    """
    for stream_name in ("stdout", "stderr"):
        stream = getattr(sys, stream_name, None)
        if stream is not None and hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8")


def parseDateString(raw_value) -> Optional[datetime]:
    """
    将多种日期输入解析为 datetime（仅保留日期部分）。
    """
    if isinstance(raw_value, datetime):
        return datetime(raw_value.year, raw_value.month, raw_value.day)

    if isinstance(raw_value, date):
        return datetime(raw_value.year, raw_value.month, raw_value.day)

    if not isinstance(raw_value, str):
        return None

    normalized_value = raw_value.strip()

    date_match = re.search(r"(\d{4})[-/.](\d{2})[-/.](\d{2})", normalized_value)
    if date_match:
        year, month, day = map(int, date_match.groups())
        return datetime(year, month, day)

    digit_match = DATE_TOKEN_PATTERN.search(normalized_value)
    if not digit_match:
        return None

    token = digit_match.group(1)
    try:
        if len(token) == 8:
            return datetime.strptime(token, "%Y%m%d")
        return datetime.strptime(token, "%y%m%d")
    except ValueError:
        return None


def extractDateFromDailyLog(log_path: Path) -> Optional[datetime]:
    """
    优先从文件名提取日期，失败时再尝试从 frontmatter 读取日期。
    """
    matches = DATE_TOKEN_PATTERN.findall(log_path.stem)
    for token in reversed(matches):
        parsed_date = parseDateString(token)
        if parsed_date is not None:
            return parsed_date

    try:
        with open(log_path, "r", encoding="utf-8") as file_handle:
            post = frontmatter.load(file_handle)
    except Exception as exc:
        print(f"警告: 无法解析文件日期 {log_path}: {exc}", file=sys.stderr)
        return None

    for key in ("创建时间", "日期", "date"):
        parsed_date = parseDateString(post.metadata.get(key))
        if parsed_date is not None:
            return parsed_date

    return None


def collectDailyLogPaths(input_path: Path) -> List[Path]:
    """
    收集输入路径下的日报 Markdown 文件，排除已有周报文件。
    """
    if input_path.is_file():
        return [input_path]

    return sorted(
        [
            path
            for path in input_path.rglob("*.md")
            if not path.name.startswith("周报_")
        ]
    )


def collectLogInfos(daily_log_paths: List[Path]) -> List[LogInfo]:
    """
    收集所有带日期的日报信息。
    """
    log_infos = []

    for log_path in daily_log_paths:
        parsed_date = extractDateFromDailyLog(log_path)
        if parsed_date is None:
            print(f"警告: 无法确定日志日期，已跳过 {log_path}", file=sys.stderr)
            continue

        log_infos.append(LogInfo(path=log_path, date=parsed_date))

    return sorted(log_infos, key=lambda item: (item.date, item.path.name))


def extractTagsFromDailyLogs(daily_log_paths: List[Path]) -> Set[str]:
    """
    从日报文件中提取 tags。
    """
    all_tags = set()

    for log_path in daily_log_paths:
        if not log_path.exists():
            print(f"警告: 文件不存在 {log_path}", file=sys.stderr)
            continue

        try:
            with open(log_path, "r", encoding="utf-8") as file_handle:
                post = frontmatter.load(file_handle)

            raw_tags = post.metadata.get("tags")
            if isinstance(raw_tags, list):
                all_tags.update(raw_tags)
            elif isinstance(raw_tags, str):
                all_tags.add(raw_tags)
        except Exception as exc:
            print(f"警告: 无法解析文件 {log_path}: {exc}", file=sys.stderr)

    return all_tags


def normalizeTags(tags: Set[str]) -> List[str]:
    """
    保留 `日志/周报`，过滤其他 `日志/` 前缀标签。
    """
    filtered_tags = []

    for tag in sorted(tags):
        if tag == "日志/周报":
            continue
        if tag.startswith("日志/"):
            continue
        filtered_tags.append(tag)

    return ["日志/周报", *filtered_tags]


def extractTimeRangeFromWeeklyReport(report_path: Path) -> Optional[Tuple[datetime, datetime]]:
    """
    从历史周报正文中解析时间范围。
    """
    try:
        content = report_path.read_text(encoding="utf-8")
    except Exception as exc:
        print(f"警告: 无法读取周报 {report_path}: {exc}", file=sys.stderr)
        return None

    match = TIME_RANGE_PATTERN.search(content)
    if match is None:
        return None

    start_date = datetime.strptime(match.group(1), "%Y-%m-%d")
    end_date = datetime.strptime(match.group(2), "%Y-%m-%d")
    return start_date, end_date


def findPreviousWeeklyReport(
    weekly_root: Path,
    latest_log_date: datetime,
    current_output_path: Optional[Path],
) -> Optional[WeeklyReportInfo]:
    """
    在周报根目录中查找最近一份已覆盖到当前日志日期之前的周报。
    """
    report_infos = []
    resolved_output_path = None

    if current_output_path is not None:
        try:
            resolved_output_path = current_output_path.resolve()
        except FileNotFoundError:
            resolved_output_path = current_output_path.absolute()

    for report_path in weekly_root.rglob("周报_*.md"):
        try:
            resolved_report_path = report_path.resolve()
        except FileNotFoundError:
            resolved_report_path = report_path.absolute()

        if resolved_output_path is not None and resolved_report_path == resolved_output_path:
            continue

        parsed_range = extractTimeRangeFromWeeklyReport(report_path)
        if parsed_range is None:
            continue

        start_date, end_date = parsed_range
        if end_date <= latest_log_date:
            report_infos.append(
                WeeklyReportInfo(
                    path=report_path,
                    start_date=start_date,
                    end_date=end_date,
                )
            )

    if not report_infos:
        return None

    report_infos.sort(key=lambda item: (item.end_date, item.start_date, item.path.as_posix()))
    return report_infos[-1]


def resolveWeeklyRoot(
    weekly_root_arg: Optional[str],
    output_path: Optional[Path],
    base_path: str,
) -> Optional[Path]:
    """
    解析用于搜索历史周报的根目录。
    """
    candidate_paths = []

    if weekly_root_arg:
        candidate_paths.append(Path(weekly_root_arg))

    if output_path is not None:
        parents = list(output_path.parents)
        if len(parents) >= 3:
            candidate_paths.append(parents[2])
        if len(parents) >= 1:
            candidate_paths.append(parents[0])

    candidate_paths.append(Path(base_path))

    for candidate_path in candidate_paths:
        if candidate_path.exists() and candidate_path.is_dir():
            return candidate_path

    return None


def calculateOutputPath(base_path: str, report_date: datetime) -> Path:
    """
    计算周报输出路径。
    """
    year = report_date.strftime("%Y")
    month = report_date.strftime("%m")
    filename = f"周报_{report_date.strftime('%y%m%d')}.md"
    return Path(base_path) / year / month / filename


def formatDateWithOrdinal(current_time: datetime) -> str:
    """
    格式化日期为 YYYY-MM-Do HH:mm:ss dddd。
    """
    day = current_time.day
    if 11 <= day <= 13:
        suffix = "th"
    else:
        suffix = {1: "st", 2: "nd", 3: "rd"}.get(day % 10, "th")

    return f"{current_time.strftime('%Y-%m-')}{day}{suffix} {current_time.strftime('%H:%M:%S %A')}"


def summarizeLogDates(log_infos: List[LogInfo]) -> str:
    """
    将候选日志日期整理为便于核对的字符串。
    """
    unique_dates = sorted({log_info.date.strftime("%Y-%m-%d") for log_info in log_infos})
    return ", ".join(unique_dates)


def printRangeSummary(
    previous_report: Optional[WeeklyReportInfo],
    candidate_start: datetime,
    candidate_end: datetime,
    candidate_logs: List[LogInfo],
    excluded_logs: List[LogInfo],
) -> None:
    """
    输出候选范围摘要，供用户核对。
    """
    print("\n=== 周报范围核对摘要 ===")

    if previous_report is None:
        print("上一份周报: 未找到可解析的历史周报，本次回退为当前日志最小/最大日期")
    else:
        print(f"上一份周报: {previous_report.path}")
        print(
            "上一份周报时间范围: "
            f"{previous_report.start_date.strftime('%Y-%m-%d')} 至 "
            f"{previous_report.end_date.strftime('%Y-%m-%d')}"
        )

    print(
        "本次候选时间范围: "
        f"{candidate_start.strftime('%Y-%m-%d')} 至 {candidate_end.strftime('%Y-%m-%d')}"
    )
    print(f"本次候选日志数: {len(candidate_logs)}")
    print(f"本次候选日志日期: {summarizeLogDates(candidate_logs)}")

    if excluded_logs:
        print(f"已排除的更早日志数: {len(excluded_logs)}")
        print(f"已排除日志日期: {summarizeLogDates(excluded_logs)}")


def confirmCandidateRange(auto_confirm: bool) -> None:
    """
    在交互环境中要求用户确认候选范围。
    """
    if auto_confirm:
        print("已启用 --auto-confirm，跳过候选范围确认；主题清单仍由上层按 skill 确认。")
        return

    if not sys.stdin.isatty():
        print("当前为非交互环境，请根据上述摘要在上层流程中与用户核对候选范围。")
        return

    answer = input("\n是否接受该候选范围并继续生成模板？[y/N]: ").strip().lower()
    if answer not in {"y", "yes"}:
        print("已取消生成，请调整输入、显式指定历史周报，或重新筛选日志后再执行。", file=sys.stderr)
        sys.exit(2)


def generateWeeklyReportTemplate(
    start_date: datetime,
    end_date: datetime,
    tags: Set[str],
) -> str:
    """
    生成符合当前 skill 规范的周报模板内容。
    """
    title = f"周报_{end_date.strftime('%y%m%d')}"
    now = formatDateWithOrdinal(datetime.now())
    tags_list = normalizeTags(tags)

    frontmatter_dict = {
        "标题": title,
        "tags": tags_list,
        "创建时间": now,
        "编辑时间": now,
    }

    frontmatter_yaml = yaml.dump(
        frontmatter_dict,
        allow_unicode=True,
        default_flow_style=False,
        sort_keys=False,
    )

    return f"""---
{frontmatter_yaml.strip()}
---

<!-- markdownlint-disable MD024 -->
<!-- 填写正文前按 SKILL.md 确认主题清单与汇报重点；仅明确要求自行定题并直接成稿的全自动运行可跳过。 -->

# {title}

**时间范围**：{start_date.strftime('%Y-%m-%d')} 至 {end_date.strftime('%Y-%m-%d')}

## 1 本周概述

[首段用不超过 120 字说明这是什么事、为什么要做、为什么难；随后按已确认主题，用 1-3 个短自然段说明本周进展、结果及其意义、关键问题与近期方向。“分析后”指把材料消化成导师能理解的说明，不要求产生新认识；数据在详述支撑，不堆读数、代码和过程，不编原因，不使用分点。导师或领导不掌握本课题技术细节，术语要能看懂。主要成果图可紧随概述展示。]

---

## 2 [优先使用用户指定或日志已有主题名称]

### 2.1 [直接说明本周进展或结果；轻主题可省略此层]

- [首句用不超过 40 字说明该主题在整件事里的位置；随后说明本周进展、结果及其意义，用最少必要证据支撑；用导师无需阅读代码也能理解的话解释对象和关系；给导师问题阶段答案，保留必要条件和置信度。] 【日期·分类】

**表 1 [表的标题]**

| [列表头] | [列表头] | [列表头] |
| --- | --- | --- |
| [行] | [行] | [行] |

[选关键对照解释判断；数值表保留关键读数，定性图表说明关系即可。无必要图表时删除占位。]

**图 1 [图的标题]**

![[attachments/image.png]]

[1-2 句解读，说明图支撑了什么判断] 【日期·分类】

<!-- 小节按实际内容保留；省略整节时后续编号顺延。独立的文献阅读另设章，不强行并入研究主题。 -->

### 2.2 当前问题

[仅写尚未闭合的待验证假设、暂无法解释的问题、成立条件、作用边界或证据缺口；每条须能指回日志里被卡住的具体位置，指不回就删除；没有实质问题时删除本节。]

### 2.3 下一验证

[只写要拿到什么证据或结果、什么条件会推翻当前判断；近期要区分什么、为什么，一句说清。不写步骤、参数与排期。]

---

## 3 [另一项独立研究主题；有内容才添加]

[同上：首句不超过 40 字说明该主题在整件事里的位置，随后本周进展与结果 → 必要证据及意义；无此类主题时整节省略。]

---

## 4 文献阅读

### 4.1 [论文或其与课题的关系]

[研究对象、任务差别或对课题的启发；不写阅读进度与自用笔记。没有实质阅读时整节省略。]

---

## 5 存在问题与需与导师讨论的事项

[仅写需要导师裁定的具体取舍或可能改变判断的阻塞，每条一句；与主题内“当前问题”重复时只写在这里。没有则删除本节。]
"""


def main():
    configureConsoleEncoding()

    parser = argparse.ArgumentParser(
        description="生成科研周报模板",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""
示例:
  python generate_weekly_report.py --input daily-logs/
  python generate_weekly_report.py --input daily-logs/2026-01/ --weekly-root weekly-reports/
  python generate_weekly_report.py --input daily-logs/ --previous-report weekly-reports/2026/01/周报_260118.md
        """,
    )

    parser.add_argument(
        "--input",
        type=str,
        required=True,
        help="日报文件或文件夹路径",
    )
    parser.add_argument(
        "--output",
        type=str,
        help="输出文件路径（可选，默认自动计算）",
    )
    parser.add_argument(
        "--base-path",
        type=str,
        default="/04_自我管理/00_日志",
        help="周报基础路径（默认: /04_自我管理/00_日志）",
    )
    parser.add_argument(
        "--weekly-root",
        type=str,
        help="历史周报根目录；未提供时尝试从输出路径或 base-path 推断",
    )
    parser.add_argument(
        "--previous-report",
        type=str,
        help="显式指定上一份周报路径，优先级高于 --weekly-root",
    )
    parser.add_argument(
        "--auto-confirm",
        action="store_true",
        help="仅跳过候选范围确认并生成模板，不代表已确认主题或授权全自动写作",
    )

    args = parser.parse_args()

    input_path = Path(args.input)
    if not input_path.exists():
        print(f"错误: 输入路径不存在 {input_path}", file=sys.stderr)
        sys.exit(1)

    daily_log_paths = collectDailyLogPaths(input_path)
    if not daily_log_paths:
        print("错误: 未找到可用的日报文件", file=sys.stderr)
        sys.exit(1)

    print(f"找到 {len(daily_log_paths)} 个 Markdown 日志文件")

    log_infos = collectLogInfos(daily_log_paths)
    if not log_infos:
        print("错误: 未能从输入日志中解析出任何日期", file=sys.stderr)
        sys.exit(1)

    earliest_log_date = log_infos[0].date
    latest_log_date = log_infos[-1].date

    if args.output:
        output_path = Path(args.output)
    else:
        output_path = calculateOutputPath(args.base_path, latest_log_date)

    previous_report = None

    if args.previous_report:
        previous_report_path = Path(args.previous_report)
        if not previous_report_path.exists():
            print(f"错误: 指定的上一份周报不存在 {previous_report_path}", file=sys.stderr)
            sys.exit(1)

        parsed_range = extractTimeRangeFromWeeklyReport(previous_report_path)
        if parsed_range is None:
            print(
                f"错误: 无法从指定周报中解析时间范围 {previous_report_path}",
                file=sys.stderr,
            )
            sys.exit(1)

        previous_report = WeeklyReportInfo(
            path=previous_report_path,
            start_date=parsed_range[0],
            end_date=parsed_range[1],
        )
    else:
        weekly_root = resolveWeeklyRoot(args.weekly_root, output_path, args.base_path)
        if weekly_root is not None:
            previous_report = findPreviousWeeklyReport(weekly_root, latest_log_date, output_path)
        else:
            print("提示: 未找到可用的历史周报根目录，本次回退为当前日志最小/最大日期。")

    if previous_report is None:
        start_date = earliest_log_date
    else:
        start_date = previous_report.end_date + timedelta(days=1)

    end_date = latest_log_date

    candidate_logs = [
        log_info
        for log_info in log_infos
        if start_date <= log_info.date <= end_date
    ]
    excluded_logs = [
        log_info
        for log_info in log_infos
        if log_info.date < start_date
    ]

    printRangeSummary(previous_report, start_date, end_date, candidate_logs, excluded_logs)

    if not candidate_logs:
        print(
            "错误: 当前输入日志在上一份周报之后没有新的候选内容，请检查历史周报或输入日志范围。",
            file=sys.stderr,
        )
        sys.exit(1)

    confirmCandidateRange(args.auto_confirm)

    candidate_log_paths = [log_info.path for log_info in candidate_logs]
    tags = extractTagsFromDailyLogs(candidate_log_paths)
    print(f"提取到 {len(tags)} 个原始 tags: {sorted(tags)}")
    print(f"过滤后 tags: {normalizeTags(tags)}")

    template = generateWeeklyReportTemplate(
        start_date=start_date,
        end_date=end_date,
        tags=tags,
    )

    output_path.parent.mkdir(parents=True, exist_ok=True)
    with open(output_path, "w", encoding="utf-8") as file_handle:
        file_handle.write(template)

    print(f"\n周报模板已生成: {output_path}")
    print("\n下一步:")
    print("1. 先读取日志并提出主题清单与汇报重点，检查遗漏并询问是否加入；等用户确认后再写正文，仅明确全自动运行可跳过")
    print("2. 按已确认主题，将材料消化成导师能理解的进展与结果；先交代背景和作用，再解释结果意义，不堆读数、代码和过程")
    print("3. 只引用满足准入双条件的图并在正文解读，区分三档置信度措辞，对照一到两页 Word 参考刻度压缩后逐项走终检清单")


if __name__ == "__main__":
    main()
