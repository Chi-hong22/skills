# 多 Agent 记忆与配置路径速查（Windows + 类 Unix）

执行 `doc-sync` 第一步盘点时，按当前运行的 Agent 平台查阅下表。路径一律使用 `~/`（Windows 下对应 `%USERPROFILE%`），保持跨机可移植。

## 1. Antigravity（`.gemini`）

| 用途 | 路径 |
|---|---|
| 全局规则 / 指令 | `~/.gemini/GEMINI.md` |
| 用户级 Skills | `~/.gemini/config/skills/<name>/SKILL.md` |
| 内置 Skills（只读） | `~/.gemini/antigravity/builtin/skills/<name>/SKILL.md` |
| 会话工作目录与产物 | `~/.gemini/antigravity/brain/<conversation-id>/` |

- `brain/<conversation-id>/` 属于单会话临时产物，不作为跨会话长期项目文档库；需要沉淀的项目事实应写回仓库根 `AGENTS.md` 或 `Docs/`、`docs/`。

## 2. OpenAI Codex（`.codex`）

| 用途 | 路径 |
|---|---|
| 全局指令 | `~/.codex/AGENTS.md` 或 `$CODEX_HOME/AGENTS.md` |
| 项目级指令 | `<project-root>/AGENTS.md`（支持子目录层级嵌套） |
| 项目级覆盖文件 | `<project-root>/AGENTS.override.md`（若存在则覆盖同级 `AGENTS.md`） |
| Skills 目录 | `~/.codex/skills/<name>/SKILL.md` 或 `<project-root>/.codex/skills/<name>/` |

- Codex 没有独立的记忆文件层，跨会话项目事实统一维护在仓库根 `AGENTS.md`。

## 3. Claude Code（`.claude`）

| 用途 | 路径 |
|---|---|
| 跨会话项目记忆 | `~/.claude/projects/<encoded-project-path>/memory/` |
| 记忆索引 | `~/.claude/projects/<encoded-project-path>/memory/MEMORY.md` |
| 全局指令 | `~/.claude/CLAUDE.md` |
| 项目级指令 | `<project-root>/CLAUDE.md`（按双根契约保持为指向 `AGENTS.md` 的指针壳） |
| Skills 目录 | `~/.claude/skills/<name>/SKILL.md` |

- 更新 Claude Code 记忆时，同步校对 `MEMORY.md` 索引链接与每条记忆的 `description`，合并重复条目，清除已完成的一次性待办。

## 4. DeepSeek Harness（`.dsh`）

| 用途 | 路径 |
|---|---|
| 用户级 Skills | `~/.dsh/skills/<name>/SKILL.md` |
| 项目级指令 | 遵循仓库根 `AGENTS.md` / `CLAUDE.md` |

- 无独立跨会话记忆层时，将项目事实同步到仓库根 `AGENTS.md` 与对应专题文档。

## 5. OpenCode 与 OpenClaw

| 平台 | 全局配置 / Skills | 项目级路径 |
|---|---|---|
| OpenCode | `~/.config/opencode/`、并兼容扫描 `~/.claude/skills/` 与 `~/.codex/skills/` | `<project-root>/.opencode/` |
| OpenClaw | `~/.openclaw/skills/<name>/SKILL.md` | `<project-root>/.openclaw/skills/`、workspace `skills/` |

## 6. `.cc-switch` 统一管理与符号链接机制

多 Agent 共存环境中，Skill 常由 `~/.cc-switch/skills/<name>/` 统一托管，再通过符号链接（Symlink / Junction）分发到 `~/.claude/skills/`、`~/.codex/skills/`、`~/.gemini/config/skills/`、`~/.dsh/skills/` 等客户端目录。

**Windows PowerShell 检查符号链接目标：**

```powershell
Get-ChildItem -Path "$env:USERPROFILE\.claude\skills" -ErrorAction SilentlyContinue |
    Select-Object Name, LinkType, Target
```

**操作注意事项：**
1. 日常项目同步**绝不修改** `~/.cc-switch/` 内部托管文件。
2. 如需修改自研 Skill，应在源码仓库中编辑，再按既有链接或分发机制同步生效，避免直接手改链接副本造成双源漂移。

## 7. 全局配置克制与无记忆层降级策略

- **全局配置极度克制**：`~/.gemini/GEMINI.md`、`~/.claude/CLAUDE.md`、`~/.codex/AGENTS.md` 仅在用户明确提出**跨所有项目的长期规则**时才调整；单项目约定一律留在项目内。
- **无独立记忆层时**：直接跳过记忆层，将精力集中在项目根 `AGENTS.md`、`README.md` 与 `Docs/`、`docs/` 的 SSOT 同步即可。
