"""Independent table and dispatch checks on the unchanged controlled five-site study."""
import csv,hashlib,json,sys,os,re,zipfile
from pathlib import Path
from collections import Counter,defaultdict
import xml.etree.ElementTree as ET
import numpy as np
H=Path(__file__).resolve().parent
ROOT=H.parents[1]
sys.path.insert(0,str(ROOT))
os.chdir(ROOT)
from v70_lcc_v4.network14 import GEN
from v70_lcc_v4.config import load_config
P=ROOT/'paper_5dc_controlled'
T=P/'tables'
D=ROOT/'results/controlled_5dc'
cfg=load_config(str(ROOT/'v70_lcc_v4/configs/base_5dc.json'))
def read(f):
    with f.open(encoding='utf-8-sig',newline='') as src:return list(csv.DictReader(src))
def dump(f,rows):
    with (H/f).open('w',encoding='utf-8-sig',newline='') as out:
        wr=csv.DictWriter(out,fieldnames=list(dict.fromkeys(k for row in rows for k in row)))
        wr.writeheader()
        wr.writerows(rows)
def sha(f):return hashlib.sha256(f.read_bytes()).hexdigest()
def js(f):return json.loads(f.read_text(encoding='utf-8-sig'))
def keyed(r):return (r['group'],r['case'],r.get('treatment',r.get('arm')))
def num(r,k):return float(r[k])
def vec(rs,k):return np.array([float(x[k]) for x in rs])
def close(a,b,eps=1e-6):assert np.max(abs(np.array(a)-np.array(b))) < eps,(a,b)
def wins(v):return [int(np.sum(v < -1e-6)),int(np.sum(v>1e-6)),int(np.sum(abs(v)<=1e-6))]
def stats(v):
    v=np.array(v)
    bs=np.random.default_rng(2026).choice(v,size=(50000,len(v))).mean(axis=1)
    tail=np.sort(v)[::-1]
    return dict(n=len(v),mean=v.mean(),sum=v.sum(),median=np.median(v),neg_pos_tie=wins(v),
        ci95=np.percentile(bs,[2.5,97.5]).tolist(),tail95=(tail[0]+tail[1]+.5*tail[2])/2.5)
M=js(P/'manifest.json')
assert all(sha(P/k.replace('\\','/'))==v for k,v in M.items())
rpts={'manifest_checked':len(M),'sha256_manuscript':sha(P/'manuscript_zh.md')}
srcs=['data_processed/alibaba_v2020_24h.csv','data_processed/wgan_scenarios_v4.npz',
      'paper_5dc_controlled/manifest.json',*['v70_lcc_v4/'+x for x in
      ['controlled.py','runner.py','network14.py','scenario_public.py','model.py','config.py','verify_generation.py',
       'frontier_5dc.py','data_io/alibaba_v2020.py','data_io/era5.py','configs/base_5dc.json','configs/stress_5dc.json','ac_feedback.py']]]
dump('sources.csv',[dict(path=f,sha256=sha(ROOT/f)) for f in srcs])
terms='innovative|pioneering|revolutionary paradigm|transformative framework|superior|surpass|excel|remarkable|unprecedented|achieves SOTA|breakthrough performance|general-purpose|is capable of|notably|yet|yielding|at its essence|encompass|differentiate|reveal|underscore|exhibit superior capability|exceed|pave the way for|highlight the potential of|profound challenges|stems from|rigid|impede'
rx=re.compile(r'\b(?:'+terms+r')\b|—',re.I)
def scan(lines):
    return [(i,m.group()) for i,line in enumerate(lines,1) for m in rx.finditer(line)]
rpts['word_scan']={f:scan((P/f).read_text(encoding='utf-8-sig').splitlines()) for f in ['manuscript_zh.md','abstract_en.md']}
with zipfile.ZipFile(P/'manuscript_zh.docx') as doc:
    w='{http://schemas.openxmlformats.org/wordprocessingml/2006/main}'
    root=ET.fromstring(doc.read('word/document.xml'))
    rpts['word_tables']=len(list(root.iter(w+'tbl')))
    for f in ['word/document.xml','word/footnotes.xml']:
        rpts['word_scan'][f]=scan([''.join(s.text or '' for s in p.iter(w+'t')) for p in ET.fromstring(doc.read(f)).iter(w+'p')])
jobs=read(ROOT/'data_processed/alibaba_v2020_24h.csv')
for j in jobs:
    j['proxy_mwh']=num(j,'gpu_h')*num(j,'gpu_power_w')/1e6
    j['ratio']=num(j,'energy_mwh')/j['proxy_mwh']
    close(j['ratio'],1000.)
dump('energy_units.csv',jobs)
rpts['units']={k:vec(jobs,k).sum() for k in ['energy_mwh','proxy_mwh']}
tab=read(T/'summary.csv')
assert len(set(map(keyed,tab)))==len(tab)==562
rpts['records']=Counter(r['status'] for r in tab)
rpts['expected']=dict(Counter(r['group'] for r in tab))
data=[r for r in tab if r['status']=='executed']
assert all(r['eligible']=='True' for r in data)
rpts['time_limits']=[sum(int(r['time_limit_solves'])>0 for r in data),sum(int(r['time_limit_solves']) for r in data)]
corr={(*keyed(r),int(r['slot'])):r for r in read(T/'power_corrections.csv')}
ac=read(H/'ac_replay.csv')
ledger=read(H/'jobs.csv')
assert len(ac)==len(data)*24 and all(r['match']=='1' for r in ac)
rpts['ac']={k:float(vec(ac,k).max()) for k in ['max_abs_err','p_excess','ramp_excess','raw_p_excess','raw_ramp_excess','q1_excess','other_q_excess','max_loading','ac_flag']}
rpts['ac'].update(verified=len(ac),min_vm=vec(ac,'min_vm').min(),max_vm=vec(ac,'max_vm').max(),
        raw_bad=int((vec(ac,'raw_p_excess')>1e-6).sum()),patched=int(vec(ac,'patched').sum()),
        batt_both=int(vec(ac,'batt_simultaneous').sum()),ice_both=int(vec(ac,'ice_simultaneous').sum()),
        qmin=vec(ac,'q1').min(),qmax=vec(ac,'q1').max())
rpts['extra_corrections']=[[*keyed(r),r['slot']] for r in ac if int(r['patched']) and num(r,'raw_p_excess')<=1e-6]
rpts['ledger']={k:float(vec(ledger,k).max()) for k in ['max_task_gap','outside','multi_or_missing','bad_station','forbidden','link_peak','wait_err','migration_cost_err','migration_by_hour_err','net_err','capacity_excess','on_err','schedule_err','ren_err','stock_err','end_short']}
rpts['ledger'].update(jobs=int(vec(ledger,'jobs').sum()),migration_same_slot=int(vec(ledger,'migration_same_slot').sum()),migrations=int(vec(data,'migration_jobs').sum()))
aq=defaultdict(int)
both=set()
for r in ac:
    z=keyed(r)
    aq[z]+=int(num(r,'q1_excess')>1e-4)
    if num(r,'batt_simultaneous')+num(r,'ice_simultaneous')>0:both.add(z)
rpts['ac'].update(qbad=sum(aq.values()),qcases=sum(x>0 for x in aq.values()),storage_groups=Counter(g for g,c,a in both))
cf=np.array(cfg['generation']['emission_factor_t_per_mwh'])
init=np.array(cfg['generation']['initial_pg_mw'])
lo,hi,ramp=GEN[:,9],GEN[:,8],GEN[:,13]
rcfg=cfg['renewables']
assert [int(x['bus']) for x in rcfg]==[3,8,12,6]
def cost(p):return (GEN[:,10]*p**2+GEN[:,11]*p+GEN[:,12]).sum()
dist=abs(np.subtract.outer(np.arange(24),np.arange(24)))
out={}; hour=[]; b8=[]; ranks=[]
S=['S0','S1','S2','S3','S4']
seen=0
for row in data:
    k=keyed(row)
    g,c,a=k
    folder=D/g/c/a
    src=js(folder.parent/'S0/input.json')
    avail=np.array(src['available']).T
    slots=read(folder/'slots.csv')
    p=np.array([[num(s,'pg_%d_mw'%i) for i in range(1,6)] for s in slots])
    R=np.array([[num(s,'ren_%d_mw'%i) for i in range(1,5)] for s in slots])
    for i,s in enumerate(slots):
        x=corr.get((*k,i))
        if x:
            close(p[i],[num(x,'old_pg_%d_mw'%j) for j in range(1,6)])
            p[i]=[num(x,'new_pg_%d_mw'%j) for j in range(1,6)]
            seen+=1
    Q=avail-R
    close(Q.sum(axis=1),vec(slots,'curtail_mwh'))
    close(Q.sum(),num(row,'curtailment_mwh'))
    close(cost(p),num(row,'generation_cost_cny'))
    close((p@cf).sum(),num(row,'emissions_t'))
    r=dict(group=g,case=c,arm=a,q_bad_hours=aq[k],storage_overlap=k in both,wait=num(row,'p95_start_wait_h'),
           initial_excess_MW=max(0.,max(abs(p[0]-init)-ramp)),spill=Q.sum(),carbon=(p@cf).sum(),cost=num(row,'total_cost_cny'))
    if g=='weather' and a in S:
        for i,s in enumerate(slots):
            b8.append([int(s['candidate_violations']),int(s['ac_branch']),num(s,'curtail_candidate_mwh')-max(0,avail[i,1]-40),
                       num(s,'pg_5_mw')+R[i,1]])
    for label,pairs in [('bus8',[(1,4)]),('three',[(0,2),(1,4),(3,3)])]:
        y=p.copy()
        z=R.copy()
        for j,h in pairs:
            assert GEN[h,0]==rcfg[j]['bus']
            floor=np.maximum(lo[h],p[:,h]-np.maximum(0.,Q[:,j]))
            y[:,h]=floor if label=='bus8' else (floor[None,:]-ramp[h]*dist).max(axis=1)
            z[:,j]+=p[:,h]-y[:,h]
            close(z[:,j]+y[:,h],R[:,j]+p[:,h])
        assert (y<=p+1e-6).all() and (y>=lo-1e-6).all() and (y<=hi+1e-6).all()
        assert (z<=avail+1e-6).all() and (z>=-1e-6).all() and (abs(np.diff(y,axis=0))<=ramp+1e-6).all()
        r[label+'_spill']=(avail-z).sum()
        r[label+'_cost']=r['cost']-cost(p)+cost(y)
        r[label+'_carbon']=(y@cf).sum()
        r[label+'_init']=max(0.,max(abs(y[0]-init)-ramp))
        if label=='bus8':
            r['g5_max_ramp']=max(abs(np.diff(y[:,4])))
            if g=='main' and a in S:
                for t in range(24):
                    hour.append(dict(case=c,arm=a,slot=t,G5=p[t,4],W2=R[t,1],available_W2=avail[t,1],G5_after=y[t,4],
                                     W2_after=z[t,1],saved=p[t,4]-y[t,4],net_injection=p[t,4]+R[t,1]))
    if g=='main' and a in S:
        e=read(folder/'execution.csv')
        w=[]
        for tsk in read(folder/'tasks.csv'):
            ex=sorted((int(t['slot']),float(t['executed_mwh'])) for t in e if t['task_id']==tsk['task_id'])
            cum=0.
            for t,x in ex:
                cum+=x
                if cum>=num(tsk,'energy_mwh')*.10-1e-10:
                    w.append(t-int(tsk['arrival']))
                    break
        assert len(w)==30
        r['p95_to_10pct']=np.percentile(w,95)
    out[k]=r
assert seen==len(corr)
dump('dispatch_checks.csv',list(out.values()))
dump('main_bus8.csv',hour)
b=np.array(b8)
rpts['weather_bottleneck']={'n':len(b),'max_round_count_one':int(sum(b[:,0]==1)),'ac_branch14':int(sum(b[:,1]==14)),
   'max_candidate_spill_error':max(abs(b[:,2])),'raw_injection':Counter(str(t) for t in b[:,3].round(5))}
rpts['initial']=dict(all=sum(r['initial_excess_MW']>1e-6 for r in out.values()),
    weather_S=sum(r['initial_excess_MW']>1e-6 for (g,c,a),r in out.items() if g=='weather' and a in S))
rpts['bus8_gain']=sum(r['bus8_spill']<r['spill']-1e-6 for r in out.values())
rpts['max_g5_ramp']=max(r['g5_max_ramp'] for r in out.values())
days=sorted(set(x[1] for x in out if x[0]=='weather'))
assert len(days)==50
for t in ['','bus8_','three_']:
    def diff(metric,arm='S4'):
        return np.array([out['weather',d,arm][t+metric]-out['weather',d,'S0'][t+metric] for d in days])
    v=diff('spill')
    u=diff('carbon')
    res=dict(spill=stats(v),co2=stats(u),cost=stats(diff('cost')),carbon_down_spill_up=int(((u<0)&(v>1e-6)).sum()),
             leave_min_out=np.delete(v,v.argmin()).mean(),leave_two_out=np.delete(v,[v.argmin(),v.argmax()]).mean(),
             at_most_1=int(sum(abs(v)<=1)),at_most_point1=int(sum(abs(v)<=.1)))
    if not t:
        close(res['spill']['ci95'],[js(T/'statistics.json')['S4-S0']['spill'][k] for k in ['low95','high95']])
    for wait in [24,1]:
        for threshold in [1e-6,.05,.1,1]:
            ok=[]
            for a in S[1:]:
                m=(diff('spill',a)<-threshold)&(diff('cost',a)<=1e-6)&(diff('carbon',a)<=1e-6)
                m&=np.array([out['weather',d,a]['wait']<=wait+1e-6 for d in days])
                ok.append(m)
            gate=np.array(ok)
            ranks.append(dict(method=t.strip('_') or 'published',wait_h=wait if wait!=24 else 'unrestricted',
                minimum_saving_MWh=threshold,union=int(gate.any(axis=0).sum()),
                **dict(zip(S[1:],gate.sum(axis=1))),dates=' '.join(np.array(days)[gate.any(axis=0)])))
    rpts[t+'weather']=res
dump('service_gates.csv',ranks)
dump('daily.csv',[dict(date=d,**{p+x:out['weather',d,'S4'][p+x]-out['weather',d,'S0'][p+x]
            for x in ['spill','cost','carbon'] for p in ['','bus8_','three_']}) for d in days])
front=[]
for f in sorted((D/'frontier').glob('*.csv')):
    v=read(f)
    if len(v)!=24 or 'label' not in v[0]:continue
    for i,r in enumerate(v):
        refs=[] if i<4 else [s['label'] for s in v[1:4] if s['cost'] and num(s,'cost')<=num(r,'cost_limit')+1e-8 and num(s,'emissions')<=num(r,'emission_limit')+1e-8]
        front.append(dict(case=f.stem,scope='ref' if i<4 else 'grid',label=r['label'],status=r['status'],nondom=r['nondominated'],feasible_reference=' '.join(refs)))
dump('frontier_check.csv',front)
rpts['frontier']=Counter(x['scope']+'_'+x['status'] for x in front)
rpts['witness']=[[x['case'],x['label'],x['feasible_reference']] for x in front if x['scope']=='grid' and 'NO_SOLUTION' in x['status'] and x['feasible_reference']]
(H/'findings.json').write_text(json.dumps(rpts,ensure_ascii=False,indent=2,default=float),encoding='utf-8')
print(json.dumps(rpts,ensure_ascii=False,default=float))

