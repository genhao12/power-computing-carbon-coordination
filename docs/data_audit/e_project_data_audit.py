# -*- coding: utf-8 -*-
"""Audit the dataset shipped with the E: integrated project.

Reads the source tree, classifies every file, and for the data-bearing files
reports header, byte size and row count.  Output is a machine-readable CSV plus
a compact JSON summary so that the assessment report can quote exact figures.

Usage:
    python docs/data_audit/e_project_data_audit.py \
        --root "E:\\算电协同\\考虑算力网拓扑与带宽约束的电—算—碳多市场协同出清模型研究" \
        --out docs/data_audit
"""
from __future__ import annotations

import argparse
import csv
import io
import json
import os
import zipfile
from collections import Counter, OrderedDict

# Directories that hold data rather than code/results/figures.
DATA_DIRS = [
    r"01_资源聚合与可调容量边界\算例数据",
    r"01_资源聚合与可调容量边界\V2.2_RealData_Calibration\03_calibrated_parameters",
    r"01_资源聚合与可调容量边界\V2.2_RealData_Calibration\04_model_inputs",
    r"01_资源聚合与可调容量边界\V2.2_RealData_Calibration\06_verification",
    r"02_市场耦合机理\data",
    r"03_电算碳协同出清\算例数据",
    r"07_公开数据接入与验证\03_standardized_data",
    r"07_公开数据接入与验证\04_data_quality",
    r"07_公开数据接入与验证\02_数据清单与样本",
    r"07_公开数据接入与验证\01_数据来源与审计",
]

TEXT_EXT = {".csv", ".json", ".jsonl", ".md", ".txt", ".m", ".py"}
TABULAR_EXT = {".csv"}


def count_lines(path: str) -> int:
    """Count physical lines without loading the file into memory."""
    n = 0
    with open(path, "rb") as fh:
        while True:
            chunk = fh.read(8 << 20)
            if not chunk:
                break
            n += chunk.count(b"\n")
    # A final line without trailing newline still counts as one record.
    with open(path, "rb") as fh:
        fh.seek(0, os.SEEK_END)
        if fh.tell() == 0:
            return 0
        fh.seek(-1, os.SEEK_END)
        if fh.read(1) != b"\n":
            n += 1
    return n


def read_header(path: str, limit: int = 4096) -> list[str]:
    try:
        with open(path, "r", encoding="utf-8", errors="replace") as fh:
            line = fh.readline(limit)
    except OSError:
        return []
    if not line:
        return []
    try:
        return next(csv.reader(io.StringIO(line)))
    except Exception:
        return [line.strip()]


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--root", required=True)
    ap.add_argument("--out", required=True)
    args = ap.parse_args()

    root = os.path.abspath(args.root)
    outdir = os.path.abspath(args.out)
    os.makedirs(outdir, exist_ok=True)

    rows = []
    for rel in DATA_DIRS:
        base = os.path.join(root, rel)
        if not os.path.isdir(base):
            continue
        for dirpath, _dirnames, filenames in os.walk(base):
            for name in filenames:
                full = os.path.join(dirpath, name)
                ext = os.path.splitext(name)[1].lower()
                relpath = os.path.relpath(full, root)
                size = os.path.getsize(full)
                rec = OrderedDict(
                    dataset_dir=rel,
                    path=relpath,
                    ext=ext,
                    bytes=size,
                    rows="",
                    n_cols="",
                    header="",
                )
                if ext in TABULAR_EXT and size < 300 * 1024 * 1024:
                    header = read_header(full)
                    rec["header"] = "|".join(header)
                    rec["n_cols"] = len(header)
                    rec["rows"] = max(0, count_lines(full) - 1)
                elif ext == ".zip":
                    try:
                        with zipfile.ZipFile(full) as zf:
                            names = zf.namelist()
                        rec["header"] = "|".join(names[:3])
                        rec["n_cols"] = len(names)
                    except Exception:
                        rec["header"] = "unreadable"
                rows.append(rec)

    csv_path = os.path.join(outdir, "e_project_data_inventory.csv")
    with open(csv_path, "w", encoding="utf-8-sig", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=list(rows[0].keys()))
        w.writeheader()
        w.writerows(rows)

    # Aggregate by dataset directory.
    summary = {}
    for rec in rows:
        key = rec["dataset_dir"]
        agg = summary.setdefault(
            key, {"files": 0, "bytes": 0, "csv_rows": 0, "zips": 0, "csv_files": 0}
        )
        agg["files"] += 1
        agg["bytes"] += rec["bytes"]
        if rec["ext"] == ".csv":
            agg["csv_files"] += 1
            if rec["rows"] != "":
                agg["csv_rows"] += rec["rows"]
        if rec["ext"] == ".zip":
            agg["zips"] += 1

    total = {
        "files": len(rows),
        "bytes": sum(r["bytes"] for r in rows),
        "by_ext": dict(Counter(r["ext"] for r in rows).most_common()),
    }
    payload = {"root": root, "total": total, "by_dataset_dir": summary}
    with open(os.path.join(outdir, "e_project_data_summary.json"), "w", encoding="utf-8") as fh:
        json.dump(payload, fh, ensure_ascii=False, indent=2)

    print(json.dumps(payload, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
