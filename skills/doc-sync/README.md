# Doc Sync Skill

**更新提醒**：一旦本文件夹有所变化，请更新本文档。

面向 Windows / 科研多 Agent 环境的会话后轻量增量文档同步技能，基于单一真相源（SSOT）与双根文件契约，对齐活跃文档与 Agent 记忆，并保护 `project-log` 托管块。
不修改业务源码，不承担批量瘦身重构（交由 `doc-slim`）或纵向研发日志记录（交由 `project-log`）。

## 文件说明

| 文件 | 地位 | 功能 |
|---|---|---|
| [SKILL.md](SKILL.md) | 核心技能定义 | 定义触发条件、与 `doc-slim` / `project-log` 的互斥边界、SSOT 铁律与四步增量同步流程 |
| [README.md](README.md) | 目录架构说明 | 说明本技能定位、目录结构与快速体检用法 |
| [references/sync-rules.md](references/sync-rules.md) | 同步细则参考 | 提供变更→唯一权威落点映射、双根文件与托管块保护、科研留痕衔接及 Syncthing 写作规范 |
| [references/agent-paths.md](references/agent-paths.md) | 平台路径速查 | 汇总 Antigravity、Codex、Claude Code、DeepSeek Harness、OpenCode、OpenClaw 与 `.cc-switch` 符号链接路径 |
| [scripts/doc_sync_check.py](scripts/doc_sync_check.py) | 零依赖只读快检脚本 | 校验 `AGENTS.md` 字节预算、`CLAUDE.md` 指针壳与 `project-log` 托管块完整性、活跃文档死链、私有盘符路径与相对时间词 |

## 快速体检

```powershell
python scripts/doc_sync_check.py --project-root "<project-root>"
python scripts/doc_sync_check.py --project-root "<project-root>" --json
```

退出码：`0` 表示通过或仅有警告，`1` 表示存在硬错误。
