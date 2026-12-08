"""Digitize the supplementary figures (Appendix A/B/C) of

    Liu et al., "Harnessing dynamic carbon intensity for energy-data
    co-optimization in internet data centers", Renewable Energy 256 (2026) 124626.

The supplementary material (mmc1.docx / mmc1.pdf) ships only *plots* of the
input data.  To reproduce the paper we need the numbers behind those plots, so
the EMF figures embedded in the docx are converted to vector PDF with
LibreOffice and the series are recovered analytically from the PDF drawing
operators (not by raster colour picking).  Each plotted series is a stroked
poly-line whose vertices sit exactly on the sample points, and pixel->data
conversion uses the tick *marks* (exact positions) paired with the tick
*labels* (read to obtain the values), so the residual error is the poly-line
geometry (~1e-3 of the axis span) rather than anti-aliasing noise.

Validation: Fig. A1 comes back as the exact step values 0.2/0.4/0.6/0.7/0.8/0.9/1.0
that the authors obviously used, which confirms the calibration of the mapping.

Pipeline
--------
data/raw/supp_emf/*.emf          byte-exact copy out of mmc1.docx
    -> data/raw/supp_pdf/*.pdf   soffice --convert-to pdf
    -> data/processed/digitized/*.csv

Run:  python scripts/digitize_supplementary.py
"""

from __future__ import annotations

import json
import re
import subprocess
import sys
from dataclasses import dataclass, field
from pathlib import Path

import fitz  # PyMuPDF
import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
RAW_EMF = ROOT / "data" / "raw" / "supp_emf"
RAW_PDF = ROOT / "data" / "raw" / "supp_pdf"
OUT = ROOT / "data" / "processed" / "digitized"
SOFFICE = Path(r"C:\Program Files\LibreOffice\program\soffice.exe")

# EMF order inside mmc1.docx == figure order of the supplementary document.
FIG_NAMES = {
    "image1": "A1", "image2": "A2", "image3": "A3", "image4": "B1",
    "image5": "C1", "image6": "C2", "image7": "C3", "image8": "C4",
    "image9": "C5", "image10": "C6", "image11": "C7",
}

TOL = 1.5          # pt
HOURS = np.arange(1, 25)


# ---------------------------------------------------------------------------
# primitives
# ---------------------------------------------------------------------------
def rgb_key(c) -> tuple | None:
    if c is None:
        return None
    return tuple(round(float(v), 3) for v in c)


def _num(txt: str):
    t = txt.strip().replace("\u2212", "-").replace("\u2013", "-").replace("\u2014", "-")
    if t in {"-", ""}:
        return None
    try:
        return float(t)
    except ValueError:
        return None


@dataclass
class Frame:
    x0: float
    y0: float
    x1: float
    y1: float
    xticks: dict = field(default_factory=dict)
    yticks: dict = field(default_factory=dict)
    y2ticks: dict = field(default_factory=dict)

    @staticmethod
    def _fit(ticks: dict):
        if len(ticks) < 2:
            return None
        pts = np.array(sorted(ticks.items(), key=lambda kv: kv[0]))
        return np.polyfit(pts[:, 0], pts[:, 1], 1)

    def xmap(self):
        return self._fit(self.xticks)

    def ymap(self):
        return self._fit(self.yticks)

    def y2map(self):
        return self._fit(self.y2ticks)

    def contains(self, x, y, pad=1.0):
        return (self.x0 - pad <= x <= self.x1 + pad
                and self.y0 - pad <= y <= self.y1 + pad)


def black_segments(page: fitz.Page):
    hs, vs = [], []
    for d in page.get_drawings():
        if rgb_key(d.get("color")) != (0.0, 0.0, 0.0):
            continue
        for it in d["items"]:
            if it[0] != "l":
                continue
            p, q = it[1], it[2]
            if abs(p.y - q.y) < 0.3 and abs(p.x - q.x) > 40:
                hs.append((min(p.x, q.x), max(p.x, q.x), (p.y + q.y) / 2))
            elif abs(p.x - q.x) < 0.3 and abs(p.y - q.y) > 30:
                vs.append((min(p.y, q.y), max(p.y, q.y), (p.x + q.x) / 2))
    return hs, vs


def find_frames(page: fitz.Page) -> list[Frame]:
    """Axis frames are matplotlib spines: four separate black line segments.

    A corner exists where a long horizontal and a long vertical segment meet;
    every frame is the rectangle spanned by four such corners.  Candidate
    rectangles that nest another candidate are spurious (a combination of
    spines belonging to two different sub-plots) and are dropped.
    """
    hs, vs = black_segments(page)
    corners = set()
    for hx0, hx1, hy in hs:
        for vy0, vy1, vx in vs:
            if not (vy0 - TOL <= hy <= vy1 + TOL):
                continue
            for cx in (hx0, hx1):
                if abs(cx - vx) <= TOL:
                    corners.add((round(cx, 1), round(hy, 1)))
    corners = sorted(corners)
    corner_set = set(corners)
    raw: list[Frame] = []
    for i, (ax0, ay0) in enumerate(corners):
        for (ax1, ay1) in corners[i + 1:]:
            if ax1 - ax0 < 40 or ay1 - ay0 < 30:
                continue
            if {(ax0, ay0), (ax1, ay0), (ax0, ay1), (ax1, ay1)}.issubset(corner_set):
                raw.append(Frame(ax0, ay0, ax1, ay1))
    uniq: list[Frame] = []
    for f in raw:
        if not any(abs(f.x0 - g.x0) < 2 and abs(f.y0 - g.y0) < 2
                   and abs(f.x1 - g.x1) < 2 and abs(f.y1 - g.y1) < 2 for g in uniq):
            uniq.append(f)
    keep = []
    for f in uniq:
        nests_other = any(
            g is not f and f.x0 <= g.x0 + 1 and f.y0 <= g.y0 + 1
            and f.x1 >= g.x1 - 1 and f.y1 >= g.y1 - 1
            and (g.x1 - g.x0) < (f.x1 - f.x0) - 5 for g in uniq)
        if not nests_other:
            keep.append(f)
    return sorted(keep, key=lambda f: (round(f.y0), round(f.x0)))


def _short_ticks(page: fitz.Page):
    bottom, left = [], []
    for d in page.get_drawings():
        if rgb_key(d.get("color")) != (0.0, 0.0, 0.0):
            continue
        for it in d["items"]:
            if it[0] != "l":
                continue
            p, q = it[1], it[2]
            dx, dy = abs(p.x - q.x), abs(p.y - q.y)
            if dx < 0.3 and 0.3 < dy < 5:
                bottom.append(((p.x + q.x) / 2, dy, min(p.y, q.y), max(p.y, q.y)))
            elif dy < 0.3 and 0.3 < dx < 5:
                left.append(((p.y + q.y) / 2, dx, min(p.x, q.x), max(p.x, q.x)))
    return bottom, left


def assign_ticks(page: fitz.Page, frames: list[Frame]) -> None:
    """Map pixel -> value using the tick *marks* paired with the tick labels.

    Using the label bounding-box centre instead of the tick mark leaves a
    systematic ~0.35 % offset, because a text box centre is not the baseline.
    """
    numeric = []
    for w in page.get_text("words"):
        v = _num(w[4])
        if v is not None:
            numeric.append(dict(cx=(w[0] + w[2]) / 2, cy=(w[1] + w[3]) / 2, text=w[4]))
    bottom, left = _short_ticks(page)

    for f in frames:
        # ---- x axis: ticks hanging below the bottom spine
        cands = [(x, ln) for x, ln, a, b in bottom
                 if abs(b - f.y1) < 1.2 and f.x0 - 2 <= x <= f.x1 + 2]
        if cands:
            longest = max(l for _, l in cands)
            major = sorted(x for x, l in cands if l >= longest - 0.15)
            labels = sorted((w for w in numeric
                             if f.x0 - 8 <= w["cx"] <= f.x1 + 8
                             and 0 < w["cy"] - f.y1 < 26), key=lambda w: w["cx"])
            if len(labels) == len(major):
                for x, w in zip(major, labels):
                    f.xticks[round(x, 2)] = _num(w["text"])

        # ---- y / y2 axes: ticks sticking out of the left / right spine
        for side, attr in (("left", "yticks"), ("right", "y2ticks")):
            if side == "left":
                c = [(y, ln) for y, ln, a, b in left
                     if abs(a - f.x0) < 1.2 and f.y0 - 2 <= y <= f.y1 + 2]
                lab = [w for w in numeric if f.x0 - 44 < w["cx"] < f.x0 - 1
                       and f.y0 - 4 <= w["cy"] <= f.y1 + 4]
            else:
                c = [(y, ln) for y, ln, a, b in left
                     if abs(b - f.x1) < 1.2 and f.y0 - 2 <= y <= f.y1 + 2]
                lab = [w for w in numeric if f.x1 + 1 < w["cx"] < f.x1 + 44
                       and f.y0 - 4 <= w["cy"] <= f.y1 + 4]
            if not c:
                continue
            longest = max(l for _, l in c)
            major = sorted((y for y, l in c if l >= longest - 0.15), reverse=True)
            labels = sorted(lab, key=lambda w: -w["cy"])
            if len(labels) == len(major):
                for y, w in zip(major, labels):
                    getattr(f, attr)[round(y, 2)] = _num(w["text"])


def frame_of(frames: list[Frame], x, y) -> int | None:
    for i, f in enumerate(frames):
        if f.contains(x, y):
            return i
    return None


@dataclass
class Serie:
    color: tuple
    frame: int
    px: np.ndarray           # raw pixel x
    py: np.ndarray           # raw pixel y
    label: str = ""

    def values(self, ax: Frame, axis: str = "left") -> tuple[np.ndarray, np.ndarray]:
        fx = ax.xmap()
        fy = ax.ymap() if axis == "left" else ax.y2map()
        return np.polyval(fx, self.px), np.polyval(fy, self.py)


def extract_polylines(page: fitz.Page, frames: list[Frame],
                      min_vertices: int = 8) -> list[Serie]:
    """Data series are stroked polylines; legend samples are 2-point paths."""
    buckets: dict[tuple, dict[int, list]] = {}
    for d in page.get_drawings():
        col = rgb_key(d.get("color"))
        if col is None or col == (0.0, 0.0, 0.0) or d.get("type") not in ("s", "fs"):
            continue
        pts = []
        for it in d["items"]:
            if it[0] == "l":
                pts.extend([(it[1].x, it[1].y), (it[2].x, it[2].y)])
            elif it[0] == "re":
                r = it[1]
                pts.extend([(r.x0, r.y0), (r.x1, r.y1)])
        if len(pts) < min_vertices:
            continue
        fi = frame_of(frames, pts[0][0], pts[0][1])
        if fi is None:
            continue
        buckets.setdefault(col, {}).setdefault(fi, []).extend(pts)

    out = []
    for col, per in buckets.items():
        for fi, pts in per.items():
            pts = sorted(set((round(p[0], 3), round(p[1], 3)) for p in pts))
            arr = np.array(pts, dtype=float)
            out.append(Serie(color=col, frame=fi, px=arr[:, 0], py=arr[:, 1]))
    return sorted(out, key=lambda s: (s.frame, s.color))


def legend_map(page: fitz.Page) -> dict[tuple, str]:
    """Recover colour -> legend label by pairing each short legend line sample
    with the text word(s) immediately to its right."""
    words = list(page.get_text("words"))
    out: dict[tuple, str] = {}
    for d in page.get_drawings():
        col = rgb_key(d.get("color"))
        if col is None or col == (0.0, 0.0, 0.0) or d.get("type") not in ("s", "fs"):
            continue
        segs = [it for it in d["items"] if it[0] == "l"]
        if not segs or len(segs) > 2:
            continue
        r = d["rect"]
        if r.width > 30 or r.height > 6:
            continue
        cy = (r.y0 + r.y1) / 2
        tail = [w for w in words
                if 0 < (w[0] - r.x1) < 40 and abs((w[1] + w[3]) / 2 - cy) < 4]
        tail.sort(key=lambda w: w[0])
        if not tail:
            continue
        label = tail[0][4].strip()
        if len(tail) > 1 and re.fullmatch(r"\d+", tail[1][4] or ""):
            label = f"{label} {tail[1][4]}"        # "IDC 1" is exported as two words
        out.setdefault(col, label)
    return out


def grab(pdf_name: str):
    page = fitz.open(RAW_PDF / f"{pdf_name}.pdf")[0]
    frames = find_frames(page)
    assign_ticks(page, frames)
    series = extract_polylines(page, frames)
    return page, frames, series


def hourly(serie: Serie, ax: Frame, axis: str = "left") -> pd.Series:
    x, y = serie.values(ax, axis)
    df = pd.DataFrame({"x": np.round(x).astype(int), "y": y})
    df = df[(df.x >= 1) & (df.x <= 24)].groupby("x", as_index=False)["y"].mean()
    return df.set_index("x")["y"].reindex(HOURS).interpolate(limit_direction="both")


# ---------------------------------------------------------------------------
def main() -> int:
    for d in (RAW_PDF, OUT):
        d.mkdir(parents=True, exist_ok=True)
    if not list(RAW_PDF.glob("*.pdf")):
        subprocess.run([str(SOFFICE), "--headless", "--convert-to", "pdf",
                        "--outdir", str(RAW_PDF),
                        *map(str, RAW_EMF.glob("*.emf"))],
                       check=True, capture_output=True)

    meta: dict = {}

    # ---------------- Fig. A1 : per-unit load-type profiles ----------------
    page, frames, series = grab("image1")
    assert len(frames) == 1, frames
    leg = legend_map(page)
    cols = {}
    for s in series:
        label = leg.get(s.color)
        if label is None:
            raise RuntimeError(f"A1 unknown colour {s.color}")
        cols[label] = hourly(s, frames[0])
    df_a1 = pd.DataFrame(cols)[["Resident", "Commerce", "Industry"]].round(4)
    df_a1.index.name = "hour"
    df_a1.to_csv(OUT / "figA1_load_type_profiles.csv")
    meta["A1"] = dict(xticks=frames[0].xticks, yticks=frames[0].yticks)
    print("Fig. A1 — per-unit power usage patterns")
    print(df_a1.T.to_string())

    # ---------------- Fig. A2 : irradiance + wind speed --------------------
    page, frames, series = grab("image2")
    assert len(frames) == 1, frames
    f0 = frames[0]
    leg = legend_map(page)
    cols = {}
    for s in series:
        label = leg.get(s.color, str(s.color))
        axis = "right" if label.startswith("Wind") else "left"
        cols[label] = hourly(s, f0, axis)
    df_a2 = pd.DataFrame(cols).round(5)
    df_a2.index.name = "hour"
    df_a2.to_csv(OUT / "figA2_solar_wind.csv")
    meta["A2"] = dict(xticks=f0.xticks, yticks=f0.yticks, y2ticks=f0.y2ticks,
                      legend={str(k): v for k, v in leg.items()})
    print("\nFig. A2 — solar radiation intensity and wind speed")
    print(df_a2.T.to_string())

    # ---------------- Fig. A3 : interactive / batch data ------------------
    page, frames, series = grab("image3")
    assert len(frames) == 2, frames
    leg = legend_map(page)
    cols = {}
    for kind, fi in (("interactive", 0), ("batch", 1)):
        for s in series:
            if s.frame != fi:
                continue
            cols[f"{kind}_{leg.get(s.color, str(s.color))}"] = hourly(s, frames[fi])
    df_a3 = pd.DataFrame(cols).round(6)      # axis unit is 10^7 requests
    df_a3.index.name = "hour"
    df_a3.to_csv(OUT / "figA3_data_requests.csv")
    meta["A3"] = dict(frames=[(f.x0, f.y0, f.x1, f.y1) for f in frames])
    print("\nFig. A3 — data load requests arriving at the IDCs (x1e7)")
    print(df_a3.T.to_string())

    # ---------------- remaining figures: metadata only (validation) -------
    for stem, tag in FIG_NAMES.items():
        if tag in meta:
            continue
        page, frames, series = grab(stem)
        meta[tag] = dict(
            frames=[[round(v, 2) for v in (f.x0, f.y0, f.x1, f.y1)] for f in frames],
            legend={str(k): v for k, v in legend_map(page).items()},
            text=page.get_text(),
        )
        print(f"[{tag}] frames={len(frames)} series={len(series)}")

    (OUT / "figure_meta.json").write_text(
        json.dumps(meta, indent=1, ensure_ascii=False), encoding="utf-8")
    print(f"\nwrote {OUT}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
