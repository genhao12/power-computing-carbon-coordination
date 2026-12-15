"""Cross-grid check with the controlled scheduling rules and separate denominators."""
import argparse
import hashlib
import logging
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

from .audit_controlled import audit_executed, read_json, require
from .config import load_config
from .controlled import CONFIG, OUT, BASIC, fingerprint, fixed_reference, treatment
from .run_controlled import evidence, protocol_hash
from .runner import write_json, write_csv
from .scenario import build_scenario

DEST = OUT / "extension39"


def inputs(case):
    cfg = load_config(str(CONFIG / ("ieee39_"+case+".json")))
    cfg["solver"].update(threads=1, mip_gap=1e-3, da_time_limit=30, id_time_limit=8)
    sc = build_scenario(cfg,case,seed=cfg["seed"])
    return cfg, sc, fixed_reference(sc)


def run(job):
    case, mode, stamp, reuse = job
    logging.disable(logging.WARNING)
    cfg, sc, ref = inputs(case)
    path=DEST/case/mode
    path.mkdir(parents=True,exist_ok=True)
    target=path/"result.json"
    if not target.exists():
        require(not reuse, "missing extension run: "+str(path))
        result = treatment(cfg,sc,ref,mode)
        m = dict(case=case,treatment=mode,protocol=stamp,input_hash=fingerprint(sc),
                 non_grid_hash=fingerprint(sc,False),status="day_ahead_failed")
        if result.get("failed"):
            write_json(path/"runtime.json", result["runtime"])
        else:
            m.update(evidence(path,sc,result,ref[0]))
            m["status"]="executed"
        write_json(target,m)
    m=read_json(target)
    require(m["input_hash"]==fingerprint(sc) and m["protocol"]==stamp, "stale IEEE39 cell")
    eligible=m["status"]=="executed" and audit_executed(sc,ref,mode,path,m)
    m["eligible"]=eligible
    return {k:v for k,v in m.items() if not isinstance(v,(list,dict))}


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--workers",type=int,default=3)
    p.add_argument("--reuse",action="store_true")
    args=p.parse_args()
    h=hashlib.sha256(protocol_hash().encode())
    for source in (Path(__file__),Path(__file__).with_name("network39.py"),
                   CONFIG/"ieee39_base.json", CONFIG/"ieee39_stress.json"):
        h.update(source.read_bytes())
    jobs=[(case,mode,h.hexdigest(),args.reuse)
          for case in ("base","stress") for mode in BASIC+("NoAC",)]
    with ProcessPoolExecutor(max_workers=args.workers) as pool:
        rows=[]
        for r in pool.map(run,jobs):
            rows.append(r)
            print(r["case"],r["treatment"],r["status"],r["eligible"],flush=True)
    require(len({r["non_grid_hash"] for r in rows})==1, "unequal inputs")
    require(len({r["input_hash"] for r in rows})==2, "missing rating contrast")
    write_csv(DEST/"summary.csv",rows,list(dict.fromkeys(k for r in rows for k in r)))


if __name__=="__main__":
    main()
