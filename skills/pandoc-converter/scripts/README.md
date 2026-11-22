# Scripts

pandoc-converter 的纯 Python 标准库脚本（无需安装 `python-docx` 等第三方包），支持一键转换与模板维护。

**更新提醒**：一旦本文件夹有所变化，请更新本文档。

## 文件说明

### convert.py
- **地位**：统一转换主入口
- **功能**：按扩展名推断格式、按名/路径加载 `assets/` 模板、预处理 Obsidian 图片/链接与 YAML frontmatter、自动清理临时文件、`--cn` 一键完成中文转换与后处理、`--check` 与 `--list-templates` 自检

### make_reference_cn.py
- **地位**：内置中文模板唯一生成来源
- **功能**：以 pandoc 默认 reference.docx 为基底，通过标准库写入页面、字体、标题、引用、题注与三线表样式，生成 `assets/cn_paper_report.docx`

### postprocess_cn_docx.py
- **地位**：中文 Word 局部版式后处理模块
- **功能**：表格撑满版心并压成三线表、表头加粗、单元格垂直居中、图片与短题注居中（防正文长句误伤）；周报“时间范围”居中通过 `--center-time-range` 可选开启

### _docx_xml.py
- **地位**：docx OOXML 底层共用工具
- **功能**：基于 Python 标准库 `zipfile` 与 `xml.etree.ElementTree` 实现命名空间保真读写、原子写回、单位换算与三线表边框构造
