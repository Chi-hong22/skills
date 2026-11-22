"""Input: pandoc 可执行文件（PATH 中）；仅使用 Python 标准库（通过 _docx_xml.py）。
Output: assets/cn_paper_report.docx —— 中文报告/论文草稿参考模板，供 pandoc --reference-doc 使用。
Pos: pandoc-converter 技能内置中文模板的生成来源；改内置版式时改本脚本再重建，不手改 docx。
一旦本文件被更新，务必更新开头注释、scripts/README.md 与 SKILL.md。

默认版式规格：
A4、左右边距 3.17 cm、上下 2.54 cm；正文宋体 + Times New Roman 12 pt（小四）、两端对齐、首行缩进 2 字符；
标题宋体加粗 22/18/13.5 pt（一级居中、二三级左对齐）；引用段楷体；题注 10.5 pt 居中加粗；表格三线无竖线。

用法：
    python scripts/make_reference_cn.py               # 生成 assets/cn_paper_report.docx
    python scripts/make_reference_cn.py --out X.docx
"""
from __future__ import annotations

import argparse
import subprocess
import sys
import xml.etree.ElementTree as ET
from pathlib import Path

from _docx_xml import (
    PPR_ORDER,
    RPR_ORDER,
    SECTPR_ORDER,
    TBLPR_ORDER,
    applyThreeLineBorders,
    cmToTwips,
    ensureChild,
    ensureOrderedChild,
    insertInOrder,
    makeElement,
    ptToTwips,
    qn,
    removeChildren,
    setBold,
    setFontSize,
    updateDocxParts,
)

FONT_HAN = "宋体"
FONT_KAI = "楷体"
FONT_LATIN = "Times New Roman"

PAGE_WIDTH_CM = 21.0
PAGE_HEIGHT_CM = 29.7
MARGIN_LR_CM = 3.17
MARGIN_TB_CM = 2.54

BODY_SIZE_PT = 12.0
CAPTION_SIZE_PT = 10.5
FIRST_LINE_INDENT_PT = 24.0  # 12 pt × 2 字符

HEADING_SPECS = (
    ("Heading 1", 22.0, "center", 12.0, 6.0),
    ("Heading 2", 18.0, "left", 12.0, 6.0),
    ("Heading 3", 13.5, "left", 6.0, 3.0),
)

THEME_ATTRS = ("w:asciiTheme", "w:hAnsiTheme", "w:eastAsiaTheme", "w:cstheme")
SHADE_ATTRS = ("w:themeColor", "w:themeShade", "w:themeTint")


def findStyle(styles_root: ET.Element, name: str) -> ET.Element:
    for style in styles_root.findall(qn("w:style")):
        name_el = style.find(qn("w:name"))
        if name_el is not None and name_el.get(qn("w:val")) == name:
            return style
    raise KeyError(f"Style not found in pandoc reference.docx: {name}")


def setHanFont(rpr: ET.Element, han: str, latin: str) -> None:
    """显式写入中西文字体并清掉主题字体属性，避免 Word 回退到等线/Aptos。"""
    rfonts = ensureOrderedChild(rpr, "w:rFonts", RPR_ORDER)
    for attr in THEME_ATTRS:
        rfonts.attrib.pop(qn(attr), None)
    rfonts.set(qn("w:ascii"), latin)
    rfonts.set(qn("w:hAnsi"), latin)
    rfonts.set(qn("w:cs"), latin)
    rfonts.set(qn("w:eastAsia"), han)


def setColorBlack(rpr: ET.Element) -> None:
    color = ensureOrderedChild(rpr, "w:color", RPR_ORDER)
    for attr in SHADE_ATTRS:
        color.attrib.pop(qn(attr), None)
    color.set(qn("w:val"), "000000")


def setParagraphSpacing(
    ppr: ET.Element,
    before_pt: float,
    after_pt: float,
    line_multiple: float | None = None,
) -> None:
    spacing = ensureOrderedChild(ppr, "w:spacing", PPR_ORDER)
    spacing.set(qn("w:before"), ptToTwips(before_pt))
    spacing.set(qn("w:after"), ptToTwips(after_pt))
    if line_multiple is not None:
        spacing.set(qn("w:line"), str(round(line_multiple * 240)))
        spacing.set(qn("w:lineRule"), "auto")


def setFirstLineIndent(ppr: ET.Element, pt: float) -> None:
    ind = ensureOrderedChild(ppr, "w:ind", PPR_ORDER)
    ind.set(qn("w:firstLine"), ptToTwips(pt))


def setAlignment(ppr: ET.Element, align: str) -> None:
    jc = ensureOrderedChild(ppr, "w:jc", PPR_ORDER)
    jc.set(qn("w:val"), align)


def editDocumentXml(doc_root: ET.Element) -> None:
    body = doc_root.find(qn("w:body"))
    if body is None:
        raise ValueError("Invalid reference.docx: missing w:body")
    sect_pr = ensureChild(body, "w:sectPr")
    pg_sz = ensureOrderedChild(sect_pr, "w:pgSz", SECTPR_ORDER)
    pg_sz.set(qn("w:w"), cmToTwips(PAGE_WIDTH_CM))
    pg_sz.set(qn("w:h"), cmToTwips(PAGE_HEIGHT_CM))

    pg_mar = ensureOrderedChild(sect_pr, "w:pgMar", SECTPR_ORDER)
    pg_mar.set(qn("w:left"), cmToTwips(MARGIN_LR_CM))
    pg_mar.set(qn("w:right"), cmToTwips(MARGIN_LR_CM))
    pg_mar.set(qn("w:top"), cmToTwips(MARGIN_TB_CM))
    pg_mar.set(qn("w:bottom"), cmToTwips(MARGIN_TB_CM))


def editStylesXml(styles_root: ET.Element) -> None:
    # 文档默认：西文 Times New Roman、中文宋体、小四（12 pt = 24 半磅）
    doc_defaults = ensureChild(styles_root, "w:docDefaults", insert_at=0)
    rpr_default = ensureChild(doc_defaults, "w:rPrDefault")
    rpr_base = ensureChild(rpr_default, "w:rPr")
    setHanFont(rpr_base, FONT_HAN, FONT_LATIN)
    setFontSize(rpr_base, BODY_SIZE_PT)

    normal = findStyle(styles_root, "Normal")
    normal_ppr = ensureChild(normal, "w:pPr")
    normal_rpr = ensureChild(normal, "w:rPr")
    setHanFont(normal_rpr, FONT_HAN, FONT_LATIN)
    setFontSize(normal_rpr, BODY_SIZE_PT)
    setParagraphSpacing(normal_ppr, 0, 0, line_multiple=1.0)
    setAlignment(normal_ppr, "both")

    for name in ("Body Text", "First Paragraph", "Compact"):
        style = findStyle(styles_root, name)
        ppr = ensureChild(style, "w:pPr")
        setParagraphSpacing(ppr, 0, 0)
        setFirstLineIndent(ppr, FIRST_LINE_INDENT_PT)

    for name, size_pt, align, before_pt, after_pt in HEADING_SPECS:
        style = findStyle(styles_root, name)
        ppr = ensureChild(style, "w:pPr")
        rpr = ensureChild(style, "w:rPr")
        setHanFont(rpr, FONT_HAN, FONT_LATIN)
        setBold(rpr)
        setColorBlack(rpr)
        setFontSize(rpr, size_pt)
        ensureOrderedChild(ppr, "w:keepNext", PPR_ORDER)
        setParagraphSpacing(ppr, before_pt, after_pt)
        setFirstLineIndent(ppr, 0)
        setAlignment(ppr, align)

    caption = findStyle(styles_root, "Caption")
    caption_ppr = ensureChild(caption, "w:pPr")
    caption_rpr = ensureChild(caption, "w:rPr")
    setHanFont(caption_rpr, FONT_HAN, FONT_LATIN)
    setBold(caption_rpr)
    ensureOrderedChild(caption_rpr, "w:i", RPR_ORDER).set(qn("w:val"), "0")
    ensureOrderedChild(caption_rpr, "w:iCs", RPR_ORDER).set(qn("w:val"), "0")
    setColorBlack(caption_rpr)
    setFontSize(caption_rpr, CAPTION_SIZE_PT)
    setParagraphSpacing(caption_ppr, 6, 6)
    setFirstLineIndent(caption_ppr, 0)
    setAlignment(caption_ppr, "center")

    block = findStyle(styles_root, "Block Text")
    setHanFont(ensureChild(block, "w:rPr"), FONT_KAI, FONT_KAI)

    table_style = findStyle(styles_root, "Table")
    tbl_pr = ensureChild(table_style, "w:tblPr")
    removeChildren(tbl_pr, "w:tblInd", "w:tblCellMar")
    insertInOrder(tbl_pr, makeElement("w:tblInd", {"w:w": "0", "w:type": "dxa"}), TBLPR_ORDER)
    applyThreeLineBorders(tbl_pr)
    mar = ET.Element(qn("w:tblCellMar"))
    for tag, width in (("w:top", "0"), ("w:left", "108"), ("w:bottom", "0"), ("w:right", "108")):
        mar.append(makeElement(tag, {"w:w": width, "w:type": "dxa"}))
    insertInOrder(tbl_pr, mar, TBLPR_ORDER)

    # 兜底清理模板中残留的主题字体属性，防止 Word 回退为等线/Aptos
    for rfonts in styles_root.iter(qn("w:rFonts")):
        for attr in THEME_ATTRS:
            rfonts.attrib.pop(qn(attr), None)


def buildTemplate(out_path: Path) -> None:
    raw = subprocess.run(
        ["pandoc", "--print-default-data-file", "reference.docx"],
        capture_output=True,
        check=True,
    ).stdout
    updateDocxParts(
        raw,
        out_path,
        {
            "word/document.xml": editDocumentXml,
            "word/styles.xml": editStylesXml,
        },
    )
    print(f"written: {out_path} ({out_path.stat().st_size} bytes)")


def main() -> int:
    default_out = Path(__file__).resolve().parent.parent / "assets" / "cn_paper_report.docx"
    parser = argparse.ArgumentParser(
        description="生成中文报告/论文草稿参考模板（pandoc --reference-doc）"
    )
    parser.add_argument(
        "--out",
        type=Path,
        default=default_out,
        help="输出路径，默认 assets/cn_paper_report.docx",
    )
    args = parser.parse_args()
    try:
        buildTemplate(args.out)
    except FileNotFoundError:
        print("pandoc not found on PATH", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
