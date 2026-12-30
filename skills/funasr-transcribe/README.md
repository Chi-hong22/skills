# FunASR Transcribe Skill

基于本地离线阿里 **FunASR**（`SeACo-Paraformer-large` + `FSMN-VAD` + `CT-Punc` + `CAM++` 声纹说话人分离）的科研会议语音转写技能。
技能侧仅保存轻量指令、自动发现脚本与唯一热词库 `assets/hotwords.txt`，与重型本地运行时（`.venv` + 模型权重）完全解耦，支持跨盘符自动发现与纯断网离线加载。

**更新提醒**：一旦本文件夹有所变化，请更新本文档。

## 文件说明

### SKILL.md
- **地位**：核心技能定义文件
- **功能**：定义手动触发策略（`disable-model-invocation: true`）、转写前询问参会人数/称呼/主题/新术语、本地 GPU 离线转写调用，以及转写后将误识别词与高频术语回写 `assets/hotwords.txt` 的完整 Agent 交互闭环

### agents/
- **地位**：跨客户端触发策略与界面元数据目录
- **功能**：存放 `openai.yaml`，为 OpenAI Codex 等不读取 `disable-model-invocation` 的客户端声明 `policy.allow_implicit_invocation: false`（仅手动触发；详见 [agents/README.md](agents/README.md)）

### scripts/
- **地位**：命令行脚本与热词管理目录
- **功能**：包含统一入口 `transcribe.py`（跨盘符自动发现本机 FunASR GPU 环境与 FFmpeg、本地模型快照直连加载、离线转写与自检）及热词读写去重模块 `_hotwords.py`（详见 [scripts/README.md](scripts/README.md)）

### assets/
- **地位**：唯一持久科研热词资产目录
- **功能**：存放随日常使用持续沉淀的 `hotwords.txt`（全链路唯一热词源，不在模型目录重复维护；详见 [assets/README.md](assets/README.md)）

## 运行时与多机同步说明

- **自动发现**：无需配置路径，脚本会自动发现本机已安装 `funasr` 的 `.venv`/Conda 环境与同级 `models/`（跨盘符浅层扫描支持 Skill 安装在 C 盘、运行时位于 D/E 盘等场景；非常规位置可用 `FUNASR_HOME` 或 `--runtime` 覆盖）。
- **多机同步**：本技能随仓库分发即可直接跨机复用；重型运行时的 `.venv/` 不建议跨机同步，工位主机建议在排除 `.venv/` 后本地重建虚拟环境（`models/` 可直接同步复用或首次运行自动从 ModelScope 拉取）。
- **快速自检**：`python scripts/transcribe.py --check`（通过返回 `0`，缺少 FunASR 环境或 FFmpeg 返回 `2`）。
