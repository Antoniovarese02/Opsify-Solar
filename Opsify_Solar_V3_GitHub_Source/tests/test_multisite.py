"""Synthetic third site; no modifications to the professor's dataset."""
from copy import deepcopy
from pathlib import Path
import pytest
from fastapi.testclient import TestClient
from past_agent.scope import resolve,ScopeError
from past_agent.dialogue import prepare,Clarification
from past_agent.names import plant_matches,area_matches
from past_agent.memory import Memory
from past_agent.agent import Agent
from past_agent.tools import Tools,DAILY_SQL,PROD_SQL,STATUS_SQL,DELAY_SQL,REGISTRY_SQL,CURVE_ROOT_SQL
from past_agent import api
from test_core import SITES,FakeModel,action

SYN=[dict(plant_id=33,plant_name='Aurora Solar',plot_id=p,plot_name=n,aggregate=False,first_day='2027-01-11',last_day='2027-01-13' if p==101 else '2027-01-11',first_actual='2027-01-11',last_actual='2027-01-13' if p==101 else '2027-01-11') for p,n in [(101,'Campo Nord'),(205,'Settore Est 12')]]
ALL=SITES+SYN

def turn(text,sites=ALL,ctx=None,hist=None):return prepare(text,sites,ctx or {},hist or [])[0]

@pytest.mark.parametrize('name',['Aurora Solar','aurora solar','AURORA SOLAR','Aurora','Aurora-Solar'])
def test_catalog_names(name):
    s=turn(f'Fermi a {name} Campo Nord dal 11 al 13 gennaio')
    assert (s['plant_id'],s['plot_id'],s['start'],s['end'])==(33,101,'2027-01-11','2027-01-13')

def test_custom_area_names():
    s=turn('Fermi Aurora Solar Settore Est 12 il 11 gennaio 2027')
    assert s['plot_id']==205
    assert turn('Fermi Aurora Solar area 12 il 11 gennaio 2027')['plot_id']==205

def test_clarify_dynamic_choices():
    with pytest.raises(Clarification) as info:turn('Cosa è successo?')
    assert 'Aurora Solar' in str(info.value)
    with pytest.raises(Clarification) as info:turn('Cosa è successo a Aurora Solar?')
    assert 'Campo Nord' in str(info.value) and 'Settore Est 12' in str(info.value)

def test_dynamic_pending_custom_area_and_year():
    q='Fermi Aurora Solar dal 11 al 13 gennaio'
    with pytest.raises(Clarification) as info:turn(q)
    h=[{'role':'user','content':q},{'role':'assistant','content':{'status':'clarification','pending_scope':info.value.pending}}]
    s=turn('Campo Nord',hist=h)
    assert (s['plot_id'],s['start'],s['end'])==(101,'2027-01-11','2027-01-13')

def test_custom_area_followup():
    s=turn('Fermi Aurora Solar Campo Nord dal 11 al 13 gennaio')
    ep={'scope':s,'question':'Fermi Aurora Solar Campo Nord dal 11 al 13 gennaio','same_thread':True}
    for q in ['E invece in Settore Est 12?','Settore Est 12','12']:
        t=turn(q,ctx={'latest_in_thread':ep})
        assert (t['plot_id'],t['start'],t['end'],t['intent'])==(205,'2027-01-11','2027-01-13','stoppages')

def test_no_cross_chat_autofill():
    s=turn('Fermi Aurora Solar Campo Nord dal 11 al 13 gennaio')
    ep={'scope':s,'question':'Fermi','same_thread':False}
    with pytest.raises(Clarification):turn('Cosa è successo a Aurora Solar?',ctx={'latest':ep,'episodes':[ep]})

def test_alias_collision_and_full_name():
    extra=[{**SYN[0],'plant_id':44,'plant_name':'Aurora BESS'}]
    with pytest.raises(Clarification,match='Aurora BESS'):turn('Fermi Aurora Campo Nord dal 11 al 13 gennaio',ALL+extra)
    assert turn('Fermi Aurora Solar Campo Nord dal 11 al 13 gennaio',ALL+extra)['plant_id']==33

def test_whole_word_and_accent():
    extra=[{**SYN[0],'plant_id':44,'plant_name':'Città Verde','plot_name':'Area Èst'}]
    assert not plant_matches('AuroraSolare',ALL)
    assert turn('Fermi Citta Verde Area Est il 11 gennaio',ALL+extra)['plant_id']==44

def test_multisite_request_not_silently_discarded():
    with pytest.raises(Clarification,match='solo cantiere'):turn('Ramacca e Sorbolo')
    with pytest.raises(Clarification,match='solo cantiere'):turn('Ramacca e Aurora Solar')

def test_multiple_areas_rejected():
    with pytest.raises(Clarification):turn('Fermi Aurora Solar Campo Nord e Settore Est 12 il 11 gennaio')

def test_aggregate_convention():
    agg={**SYN[0],'plot_id':999,'plot_name':'PV PLANT','aggregate':True}
    assert turn('Avanzamento Aurora Solar intero impianto il 11 gennaio',ALL+[agg])['plot_id']==999
    with pytest.raises(Clarification):turn('Avanzamento Aurora Solar intero impianto il 11 gennaio')

def test_empty_site():
    empty=[{**SYN[0],'plant_name':'Nuovo Vuoto','first_day':None,'last_day':None,'first_actual':None,'last_actual':None}]
    with pytest.raises(Clarification,match='non risultano ancora registrazioni'):turn('Fermi Nuovo Vuoto Campo Nord 2027-01-11',empty)

def test_stale_site_memory():
    s=turn('Fermi Aurora Solar Campo Nord dal 11 al 13 gennaio')
    ep={'scope':s,'question':'Fermi','same_thread':False}
    with pytest.raises(Clarification,match='non è più disponibile'):turn('Riprendi l’ultima analisi',SITES,ctx={'episodes':[ep]})

class AddedSiteDB:
    """Test double simulates catalog and independent rows for the added site.
    Enforces correct parameter IDs and dates; not a PostgreSQL execution."""
    def __init__(self):self.sites=list(SITES);self.calls=[]
    def query(self,sql,params=()):
        self.calls.append((sql,params))
        if 'FROM public.plants p JOIN public.plant_plots' in sql:return deepcopy(self.sites)
        if sql==DAILY_SQL:
            a,b,p,t,*_=params;assert (p,t)==(33,101)
            assert (a,b)==('2027-01-11','2027-01-13')
            return [dict(ref_date=f'2027-01-{d}',measured_rows=1,nonnull_rows=1,positive_rows=int(d!=13),zero_rows=int(d==13),negative_rows=0,notes=None,site_status_name='aperto',reason_name='n/a') for d in (11,12,13)]
        if sql==PROD_SQL:
            p,t,a,b,*_=params;assert (p,t)==(33,101)
            return [dict(ref_date=f'2027-01-{d}',node_id=801,wbs_path='Montaggio moduli',unit_code='unit',value=v) for d,v in [(11,12),(12,8),(13,0)]]
        if sql==DELAY_SQL:
            cutoff,p,t,*_=params;assert (p,t,cutoff)==(33,101,'2027-01-13')
            return [dict(node_id=801,wbs_path='Montaggio moduli',target=100,evaluated_on=cutoff,actual=.2,planned=1,reference_curve='PM_PLAN',reference_start='2027-01-11',reference_end='2027-01-13',completion_date=None,actual_ref_date=cutoff,plan_ref_date=cutoff)]
        if sql==CURVE_ROOT_SQL:
            assert params[:4]==(33,101,33,101)
            return [dict(ref_date='2027-01-13',curve_name=c,progress=v,calculation_ref_date='2027-01-13',root_nodes=[801],root_count=1,expected_roots=1) for c,v in [('ACTUAL',.2),('PM_PLAN',1)]]
        if sql==REGISTRY_SQL:
            assert params==(33,101)
            return [dict(node_id=801,task_name='Montaggio moduli',wbs_path='Montaggio moduli',unit_code='unit',is_leaf=True,target=100)]
        if sql==STATUS_SQL:
            assert params[:2]==(33,101)
            return [dict(ref_date='2027-01-11',site_status_name='aperto',reason_name='n/a',notes='Dato sintetico')]
        raise AssertionError(sql)

def test_agent_dynamic_catalog_after_start(tmp_path):
    db=AddedSiteDB();m=Memory(str(tmp_path/'m.db'));thread=m.new('u')
    model=FakeModel([dict(intent='stoppages'),action('stoppages'),action('finish'),dict(highlights=['E1.1'],extracted_events=['E1.1'])])
    agent=Agent(db,model,m)
    before=agent.answer('u',thread,'Quali cantieri posso analizzare?');assert 'Aurora Solar' not in before['answer']
    db.sites.extend(SYN)
    after=agent.answer('u',thread,'Quali cantieri posso analizzare?');assert 'Aurora Solar' in after['answer'] and 'Campo Nord' in after['answer']
    r=agent.answer('u',thread,'Fermi Aurora Solar Campo Nord dal 11 al 13 gennaio')
    assert r['status']=='ok' and r['scope']['plant_id']==33 and r['scope']['plot_id']==101
    assert r['evidence'][0]['counts']=={'positive':2,'zero_uncertain':1}
    assert not r['fallback_used']

def test_all_new_site_tools():
    db=AddedSiteDB();db.sites.extend(SYN);s=turn('Fermi Aurora Solar Campo Nord dal 11 al 13 gennaio')
    tools=Tools(db,None,None,False)
    assert tools.run('coverage',s)['rows'][0]['plant_id']==33
    assert tools.run('productivity',s)['stats'][0]['total']==20
    assert tools.run('delays',s)['counts']=={'IN_CORSO_IN_RITARDO':1}
    assert tools.run('progress',s)['rows'][0]['progress']==.2
    assert tools.run('search_activities',s,query='montaggio moduli')['rows'][0]['node_id']==801
    assert tools.run('daily_status',s)['rows'][0]['notes']=='Dato sintetico'
    assert tools.run('compare',{**s,'compare_start':s['start'],'compare_end':s['end']})['rows']

def test_catalog_endpoint_is_live(monkeypatch):
    db=AddedSiteDB();monkeypatch.setattr(api,'Database',lambda:db)
    client=TestClient(api.app)
    assert not any(r['plant_id']==33 for r in client.get('/catalog').json())
    db.sites.extend(SYN)
    assert len([r for r in client.get('/catalog').json() if r['plant_id']==33])==2


def test_catalog_for_multiyear_site():
    multi=[{**SYN[0],'first_day':'2023-01-01','last_day':'2027-01-13'}]
    s=turn('Qual è la copertura dei dati disponibili per Aurora Solar?',multi)
    assert (s['start'],s['end'])==('2023-01-01','2027-01-13')
    s=turn('Cerca le attività di montaggio a Aurora Solar',multi)
    assert s['intent']=='search'
