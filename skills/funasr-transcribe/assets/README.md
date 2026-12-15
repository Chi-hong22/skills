# Assets

存放 `funasr-transcribe` 长期复用的科研热词资产。

**更新提醒**：一旦本文件夹有所变化，请更新本文档。

## 文件说明

### hotwords.txt
- **地位**：全链路唯一持久热词来源（不在模型缓存目录重复维护）
- **功能**：预置海洋机器人与测深 SLAM 领域核心术语及高频语音易错词，每次转写自动加载给 `SeACo-Paraformer-large`；日常使用中通过 `python scripts/transcribe.py --add-hotwords "词1,词2"` 自动去重增量更新
