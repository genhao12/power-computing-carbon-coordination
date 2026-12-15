"""Check review links, input hashes and headline arithmetic against the audit evidence.
A pass means that this review snapshot agrees with its evidence, not that the study is valid."""
from pathlib import Path
import re,json,csv,hashlib,math
H=Path(__file__).resolve().parent
R=H.parents[1]
def rows(k):
    with (H/k).open(encoding="utf-8-sig",newline="") as f:return list(csv.DictReader(f))
def js(k):return json.loads((H/k).read_text(encoding='utf-8-sig'))
def digest(f):return hashlib.sha256(f.read_bytes()).hexdigest()
def close(v,w):assert math.isclose(v,w,abs_tol=1e-6,rel_tol=1e-10),(v,w)
def run():
    assert __debug__
    sources=rows('sources.csv')
    for r in sources:assert digest(R/r['path'])==r['sha256'],r['path']
    paper=R/'paper_5dc_controlled'
    m=json.loads((paper/'manifest.json').read_text(encoding='utf-8'))
    for k,v in m.items():assert digest(paper/k.replace('\\','/'))==v,k
    for name in ['README.md','review.md']:
        content=(H/name).read_text(encoding='utf-8')
        for ref in re.findall(r'\]\(([^)]+)\)',content):
            if not ref.startswith('https:'):assert (H/ref).exists(),ref
    assert [len(re.findall(pattern,content,re.M)) for pattern in ['^### C[0-9]+','^### M[0-9]+',r'^\| MINOR [0-9]+']]==[5,10,3]
    f=js('findings.json')
    assert f['manifest_checked']==len(m)==30 and f['ledger']['jobs']==15060
    assert len(rows('ac_replay.csv'))==12048 and f['ac']['qbad']==2581 and f['initial']['all']==423
    assert f['ac']['raw_bad']==5902 and f['ac']['patched']==5904
    assert f['weather']['spill']['neg_pos_tie']==[20,30,0] and f['weather']['carbon_down_spill_up']==29
    close(f['weather']['spill']['mean'],-.2517243967)
    close(f['units']['proxy_mwh'],.03539991714)
    assert f['bus8_gain']==448 and len(rows('dispatch_checks.csv'))==502
    for c,d0,d1 in [('regular',-3.069228,.000067),('congested',-2.986867,.614549),('p80_l100',10.321333,8.042643),('p80_l80',-21.585399,-21.854401)]:
        a={r['arm']:r for r in rows('dispatch_checks.csv') if r['case']==c}
        for key,v in [('spill',d0),('bus8_spill',d1)]:
            close(float(a['S4'][key])-float(a['S0'][key]),v)
    gates=[r for r in rows('service_gates.csv') if float(r['minimum_saving_MWh'])==1e-6]
    assert [int(r['union']) for r in gates]==[27,13,10,4,10,3]
    assert all(r['S2']==r['union'] and r['S4']=='0' for r in gates if r['wait_h']=='1')
    p=[r for r in rows('probe_jobs.csv') if r['group']=='weather' and r['treatment']=='S4']
    assert [r['independently_complete'] for r in p]==['29','28','29'] and all(r['reported']=='30' for r in p)
    assert [r['project_audit']=='passed' for r in p]==[False,True,False]
    x=rows('first_candidates.csv')
    assert len(x)==96 and all(r['branches_bad']=='14' and int(r['v_bad'])==0 and float(r['max_day_reproduction_error'])<1e-6 for r in x)
    z=[r for r in rows('replay39.csv') if r['case']=='stress']
    assert len(z)==144 and [sum(float(r[k])>1e-5 for r in z) for k in ['p_excess','q_excess']]==[35,16]
    s=js('supplement.json')
    assert s['scale']['before']==15 and sum(s['scale']['after'].values())==35 and s['weather_cef']['original_nonzero']==1139
    assert max(s['example']['errors'].values())<1e-6
    print('Review snapshot verified. Original paper files:',len(m),'Source fingerprints:',len(sources))
if __name__=='__main__':run()

