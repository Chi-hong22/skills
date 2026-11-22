# Pandoc Converter Skill

基于本地 pandoc CLI 与 Python 标准库（零第三方依赖）的文档格式互转技能，支持多 Word 模板统一管理、Obsidian 笔记预处理与中文一键排版。

**更新提醒**：一旦本文件夹有所变化，请更新本文档。

## 文件说明

### SKILL.md
- **地位**：核心技能定义文件
- **功能**：转换入口用法、零依赖环境原则、多模板管理与命名规则、中文报告版式说明与注意事项

### scripts/
- **地位**：命令行脚本与底层工具目录
- **功能**：包含统一转换入口 `convert.py`、内置中文模板生成器 `make_reference_cn.py`、中文后处理 `postprocess_cn_docx.py` 与标准库 XML 工具 `_docx_xml.py`（详见 [scripts/README.md](scripts/README.md)）

### assets/
- **地位**：Word 参考模板统一存放目录
- **功能**：存放内置中文模板 `cn_paper_report.docx` 及用户后续导入的各类 `.docx` 模板，供 `--template` 按名调用（详见 [assets/README.md](assets/README.md)）
