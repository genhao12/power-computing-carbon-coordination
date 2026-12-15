"""Check supplemental records with the independent job and AC accounting code."""
from collections import Counter
from pathlib import Path
import json
from .controlled import OUT, experiment_matrix, fingerprint, fixed_reference, make_case
from .accept_rectified import read, flag, equal, require, job_check, replay_hour, sites_check, export
from .forecast_sensitivity import scenario
from .run_controlled import protocol_hash
from .mechanism_checks import experiments
from .corridor_controls import design

S=OUT/'sensitivity'
def main():
    cases={c.name:(g,c) for g,c,_ in experiment_matrix()}
    evidence=[]
    records=read(S/'service_power_hourly.csv')
    for kind,n in [('controls',28),('restore_arms',10),('forecast',16),('service_arms',20)]:
        rows=read(S/(kind+'.csv'))
        require(len(rows)==n,kind+' size')
        keys={(r['case'],r['treatment'],r.get('delay_slots','')) for r in rows}
        require(len(keys)==n,'duplicate control')
        if kind=='controls':
            require(keys=={(c.name,m,'') for g,c,m in experiments()},'wrong study cases')
            require(len({r['protocol'] for r in rows})==1,'stale mechanism protocols')
        for r in rows:
            c,m=r['case'],r['treatment']
            mode=m
            if kind=='forecast':
                _,sc=scenario(r['date'],int(r['error_seed']),S/'forecast_tasks.csv')
                root=S/'forecast'/c/m
                ac=read(root/'ac.csv')
            else:
                g,case=cases['p80_l80' if kind=='restore_arms' else c]
                cfg,sc=make_case(g,case)
                if kind=='restore_arms':
                    i=int(r['branch'])
                    sc.net.rate[i-1]=dict(design())[i]
                    root=S/'restore'/str(i)/m
                    ac=read(root/'power_hourly.csv')
                elif kind=='controls':
                    root=S/'controls'/c/m
                    ac=read(root/'power_hourly.csv')
                    mode='S0' if m in ('StorageS0','FixedJobs') else 'S4'
                    if m=='EqualHours':
                        equal(r['da_capacity_total_server_h'],r['reference_hours'],'server limit')
                    if m=='NodeOnly':
                        require(r['carbon_scope']=='dc_only','wrong node price')
                    if m.startswith('Storage'):
                        require(float(r['storage_overlap_mw'])<=1e-6 and float(r['terminal_soc_error'])<=1e-5,'storage sensitivity')
                else:
                    root=OUT/Path(r['source'].replace(chr(92),'/'))
                    ac=[z for z in records if (z['case'],z['treatment'],z['delay_slots'])==(c,m,r['delay_slots'])]
                    if r['delay_slots']=='1':
                        require(float(r['same_slot'])==0,'same hour start')
            require(r['input_hash']==fingerprint(sc),f'{kind}/{c}/{m} differing input')
            require(flag(r['eligible']) and len(ac)==24,'incomplete supplemental cell')
            d=read(root/'dispatch.csv')
            s=read(root/'slots.csv')
            require(len(s)==len(d)==24,'incomplete execution')
            jobs,x,moves,links=job_check(read(root/'tasks.csv'),read(root/'execution.csv'),sc.tasks,
                                         mode,sc.n_sites,profile=fixed_reference(sc)[0] if mode in ('S0','S2') else None)
            require(jobs['complete_jobs']==jobs['jobs']==30,'incomplete delivery')
            costs,both=sites_check(sc,d,s,jobs,x,moves,links,True)
            if m.startswith('Storage'):
                require(not both,'simultaneous storage')
            prev=None
            total=Counter()
            for i,entry in enumerate(ac):
                require(int(entry['slot'])==i and flag(entry['recovered']),'bad hour')
                prev,values,_=replay_hour(sc,s[i],d[i],entry,prev)
                total.update(values)
            for k in ('emissions_t','generation_cost_cny','curtailment_mwh','dc_energy_mwh'):
                equal(total[k],r[k],k)
            equal(total['green_mwh'],r['dc_green_energy_mwh'],'green DC')
            equal(total['dc_carbon_t'],r['dc_carbon_responsibility_t'],'DC carbon')
            equal(sum(costs.values())+total['generation_cost_cny'],r['total_cost_cny'],'cost')
            evidence.append(dict(group=kind,case=c,treatment=m,delay=r.get('delay_slots',''),
                                 jobs=jobs['complete_jobs'],hours=len(ac),storage_dual=both,
                                 shared_primary=int(kind=='service_arms' and S not in root.parents)))
    unique=[v for v in evidence if not v['shared_primary']]
    require(len(unique)==66,'unexpected supplemental count')
    dest=OUT/'acceptance'
    dest.mkdir(exist_ok=True)
    export(dest/'sensitivity_cells.csv',evidence)
    summary=dict(verified=True,protocol=protocol_hash(),new_runs=len(unique),replayed_controls=len(evidence)-len(unique),
                 hours=sum(v['hours'] for v in unique),jobs=sum(v['jobs'] for v in unique))
    (dest/'sensitivity.json').write_text(json.dumps(summary,indent=2),encoding='utf-8')
    print(summary)

if __name__=='__main__':
    main()
