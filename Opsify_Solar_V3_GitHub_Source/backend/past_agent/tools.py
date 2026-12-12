"""Typed historical tools and deterministic evidence construction.
The model never supplies SQL, nor writes a number or a causal claim into the answer.
"""
from collections import Counter
from datetime import date,timedelta
from .retrieval import rank

DAILY_SQL='''WITH days AS (SELECT generate_series(%s::date,%s::date,interval '1 day')::date AS ref_date),
q AS (SELECT ref_date,count(*) AS measured_rows,count(value) AS nonnull_rows,
 count(*) FILTER(WHERE value>0) AS positive_rows,count(*) FILTER(WHERE value=0) AS zero_rows,
 count(*) FILTER(WHERE value<0) AS negative_rows FROM public.wbs_daily_quantities
 WHERE plant_id=%s AND plot_id=%s AND ref_date BETWEEN %s AND %s GROUP BY ref_date),
s AS (SELECT ref_date,site_status_name,reason_name,notes FROM bi.v_plot_daily_status
 WHERE plant_id=%s AND plot_id=%s AND ref_date BETWEEN %s AND %s)
SELECT d.ref_date,COALESCE(q.measured_rows,0) measured_rows,COALESCE(q.nonnull_rows,0) nonnull_rows,
 COALESCE(q.positive_rows,0) positive_rows,COALESCE(q.zero_rows,0) zero_rows,
 COALESCE(q.negative_rows,0) negative_rows,s.site_status_name,s.reason_name,s.notes
 FROM days d LEFT JOIN q USING(ref_date) LEFT JOIN s USING(ref_date) ORDER BY d.ref_date'''
PROD_SQL='''SELECT q.ref_date,q.node_id,r.wbs_path,r.unit_code,q.value
 FROM public.wbs_daily_quantities q JOIN public.v_wbs_registry r USING(plant_id,plot_id,node_id)
 WHERE q.plant_id=%s AND q.plot_id=%s AND q.ref_date BETWEEN %s AND %s
 AND (%s::int IS NULL OR q.node_id=%s) ORDER BY q.node_id,q.ref_date'''
STATUS_SQL='''SELECT ref_date,site_status_name,reason_name,notes FROM bi.v_plot_daily_status
 WHERE plant_id=%s AND plot_id=%s AND ref_date BETWEEN %s AND %s ORDER BY ref_date'''
REGISTRY_SQL='''SELECT node_id,task_name,wbs_path,unit_code,is_leaf,target FROM public.v_wbs_registry
 WHERE plant_id=%s AND plot_id=%s ORDER BY display_order,node_id'''
DELAY_SQL='''WITH scope AS (SELECT %s::date cutoff,%s::int plant_id,%s::int plot_id,%s::int node_id,%s::text requested_plan)
SELECT r.node_id,r.wbs_path,r.target,s.cutoff AS evaluated_on,
 a.ref_date actual_ref_date,a.calculation_ref_date actual_calculation,a.progress actual,
 d.curve_name reference_curve,d.start_date reference_start,d.end_date reference_end,d.plot_id reference_plot_id,
 p.ref_date plan_ref_date,p.calculation_ref_date plan_calculation,
 CASE WHEN d.curve_name IS NOT NULL THEN COALESCE(p.progress,0) END planned,
 completed.completion_date
 FROM scope s JOIN public.v_wbs_registry r ON (r.plant_id,r.plot_id)=(s.plant_id,s.plot_id)
 LEFT JOIN LATERAL (SELECT ref_date,calculation_ref_date,progress FROM bi.mv_wbs_curves_latest c
 WHERE (c.plant_id,c.plot_id,c.node_id)=(r.plant_id,r.plot_id,r.node_id) AND c.curve_name='ACTUAL' AND c.ref_date<=s.cutoff
 ORDER BY c.ref_date DESC LIMIT 1) a ON true
 LEFT JOIN LATERAL (SELECT d1.plot_id,d1.curve_type_id,upper(replace(trim(t.curve_name),' ','_')) curve_name,d1.start_date,d1.end_date
 FROM public.wbs_curve_node_dates d1 JOIN public.curve_type_catalog t USING(curve_type_id) JOIN public.plant_plots pp USING(plant_id,plot_id)
 WHERE d1.plant_id=r.plant_id AND d1.node_id=r.node_id AND (d1.plot_id=r.plot_id OR pp.plot_name='PV PLANT')
 AND upper(replace(trim(t.curve_name),' ','_')) IN ('PM_PLAN','BASELINE')
 AND (s.requested_plan='AUTO' OR upper(replace(trim(t.curve_name),' ','_'))=s.requested_plan)
 AND d1.start_date IS NOT NULL AND d1.end_date>=d1.start_date
 ORDER BY CASE WHEN upper(replace(trim(t.curve_name),' ','_'))='PM_PLAN' THEN 0 ELSE 1 END,
 CASE WHEN d1.plot_id=r.plot_id THEN 0 ELSE 1 END LIMIT 1) d ON true
 LEFT JOIN LATERAL (SELECT ref_date,calculation_ref_date,progress FROM bi.mv_wbs_curves_latest c
 WHERE (c.plant_id,c.plot_id,c.node_id)=(r.plant_id,r.plot_id,r.node_id) AND c.curve_type_id=d.curve_type_id AND c.ref_date<=s.cutoff
 ORDER BY c.ref_date DESC LIMIT 1) p ON true
 LEFT JOIN LATERAL (SELECT min(ref_date) completion_date FROM bi.mv_wbs_curves_latest c
 WHERE (c.plant_id,c.plot_id,c.node_id)=(r.plant_id,r.plot_id,r.node_id) AND c.curve_name='ACTUAL' AND c.ref_date<=s.cutoff AND c.progress>=1) completed ON true
 WHERE r.is_leaf AND r.target>0 AND (s.node_id IS NULL OR r.node_id=s.node_id) ORDER BY r.node_id'''
CURVE_NODE_SQL='''SELECT ref_date,curve_name,progress,calculation_ref_date,node_id FROM bi.mv_wbs_curves_latest
 WHERE plant_id=%s AND plot_id=%s AND node_id=%s AND ref_date BETWEEN %s AND %s AND curve_name IN ('ACTUAL','BASELINE','PM_PLAN') ORDER BY ref_date,curve_name'''
CURVE_ROOT_SQL='''WITH root AS (SELECT node_id,weight FROM public.v_wbs_registry WHERE plant_id=%s AND plot_id=%s AND level=1 AND weight>0),
points AS (SELECT c.ref_date,c.curve_name,c.node_id,c.progress,c.calculation_ref_date FROM bi.mv_wbs_curves_latest c JOIN root USING(node_id)
 WHERE c.plant_id=%s AND c.plot_id=%s AND c.ref_date BETWEEN %s AND %s AND c.curve_name IN ('ACTUAL','BASELINE','PM_PLAN'))
SELECT ref_date,curve_name,CASE WHEN count(progress)=(SELECT count(*) FROM root) THEN sum(progress*weight) END progress,
 max(calculation_ref_date) calculation_ref_date,array_agg(node_id ORDER BY node_id) root_nodes,count(*) root_count,(SELECT count(*) FROM root) expected_roots
 FROM points JOIN root USING(node_id) GROUP BY ref_date,curve_name ORDER BY ref_date,curve_name'''

TOOL_SPECS={
 'coverage':'Copertura per quantità, stati e ACTUAL. Non prova produzione.',
 'search_activities':'Ricerca WBS e sinonimi tramite ranking ibrido. Argomento query; non prova che il candidato sia quello richiesto.',
 'stoppages':'Giorni con produzione positiva, zero, chiusura convenzionale, chiusura dichiarata o assenza di misure. Solo plot operativi.',
 'daily_status':'Stati, motivazioni e note dichiarate; nessuna inferenza causale. Query testuale opzionale.',
 'delays':'Ricostruzione delle regole di ritardo alla fine del periodo; piano AUTO, BASELINE o PM_PLAN. Solo foglie operative con target positivo.',
 'productivity':'Somme e medie per foglia/unità; mai somma tra attività diverse. node_id opzionale (meglio dopo ricerca WBS).',
 'progress':'Curve ACTUAL/BASELINE/PM_PLAN nel periodo. Nodo specifico o radici pesate. Nessun FORECAST.',
 'compare':'Confronto tra i due intervalli risolti; conteggi giorni o quantità per nodo se indicato. Mai doppio conteggio PV.'}


def classify_day(r):
    if 'chiusura convenzionale' in (r.get('notes') or '').casefold(): return 'conventional'
    if r['positive_rows']>0: return 'positive'
    if r['negative_rows']>0: return 'negative'
    if not r['measured_rows']: return 'missing'
    if r['nonnull_rows']!=r['measured_rows']: return 'incomplete'
    if r['zero_rows']==r['measured_rows']:
        return 'declared_closed' if (r.get('site_status_name') or '').casefold()=='chiuso' else 'zero_uncertain'
    return 'incomplete'

LABELS={'conventional':'chiusura convenzionale (assenza di dati sorgenti)','positive':'almeno una quantità positiva registrata','negative':'valori negativi senza quantità positive','missing':'nessuna riga di quantità','incomplete':'misure incomplete','declared_closed':'zero registrato con stato dichiarato chiuso','zero_uncertain':'zero registrato, provenienza indeterminata'}


def classify_delay(r):
    a,p=r['actual'],r['planned']
    if a is None or p is None or not r['reference_start']: return 'NON_VALUTABILE'
    if a==0: return 'DA_INIZIARE_IN_RITARDO' if r['evaluated_on']>=r['reference_start'] else 'DA_INIZIARE'
    if a<1: return 'IN_CORSO_IN_RITARDO' if a<p else 'IN_CORSO'
    if r['completion_date'] is None: return 'NON_VALUTABILE'
    return 'COMPLETATA_IN_RITARDO' if r['completion_date']>r['reference_end'] else 'COMPLETATA'


def fnum(v): return 'n/d' if v is None else f'{v:.4f}'.rstrip('0').rstrip('.')

def pct(v): return 'n/d' if v is None else f'{v*100:.2f}%'

def count_text(counts): return '; '.join(f'{v} {LABELS[k]}' for k,v in sorted(counts.items())) or 'nessuna giornata'


def group_events(rows):
    # Only non-positive observations; consecutive calendar days with same class.
    groups=[]
    for row in rows:
        k=row['classification']; d=row['ref_date']
        if k=='positive': continue
        if groups and groups[-1]['type']==k and (date.fromisoformat(d)-date.fromisoformat(groups[-1]['end'])).days==1:
            groups[-1]['end']=d; groups[-1]['days']+=1
        else: groups.append({'type':k,'start':d,'end':d,'days':1})
    return groups


class Tools:
    def __init__(self,db,model,memory,semantic=True): self.db=db; self.model=model; self.memory=memory; self.semantic=semantic
    def run(self,name,s,node_id=None,query=None):
        if name not in TOOL_SPECS: raise ValueError('Tool non ammesso')
        if node_id is not None and (not isinstance(node_id,int) or isinstance(node_id,bool) or node_id<1): raise ValueError('node_id non valido')
        if s.get('node_id') is not None and node_id is not None and node_id!=s['node_id']: raise ValueError('Nodo diverso da quello esplicitamente risolto')
        node=node_id if node_id is not None else s.get('node_id')
        chosen=None
        if node is not None and name in ('productivity','progress','delays','compare'):
            reg=self.db.query(REGISTRY_SQL,(s['plant_id'],s['plot_id']))
            chosen=next((r for r in reg if r['node_id']==node),None)
            if not chosen: raise ValueError('Nodo assente nel perimetro')
            if name in ('productivity','delays','compare') and not chosen['is_leaf']: raise ValueError('Il tool richiede una foglia misurabile')
        if s['aggregate'] and name in ('stoppages','daily_status','productivity','delays','compare'):
            return self.result(name,s,'PV PLANT aggregato: usare le curve di avanzamento; per quantità, fermi o ritardi operativi scegliere un plot fisico.',[],[],[], 'non_applicabile')
        result=getattr(self,'tool_'+name)(s,node,query)
        if chosen:
            result['activity']={k:chosen.get(k) for k in ('node_id','task_name','wbs_path','unit_code','target','is_leaf')}
        return result
    @staticmethod
    def result(name,s,summary,rows,events,queries,source,extra=None):
        return {'tool':name,'scope':{k:s.get(k) for k in ('plant','plot','plant_id','plot_id','start','end','compare_start','compare_end','node_id','plan')},'summary':summary,'rows':rows,'events':events,'queries':queries,'source':source,**(extra or {})}
    def daily(self,s,start=None,end=None):
        a=start or s['start']; b=end or s['end']; p=s['plant_id']; t=s['plot_id']; args=(a,b,p,t,a,b,p,t,a,b)
        rows=self.db.query(DAILY_SQL,args)
        for r in rows:r['classification']=classify_day(r)
        return rows,{'sql':DAILY_SQL,'params':args}
    def tool_coverage(self,s,node,query):
        from .scope import catalog
        r=[x for x in catalog(self.db) if (x['plant_id'],x['plot_id'])==(s['plant_id'],s['plot_id'])]
        return self.result('coverage',s,f"Copertura salvata: {s['coverage_start']} – {s['coverage_end']}. Le date senza righe non equivalgono a zero.",r,[],[],'public.wbs_daily_quantities; public.plot_daily_status; bi.mv_wbs_curves_latest')
    def tool_search_activities(self,s,node,query):
        args=(s['plant_id'],s['plot_id']); rows=self.db.query(REGISTRY_SQL,args)
        q=(query or s.get('activity') or '')[:500]
        if not q: raise ValueError('Specificare un testo di ricerca WBS')
        found,mode=rank(q,rows,lambda r:f"{r['task_name']} | {r['wbs_path']} | {r['unit_code'] or ''}",self.model,self.memory,self.semantic,8)
        ev=[{'text':f"Candidato nodo {r['node_id']}: {r['wbs_path']} ({r['unit_code'] or 'nodo aggregato'}).",'key':str(r['node_id'])} for r in found]
        return self.result('search_activities',s,f"Ricerca WBS: {len(found)} candidati, metodo {mode}. Il ranking non garantisce corrispondenza esatta.",found,ev,[{'sql':REGISTRY_SQL,'params':args}],'public.v_wbs_registry',{'retrieval_mode':mode})
    def tool_stoppages(self,s,node,query):
        rows,sql=self.daily(s); counts=Counter(r['classification'] for r in rows); groups=group_events(rows)
        events=[dict(g,text=f"Dal {g['start']} al {g['end']}: {g['days']} giorni di calendario — {LABELS[g['type']]}." ,key=f"{g['type']}:{g['start']}:{g['end']}") for g in groups]
        weekdays=Counter(r['classification'] for r in rows if date.fromisoformat(r['ref_date']).weekday()<5)
        summary=f"Dal {s['start']} al {s['end']} ({len(rows)} giorni di calendario, weekend inclusi): {count_text(counts)}. Solo lun–ven (nessun calendario festività): {count_text(weekdays)}. Gli zeri non provano un fermo operativo e le motivazioni non provano cause."
        return self.result('stoppages',s,summary,rows,events,[sql],'public.wbs_daily_quantities; bi.v_plot_daily_status',{'counts':dict(counts),'weekday_counts':dict(weekdays)})
    def tool_daily_status(self,s,node,query):
        args=(s['plant_id'],s['plot_id'],s['start'],s['end']); rows=self.db.query(STATUS_SQL,args)
        counts=Counter(r['site_status_name'] for r in rows)
        summary=f"{len(rows)} stati dichiarati nel periodo {s['start']} – {s['end']}: "+('; '.join(f'{n} {k}' for k,n in counts.items()) or 'nessuno')+'. Motivi e note sono contesto dichiarato, non cause accertate.'
        selected=rows
        mode='tutte le righe'
        if query: selected,mode=rank(query,rows,lambda r:f"{r['site_status_name']} {r['reason_name']} {r['notes'] or ''}",self.model,self.memory,self.semantic,10)
        reasons=Counter(str(r['reason_name']) for r in rows)
        if reasons: summary+=' Motivi registrati: '+('; '.join(f'{v} «{k}»' for k,v in sorted(reasons.items())))+'.'
        ev=[{'key':r['ref_date'],'text':f"{r['ref_date']}: stato «{r['site_status_name']}», motivo dichiarato «{r['reason_name']}»; nota riportata: «{r['notes'] or 'assente'}»."} for r in selected]
        return self.result('daily_status',s,summary,rows,ev,[{'sql':STATUS_SQL,'params':args}],'bi.v_plot_daily_status',{'retrieval_mode':mode})
    def productivity(self,s,node,a,b):
        args=(s['plant_id'],s['plot_id'],a,b,node,node); rows=self.db.query(PROD_SQL,args)
        by={}
        for r in rows:
            k=r['node_id']; item=by.setdefault(k,dict(node_id=k,wbs_path=r['wbs_path'],unit_code=r['unit_code'],values=[])); item['values'].append(r['value'])
        stats=[]
        for x in by.values():
            vs=[v for v in x.pop('values') if v is not None]; positives=[v for v in vs if v>0]
            stats.append(dict(x,total=round(sum(vs),6) if vs else None,recorded_days=len(vs),positive_days=len(positives),mean_recorded=round(sum(vs)/len(vs),6) if vs else None,mean_positive=round(sum(positives)/len(positives),6) if positives else None))
        return rows,stats,{'sql':PROD_SQL,'params':args}
    def tool_productivity(self,s,node,query):
        rows,stats,sql=self.productivity(s,node,s['start'],s['end'])
        ev=[{'key':str(r['node_id']),'text':f"Nodo {r['node_id']} · {r['wbs_path']}: totale registrato {fnum(r['total'])} {r['unit_code']}, {r['recorded_days']} giorni con misura, {r['positive_days']} positivi; media sui giorni con misura {fnum(r['mean_recorded'])} {r['unit_code']}/giorno, sui giorni positivi {fnum(r['mean_positive'])} {r['unit_code']}/giorno."} for r in stats]
        summary=f"Produttività {s['start']} – {s['end']}: {len(stats)} attività con righe registrate. Totali e medie separati per nodo/unità; i giorni senza misura non entrano nelle medie. Gli zeri convenzionali possono essere inclusi nella media dei giorni con misura."
        if node is not None and ev: summary+=' '+ev[0]['text']
        return self.result('productivity',s,summary,rows,ev,[sql],'public.wbs_daily_quantities; public.v_wbs_registry',{'stats':stats})
    def tool_delays(self,s,node,query):
        cutoff=s['end']
        if cutoff<s['coverage_start'] or cutoff>s['coverage_end']:
            return self.result('delays',s,f"Cutoff {cutoff} fuori dalla copertura {s['coverage_start']} – {s['coverage_end']}: ritardo storico non valutabile.",[],[],[],'bi.mv_wbs_curves_latest; public.wbs_curve_node_dates')
        args=(cutoff,s['plant_id'],s['plot_id'],node,s['plan']); rows=self.db.query(DELAY_SQL,args)
        for r in rows:
            r['classification']=classify_delay(r)
            r['delta_pp']=round((r['actual']-r['planned'])*100,4) if r['actual'] is not None and r['planned'] is not None else None
        counts=Counter(r['classification'] for r in rows)
        ev=[{'key':str(r['node_id']),'text':f"Nodo {r['node_id']} · {r['wbs_path']}: {r['classification']} al {cutoff}; ACTUAL {pct(r['actual'])} (punto {r['actual_ref_date'] or 'assente'}), {r['reference_curve'] or 'piano assente'} {pct(r['planned'])} (punto {r['plan_ref_date'] or 'assente; zero solo se riferimento valido'}); scostamento {fnum(r['delta_pp'])} pp; fine prevista {r['reference_end'] or 'n/d'}, prima data di completamento {r['completion_date'] or 'n/d'}."} for r in rows if r['classification'].endswith('_IN_RITARDO') or node is not None]
        summary=f"Ricostruzione retrospettiva al {cutoff} su {len(rows)} foglie con target positivo (non uno storico delle revisioni). "+('; '.join(f'{n} {k}' for k,n in sorted(counts.items())) or 'Nessuna foglia valutabile')+'. Piano AUTO: PM_PLAN valido, altrimenti BASELINE; piano esplicito senza fallback. I dati non dimostrano cause.'
        return self.result('delays',s,summary,rows,ev,[{'sql':DELAY_SQL,'params':args}],'bi.mv_wbs_curves_latest; public.wbs_curve_node_dates; public.v_wbs_registry',{'counts':dict(counts)})
    def tool_progress(self,s,node,query):
        p,t,a,b=s['plant_id'],s['plot_id'],s['start'],s['end']
        if node is None: sql=CURVE_ROOT_SQL; args=(p,t,p,t,a,b)
        else: sql=CURVE_NODE_SQL; args=(p,t,node,a,b)
        rows=self.db.query(sql,args)
        grouped={}
        for r in rows:
            if r['progress'] is not None and r['ref_date']<=s['coverage_end']: grouped.setdefault(r['curve_name'],[]).append(r)
        actual=grouped.get('ACTUAL',[]); plan=s['plan']
        if plan=='AUTO': plan='PM_PLAN' if grouped.get('PM_PLAN') else 'BASELINE'
        plan_by={r['ref_date']:r for r in grouped.get(plan,[])}
        both=[(r,plan_by[r['ref_date']]) for r in actual if r['ref_date'] in plan_by]
        ev=[]
        if actual:
            first,last=actual[0],actual[-1]; ev.append({'key':'actual','text':f"ACTUAL da {pct(first['progress'])} ({first['ref_date']}) a {pct(last['progress'])} ({last['ref_date']}), variazione {fnum((last['progress']-first['progress'])*100)} pp tra i punti registrati."})
        if both:
            arow,prow=both[-1]; ev.append({'key':'gap','text':f"Ultimo giorno con entrambe le curve nel periodo: {arow['ref_date']}, ACTUAL {pct(arow['progress'])}, {plan} {pct(prow['progress'])}, differenza {fnum((arow['progress']-prow['progress'])*100)} pp."})
        summary=f"Curve storiche {s['start']} – {s['end']}, {'radici pesate (solo giorni con copertura completa)' if node is None else f'nodo {node}'}. {len(actual)} punti ACTUAL disponibili entro la copertura; riferimento {plan}. Nessuna previsione." 
        if not actual: summary+=' ACTUAL assente: nessuna conclusione sull’avanzamento.'
        elif ev: summary+=' '+' '.join(e['text'] for e in ev)
        return self.result('progress',s,summary,rows,ev,[{'sql':sql,'params':args}],'bi.mv_wbs_curves_latest; public.v_wbs_registry')
    def tool_compare(self,s,node,query):
        if not s.get('compare_start') or not s.get('compare_end'): raise ValueError('Secondo intervallo assente')
        a,b=s['compare_start'],s['compare_end']
        if node is not None:
            r1,v1,q1=self.productivity(s,node,s['start'],s['end']); r2,v2,q2=self.productivity(s,node,a,b)
            def describe(v):
                if not v:return 'nessuna misura registrata'
                x=v[0]; return f"totale {fnum(x['total'])} {x['unit_code']}, media per giorno con misura {fnum(x['mean_recorded'])} {x['unit_code']}/giorno ({x['recorded_days']} giorni)"
            summary=f"Confronto nodo {node}: {s['start']} – {s['end']}: {describe(v1)}; {a} – {b}: {describe(v2)}. I periodi possono avere durate/coperture diverse."
        else:
            r1,q1=self.daily(s); r2,q2=self.daily(s,a,b); c1=Counter(x['classification'] for x in r1); c2=Counter(x['classification'] for x in r2)
            summary=f"Confronto {s['start']} – {s['end']} ({len(r1)} giorni): {count_text(c1)}. {a} – {b} ({len(r2)} giorni): {count_text(c2)}. Nessuna somma fra unità diverse; assenza di riga non significa fermo."
        rows=[dict(x,period='A') for x in r1]+[dict(x,period='B') for x in r2]
        return self.result('compare',s,summary,rows,[],[q1,q2],'public.wbs_daily_quantities; public.v_wbs_registry; bi.v_plot_daily_status')
