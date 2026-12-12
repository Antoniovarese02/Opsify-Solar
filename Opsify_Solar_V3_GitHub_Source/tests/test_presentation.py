"""Grounded chat summaries: no model calls or database writes in the presentation layer."""
from copy import deepcopy
from past_agent.presentation import render_answer,display_result,quantity,period
from past_agent.agent import Agent
from past_agent.memory import Memory

S={'plant':'Ramacca','plot':'PLOT B','start':'2026-09-04','end':'2026-09-04','coverage_start':'2025-10-13','coverage_end':'2026-09-04','intent':'productivity','plan':'AUTO','node_id':49}


def ev(tool,**kwargs):
    return {'id':'E1','tool':tool,'scope':S,'source':'test','rows':[],'events':[],'summary':'test',**kwargs}


def test_productivity_named_activity_unit_target_and_no_technical_names():
    r={'node_id':49,'wbs_path':'electrical works || monitoring system trackers - dboxes','unit_code':'unit','total':30,'recorded_days':1,'positive_days':1,'mean_recorded':30,'mean_positive':30}
    evidence=ev('productivity',stats=[r],activity={'node_id':49,'target':707,'unit_code':'unit'})
    answer=render_answer(S,[evidence])
    assert 'Ramacca · PLOT B' in answer and '4 settembre 2026' in answer
    assert 'monitoring system trackers - dboxes' in answer and '**30 unità**' in answer and '707 unità' in answer
    assert '[E1]' not in answer and 'productivity' not in answer


def test_units_are_not_summed():
    base={'recorded_days':1,'positive_days':1,'mean_positive':None,'mean_recorded':None}
    rows=[dict(base,node_id=1,wbs_path='cables',unit_code='ml',total=5),dict(base,node_id=2,wbs_path='panel',unit_code='unit',total=10)]
    text=render_answer(S,[ev('productivity',stats=rows)])
    assert '5 m lineari' in text and '10 unità' in text and '15' not in text
    assert 'non vengono sommate' in text


def test_conventional_and_missing_are_distinct():
    e=ev('stoppages',counts={'conventional':1,'missing':1,'positive':1},weekday_counts={'conventional':1},events=[{'id':'E1.1','key':'conventional:2026-09-04:2026-09-04','start':'2026-09-04','end':'2026-09-04','days':1,'type':'conventional'}])
    text=render_answer({**S,'intent':'stoppages'},[e],['E1.1'])
    assert 'chiusura convenzionale' in text and 'senza registrazioni di quantità' in text and 'non dimostra' in text


def test_delays_labels_dates_and_no_cause():
    r={'node_id':49,'wbs_path':'monitoring system trackers - dboxes','classification':'IN_CORSO_IN_RITARDO','actual':.3,'planned':.5,'delta_pp':-20,'actual_ref_date':'2026-09-03','plan_ref_date':'2026-09-04','reference_curve':'PM_PLAN','reference_end':'2026-10-01'}
    answer=render_answer({**S,'intent':'delay'},[ev('delays',rows=[r])])
    assert '1 attività in ritardo su 1' in answer and '30%' in answer and '50%' in answer and '-20 punti percentuali' in answer
    assert '3 settembre 2026' in answer and 'non consentono di attribuire' in answer
    assert 'IN_CORSO_IN_RITARDO' not in answer


def test_progress_facts_and_coverage():
    rows=[{'ref_date':'2026-09-03','curve_name':'ACTUAL','progress':.2},{'ref_date':'2026-09-04','curve_name':'ACTUAL','progress':.3},{'ref_date':'2026-09-04','curve_name':'BASELINE','progress':.5},{'ref_date':'2026-09-05','curve_name':'ACTUAL','progress':.9}]
    text=render_answer({**S,'intent':'progress','start':'2026-09-03','end':'2026-09-05'},[ev('progress',rows=rows)])
    assert '20%' in text and '30%' in text and '50%' in text and '90%' not in text and 'fuori dalla copertura' in text
    assert '20 punti percentuali in meno' in text


def test_compare_activity_and_distinct_periods():
    rows=[{'period':'A','value':30,'wbs_path':'tracker','unit_code':'unit'},{'period':'B','value':None,'wbs_path':'tracker','unit_code':'unit'}]
    scope={**S,'intent':'comparison','compare_start':'2026-08-28','compare_end':'2026-08-28'}
    text=render_answer(scope,[ev('compare',rows=rows)])
    assert '30 unità' in text and 'nessuna misura registrata' in text and '28 agosto 2026' in text


def test_search_asks_for_choice_without_inventing_match():
    text=render_answer({**S,'intent':'productivity'},[ev('search_activities',rows=[{'node_id':49,'wbs_path':'monitoring system trackers - dboxes','unit_code':'unit'}])],status='clarification')
    assert 'possibili corrispondenze' in text and 'nodo 49' in text and 'unità' in text


def test_notes_remain_declared_not_causes():
    rows=[{'ref_date':'2026-09-04','site_status_name':'chiuso','reason_name':'eventi meteo','notes':'Nota registrata'}]
    text=render_answer({**S,'intent':'status'},[ev('daily_status',rows=rows)])
    assert 'Motivo registrato: «eventi meteo»' in text and 'non dimostrano un nesso causale' in text


def test_old_history_is_rendered_without_mutation():
    orig={'status':'ok','scope':S,'answer':'[E1] coverage','evidence':[ev('coverage')],'selected_ids':[]}
    copy=deepcopy(orig);result=display_result(orig)
    assert orig==copy and result['technical_answer']=='[E1] coverage' and '4 settembre 2026' in result['answer']
    assert display_result(result)==result


def test_greeting_is_conversational_and_not_investigation(tmp_path):
    class Model:
        name='test';tokens=0;calls=0
    m=Memory(str(tmp_path/'memory.db'));t=m.new('utente')
    r=Agent(None,Model(),m).answer('utente',t,'Ciao!')
    assert r['status']=='ok' and r['scope'] is None and not r['evidence'] and 'Ciao!' in r['answer']
    m.save('utente',t,'Ciao!',r)
    assert m.context('utente',t)['latest'] is None


def test_unit_and_date_format():
    assert quantity(1234.5,'ml')=='1.234,5 m lineari'
    assert quantity(10,'mc')=='10 m³'
    assert quantity(0,'unit')=='0 unità'
    assert period('2026-08-24','2026-08-28')=='dal 24 al 28 agosto 2026'
