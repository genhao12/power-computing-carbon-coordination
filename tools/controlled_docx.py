"""Format the audited Markdown draft. Requires python-docx, native OMML and the document helpers."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import tempfile
from zipfile import ZipFile

from docx import Document
from docx.enum.text import WD_ALIGN_PARAGRAPH as Align
from docx.enum.table import WD_CELL_VERTICAL_ALIGNMENT as Vertical
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.shared import Inches, Pt, RGBColor
from lxml import etree

ROOT = Path(__file__).resolve().parents[1]
PAPER = ROOT / "paper_5dc_controlled"
NOTES = {
    "摘要": "五站配对实验，tables/summary.csv，main 工况 S0、S3 和 S4。气象日统计见 tables/statistics.json 中 S4-S0。",
    "3 仿真设置": "IEEE 14 节点五站主工况，v70_lcc_v4/configs/base_5dc.json。公开作业取自 data_processed/alibaba_v2020_24h.csv，日期与气象输入见 v70_lcc_v4/data_io/era5.py。",
    "4.1": "五站配对实验，tables/summary.csv 和 tables/contributions.csv 的 main 分组。",
    "4.3": "配对样本见 tables/paired.csv 的 weather 分组。分位数与尾部均值见 tables/risk.csv。",
    "4.4": "五站配对实验，tables/paired.csv 的 scale、line、window 和 price 分组。",
    "4.5": "五站配对实验，tables/summary.csv 中 2023 年 4 月 10 日的 S0、S4、Uncapped 和 Cost100。",
    "4.6": "日前约束扫描见 results/controlled_5dc/frontier 下各工况 CSV 与 potential.json。执行限额筛选见 tables/execution_limits.csv。",
    "4.7": "IEEE 39 节点扩展，tables/ieee39.csv 中 base 和 stress 两组。",
    "5 机组": "逐时出力复核见 tables/power_corrections.csv，汇总及 S4 与 S0 的配对差分别见 tables/power_check.csv 和 tables/power_pairs.csv。",
}
WIDTHS = [
    [15, 20, 20, 45],
    [16, 10, 10, 12, 11, 12, 9, 11, 9],
    [18, 16, 16, 16, 15, 19],
    [14, 10, 10, 14, 14, 12, 13, 13],
    [23, 10, 13, 12, 12, 12, 18],
    [17, 12, 12, 12, 12, 12, 11, 12],
    [17, 17, 17, 15, 16, 18],
    [16, 14, 14, 14, 14, 14, 14],
    [17, 12, 13, 14, 12, 11, 10, 11],
    [26, 11, 17, 16, 16, 14],
]
TITLES = [
    "五组调度对照",
    "两种线路条件的执行结果",
    "安全反馈前后的弃电量",
    "气象日均值与尾部风险",
    "参数扫描中的收益方向",
    "4 月 10 日服务器调度诊断",
    "日前最小弃电与约束扫描",
    "成本不增加时满足减排、消纳与等待要求的天数",
    "六站系统的服务质量与电网安全",
    "机组出力复核后的日均差与减排天数",
]


def node(name, **attrs):
    el = OxmlElement(name)
    for key, val in attrs.items():
        el.set(qn(name.split(":")[0] + ":" + key), str(val))
    return el


def mr(text):
    r = node("m:r")
    t = node("m:t")
    t.text = text
    r.append(t)
    return r


def expr(text):
    # Only the manuscript's simple subscript and superscript expressions are accepted.
    s = text.replace(r"\rm ", "").replace(r"\times", "×").replace(r"\lambda", "λ")
    s = s.replace("-", "−").replace(r"\ge", "≥").replace("&", "").strip()
    while s:
        token = re.match(r"([A-Za-zλ]|\d+)([_^])(?:\{([^{}]+)\}|([A-Za-z0-9]))", s)
        if token:
            sub = "sub" if token[2] == "_" else "sup"
            x = node("m:sSub" if sub == "sub" else "m:sSup")
            z = node("m:e")
            z.append(mr(token[1]))
            x.append(z)
            index = node("m:" + sub)
            index.append(mr(token[3] or token[4]))
            x.append(index)
            yield x
            s = s[token.end() :]
        else:
            if s[0] in "\\^_{}":
                raise ValueError("Unsupported expression: " + text)
            yield mr(s[0])
            s = s[1:]


def sigma(sub, sup, operand):
    s = node("m:nary")
    p = node("m:naryPr")
    p.append(node("m:chr", val="∑"))
    p.append(node("m:limLoc", val="undOvr"))
    if not sup:
        p.append(node("m:supHide", val="1"))
    s.append(p)
    for label, value in (("sub", sub), ("sup", sup), ("e", operand)):
        el = node("m:" + label)
        el.extend(expr(value))
        s.append(el)
    return s


def equation(doc, block):
    p = doc.add_paragraph()
    p.alignment = Align.CENTER
    if block.startswith(r"\sum"):
        math = node("m:oMath")
        math.append(sigma("s", "", "y_{js}"))
        math.extend(expr("=1,　"))
        math.append(sigma("t=a_j", "d_j", "x_{jst}"))
        math.extend(expr("=W_j y_{js},　x_{jst}≥0"))
        p._p.append(math)
    else:
        lines = [s.strip().rstrip("\\") for s in block.splitlines() if not s.startswith("\\")]
        for i, line in enumerate(lines):
            if i:
                p.add_run().add_break()
            math = node("m:oMath")
            math.extend(expr(line.replace(", &", ",　　 ")))
            p._p.append(math)


def prose(p, line):
    for part in re.split(r"(\\\(.*?\\\)|\*\*.*?\*\*)", line):
        if part.startswith("\\("):
            obj = node("m:oMath")
            obj.extend(expr(part[2:-2]))
            p._p.append(obj)
        elif part.startswith("**"):
            p.add_run(part[2:-2]).bold = True
        elif part:
            p.add_run(part)


def tabulate(doc, lines, n, marker):
    rows = [[c.strip() for c in l.strip("|").split("|")] for l in lines if "---" not in l]
    widths = WIDTHS[n]
    assert len(rows[0]) == len(widths)
    cap = doc.add_paragraph(f"表 {n+1}　" + TITLES[n], "Caption")
    if marker:
        cap.add_run(marker)
    cap.alignment = Align.CENTER
    cap.paragraph_format.keep_with_next = True
    table = doc.add_table(rows=0, cols=len(widths))
    table.autofit = False
    for col, w in zip(table.columns, widths):
        col.width = Inches(6.5 * w / 100)
    borders = node("w:tblBorders")
    for side in ("top", "bottom", "insideH"):
        borders.append(node("w:" + side, val="single", sz=5, color="D9D9D9"))
    table._tbl.tblPr.append(borders)
    pad = node("w:tblCellMar")
    for side in ("top", "left", "bottom", "right"):
        pad.append(node("w:" + side, w=32 if side in ("top", "bottom") else 45, type="dxa"))
    table._tbl.tblPr.append(pad)
    for i, items in enumerate(rows):
        row = table.add_row()
        props = row._tr.get_or_add_trPr()
        props.append(node("w:cantSplit"))
        if i == 0:
            props.append(node("w:tblHeader"))
        for j, (c, item, w) in enumerate(zip(row.cells, items, widths)):
            c.width = Inches(6.5 * w / 100)
            c.vertical_alignment = Vertical.CENTER
            p = c.paragraphs[0]
            p.alignment = Align.LEFT if not j or not n else Align.RIGHT
            p.paragraph_format.space_after = Pt(0)
            p.paragraph_format.line_spacing = 1.02
            p.paragraph_format.keep_with_next = i == 0
            if i == 0:
                c._tc.get_or_add_tcPr().append(node("w:shd", fill="E7EDF2"))
                item = item.replace(" MWh", "\nMWh").replace(" t", "\nt").replace(" 元", "\n元")
                if n != 7:
                    item = item.replace(" h", "\nh").replace(" CVaR95", "\nCVaR95")
            if j == 0 and n in (1, 2, 8):
                item = item.replace("NoPrice", "无碳价").replace("NoAC", "无反馈").replace("Risk", "备用")
            run = p.add_run(item)
            run.bold = i == 0
            run.font.size = Pt(9 if len(items) >= 8 else 10)
    return n + 1


def prepare():
    doc = Document()
    section = doc.sections[0]
    section.page_width = Inches(8.5)
    section.page_height = Inches(11)
    section.left_margin = section.right_margin = section.top_margin = section.bottom_margin = Inches(
        1
    )
    for name, size in [
        ("Normal", 11),
        ("Title", 17),
        ("Heading 1", 15),
        ("Heading 2", 13),
        ("Caption", 10),
        ("Footer", 10),
    ]:
        style = doc.styles[name]
        style.font.name = "Times New Roman"
        style.font.size = Pt(size)
        style.font.color.rgb = RGBColor.from_string("000000")
        style.font.italic = False
        style.font.bold = name in ("Title", "Heading 1", "Heading 2")
        fs = style.element.rPr.rFonts
        for attr in list(fs.attrib):
            if "theme" in attr.lower():
                del fs.attrib[attr]
        fs.set(qn("w:eastAsia"), "黑体" if style.font.bold else "宋体")
        pf = style.paragraph_format
        pf.line_spacing = 1.0
        pf.space_before = Pt(8 if name.startswith("Heading") else 0)
        pf.space_after = Pt(4)
        pf.widow_control = True
        for border in style.element.xpath("./w:pPr/w:pBdr"):
            border.getparent().remove(border)
    p = section.footer.paragraphs[0]
    p.alignment = Align.CENTER
    p._p.append(node("w:fldSimple", instr="PAGE"))
    return doc


def make(folder, helpers):
    doc = prepare()
    lines = (folder / "manuscript_zh.md").read_text(encoding="utf-8").splitlines()
    marks = []
    pending = None
    i = tables = 0
    while i < len(lines):
        line = lines[i].strip()
        i += 1
        if not line or line.startswith("[实验数据"):
            continue
        if line.startswith("#"):
            level = len(line) - len(line.lstrip("#"))
            title = line[level:].strip()
            if level == 1:
                p = doc.add_paragraph(title, "Title")
                p.alignment = Align.CENTER
                doc.core_properties.title = title
                continue
            p = doc.add_heading(title, level - 1)
            if title.startswith(("2.2 ", "3 仿真", "4.3 ", "4.4 ", "4.6 ", "5 机组")):
                p.paragraph_format.page_break_before = True
                p.paragraph_format.space_before = Pt(0)
            for label, text in NOTES.items():
                if title.startswith(label):
                    pending = f"[[SRC{len(marks)+1}]]"
                    marks.append((pending, text))
                    break
        elif line.startswith("|"):
            start = i - 1
            while i < len(lines) and lines[i].startswith("|"):
                i += 1
            tables = tabulate(doc, lines[start:i], tables, pending)
            pending = None
        elif line.startswith("!["):
            caption, image = re.match(r"!\[(.*?)\]\((.*?)\)", line).groups()
            p = doc.add_paragraph()
            p.alignment = Align.CENTER
            p.paragraph_format.keep_with_next = True
            p.paragraph_format.space_after = Pt(3)
            shape = p.add_run().add_picture(
                str(folder / image),
                width=Inches(5.95 if "fig3" in image or "fig4" in image else 6.1),
            )
            shape._inline.docPr.set("descr", caption)
            p = doc.add_paragraph(caption, "Caption")
            if pending:
                p.add_run(pending)
                pending = None
            p.alignment = Align.CENTER
        elif line == "\\[":
            end = lines.index("\\]", i)
            equation(doc, "\n".join(lines[i:end]))
            i = end + 1
        else:
            p = doc.add_paragraph()
            if "\\(" not in line:
                p.paragraph_format.line_spacing = Pt(14.0)
            if pending:
                head, sep, rest = line.partition("。")
                prose(p, head + sep)
                p.add_run(pending)
                prose(p, rest)
                pending = None
            else:
                prose(p, line)
    assert tables == 10 and len(marks) == len(NOTES)
    output = folder / "manuscript_zh.docx"
    with tempfile.TemporaryDirectory(dir=folder) as tmp:
        current = Path(tmp) / "base.docx"
        doc.save(current)
        for j, (marker, note) in enumerate(marks):
            dst = Path(tmp) / f"step{j}.docx"
            subprocess.run(
                [
                    sys.executable,
                    str(helpers / "insert_note.py"),
                    str(current),
                    "--kind",
                    "footnote",
                    "--marker",
                    marker,
                    "--text",
                    note,
                    "--out",
                    str(dst),
                ],
                check=True,
                stdout=subprocess.DEVNULL,
            )
            current = dst
        with ZipFile(current) as z:
            xml = z.read("word/document.xml")
            assert b"[[SRC" not in xml and xml.count(b"<w:footnoteReference ") == len(NOTES)
            assert xml.count(b"<m:oMath>") >= 12 and xml.count(b"<w:drawing>") == 4
        os.replace(current, output)
    files = json.loads((folder / "manifest.json").read_text(encoding="utf-8"))
    files[output.name] = hashlib.sha256(output.read_bytes()).hexdigest()
    (folder / "manifest.json").write_text(
        json.dumps(files, indent=2, ensure_ascii=False), encoding="utf-8"
    )
    print(output)


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("--helpers", required=True, type=Path)
    p.add_argument("--folder", type=Path, default=PAPER)
    args = p.parse_args()
    make(args.folder, args.helpers)
