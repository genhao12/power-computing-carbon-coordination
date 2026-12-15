# -*- coding: utf-8 -*-
"""Swap the five embedded figures of the section-4 draft for the redrawn set.

The draft embeds the *old* English renders (word/media/image1..5.png, all set to
a fixed 8.82 cm height).  This script replaces the image bytes in place, then
re-derives each drawing extent from the new aspect ratio so nothing is squashed,
clamping the width to the section text width (the old 25 cm wide Fig. 4 spilled
past the 15.9 cm A4 text column).

Usage:
    python tools/replace_docx_figures.py [--docx PATH] [--dry-run]
"""
from __future__ import annotations

import argparse
import shutil
import sys
from pathlib import Path

from docx import Document
from docx.shared import Cm, Emu
from PIL import Image

ROOT = Path(__file__).resolve().parents[1]
FIG_DIR = ROOT / "results" / "paper_final" / "figures_en"

DEFAULT_DOCX = Path(
    r"E:\Downloads\交流安全闭环的电-算-碳协同优化调度 - 第4节算例分析初稿（中文版）.docx")

FIGS = [
    "fig1_ieee14_regular.png",
    "fig2_ieee14_congested.png",
    "fig3_sensitivity.png",
    "fig4_risk_50d.png",
    "fig5_ieee39.png",
]


def replace(docx_path: Path, dry_run: bool = False,
            out: Path | None = None) -> int:
    missing = [f for f in FIGS if not (FIG_DIR / f).exists()]
    if missing:
        print("missing figures: %s" % ", ".join(missing))
        return 1

    backup = docx_path.with_name(docx_path.stem + "（替换前备份）.docx")
    if not dry_run and not backup.exists():
        shutil.copy2(docx_path, backup)
        print("[backup] %s" % backup.name)

    doc = Document(str(docx_path))
    section = doc.sections[0]
    text_w = Emu(section.page_width - section.left_margin
                 - section.right_margin).cm
    shapes = doc.inline_shapes
    if len(shapes) != len(FIGS):
        print("expected %d inline shapes, found %d" % (len(FIGS), len(shapes)))
        return 1

    for index, (shape, name) in enumerate(zip(shapes, FIGS), start=1):
        path = FIG_DIR / name
        old_w, old_h = shape.width.cm, shape.height.cm
        rid = shape._inline.graphic.graphicData.pic.blipFill.blip.embed
        part = doc.part.related_parts[rid]
        px_w, px_h = Image.open(path).size
        width_cm = min(old_w, text_w)
        height_cm = width_cm * px_h / px_w
        if not dry_run:
            part._blob = path.read_bytes()
            shape.width = Cm(width_cm)
            shape.height = Cm(height_cm)
        print("[%d] %-22s %s -> %.2f x %.2f cm (was %.2f x %.2f cm)"
              % (index, part.partname.split("/")[-1], name,
                 width_cm, height_cm, old_w, old_h))

    if not dry_run:
        target = out or docx_path
        doc.save(str(target))
        print("[save] %s" % target)
    return 0


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--docx", type=Path, default=DEFAULT_DOCX)
    parser.add_argument("--out", type=Path, default=None,
                        help="write here instead of overwriting the input")
    parser.add_argument("--dry-run", action="store_true")
    args = parser.parse_args(argv)
    if not args.docx.exists():
        print("docx not found: %s" % args.docx)
        return 1
    return replace(args.docx, dry_run=args.dry_run, out=args.out)


if __name__ == "__main__":
    sys.exit(main())
