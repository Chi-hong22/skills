# Doc Slim Skill

**更新提醒**：一旦本文件夹有所变化，请更新本文档。

科研与工程仓库的文档瘦身与单源收敛技能：先只读体检（含 `.scratch/` 与未跟踪线索），再经六桶处置表审批，按“最小代码护栏/临时脚本清理 → SSOT 文档瘦身”双提交落地，并保护科研契约与实验数据红线。

## 文件说明

| 文件/目录 | 地位 | 功能 |
|---|---|---|
| `SKILL.md` | 核心技能定义 | 定义触发词、互斥负边界、四大优先级、四阶段工作流（含 Phase 2 权限闸门与 Phase 3 双提交拆分）及脚本速查 |
| `README.md` | 目录架构说明 | 本目录的极简架构与文件索引 |
| `scripts/doc_slim.py` | 零依赖巡检与收敛脚本 | 提供 `inspect`（只读审计与 `.scratch/` / 未跟踪线索）、`check`（硬错误闸门）与 `slim-claude`（保留 `project-log` 块与 BOM/换行的幂等收敛） |
| `assets/claude-pointer.md.tpl` | 指针壳模板 | `slim-claude` 生成根级 `CLAUDE.md` 时使用的唯一模板源 |
| `references/classify-and-code.md` | 分类与下沉参考 | 六桶处置判定表（含 `PROMOTE` 与语义临时产物审核）、4 种允许的最小代码护栏、禁止的过度工程清单及 `>= 2` 次高频失误规则 |
| `references/research-guardrails.md` | 科研护栏参考 | 4 类受保护科研/契约区、`.scratch/` 工作台保护、科研实验产物/可视化仅提醒须授权红线及个人全局规则防误删标准 |
