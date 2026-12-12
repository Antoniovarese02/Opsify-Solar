"""Deterministic dialogue boundary: only grounded perimeter slots may reach SQL.
Cross-chat recall is opt-in. Pending clarification is stored in the assistant message,
not in the global profile. The SLM can interpret the task, but never invent the scope.
"""
import re
from datetime import date, timedelta
from .scope import ScopeError, infer_intent, resolve, MONTHS, EN_MONTHS
from .names import plant_matches, area_matches, choices
from .temporal import fragment, missing_year, with_year, dates_for, missing_month, with_month

STRONG_REF = re.compile(r'\b(?:quell[aoei]\s+(?:settiman[ae]|period[oi]|giornat[ae]|giorn[oi]|cantier[ei]|are[ae]|plot|analis[ei]|attivit[àa])|stess[aoei]\s+(?:settiman[ae]|period[oi]|giornat[ae]|giorn[oi]|cantier[ei]|are[ae]|plot|analis[ei]|attivit[àa])|(?:ultima|precedente|scorsa)\s+(?:analisi|chat|conversazione)|(?:analisi|chat|conversazione)\s+(?:precedente|scorsa)|riprendi|come prima|as before|same (?:week|day|period|site|plot)|that (?:week|day|period)|previous (?:analysis|chat))\b',re.I)
CROSS_REF = re.compile(r'\b(?:altra chat|(?:chat|conversazione)\s+(?:precedente|scorsa)|(?:precedente|scorsa)\s+(?:chat|conversazione)|previous chat)\b',re.I)
LATEST_REF = re.compile(r'\b(?:ultim[ao]\s+(?:analisi|chat|conversazione)|(?:analisi|chat|conversazione)\s+(?:precedente|scorsa)|(?:precedente|scorsa)\s+(?:analisi|chat|conversazione)|riprendi|previous (?:analysis|chat))\b',re.I)
RELATIVE = re.compile(r'\b(?:precedente|successiv[ao]|scors[ao]|previous|following|next week|last week)\b',re.I)
AVAILABLE = re.compile(r'\b(?:ultim[ao]\s+(?:settiman[ae]|periodo|giorno)\s+(?:disponibile|registrat[ao])|(?:ultima|ultimo)\s+(?:settiman[ae]|giorno)\s+(?:dei dati|nello storico)|intero storico|tutto lo storico|tutti i dati disponibili)\b',re.I)
FOLLOW = re.compile(r'^\s*(?:e\s+|invece\b|anche\b|approfondisci\b|mostrami anche\b|and\s+|what about\b|ecco\b)',re.I)
SCOPE_ONLY = re.compile(r'^\s*(?:(?:e|invece|anche|ma|per|nel|nella|in|il|la)\s+)*(?:(?:plot|area|zona)\s+[a-z0-9]|[abc])(?:\s+invece)?[?.!\s]*$',re.I)
TASK_WORDS = re.compile(r'\b(?:analizz\w*|mostrami|dimmi|confront\w*|cosa|quali|quanto|quanta|perché|why|show|find|compare|riepilog\w*)\b',re.I)
PLANT_FIELDS=('plant','plot','start','end','compare_start','compare_end','node_id','plan','intent','activity')

class Clarification(ScopeError):
    def __init__(self, message, pending=None):
        super().__init__(message)
        self.pending=pending


def mentions(text,sites):
    p=plant_matches(text,sites)
    if len(p)>1:raise Clarification('Puoi indicarmi un solo cantiere per questa analisi: '+choices(p)+'?')
    plots=area_matches(text,sites,p[0] if p else None)
    if len(plots)>1:raise Clarification('Quale area vuoi analizzare? '+choices(plots)+'?')
    return (p[0] if p else None,plots[0] if plots else None)


def _short_reply(text,sites):
    # Accept standalone selections; a new question or new investigation does not silently inherit a draft.
    if re.search(r'\b(?:analizz|mostrami|dimmi|confront|cosa|quali|quanto|perché|why|show|find|compare)\w*\b',text,re.I):return False
    p,plot=mentions(text,sites)
    if p or plot or area_matches(text,sites,allow_short=True):return True
    if re.search(r'\b(?:nodo|node|wbs)\s*#?\s*\d+\b',text,re.I):return True
    return bool(re.search(r'\b(?:'+ '|'.join(MONTHS+EN_MONTHS)+r'|\d{4})\b',text,re.I) or AVAILABLE.search(text) or RELATIVE.search(text))


def unique_coverage_year(sites,slots):
    """Use a year only when the catalog establishes a single historical year.

    Never narrow the requested interval or infer a month from dataset coverage.
    If plot is unresolved, require a consistent year across all possible areas.
    """
    candidates=[r for r in sites if r['plant_name']==slots.get('plant') and (not slots.get('plot') or r['plot_name']==slots['plot'])]
    if not candidates:return None
    years=set()
    for r in candidates:
        a=r.get('first_day') or r.get('first_actual');b=r.get('last_day') or r.get('last_actual')
        if not a or not b:return None
        ya,yb=int(a[:4]),int(b[:4])
        if ya!=yb:return None
        years.add(ya)
    return next(iter(years)) if len(years)==1 else None


def prepare(question,sites,context,history):
    """Return (scope, effective question, selected memory episode). No SLM input is used here."""
    q=question.strip(); plant,plot=mentions(q,sites)
    selected=None; draft=None; memory_used=False
    try: temporal=fragment(q)
    except ScopeError as exc: temporal={'kind':'invalid','error':str(exc)}
    last=(history[-1]['content'] if history and history[-1]['role']=='assistant' else {})
    if not isinstance(last,dict):last={}
    pending=last.get('pending_scope') if last.get('status')=='clarification' else None
    node_match=re.search(r'\b(?:nodo|node|wbs)\s*#?\s*(\d+)\b',q,re.I)
    # WBS disambiguation already has a verified complete scope.
    if not pending and last.get('status')=='clarification' and last.get('scope') and node_match and _short_reply(q,sites):
        pending={'slots':last['scope'],'request':history[-2]['content'] if len(history)>1 else q,'missing':['node_id']}
    if pending and (_short_reply(q,sites) or FOLLOW.search(q) or SCOPE_ONLY.fullmatch(q) or (temporal and not TASK_WORDS.search(q))) and not (plant and pending.get('slots',{}).get('plant') not in (None,plant)):
        draft=pending
    same=context.get('latest_in_thread') or next((e for e in context.get('episodes',[]) if e.get('same_thread')),None)
    # Backward compatibility for test callers that pass only latest.
    if not same and (context.get('latest') or {}).get('same_thread'):same=context['latest']
    short_candidates=area_matches(q,sites,(same or {}).get('scope',{}).get('plant'),allow_short=True) if same and not plant else []
    if not plot and len(short_candidates)==1 and not TASK_WORDS.search(q) and not temporal:plot=short_candidates[0]
    explicit_ref=bool(STRONG_REF.search(q))
    same_follow=bool(same and (FOLLOW.search(q) or SCOPE_ONLY.fullmatch(q) or (plot and not TASK_WORDS.search(q)) or (not plant and temporal and not TASK_WORDS.search(q) and infer_intent(q)=='overview') or (not plant and infer_intent(q) not in ('overview','unsupported')) or (not plant and RELATIVE.search(q) and re.search(r'\b(?:settiman|period|giorn|week|day)',q,re.I))))
    if not draft and (explicit_ref or same_follow):
        if same and not CROSS_REF.search(q) and not LATEST_REF.search(q):selected=same
        elif explicit_ref:
            eps=[e for e in context.get('episodes',[]) if not CROSS_REF.search(q) or not e.get('same_thread')]
            eps=[e for e in eps if (not plant or e['scope'].get('plant')==plant) and (not plot or e['scope'].get('plot')==plot)]
            if eps:
                # Explicit latest picks newest matching investigation; an unspecified reference to multiple scopes is ambiguous.
                unique={(e['scope'].get('plant'),e['scope'].get('plot'),e['scope'].get('start'),e['scope'].get('end')) for e in eps}
                if len(unique)>1 and not LATEST_REF.search(q):
                    raise Clarification('Ho trovato più analisi precedenti. A quale cantiere, area e periodo ti riferisci? Puoi anche scrivere «riprendi l’ultima analisi».',{'request':q,'slots':{'intent':infer_intent(q)},'missing':['plant','plot','start','end']})
                selected=eps[0]
        # A change of plot within the same conversation is a slot update, not a new task.
        if selected and plant and selected['scope'].get('plant')!=plant:selected=None
    base=(draft or {}).get('slots') or (selected or {}).get('scope') or {}
    slots={k:base.get(k) for k in PLANT_FIELDS if base.get(k) is not None}
    effective=((draft.get('request','')+'\n'+q).strip() if draft else q)
    old_temporal=(draft or {}).get('temporal')
    year_hint=(draft or {}).get('year_hint')
    # V2.2 pending messages did not persist partial dates separately. Recover them from the request.
    if draft and 'temporal' not in draft and not (slots.get('start') and slots.get('end')):
        try: old_temporal=fragment(draft.get('request',''))
        except ScopeError: old_temporal=None
    scope_only=bool(selected and same_follow and infer_intent(q)=='overview' and not TASK_WORDS.search(q) and (temporal or plot or SCOPE_ONLY.fullmatch(q) or AVAILABLE.search(q) or RELATIVE.search(q)))
    if not draft:
        # A new request retains only relevant context, not the previous intent or an unrelated WBS selection.
        slots['intent']=base.get('intent','overview') if scope_only else infer_intent(q)
        if scope_only:
            effective='Richiesta precedente: '+selected.get('question','')+'\nModifica del contesto: '+q
        if not scope_only or slots['intent']!='comparison':
            slots.pop('compare_start',None);slots.pop('compare_end',None)
        if not scope_only and not re.search(r'\b(?:stess[ao]\s+(?:attivit[àa]|lavorazione)|quell[ao]\s+(?:attivit[àa]|lavorazione)|same activity)\b',q,re.I):
            slots.pop('node_id',None);slots.pop('activity',None)
    else:
        # A bare letter is valid only when replying to an area clarification.
        if FOLLOW.search(q) and infer_intent(q)!='overview':slots['intent']=infer_intent(q)
        if not plot and 'plot' in draft.get('missing',[]):
            candidates=area_matches(q,sites,slots.get('plant'),allow_short=True)
            if len(candidates)==1:plot=candidates[0]
    if not plot and same_follow:
        candidates=area_matches(q,sites,slots.get('plant'),allow_short=True)
        if len(candidates)==1:plot=candidates[0]
    if plant and slots.get('plant') and slots['plant']!=plant:
        for k in ('plot','start','end','compare_start','compare_end','node_id','activity'):slots.pop(k,None)
    if plant:slots['plant']=plant
    if plot and slots.get('plot') and slots['plot']!=plot:
        for k in ('node_id','activity'):slots.pop(k,None)
    if plot:slots['plot']=plot
    if node_match:slots.update(node_id=int(node_match[1]),activity=None)
    if 'baseline' in q.casefold():slots['plan']='BASELINE'
    elif re.search(r'pm[ _-]?plan',q,re.I):slots['plan']='PM_PLAN'
    if AVAILABLE.search(q):
        slots['available_request']=q
        for k in ('start','end','compare_start','compare_end'):slots.pop(k,None)
        old_temporal=None
    elif draft and base.get('available_request'):slots['available_request']=base['available_request']
    def ask(message,missing):
        raise Clarification(message,{'request':effective[-4000:],'slots':slots,'missing':missing,'temporal':old_temporal,'year_hint':year_hint})
    # Merge a year-only answer with the incomplete fragment, including drafts created by V2.2.
    if not temporal and draft and old_temporal and missing_year(old_temporal):
        # An answer may supply an area and year together, e.g. 'plot B, 2026'.
        y=re.search(r'\b((?:19|20)\d{2})\b',q)
        if y:temporal={'kind':'year','year':int(y[1])}
    if temporal and temporal['kind']=='year' and old_temporal and old_temporal.get('parts') and draft:
        y=temporal['year']
        if missing_year(old_temporal):temporal=with_year(old_temporal,y)
        else:temporal={**old_temporal,'parts':[{**p,'year':y} for p in old_temporal['parts']]}
    elif temporal and temporal['kind']=='month' and old_temporal and missing_month(old_temporal) and draft:
        # A month/year clarification completes the previously supplied day endpoints.
        p=temporal['parts'][0]
        temporal=with_month(old_temporal,p['month'])
        if p.get('year'):temporal={**temporal,'parts':[{**part,'year':p['year']} for part in temporal['parts']]}
    elif not temporal and old_temporal and draft:
        temporal=old_temporal
    if temporal and temporal['kind']=='invalid':
        old_temporal=None
        slots.pop('start',None);slots.pop('end',None);ask(temporal['error']+' Puoi indicarmi nuovamente il periodo?', ['start','end'])
    if temporal and temporal['kind']=='year':
        # A standalone year without a prior month/day is insufficient for a short historical analysis.
        year_hint=temporal['year'];old_temporal=None
        slots.pop('start',None);slots.pop('end',None)
        ask(f'Ho registrato l’anno **{year_hint}**. Quale mese, giorno o intervallo vuoi analizzare?', ['start','end'])
    if temporal and any(p.get('month') is None for p in temporal.get('parts',[])):
        # A bare day can inherit its endpoint month from the confirmed interval.
        anchor=base.get('start' if temporal['kind']=='start' else 'end') or (base.get('end') if temporal['kind']=='start' else base.get('start'))
        if anchor:
            dt=date.fromisoformat(anchor)
            temporal={**temporal,'parts':[{**p,'month':p.get('month') or dt.month,'year':p.get('year') or dt.year} for p in temporal['parts']]}
        elif missing_month(temporal):
            # Keep days even when the month is still unknown.
            coverage_year=unique_coverage_year(sites,slots)
            if missing_year(temporal) and (year_hint or coverage_year):temporal=with_year(temporal,year_hint or coverage_year)
            old_temporal=temporal
            ds=[str(p['day']) for p in temporal.get('parts',[]) if p.get('day') is not None]
            yy={p.get('year') for p in temporal.get('parts',[])}
            label=('dal '+ds[0]+' al '+ds[-1]) if len(ds)>1 else ('il '+ds[0] if ds else '')
            year_label=(' del '+str(next(iter(yy)))) if len(yy)==1 and None not in yy else ''
            ask(f'Ho registrato il periodo **{label}{year_label}**. Di quale mese si tratta?'+(' Indicami anche l’anno.' if missing_year(temporal) else ''), ['month']+(['year'] if missing_year(temporal) else []))
    if temporal and missing_year(temporal):
        # Infer the year only from an already confirmed, unambiguous in-thread/reference interval.
        years={v[:4] for v in (base.get('start'),base.get('end')) if v}
        if year_hint:temporal=with_year(temporal,year_hint)
        elif len(years)==1 and (selected or draft):temporal=with_year(temporal,int(next(iter(years))))
        # If context is a cross-year interval, do not overwrite that ambiguity.
        elif not years:
            coverage_year=unique_coverage_year(sites,slots)
            if coverage_year:temporal=with_year(temporal,coverage_year)
    if temporal and missing_year(temporal):
        old_temporal=temporal
        # Keep a confirmed first comparison period; never silently reuse old dates for a new period.
        if not (draft and 'compare_start' in draft.get('missing',[])):
            for k in ('start','end','compare_start','compare_end'):
                if (k=='end' and temporal['kind']=='start') or (k=='start' and temporal['kind']=='end'):continue
                slots.pop(k,None)
        ask('Ho capito le date che hai indicato. **Di quale anno si tratta?**', ['year']+(['compare_start','compare_end'] if draft and 'compare_start' in draft.get('missing',[]) else ['start','end']))
    if temporal:
        old_temporal=None
        try:dates=dates_for(temporal)
        except ScopeError as exc:
            slots.pop('start',None);slots.pop('end',None);ask(str(exc)+' Puoi indicarmi nuovamente il periodo?', ['start','end'])
        kind=temporal['kind']
        # 'Ritardi al 24 luglio' is a snapshot date, not an interval extension.
        if kind=='end' and temporal.get('edge')=='al' and not scope_only and slots['intent']=='delay' and not (draft and 'end' in draft.get('missing',[]) and slots.get('start')):kind='day'
        if draft and 'compare_start' in draft.get('missing',[]) and slots.get('start') and len(dates)<=2:
            slots.update(compare_start=dates[0],compare_end=dates[-1])
        elif kind=='start' and (selected or draft or not slots.get('end')):
            slots['start']=dates[0]
            # Preserve the old end, or request it if this is a genuinely new interval.
            if not slots.get('end'):
                ask(f"Ho registrato la data iniziale **{date.fromisoformat(dates[0]).strftime('%d/%m/%Y')}**. Fino a quale giorno vuoi analizzare il cantiere?", ['end'])
            if slots['start']>slots['end']:
                slots.pop('end',None);ask('La nuova data iniziale è successiva alla precedente data finale. Fino a quale giorno vuoi estendere l’analisi?', ['end'])
        elif kind=='end' and (selected or (draft and slots.get('start')) or temporal.get('edge','').startswith('fino')):
            slots['end']=dates[0]
            if not slots.get('start') or slots['start']>slots['end']:
                slots.pop('start',None);ask('Da quale giorno deve partire questo intervallo?', ['start'])
        elif draft and draft.get('missing')==['end'] and len(dates)==1 and slots.get('start'):
            slots['end']=dates[0]
        elif draft and draft.get('missing')==['start'] and len(dates)==1 and slots.get('end'):
            slots['start']=dates[0]
        else:
            slots.update(start=dates[0],end=dates[1] if len(dates)>1 else dates[0]);slots.pop('compare_start',None);slots.pop('compare_end',None)
            if len(dates)==4:slots.update(compare_start=dates[2],compare_end=dates[3])
            elif len(dates)>2:ask('Non ho identificato due intervalli completi. Puoi indicarmi le date di entrambi i periodi?', ['compare_start','compare_end'])
    elif (selected or draft) and RELATIVE.search(q) and re.search(r'\b(?:settiman[ae]|period[oi]|giorn[oi]|week|day)\b',q,re.I) and slots.get('start') and slots.get('end'):
        a,b=date.fromisoformat(slots['start']),date.fromisoformat(slots['end'])
        direction=-1 if re.search(r'precedente|scors[ao]|previous|last week',q,re.I) else 1
        shift=7 if re.search(r'settiman|week',q,re.I) else (b-a).days+1
        start,end=[(x+timedelta(days=shift*direction)).isoformat() for x in (a,b)]
        if slots['intent']=='comparison':slots.update(compare_start=start,compare_end=end)
        else:slots.update(start=start,end=end)
    missing=[]
    if slots.get('plant') and not any(r['plant_name']==slots['plant'] for r in sites):
        slots.pop('plant',None);slots.pop('plot',None)
        ask('Il cantiere ricordato non è più disponibile. Scegli tra '+choices(r['plant_name'] for r in sites)+'.',['plant','plot'])
    if not slots.get('plant'):missing.append('plant')
    options=[r for r in sites if r['plant_name']==slots.get('plant')]
    if options and slots.get('plot') and slots['plot'] not in {r['plot_name'] for r in options}:
        bad=slots.pop('plot');ask(f"L’area {bad} non è disponibile a {slots['plant']}. Quale scegli tra "+', '.join(r['plot_name'] for r in options)+'?', ['plot'])
    if not slots.get('plot') and len(options)==1:slots['plot']=options[0]['plot_name']
    if not slots.get('plot'):missing.append('plot')
    site=next((r for r in options if r['plot_name']==slots.get('plot')),None)
    if site and not (site.get('first_day') or site.get('first_actual')):
        ask(f"Per **{slots['plant']} · {slots['plot']}** non risultano ancora registrazioni storiche. Puoi scegliere un’altra area o riprovare dopo l’importazione dei dati.", ['plot'])
    if site and not (slots.get('start') and slots.get('end')) and (slots.get('available_request') or slots.get('intent') in ('coverage','search')):
        a=site.get('first_day') or site.get('first_actual');b=site.get('last_day') or site.get('last_actual')
        if a and b:
            ar=slots.get('available_request','')
            if re.search(r'ultim[ao].*giorno',ar,re.I):a=b
            elif re.search(r'ultim[ao]',ar,re.I):a=max(a,(date.fromisoformat(b)-timedelta(days=6)).isoformat())
            slots.update(start=a,end=b)
    if not slots.get('start'):missing.append('start')
    if not slots.get('end'):missing.append('end')
    if missing:
        if 'plant' in missing:ask('Da quale cantiere vuoi partire? Disponibili: '+choices(r['plant_name'] for r in sites)+'.',missing)
        if 'plot' in missing:
            message=f"Certo! Quale area di **{slots['plant']}** vuoi analizzare? Puoi scegliere "+', '.join('**'+r['plot_name']+'**' for r in options if not r.get('aggregate'))+'.'
            if any(r.get('aggregate') for r in options):message+=' Per l’avanzamento complessivo puoi anche indicare l’intero impianto.'
            if 'start' in missing:message+='\n\n**A quale periodo ti riferisci?** Puoi indicarmi un giorno o un intervallo, ad esempio con due date complete.'
            ask(message,missing)
        ask(f"Va bene, **{slots['plant']} · {slots['plot']}**. A quale periodo ti riferisci? Indica un giorno, un mese con l’anno o un intervallo di date.",missing)
    if slots['intent']=='comparison' and draft and not slots.get('compare_start') and RELATIVE.search(effective) and re.search(r'\b(?:settiman[ae]|period[oi]|giorn[oi]|week|day)\b',effective,re.I):
        a,b=date.fromisoformat(slots['start']),date.fromisoformat(slots['end'])
        direction=-1 if re.search(r'precedente|scors[ao]|previous|last week',effective,re.I) else 1
        shift=7 if re.search(r'settiman|week',effective,re.I) else (b-a).days+1
        slots.update(compare_start=(a+timedelta(days=shift*direction)).isoformat(),compare_end=(b+timedelta(days=shift*direction)).isoformat())
    if slots['intent']=='comparison' and not (slots.get('compare_start') and slots.get('compare_end')):ask('Con quale altro periodo vuoi fare il confronto? Indicami le date del secondo intervallo.', ['compare_start','compare_end'])
    try:
        scope=resolve(slots.get('plan','AUTO'),slots,sites,{})
    except ScopeError as exc:
        # A replacement interval must replace both endpoints, not silently use invalid old dates.
        slots.pop('start',None);slots.pop('end',None);slots.pop('compare_start',None);slots.pop('compare_end',None)
        ask(str(exc)+' Puoi indicarmi nuovamente le date?', ['start','end'])
    memory_used=bool(selected and any(k not in ('intent','plan','activity') and base.get(k) is not None and scope.get(k)==base[k] for k in ('plant','plot','start','end','node_id')))
    scope['memory_used']=memory_used
    return scope,effective,selected
