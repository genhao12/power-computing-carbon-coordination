"""Replay existing dispatch with this repository's AC engine. No optimization or download."""
from pathlib import Path
import os,sys,csv
from concurrent.futures import ProcessPoolExecutor
HERE=Path(__file__).resolve().parent
ROOT=HERE.parents[1]
sys.path.insert(0,str(ROOT))
os.chdir(ROOT)
for var in ('OPENBLAS_NUM_THREADS','MKL_NUM_THREADS','OMP_NUM_THREADS','NUMEXPR_NUM_THREADS'):
    os.environ[var]='1'
import numpy as np
from v70_lcc_v4.controlled import experiment_matrix,make_case,OUT
from v70_lcc_v4.ac_feedback import ac_audit
from v70_lcc_v4.runner import cef_for_slot
from v70_lcc_v4.data_io.era5 import COORDS
T=ROOT/'paper_5dc_controlled'/'tables'

def read(p):
    with open(p,encoding='utf-8-sig',newline='') as f:
        return list(csv.DictReader(f))

def run(job):
    group,case,arms,corr=job
    cfg,sc=make_case(group,case)
    n=sc.net
    assert n.gen_bus[0]==1 and sc.dt==1
    tol=1e-6
    out=[]
    for arm in arms:
        folder=OUT/group/case.name/arm
        slots=read(folder/'slots.csv')
        disp=read(folder/'dispatch.csv')
        assert len(slots)==len(disp)==24
        oldprev=prev=None
        for t,(s,d) in enumerate(zip(slots,disp)):
            assert int(s['slot'])==int(d['slot'])==t
            c=corr.get((arm,t))
            ren=np.array([float(s[f'ren_{i+1}_mw']) for i in range(len(sc.renewables))])
            sites=np.array([float(d[f'site_{i+1}_net_mw']) for i in range(sc.n_sites)])
            assert abs(sum(sites)-float(s['dc_load_mw']))<1e-6
            def gen(row,prefix=''):
                return np.array([float(row[f'{prefix}pg_{i+1}_mw']) for i in range(n.ngen)])
            old=gen(s)
            pg=gen(c,'new_') if c else old
            if c: assert c['recovered']=='True' and abs(gen(c,'old_')-old).max()<tol
            names=('min_vm','max_vm','max_loading')
            target=[float(c[k] if c else s['ac_'+k+'_after']) for k in names]
            caps=([float(c['voltage_cap']) if c['voltage_cap'] else None] if c else
                  [None,1.02,1.01,1.00,.99,.98,1.04,1.05])
            best=None
            for cap in caps:
                vs=None if cap is None else (np.minimum(n.vset,cap) if cap<=1.03 else np.maximum(n.vset,cap))
                a=ac_audit(cfg,sc,t,pg,ren,sites,vset=vs,violation_tol=tol)
                err=max(abs(a['pg']-pg).max(),max(abs(a[k]-v) for k,v in zip(names,target)))
                if best is None or err<best[0]: best=(err,cap,a)
                if a['converged'] and err<tol: break
            err,cap,a=best
            cef=cef_for_slot(cfg,sc,t,pg,ren,sites,a)
            q=a['qg']
            qex=np.maximum(q-n.gen[:,3],n.gen[:,4]-q)
            def excess(p):
                return max(0.,(n.pmin-p).max(),(p-n.pmax).max())
            def ramp(p,pp):
                return 0. if pp is None else max(0.,(abs(p-pp)-n.ramp).max())
            row=dict(group=group,case=case.name,arm=arm,slot=t,patched=int(bool(c)),cap=cap,
                     match=int(a['converged'] and err<tol),max_abs_err=err,
                     raw_p_excess=excess(old),p_excess=excess(a['pg']),ramp_excess=ramp(pg,prev),
                     raw_ramp_excess=ramp(old,oldprev),max_loading=a['max_loading'],
                     min_vm=a['min_vm'],max_vm=a['max_vm'],ac_flag=int(a['has_violation']),
                     q1=q[0],q1_min=n.gen[0,4],q1_max=n.gen[0,3],
                     q1_excess=max(0.,qex[0]),other_q_excess=max(0.,max(qex[1:])),
                     ef_t=float(np.dot(cfg['generation']['emission_factor_t_per_mwh'],pg)),
                     green=cef['green_dc_mwh_per_h'],dc_t=cef['dc_carbon_t_per_h'],
                     loss=a['total_loss_mw'],gen_cost=(n.c2*pg**2+n.c1*pg+n.c0).sum(),
                     balance=pg.sum()+ren.sum()-sites.sum()-sc.base_load_mw[t].sum()-a['total_loss_mw'],
                     spill=float(s['curtail_mwh']),candidate=float(s['curtail_candidate_mwh']),
                     feedback=float(s['curtail_feedback_mwh']),energy=sites.sum())
            for k in ('batt','ice'):
                both=[min(float(d[f'site_{i}_{k}_ch_mw']),float(d[f'site_{i}_{k}_dis'])) for i in range(1,sc.n_sites+1)]
                row[k+'_simultaneous']=sum(x>tol for x in both)
                row[k+'_overlap']=sum(x for x in both if x>tol)
                row[k+'_end']=sum(float(d[f'site_{i}_{k}_soc_end']) for i in range(1,sc.n_sites+1))
            out.append(row)
            prev,oldprev=pg,old
    return out

if __name__=='__main__':
    for lat,lon in COORDS.values():
        if not (ROOT/'data_raw/era5'/f'{lat:.4f}_{lon:.4f}_2023-01-01_2023-12-31.json').is_file():
            raise FileNotFoundError('Restore the archived meteorological files before running')
    data=read(T/'summary.csv')
    cc=read(T/'power_corrections.csv')
    jobs=[]
    for g,case,_ in experiment_matrix():
        arms=[r['treatment'] for r in data if r['group']==g and r['case']==case.name and r['status']=='executed']
        corr={(r['treatment'],int(r['slot'])):r for r in cc if r['group']==g and r['case']==case.name}
        if arms: jobs.append((g,case,arms,corr))
    with ProcessPoolExecutor(max_workers=4) as pool:
        rows=[row for batch in pool.map(run,jobs) for row in batch]
    assert len(rows)==24*sum(r['status']=='executed' for r in data) and sum(r['patched'] for r in rows)==len(cc)
    with open(HERE/'ac_replay.csv','w',encoding='utf-8-sig',newline='') as f:
        w=csv.DictWriter(f,fieldnames=list(rows[0]))
        w.writeheader()
        w.writerows(rows)
    print('rows',len(rows),'matched',sum(r['match'] for r in rows),'q1 outside',sum(r['q1_excess']>1e-4 for r in rows if r['match']))
