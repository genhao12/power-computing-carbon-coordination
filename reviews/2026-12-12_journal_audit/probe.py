"""Isolated sensitivity for three deliberately selected dates and one reference reproduction.
Execute from the root. Does not update the published run or change source code."""
import os, sys, json, csv, logging, traceback
from pathlib import Path
from concurrent.futures import ProcessPoolExecutor
from dataclasses import replace
for key in ("OPENBLAS_NUM_THREADS","MKL_NUM_THREADS","OMP_NUM_THREADS","NUMEXPR_NUM_THREADS"):
    os.environ[key]="1"
H=Path(__file__).resolve().parent
ROOT=H.parents[1]
sys.path.insert(0,str(ROOT))
os.chdir(ROOT)
from v70_lcc_v4 import controlled as co, run_controlled as rc, verify_generation as vg
from v70_lcc_v4.audit_controlled import audit_executed, read_json, read_csv
from v70_lcc_v4.runner import write_csv
D=H/'probe'
def inputs(group,case):
    cfg,sc=co.make_case(group,case)
    if group=='weather':
        sc.tasks=[replace(t,energy_mwh=t.energy_mwh/1000) for t in sc.tasks]
        sc.metadata['total_batch_mwh']=sum(t.energy_mwh for t in sc.tasks)
    return cfg,sc
def worker(x):
    day,arm=x
    g='main' if day=='regular' else 'weather'
    c=co.Case(day,date=day if g=='weather' else '')
    # Only the in-process module bindings change. Both writers point to the audit directory.
    rc.OUT=vg.OUT=D
    rc.make_case=vg.make_case=inputs
    folder=D/g/day/arm
    r=dict(group=g,case=day,treatment=arm,scale=.001 if g=='weather' else 1.)
    try:
        cfg,sc=inputs(g,c)
        r['input_hash']=co.fingerprint(sc)
        stamp='probe-only-'+str(r['scale'])+'-'+rc.protocol_hash()
        r['status']=rc.run_point(g,c,arm,stamp)
        m=read_json(folder/'result.json')
        if m['status']=='executed':
            for k in ['requested_mwh','batch_executed_mwh','tasks_on_time','tasks_total',
                      'interactive_shed_mwh','da_capacity_total_server_h','curtailment_mwh',
                      'p95_start_wait_h','time_limit_solves','failure_fallback_slots','migration_jobs']:
                r[k]=m[k]
            tasks=read_csv(folder/'tasks.csv')
            r['no_work']=sum(float(t['executed_mwh'])<=1e-9 for t in tasks)
            r['worst_relative_deficit']=max(1-float(t['executed_mwh'])/float(t['energy_mwh']) for t in tasks)
            r['max_abs_gap_mwh']=max(abs(float(t['energy_mwh'])-float(t['executed_mwh'])) for t in tasks)
            ok=audit_executed(sc,co.fixed_reference(sc),arm,folder,m)
            m['eligible']=str(bool(ok))
            checked,corr=vg.point((g,c,[m]))
            if corr: write_csv(folder/'corrections.csv',corr)
            r.update(checked[0])
    except Exception as exc:
        r['failure']=str(exc)
        folder.mkdir(exist_ok=True,parents=True)
        (folder/'error.txt').write_text(traceback.format_exc(),encoding='utf-8')
    return r
if __name__=='__main__':
    with ProcessPoolExecutor(max_workers=4) as pool:
        cases=[(d,a) for d in ['2023-04-10','2023-05-22','2023-07-19','regular'] for a in ['S0','S4']]
        rows=[]
        for r in pool.map(worker,cases):
            print(r,flush=True)
            rows.append(r)
            write_csv(H/'probe.csv',rows,list(dict.fromkeys(k for row in rows for k in row)))

