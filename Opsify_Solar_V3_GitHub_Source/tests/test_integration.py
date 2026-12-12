"""Run inside Docker against restored PostgreSQL. Separate, opt-in from unit tests."""
import os
import pytest
import json
from pathlib import Path
import sys
from past_agent.db import Database
from past_agent.scope import catalog,resolve
from past_agent.tools import Tools

pytestmark=pytest.mark.skipif(os.getenv('RUN_DB_TESTS')!='1',reason='Set RUN_DB_TESTS=1 against restored PostgreSQL')

@pytest.fixture(scope='module')
def db():return Database()

@pytest.fixture(scope='module')
def sites(db):return catalog(db)


def test_restore_and_readonly(db,sites):
    assert len([r for r in sites if r['plant_id'] in (1,2)])==5
    assert db.query('SELECT count(*) n FROM public.wbs_daily_quantities WHERE plant_id IN (1,2)')[0]['n']==30585
    assert db.query('SELECT count(*) n FROM public.wbs_curves WHERE plant_id IN (1,2)')[0]['n']==229333
    assert db.query('SELECT count(*) n FROM bi.mv_wbs_curves_latest WHERE plant_id IN (1,2)')[0]['n']==229240
    assert db.query("SELECT current_setting('transaction_read_only') ro")[0]['ro']=='on'
    with pytest.raises(Exception):db.query('DELETE FROM public.wbs_daily_quantities WHERE false RETURNING node_id')


def test_tracker_known(db,sites):
    s=resolve('Quantità nodo 49 Ramacca PLOT B 2026-09-04',{},sites,{})
    ev=Tools(db,None,None,False).run('productivity',s)
    assert ev['stats'][0]['total']==30


def test_closure_and_missing(db,sites):
    s=resolve('Fermi Ramacca PLOT A 2026-09-04',{},sites,{})
    ev=Tools(db,None,None,False).run('stoppages',s)
    assert ev['counts']=={'conventional':1}
    s=resolve('Fermi Sorbolo 2026-10-11',{},sites,{})
    ev=Tools(db,None,None,False).run('stoppages',s)
    assert ev['counts']=={'missing':1}


def test_all_tools_and_golds(db,sites):
    evaluation=Path(__file__).resolve().parents[1]/'evaluation'
    sys.path.insert(0,str(evaluation));from gold import get_gold,score_fact
    cases=json.loads((evaluation/'benchmark.json').read_text())
    frozen={r['id']:r['gold'] for r in json.loads((evaluation/'gold_snapshot.json').read_text())['gold']}
    for c in cases:
        s=c['expected_scope'];name=c['expected_tool']
        if not s or not name:continue
        site=next(r for r in sites if r['plant_name']==s['plant'] and r['plot_name']==s['plot'])
        scope={**s, 'plant_id':site['plant_id'],'plot_id':site['plot_id'],'aggregate':site['aggregate'],'coverage_start':site['first_day'] or site['first_actual'],'coverage_end':site['last_day'] or site['last_actual']}
        ev=Tools(db,None,None,False).run(name,scope)
        assert score_fact(name,ev,get_gold(db,c),s),c['id']+' disagrees with PostgreSQL reference'
        assert score_fact(name,ev,frozen[c['id']],s),c['id']+' disagrees with offline snapshot gold'
    s=resolve('Ramacca PLOT B 2026-09-04',{},sites,{})
    assert Tools(db,None,None,False).run('search_activities',s,query='monitoring system trackers')['rows']
    assert Tools(db,None,None,False).run('coverage',s)['rows']

@pytest.mark.skipif(os.getenv('RUN_MODEL_TESTS')!='1',reason='Set RUN_MODEL_TESTS=1 for actual Ollama smoke')
def test_real_model_end_to_end(db,tmp_path):
    from past_agent.model import Model
    from past_agent.memory import Memory
    from past_agent.agent import Agent
    m=Memory(str(tmp_path/'m.db'));t=m.new('smoke');model=Model()
    r=Agent(db,model,m).answer('smoke',t,'Mostrami i fermi a Ramacca PLOT A il 2026-09-04.')
    assert r['status']=='ok' and any(e['tool']=='stoppages' for e in r['evidence'])
    assert model.calls>0
    assert not any(t.get('stage')=='slot_extraction' and t.get('status')=='fallback' for t in r['trace']),r['trace']
