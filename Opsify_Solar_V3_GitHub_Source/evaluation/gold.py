"""Independent reference calculations on source tables, not agent tools or views of derived status.
Evaluates snapshot reconstruction, not unavailable historic plan versions.
"""
from collections import Counter,defaultdict
from datetime import date,timedelta
import math


def keys(db,s):
    rows=db.query('SELECT p.plant_id,pp.plot_id FROM public.plants p JOIN public.plant_plots pp USING(plant_id) WHERE p.plant_name=%s AND pp.plot_name=%s',(s['plant'],s['plot']))
    if len(rows)!=1: raise ValueError('Gold scope missing')
    return rows[0]['plant_id'],rows[0]['plot_id']


def day_gold(db,p,t,a,b):
    quantities=db.query('SELECT ref_date,node_id,value FROM public.wbs_daily_quantities WHERE plant_id=%s AND plot_id=%s AND ref_date BETWEEN %s AND %s',(p,t,a,b))
    statuses=db.query('''SELECT x.ref_date,c.status_name,x.notes FROM public.plot_daily_status x JOIN public.site_status_catalog c ON c.site_status_id=x.site_status_id WHERE x.plant_id=%s AND x.plot_id=%s AND x.ref_date BETWEEN %s AND %s''',(p,t,a,b))
    values=defaultdict(list)
    for r in quantities:values[r['ref_date']].append(r['value'])
    sd={r['ref_date']:r for r in statuses};days={}
    d=date.fromisoformat(a);stop=date.fromisoformat(b)
    while d<=stop:
        day=d.isoformat();v=values[day];st=sd.get(day,{});non_null=[x for x in v if x is not None]
        if 'chiusura convenzionale' in str(st.get('notes') or '').lower():label='conventional'
        elif any(x>0 for x in non_null):label='positive'
        elif any(x<0 for x in non_null):label='negative'
        elif not v:label='missing'
        elif len(non_null)<len(v):label='incomplete'
        elif set(non_null)=={0}:label='declared_closed' if st.get('status_name','').lower()=='chiuso' else 'zero_uncertain'
        else:label='incomplete'
        days[day]=label;d+=timedelta(days=1)
    # Contiguous event boundaries: independent interval scan for each label.
    events=[]
    for label in sorted(set(days.values())-{'positive'}):
        matching=sorted(k for k,v in days.items() if v==label)
        starts=[x for x in matching if (date.fromisoformat(x)-timedelta(days=1)).isoformat() not in matching]
        ends=[x for x in matching if (date.fromisoformat(x)+timedelta(days=1)).isoformat() not in matching]
        events.extend(f'{label}:{start}:{end}' for start,end in zip(starts,ends))
    return {'days':days,'counts':dict(Counter(days.values())),'events':events}


def prod_gold(db,p,t,a,b,node):
    rows=db.query('''SELECT q.node_id,u.unit_code,count(q.value) recorded_days,
    count(*) FILTER(WHERE q.value>0) positive_days,sum(q.value) total,avg(q.value) mean_recorded,
    avg(q.value) FILTER(WHERE q.value>0) mean_positive
    FROM public.wbs_daily_quantities q JOIN public.wbs_registry w USING(plant_id,plot_id,node_id)
    JOIN public.unit_catalog u USING(unit_id)
    WHERE q.plant_id=%s AND q.plot_id=%s AND q.ref_date BETWEEN %s AND %s AND (%s::int IS NULL OR q.node_id=%s)
    GROUP BY q.node_id,u.unit_code ORDER BY q.node_id''',(p,t,a,b,node,node))
    return {str(r['node_id']):r for r in rows}


def delay_gold(db,p,t,cutoff,node,plan):
    span=db.query('SELECT min(ref_date) lo,max(ref_date) hi FROM public.wbs_daily_quantities WHERE plant_id=%s AND plot_id=%s',(p,t))[0]
    if not span['lo'] or not span['lo']<=cutoff<=span['hi']:return {'rows':{},'events':[],'outside':True}
    leaves=db.query('SELECT node_id FROM public.wbs_registry WHERE plant_id=%s AND plot_id=%s AND is_leaf AND target>0 AND (%s::int IS NULL OR node_id=%s)',(p,t,node,node))
    ids={r['node_id'] for r in leaves};series=defaultdict(dict)
    points=db.query('''SELECT c.node_id,c.ref_date,c.progress,c.calculation_ref_date,upper(replace(trim(t.curve_name),' ','_')) curve FROM public.wbs_curves c JOIN public.curve_type_catalog t USING(curve_type_id) WHERE c.plant_id=%s AND c.plot_id=%s AND c.ref_date<=%s AND upper(replace(trim(t.curve_name),' ','_')) IN ('ACTUAL','PM_PLAN','BASELINE')''',(p,t,cutoff))
    for r in points:
        if r['node_id'] not in ids:continue
        d=series[r['node_id'],r['curve']];old=d.get(r['ref_date'])
        if old is None or old['calculation_ref_date']<r['calculation_ref_date']:d[r['ref_date']]=r
    dates=db.query('''SELECT d.node_id,d.plot_id,d.start_date,d.end_date,upper(replace(trim(c.curve_name),' ','_')) curve FROM public.wbs_curve_node_dates d JOIN public.curve_type_catalog c USING(curve_type_id) JOIN public.plant_plots pp USING(plant_id,plot_id) WHERE d.plant_id=%s AND (d.plot_id=%s OR pp.plot_name='PV PLANT')''',(p,t))
    result={}
    for n in sorted(ids):
        actual=series[n,'ACTUAL'];a=actual[max(actual)]['progress'] if actual else None
        cand=[r for r in dates if r['node_id']==n and r['curve'] in ('PM_PLAN','BASELINE') and (plan=='AUTO' or r['curve']==plan) and r['start_date'] and r['end_date'] and r['start_date']<=r['end_date']]
        cand.sort(key=lambda r:(r['curve']!='PM_PLAN',r['plot_id']!=t))
        reference=cand[0] if cand else None
        planned=None;done=min((d for d,r in actual.items() if r['progress']>=1),default=None)
        if reference:
            vals=series[n,reference['curve']];planned=vals[max(vals)]['progress'] if vals else 0
        if a is None or reference is None:label='NON_VALUTABILE'
        elif a==0:label='DA_INIZIARE'+('_IN_RITARDO' if cutoff>=reference['start_date'] else '')
        elif a<1:label='IN_CORSO'+('_IN_RITARDO' if a<planned else '')
        else:label='COMPLETATA'+('_IN_RITARDO' if done and done>reference['end_date'] else '') if done else 'NON_VALUTABILE'
        result[str(n)]={'classification':label,'actual':a,'planned':planned,'reference_curve':reference['curve'] if reference else None,'completion_date':done}
    return {'rows':result,'events':[n for n,r in result.items() if r['classification'].endswith('_IN_RITARDO')],'outside':False}


def progress_gold(db,p,t,a,b):
    # Compute independently from latest versions of the raw curve, then weight configured root nodes.
    weights=db.query('SELECT w.node_id,w.weight FROM public.wbs_registry w JOIN public.wbs_nodes n USING(node_id) WHERE w.plant_id=%s AND w.plot_id=%s AND n.level=1 AND w.weight>0',(p,t)); weights={r['node_id']:r['weight'] for r in weights}
    pts=db.query('''SELECT c.node_id,c.ref_date,c.progress,c.calculation_ref_date,upper(replace(trim(t.curve_name),' ','_')) curve FROM public.wbs_curves c JOIN public.curve_type_catalog t USING(curve_type_id) WHERE c.plant_id=%s AND c.plot_id=%s AND c.ref_date BETWEEN %s AND %s AND upper(replace(trim(t.curve_name),' ','_')) IN ('ACTUAL','BASELINE','PM_PLAN')''',(p,t,a,b))
    points=defaultdict(dict)
    for r in pts:
        if r['node_id'] not in weights:continue
        key=(r['ref_date'],r['curve']);old=points[key].get(r['node_id'])
        if old is None or old['calculation_ref_date']<r['calculation_ref_date']:points[key][r['node_id']]=r
    return {f'{d}|{c}':sum(x['progress']*weights[n] for n,x in v.items()) if set(v)==set(weights) else None for (d,c),v in points.items()}


def get_gold(db,case):
    tool=case['expected_tool'];s=case['expected_scope']
    if not s or not tool:return None
    p,t=keys(db,s);a,b=s['start'],s['end'];node=s.get('node_id')
    if tool=='stoppages':return day_gold(db,p,t,a,b)
    if tool=='productivity':return prod_gold(db,p,t,a,b,node)
    if tool=='delays':return delay_gold(db,p,t,b,node,s.get('plan','AUTO'))
    if tool=='progress':return progress_gold(db,p,t,a,b)
    if tool=='daily_status':
        return {r['ref_date']:dict(status=r['status_name'],reason=r['reason_name'],notes=r['notes']) for r in db.query('''SELECT s.ref_date,c.status_name,r.reason_name,s.notes FROM public.plot_daily_status s JOIN public.site_status_catalog c ON c.site_status_id=s.site_status_id JOIN public.site_status_reason_catalog r ON r.reason_id=s.reason_id WHERE s.plant_id=%s AND s.plot_id=%s AND s.ref_date BETWEEN %s AND %s''',(p,t,a,b))}
    if tool=='compare':
        ca,cb=s['compare_start'],s['compare_end']
        if node is None:return {'A':day_gold(db,p,t,a,b),'B':day_gold(db,p,t,ca,cb)}
        return {'A':prod_gold(db,p,t,a,b,node),'B':prod_gold(db,p,t,ca,cb,node)}
    raise ValueError(tool)


def equal(a,b):
    if a is None or b is None:return a is b
    if isinstance(a,(int,float)) and isinstance(b,(int,float)):return math.isclose(a,b,abs_tol=1e-5,rel_tol=1e-7)
    return a==b


def score_fact(tool,ev,gold,scope):
    if gold is None:return None
    if ev is None:return False
    rows=ev['rows']
    if tool=='stoppages':return {r['ref_date']:r['classification'] for r in rows}==gold['days'] and ev.get('counts')==gold['counts']
    if tool=='delays':
        found={str(r['node_id']):r for r in rows}
        return set(found)==set(gold['rows']) and all(all(equal(found[n].get(k),v) for k,v in vals.items()) for n,vals in gold['rows'].items())
    if tool=='productivity':
        found={str(r['node_id']):r for r in ev.get('stats',[])}
        return set(found)==set(gold) and all(all(equal(found[n].get(k),v) for k,v in vals.items()) for n,vals in gold.items())
    if tool=='progress':
        found={f"{r['ref_date']}|{r['curve_name']}":r['progress'] for r in rows}
        return set(found)==set(gold) and all(equal(found[k],v) for k,v in gold.items())
    if tool=='daily_status':return {r['ref_date']:dict(status=r['site_status_name'],reason=r['reason_name'],notes=r['notes']) for r in rows}==gold
    if tool=='compare':
        if scope.get('node_id') is None:return all({r['ref_date']:r['classification'] for r in rows if r['period']==k}==gold[k]['days'] for k in ('A','B'))
        for k in ('A','B'):
            rr=[r for r in rows if r['period']==k];expected=gold[k]
            if set(str(r['node_id']) for r in rr)!=set(expected):return False
            for n,x in expected.items():
                values=[r['value'] for r in rr if str(r['node_id'])==n and r['value'] is not None]
                if not equal(sum(values) if values else None,x['total']) or len(values)!=x['recorded_days']:return False
        return True
    return None
