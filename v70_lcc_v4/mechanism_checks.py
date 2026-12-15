"""Matched mechanism controls. All mutations are local to a single solver worker."""
import argparse
import copy
import logging
from concurrent.futures import ProcessPoolExecutor
from dataclasses import replace
from pathlib import Path

import gurobipy as gp
import numpy as np

from .controlled import (OUT, experiment_matrix, make_case, fingerprint, fixed_reference,
                         treatment, DispatchControls, resolve_carbon_plan, run_arm)
from .run_controlled import evidence, protocol_hash
from .runner import write_csv, write_json
from .audit_controlled import require, read_csv, audit_executed, read_json
from .service_sensitivity import model_hook
from .verify_generation import verify_day

DEST = OUT / 'sensitivity'
EQUAL='EqualHours'
FIXED='FixedJobs'
STORE=('StorageS0','StorageS4')
PRICE=('NoCharge','SystemOnly','NodeOnly','Both')
CASES=('regular','congested','p80_l80','p80_l100','2023-04-10')

def experiments():
    for group,case,_ in experiment_matrix():
        if case.name in CASES:
            for arm in (EQUAL,FIXED):
                yield group,case,arm
            if group=='line':
                yield group,case,'S3'
            if case.name in ('regular','2023-04-10'):
                for arm in PRICE:
                    yield group,case,arm
        if case.name in ('regular','p80_l80','p80_l100','p100_l60'):
            for arm in STORE:
                yield group,case,arm

def force_caps(m,fields):
    if fields['inp'].mode=='da':
        cap=m.getConstrByName('daily_server_hours')
        require(cap is not None, 'missing reference hours')
        cap.Sense=gp.GRB.EQUAL

def physical_storage(m,f):
    for tag,key in [('batt','battery'),('ice','ice')]:
        charge,discharge,soc=[f[tag+'_'+k] for k in ('ch','dis','soc')]
        for s,site in enumerate(f['scenario'].sites):
            if (s,0) not in charge:
                continue
            for t in range(f['T']):
                m.addSOS(gp.GRB.SOS_TYPE1, [charge[s,t],discharge[s,t]])
            m.addConstr(soc[s,f['T']]==float(site[key]['soc_init']))

def carbon_cfg(cfg,arm):
    # Keep signal iterations in every arm. Adding lambda*w_cost to w_emissions
    # gives exactly the system component without a second nodal price.
    cfg=copy.deepcopy(cfg)
    price=cfg['carbon']['carbon_price_cny_per_t']
    cfg['carbon']['scope']='dc_only' if arm=='NodeOnly' else 'system_plus_dc'
    cfg['carbon_scope']=cfg['carbon']['scope']
    if arm in ('NoCharge','SystemOnly'):
        cfg['carbon']['carbon_price_cny_per_t']=0.
    if arm=='SystemOnly':
        cfg['objective']['w_emissions']+=price*cfg['objective']['w_cost']
    return cfg

def run(job):
    logging.disable(logging.WARNING)
    g,c,name,stamp=job
    path=DEST/'controls'/c.name/name
    path.mkdir(parents=True,exist_ok=True)
    cfg,sc=make_case(g,c)
    ref=fixed_reference(sc)
    require(ref is not None,'missing reference')
    info=dict(group=g,case=c.name,treatment=name,input_hash=fingerprint(sc),protocol=stamp,
              reference_hours=float(ref[1].sum()),status='day_ahead_failed',eligible=False)
    mode='S0' if name=='StorageS0' else 'S3' if name=='S3' else 'S4'
    if name==EQUAL:
        with model_hook(force_caps):
            result=treatment(cfg,sc,ref,mode)
    elif name==FIXED:
        sim=copy.copy(sc)
        sim.tasks=[replace(t,migratable=False) for t in sc.tasks]
        p=resolve_carbon_plan(cfg,use_carbon=True)
        ctrl=DispatchControls(fixed_time=ref[0],server_hours=float(ref[1].sum()))
        result=run_arm(cfg,sim,name,controls=ctrl,carbon_budget=False,carbon_meta=p,
                       carbon_scope=p['scope'],carbon_signal=True,
                       carbon_price_cny_per_t=p['carbon_price_cny_per_t'],
                       line_feedback=True,risk_reserve=False,
                       flags=dict(fixed_tasks=True,carbon_signal=True,line_feedback=True,
                                  risk_aware=False,migration=False))
    elif name in STORE:
        with model_hook(physical_storage):
            result=treatment(cfg,sc,ref,mode)
    else:
        if name in PRICE:
            cfg=carbon_cfg(cfg,name)
            resolved=resolve_carbon_plan(cfg,use_carbon=True)
            require(resolved['scope']==cfg['carbon']['scope'], 'ambiguous carbon scope')
        result=treatment(cfg,sc,ref,mode)
    write_json(path/'config.json',dict(objective=cfg['objective'],carbon=cfg['carbon']))
    if result.get('failed'):
        write_json(path/'runtime.json',result['runtime'])
        info.update(reason=result.get('reason','no feasible day-ahead solution'))
    else:
        metrics=evidence(path,sc,result,ref[0])
        if name in PRICE:
            require(metrics["carbon_scope"]==resolved["scope"],'pricing treatment mismatch')
            require(metrics["carbon_price_cny_per_t"]==resolved["carbon_price_cny_per_t"],'price mismatch')
            info.update(carbon_scope=metrics["carbon_scope"],price=metrics["carbon_price_cny_per_t"],
                        w_emissions=cfg["objective"]["w_emissions"])
        accepted=audit_executed(sc,ref,name if name==FIXED else mode,path,metrics)
        info.update({k:metrics[k] for k in ('curtailment_mwh','generation_cost_cny','total_cost_cny',
                   'da_capacity_total_server_h','batch_executed_mwh','tasks_on_time','time_limit_solves',
                   'dc_energy_mwh','p95_start_wait_h','migration_jobs','failure_fallback_slots',
                   'curtail_candidate_mwh','curtail_feedback_mwh')})
        if name==EQUAL:
            require(abs(info['da_capacity_total_server_h']-info['reference_hours'])<1e-4,'hours changed')
        if name==FIXED:
            require(not info['migration_jobs'],'unexpected migration')
            for tid,values in result['task_exec'].items():
                require(np.max(values.sum(axis=0)-ref[0][tid])<1e-8,'unexpected task shift')
        dispatch=read_csv(path/'dispatch.csv')
        if name in STORE:
            overlap=max(min(float(d[f'site_{i}_{k}_ch_mw']),float(d[f'site_{i}_{k}_dis']))
                for d in dispatch for i in range(1,sc.n_sites+1) for k in ('batt','ice'))
            terminal=max(abs(float(dispatch[-1][f'site_{s+1}_{k}_soc_end'])-site[tag]['soc_init'])
                for s,site in enumerate(sc.sites) for k,tag in (('batt','battery'),('ice','ice')))
            info.update(storage_overlap_mw=overlap,terminal_soc_error=terminal)
            accepted=accepted and overlap<=1e-6 and terminal<=1e-5
        info.update(status='executed',eligible=bool(accepted),candidate_eligible=bool(accepted))
        status,hours=verify_day(cfg,sc,info,read_csv(path/'slots.csv'),dispatch)
        info.update(status)
        write_csv(path/'power_hourly.csv',hours,list(dict.fromkeys(k for h in hours for k in h)))
    write_json(path/'result.json',info)
    return info

def main():
    import hashlib
    p=argparse.ArgumentParser()
    p.add_argument('--workers',type=int,default=3)
    p.add_argument('--reuse',action='store_true')
    a=p.parse_args()
    stamp=hashlib.sha256(protocol_hash().encode()+Path(__file__).read_bytes()+
        Path(__file__).with_name('service_sensitivity.py').read_bytes()+
        Path(__file__).with_name('verify_generation.py').read_bytes()+
        Path(__file__).with_name('ac_recovery.py').read_bytes()).hexdigest()
    jobs=[(*item,stamp) for item in experiments()]
    rows=[]
    pending=[]
    for job in jobs:
        path=DEST/'controls'/job[1].name/job[2]/'result.json'
        if a.reuse and path.exists() and read_json(path)['protocol']==stamp:
            rows.append(read_json(path))
        else:
            pending.append(job)
    with ProcessPoolExecutor(max_workers=a.workers) as pool:
        for r in pool.map(run,pending):
            rows.append(r)
            print(len(rows),r['case'],r['treatment'],r['eligible'],flush=True)
    assert len(rows)==len(jobs)
    write_csv(DEST/'controls.csv',rows,list(dict.fromkeys(k for r in rows for k in r)))

if __name__=='__main__':
    main()
