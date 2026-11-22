"""Input: 仅依赖 Python 标准库（zipfile / xml.etree.ElementTree）；无第三方包依赖。
Output: 为 make_reference_cn.py 与 postprocess_cn_docx.py 提供 OOXML 读写、命名空间保真、样式属性与三线表边框工具。
Pos: pandoc-converter 技能的零依赖 docx XML 底层工具模块。
一旦本文件被更新，务必更新开头注释及 scripts/README.md。
"""
from __future__ import annotations

import io
import os
import re
import tempfile
import zipfile
import xml.etree.ElementTree as ET
from pathlib import Path
from typing import Callable

W_NS = "http://schemas.openxmlformats.org/wordprocessingml/2006/main"
NS_MAP = {"w": W_NS}
ROOT_START_RE = re.compile(rb"(<[A-Za-z_][\w:.-]*\b)([^>]*?)(/?>)", re.DOTALL)

# 严格遵循 OOXML Schema 顺序，避免新增节点被插到 w:rStyle / w:numPr 等前序标签之前
PPR_ORDER = (
    "w:pStyle",
    "w:keepNext",
    "w:keepLines",
    "w:pageBreakBefore",
    "w:framePr",
    "w:widowControl",
    "w:numPr",
    "w:suppressLineNumbers",
    "w:pBdr",
    "w:shd",
    "w:tabs",
    "w:suppressAutoHyphens",
    "w:kinsoku",
    "w:wordWrap",
    "w:overflowPunct",
    "w:topLinePunct",
    "w:autoSpaceDE",
    "w:autoSpaceDN",
    "w:bidi",
    "w:adjustRightInd",
    "w:snapToGrid",
    "w:spacing",
    "w:ind",
    "w:contextualSpacing",
    "w:mirrorIndents",
    "w:suppressOverlap",
    "w:jc",
    "w:textDirection",
    "w:textAlignment",
    "w:textboxTightWrap",
    "w:outlineLvl",
    "w:divId",
    "w:cnfStyle",
    "w:rPr",
    "w:sectPr",
    "w:pPrChange",
)
RPR_ORDER = (
    "w:rStyle",
    "w:rFonts",
    "w:b",
    "w:bCs",
    "w:i",
    "w:iCs",
    "w:caps",
    "w:smallCaps",
    "w:strike",
    "w:dstrike",
    "w:outline",
    "w:shadow",
    "w:emboss",
    "w:imprint",
    "w:noProof",
    "w:snapToGrid",
    "w:vanish",
    "w:webHidden",
    "w:color",
    "w:spacing",
    "w:w",
    "w:kern",
    "w:position",
    "w:sz",
    "w:szCs",
    "w:highlight",
    "w:u",
    "w:effect",
    "w:bdr",
    "w:shd",
    "w:fitText",
    "w:vertAlign",
    "w:rtl",
    "w:cs",
    "w:em",
    "w:lang",
    "w:eastAsianLayout",
    "w:specVanish",
    "w:oMath",
    "w:rPrChange",
)
TBLPR_ORDER = (
    "w:tblStyle",
    "w:tblpPr",
    "w:tblOverlap",
    "w:bidiVisual",
    "w:tblStyleRowBandSize",
    "w:tblStyleColBandSize",
    "w:tblW",
    "w:jc",
    "w:tblCellSpacing",
    "w:tblInd",
    "w:tblBorders",
    "w:shd",
    "w:tblLayout",
    "w:tblCellMar",
    "w:tblLook",
    "w:tblCaption",
    "w:tblDescription",
    "w:tblPrChange",
)
TCPR_ORDER = (
    "w:cnfStyle",
    "w:tcW",
    "w:gridSpan",
    "w:hMerge",
    "w:vMerge",
    "w:tcBorders",
    "w:shd",
    "w:noWrap",
    "w:tcMar",
    "w:textDirection",
    "w:tcFitText",
    "w:vAlign",
    "w:hideMark",
    "w:headers",
    "w:cellIns",
    "w:cellDel",
    "w:cellMerge",
    "w:tcPrChange",
)
SECTPR_ORDER = ("w:footnotePr", "w:endnotePr", "w:pgSz", "w:pgMar")


def qn(tag: str) -> str:
    prefix, local = tag.split(":", 1)
    return f"{{{NS_MAP[prefix]}}}{local}"


def cmToTwips(cm: float) -> str:
    return str(round(cm * 1440 / 2.54))


def ptToTwips(pt: float) -> str:
    return str(round(pt * 20))


def ptToHalfPt(pt: float) -> str:
    return str(round(pt * 2))


def makeElement(tag: str, attrs: dict[str, str] | None = None) -> ET.Element:
    elem = ET.Element(qn(tag))
    if attrs:
        for key, value in attrs.items():
            elem.set(qn(key), value)
    return elem


def ensureChild(
    parent: ET.Element,
    tag: str,
    insert_at: int | None = None,
) -> ET.Element:
    qtag = qn(tag)
    child = parent.find(qtag)
    if child is not None:
        return child
    child = ET.Element(qtag)
    if insert_at is None:
        parent.append(child)
    else:
        parent.insert(insert_at, child)
    return child


def insertInOrder(
    parent: ET.Element,
    child: ET.Element,
    order: tuple[str, ...],
) -> None:
    """按 OOXML 顺序插入子节点，避免 Word 提示文档结构异常。"""
    order_q = [qn(tag) for tag in order]
    target_idx = order_q.index(child.tag) if child.tag in order_q else len(order_q)
    for idx, existing in enumerate(list(parent)):
        existing_idx = order_q.index(existing.tag) if existing.tag in order_q else len(order_q)
        if existing_idx > target_idx:
            parent.insert(idx, child)
            return
    parent.append(child)


def ensureOrderedChild(
    parent: ET.Element,
    tag: str,
    order: tuple[str, ...],
) -> ET.Element:
    qtag = qn(tag)
    child = parent.find(qtag)
    if child is not None:
        return child
    child = ET.Element(qtag)
    insertInOrder(parent, child, order)
    return child


def removeChildren(parent: ET.Element, *tags: str) -> None:
    for tag in tags:
        for child in list(parent.findall(qn(tag))):
            parent.remove(child)


def setBold(rpr: ET.Element) -> None:
    ensureOrderedChild(rpr, "w:b", RPR_ORDER).attrib.pop(qn("w:val"), None)
    ensureOrderedChild(rpr, "w:bCs", RPR_ORDER).attrib.pop(qn("w:val"), None)


def setFontSize(rpr: ET.Element, pt: float) -> None:
    half_pt = ptToHalfPt(pt)
    for tag in ("w:sz", "w:szCs"):
        ensureOrderedChild(rpr, tag, RPR_ORDER).set(qn("w:val"), half_pt)


def appendBorder(parent: ET.Element, tag: str, val: str, size: int = 0) -> None:
    parent.append(
        makeElement(
            tag,
            {
                "w:val": val,
                "w:sz": str(size),
                "w:space": "0",
                "w:color": "000000" if val == "single" else "auto",
            },
        )
    )


def applyThreeLineBorders(tbl_pr: ET.Element) -> None:
    """三线表外框：仅留上下两条粗线，去除左右边框与内部横竖线。"""
    removeChildren(tbl_pr, "w:tblBorders")
    borders = ET.Element(qn("w:tblBorders"))
    for tag, val, size in (
        ("w:top", "single", 8),
        ("w:left", "none", 0),
        ("w:bottom", "single", 8),
        ("w:right", "none", 0),
        ("w:insideH", "none", 0),
        ("w:insideV", "none", 0),
    ):
        appendBorder(borders, tag, val, size)
    insertInOrder(tbl_pr, borders, TBLPR_ORDER)


def _collectRootNamespaces(raw_xml: bytes) -> list[tuple[str, str]]:
    """仅收集根节点上声明的命名空间，避免把子节点局部默认命名空间提升到根节点。"""
    seen: dict[str, str] = {}
    for event, item in ET.iterparse(io.BytesIO(raw_xml), events=("start-ns", "start")):
        if event == "start-ns":
            prefix, uri = item
            if prefix not in seen:
                seen[prefix] = uri
        else:
            break
    return list(seen.items())


def _serializeXml(root: ET.Element, namespaces: list[tuple[str, str]]) -> bytes:
    for prefix, uri in namespaces:
        if prefix:
            ET.register_namespace(prefix, uri)
    data = ET.tostring(root, encoding="utf-8", xml_declaration=True)
    # 保留原始根节点声明（如 mc:Ignorable 引用的前缀），防止 Word 报修补警告
    match = ROOT_START_RE.search(data)
    if not match:
        return data
    attrs_blob = match.group(2)
    extra: list[bytes] = []
    for prefix, uri in namespaces:
        decl_key = f"xmlns:{prefix}=".encode("utf-8") if prefix else b"xmlns="
        if decl_key not in attrs_blob:
            attr_name = f"xmlns:{prefix}" if prefix else "xmlns"
            extra.append(f' {attr_name}="{uri}"'.encode("utf-8"))
    if not extra:
        return data
    return (
        data[: match.start(3)]
        + b"".join(extra)
        + data[match.start(3) :]
    )


def updateDocxParts(
    src: Path | bytes,
    dst: Path,
    editors: dict[str, Callable[[ET.Element], None]],
) -> None:
    """读取 docx 压缩包，仅修改指定 XML 部件并原子写入目标路径。"""
    source_obj: Path | io.BytesIO = (
        io.BytesIO(src) if isinstance(src, (bytes, bytearray)) else src
    )
    dst.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp_name = tempfile.mkstemp(prefix=".docx_tmp_", suffix=".docx", dir=str(dst.parent))
    os.close(fd)
    tmp_path = Path(tmp_name)
    try:
        with zipfile.ZipFile(source_obj, "r") as zin, zipfile.ZipFile(tmp_path, "w") as zout:
            for item in zin.infolist():
                payload = zin.read(item.filename)
                if item.filename in editors:
                    namespaces = _collectRootNamespaces(payload)
                    root = ET.fromstring(payload)
                    editors[item.filename](root)
                    payload = _serializeXml(root, namespaces)
                new_info = zipfile.ZipInfo(item.filename, date_time=item.date_time)
                new_info.compress_type = item.compress_type
                zout.writestr(new_info, payload)
        os.replace(tmp_path, dst)
    except Exception:
        if tmp_path.exists():
            tmp_path.unlink()
        raise
