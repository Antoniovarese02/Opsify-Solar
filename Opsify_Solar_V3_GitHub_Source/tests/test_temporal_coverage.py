"""V2.5: incomplete dates, coverage-based year inference and intent/tool routing."""
import pytest
from past_agent.dialogue import prepare, Clarification
from past_agent.memory import Memory
from past_agent.agent import Agent
from test_core import SITES, FakeDB, FakeModel, action
from test_dialogue import turn, clarify

@pytest.mark.parametrize('wording',[
    'Cosa è successo a Sorbolo dal 12 al 23 del 2026 ottobre?',
    'Cosa è successo a Sorbolo dal 12 al 23 ottobre?',
    'Cosa è successo a Sorbolo dal 12 al 23 di ottobre 2026?',
    'Cosa è successo a Sorbolo dal 12 al 23 ottobre 2026?',
])
def test_exact_interval_variants(wording):
    s,_,_=prepare(wording,SITES,{},[])
    assert (s['plant'],s['plot'],s['start'],s['end'],s['intent'])==('SORBOLO 2 BESS','PV PLANT','2026-10-12','2026-10-23','overview')

@pytest.mark.parametrize('reply',['ottobre','2026 ottobre','ottobre 2026','dal 12 al 23 del 2026 ottobre'])
def test_exact_screenshot_multiturn(tmp_path,reply):
    m=Memory(str(tmp_path/'m.db'));t=m.new('u')
    err=clarify(m,t,'Senti mi dici cosa è successo a Sorbolo dal 12 al 23')
    assert err.pending['missing']==['month']
    assert [p['day'] for p in err.pending['temporal']['parts']]==[12,23]
    assert '12' in str(err) and '23' in str(err) and '2026' in str(err)
    s,q,_=turn(m,t,reply)
    assert (s['start'],s['end'],s['intent'])==('2026-10-12','2026-10-23','overview')
    assert 'cosa è successo' in q

def test_ramacca_partial_three_turns(tmp_path):
    m=Memory(str(tmp_path/'m.db'));t=m.new('u')
    err=clarify(m,t,'Fermi Ramacca plot B dal 12 al 23')
    assert set(err.pending['missing'])=={'month','year'}
    err=clarify(m,t,'ottobre')
    assert 'anno' in str(err) and [p['day'] for p in err.pending['temporal']['parts']]==[12,23]
    s,_,_=turn(m,t,'ho detto 2026');assert (s['start'],s['end'])==('2026-10-12','2026-10-23')

def test_ramacca_year_then_month(tmp_path):
    m=Memory(str(tmp_path/'m.db'));t=m.new('u');clarify(m,t,'Fermi Ramacca plot B dal 12 al 23')
    err=clarify(m,t,'2026');assert err.pending['missing']==['month']
    s,_,_=turn(m,t,'ottobre');assert (s['start'],s['end'])==('2026-10-12','2026-10-23')

@pytest.mark.parametrize('wording,expected',[
    ('Fermi Sorbolo il 12 ottobre',('2026-10-12','2026-10-12')),
    ('Fermi Sorbolo dal 12 al 23 ottobre 2025',('2025-10-12','2025-10-23')),
    ('Fermi Sorbolo ottobre',('2026-10-01','2026-10-31')),
    ('Fermi Sorbolo dal 10 al 25 ottobre',('2026-10-10','2026-10-25')),
])
def test_coverage_year_does_not_clip_or_override(wording,expected):
    s,_,_=prepare(wording,SITES,{},[])
    assert (s['start'],s['end'])==expected

def test_explicit_year_overrides_inferred_pending(tmp_path):
    m=Memory(str(tmp_path/'m.db'));t=m.new('u');clarify(m,t,'Fermi Sorbolo dal 12 al 23')
    s,_,_=turn(m,t,'ottobre 2025');assert (s['start'],s['end'])==('2025-10-12','2025-10-23')

def test_unknown_year_not_inferred_for_multi_year():
    with pytest.raises(Clarification,match='anno'):
        prepare('Fermi Ramacca PLOT B dal 12 al 23 ottobre',SITES,{},[])

def test_catalog_not_hardcoded_to_sorbolo():
    sites=[{**r,'first_day':'2027-10-12','last_day':'2027-10-23'} if r['plant_id']==2 else r for r in SITES]
    s,_,_=prepare('Fermi Sorbolo dal 12 al 23 ottobre',sites,{},[])
    assert s['start']=='2027-10-12' and s['end']=='2027-10-23'

def test_overview_rejects_spurious_wbs_and_keeps_model_control(tmp_path):
    m=Memory(str(tmp_path/'m.db'));t=m.new('u');clarify(m,t,'Senti mi dici cosa è successo a Sorbolo dal 12 al 23')
    model=FakeModel([dict(intent='search',activity='ottobre',start='2026-10-01',end='2026-10-31'),dict(action='search_activities',node_id=None,query='ottobre'),action('stoppages'),action('daily_status'),action('finish'),dict(highlights=[],extracted_events=[])])
    r=Agent(FakeDB(),model,m).answer('u',t,'dal 12 al 23 del 2026 ottobre')
    assert r['status']=='ok' and r['scope']['intent']=='overview' and r['scope']['activity'] is None
    assert [e['tool'] for e in r['evidence']]==['stoppages','daily_status']
    assert tuple(r['evidence'][0]['queries'][0]['params'][:4])==('2026-10-12','2026-10-23',2,1)
    assert r['model_decisions']>0 and not r['fallback_used']
    assert 'numero dell’attività' not in r['answer']

def test_overview_requires_substantive_evidence(tmp_path):
    m=Memory(str(tmp_path/'m.db'));t=m.new('u')
    model=FakeModel([dict(intent='search',activity='Sorbolo'),action('coverage'),action('finish'),action('finish'),dict(highlights=[],extracted_events=[])])
    r=Agent(FakeDB(),model,m,max_steps=3).answer('u',t,'Cosa è successo a Sorbolo dal 12 al 23 ottobre?')
    assert r['status']=='ok' and r['fallback_used'] and any(e['tool']=='stoppages' for e in r['evidence'])

def test_explicit_activity_search_still_enabled(tmp_path):
    m=Memory(str(tmp_path/'m.db'));t=m.new('u')
    model=FakeModel([dict(intent='search',activity=None),dict(action='search_activities',node_id=None,query='Tracker'),action('finish'),dict(highlights=[],extracted_events=[])])
    r=Agent(FakeDB(),model,m).answer('u',t,'Cerca la lavorazione Tracker a Sorbolo')
    assert r['status']=='ok' and r['evidence'][0]['tool']=='search_activities'

@pytest.mark.parametrize('wording',[
    'Fermi Ramacca plot B dal 12 al 23 ottobre del 2026',
    'Fermi Ramacca plot B dal 12 al 23 ottobre, anno 2026',
    'Fermi Ramacca plot B dal 12 al 23 di ottobre del 2026',
])
def test_year_connectors(wording):
    s,_,_=prepare(wording,SITES,{},[])
    assert (s['start'],s['end'])==('2026-10-12','2026-10-23')


def test_perimeter_not_activity(tmp_path):
    m=Memory(str(tmp_path/'m.db'));t=m.new('u')
    model=FakeModel([dict(intent='stoppages',activity='ottobre 2026'),action('stoppages'),action('finish'),dict(highlights=[],extracted_events=[])])
    r=Agent(FakeDB(),model,m).answer('u',t,'Fermi Sorbolo dal 12 al 23 ottobre 2026')
    assert r['status']=='ok' and r['scope']['activity'] is None
