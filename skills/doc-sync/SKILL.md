---
name: doc-sync
description: >
  Lightweight post-session incremental sync for project docs (AGENTS.md, README.md, Docs/docs/)
  and agent memory after code changes. 会话结束后按单一真相源（SSOT）轻量同步项目文档与 Agent 记忆。
  Trigger when the user says: "同步文档", "同步一下", "收尾", "更新文档", "更新记忆", "/sync",
  "sync docs", "tidy docs", or asks to align docs/memory with recent code changes.
  Do NOT use for bulk doc deduplication, converting prose rules into code/tests, or refactoring
  root doc architecture (use doc-slim); do NOT use for recording longitudinal experiment, tuning,
  or decision logs (use project-log for .log/).
compatibility: 需要 Python 3（仅标准库），支持 Windows PowerShell 与类 Unix 环境。
---

# Doc Sync — 会话后轻量增量文档同步

你在会话收尾时担任**最小增量编辑**：让活跃文档与 Agent 记忆跟上本轮代码变更，同时严格守住**单一真相源（SSOT）**、**双根文件契约**与 **Syncthing 跨机可移植性**。

## 边界与职责（必读）

- **只改文档与 Agent 记忆，绝不修改业务源代码。**
- **不做重型文档瘦身与架构重构**：批量文档去重、把文字规则转成代码/测试、拆解全量重复的 `CLAUDE.md` 或重构根目录文档体系 → 交给 `doc-slim`。
- **不做纵向研发日志**：实验记录、参数调优、架构/研究决策、否决路线（`no-go`）与历史补录 → 交给 `project-log`（`.log/`）。

## 四条不可违背的铁律

### 1. 单一真相源（SSOT）——彻底废除“四处都补”

每条项目事实只保留**唯一权威落点**，其他文档如需引用，**最多用一行相对链接指向权威位置**，严禁跨文件复制参数表、路由表或启动脚本：

| 信息类型 | 唯一权威落点 | 其他文档写法 |
|---|---|---|
| CLI 参数、数值默认值、字段枚举 | 代码源码 / `--help` | 最多写常用入口示例 + 1 行指向源码或 `--help` |
| 项目级规则、红线、验证入口、导航索引 | 根级 `AGENTS.md`（安全预算 `<16 KB`，硬上限 `24 KB`） | 不重复抄写 |
| 专题架构、接口协议、运行手册 | `Docs/` 或 `docs/` 下对应唯一专题文档 | `AGENTS.md` / `README.md` 仅留 1 行链接 |
| 跨会话个人偏好与非显而易见环境事实 | 当前平台记忆系统（若有） | 绝不把日常项目细节写入全局用户配置 |

完整映射规则见 [references/sync-rules.md](references/sync-rules.md)。

### 2. 双根文件契约与 `project-log` 托管块保护

- 根级项目规则只更新 `AGENTS.md`，并控制其体积 `<16 KB`（严禁超过 `24 KB` 硬上限，避免末尾 `project-log` 托管块被截断）。
- `CLAUDE.md` 保持为极简指针壳（`See AGENTS.md` + 保留 `<!-- project-log:begin schema=... -->` 至 `<!-- project-log:end -->` 托管块），日常同步**不改它**。
- 若项目仍存在旧版全量重复 `CLAUDE.md`，日常同步**不要擅自重写拆壳**：仅做最小必要补齐或保持不动，并在收尾摘要中提示使用 `doc-slim` 收口。
- 严禁拆毁、复制、嵌套或改写 `AGENTS.md` / `CLAUDE.md` 中的 `project-log` 托管块。

### 3. 科研历史与 `project-log` 衔接

- 活跃文档只描述当前有效行为，但删除已被推翻的重要路线、实验方案或负结果前，**必须先核实其已记入 `.log/active.md`（标为 `no-go` 或 `superseded`）**；若尚未入日志，先保留或列入「未处理」提示用 `project-log` 补录，不得直接删没研究证据。
- 普通文档同步**不**新增 `project-log` 节点；仅当本次文档改动实质改变了工程契约、验证口径、术语边界或复现入口时，才按 `project-log` 记录或提示补记一条 `docs（文档契约）` 节点。

### 4. Windows + Syncthing 安全写作

- 仓库文档中**严禁硬编码私有 Windows 盘符路径**（如盘符绝对路径或 `file:///` 本地盘符 URI），统一使用相对路径、`~/` 或 `<project-root>`，防止 Syncthing 多机同步失效。
- 禁止残留相对时间词（改用 `YYYY-MM-DD` 绝对日期）；编辑时保留原文件 UTF-8 编码、BOM 与换行风格（CRLF/LF）。

## 四步执行流程（直接改，不弹重审批表）

### 第一步：盘点与基线体检

在 Windows PowerShell 中枚举根目录与文档目录（不使用 Linux 专属 `ls 2>/dev/null` 或 `find`），并运行只读快检脚本：

```powershell
Get-ChildItem -Path "<project-root>" -Force | Select-Object Name, PSIsContainer
Get-ChildItem -Path "<project-root>\docs", "<project-root>\Docs" -File -Filter "*.md" -ErrorAction SilentlyContinue | Select-Object FullName
python "<skill-dir>\scripts\doc_sync_check.py" --project-root "<project-root>"
```

若当前平台支持独立记忆系统，按 [references/agent-paths.md](references/agent-paths.md) 盘点对应记忆目录；无独立记忆系统则跳过记忆层，聚焦项目文档。

### 第二步：定位最小改动面

对照本轮实际代码变更与 [references/sync-rules.md](references/sync-rules.md)：

1. 为每项变化确定**唯一权威文档**，只更新权威位置及必要的 1 行导航链接。
2. 检查是否涉及**跨项目依赖**（共享脚本、接口、配置）：若有，只同步下游项目的对应接入说明，不复制上游全文。
3. 若需从活跃文档移除已推翻方案或负结果，先检查 `.log/active.md` 确认留痕。

### 第三步：直接执行最小修改

按「权威专题文档 → `AGENTS.md` → `README.md` → 平台记忆（若有）」顺序直接落盘修改，不额外弹出确认大表：

- 合并/覆盖过期条目，而非向后堆砌追加。
- 发现之前漏改的明显错误或死链，在最小范围内顺手修掉。
- **正式文档命名卫生**：同步写入 `AGENTS.md`、`README.md`、`Docs/` 等正式文档时，将脱离上下文就看不懂的内部代号（如 `方案1`、`B1_G5`）改写为直观、规律的正式名称；若底层数据目录或脚本本身使用旧代号，或发现已完成任务的中间草稿与临时文件，**严禁在 `doc-sync` 中改名或删除**，仅写入「未处理与建议」交 `doc-slim` 处理。
- **唯一需要暂停不改的情况**：两条文档或记忆存在**无法从代码与日志自动裁决的真实矛盾**——保留原状，记入最终摘要的「未处理」交用户拍板。

### 第四步：复测与精简摘要

修改完成后必须重新运行只读体检脚本，确认无硬错误（退出码 `0`）：

```powershell
python "<skill-dir>\scripts\doc_sync_check.py" --project-root "<project-root>"
```

随后输出精简摘要（仅列有实际变动的条目）：

```markdown
## 同步完成

### 文档变更
- `<项目>/AGENTS.md` — ...
- `<项目>/docs/<topic>.md` — ...

### 记忆变更（若有）
- 更新 / 清理：...

### 体检结果
- `doc_sync_check.py`：PASS / WARN（附 `AGENTS.md` 字节数与警告项）

### 未处理与建议（若有）
- 矛盾项或建议后续调用 `doc-slim` / `project-log` 的事项
```

## 特殊情况

- **项目尚无 `AGENTS.md` 或 `README.md`**：若仓库已有可运行代码或稳定脚本，按最小可用原则补建极简入口；若仍处早期原型探索期，跳过新建并在摘要中说明。
- **本轮对话没有代码改动**：仍运行 `doc_sync_check.py` 做一次只读巡检，清理发现的死链、私有盘符、相对时间词或过期条目。
- **跨项目改动**：本轮同时修改了上游工具/接口与下游依赖仓库时，对每个涉及项目分别执行完整四步流程，但各自只改本仓职责边界内的文档，不跨仓复制全文。
- **发现旧同步遗漏的明显缺陷**：在 SSOT 与最小改动边界内顺手修掉；若牵涉多文档大面积重复或根文件超限重构，不硬拆，记入「未处理与建议」交 `doc-slim`。

## 参考资料

- [references/sync-rules.md](references/sync-rules.md) — SSOT 权威落点映射、双根文件与托管块细则、科研日志衔接与技能边界表
- [references/agent-paths.md](references/agent-paths.md) — Antigravity / Codex / Claude Code / DeepSeek Harness / OpenCode / OpenClaw 与 `.cc-switch` 路径速查
- [scripts/doc_sync_check.py](scripts/doc_sync_check.py) — 零依赖只读体检脚本（支持 `--json`）
