import json
from datetime import date
import pytest
from past_agent.memory import Memory
from past_agent.scope import resolve,ScopeError,explicit_dates
from past_agent.tools import classify_day,classify_delay,group_events,Tools,DAILY_SQL,PROD_SQL,STATUS_SQL,DELAY_SQL,REGISTRY_SQL
from past_agent.agent import Agent, validated_ids
from past_agent.retrieval import rank

SITES=[dict(plant_id=1,plant_name='Ramacca',plot_id=i,plot_name='PLOT '+p,aggregate=False,first_day='2025-10-13',last_day='2026-09-04',first_actual='2025-10-13',last_actual='2026-09-04') for i,p in enumerate('ABC',1)]
SITES.append(dict(plant_id=1,plant_name='Ramacca',plot_id=4,plot_name='PV PLANT',aggregate=True,first_day=None,last_day=None,first_actual='2025-10-13',last_actual='2026-09-04'))
SITES.append(dict(plant_id=2,plant_name='SORBOLO 2 BESS',plot_id=1,plot_name='PV PLANT',aggregate=False,first_day='2026-10-12',last_day='2026-10-23',first_actual='2026-10-12',last_actual='2026-10-23'))

def day(**kwargs):return dict(ref_date='2026-08-24',measured_rows=2,nonnull_rows=2,zero_rows=2,positive_rows=0,negative_rows=0,notes=None,site_status_name='aperto',reason_name='n/a',**{})|kwargs

@pytest.mark.parametrize('row,label',[(day(notes='Chiusura convenzionale: giornata priva di dati sorgenti'),'conventional'),(day(positive_rows=1,zero_rows=1),'positive'),(day(measured_rows=0,nonnull_rows=0,zero_rows=0),'missing'),(day(nonnull_rows=1,zero_rows=1),'incomplete'),(day(site_status_name='chiuso'),'declared_closed'),(day(),'zero_uncertain'),(day(negative_rows=1,zero_rows=1),'negative')])
def test_day_classes(row,label): assert classify_day(row)==label

@pytest.mark.parametrize('a,p,cutoff,completion,expected',[(0,0,'2026-01-01',None,'DA_INIZIARE'),(0,0.2,'2026-02-01',None,'DA_INIZIARE_IN_RITARDO'),(.2,.3,'2026-02-01',None,'IN_CORSO_IN_RITARDO'),(.5,.3,'2026-02-01',None,'IN_CORSO'),(1,1,'2026-04-01','2026-03-05','COMPLETATA_IN_RITARDO'),(1,1,'2026-02-02','2026-02-02','COMPLETATA'),(None,.3,'2026-02-01',None,'NON_VALUTABILE')])
def test_delay(a,p,cutoff,completion,expected):assert classify_delay(dict(actual=a,planned=p,evaluated_on=cutoff,reference_start='2026-02-01',reference_end='2026-03-01',completion_date=completion))==expected

def test_events():
    rows=[dict(ref_date=f'2026-08-{d}',classification=c) for d,c in [(24,'missing'),(25,'missing'),(26,'positive'),(27,'missing')]]
    assert group_events(rows)==[dict(type='missing',start='2026-08-24',end='2026-08-25',days=2),dict(type='missing',start='2026-08-27',end='2026-08-27',days=1)]

@pytest.mark.parametrize('text,expected',[('luglio 2026',['2026-07-01','2026-07-31']),('dal 24 al 28 agosto 2026',['2026-08-24','2026-08-28']),('4 settembre 2026',['2026-09-04']),('2026-09-04',['2026-09-04']),('04/09/2026',['2026-09-04'])])
def test_dates(text,expected):assert explicit_dates(text)==expected

def test_scope_ambiguity():
    for q in ['Cosa è successo?','Ramacca','Ramacca PLOT D']:
        with pytest.raises(ScopeError):resolve(q,{},SITES,{})

def test_single_plot():
    s=resolve('Sorbolo 2026-10-12',{},SITES,{})
    assert s['plot']=='PV PLANT' and not s['aggregate']

def test_pv_is_aggregate(): assert resolve('Ramacca PV PLANT luglio 2026',{},SITES,{})['aggregate']

def test_memory_week():
    s=resolve('Ramacca PLOT B dal 24 al 28 agosto 2026',{},SITES,{})
    s2=resolve('Confronta quella settimana con la settimana successiva',{},SITES,{'latest':{'scope':s}})
    assert (s2['start'],s2['end'],s2['compare_start'],s2['compare_end'])==('2026-08-24','2026-08-28','2026-08-31','2026-09-04')
    s3=resolve('Sorbolo 2026-10-12',{},SITES,{'latest':{'scope':s}})
    assert s3['plant']=='SORBOLO 2 BESS' and s3['plot']=='PV PLANT'


def test_profile_persists(tmp_path):
    db=tmp_path/'store.db'; m=Memory(str(db)); t=m.new('utente'); t2=m.new('altro')
    s=resolve('Ramacca PLOT B 2026-09-04',{},SITES,{})
    m.save('utente',t,'prima domanda',{'status':'ok','scope':s,'evidence':[{'id':'E1','tool':'stoppages','source':'test'}],'answer':'test'})
    m2=Memory(str(db)); new=m2.new('utente'); assert m2.context('utente',new)['latest']['scope']['plot']=='PLOT B'
    assert m2.context('altro',t2)['latest'] is None
    with pytest.raises(ValueError):m2.history('altro',t)
    assert len(m2.history('utente',t))==2
    m2.reset('utente'); assert m2.threads('utente')==[] and m2.owns('altro',t2)


def test_evidence_guard():assert validated_ids(['E1.1','E9.9','E1.1',2],{'E1.1'},12)==['E1.1']

def test_lexical_retrieval():
    rows=[{'name':'conventional closure'},{'name':'monitoring system trackers'}]
    result,_=rank('monitoring system',rows,lambda r:r['name'],semantic=False)
    assert result[0]['name']=='monitoring system trackers'

class FakeDB:
    def query(self,sql,params=()):
        if 'FROM public.plants p JOIN public.plant_plots' in sql:return SITES
        if sql==DAILY_SQL:return [day(notes='Chiusura convenzionale: giornata priva di dati sorgenti')]
        if sql==STATUS_SQL:return [dict(ref_date='2026-08-24',site_status_name='chiuso',reason_name='n/a',notes='Chiusura convenzionale: giornata priva di dati sorgenti')]
        if sql==PROD_SQL:return [dict(ref_date='2026-08-24',node_id=49,wbs_path='Tracker',unit_code='m',value=5),dict(ref_date='2026-08-25',node_id=50,wbs_path='Cavi',unit_code='kg',value=10)]
        if sql==REGISTRY_SQL:return [dict(node_id=49,wbs_path='Tracker',task_name='Tracker',unit_code='m',is_leaf=True,target=100)]
        raise ValueError('unexpected SQL')

class FakeModel:
    name='fake-test-double'; embedding='fake'; tokens=0; calls=0
    def __init__(self,responses):self.responses=iter(responses)
    def generate(self,*args): self.calls+=1;self.tokens+=10;return next(self.responses)
    def embed(self,texts):return [[1.0,0.0] for _ in texts]

def action(a):return dict(action=a,node_id=None,query=None)

def test_agent_adapts_and_validates(tmp_path):
    m=Memory(str(tmp_path/'m.db')); t=m.new('u')
    model=FakeModel([dict(intent='stoppages'),action('stoppages'),action('daily_status'),action('finish'),dict(highlights=['E1.1','fake-id','E2.1'],extracted_events=['E1.1','fake-id'])])
    out=Agent(FakeDB(),model,m).answer('u',t,'Fermi Ramacca PLOT B 2026-08-24')
    assert out['status']=='ok';assert [e['tool'] for e in out['evidence']]==['stoppages','daily_status']
    assert out['selected_ids']==['E1.1','E2.1'];assert 'fake-id' not in out['answer'];assert not out['fallback_used']
    m.save('u',t,'Fermi Ramacca PLOT B 2026-08-24',out)
    m=Memory(str(tmp_path/'m.db')); t2=m.new('u')
    model2=FakeModel([dict(intent='stoppages',use_memory=True),action('stoppages'),action('finish'),dict(highlights=['E1.1'],extracted_events=['E1.1'])])
    out2=Agent(FakeDB(),model2,m).answer('u',t2,'E in quella stessa giornata? Mostrami i fermi.')
    assert out2['scope']['plot']=='PLOT B';assert out2['scope']['start']=='2026-08-24';assert out2['scope']['memory_used']


def test_fallback_is_flagged(tmp_path):
    m=Memory(str(tmp_path/'m.db')); t=m.new('u'); model=FakeModel([dict(intent='stoppages'),action('finish'),action('finish'),dict(highlights=[],extracted_events=[])])
    r=Agent(FakeDB(),model,m,max_steps=2).answer('u',t,'Fermi Ramacca PLOT B 2026-08-24')
    assert r['fallback_used'];assert r['status']=='ok'


def test_productivity_not_summing_units(tmp_path):
    s=resolve('Ramacca PLOT B 2026-08-24',{},SITES,{})
    r=Tools(FakeDB(),None,None,False).run('productivity',s)
    assert {x['unit_code']:x['total'] for x in r['stats']}=={'m':5,'kg':10}
    assert '15' not in r['summary']


def test_aggregate_refuses_daily():
    s=resolve('Ramacca PV PLANT 2026-09-04',{},SITES,{})
    r=Tools(FakeDB(),None,None).run('stoppages',s)
    assert not r['rows'] and 'aggregato' in r['summary']
