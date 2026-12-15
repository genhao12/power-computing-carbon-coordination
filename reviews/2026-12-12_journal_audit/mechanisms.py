"""Diagnostic checks for input construction, CEF, job and unit probes. Run after audit_core.py and probe.py."""
from pathlib import Path
from dataclasses import replace
from collections import Counter
import os,sys,copy,json,csv
import numpy as np
H=Path(__file__).resolve().parent
ROOT=H.parents[1]
sys.path.insert(0,str(ROOT))
os.chdir(ROOT)
from v70_lcc_v4 import controlled as co
from v70_lcc_v4.data_io.era5 import COORDS
from v70_lcc_v4.dro_reserve import energy_tightness
from v70_lcc_v4.runner import cef_for_slot, write_csv, ac_audit
D=co.OUT
def read(f):
    with f.open(encoding='utf-8-sig',newline='') as src:return list(csv.DictReader(src))
def load(f):return json.loads(f.read_text(encoding='utf-8-sig'))
def js(f,obj):(H/f).write_text(json.dumps(obj,ensure_ascii=False,indent=2,default=float),encoding='utf-8')
extra={}
src={t['task_id']:t for t in read(H/'energy_units.csv')}
raw={k:load(ROOT/'data_raw/era5'/f'{lat:.4f}_{lon:.4f}_2023-01-01_2023-12-31.json') for k,(lat,lon) in COORDS.items()}
arr=np.load(ROOT/'data_processed/wgan_scenarios_v4.npz')['empirical']
def field(k,v):return np.array(raw[k]['hourly'][v],dtype=float).reshape(365,24)
ghi='shortwave_radiation'
b=np.stack([field('wind_system','wind_speed_100m'),field('pv_system',ghi)/1000,
        np.mean([field('pv_idc'+str(i),ghi) for i in [1,2,3]],axis=0)/1000,
        field('pv_system','temperature_2m')],axis=1).astype('float32')
assert np.array_equal(b,arr[365:]) and len(arr)==730
extra['Risk']=dict(full=energy_tightness(arr),first_365=energy_tightness(arr[:365]),
                   equal_2023=bool(np.array_equal(b,arr[365:])),time=[(v['timezone'],v['hourly']['time'][0]) for v in raw.values()])
extra['offset_hours']=Counter((int(float(t['release_s'])//3600)+8-int(t['arrival_slot']))%24 for t in src.values())
extra['too_small']=[k for k,v in src.items() if float(v['proxy_mwh'])<1e-6]
detail=[]
for g,c,_ in co.experiment_matrix():
    if g!='scale':continue
    cfg,sc=co.make_case(g,c)
    ref=co.fixed_reference(sc)
    sc.tasks=[replace(t,energy_mwh=t.energy_mwh/1000) for t in sc.tasks]
    fixed=co.fixed_reference(sc)
    detail.append(dict(case=c.name,old_h=ref[1].sum() if ref else None,new_h=fixed[1].sum() if fixed else None))
write_csv(H/'scale_reference.csv',detail)
extra['scale']=dict(before=sum(r['old_h'] is not None for r in detail),after=Counter(str(r['new_h']) for r in detail))
spans=[]
for day in read(H/'daily.csv'):
    d=day['date']
    for arm in ['S0','S4']:
        events=read(D/'weather'/d/arm/'execution.csv')
        for tid,r in src.items():
            ev=sorted((int(x['slot']),float(x['executed_mwh'])) for x in events if x['task_id']==tid and float(x['executed_mwh'])>1e-9)
            dur=float(r['duration_h'])
            span=ev[-1][0]-ev[0][0]+1
            if span<dur:
                spans.append(dict(day=d,arm=arm,task=tid,source_duration=dur,span=span,
                    peak_rate_over_average=dur*max(x[1] for x in ev)/float(r['energy_mwh'])))
write_csv(H/'short_spans.csv',spans)
extra['short_spans']=Counter(r['arm'] for r in spans)
# Fix the stored final DA dispatch, vary only the loads sent to the carbon flow calculation.
checks=[]
for g,c,_ in co.experiment_matrix():
    if not(g=='weather' or g=='main'):continue
    cfg,sc=co.make_case(g,c)
    plan=load(D/g/c.name/'S4'/'day_ahead.json')
    forecast=copy.copy(sc)
    forecast.base_load_mw=sc.base_load_forecast_mw.copy()
    loss=copy.copy(sc)
    loss.base_load_mw=sc.base_load_forecast_mw.copy()
    loss.base_load_mw[:,0]+=.03*sc.base_load_forecast_mw.sum(axis=1)
    for t in range(24):
        pg,ren,dc=[np.array(plan[k])[:,t] for k in ['pg','ren','site_net']]
        m,f,l=[cef_for_slot(cfg,z,t,pg,ren,dc) for z in (sc,forecast,loss)]
        diff=abs(m['dc_ci']-f['dc_ci'])
        checks.append(dict(group=g,case=c.name,slot=t,actual_input_residual=m['cef']['conservation_residual'],
                forecast_input_residual=f['cef']['conservation_residual'],forecast_plus_allowance_residual=l['cef']['conservation_residual'],
                n_changed=int(sum(diff>1e-8)),max_abs_ci_delta=diff.max()))
write_csv(H/'cef.csv',checks)
for label in ('regular','weather'):
    v=[x for x in checks if x['group']==label or x['case']==label]
    extra[label+'_cef']=dict(hours=len(v),original_nonzero=sum(abs(x['actual_input_residual'])>1e-6 for x in v),
          original_residual_sum=sum(x['actual_input_residual'] for x in v),max_residual=max(abs(x['actual_input_residual']) for x in v),
          adjusted_residual_max=max(abs(x['forecast_plus_allowance_residual']) for x in v),n_changed=sum(x['n_changed'] for x in v),
          max_ci_delta=max(x['max_abs_ci_delta'] for x in v))
# Direct AC replay of a single hour for the hand calculation.
cfg,sc=co.make_case('main',co.Case('regular'))
t=16
folder=D/'main/regular/S0'
s=read(folder/'slots.csv')[t]
d=read(folder/'dispatch.csv')[t]
chg=[x for x in read(ROOT/'paper_5dc_controlled/tables/power_corrections.csv') if (x['group'],x['case'],x['treatment'],x['slot'])==('main','regular','S0',str(t))]
p=np.array([float(chg[0]['new_pg_%s_mw'%i] if chg else s['pg_%s_mw'%i]) for i in range(1,6)])
z=np.array([float(s['ren_%s_mw'%i]) for i in range(1,5)])
sites=np.array([float(d['site_%s_net_mw'%i]) for i in range(1,6)])
a=ac_audit(cfg,sc,t,p,z,sites)
x=min(p[4],sc.renewables[1].available_mw[t]-z[1])
p[4]-=x
z[1]+=x
b=ac_audit(cfg,sc,t,p,z,sites)
errs={k:float(np.max(abs(np.asarray(a[k])-np.asarray(b[k])))) for k in ['vm','va_deg','qg','loading','total_loss_mw']}
assert a['converged'] and b['converged'] and max(errs.values())<1e-6
extra['example']=dict(substitution=x,errors=errs,loading=a['max_loading'],q1=a['qg'][0],min_vm=a['min_vm'],max_vm=a['max_vm'],loss=a['total_loss_mw'])
# Probe repro and independent job-level checks even if the original automated audit failed.
probe=[]
for r in read(H/'probe.csv'):
    g,d,arm=r['group'],r['case'],r['treatment']
    folder=H/'probe'/g/d/arm
    t=read(folder/'tasks.csv')
    v=read(folder/'execution.csv')
    x=read(folder/'slots.csv')
    inconsistent=[]
    empty=[]
    complete=0
    for j in t:
        tid=j['task_id']
        rows=[e for e in v if e['task_id']==tid and float(e['executed_mwh'])>1e-9]
        wh=sum(float(q['executed_mwh']) for q in rows)
        if not rows:empty.append(tid)
        if any(u['site']!=j['assigned_site'] for u in rows):inconsistent.append(tid)
        if wh>0 and abs(wh/float(j['energy_mwh'])-1)<1e-6:complete+=1
    probe.append(dict(group=g,case=d,treatment=arm,reported=r['tasks_on_time'],task_table=sum(j['on_time']=='True' for j in t),
            independently_complete=complete,zero_work=' '.join(empty),station_mismatch=' '.join(inconsistent),
            transfer_gap_MWh=sum(float(q['migration_overhead_mwh']) for q in t)-sum(float(q['migration_mwh']) for q in x),
            project_audit=r['failure'] or 'passed',eligible=r['eligible']))
    if g=='main':
        base=next(q for q in read(H/'dispatch_checks.csv') if (q['case'],q['arm'])==(d,arm))
        for key,k in [('curtailment_mwh','spill'),('emissions_t','carbon'),('total_cost_cny','cost')]:
            assert abs(float(r[key])-float(base[k]))<1e-6
write_csv(H/'probe_jobs.csv',probe)
js('supplement.json',extra)
print(extra)

