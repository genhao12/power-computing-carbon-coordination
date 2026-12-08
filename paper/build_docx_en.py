# -*- coding: utf-8 -*-
"""Build a submission-style DOCX from manuscript_zh.md."""
from __future__ import annotations

import re
from pathlib import Path

from docx import Document
from docx.enum.table import WD_TABLE_ALIGNMENT
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.shared import Cm, Pt, RGBColor

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt

ROOT = Path(__file__).resolve().parents[1]
PAPER = ROOT / "paper"
MD = PAPER / "manuscript_en.md"
OUT = PAPER / "manuscript_en.docx"

doc = Document()
for s in doc.sections:
    s.top_margin = Cm(2.2)
    s.bottom_margin = Cm(2.0)
    s.left_margin = Cm(2.2)
    s.right_margin = Cm(2.0)

normal = doc.styles["Normal"]
normal.font.name = "Times New Roman"
normal.font.size = Pt(10.5)
normal.element.rPr.rFonts.set(qn("w:eastAsia"), "Times New Roman")
normal.paragraph_format.space_after = Pt(4)
normal.paragraph_format.line_spacing = 1.25

for name, size, color in (("Heading 1", 13, "1F3864"), ("Heading 2", 11.5, "2E75B6"),
                          ("Heading 3", 10.5, "2E75B6")):
    st = doc.styles[name]
    st.font.name = "Times New Roman"
    st.font.size = Pt(size)
    st.font.bold = True
    st.font.color.rgb = RGBColor.from_string(color)
    st.element.rPr.rFonts.set(qn("w:eastAsia"), "Times New Roman")


def set_cell_shading(cell, fill):
    tcPr = cell._tc.get_or_add_tcPr()
    shd = OxmlElement("w:shd")
    shd.set(qn("w:fill"), fill)
    tcPr.append(shd)


def add_page_number(paragraph):
    run = paragraph.add_run()
    fldChar = OxmlElement("w:fldChar")
    fldChar.set(qn("w:fldCharType"), "begin")
    instrText = OxmlElement("w:instrText")
    instrText.set(qn("xml:space"), "preserve")
    instrText.text = "PAGE"
    fldChar2 = OxmlElement("w:fldChar")
    fldChar2.set(qn("w:fldCharType"), "end")
    run._r.append(fldChar)
    run._r.append(instrText)
    run._r.append(fldChar2)


def _inline_math(s):
    repl = {"\\beta": "β", "\\gamma": "γ", "\\le": "≤", "\\ge": "≥",
            "\\approx": "≈", "\\times": "×", "\\cdot": "·",
            "\\sum": "Σ", "\\qquad": "  ", "\\quad": "  "}
    for k, v in repl.items():
        s = s.replace(k, v)
    s = s.replace("_{", "_").replace("^{", "^").replace("}", "")
    return s


def _render_equation(eq, idx):
    out_dir = PAPER / "equations"
    out_dir.mkdir(exist_ok=True)
    path = out_dir / ("eq%02d.png" % idx)
    eq = eq.replace("\\left", "").replace("\\right", "")
    eq = eq.replace("\\le", "\\leq").replace("\\ge", "\\geq").replace("\\qquad", "\\quad")
    eq = eq.replace("\\mathbb{E}", "E").replace("\\mathbb", "")
    fig = plt.figure(figsize=(7.0, 1.0))
    try:
        fig.text(0.5, 0.5, "$" + eq + "$", ha="center", va="center", fontsize=12)
        fig.savefig(path, dpi=300, bbox_inches="tight", transparent=False,
                    facecolor="white")
    except Exception:
        fig.text(0.01, 0.5, eq, ha="left", va="center", fontsize=10)
        fig.savefig(path, dpi=300, bbox_inches="tight", transparent=False,
                    facecolor="white")
    plt.close(fig)
    return path


def clean(text):
    text = re.sub(r"\[\[(\d+)\]\]\(#ref\d+\)", r"[\1]", text)
    text = re.sub(r"\[(\d+)\]\(#ref\d+\)", r"[\1]", text)
    text = re.sub(r"\[([^\]]+)\]\([^)]+\)", r"\1", text)
    text = re.sub(r"\$([^$]+)\$", lambda m: _inline_math(m.group(1)), text)
    text = text.replace("**", "").replace("`", "")
    text = text.replace("<sup>", "").replace("</sup>", "")
    text = text.replace("<sub>", "").replace("</sub>", "")
    return text.strip()


def add_paragraph(text, style=None, align=None, size=None, italic=False):
    p = doc.add_paragraph(style=style)
    r = p.add_run(clean(text))
    r.italic = italic
    if size:
        r.font.size = Pt(size)
    if align is not None:
        p.alignment = align
    return p


def parse_table(lines):
    cells = []
    for line in lines:
        line = line.strip().strip("|")
        if not line:
            continue
        if set(line.replace("|", "").strip()) <= set("-: "):
            continue
        cells.append([clean(c) for c in line.split("|")])
    return cells


def add_table(rows):
    if not rows:
        return
    cols = max(len(r) for r in rows)
    t = doc.add_table(rows=0, cols=cols)
    t.style = "Table Grid"
    t.alignment = WD_TABLE_ALIGNMENT.CENTER
    t.autofit = True
    for i, row in enumerate(rows):
        cells = t.add_row().cells
        for j in range(cols):
            val = row[j] if j < len(row) else ""
            cells[j].text = ""
            p = cells[j].paragraphs[0]
            r = p.add_run(val)
            r.font.size = Pt(7.5)
            if i == 0:
                r.bold = True
                set_cell_shading(cells[j], "D9E2F3")
    if t.rows:
        trPr = t.rows[0]._tr.get_or_add_trPr()
        tblHeader = OxmlElement("w:tblHeader")
        tblHeader.set(qn("w:val"), "true")
        trPr.append(tblHeader)
    doc.add_paragraph().paragraph_format.space_after = Pt(0)


def add_image(path, width_cm=15.5):
    p = doc.add_paragraph()
    p.alignment = WD_ALIGN_PARAGRAPH.CENTER
    run = p.add_run()
    run.add_picture(str(path), width=Cm(width_cm))


lines = MD.read_text(encoding="utf-8").splitlines()
i = 0
in_code = False
code = []
first_h1 = True
while i < len(lines):
    line = lines[i].rstrip()
    if line.startswith("```"):
        if in_code:
            p = doc.add_paragraph()
            r = p.add_run("\n".join(code))
            r.font.name = "Consolas"
            r.font.size = Pt(8)
            p.paragraph_format.left_indent = Cm(0.5)
            code = []
            in_code = False
        else:
            in_code = True
        i += 1
        continue
    if in_code:
        code.append(line)
        i += 1
        continue
    if not line.strip():
        i += 1
        continue
    if line.strip() == "---":
        i += 1
        continue
    if line.strip() == "<!-- pagebreak -->":
        doc.add_page_break()
        i += 1
        continue
    if line.startswith("|"):
        block = []
        while i < len(lines) and lines[i].lstrip().startswith("|"):
            block.append(lines[i])
            i += 1
        add_table(parse_table(block))
        continue
    if line.strip() == "$$":
        eq_lines = []
        i += 1
        while i < len(lines) and lines[i].strip() != "$$":
            eq_lines.append(lines[i].strip())
            i += 1
        i += 1
        eq = " ".join(eq_lines)
        eq_path = _render_equation(eq, len(list((PAPER / "equations").glob("eq*.png"))) + 1)
        add_image(eq_path, width_cm=14.5)
        continue
    img = re.match(r"!\[[^\]]*\]\(([^)]+)\)", line)
    if img:
        path = PAPER / img.group(1)
        if path.exists():
            add_image(path)
        i += 1
        continue
    if line.startswith("# "):
        p = doc.add_paragraph()
        p.alignment = WD_ALIGN_PARAGRAPH.CENTER
        r = p.add_run(clean(line[2:]))
        r.bold = True
        r.font.size = Pt(18)
        r.font.color.rgb = RGBColor.from_string("1F3864")
        p.paragraph_format.space_before = Pt(6)
        p.paragraph_format.space_after = Pt(10)
        first_h1 = False
    elif line.startswith("## "):
        doc.add_heading(clean(line[3:]), level=1)
    elif line.startswith("### "):
        doc.add_heading(clean(line[4:]), level=2)
    elif re.match(r"^\*\*图 \d", line):
        p = add_paragraph(line, align=WD_ALIGN_PARAGRAPH.CENTER, size=9)
        p.paragraph_format.space_after = Pt(8)
    else:
        add_paragraph(line)
    i += 1

footer = doc.sections[0].footer.paragraphs[0]
footer.alignment = WD_ALIGN_PARAGRAPH.CENTER
add_page_number(footer)

doc.save(OUT)
print("saved", OUT, "paragraphs", len(doc.paragraphs), "tables", len(doc.tables))
