# 自创 Skills

本目录存放自己创建的原创 Cursor Skills，用于个人项目或分享。

**更新提醒**：一旦本文件夹有所变化，请更新本文档。

## 文件夹结构

### obsidian-markdown-checker/

- **地位**：Obsidian Flavored Markdown 检查与修复技能
- **功能**：检查并修复 Obsidian 笔记内容，使其符合 OFM 规范
- **详情**：参见 [obsidian-markdown-checker/README.md](obsidian-markdown-checker/README.md)

### research-weekly-report/

- **地位**：科研周报生成技能（可评测、可迭代）
- **功能**：默认先确认主题及遗漏候选，再将零散日报消化成导师能理解、有前因后果的进展与结果；核对历史覆盖范围、内嵌图表与篇幅，配套机检脚本、评测样例与迭代入口
- **详情**：参见 [research-weekly-report/SKILL.md](research-weekly-report/SKILL.md)

### pandoc-converter/
- **地位**：文档格式互转技能（pandoc CLI），内置中文报告版式
- **功能**：Markdown/Word/PDF/HTML/LaTeX/EPUB 互转，支持 Obsidian 图片嵌入预处理与中文化版式管线
- **详情**：参见 [pandoc-converter/README.md](pandoc-converter/README.md)

### project-log/

- **地位**：项目推进日志体系技能（Git 仓库里的证据链）
- **功能**：建立、接管和维护项目日志，从 Git 历史补录缺失记录，记录功能/缺陷/实验/调参/决策/no-go，审计日志覆盖率，并向项目级 AGENTS.md 与 CLAUDE.md 注入日志规则
- **详情**：参见 [project-log/SKILL.md](project-log/SKILL.md)

### skill-seekers-windows/

- **地位**：Skill Seekers 的 Windows 编排技能
- **功能**：在 PowerShell 下先检查 python/skill-seekers/本地 agent/API Key，再确认来源、输出目录与子 skill 名称，按来源类型生成并执行工作流；支持 PDF、DOCX、EPUB、IPYNB、HTML、视频、GitHub 仓库等来源，Claude Code 默认走内置兼容脚本
- **详情**：参见 [skill-seekers-windows/SKILL.md](skill-seekers-windows/SKILL.md)

### funasr-transcribe/

- **地位**：科研会议离线语音转写技能（阿里 FunASR + CAM++ 声纹分离，仅手动触发）
- **功能**：手动调用后自动发现本机 FunASR GPU 环境与 FFmpeg，先向使用者收集参会人数/称呼/主题与新术语，离线调用 `SeACo-Paraformer-large` + `CAM++` 输出带时间戳与发言人标签的 `.txt`/`.srt`，并将校对中的误识别词与高频词汇增量同步回 `assets/hotwords.txt`
- **详情**：参见 [funasr-transcribe/README.md](funasr-transcribe/README.md)

### doc-sync/

- **地位**：会话后轻量增量文档同步技能（Windows / 科研多 Agent 环境）
- **功能**：基于单一真相源（SSOT）与双根文件契约对齐活跃文档与 Agent 记忆，保护 `project-log` 托管块与科研留痕，配套零依赖只读快检脚本 `scripts/doc_sync_check.py`（检查 `AGENTS.md` 字节预算、`CLAUDE.md` 指针壳、死链、私有盘符与相对时间词）
- **详情**：参见 [doc-sync/README.md](doc-sync/README.md)

### doc-slim/

- **地位**：科研与工程仓库文档瘦身与单源收敛技能
- **功能**：先只读体检（含 `.scratch/` 工作台与未跟踪线索），再经六桶处置表（含 `PROMOTE` 升级转正）审批，按“最小代码护栏/临时脚本清理 → SSOT 文档瘦身”双提交落地，保护四类科研/契约红线、实验数据授权底线与个人全局规则，配套零依赖脚本 `scripts/doc_slim.py`（`inspect` / `check` / 保留 `project-log` 块的幂等 `slim-claude`）
- **详情**：参见 [doc-slim/README.md](doc-slim/README.md)

### project-ruler/

- **地位**：项目取舍原则与逐工况验收标尺技能（暂存备用）
- **功能**：无前置 `init` 仪式，按需认领或提炼项目的领域约束三分表（写明成立前提与模式边界）、含反转条件的二选一取舍原则与双层逐工况实测标尺（快测初筛尺 + 全量验收尺、代理指标证明边界、基线溯源与红线护栏），与 `project-log`、`doc-sync`、`doc-slim` 共管单源文档体系
- **详情**：参见 [project-ruler/README.md](project-ruler/README.md)

### idea-check/

- **地位**：点子与方案动手前/定型前安检及最小判别实验技能
- **功能**：针对新改动设想、现有方案论文创新成色或反常实验结果，先核真实代码链路与原始输入物理尺度，执行奥卡姆减法、创新边界切分与跨领域成熟子机制核查，排查全链路耦合与三大高频评价假象（离线回放 vs 在线闭环、终态 vs 序贯中间步、指标本底与样本筛选），并通过 `.scratch/` 零污染最小判别实验分流收口
- **详情**：参见 [idea-check/README.md](idea-check/README.md)
