"""Input: 一份由 pandoc 生成的中文 docx；仅使用 Python 标准库（通过 _docx_xml.py）。
Output: 就地修补 pandoc 不处理的局部版式——表格撑满版心、压成三线表并加粗表头，题注与图片居中。
Pos: 中文报告版式管线的后处理模块（可单独运行，也可由 convert.py --cn / --postprocess-cn 自动调用）。
一旦本文件被更新，务必更新开头注释、scripts/README.md 与 SKILL.md。

pandoc 写出的表格是 tblW=auto + 等分 gridCol，Word 会按等分列宽硬排，中文列名因此折行；
本脚本将其改为 100% 版心宽 + autofit，并统一三线表与题注样式。

用法：
    python scripts/postprocess_cn_docx.py report.docx
    python scripts/postprocess_cn_docx.py report.docx --center-time-range
"""
from __future__ import annotations

import argparse
import re
import sys
import xml.etree.ElementTree as ET
from pathlib import Path

from _docx_xml import (
    PPR_ORDER,
    TBLPR_ORDER,
    TCPR_ORDER,
    appendBorder,
    applyThreeLineBorders,
    ensureChild,
    ensureOrderedChild,
    makeElement,
    ptToTwips,
    qn,
    removeChildren,
    setBold,
    setFontSize,
    updateDocxParts,
)

CAPTION_PREFIX_RE = re.compile(r"^(表|图)\s*\d")
CAPTION_MAX_LEN = 60
CAPTION_SIZE_PT = 10.5
SENTENCE_ENDINGS = ("。", "！", "？", ".", "!", "?", "；", ";", "：", ":")


def paragraphText(para: ET.Element) -> str:
    return "".join(t.text or "" for t in para.iter(qn("w:t"))).strip()


def isCaptionParagraph(text: str) -> bool:
    """区分真正的图/表题注与以“图 1 展示了……”开头的正文长句。"""
    if not CAPTION_PREFIX_RE.match(text):
        return False
    if len(text) > CAPTION_MAX_LEN:
        return False
    return not text.endswith(SENTENCE_ENDINGS)


def isHeadingParagraph(para: ET.Element) -> bool:
    p_style = para.find(f"{qn('w:pPr')}/{qn('w:pStyle')}")
    if p_style is None:
        return False
    style_val = p_style.get(qn("w:val"), "")
    return style_val.startswith("Heading")


def centerParagraph(para: ET.Element) -> None:
    ppr = ensureChild(para, "w:pPr", insert_at=0)
    ensureOrderedChild(ppr, "w:jc", PPR_ORDER).set(qn("w:val"), "center")
    ensureOrderedChild(ppr, "w:ind", PPR_ORDER).set(qn("w:firstLine"), "0")


def setRunBold(run: ET.Element) -> None:
    setBold(ensureChild(run, "w:rPr", insert_at=0))


def fixTables(body: ET.Element) -> None:
    for tbl in body.iter(qn("w:tbl")):
        tbl_pr = ensureChild(tbl, "w:tblPr", insert_at=0)
        tbl_w = ensureOrderedChild(tbl_pr, "w:tblW", TBLPR_ORDER)
        tbl_w.set(qn("w:type"), "pct")
        tbl_w.set(qn("w:w"), "5000")

        if tbl_pr.find(qn("w:jc")) is None:
            ensureOrderedChild(tbl_pr, "w:jc", TBLPR_ORDER).set(qn("w:val"), "center")

        applyThreeLineBorders(tbl_pr)

        tbl_layout = ensureOrderedChild(tbl_pr, "w:tblLayout", TBLPR_ORDER)
        tbl_layout.set(qn("w:type"), "autofit")

        rows = tbl.findall(qn("w:tr"))
        for row_idx, row in enumerate(rows):
            if row_idx == 0:
                tr_pr = ensureChild(row, "w:trPr", insert_at=0)
                if tr_pr.find(qn("w:tblHeader")) is None:
                    tr_pr.append(makeElement("w:tblHeader"))
            for cell in row.findall(qn("w:tc")):
                tc_pr = ensureChild(cell, "w:tcPr", insert_at=0)
                if row_idx == 0:
                    removeChildren(tc_pr, "w:tcBorders")
                    tc_borders = ensureOrderedChild(tc_pr, "w:tcBorders", TCPR_ORDER)
                    appendBorder(tc_borders, "w:bottom", "single", 8)
                ensureOrderedChild(tc_pr, "w:vAlign", TCPR_ORDER).set(qn("w:val"), "center")

                for para in cell.findall(qn("w:p")):
                    ppr = ensureChild(para, "w:pPr", insert_at=0)
                    ensureOrderedChild(ppr, "w:ind", PPR_ORDER).set(qn("w:firstLine"), "0")
                    spacing = ensureOrderedChild(ppr, "w:spacing", PPR_ORDER)
                    spacing.set(qn("w:before"), "0")
                    spacing.set(qn("w:after"), "0")
                    if row_idx == 0:
                        for run in para.iter(qn("w:r")):
                            setRunBold(run)


def fixParagraphs(body: ET.Element, center_time_range: bool) -> None:
    drawing_tag = qn("w:drawing")
    spacing_6pt = ptToTwips(6)

    for para in body.findall(qn("w:p")):
        if para.find(f".//{drawing_tag}") is not None:
            centerParagraph(para)
            continue
        text = paragraphText(para)
        if center_time_range and text.startswith("时间范围"):
            centerParagraph(para)
            continue
        if isHeadingParagraph(para):
            continue
        if isCaptionParagraph(text):
            centerParagraph(para)
            ppr = ensureChild(para, "w:pPr", insert_at=0)
            ensureOrderedChild(ppr, "w:keepNext", PPR_ORDER)
            spacing = ensureOrderedChild(ppr, "w:spacing", PPR_ORDER)
            spacing.set(qn("w:before"), spacing_6pt)
            spacing.set(qn("w:after"), spacing_6pt)
            for run in para.iter(qn("w:r")):
                rpr = ensureChild(run, "w:rPr", insert_at=0)
                setBold(rpr)
                setFontSize(rpr, CAPTION_SIZE_PT)


def patchCnDocx(docx_path: Path, center_time_range: bool = False) -> None:
    def editDocument(doc_root: ET.Element) -> None:
        body = doc_root.find(qn("w:body"))
        if body is None:
            raise ValueError(f"Invalid docx (missing w:body): {docx_path}")
        fixTables(body)
        fixParagraphs(body, center_time_range=center_time_range)

    updateDocxParts(docx_path, docx_path, {"word/document.xml": editDocument})


def main() -> int:
    parser = argparse.ArgumentParser(description="修补中文 pandoc docx 的表格与题注版式")
    parser.add_argument("docx", type=Path, help="待修补的 docx（就地修改）")
    parser.add_argument(
        "--center-time-range",
        action="store_true",
        help="将“时间范围”开头段落居中（周报类文档可选启用）",
    )
    args = parser.parse_args()
    if not args.docx.is_file():
        print(f"not found: {args.docx}", file=sys.stderr)
        return 1
    patchCnDocx(args.docx, center_time_range=args.center_time_range)
    print(f"patched: {args.docx}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
