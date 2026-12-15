# Scripts

`funasr-transcribe` 的命令行脚本，支持在任意目录以系统 Python 直接调用，跨盘符自动发现本机 FunASR GPU 环境与 FFmpeg，无需手动配置路径。

**更新提醒**：一旦本文件夹有所变化，请更新本文档。

## 文件说明

### transcribe.py
- **地位**：统一转写与自检主入口
- **功能**：
  - 零硬编码自动发现本机 FunASR Python 虚拟环境/Conda 环境（支持跨盘符浅层扫描）与 FFmpeg（支持 `--python` / `--runtime` / `--ffmpeg` 覆盖）
  - 本地模型已缓存时直接传递快照目录给 `AutoModel`，实现零网络握手纯断网离线加载
  - `--check`：检查 FunASR 环境、PyTorch CUDA、GPU 型号、FFmpeg、4 个核心模型缓存状态与热词数（缺少依赖时返回退出码 `2`）
  - 音视频转写：经 FFmpeg 转 16 kHz 单声道 WAV，调用 `SeACo-Paraformer-large` + `FSMN-VAD` + `CT-Punc` + `CAM++` 输出带时间戳与发言人标签的 `.txt` / `.srt`
  - `--list-hotwords` / `--add-hotwords`：调用 `_hotwords.py` 查询与增量去重更新热词库

### _hotwords.py
- **地位**：热词库读写与去重共用模块
- **功能**：提供大小写不敏感去重、词条解析、注释过滤读取与按分组标题精确匹配的增量写回能力
