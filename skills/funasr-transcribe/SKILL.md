---
name: funasr-transcribe
description: Offline Chinese and Chinese-English mixed research meeting transcription on local GPU with Alibaba FunASR (SeACo-Paraformer-large + CAM++ speaker diarization), including pre-run context collection and hotwords.txt sync. Manual invocation only (invoke explicitly via /funasr-transcribe or $funasr-transcribe).
compatibility: Requires Python 3, local Alibaba FunASR GPU environment, and FFmpeg (auto-discovered by scripts/transcribe.py).
disable-model-invocation: true
---

# FunASR 科研会议离线语音转写

通过本地离线 **FunASR**（`SeACo-Paraformer-large` 热词增强大模型 + `FSMN-VAD` 静音切分 + `CT-Punc` 标点恢复 + `CAM++` 声纹说话人分离）在本地 NVIDIA GPU 上将音视频转写为**带时间戳与发言人标签的会议记录 `.txt`**（可选 `.srt`），并在使用过程中持续沉淀个人科研热词库 `assets/hotwords.txt`。

## 适用与不适用

适用：
- 导师 1 对 1 论文讨论、课题组会、答辩预演等中文为主、夹杂英文学术术语的录音/视频离线转写（`.m4a` / `.mp3` / `.wav` / `.mp4` 等）
- 需要区分多位发言人（`发言人1` / `发言人2` 或自定义角色名）并带 `[HH:MM:SS]` 时间戳输出
- 转写后交给 AI 进一步整理会议纪要、行动项或论文修改意见
- 需要长期维护并自动迭代个人领域热词表（如 AUV / SLAM / 海洋机器人术语、人名）

不适用：
- 大段全英文国际报告或纯外语视频（此类场景优先用 Whisper `large-v3-turbo`）
- 实时同声传译或云端多人协作在线文档

## 环境与自动发现原则（零路径配置）

- **自动发现本机 FunASR 环境**：脚本不硬编码任何个人盘符或目录路径。在任意目录以系统 `python` 运行 `scripts/transcribe.py` 时，会按顺序自动发现本机已安装 `funasr` 的 Python 环境（显式 `--python`/`--runtime` → 环境变量 `FUNASR_PYTHON`/`FUNASR_HOME` → 当前 Python → `PATH` 中的 `funasr` → Conda 环境 → 工作区祖先目录与用户目录 → 各本地盘符浅层工具/代码目录），并自动推断其同级 `models/` 缓存目录；本地模型已缓存时直接读取快照目录实现零网络握手离线加载，**无需手动配置路径或激活虚拟环境**。
- **自动发现 FFmpeg**：依次检查 `--ffmpeg` / `FUNASR_FFMPEG` → 系统 `PATH` → FunASR 运行时内置 `ffmpeg` → 虚拟环境中的 `imageio-ffmpeg`。
- **目录解耦**：技能目录 `<skill>` 仅存放轻量 `SKILL.md`、脚本与可版本管理的热词库 `assets/hotwords.txt`；重型运行时 `.venv`（含 CUDA PyTorch、FunASR、ModelScope）与本地模型权重放在本机独立目录（4 个核心模型权重约 2.1 GB，连同完整 CUDA `.venv` 合计约 7 GB）。
- **无额外外壳**：全部工作流由 Agent 通过 `scripts/transcribe.py` 完成，不需要 `.bat` 或本地网页界面。

## 标准交互工作流（Agent 执行准则）

仅在用户手动调用本技能（如 `/funasr-transcribe`、`$funasr-transcribe` 或明确指定使用本技能）时执行，不因普通对话提及录音或转写而自动触发。启动后按以下 4 步推进：

### 第 1 步：转写前收集必要上下文（先问再跑）
在启动转写前，若用户尚未提供，用简短问题一次问清以下必要信息（不啰嗦，用户答“默认/不知道”就直接推进）：
1. **参会人数**：大概有几个人发言？（传入 `--speakers N` 可显著提升 `CAM++` 声纹分离准确率；不确定时留空自动估计）
2. **发言人称呼（可选）**：是否需要直接标记角色名？（如 `导师,我`；不填则默认 `发言人1 / 发言人2`，也可先出编号、转写后再结合上下文替用户映射）
3. **本次主题与新增专有名词**：本次讨论涉及哪些新缩写、算法名、传感器名或人名？（作为本次 `--extra-hotwords` 临时热词，并在确认后沉淀进 `assets/hotwords.txt`）
4. **输出需求**：默认在原文件同目录生成 `原文件名_会议记录.txt`（合并同一人连续短句）；如还需 `.srt` 字幕或逐句不合并，按需追加 `--format both` / `--no-merge-turns`。

### 第 2 步：环境自检与本地 GPU 转写
```powershell
# 1. 首次或排障时先自检运行时、CUDA 显卡、ffmpeg 与热词库
python <skill>/scripts/transcribe.py --check

# 2. 常规科研讨论转写（例：2 人讨论，临时补充本次新术语）
python <skill>/scripts/transcribe.py "D:\path\to\meeting.m4a" --speakers 2 --extra-hotwords "因子图,MBES,回环检测"

# 3. 已知顺序角色名或同时导出 SRT
python <skill>/scripts/transcribe.py "D:\path\to\meeting.m4a" --speakers 2 --speaker-names "发言人A,发言人B" --format both

# 4. 指定输出路径或关闭同发言人段落合并（保留逐句时间戳）
python <skill>/scripts/transcribe.py "D:\path\to\meeting.m4a" -o "D:\path\to\out.txt" --no-merge-turns
```

### 第 3 步：交付初稿并核对专业词与发言人
- 汇报转写耗时、识别到的发言人数量、输出文件链接及核心摘要/前几段预览。
- 提醒用户检查：
  1. `发言人1 / 发言人2` 分别对应谁（若用户告知映射，可直接帮用户批量替换为真实称呼）；
  2. 是否有专业术语、英文缩写或人名被误识别。

### 第 4 步：将错误识别词与高频词同步到 `hotwords.txt`（闭环进化）
每当用户在沟通中指出某处**识别错误**（如把 `MBES` 识别成 `MBS`、把 `因子图` 识别成 `音子图`），或新提到**高频专业词汇 / 课题组人名 / 常用模型名**时：
1. 帮用户修正当前会议记录中的错词；
2. 主动调用热词同步命令，将正确词条增量去重写入 `assets/hotwords.txt`（并在汇报中列出本次新增入库的词条）：

```powershell
# 查看当前已沉淀热词
python <skill>/scripts/transcribe.py --list-hotwords

# 将本次纠正或新增的高频词汇同步写入 assets/hotwords.txt（自动去重）
python <skill>/scripts/transcribe.py --add-hotwords "MBES,因子图,声速剖面,测深SLAM" --group "用户校对新增"
```

## 热词编写建议（`assets/hotwords.txt`）

- 每行一个词条，支持 `# 分组名` 注释与空行。
- 适合加入：高频中文学术短语（2~6 字，如 `回环检测`、`声速剖面`、`多波束`）、常见英文缩写（如 `AUV`、`SLAM`、`DVL`、`MBES`）、特定人名/地名/数据集名。
- 避免加入：极常见日常停用词或过长整句（热词过多过杂会稀释 `SeACo` 注意力权重，建议核心热词保持精炼，一般不超过 100~200 条）。

## 脚本与目录结构

- `agents/openai.yaml` — OpenAI Codex 等客户端的界面元数据与手动触发策略（`policy.allow_implicit_invocation: false`）
- `scripts/transcribe.py` — 统一 CLI 入口（自动发现本机 FunASR 环境与 FFmpeg、自动切换虚拟环境、GPU 推理 `SeACo-Paraformer-large` + `CAM++`、输出 `.txt`/`.srt`）
- `scripts/_hotwords.py` — 热词库读写、大小写不敏感去重与分组增量写回共用模块
- `assets/hotwords.txt` — 持久沉淀的领域热词库（每次转写自动加载）
- `assets/README.md` — 热词库维护规范

## 常见注意事项

- 首次运行会自动从 ModelScope 下载 4 个离线模型到本地 `models/`（模型权重共约 2.1 GB，连同 CUDA 虚拟环境约 7 GB），之后完全离线运行不依赖网络。
- 音频路径支持任意含中文路径；FunASR 运行时虚拟环境建议建在纯英文路径，避免 Windows 底层 C++ 扩展踩中文路径坑。
- 若本机 FunASR 装在非常规位置导致自动发现失败，运行 `--check` 会返回退出码 `2`，此时通过 `--runtime <目录>` 或设置环境变量 `FUNASR_HOME` 即可覆盖。
- 若多人在同一秒内重叠抢话，`CAM++` 声纹标签可能出现短暂切换，属单通道录音的物理边界；结合上下文交给 AI 整理纪要即可平滑纠正。
