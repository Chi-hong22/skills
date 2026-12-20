---
name: doc-slim
description: 对科研与工程仓库的 Markdown 文档及 Agent 提示词执行单源收敛、重复清理、最小化规则转代码与陈旧文档冻结归档。当用户说“文档瘦身”“清理重复文档”“文档审计”“规则转代码”“去重收敛”“合并 AGENTS.md 和 CLAUDE.md”“/slim”“audit docs”“slim docs”或发现多个文档反复拷贝相同 CLI 参数/启动脚本、根级 AGENTS.md/CLAUDE.md 膨胀超预算时触发。不要用于日常编码结束后的轻量增量文档与记忆同步（由 doc-sync 负责），也不要用于维护纵向项目推进与实验日志（.log/ 由 project-log 专属管理）。
compatibility: 需要 Python 3（仅标准库）与 Git，支持 Windows PowerShell 与类 Unix 环境。
---

# Doc Slim

把仓库文档从“多处拷贝、靠感叹号打补丁、不断膨胀的散文”收敛为“单源权威（SSOT）+ 预算受控 + 最小代码护栏 + 科研契约受保护”的精简结构。

## 适用与负边界

- **适用**：阶段性文档审计与大瘦身、多文档重复 CLI/阈值/启动块去重、`AGENTS.md` 与 `CLAUDE.md` 单源收敛、将高频出错规则最小化下沉到代码/测试、开发过程临时脚本/草稿的盘点转正或清理、冻结归档过时计划与旧架构文档。
- **不适用（严格互斥）**：
  - 日常开发收尾的轻量增量文档/记忆同步 → 使用 `doc-sync`。
  - 纵向工程推进记录、实验/调参/NO-GO 节点写入、`.log/` 下 `active.md` 的过程化措辞收敛与月结归档 → 使用 `project-log`（`doc-slim` 只处理 `.log/` 之外的中间文档与临时脚本）。

## 核心优先级与护栏

1. **优先级 1 — 单源权威（SSOT）与 `<16 KB` 预算守卫**
   - 消除 `AGENTS.md`、`CLAUDE.md`、`README.md`、`docs/` 与本地 `SKILL.md` 之间重复抄写同一套 CLI 参数、阈值表与启动脚本。
   - 根级 `AGENTS.md` 目标 `< 16 KB`（`16384 B` 预警），硬上限 `24 KB`（`24000 B` 报错，防止尾部 `project-log` 托管块被静默截断）。
   - 根级 `CLAUDE.md` 通过 `slim-claude` 收敛为 1 行 `See AGENTS.md` 指针壳 + 原样保留的 `project-log` 托管块（兼容 Windows 与 Syncthing，不依赖脆弱符号链接）。
2. **优先级 2 — 最小化规则下沉（反过度工程硬线）**
   - 详细标准见 `references/classify-and-code.md`。仅允许 4 种低维护护栏：① 带单位/坐标系的自解释命名；② 单一入口 `assert`/Schema 校验；③ 单一辅助脚本或 CLI `--help` 收口；④ 约 50 行以内的零依赖一致性测试。
   - 严禁引入重型自定义 AST linter、脆弱 Markdown 表格解析器、永久已删符号黑名单、内部冗余 `try/catch` 或高配额多轮统计消融。
   - **高频失误规则**：同类 Agent 失误累计 `>= 2` 次，必须通过上述 4 种护栏之一硬化，**绝不**用加粗感叹号散文打补丁。
3. **优先级 3 — 受保护科研契约区与 `.scratch/` 工作台**
   - 执行分类前必读 `references/research-guardrails.md`。物理坐标系/符号与评测指标契约、实证核验的数据集物理边界与逐工况汇报纪律、术语层级/禁用词与论文 claim 边界（`CONTEXT.md`、`GLOSSARY.md`）、历史 `NO-GO`/`superseded` 证伪账本（`.log/`、控制面板、`docs/adr/`）一律默认 `KEEP-CONTRACT（保留核心契约）`，严禁因“无法静态检查”而删除。
   - **`.scratch/` 工作台保护**：`.scratch/` 通常是结构化本地工程工作台（含 `INDEX.md`、`<feature-slug>/issues/`、`spec.md`、`fixtures/`、`evidence/`），**绝不可盲目视作临时垃圾**。活跃（`open`/`blocked`）条目或存放未归档证据的目录必须受保护；仅当票据已 `resolved` 且结论与去代号证据已正式归档（如 `Docs/archive/evidence/`、`docs/validation/` 或 `.log/`）时，方可在 Phase 2 提议处置，且**未经用户明确授权绝不删除或移动**。
   - 同样保护个人全局规则与低频运维 Skill：只剥离重复 CLI 参数，不因低频使用而删除。
4. **优先级 4 — 冻结历史而非篡改历史**
   - 过时计划（`plans/`）或被取代的旧架构文档移入 `archive/`，或在顶部加 `[SUPERSEDED BY <新路径>]` 冻结头并从活跃导航摘除，不改写历史正文。

## 标准四阶段工作流（含权限闸门）

### Phase 1：只读巡检（Inspect）

先执行零副作用巡检，摸清体量、重复块、死链、私有盘符与受保护区：

```powershell
python scripts/doc_slim.py --project-root <项目根目录> inspect
```

需要机读汇总时加 `--json`。巡检自动覆盖：
- 所有 Markdown 字节数与行数（分离 `active`、`protected`、`log`、`archive`、`plans`），标出根级文件 `>16 KB` WARN / `>24 KB` ERROR；
- `AGENTS.md` 与 `CLAUDE.md` 指针壳状态、正文重叠率与 `project-log` 托管块完整性；
- 跨活跃文档的重复段落与重复代码块（规范化哈希）；
- 活跃文档中的死相对链接与疑似失效的反引号本地文件路径；
- 活跃文档中的私有 Windows 盘符路径（`D:\...`、`file:///C:/...`）；
- 活跃导航中仍指向 `plans/` 或 `archive/` 的陈旧引用；
- 工作区只读线索（`workspace_clues`，中性提示不报错）：`.scratch/` 工作台结构提示与 Git 未跟踪路径线索（排除 `.log/` 与 `.scratch/`）。

**中间产物与命名审查（语义 + 证据，禁唯正则论）**：识别近期任务的中间文件、临时脚本与草稿文档时，**严禁仅依赖 `tmp_*` 等文件名正则**（真实仓库常使用自定义目录名如 `_hdr_tmp_audit/` 或日期前缀文件如 `Docs/261211_流程图.pptx`）；必须结合近期任务上下文、`git status`/近期提交、全仓引用核查及 `.scratch/` 票据状态综合判定。

### Phase 2：六桶处置表（Authority Gate — 必须停下确认）

结合 `references/classify-and-code.md` 与 `references/research-guardrails.md`，向用户交付完整的**六桶处置表**（**拟议处置列与矛盾项必须使用中英双语标签，禁止只写纯英文代号**）：

```markdown
| 文件/条目 | 当前体量/问题 | 拟议处置（中英双语） | 目标位置或最小代码护栏 | 理由 |
|---|---|---|---|---|
| ... | ... | DELETE（直接删除） / PROMOTE（升级转正） / MERGE-SSOT（合并到唯一文档） / TO-CODE（转为极简代码防呆） / KEEP-CONTRACT（保留核心契约） / ARCHIVE-FREEZE（冻结归档） | ... | ... |
```

- `PROMOTE（升级转正）`：将有长期价值的开发过程草稿或临时脚本整理为正式文档/正式工具，并**强制改用直观、规律的正式命名**（消灭仅翻遍文档才懂的内部代号）。
- `DELETE（直接删除）`：仅限已核实零引用且获用户批准的废弃/冗余条目；单独列出**`QUERY（待拍板矛盾项）`**（文档与代码现状不一致的条目，标明文档位置、代码位置与差异）。
- **实验数据与关键可视化提醒（仅科研仓按需触发，无实验目录时静默跳过）**：若仓库存在实验输出或可视化结果目录，在 Phase 2 汇报末尾提醒用户保留关键可视化结果与核心实验数据汇总；对疑似一次性中间结果或使用内部代号的数据目录，**只输出提醒与建议（直观规律命名、清理前先无损归档），严禁未经用户明确授权擅自删除、移动或重命名实验数据**。
- **硬性闸门**：未获用户明确批准前，**严禁**修改、移动或删除任何仓库文件。

### Phase 3：双提交拆分执行（Two-Commit Split）

获批后严格按两步推进，**绝不**将代码行为修改与文档重构混在同一个 commit 中；保留用户既有无关未提交改动，**绝不**擅自 `git push`：

1. **Commit 1（代码护栏、临时脚本处置与真实漂移修复）**
   - 仅落地已批准的最小代码护栏（4 种允许形态内）、临时脚本的清理或升级转正（`PROMOTE（升级转正）`），以及巡检暴露的真实代码漂移 bug。
   - 运行既有测试与新增轻量测试（科研算法须验证数值不变性），确认全绿后提交。
2. **Commit 2（SSOT 文档瘦身、文档转正与历史冻结）**
   - 执行单源去重（`MERGE-SSOT（合并到唯一文档）`）、文档升级转正（`PROMOTE（升级转正）`）、陈旧文档归档/冻结（`ARCHIVE-FREEZE（冻结归档）`）及已批准零引用文档的清理（`DELETE（直接删除）`）。
   - 收敛 `CLAUDE.md` 时先预览再落盘：
     ```powershell
     python scripts/doc_slim.py --project-root <项目根目录> slim-claude --dry-run
     python scripts/doc_slim.py --project-root <项目根目录> slim-claude
     ```
   - 运行快速验收闸门：
     ```powershell
     python scripts/doc_slim.py --project-root <项目根目录> check
     ```
   - 确认 `check` 退出码为 `0` 后提交。若本次瘦身改变了工程契约、验证入口或文档架构，再通过 `project-log` 记录 1 条 `docs（文档契约）` 节点。

### Phase 4：可选轻量盲测抽检（Lightweight Spot Check）

仅当本次删减幅度较大且对某条隐性契约是否流失存疑时，派发 **1 个全新零上下文只读子代理**，执行 **1 个最易踩坑的典型任务**，验证其仅凭瘦身后文档与代码能否一次做对（替代高成本多轮消融实验）。无重大不确定性时直接跳过。

## 脚本速查

| 命令 | 用途 | 副作用 | 退出码 |
|---|---|---|---|
| `python scripts/doc_slim.py --project-root <dir> inspect [--json]` | 只读体检与重复/死链/盘符/托管块/工作区线索审计 | 无 | `0` 成功，`1`/`2` 参数或校验异常 |
| `python scripts/doc_slim.py --project-root <dir> check [--json]` | 瘦身后硬红线快速闸门（`>24 KB`、损坏托管块、死链、私有盘符） | 无 | `0` 通过/仅警告，`1` 存在硬错误 |
| `python scripts/doc_slim.py --project-root <dir> slim-claude [--dry-run]` | 将 `CLAUDE.md` 幂等收敛为 `See AGENTS.md` 指针壳并原样保留 `project-log` 块 | `--dry-run` 无写入；正式执行原子写入 `CLAUDE.md` | `0` 成功/无变化，非 `0` 安全拒绝 |

`slim-claude` 遇到以下任一情况立即拒绝执行且零写入：`AGENTS.md` 缺失、`CLAUDE.md` 为符号链接、`CLAUDE.md` 非有效 UTF-8、`project-log` 托管标记残缺/重复/嵌套/错序。
