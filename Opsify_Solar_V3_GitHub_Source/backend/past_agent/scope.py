"""Perimeter resolution: explicit mentions win over remembered context."""
from datetime import date,timedelta
import calendar
import re
from .names import plant_matches, area_matches, normalize

MONTHS=['gennaio','febbraio','marzo','aprile','maggio','giugno','luglio','agosto','settembre','ottobre','novembre','dicembre']
EN_MONTHS=['january','february','march','april','may','june','july','august','september','october','november','december']
SCOPE_SCHEMA={'type':'object','properties':{
 'plant':{'type':['string','null']},'plot':{'type':['string','null']},
 'start':{'type':['string','null']},'end':{'type':['string','null']},
 'compare_start':{'type':['string','null']},'compare_end':{'type':['string','null']},
 'node_id':{'type':['integer','null']},'activity':{'type':['string','null']},
 'plan':{'type':'string','enum':['AUTO','BASELINE','PM_PLAN']},
 'intent':{'type':'string','enum':['overview','stoppages','delay','productivity','progress','status','comparison','search','coverage','unsupported']},
 'use_memory':{'type':'boolean'}},'required':['plant','plot','start','end','compare_start','compare_end','node_id','activity','plan','intent','use_memory'],'additionalProperties':False}

class ScopeError(ValueError): pass


def catalog(db):
    return db.query('''SELECT p.plant_id,p.plant_name,pp.plot_id,pp.plot_name,
      (pp.plot_name='PV PLANT' AND (SELECT count(*) FROM public.plant_plots x WHERE x.plant_id=p.plant_id)>1) AS aggregate,
      (SELECT min(d.ref_date) FROM (SELECT ref_date FROM public.wbs_daily_quantities q WHERE (q.plant_id,q.plot_id)=(pp.plant_id,pp.plot_id) UNION ALL SELECT ref_date FROM public.plot_daily_status s WHERE (s.plant_id,s.plot_id)=(pp.plant_id,pp.plot_id)) d) first_day,
      (SELECT max(d.ref_date) FROM (SELECT ref_date FROM public.wbs_daily_quantities q WHERE (q.plant_id,q.plot_id)=(pp.plant_id,pp.plot_id) UNION ALL SELECT ref_date FROM public.plot_daily_status s WHERE (s.plant_id,s.plot_id)=(pp.plant_id,pp.plot_id)) d) last_day,
      (SELECT min(ref_date) FROM bi.mv_wbs_curves_latest c WHERE (c.plant_id,c.plot_id)=(pp.plant_id,pp.plot_id) AND curve_name='ACTUAL') first_actual,
      (SELECT max(ref_date) FROM bi.mv_wbs_curves_latest c WHERE (c.plant_id,c.plot_id)=(pp.plant_id,pp.plot_id) AND curve_name='ACTUAL') last_actual
      FROM public.plants p JOIN public.plant_plots pp USING(plant_id) ORDER BY p.plant_id,pp.plot_id''')


def explicit_dates(q):
    hits=re.findall(r'\b\d{4}-\d{2}-\d{2}\b',q)
    if hits:
        try: return [date.fromisoformat(x).isoformat() for x in hits]
        except ValueError: raise ScopeError('Una delle date ISO indicate non è valida.')
    hits=re.findall(r'\b(\d{1,2})[/.](\d{1,2})[/.](\d{4})\b',q)
    if hits:
        try: return [date(int(y),int(m),int(d)).isoformat() for d,m,y in hits]
        except ValueError: raise ScopeError('Una delle date indicate non è valida.')
    # Italian date range with shared month/year: dal 24 al 28 agosto 2026.
    month_pattern='|'.join(MONTHS+EN_MONTHS)
    compact=re.search(r'\b(\d{1,2})\s*(?:al|to|[-–])\s*(\d{1,2})\s+('+month_pattern+r')\s+(\d{4})\b',q,re.I)
    if compact:
        d1,d2,mon,y=compact.groups(); mon=mon.lower(); m=(MONTHS.index(mon) if mon in MONTHS else EN_MONTHS.index(mon))+1
        try: return [date(int(y),m,int(d1)).isoformat(),date(int(y),m,int(d2)).isoformat()]
        except ValueError: raise ScopeError('Data non valida.')
    # Range with shared year but separately named months/days.
    shared=re.search(r'\b(\d{1,2})\s+('+month_pattern+r')\s+(?:al|to|[-–])\s+(\d{1,2})\s+('+month_pattern+r')\s+(\d{4})\b',q,re.I)
    if shared:
        d1,m1,d2,m2,y=shared.groups()
        month_num=lambda m:(MONTHS.index(m.lower()) if m.lower() in MONTHS else EN_MONTHS.index(m.lower()))+1
        try:return [date(int(y),month_num(m1),int(d1)).isoformat(),date(int(y),month_num(m2),int(d2)).isoformat()]
        except ValueError:raise ScopeError('Data non valida.')
    exact=re.findall(r'\b(\d{1,2})\s+('+month_pattern+r')\s+(\d{4})\b',q,re.I)
    if exact:
        try: return [date(int(y),(MONTHS.index(mon.lower()) if mon.lower() in MONTHS else EN_MONTHS.index(mon.lower()))+1,int(d)).isoformat() for d,mon,y in exact]
        except ValueError: raise ScopeError('Data non valida.')
    for i,words in enumerate(zip(MONTHS,EN_MONTHS),1):
        m=re.search(r'\b(?:'+ '|'.join(words)+r')\s+(\d{4})\b',q,re.I)
        if m and not re.search(r'\d{1,2}\s+(?:'+ '|'.join(words)+r')',q,re.I):
            y=int(m[1]); return [date(y,i,1).isoformat(),date(y,i,calendar.monthrange(y,i)[1]).isoformat()]
    return []


def infer_intent(q):
    q=q.lower()
    if re.search(r'confront|compar|versus|rispetto al periodo',q) or (re.search(r'rispetto alla',q) and not re.search(r'baseline|pm[ _-]?plan|piano',q)): return 'comparison'
    # Broad work-quantity questions are productivity requests even when also asking about delays.
    if re.search(r'\bquant[oa]\s+(?:lavoro|produzione)\b|\bquant[ei]\s+unit[àa]\b|\b(?:lavoro|produzione)\s+(?:svolt[oa]|compiut[oa]|eseguit[oa]|realizzat[oa])\b|\b(?:attivit[àa]|lavorazioni)\s+(?:(?:sono|erano)\s+state\s+)?(?:svolte|eseguite|realizzate)\b',q): return 'productivity'
    if re.search(r'ritard|delay|scostament|behind schedule',q): return 'delay'
    if re.search(r'produttivit|productivity|quantit|quantity|quanto.*install|quanto.*fatt',q): return 'productivity'
    if re.search(r'ferm|stopp|zero|chiusur|closed|no production',q): return 'stoppages'
    if re.search(r'curv|avanzament|progress',q): return 'progress'
    if re.search(r'not[ae]\b|motiv|ragion|stato dichiar|reason',q): return 'status'
    if re.search(r'copertura|coverage|(?:dati|storico|periodi|date) (?:sono )?disponibil|quali dati',q): return 'coverage'
    if re.search(r'quale (?:nodo|lavorazione)|cerca (?:la |le |una )?(?:attivit|lavoraz)|search activit',q): return 'search'
    return 'overview'


def resolve(question, extracted, sites, context):
    q=question.casefold(); e=dict(extracted or {}); latest=(context.get('latest') or {}).get('scope',{})
    # Model can resolve free text; hard mentions and ISO dates are deterministic overrides.
    plants=sorted({r['plant_name'] for r in sites})
    explicit=plant_matches(question,sites)
    if len(explicit)>1: raise ScopeError('Indica un solo impianto per indagine; puoi aprire una seconda analisi per l’altro.')
    plant=explicit[0] if explicit else e.get('plant')
    aliases=plant_matches(str(plant),sites) if plant else []
    alias=aliases[0] if len(aliases)==1 else None
    if plant and not alias: raise ScopeError(f'Impianto non riconosciuto. Disponibili: {", ".join(plants)}.')
    plant=alias or latest.get('plant')
    if not plant: raise ScopeError('Quale impianto vuoi analizzare? '+', '.join(plants)+'.')
    options=[r for r in sites if r['plant_name']==plant]
    plot_match=area_matches(question,sites,plant)
    if len(plot_match)>1: raise ScopeError('Indica una sola area per indagine.')
    plot=plot_match[0] if plot_match else None
    changed=bool(latest.get('plant') and latest.get('plant')!=plant)
    extracted_plot=e.get('plot')
    if changed and not plot and len(options)==1: extracted_plot=None
    plot=plot or extracted_plot or (latest.get('plot') if not changed else None)
    if plot and not any(r['plot_name'].casefold()==str(plot).casefold() for r in options):
        raise ScopeError(f'Plot {plot} non valido per {plant}. Disponibili: '+', '.join(r['plot_name'] for r in options)+'.')
    if not plot and len(options)==1: plot=options[0]['plot_name']
    if not plot: raise ScopeError('Quale area di '+plant+'? '+', '.join(r['plot_name'] for r in options)+'.')
    site=next(r for r in options if r['plot_name'].casefold()==str(plot).casefold())
    plot=site['plot_name']; same=latest.get('plant')==plant and latest.get('plot')==plot
    dates=explicit_dates(q); start=e.get('start'); end=e.get('end'); cs=e.get('compare_start'); ce=e.get('compare_end')
    intent=e.get('intent') or infer_intent(q)
    if intent=='unsupported': raise ScopeError('Questo agente è dedicato alla diagnostica storica del dataset, non a previsioni o cause ipotetiche.')
    if dates:
        start=dates[0]; end=dates[1] if len(dates)>1 else start
        if len(dates)>=4: cs,ce=dates[2:4]
    relative=bool(re.search(r'precedente|successiv|scors[ao]|previous|following|next week|last week',q))
    follow=bool(re.search(r'quell[aoe]|stess[aoei]|precedente|successiv|again|same|that week|come prima|prima analisi|approfond|confront',q)) or bool(e.get('use_memory'))
    if not dates and same and follow and latest.get('start') and latest.get('end'):
        old_start=date.fromisoformat(latest['start']); old_end=date.fromisoformat(latest['end'])
        if not start or relative: start,end=old_start.isoformat(),old_end.isoformat()
        if relative:
            if re.search(r'precedente|scors[ao]|previous|last week',q): sign=-1
            else: sign=1
            span=7 if re.search(r'settiman|week',q) else (old_end-old_start).days+1
            ns=(old_start+timedelta(days=span*sign)).isoformat(); ne=(old_end+timedelta(days=span*sign)).isoformat()
            if intent=='comparison' or re.search(r'confront|compar',q): cs,ce=ns,ne
            else: start,end=ns,ne
    # No implicit period: the dialogue gate can resolve explicit requests for the latest recorded dates.
    coverage_start=site.get('first_day') or site.get('first_actual'); coverage_end=site.get('last_day') or site.get('last_actual')
    if not coverage_start or not coverage_end: raise ScopeError('Nessuna copertura storica per il perimetro scelto.')
    defaulted=not (start or end)
    if defaulted: raise ScopeError('A quale periodo ti riferisci? Indica un giorno o un intervallo di date.')
    start=start or end; end=end or start
    def check(a,b):
        try: a,b=date.fromisoformat(a),date.fromisoformat(b)
        except (ValueError,TypeError): raise ScopeError('Intervallo non interpretabile: usa date AAAA-MM-GG.')
        if a>b or ((b-a).days>366 and intent not in ('coverage','search')): raise ScopeError('Intervallo invertito o superiore a 367 giorni.')
        return a.isoformat(),b.isoformat()
    start,end=check(start,end)
    if intent=='comparison':
        if not cs or not ce: raise ScopeError('Per confrontare periodi servono due intervalli oppure un riferimento alla settimana precedente/successiva.')
        cs,ce=check(cs,ce)
    else: cs=ce=None
    node=e.get('node_id'); nm=re.search(r'\b(?:nodo|node|wbs)\s*#?\s*(\d+)\b',q)
    if nm: node=int(nm[1])
    elif same and follow and not e.get('activity'): node=node or latest.get('node_id')
    plan='BASELINE' if 'baseline' in q else 'PM_PLAN' if re.search(r'pm[ _-]?plan',q) else (latest.get('plan','AUTO') if same and follow and not dates else 'AUTO')
    if plan not in ('AUTO','BASELINE','PM_PLAN'): plan='AUTO'
    return dict(plant=plant,plot=plot,plant_id=site['plant_id'],plot_id=site['plot_id'],aggregate=site['aggregate'],start=start,end=end,compare_start=cs,compare_end=ce,node_id=node,activity=e.get('activity'),plan=plan,intent=intent,coverage_start=coverage_start,coverage_end=coverage_end,defaulted=defaulted,memory_used=bool(latest and (not explicit or (not plot_match and same) or (follow and not dates))))
