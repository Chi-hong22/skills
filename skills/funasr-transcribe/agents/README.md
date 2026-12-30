# Agents

存放 `funasr-transcribe` 面向特定 Agent 客户端的兼容配置。

**更新提醒**：一旦本文件夹有所变化，请更新本文档。

## 文件说明

### openai.yaml
- **地位**：OpenAI Codex 兼容元数据与触发策略文件
- **功能**：提供展示名、简述、默认提示词，并通过 `policy.allow_implicit_invocation: false` 限制为仅手动触发（`$funasr-transcribe`）
