"""V2.4: broad work reports; quantities and historical delay status stay grounded."""
from collections import Counter
from past_agent.agent import Agent
from past_agent.memory import Memory
from past_agent.presentation import render_answer, display_result
from past_agent.scope import infer_intent
from past_agent.tools import PROD_SQL, DELAY_SQL
from test_core import FakeDB, FakeModel, action
from test_followups import seed_range
from pathlib import Path
import sys
import pytest

S={'plant':'Ramacca','plot':'PLOT B','start':'2026-08-20','end':'2026-08-28','coverage_start':'2025-10-13','coverage_end':'2026-09-04','intent':'productivity','plan':'AUTO','node_id':None,'aggregate':False}

def row(node,name,total,unit='unit',positive=1):
    return {'node_id':node,'wbs_path':name,'total':total,'unit_code':unit,'positive_days':positive,'recorded_days':7}

def ev(tool,**kw):
    return {'tool':tool,'rows':[],'events':[],**kw}

def prod(rows):return ev('productivity',stats=rows)

def test_concise_count_and_hide_zero_rows():
    answer=render_answer(S,[prod([row(49,'electrical works || monitoring system trackers - dboxes',82,positive=2),row(50,'Other zero task',0,positive=0)]),ev('delays')])
    assert '**82 unità di lavoro**' in answer and 'D-box' in answer
    assert 'Other zero task' not in answer and 'Media:' not in answer
    assert '1 altra lavorazione' in answer and 'Situazione dei ritardi' in answer


def test_mixed_measures_not_in_total():
    answer=render_answer(S,[prod([row(1,'Tracker',10),row(2,'Cavi',5,'ml'),row(3,'Terreno',8,'ha'),row(4,'Other',7,'???'),row(5,'Piante',3,'trees')])])
    assert '**10 unità di lavoro**' in answer and '33 unità' not in answer
    assert all(x in answer for x in ('Cavi','Terreno','Piante','dati a supporto','non sono incluse nel totale'))
    assert '???' not in answer and '5 m lineari' not in answer and '8 ha' not in answer
    assert 'I ritardi non sono stati verificati' in answer


def test_only_non_countable_is_not_fake_zero_total():
    answer=render_answer(S,[prod([row(1,'Scavi',20,'mc')])])
    assert 'Non è disponibile un totale' in answer and '0 unità di lavoro' not in answer
    assert 'Scavi' in answer


def test_zero_and_missing_are_distinct():
    answer=render_answer(S,[prod([row(1,'A',0,positive=0),row(2,'B',None,positive=0)])])
    assert '1 altra lavorazione presenta' in answer and '1 lavorazione senza misure' in answer
    assert 'quantità positive' in answer and '0 unità di lavoro' not in answer


def test_net_count_includes_corrections():
    answer=render_answer(S,[prod([row(1,'A',10),row(2,'B',-3,positive=0)])])
    assert '**7 unità di lavoro**' in answer and 'rettifiche' in answer


@pytest.mark.parametrize('q',['e quanto lavoro è stato compiuto?','quante unità di lavoro sono state eseguite?','quali attività sono state svolte e quali sono in ritardo?','quanta produzione è stata registrata?'])
def test_work_intent(q):assert infer_intent(q)=='productivity'


class WorkDB(FakeDB):
    def query(self,sql,params=()):
        if sql==PROD_SQL:return [dict(ref_date='2026-08-27',node_id=49,wbs_path='monitoring system trackers - dboxes',unit_code='unit',value=52),dict(ref_date='2026-08-28',node_id=49,wbs_path='monitoring system trackers - dboxes',unit_code='unit',value=30)]
        if sql==DELAY_SQL:return [dict(node_id=49,wbs_path='monitoring system trackers - dboxes',actual=.653465,planned=1.0,reference_start='2026-06-01',reference_end='2026-07-01',completion_date=None,evaluated_on=params[0],reference_curve='PM_PLAN',actual_ref_date=params[0],plan_ref_date=params[0])]
        return super().query(sql,params)


def test_agent_work_followup_acquires_both_tools(tmp_path):
    m=Memory(str(tmp_path/'m.db'));t=seed_range(m,start='2026-08-20',end='2026-08-28')
    model=FakeModel([dict(intent='productivity',activity='lavoro è stato compiuto'),action('productivity'),action('delays'),action('finish'),dict(highlights=[],extracted_events=[])])
    r=Agent(WorkDB(),model,m).answer('u',t,'e quanto lavoro è stato compiuto?')
    assert r['status']=='ok' and not r['fallback_used']
    assert r['required_tools']==['productivity','delays'] and not r['missing_required_tools']
    assert [e['tool'] for e in r['evidence']]==['productivity','delays']
    assert r['scope']['start']=='2026-08-20' and r['scope']['end']=='2026-08-28'
    assert '**82 unità di lavoro**' in r['answer'] and '1 lavorazione ancora in ritardo' in r['answer']


def test_agent_cannot_finish_without_delays(tmp_path):
    m=Memory(str(tmp_path/'m.db'));t=seed_range(m,start='2026-08-20',end='2026-08-28')
    model=FakeModel([dict(intent='productivity'),action('productivity'),action('finish'),dict(highlights=[],extracted_events=[])])
    r=Agent(WorkDB(),model,m,max_steps=2).answer('u',t,'quanto lavoro è stato compiuto?')
    assert r['status']=='ok' and r['fallback_used']
    assert any(x.get('action')=='delays' and x.get('origin')=='fallback' for x in r['trace'])


def test_missing_delay_evidence_visible(tmp_path):
    m=Memory(str(tmp_path/'m.db'));t=seed_range(m,start='2026-08-20',end='2026-08-28')
    model=FakeModel([dict(intent='productivity'),action('productivity'),action('finish'),dict(highlights=[],extracted_events=[])])
    r=Agent(FakeDB(),model,m,max_steps=2).answer('u',t,'quanto lavoro è stato compiuto?')
    assert r['status']=='partial' and 'delays' in r['missing_required_tools']
    assert 'I ritardi non sono stati verificati' in r['answer']


def test_specific_activity_remains_specific():
    text=render_answer({**S,'node_id':49},[prod([row(49,'D-box',30)])])
    assert '**30 unità**' in text and 'Situazione dei ritardi' not in text


def test_saved_report_does_not_invent_new_evidence():
    old={'status':'ok','scope':S,'answer':'old','presentation_version':1,'evidence':[prod([row(49,'D-box',82)])]}
    new=display_result(old)
    assert '**82 unità di lavoro**' in new['answer'] and 'I ritardi non sono stati verificati' in new['answer']
    assert old['answer']=='old' and len(new['evidence'])==1


def test_screenshot_gold_original_dump():
    root=Path(__file__).resolve().parents[1]
    if not (root/'database'/'opsify_solar.dump').exists():
        pytest.skip('Original dump not mounted in backend container')
    sys.path.insert(0,str(root/'evaluation'))
    from offline_snapshot import OfflineDB
    from gold import prod_gold, delay_gold
    db=OfflineDB()
    try:
        quantities=prod_gold(db,1,2,S['start'],S['end'],None)
        delays=delay_gold(db,1,2,S['end'],None,'AUTO')
        names={r['node_id']:r['task_name'] for r in db.query('SELECT n.node_id,t.task_name FROM wbs_nodes n JOIN task_catalog t USING(task_catalog_id)')}
    finally:db.close()
    assert len(quantities)==43 and sum(r['total'] for r in quantities.values() if r['unit_code']=='unit')==82
    assert [r['node_id'] for r in quantities.values() if r['positive_days']]==[49]
    counts=Counter(r['classification'] for r in delays['rows'].values())
    assert counts['IN_CORSO_IN_RITARDO']==1 and counts['DA_INIZIARE_IN_RITARDO']==5 and counts['COMPLETATA_IN_RITARDO']==26
    stats=[{**r,'wbs_path':names[int(n)]} for n,r in quantities.items()]
    delayed=[{**r,'node_id':int(n),'wbs_path':names[int(n)]} for n,r in delays['rows'].items()]
    answer=render_answer(S,[prod(stats),ev('delays',rows=delayed)])
    assert '**82 unità di lavoro**' in answer and '**6 lavorazioni ancora in ritardo**' in answer and '**26 già completate oltre la scadenza**' in answer
    assert '42 altre lavorazioni' in answer and '65,35%' in answer and '100%' in answer
