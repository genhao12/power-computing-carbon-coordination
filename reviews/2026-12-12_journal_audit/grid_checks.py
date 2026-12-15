"""Replay the six-site study and record 96 original first candidate schedules by in-process observation."""
import os,sys,csv,logging
from pathlib import Path
from concurrent.futures import ProcessPoolExecutor
for name in ['OPENBLAS_NUM_THREADS','OMP_NUM_THREADS','MKL_NUM_THREADS','NUMEXPR_NUM_THREADS']:
    os.environ[name]='1'
H=Path(__file__).resolve().parent
ROOT=H.parents[1]
os.chdir(ROOT)
sys.path.insert(0,str(ROOT))
import numpy as np
from v70_lcc_v4 import controlled as co, runner as ru, extension39
from v70_lcc_v4.ac_feedback import ac_audit,required_reductions
from v70_lcc_v4.audit_controlled import read_csv
def ieee39():
    checks=[]
    for case in ['base','stress']:
        cfg,sc,_=extension39.inputs(case)
        n=sc.net
        for arm in [*co.BASIC,'NoAC']:
            path=co.OUT/'extension39'/case/arm
            slots,disp=[read_csv(path/f) for f in ('slots.csv','dispatch.csv')]
            for t,(s,d) in enumerate(zip(slots,disp)):
                p=np.array([float(s[f'pg_{i+1}_mw']) for i in range(n.ngen)])
                z=np.array([float(s[f'ren_{i+1}_mw']) for i in range(len(sc.renewables))])
                l=np.array([float(d[f'site_{i+1}_net_mw']) for i in range(sc.n_sites)])
                for cap in (None,1.02,1.01,1.,.99,.98,1.04,1.05):
                    v=None if cap is None else (np.minimum(n.vset,cap) if cap<=1.03 else np.maximum(n.vset,cap))
                    a=ac_audit(cfg,sc,t,p,z,l,vset=v,violation_tol=1e-6)
                    err=max(max(abs(p-a['pg'])),max(abs(a[k]-float(s['ac_'+k+'_after'])) for k in ['min_vm','max_vm','max_loading']))
                    if a['converged'] and err<1e-6:break
                assert a['converged'] and err<1e-6 and not a['has_violation']
                q=a['qg']
                checks.append(dict(case=case,arm=arm,slot=t,cap=cap,error=err,
                    p_excess=max(0.,max(p-n.pmax),max(n.pmin-p)),q_excess=max(0.,max(q-n.gen[:,3]),max(n.gen[:,4]-q))))
    assert len(checks)==288
    ru.write_csv(H/'replay39.csv',checks)
    for c in ['base','stress']:
        print(c,[sum(x[k]>1e-5 for x in checks if x['case']==c) for k in ['p_excess','q_excess']],flush=True)
def trace(pair):
    day,arm=pair
    logging.disable(logging.WARNING)
    cfg,sc=co.make_case('weather',co.Case(day,date=day))
    first={}
    original=ru.solve_horizon
    def observe(cfg,sc,inp,*args,**kwargs):
        r=original(cfg,sc,inp,*args,**kwargs)
        if inp.mode=='id' and r.feasible and inp.horizon[0] not in first:
            j=inp.horizon[0]
            first[j]=[x[:,0].copy() for x in (r.pg,r.ren,r.site_net_mw)]
        return r
    ru.solve_horizon=observe
    try:
        result=co.treatment(cfg,sc,co.fixed_reference(sc),arm)
    finally:
        ru.solve_horizon=original
    slots=read_csv(co.OUT/'weather'/day/arm/'slots.csv')
    assert len(first)==24
    err=max(abs(float(s['curtail_mwh'])-float(z['curtail_mwh'])) for s,z in zip(slots,ru._slot_rows(result)))
    print(day,arm,'max archived spill error',err,flush=True)
    assert err<1e-6
    rows=[]
    for t,(p,z,l) in sorted(first.items()):
        a=ac_audit(cfg,sc,t,p,z,l)
        red=required_reductions(cfg,sc,t,p,z,l,load_weight=1.,ren_weight=50.)
        rows.append(dict(day=day,arm=arm,slot=t,candidate_g5=p[4],candidate_w2=z[1],sum_g5_w2=p[4]+z[1],
            v_bad=len(a['buses_bad']),branches_bad=' '.join(str(i+1) for i in a['branches_bad']),
            loading=a['max_loading'],qg5=a['qg'][4],suggested_renewable_cut=sum(red['ren_reduction']),
            **dict(zip(['W1','W2','PV1','PV2'],red['ren_reduction'])),archived_spill=slots[t]['curtail_mwh'],max_day_reproduction_error=err))
    return rows
if __name__=='__main__':
    ieee39()
    with ProcessPoolExecutor(max_workers=4) as pool:
        batches=pool.map(trace,[(d,a) for d in ['2023-05-22','2023-07-19'] for a in ['S0','S4']])
        rows=[r for batch in batches for r in batch]
    assert len(rows)==96
    ru.write_csv(H/'first_candidates.csv',rows)

