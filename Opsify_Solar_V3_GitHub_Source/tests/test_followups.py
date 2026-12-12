"""V2.3 regression tests: contextual slot updates and incomplete temporal expressions."""
import pytest
from past_agent.dialogue import prepare, Clarification
from past_agent.memory import Memory
from past_agent.agent import Agent
from past_agent.scope import resolve
from test_core import SITES, FakeDB, FakeModel, action
from test_dialogue import turn, clarify


def seed_range(m,plot='B',start='2026-08-24',end='2026-08-28',intent='stoppages'):
    t=m.new('u');q=f'Fermi a Ramacca PLOT {plot} dal {start} al {end}'
    s=resolve(q,{'intent':intent},SITES,{})
    m.save('u',t,q,{'status':'ok','scope':s,'answer':'test','evidence':[{'id':'E1','tool':'stoppages','source':'test'}]})
    return t


@pytest.mark.parametrize('q,start,end',[
    ('e dal 20 agosto invece?','2026-08-20','2026-08-28'),
    ('dal 20 agosto','2026-08-20','2026-08-28'),
    ('e dal 20 agosto 2026 invece?','2026-08-20','2026-08-28'),
    ('e fino al 31 agosto?','2026-08-24','2026-08-31'),
    ('dal 20 invece?','2026-08-20','2026-08-28'),
    ('fino al 31','2026-08-24','2026-08-31'),
    ('e dal 1 al 7 luglio?','2026-07-01','2026-07-07'),
    ('e il 20 agosto?','2026-08-20','2026-08-20'),
    ('e agosto invece?','2026-08-01','2026-08-31'),
])
def test_date_edits(tmp_path,q,start,end):
    m=Memory(str(tmp_path/'m.db'));t=seed_range(m)
    s,_,_=turn(m,t,q)
    assert (s['plant'],s['plot'],s['start'],s['end'],s['intent'])==('Ramacca','PLOT B',start,end,'stoppages')
    assert s['memory_used']


@pytest.mark.parametrize('q',['e invece in plot B?','e invece nel plot B?','Plot B','invece plot B','B','e per il plot B?','e invece a Ramacca plot B?'])
def test_plot_edits(tmp_path,q):
    m=Memory(str(tmp_path/'m.db'));t=seed_range(m,'A',intent='productivity')
    s,_,_=turn(m,t,q)
    assert (s['plot'],s['start'],s['end'],s['intent'])==('PLOT B','2026-08-24','2026-08-28','productivity')
    assert s['memory_used']


def test_exact_second_screenshot(tmp_path):
    path=str(tmp_path/'m.db');m=Memory(path);t=m.new('u')
    r=clarify(m,t,'cosa è successo a ramacca plot b dal 24 al 28 agosto quante chiusure ci sono state?')
    assert 'anno' in str(r) and r.pending['temporal']['parts'][0]['day']==24
    m=Memory(path)
    s,q,_=turn(m,t,'2026')
    assert (s['plant'],s['plot'],s['start'],s['end'],s['intent'])==('Ramacca','PLOT B','2026-08-24','2026-08-28','stoppages')
    assert 'quante chiusure' in q


@pytest.mark.parametrize('initial,expected',[
    ('Fermi Ramacca PLOT B dal 24 agosto al 4 settembre',('2026-08-24','2026-09-04')),
    ('Fermi Ramacca PLOT B il 24 agosto',('2026-08-24','2026-08-24')),
    ('Fermi Ramacca PLOT B agosto',('2026-08-01','2026-08-31')),
])
def test_year_completion(tmp_path,initial,expected):
    m=Memory(str(tmp_path/'m.db'));t=m.new('u');clarify(m,t,initial)
    s,_,_=turn(m,t,'2026');assert (s['start'],s['end'])==expected


def test_legacy_draft(tmp_path):
    m=Memory(str(tmp_path/'m.db'));t=m.new('u');q='Cosa è successo a Ramacca PLOT B dal 24 al 28 agosto?'
    m.save('u',t,q,{'status':'clarification','answer':'Periodo?','pending_scope':{'request':q,'slots':{'plant':'Ramacca','plot':'PLOT B','intent':'overview'},'missing':['start','end']}})
    s,_,_=turn(m,t,'2026');assert (s['start'],s['end'])==('2026-08-24','2026-08-28')


def test_year_before_month(tmp_path):
    m=Memory(str(tmp_path/'m.db'));t=m.new('u');clarify(m,t,'Fermi Ramacca PLOT B');clarify(m,t,'2026')
    s,_,_=turn(m,t,'dal 24 al 28 agosto');assert (s['start'],s['end'])==('2026-08-24','2026-08-28')


def test_new_chat_no_silent_inheritance(tmp_path):
    m=Memory(str(tmp_path/'m.db'));seed_range(m);t=m.new('u')
    with pytest.raises(Clarification):turn(m,t,'e invece in plot A?')
    with pytest.raises(Clarification,match='anno'):turn(m,t,'Fermi Ramacca PLOT B dal 24 al 28 agosto')


def test_new_open_interval_asks_end_only(tmp_path):
    m=Memory(str(tmp_path/'m.db'));t=m.new('u');r=clarify(m,t,'Fermi Ramacca PLOT B dal 20 agosto 2026')
    assert r.pending['missing']==['end'] and r.pending['slots']['start']=='2026-08-20'
    s,_,_=turn(m,t,'fino al 28 agosto');assert (s['start'],s['end'])==('2026-08-20','2026-08-28')


def test_inverted_followup_asks_only_end(tmp_path):
    m=Memory(str(tmp_path/'m.db'));t=seed_range(m);r=clarify(m,t,'e dal 30 agosto?')
    assert r.pending['missing']==['end'] and r.pending['slots']['start']=='2026-08-30'
    s,_,_=turn(m,t,'4 settembre');assert (s['start'],s['end'])==('2026-08-30','2026-09-04')


def test_cross_year_requires_year(tmp_path):
    m=Memory(str(tmp_path/'m.db'));t=seed_range(m,start='2025-12-29',end='2026-01-04');r=clarify(m,t,'e dal 20 dicembre?')
    assert 'anno' in str(r)
    s,_,_=turn(m,t,'2025');assert (s['start'],s['end'])==('2025-12-20','2026-01-04')


def test_new_intent_same_scope(tmp_path):
    m=Memory(str(tmp_path/'m.db'));t=seed_range(m)
    s,_,_=turn(m,t,'quali erano i ritardi?');assert (s['start'],s['end'],s['intent'])==('2026-08-24','2026-08-28','delay')
    s,_,_=turn(m,t,'e i ritardi al 20 agosto?');assert (s['start'],s['end'],s['intent'])==('2026-08-20','2026-08-20','delay')


def test_invalid_date_not_inherited(tmp_path):
    m=Memory(str(tmp_path/'m.db'));t=seed_range(m)
    with pytest.raises(Clarification,match='non è valida'):turn(m,t,'e dal 31 febbraio?')


def test_comparison_two_natural_ranges():
    s,_,_=prepare('Confronta Ramacca PLOT B dal 20 al 24 luglio 2026 con il periodo dal 13 al 17 luglio 2026',SITES,{},[])
    assert (s['start'],s['end'],s['compare_start'],s['compare_end'])==('2026-07-20','2026-07-24','2026-07-13','2026-07-17')


def test_agent_sql_scope_on_followup(tmp_path):
    m=Memory(str(tmp_path/'m.db'));t=seed_range(m)
    model=FakeModel([dict(intent='overview',plot='PLOT A',start='2025-01-01'),action('stoppages'),action('finish'),dict(highlights=[],extracted_events=[])])
    r=Agent(FakeDB(),model,m).answer('u',t,'e dal 20 agosto invece?')
    assert r['status']=='ok' and r['scope']['start']=='2026-08-20' and r['scope']['end']=='2026-08-28' and r['scope']['plot']=='PLOT B'
    assert any(e['tool']=='stoppages' for e in r['evidence']) and r['model_decisions']>0 and not r['fallback_used']
    assert tuple(r['evidence'][0]['queries'][0]['params'][:4])==('2026-08-20','2026-08-28',1,2)
    m.save('u',t,'e dal 20 agosto invece?',r)
    model=FakeModel([dict(intent='overview'),action('stoppages'),action('finish'),dict(highlights=[],extracted_events=[])])
    r=Agent(FakeDB(),model,m).answer('u',t,'e invece in plot A?')
    assert r['status']=='ok' and r['scope']['start']=='2026-08-20' and r['scope']['end']=='2026-08-28' and r['scope']['plot']=='PLOT A'
    assert tuple(r['evidence'][0]['queries'][0]['params'][:4])==('2026-08-20','2026-08-28',1,1)
