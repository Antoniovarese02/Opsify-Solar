"""Regression tests for consented memory, clarification, and deletion."""
import json
from pathlib import Path
import pytest
from fastapi.testclient import TestClient
from past_agent.dialogue import prepare, Clarification
from past_agent.scope import resolve
from past_agent.memory import Memory
from past_agent.agent import Agent, REQUIRED
from past_agent import api
from test_core import SITES, FakeDB, FakeModel, action


def seed(m,plant='Ramacca PLOT A',day='2026-08-24',user='u'):
    t=m.new(user);s=resolve(plant+' '+day,{},SITES,{})
    m.save(user,t,'Fermi '+plant,{'status':'ok','scope':s,'evidence':[{'id':'E1','tool':'stoppages','source':'test'}],'answer':'test'})
    return t


def turn(m,t,q):return prepare(q,SITES,m.context('u',t),m.history('u',t))


def clarify(m,t,q):
    with pytest.raises(Clarification) as info:turn(m,t,q)
    m.save('u',t,q,{'status':'clarification','answer':str(info.value),'pending_scope':info.value.pending,'evidence':[]})
    return info.value


def test_exact_reported_bug(tmp_path):
    m=Memory(str(tmp_path/'m.db'));seed(m);t=m.new('u')
    model=FakeModel([dict(plant='Ramacca',plot='PLOT A',start='2026-08-24',end='2026-08-28',use_memory=True)])
    r=Agent(FakeDB(),model,m).answer('u',t,'Senti mi dici cosa è successo a Ramacca?')
    assert r['status']=='clarification' and not r['evidence'] and r['scope'] is None
    assert 'PLOT A' in r['answer'] and 'PLOT B' in r['answer'] and 'periodo' in r['answer'] and model.calls==0
    assert r['pending_scope']['slots']=={'intent':'overview','plant':'Ramacca'}


def test_pending_persists(tmp_path):
    path=str(tmp_path/'m.db');m=Memory(path);seed(m);t=m.new('u');clarify(m,t,'Cosa è successo a Ramacca?')
    m=Memory(path);assert 'periodo' in str(clarify(m,t,'B'))
    s,q,selected=turn(m,t,'luglio 2026')
    assert (s['plant'],s['plot'],s['start'],s['end'])==('Ramacca','PLOT B','2026-07-01','2026-07-31')
    assert not s['memory_used'] and selected is None and 'Cosa è successo' in q


def test_combined_reply(tmp_path):
    m=Memory(str(tmp_path/'m.db'));t=m.new('u');clarify(m,t,'Quali erano i ritardi a Ramacca?')
    s,_,_=turn(m,t,'PLOT C, dal 24 al 28 agosto 2026')
    assert s['plot']=='PLOT C' and s['intent']=='delay' and s['end']=='2026-08-28'


def test_new_chat_not_inherit_pending(tmp_path):
    m=Memory(str(tmp_path/'m.db'));t=m.new('u');clarify(m,t,'Cosa è successo a Ramacca?')
    err=clarify(m,m.new('u'),'PLOT B');assert 'cantiere' in str(err) and err.pending['slots'].get('plant') is None


def test_new_task_replaces_pending(tmp_path):
    m=Memory(str(tmp_path/'m.db'));t=m.new('u');clarify(m,t,'Quali erano i ritardi a Ramacca?')
    s,_,_=turn(m,t,'Mostrami i fermi a Sorbolo il 12 ottobre 2026')
    assert s['plant']=='SORBOLO 2 BESS' and s['plot']=='PV PLANT' and s['intent']=='stoppages'


def test_same_thread_followup_and_fresh_question(tmp_path):
    m=Memory(str(tmp_path/'m.db'));t=seed(m)
    s,_,_=turn(m,t,'E i ritardi?');assert s['plot']=='PLOT A' and s['intent']=='delay' and s['memory_used']
    with pytest.raises(Clarification):turn(m,t,'Cosa è successo a Ramacca?')


def test_explicit_cross_thread_recall(tmp_path):
    m=Memory(str(tmp_path/'m.db'));seed(m,'Ramacca PLOT B');t=m.new('u')
    s,_,_=turn(m,t,'Confronta quella settimana con la settimana successiva.')
    assert s['plot']=='PLOT B' and s['compare_start']=='2026-08-31' and s['memory_used']


def test_ambiguous_cross_thread(tmp_path):
    m=Memory(str(tmp_path/'m.db'));seed(m);seed(m,'Ramacca PLOT C','2026-08-25');t=m.new('u')
    with pytest.raises(Clarification,match='più analisi'):turn(m,t,'Confronta quella settimana con la settimana successiva.')
    s,_,_=turn(m,t,'Riprendi l’ultima analisi e confronta quella settimana con la settimana successiva.');assert s['plot']=='PLOT C'


def test_missing_period_no_default(tmp_path):
    m=Memory(str(tmp_path/'m.db'));seed(m);t=m.new('u')
    with pytest.raises(Clarification,match='periodo'):turn(m,t,'Fermi Ramacca PLOT B')
    s,_,_=turn(m,t,'Fermi Ramacca PLOT B ultima settimana disponibile')
    assert (s['start'],s['end'],s['intent'])==('2026-08-29','2026-09-04','stoppages')


def test_single_plot(tmp_path):
    m=Memory(str(tmp_path/'m.db'));t=m.new('u');err=clarify(m,t,'Cosa è successo a Sorbolo?')
    assert err.pending['slots']['plot']=='PV PLANT' and err.pending['missing']==['start','end']


def test_pending_comparison(tmp_path):
    m=Memory(str(tmp_path/'m.db'));t=m.new('u');clarify(m,t,'Confronta Ramacca PLOT B dal 24 al 28 agosto 2026')
    s,_,_=turn(m,t,'dal 31 agosto 2026 al 4 settembre 2026')
    assert (s['start'],s['end'],s['compare_start'],s['compare_end'])==('2026-08-24','2026-08-28','2026-08-31','2026-09-04')


def test_model_cannot_override_scope(tmp_path):
    m=Memory(str(tmp_path/'m.db'));t=m.new('u')
    model=FakeModel([dict(intent='stoppages',plant='Sorbolo',plot='PLOT A',start='2026-01-01',end='2026-01-02',use_memory=True,node_id=999),action('stoppages'),action('finish'),dict(highlights=[],extracted_events=[])])
    r=Agent(FakeDB(),model,m).answer('u',t,'Fermi a Ramacca PLOT B il 24 agosto 2026')
    assert r['status']=='ok' and r['scope']['plot']=='PLOT B' and r['scope']['start']=='2026-08-24' and r['scope']['node_id'] is None and not r['scope']['memory_used']


def test_delete_owned_and_rebuild_profile(tmp_path):
    m=Memory(str(tmp_path/'m.db'));a=seed(m);b=seed(m,'Ramacca PLOT C','2026-08-25');other=seed(m,user='other')
    with pytest.raises(ValueError):m.delete('u',other)
    m.delete('u',b);assert not m.owns('u',b) and m.owns('u',a) and m.owns('other',other)
    with m.connect() as c:
        assert c.execute('SELECT count(*) FROM messages WHERE thread_id=?',(b,)).fetchone()[0]==0
        assert c.execute('SELECT count(*) FROM episodes WHERE thread_id=?',(b,)).fetchone()[0]==0
    m=Memory(str(tmp_path/'m.db'));t=m.new('u');assert m.context('u',t)['profile']['plot']=='PLOT A'
    assert len(m.context('u',t)['episodes'])==1
    m.delete('u',a);assert m.context('u',t)['profile']=={} and m.context('u',t)['episodes']==[]
    with pytest.raises(Clarification):turn(m,t,'Riprendi l’ultima analisi')


def test_api_deletion(tmp_path,monkeypatch):
    m=Memory(str(tmp_path/'m.db'));a=seed(m);other=seed(m,user='other');monkeypatch.setattr(api,'memory',lambda:m)
    c=TestClient(api.app);assert c.delete('/threads/u/'+other).status_code==404
    assert c.delete('/threads/u/'+a).json()=={'status':'ok'}
    assert c.get('/threads/u/'+a).status_code==404 and c.get('/threads/u').json()==[] and m.owns('other',other)


def test_original_benchmark_scope_gate():
    cases=json.loads((Path(__file__).resolve().parents[1]/'evaluation'/'benchmark.json').read_text())
    for c in cases:
        if c['setup'] or c['expected_status']!='ok':continue
        scope,_,_=prepare(c['question'],SITES,{},[])
        assert all(scope.get(k)==v for k,v in c['expected_scope'].items()),c['id']
        assert REQUIRED.get(scope['intent'])==c['expected_tool'],c['id']


def test_full_agent_clarification_then_analysis(tmp_path):
    m=Memory(str(tmp_path/'m.db'));seed(m);t=m.new('u')
    r=Agent(FakeDB(),FakeModel([]),m).answer('u',t,'Mostrami i fermi a Ramacca')
    assert r['status']=='clarification';m.save('u',t,'Mostrami i fermi a Ramacca',r)
    model=FakeModel([dict(intent='stoppages',plot='PLOT A'),action('stoppages'),action('finish'),dict(highlights=[],extracted_events=[])])
    r=Agent(FakeDB(),model,m).answer('u',t,'PLOT B, 24 agosto 2026')
    assert r['status']=='ok' and r['scope']['plot']=='PLOT B' and r['scope']['start']=='2026-08-24' and not r['scope']['memory_used']


def test_date_range_with_shared_year():
    s,_,_=prepare('Fermi Ramacca PLOT B dal 24 agosto al 4 settembre 2026',SITES,{},[])
    assert (s['start'],s['end'])==('2026-08-24','2026-09-04')


def test_incomplete_month_reuses_only_confirmed_year(tmp_path):
    m=Memory(str(tmp_path/'m.db'));t=seed(m)
    s,_,_=turn(m,t,'E i ritardi a luglio?')
    assert (s['start'],s['end'],s['intent'])==('2026-07-01','2026-07-31','delay')
