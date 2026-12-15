from v70_lcc_v4.controlled import Case,make_case,resolve_carbon_plan
from v70_lcc_v4.mechanism_checks import carbon_cfg,experiments
from v70_lcc_v4.corridor_controls import design
import pytest

@pytest.mark.parametrize('mode,system,node',[
    ('SystemOnly',150,0),('NodeOnly',0,150),('NoCharge',0,0),('Both',150,150)])
def test_effective_price_coefficients(mode,system,node):
    cfg,_=make_case('main',Case('regular'))
    c=carbon_cfg(cfg,mode)
    p=resolve_carbon_plan(c,use_carbon=True)
    price=p['carbon_price_cny_per_t']
    system_price=price if p['scope']=='system_plus_dc' else 0
    coefficient=(c['objective']['w_emissions']-cfg['objective']['w_emissions'])/cfg['objective']['w_cost']
    assert system_price+coefficient==pytest.approx(system)
    assert price==node
    assert p['scope']==c['carbon']['scope']
    assert cfg['carbon_scope']=='system_plus_dc'

def test_planned_controls():
    cases={(g,c.name,m) for g,c,m in experiments()}
    assert len(cases)==28
    assert design()==[(6,65.),(9,45.),(13,55.),(19,30.),(20,30.)]
