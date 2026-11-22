---
name: pandoc-converter
description: Use when converting documents between Markdown, Word, PDF, HTML, LaTeX, EPUB, and other pandoc-supported formats, especially when a local pandoc CLI workflow is preferred over manual export.
---

# Pandoc Converter

通过本地 `pandoc` CLI 完成文档格式互转（Markdown / Word / PDF / HTML / LaTeX / EPUB 等），支持 Obsidian 笔记预处理、多 Word 模板按名复用，以及一键中文报告/论文草稿排版。

## 适用与不适用

适用：
- Markdown 转 Word、PDF、HTML、EPUB、LaTeX
- Word 转 Markdown 便于版本管理
- Obsidian 笔记导出（自动处理 `![[image.png|caption|500]]` 图片嵌入、`[[link]]` 与 YAML frontmatter）
- 复用个人沉淀的多个 Word 参考模板（放进 `assets/` 导入一次即可长期复用）

不适用：
- 精细编辑已有 `.docx` 复杂版面、审阅批注或底层结构（优先用 `docx` / `doc` skill）

## 环境与依赖原则（重要）

- **零第三方 Python 依赖**：全部脚本仅使用 Python 3.8+ 标准库与本地 `pandoc` CLI，**不要执行 `pip install`、不要新建虚拟环境**。
- 复用本机已有的 `python` 与 `pandoc` 即可；如需导出 PDF（走 LaTeX 引擎），本机需另装 LaTeX 发行版。

## 快速上手

下文 `<skill>` 指本技能目录路径；命令可在任意文档目录执行，脚本会自动定位 `assets/` 下的模板。

### 1. 环境与模板自检

```powershell
# 检查本机 Python、pandoc 与可用模板
python <skill>/scripts/convert.py --check

# 列出 assets/ 下已导入的全部 Word 模板
python <skill>/scripts/convert.py --list-templates
```

### 2. 常见转换

```powershell
# 中文报告/论文草稿一键转 Word（默认套用 cn_paper_report 模板 + 去 YAML 头部 + 限图宽 14.5cm + 修三线表/题注/图片居中）
python <skill>/scripts/convert.py report.md report.docx --cn

# 中文周报（在 --cn 基础上额外将“时间范围”开头行居中）
python <skill>/scripts/convert.py weekly.md weekly.docx --cn --center-time-range

# 按名称复用 assets/ 中导入的任意 Word 模板（不强改该模板自带表格样式）
python <skill>/scripts/convert.py draft.md draft.docx --template thesis_lab

# 临时指定外部 Word 模板路径
python <skill>/scripts/convert.py draft.md draft.docx --template D:\templates\advisor.docx

# 通用互转（Word -> Markdown / HTML / PDF）
python <skill>/scripts/convert.py input.docx output.md
python <skill>/scripts/convert.py input.md output.html --toc
python <skill>/scripts/convert.py input.md output.pdf
```

### 3. 直接调用 pandoc（简单场景）

```powershell
pandoc input.md -o output.docx
pandoc input.docx -o output.md
```

## 多模板管理与命名规则

所有可复用的 Word 参考模板统一存放在 `assets/` 目录：

- **导入一次直接用**：拿到导师、学校或期刊的 `.docx` 样板后，直接复制进 `assets/` 并按用途命名，随后即可用 `--template <文件名不带后缀>` 调用，无需改代码。
- **推荐命名格式**：`<场景或来源>.docx`（小写英文 + 下划线，见名知意），并在 `assets/README.md` 登记一行用途，例如：
  - `cn_paper_report.docx` — 内置中文报告/论文草稿基础模板（脚本生成）
  - `thesis_lab.docx` — 导入的课题组/学位论文模板（示例）
  - `journal_xxx.docx` — 导入的期刊模板（示例）
- **样式保护边界**：
  - 使用 `--template <外部模板>` 时，默认**不**强行跑三线表后处理，避免覆盖原模板自有表格/题注样式；如确需三线表修补，再显式加 `--postprocess-cn`。
  - 使用 `--cn` 时，默认套用 `cn_paper_report` 并完整执行预处理与后处理（若同时传 `--template`，则使用指定模板）。

## 内置中文模板（`cn_paper_report.docx`）

`assets/cn_paper_report.docx` 由 `scripts/make_reference_cn.py` 基于 pandoc 默认模板生成，**不要手改该 docx**，调版式请改脚本顶部常量后重新生成：

```powershell
python <skill>/scripts/make_reference_cn.py
```

内置版式规格：
- 页面：A4，左右边距 3.17 cm，上下边距 2.54 cm（版心宽 ≈ 14.66 cm，默认图片宽 `14.5cm`）
- 正文：宋体 + Times New Roman，12 pt（小四），两端对齐，首行缩进 2 字符
- 标题：宋体加粗，黑色，一级 22 pt 居中、二级 18 pt 左对齐、三级 13.5 pt 左对齐
- 引用：楷体；题注：10.5 pt（五号）居中加粗；表格：三线表无竖线、100% 版心宽 + autofit、表头加粗

后处理行为（`scripts/postprocess_cn_docx.py`，`--cn` 已自动调用，也可单独执行）：
- 表格压成三线表（仅保留上下粗线与表头下线）、单元格垂直居中、首行重复表头并加粗
- 图片段落自动居中、清首行缩进
- 仅对短题注（以 `图 N` / `表 N` 开头、长度 ≤ 60 字且不以句末标点结尾）居中加粗为 10.5 pt，避免误伤“图 1 展示了……”类正文长句
- “时间范围”开头行居中默认关闭，周报场景加 `--center-time-range` 开启

## 脚本与目录结构

- `scripts/convert.py` — 统一转换入口（模板寻址、Obsidian 预处理、去 frontmatter、调用 pandoc、可选后处理）
- `scripts/make_reference_cn.py` — 生成 `assets/cn_paper_report.docx`
- `scripts/postprocess_cn_docx.py` — 中文 Word 表格、图片与题注后处理（可单独运行）
- `scripts/_docx_xml.py` — 纯标准库 OOXML 读写与三线表边框共用工具
- `assets/cn_paper_report.docx` — 内置中文报告/论文草稿参考模板

## 常见注意事项

- `pandoc` 未安装或不在 `PATH` 中时，先运行 `--check` 或通过 `--pandoc` 指定路径
- Markdown 中存在多个同名附件时，`convert.py` 会在 `stderr` 输出重名警告并保留原路径，此时请补充相对路径
- 主题字体属性（`asciiTheme` 等）优先级高于显式字体；若自行导入外部 Word 模板出现中文变等线/西文变 Aptos，先检查模板内主题字体设置
- 列表项目符号沿用 pandoc 默认 Symbol 字体，导出 PDF 时可能多出 SymbolMT/ArialMT 内嵌记录，不影响中文正文
