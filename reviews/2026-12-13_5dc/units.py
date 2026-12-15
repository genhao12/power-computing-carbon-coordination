"""Unit audit and a constructive capacity-only test, without changing any project input."""
from pathlib import Path
import numpy as np,pandas as pd,json
H=Path(__file__).resolve().parent
R=H.parents[1]
P=R/'paper_5dc_controlled/tables'
s=pd.read_csv(P/'summary.csv')
out=R/'results/controlled_5dc'
u=pd.read_csv(R/'data_processed/alibaba_v2020_24h.csv')
u['from_watts_wh']=u.gpu_h*u.gpu_power_w
u['from_watts_mwh']=u.from_watts_wh/1e6
u['ratio']=u.energy_mwh/u.from_watts_mwh
assert np.allclose(u.ratio,1000) and u.task_id.is_unique
u[['task_id','gpu_h','gpu_power_w','energy_mwh','from_watts_wh','from_watts_mwh','ratio']].to_csv(H/'gpu_units.csv',index=False)
energy=u.set_index('task_id').from_watts_mwh
records=[]
for (g,c),z in s[s.group.isin(['weather','scale'])].groupby(['group','case']):
    inputs=json.loads((out/g/c/'S0/input.json').read_text(encoding='utf-8-sig'))
    dose=float(z.scale.iloc[0])
    assert set(energy.index)=={r['task_id'] for r in inputs['tasks']}
    use=np.array(inputs['interactive'],float)
    before=0
    for r in inputs['tasks']:
        e=energy[r['task_id']]*dose
        before+=r['energy_mwh']
        assert abs(r['energy_mwh']-1000*e)<1e-8
        a,d=r['arrival'],r['deadline']
        use[r['origin_site'],a:d+1]+=e/(d+1-a)
    assert (abs(z.requested_mwh-before)<1e-7).all()
    rate=np.array([i['p_load_kw_per_server']/1000 for i in inputs['sites']])[:,None]
    room=rate*np.array([i['s_max'] for i in inputs['sites']])[:,None]-use
    minimum=np.array([i['s_min'] for i in inputs['sites']])[:,None]
    hours=6*np.maximum(minimum,np.ceil((use/rate).reshape(5,4,6).max(axis=2)-1e-8)).sum()
    records.append(dict(group=g,case=c,scale=dose,executed=len(z[z.status=='executed']),missing=len(z[z.status!='executed']),
                        input_mwh=before,from_watts_mwh=energy.sum()*dose,peak_min_room_mwh=room.min(),
                        flat_capacity_feasible=room.min()>=-1e-8,flat_server_hours=hours))
b=pd.DataFrame(records)
b.to_csv(H/'affected_inputs.csv',index=False)
print(len(u),energy.sum(),u.energy_mwh.sum(),u.energy_mwh.nlargest(3).sum()/u.energy_mwh.sum())
print(b.groupby('group').agg({'executed':'sum','missing':'sum','peak_min_room_mwh':'min','flat_capacity_feasible':'sum','flat_server_hours':'max'}).to_string())
print(b[b.case.isin(['p80_k4','2023-04-10'])].to_string(index=False))
