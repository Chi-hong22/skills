# Assets

pandoc 转换用的 Word 参考模板统一存放目录；导入 `.docx` 到此处即可通过 `convert.py --template <文件名>` 直接复用。

**更新提醒**：一旦本文件夹有所变化，请更新本文档。

## 命名建议

- 格式：`<场景或来源>.docx`（如 `cn_paper_report.docx`、`thesis_lab.docx`、`journal_xxx.docx`）
- 查看当前可用模板：`python scripts/convert.py --list-templates`

## 模板清单

### cn_paper_report.docx
- **地位**：内置中文报告/论文草稿参考模板（`--cn` 默认使用）
- **来源**：脚本生成（由 `scripts/make_reference_cn.py` 生成，不要手改 docx）
- **功能**：A4、左右 3.17 cm / 上下 2.54 cm、正文宋体 + Times New Roman 12 pt 首行缩进 2 字符、标题宋体加粗、楷体引用、三线表无竖线
