"""Independently recompute service and site accounting from per-job ledgers and the S0 inputs."""
import sys,json,csv
from collections import defaultdict
from pathlib import Path
import numpy as np
H=Path(__file__).resolve().parent
ROOT=H.parents[1]
sys.path.insert(0,str(ROOT))
OUT=ROOT/'results/controlled_5dc'
T=ROOT/'paper_5dc_controlled/tables'
def load(p):
    return json.loads(p.read_text(encoding='utf-8-sig'))
def rows(p):
    with p.open(encoding='utf-8-sig',newline='') as f:
        return list(csv.DictReader(f))
def write(p,r):
    with (H/p).open('w',encoding='utf-8-sig',newline='') as f:
        w=csv.DictWriter(f,fieldnames=list(r[0]))
        w.writeheader()
        w.writerows(r)
def audit():
    cfg=load(ROOT/'v70_lcc_v4/configs/base_5dc.json')['workload']
    res=[]
    for r in rows(T/'summary.csv'):
        if r['status']!='executed':continue
        g,c,arm=r['group'],r['case'],r['treatment']
        path=OUT/g/c/arm
        orig=load(path.parent/'S0/input.json')
        records={a['task_id']:a for a in rows(path/'tasks.csv')}
        assert len(records)==len(orig['tasks'])==30
        events=defaultdict(list)
        for e in rows(path/'execution.csv'):
            assert e['task_id'] in records
            if float(e['executed_mwh'])>1e-9:
                events[e['task_id']].append((int(e['slot']),int(e['site']),float(e['executed_mwh'])))
        waits=[];first_frac=[];err=0.;wrong=0;outside=0;multi=0;badmap=0;nover=0
        delivered=np.zeros((5,24));move=np.zeros_like(delivered)
        wan=defaultdict(float)
        declared=0.;rate=[];ntiny=0;single=0;preempt=0
        for task in orig['tasks']:
            tid=task['task_id']
            raw=records[tid]
            ev=sorted(events[tid])
            a,d=task['arrival'],task['deadline']
            W=task['energy_mwh'];o=task['origin_site']
            assert a==int(raw['arrival']) and d==int(raw['deadline']) and o==int(raw['origin_site'])
            assert abs(W-float(raw['energy_mwh']))<1e-8
            err=max(err,abs(W-sum(v for _,_,v in ev)))
            outside+=int(any(t<a or t>d for t,_,_ in ev))
            multi+=int(len({i for _,i,_ in ev})!=1)
            if not ev:continue
            dest=ev[0][1]
            badmap+=int(int(raw['assigned_site'])!=dest)
            waits.append(ev[0][0]-a);first_frac.append(ev[0][2]/W)
            single+=int(len(ev)==1)
            preempt+=int(ev[-1][0]+1-ev[0][0]>len(ev))
            for t,i,v in ev:
                delivered[i,t]+=v
            if dest!=o:
                wrong+=int(not task['migratable'] or arm in ('S0','S1'))
                amount=task['data_gb']
                move[dest,a]+=amount*cfg['migration_energy_mwh_per_gb']
                wan[o,dest,a]+=amount
                declared+=amount*cfg['migration_cost_cny_per_gb']
                nover+=int(ev[0][0]==a)
        util=0.
        for (o,i,t),amt in wan.items():
            left,right=sorted([o,i])
            k=orig['sites'][left]['name']+'|'+orig['sites'][right]['name']
            util=max(util,amt/cfg['wan_bandwidth_gb_per_h'][k])
        slots=rows(path/'slots.csv')
        data=rows(path/'dispatch.csv')
        def field(name):
            return np.array([[float(e[f'site_{i+1}_'+name]) for e in data] for i in range(5)])
        on=field('servers')
        def par(k): return np.array([[site[k]] for site in orig['sites']])
        demand=np.array(orig['interactive'])+delivered+move
        idle=on*par('p_idle_kw_per_server')/1000
        gross=(idle+demand)*par('pue')
        exch=field('batt_ch_mw')-field('batt_dis')+field('ice_ch_mw')-field('ice_dis')
        limits=(demand-on*par('p_load_kw_per_server')/1000).max()
        renewable=np.array(orig['available']).sum(axis=0)
        ren_err=max(abs(renewable[i]-sum(float(x[f'ren_{j}_mw']) for j in range(1,5))-float(x['curtail_mwh'])) for i,x in enumerate(slots))
        stock=terminal=stored=0.
        for k,tag in [('batt','battery'),('ice','ice')]:
            def store(v):return np.array([[site[tag][v]] for site in orig['sites']])
            soc=field(k+'_soc_end')
            predicted=store('soc_init')+np.cumsum((field(k+'_ch_mw')*store('eta_ch')-field(k+'_dis')/store('eta_dis'))/store('energy_mwh'),axis=1)
            stock=max(stock,abs(soc-predicted).max(),(store('soc_min')-soc).max(),(soc-store('soc_max')).max())
            terminal=max(terminal,(store('soc_init')-soc[:,[-1]]).max())
            stored+=((soc[:,[-1]]-store('soc_init'))*store('energy_mwh')).sum()
        res.append(dict(group=g,case=c,arm=arm,jobs=len(records),started=len(waits),max_task_gap=err,
                        outside=outside,multi_or_missing=multi,bad_station=badmap,forbidden=wrong,
                        single_slot=single,interrupted=preempt,small_first=sum(v<.01 for v in first_frac),
                        migration_same_slot=nover,link_peak=util,
                        wait_p95=np.percentile(waits,95),wait_max=max(waits),wait_over1=sum(x>1 for x in waits),
                        wait_err=abs(np.percentile(waits,95)-float(r['p95_start_wait_h'])),
                        migration_mwh=move.sum(),migration_cost_err=abs(declared-float(r['migration_cost_cny'])),
                        migration_by_hour_err=abs(move.sum(axis=0)-[float(x['migration_mwh']) for x in slots]).max(),
                        net_err=abs(gross+exch-field('net_mw')).max(),capacity_excess=max(0.,limits),
                        on_err=abs(on.sum()-float(r['da_capacity_total_server_h'])),
                        schedule_err=max(abs(on-on.round()).max(),np.ptp(on.reshape(5,4,6),axis=2).max(),
                                         (par('s_min')-on).max(),(on-par('s_max')).max()),
                        ren_err=ren_err,stock_err=stock,end_short=terminal,end_inventory_mwh=stored,
                        idle_mwh=idle.sum(),idle_pue_mwh=(idle*par('pue')).sum(),
                        active_pue_mwh=(demand*par('pue')).sum(),storage_net_mwh=exch.sum()))
    write('jobs.csv',res)
    print('audited',len(res),sum(q['jobs'] for q in res))

def check39():
    from v70_lcc_v4.config import load_config
    from v70_lcc_v4.scenario import build_scenario
    agg=[]
    for c in ('base','stress'):
        cfg=load_config(str(ROOT/f'v70_lcc_v4/configs/ieee39_{c}.json'))
        sc=build_scenario(cfg,c,seed=cfg['seed'])
        n=sc.net
        for r in rows(T/'ieee39.csv'):
            if r['case']!=c or r['status']!='executed':continue
            slots=rows(OUT/'extension39'/c/r['treatment']/'slots.csv')
            pg=np.array([[float(e[f'pg_{i+1}_mw']) for i in range(n.ngen)] for e in slots])
            over=np.maximum(pg-n.pmax,n.pmin-pg)
            ramp=abs(np.diff(pg,axis=0))-n.ramp
            agg.append(dict(case=c,arm=r['treatment'],reported_eligible=r['eligible'],
                            p_slots=(over.max(axis=1)>1e-6).sum(),max_excess_mw=max(0.,over.max()),
                            ramp_steps=(ramp.max(axis=1)>1e-6).sum(),max_ramp_excess_mw=max(0.,ramp.max())))
    write('check39.csv',agg)
if __name__=='__main__':
    audit()
    check39()
