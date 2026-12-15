"""From project root, run jobs.py and replay.py first. Writes only to this directory."""
from pathlib import Path
import numpy as np, pandas as pd
from zipfile import ZipFile
import hashlib,json,xml.etree.ElementTree as ET
H=Path(__file__).resolve().parent
R=H.parents[1]
P=R/'paper_5dc_controlled'
T=P/'tables'
O=R/'results/controlled_5dc'
def sha(p):return hashlib.sha256(p.read_bytes()).hexdigest()
def read(p):return json.loads(p.read_text(encoding='utf-8-sig'))
def save(x,n):x.to_csv(H/(n+'.csv'),encoding='utf-8-sig',index=False)
def dump(x,n): (H/(n+'.json')).write_text(json.dumps(x,ensure_ascii=False,indent=2,default=lambda x:x.item()),encoding='utf-8')
def scan():
    vocab='innovative,pioneering,revolutionary paradigm,transformative framework,superior,surpass,excel,remarkable,unprecedented,achieves SOTA,breakthrough performance,general-purpose,is capable of,notably,yet,yielding,at its essence,encompass,differentiate,reveal,underscore,exhibit superior capability,exceed,pave the way for,highlight the potential of,profound challenges,stems from,rigid,impede,—'.split(',')
    bodies={k:(P/k).read_text(encoding='utf-8-sig').splitlines() for k in ('manuscript_zh.md','abstract_en.md')}
    with ZipFile(P/'manuscript_zh.docx') as z:
        for name in z.namelist():
            if name.startswith(('word/document.','word/footnotes.','word/endnotes.','word/header','word/footer')) and name.endswith('.xml'):
                doc=ET.fromstring(z.read(name))
                bodies[name]=[''.join(t.text or '' for t in p.iter() if t.tag.endswith('}t')) for p in doc.iter() if p.tag.endswith('}p')]
    hits=[(n,i,v,x) for n,lines in bodies.items() for i,x in enumerate(lines,1) for v in vocab if v in x.lower()]
    dump(dict(units={k:len(x) for k,x in bodies.items()},hits=hits,vocabulary=vocab),'text_scan')
scan()
man=read(P/'manifest.json')
assert all(sha(P/key.replace(chr(92),'/'))==val for key,val in man.items())
for k,v in read(T/'power_audit.json')['sha256'].items():
    assert sha(T/{'summary.csv':'raw_summary.csv','verified_summary.csv':'summary.csv'}.get(k,k))==v
s=pd.read_csv(T/'summary.csv')
d=s[s.status=='executed'].copy()
assert not d.duplicated(['group','case','treatment']).any()
assert d.groupby(['group','case']).input_hash.nunique().max()==1 and d.eligible.all()
keys=['group','case','arm']
d['arm']=d.treatment
a=pd.read_csv(H/'ac_replay.csv')
j=pd.read_csv(H/'jobs.csv')
assert a.match.eq(1).all() and not a.duplicated(keys+['slot']).any()
assert a.groupby(keys).size().eq(24).all()
a['qbad']=a.q1_excess>1e-4
a['pbad']=a.raw_p_excess>1e-6
a['both']=(a.batt_simultaneous+a.ice_simultaneous)>0
ag=a.groupby(keys)[['pbad','qbad','both','green','dc_t','loss','gen_cost','ef_t','spill','energy','candidate','feedback']].sum()
x=d.set_index(keys).join(ag,how='inner').join(j.set_index(keys),how='inner')
assert len(x)==len(d)==len(j)==len(ag)
mapping=dict(green='dc_green_energy_mwh',dc_t='dc_carbon_responsibility_t',gen_cost='generation_cost_cny',ef_t='emissions_t',spill='curtailment_mwh',energy='dc_energy_mwh',candidate='curtail_candidate_mwh',feedback='curtail_feedback_mwh')
err={k:(x[k]-x[v]).abs().max() for k,v in mapping.items()}
err['cost']=(x.total_cost_cny-x.gen_cost-x.server_cost_cny-x.storage_cost_cny-x.migration_cost_cny).abs().max()
save(x.reset_index()[keys+list(mapping)+['loss','pbad','qbad','both','wait_p95','wait_max','time_limit_solves','end_inventory_mwh']],'arm_checks')
extra=a[(a.patched==1)&~a.pbad]
save(extra,'extra_corrections')
m=x.loc['weather']
b=[m.xs('S'+str(i),level='arm').sort_index() for i in range(5)]
base,last=b[0],b[-1]
W=pd.DataFrame(index=base.index)
for k in ['spill','ef_t','energy','green','dc_t','total_cost_cny','dc_green_matching_rate','wait_p95','mean_start_wait_h','loss','candidate','feedback','idle_pue_mwh','storage_net_mwh']:
    W[k]=last[k]-base[k]
W['s0']=base.spill
W['s4']=last.spill
W['s3_s0']=b[3].spill-base.spill
W['s4_s3']=last.spill-b[3].spill
W['loo']=(W.spill.sum()-W.spill)/(len(W)-1)
W['q_pass']=(base.qbad+last.qbad)==0
W['both_down']=(W.spill<-1e-6)&(W.ef_t<-1e-6)
W['tradeoff']=(W.spill>1e-6)&(W.ef_t<-1e-6)
W['higher_share_less_green']=(W.dc_green_matching_rate>1e-6)&(W.green<-1e-6)
limits=pd.read_csv(T/'execution_limits.csv')
screens=[]
for reduction in (0,.01,.02,.03):
    ok=pd.DataFrame({k:((r.total_cost_cny<=base.total_cost_cny+1e-6)&(r.emissions_t<=base.emissions_t*(1-reduction)+1e-6)) for k,r in enumerate(b)})
    for w in (None,0,1,2,3):
        hit=pd.DataFrame({k:ok[k]&(r.spill<base.spill-1e-6)&(True if w is None else r.wait_p95<=w+1e-6) for k,r in enumerate(b)})
        key='improved' if w is None else f'improved_wait_{w}h'
        ref=limits.query('group=="weather" and premium==0 and reduction==@reduction').set_index('case').sort_index()
        assert np.array_equal(ref[key],hit.sum(axis=1)) and np.array_equal(ref.available,ok.sum(axis=1))
        screens.append(dict(reduction=reduction,wait='any' if w is None else w,days=hit.any(axis=1).sum(),**{'S'+str(k):hit[k].sum() for k in hit}))
        if reduction==0 and w in (None,1):
            W[key]=hit.apply(lambda z:'|'.join('S'+str(k) for k in z.index if z[k]),axis=1)
save(pd.DataFrame(screens),'service')
save(W.reset_index(),'weather')
rng=np.random.default_rng(2026)
idx=rng.integers(0,len(W),(50000,len(W)))
def cvar(v):
    y=np.sort(v)[::-1]
    return (y[0]+y[1]+.5*y[2])/2.5
def describe(x):
    lo,hi=np.quantile(x.to_numpy()[idx].mean(axis=1),[.025,.975])
    return dict(mean=x.mean(),median=x.median(),lo=lo,hi=hi,down=(x<-1e-6).sum(),up=(x>1e-6).sum(),cvar=cvar(x))
stats={k:describe(W[k]) for k in W.columns[:18]}
for k,v in [('spill','spill'),('ef_t','carbon')]:
    st=read(T/'statistics.json')['S4-S0'][v]
    for i,l in [('mean','mean'),('lo','low95'),('hi','high95'),('cvar','cvar95')]:
        assert abs(st[l]-stats[k][i])<1e-6
u=pd.read_csv(T/'contributions.csv')
assert abs(u[['time','space','interaction','servers']].sum(axis=1)-u.total).max()<1e-6
v=pd.read_csv(T/'temporal_match.csv').query("group=='weather'")
v=v[['eta_time','realized_avoided_mwh']].rank()
wp=pd.read_csv(T/'weather_path.csv')
for arm in ('S0','S4'):
    z=a.query("group=='weather' and arm==@arm").set_index(['case','slot']).sort_index()
    for col,col2 in [('candidate','curtail_candidate_mwh'),('feedback','curtail_feedback_mwh'),('spill','curtail_mwh'),('energy','dc_load_mw')]:
        assert (z[col]-wp.set_index(['case','slot']).sort_index()[arm+'_'+col2]).abs().max()<1e-6
ft=pd.concat(pd.read_csv(p) for p in (O/'frontier').glob('*.csv'))
summ=dict(manifest=len(man),records=len(s),executed=len(d),corrections=a.patched.sum(),raw_bad=a.pbad.sum(),
          abs_max_errors=err,abs_balance=a.balance.abs().max(),max_post_p=a.p_excess.max(),max_adjacent_ramp=a.ramp_excess.max(),
          ac_flag=a.ac_flag.sum(),qbad=a.qbad.sum(),qcases=(x.qbad>0).sum(),min_q=a.q1.min(),max_q=a.q1.max(),other_q=a.other_q_excess.max(),
          storage_cases=(x.both>0).sum(),battery=a.batt_simultaneous.sum(),ice=a.ice_simultaneous.sum(),
          q_pair_pass=W.q_pass.sum(),together=W.both_down.sum(),tradeoff=W.tradeoff.sum(),
          higher_share_less_green=W.higher_share_less_green.sum(),stats=stats,
          cvar_difference=cvar(W.s4)-cvar(W.s0),loo_min=W.loo.min(),loo_max=W.loo.max(),
          omit_both=W.spill.sort_values().iloc[1:-1].mean(),total_relative=W.spill.sum()/W.s0.sum(),
          overlap_rank_rho=v.corr().iloc[0,1],candidate_different_slots=(abs(wp.delta_curtail_candidate_mwh)>1e-6).sum(),
          limit_solves=d.time_limit_solves.sum(),limit_policies=(d.time_limit_solves>0).sum(),
          frontier_limits=ft.loc[ft.status=='TIME_LIMIT','label'].value_counts().to_dict(),
          frontier_counts=ft[ft.label.str.startswith('c')].status.value_counts().to_dict())
dump(summ,'checks')
grid=[]
for c in ('p80_l100','p80_l80'):
    y=x.loc[('line',c)]
    assert y.non_grid_hash.nunique()==1
    for arm in ('S0','S4'):
        z=y.loc[arm]
        hourly=pd.read_csv(O/'line'/c/arm/'slots.csv')
        grid.append(dict(case=c,arm=arm,candidate=z.candidate,feedback=z.feedback,
            added=z.feedback-z.candidate,spill=z.spill,emissions=z.ef_t,
            final_peak_branch14=(hourly.ac_branch==14).sum(),loss=z.loss,
            energy=z.energy,qbad=z.qbad,both=z.both,limited=z.time_limit_solves,fallback=z.fallback_count))
save(pd.DataFrame(grid),'corridor')
assert d[d.group.eq('line')&d['case'].isin(['p80_l80','p80_l100'])].non_grid_hash.nunique()==1
ca,cb=[read(O/'line'/c/'S0/input.json') for c in ('p80_l100','p80_l80')]
assert set(k for k in ca if ca[k]!=cb[k])=={'case','rate'}
print('Changed branches',[(i+1,x,y) for i,(x,y) in enumerate(zip(ca['rate'],cb['rate'])) if x!=y])
print('Saved checks. Error maxima',err)
