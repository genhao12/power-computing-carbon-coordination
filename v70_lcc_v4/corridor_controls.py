"""Restore one of the five reduced ratings at a time, holding all other inputs fixed."""
import argparse
from concurrent.futures import ProcessPoolExecutor
from hashlib import sha256
import logging
from pathlib import Path
import numpy as np
from .controlled import Case, OUT, make_case, fixed_reference, fingerprint, treatment
from .run_controlled import evidence, protocol_hash
from .audit_controlled import require, read_csv, read_json, audit_executed
from .runner import write_csv, write_json
from .verify_generation import verify_day

DEST=OUT/'sensitivity'
def design():
    _,base=make_case('line',Case('p80_l100',penetration=80))
    _,tight=make_case('line',Case('p80_l80',penetration=80,corridor=.8))
    require(fingerprint(base,False)==fingerprint(tight,False),'unmatched exogenous inputs')
    changed=np.flatnonzero(abs(base.net.rate-tight.net.rate)>1e-8)
    require(len(changed)==5,'unexpected number of changed ratings')
    return [(int(i+1),float(base.net.rate[i])) for i in changed]

def solve(args):
    logging.disable(logging.WARNING)
    branch,rate,mode,stamp,reuse=args
    folder=DEST/'restore'/str(branch)/mode
    folder.mkdir(parents=True,exist_ok=True)
    target=folder/'result.json'
    if reuse and target.exists() and read_json(target)['stamp']==stamp:
        return read_json(target)
    cfg,sc=make_case('line',Case('p80_l80',penetration=80,corridor=.8))
    before=sc.net.rate[branch-1]
    cfg['network']['branch_rating_mva'][branch-1]=rate
    sc.net.rate[branch-1]=rate
    ref=fixed_reference(sc)
    x=dict(group='restore',case=f'p80_l80_b{branch}',treatment=mode,branch=branch,
           before_mva=before,after_mva=rate,input_hash=fingerprint(sc),non_grid_hash=fingerprint(sc,False),
           stamp=stamp,status='day_ahead_failed',eligible=False)
    arm=treatment(cfg,sc,ref,mode)
    if not arm.get('failed'):
        m=evidence(folder,sc,arm,ref[0])
        x.update(status='executed',eligible=audit_executed(sc,ref,mode,folder,m))
        for k in ['curtailment_mwh','curtail_candidate_mwh','curtail_feedback_mwh','dc_energy_mwh',
                  'total_cost_cny','generation_cost_cny','time_limit_solves','p95_start_wait_h']:
            x[k]=m[k]
        final,hours=verify_day(cfg,sc,x,read_csv(folder/'slots.csv'),read_csv(folder/'dispatch.csv'))
        x.update(final)
        write_csv(folder/'power_hourly.csv',hours,list(dict.fromkeys(k for r in hours for k in r)))
    else:
        x['reason']=arm.get('reason','failed')
    write_json(target,x)
    return x

def main():
    p=argparse.ArgumentParser()
    p.add_argument('--workers',type=int,default=4)
    p.add_argument('--reuse',action='store_true')
    args=p.parse_args()
    stamp=sha256(protocol_hash().encode()+Path(__file__).read_bytes()+
                 Path(__file__).with_name('verify_generation.py').read_bytes()+
                 Path(__file__).with_name('ac_recovery.py').read_bytes()).hexdigest()
    jobs=[(i,r,m,stamp,args.reuse) for i,r in design() for m in ('S0','S4')]
    with ProcessPoolExecutor(max_workers=args.workers) as pool:
        rows=list(pool.map(solve,jobs))
    require(len({r['non_grid_hash'] for r in rows})==1,'unmatched cases')
    pairs=[]
    for a,b in zip(rows[::2],rows[1::2]):
        require(a['input_hash']==b['input_hash'],'unmatched pair')
        x={k:a[k] for k in ('branch','before_mva','after_mva')}
        x['paired']=a['eligible'] and b['eligible']
        if x['paired']:
            for k in ['curtail_candidate_mwh','curtail_feedback_mwh','curtailment_mwh','emissions_t','dc_energy_mwh','p95_start_wait_h']:
                x[k]=b[k]-a[k]
            x['limited']=a['time_limit_solves']+b['time_limit_solves']
        pairs.append(x)
    for name,table in [('restore_arms',rows),('restore_pairs',pairs)]:
        write_csv(DEST/(name+'.csv'),table,list(dict.fromkeys(k for row in table for k in row)))
    print(pairs)

if __name__=='__main__':
    main()
