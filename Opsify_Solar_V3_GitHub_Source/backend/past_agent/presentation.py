"""Italian, user-facing historical summaries, derived exclusively from verified tool output.
The model selects facts; this layer verbalizes them without another inference or invented facts.
Technical evidence and original trace remain available separately.
"""
from collections import Counter, defaultdict
from decimal import Decimal
from datetime import date
import re

MONTHS = ('gennaio','febbraio','marzo','aprile','maggio','giugno','luglio','agosto','settembre','ottobre','novembre','dicembre')
UNITS = {'%':'%','ha':'ha (ettari)','mc':'m³','ml':'m lineari','mq':'m²','unit':'unità','trees':'alberi'}
DAY_WORDS = {
    'positive':'con almeno una quantità positiva registrata',
    'conventional':'classificati come chiusura convenzionale (assenza di dati sorgenti)',
    'declared_closed':'con quantità a zero e stato dichiarato chiuso',
    'zero_uncertain':'con quantità a zero di provenienza incerta',
    'missing':'senza registrazioni di quantità',
    'incomplete':'con misure incomplete',
    'negative':'con valori negativi e nessuna quantità positiva',
}
DELAY_WORDS = {
    'DA_INIZIARE_IN_RITARDO':'da iniziare, già in ritardo',
    'IN_CORSO_IN_RITARDO':'in corso, indietro rispetto al piano',
    'COMPLETATA_IN_RITARDO':'completata oltre la scadenza prevista',
    'DA_INIZIARE':'non ancora iniziata, prima della data di inizio prevista',
    'IN_CORSO':'in corso, non in ritardo secondo il piano',
    'COMPLETATA':'completata entro la scadenza',
    'NON_VALUTABILE':'non valutabile con i dati disponibili',
}
PLAN_WORDS = {'PM_PLAN':'piano operativo (PM_PLAN)','BASELINE':'piano di riferimento iniziale (BASELINE)','AUTO':'piano disponibile'}
INTENT_TOOL = {'stoppages':'stoppages','delay':'delays','productivity':'productivity','progress':'progress','status':'daily_status','comparison':'compare','search':'search_activities','coverage':'coverage'}
LIMIT = 8


def clean(value):
    """Treat source text as text, not Markdown links or formatting."""
    return re.sub(r'([\\`*_\[\]<>|])', r'\\\1', str(value or '').replace('\n',' ').replace('\r',' ')).strip()


def day(value):
    try:
        d = date.fromisoformat(str(value)); return f'{d.day} {MONTHS[d.month-1]} {d.year}'
    except (ValueError,TypeError): return 'data non disponibile'


def period(a,b):
    try:
        x,y = date.fromisoformat(str(a)),date.fromisoformat(str(b))
        if x==y:return 'il '+day(a)
        if x.year==y.year and x.month==y.month:return f'dal {x.day} al {y.day} {MONTHS[y.month-1]} {y.year}'
        return f'dal {day(a)} al {day(b)}'
    except (ValueError,TypeError):return 'nel periodo indicato'


def num(value,dec=4):
    if value is None:return 'non disponibile'
    return f'{value:,.{dec}f}'.rstrip('0').rstrip('.').replace(',','@').replace('.',',').replace('@','.')


def quantity(value,unit):
    if value is None:return 'non disponibile'
    u=UNITS.get(unit,clean(unit) or '(unità non specificata)')
    return f'{num(value)}{u}' if unit=='%' else f'{num(value)} {u}'


def percent(value):return 'non disponibile' if value is None else num(100*value,2)+'%'


def activity(row,full=False):
    path=str(row.get('wbs_path') or row.get('task_name') or '').split(' || ')
    if not any(path):return f"attività n. {row['node_id']}" if row.get('node_id') is not None else 'attività indicata'
    return clean(' › '.join(path) if full else path[-1])


def order_rows(ev,selected,rows):
    priorities={str(e.get('key')):selected.index(e['id']) for e in ev.get('events',[]) if e.get('id') in selected}
    return sorted(rows,key=lambda r:priorities.get(str(r.get('node_id',r.get('ref_date'))),len(selected)))


def days_text(counts):
    return '; '.join(f"**{n} {'giorno' if n==1 else 'giorni'}** {DAY_WORDS[k].replace('classificati','classificato') if n==1 else DAY_WORDS[k]}" for k in DAY_WORDS if (n:=counts.get(k,0))) or 'nessuna giornata valutabile'


def omitted(n,shown,what):
    return f'\n\nSono mostrate {shown} di {n} {what}; le altre sono consultabili nei dati a supporto.' if n>shown else ''


def stoppages(ev,scope,selected):
    counts=ev.get('counts',{})
    if not counts:return 'Non ci sono giornate valutabili per questa analisi.'
    result=f"Nei **{sum(counts.values())} giorni di calendario** (fine settimana inclusi) ho trovato: {days_text(counts)}."
    events=ev.get('events',[])
    if events:
        chosen=sorted(events,key=lambda e:(0 if e.get('id') in selected else 1,e.get('start','')))[:LIMIT]
        items=[f"- {period(e['start'],e['end']).capitalize()}: {e['days']} {'giorno' if e['days']==1 else 'giorni'} {DAY_WORDS[e['type']].replace('classificati','classificato') if e['days']==1 else DAY_WORDS[e['type']]}" for e in chosen if e.get('type') in DAY_WORDS and 'start' in e and 'end' in e]
        if items:result+='\n\n**Giornate da approfondire**\n\n'+'\n'.join(items)+omitted(len(events),len(items),'sequenze di giornate')
    weekdays=ev.get('weekday_counts')
    if weekdays and weekdays!=counts:result+='\n\nConsiderando soltanto lunedì–venerdì (senza escludere festività): '+days_text(weekdays)+'.'
    if any(counts.get(k) for k in ('conventional','zero_uncertain','missing','incomplete','declared_closed')):result+='\n\nUna quantità a zero o una giornata priva di dati non dimostra, da sola, un fermo operativo effettivo.'
    return result


def status(ev,scope,selected):
    rows=ev.get('rows',[])
    if not rows:return 'Non ho trovato stati o note di cantiere registrati in questo periodo.'
    c=Counter(r.get('site_status_name') or 'non specificato' for r in rows)
    result=f"Ho trovato **{len(rows)} registrazioni giornaliere di stato**: "+', '.join(f'{n} con stato «{clean(k)}»' for k,n in c.items())+'.'
    reasons=Counter(r.get('reason_name') for r in rows if r.get('reason_name') and str(r['reason_name']).casefold()!='n/a')
    if reasons:result+=' I motivi dichiarati nel registro sono '+', '.join(f'«{clean(k)}» ({n} registrazioni)' for k,n in reasons.items())+'.'
    meaningful=[r for r in rows if r.get('notes') or (r.get('reason_name') and str(r['reason_name']).casefold()!='n/a')]
    chosen=order_rows(ev,selected,meaningful)[:LIMIT]
    if chosen:
        parts=[]
        for r in chosen:
            text=f"- **{day(r.get('ref_date'))}**: stato «{clean(r.get('site_status_name')) or 'non specificato'}»."
            if r.get('reason_name') and str(r['reason_name']).casefold()!='n/a':text+=f" Motivo registrato: «{clean(r['reason_name'])}»."
            if r.get('notes'):text+=f" Nota: «{clean(r['notes'])}»."
            parts.append(text)
        result+='\n\n'+'\n'.join(parts)+omitted(len(meaningful),len(chosen),'registrazioni con note o motivi')
    result+='\n\nQueste sono le informazioni dichiarate nel registro; non dimostrano un nesso causale con eventuali ritardi.'
    return result


def productivity(ev,scope,selected):
    rows=order_rows(ev,selected,ev.get('stats',[]))
    if not rows:return 'Non ho trovato quantità registrate per le attività richieste.'
    def describe(r,full=False):
        u=r.get('unit_code'); a=activity(r,full); total=quantity(r.get('total'),u)
        n=r.get('recorded_days',0); pos=r.get('positive_days',0)
        details=f"Per la lavorazione **{a}** "+('non ci sono valori misurati.' if r.get('total') is None else f'risulta un totale registrato di **{total}**.')
        if n==1 and pos==1:details+=" È presente una misura positiva."
        else:details+=f" {n} {'giorno' if n==1 else 'giorni'} con misura, di cui {pos} con quantità positiva."
        if n>1 and r.get('mean_recorded') is not None:details+=f" Media: {quantity(r['mean_recorded'],u)} al giorno con misura."
        if pos and r.get('mean_positive') is not None and pos!=n:details+=f" Nei soli giorni con quantità positiva, media di {quantity(r['mean_positive'],u)} al giorno."
        return details
    if len(rows)==1 and (scope.get('node_id') is not None or ev.get('activity')):
        result=describe(rows[0]); path=str(rows[0].get('wbs_path') or '').split(' || ')
        if len(path)>1:result+='\n\nLa lavorazione appartiene al gruppo: '+clean(' › '.join(path[:-1]))+'.'
        configured=ev.get('activity') or {}
        if configured.get('node_id')==rows[0].get('node_id') and configured.get('target') is not None:
            result+=f" L’obiettivo complessivo configurato per questa attività è {quantity(configured['target'],configured.get('unit_code'))}; non è la quantità prevista per il solo periodo richiesto."
    elif scope.get('node_id') is None and not scope.get('activity'):return work_quantities(ev,scope,selected)
    else:result="\n".join("- "+describe(r,True) for r in rows[:LIMIT])+omitted(len(rows),LIMIT,"attività")
    if any(r.get('recorded_days',0)>1 or r.get('positive_days',0)!=r.get('recorded_days',0) for r in rows):result+='\n\nLe medie considerano soltanto i giorni con una misura registrata, che può includere zeri convenzionali.'
    if len(rows)>1:result+=' Le quantità di attività differenti non vengono sommate.'
    return result


# Only the explicit item-count unit contributes to the headline. Other physical
# measures (including tree counts) retain their original meaning in the evidence.
# This is a count of recorded operations/items, NOT a measure of overall progress.
COUNT_UNIT = 'unit'


def short_work_name(row):
    name=activity(row)
    # Conservative display aliases for exact catalog names; original WBS is in evidence.
    aliases={
        'monitoring system trackers - dboxes':'Sistema di monitoraggio dei tracker – D-box',
        'site mobilization':'Allestimento del cantiere',
        'backfill and compact trenches (around transformer station)':'Riempimento e compattazione delle trincee attorno alla cabina di trasformazione',
        'impluvium buffer zone (fascia tampone impluvi)':'Fascia tampone degli impluvi',
        'reforestation (riforestazione)':'Riforestazione',
        'shrubland area and buffer strip (area e fascia arbustiva)':'Area e fascia arbustiva',
    }
    return aliases.get(name.casefold(),name)


def work_quantities(ev,scope,selected):
    rows=ev.get('stats',[])
    if not rows:return 'Non ho trovato quantità registrate per le lavorazioni nel periodo.'
    measured=[r for r in rows if r.get('total') is not None]
    active=[r for r in measured if r.get('positive_days',0)>0]
    corrections=[r for r in measured if r.get('total')!=0 and r not in active]
    zero=[r for r in measured if r.get('total')==0 and r not in active]
    if not measured:return 'Non ci sono misure disponibili per quantificare il lavoro svolto.'
    relevant=active+corrections
    counts=[r for r in measured if r.get('unit_code')==COUNT_UNIT]
    counted_activity=any(r.get('unit_code')==COUNT_UNIT for r in relevant)
    other=[r for r in relevant if r.get('unit_code')!=COUNT_UNIT]
    if counted_activity:
        total=sum((Decimal(str(r['total'])) for r in counts),Decimal(0))
        result=f"Sono state registrate **{num(total)} unità di lavoro** complessive per le lavorazioni misurate a conteggio."
        if any(r.get('total',0)<0 for r in counts) or any(r.get('positive_days',0)>0 and r['total']<=0 for r in counts):result+=' Il totale è al netto delle rettifiche registrate.'
    elif relevant:
        result='Non è disponibile un totale in unità di lavoro conteggiabili per le lavorazioni con quantità registrate.'
    else:
        result='Non risultano quantità positive registrate nel periodo. Le misure disponibili sono pari a zero.'
    n=len(active)
    if n:result+=f" **{n} {'lavorazione presenta' if n==1 else 'lavorazioni presentano'} quantità positive.**"
    if active:
        chosen=order_rows(ev,selected,active)[:LIMIT]
        items=[]
        for r in chosen:
            name=short_work_name(r)
            if r.get('unit_code')==COUNT_UNIT:
                detail=f"{num(r['total'])} unità di lavoro registrate"
                if r['total']<=0:detail+=' (saldo netto)'
            else:detail='quantità disponibile nei dati a supporto'
            items.append(f"- **{name}** — {detail}.")
        result+='\n\n**Lavorazioni svolte**\n\n'+'\n'.join(items)+omitted(len(active),len(chosen),'lavorazioni con quantità positive')
    if corrections:
        chosen=corrections[:LIMIT]
        result+='\n\n**Rettifiche registrate**\n\n'+'\n'.join(f"- {short_work_name(r)} — "+(f"{num(r['total'])} unità di lavoro" if r.get('unit_code')==COUNT_UNIT else 'quantità nei dati a supporto')+'.' for r in chosen)+omitted(len(corrections),len(chosen),'rettifiche')
    details=[]
    if zero:details.append(f"{len(zero)} {'altra lavorazione presenta' if len(zero)==1 else 'altre lavorazioni presentano'} quantità registrate a zero")
    missing=len(rows)-len(measured)
    if missing:details.append(f"{missing} {'lavorazione senza misure' if missing==1 else 'lavorazioni senza misure'} disponibili")
    if details:result+='\n\n'+'; '.join(details).capitalize()+'.'
    if other:result+='\n\nLe lavorazioni misurate con altre unità non sono incluse nel totale: le quantità originali restano consultabili nei dati a supporto.'
    return result


def work_delays(ev,scope,selected):
    rows=ev.get('rows',[])
    if not rows:return f"Non ho dati sufficienti per stabilire quali lavorazioni fossero in ritardo al {day(scope.get('end'))}."
    current=[r for r in rows if r.get('classification') in ('DA_INIZIARE_IN_RITARDO','IN_CORSO_IN_RITARDO')]
    completed=[r for r in rows if r.get('classification')=='COMPLETATA_IN_RITARDO']
    unknown=[r for r in rows if r.get('classification')=='NON_VALUTABILE']
    result=f"Al **{day(scope.get('end'))}**, risultano **{len(current)} {'lavorazione ancora in ritardo' if len(current)==1 else 'lavorazioni ancora in ritardo'}** e **{len(completed)} {'già completata' if len(completed)==1 else 'già completate'} oltre la scadenza**."
    plans=sorted({r.get('reference_curve') for r in rows if r.get('reference_curve') in PLAN_WORDS})
    if plans:
        labels={'PM_PLAN':'piano operativo','BASELINE':'piano di riferimento iniziale','AUTO':'piano disponibile'}
        result+=' Riferimento: '+', '.join(labels[p] for p in plans)+'.'
    if current:
        # Prioritize jobs already underway, then those not yet started.
        chosen=sorted(order_rows(ev,selected,current),key=lambda r:r['classification']!='IN_CORSO_IN_RITARDO')[:LIMIT]
        items=[]
        for r in chosen:
            text=f"- **{short_work_name(r)}** — "+('da avviare, in ritardo' if r['classification']=='DA_INIZIARE_IN_RITARDO' else 'in corso, indietro rispetto al piano')
            if r['classification']=='IN_CORSO_IN_RITARDO' and r.get('actual') is not None and r.get('planned') is not None:text+=f" ({percent(r['actual'])} effettivo, {percent(r['planned'])} previsto)"
            items.append(text+'.')
        result+='\n\n'+'\n'.join(items)+omitted(len(current),len(chosen),'lavorazioni ancora in ritardo')
    if completed:result+='\n\nL’elenco delle lavorazioni già completate oltre la scadenza è nei dati a supporto.'
    if unknown:result+=f" Per {len(unknown)} lavorazioni lo stato non è valutabile."
    result+='\n\nLa situazione dei ritardi si riferisce alla fine del periodo, secondo i piani archiviati nei dati.'
    return result


def delays(ev,scope,selected):
    rows=ev.get('rows',[])
    if not rows:return 'Non posso valutare i ritardi alla data richiesta: non ci sono attività valutabili con i riferimenti disponibili. '+clean(ev.get('summary'))
    counts=Counter(r.get('classification') for r in rows)
    late=[r for r in rows if str(r.get('classification','')).endswith('_IN_RITARDO')]
    result=f"Al **{day(scope.get('end'))}**, risultano **{len(late)} attività in ritardo su {len(rows)} esaminate**."
    if counts.get('NON_VALUTABILE'):result+=f" Per {counts['NON_VALUTABILE']} attività i dati non sono sufficienti a stabilire lo stato rispetto al piano."
    result+='\n\n'+ '; '.join(f"{n} {DELAY_WORDS.get(k,clean(k))}" for k,n in counts.items())+'.'
    detail=order_rows(ev,selected,rows if len(rows)==1 else late)
    if detail:
        parts=[]
        for r in detail[:LIMIT]:
            a=f"- **{activity(r,True)}**: {DELAY_WORDS.get(r.get('classification'),clean(r.get('classification')))}."
            if r.get('actual') is not None:
                a+=f" Avanzamento registrato {percent(r['actual'])}"
                if r.get('actual_ref_date') and r['actual_ref_date']!=scope.get('end'):a+=f" (ultimo punto del {day(r['actual_ref_date'])})"
            if r.get('planned') is not None:
                a+=f"; previsto {percent(r['planned'])} secondo il {PLAN_WORDS.get(r.get('reference_curve'),clean(r.get('reference_curve')) or 'riferimento disponibile')}"
                if r.get('plan_ref_date') and r['plan_ref_date']!=scope.get('end'):a+=f" (ultimo punto del {day(r['plan_ref_date'])})"
                elif not r.get('plan_ref_date') and r.get('planned')==0:a+=' (nessun punto del piano disponibile entro la data; zero ricostruito dal riferimento valido)'
            if r.get('delta_pp') is not None:a+=f"; differenza {num(r['delta_pp'],2)} punti percentuali"
            a=a.rstrip('.')+'.'
            if r.get('reference_end'):a+=f" Fine prevista: {day(r['reference_end'])}."
            if r.get('completion_date'):a+=f" Prima data di completamento registrata: {day(r['completion_date'])}."
            parts.append(a)
        result+='\n\n**Lavorazioni da considerare**\n\n'+'\n'.join(parts)+omitted(len(detail),len(parts),'attività')
    result+='\n\nIl confronto ricostruisce la situazione usando i piani presenti nello storico fornito, non le loro eventuali revisioni passate. I dati non consentono di attribuire automaticamente una causa ai ritardi.'
    return result


def progress(ev,scope,selected):
    rows=ev.get('rows',[])
    by={}
    for r in rows:
        if r.get('progress') is not None and (not scope.get('coverage_end') or r['ref_date']<=scope['coverage_end']):by.setdefault(r['curve_name'],[]).append(r)
    actual=sorted(by.get('ACTUAL',[]),key=lambda r:r['ref_date'])
    if not actual:return 'Non ci sono punti di avanzamento effettivo disponibili nel periodo. Non posso stabilire come siano proseguiti i lavori.'
    label=activity(ev['activity'],True) if ev.get('activity') else ('attività n. '+str(ev['scope']['node_id']) if ev.get('scope',{}).get('node_id') else 'il cantiere (avanzamento aggregato e pesato)')
    first,last=actual[0],actual[-1]
    if first['ref_date']==last['ref_date']:result=f"Per **{label}**, l'avanzamento effettivo registrato il {day(last['ref_date'])} è **{percent(last['progress'])}**. È disponibile un solo punto nel periodo."
    else:result=f"Per **{label}**, l'avanzamento effettivo è passato dal **{percent(first['progress'])}** del {day(first['ref_date'])} al **{percent(last['progress'])}** del {day(last['ref_date'])}: una variazione di {num((last['progress']-first['progress'])*100,2)} punti percentuali."
    plan=scope.get('plan','AUTO')
    if plan=='AUTO':plan='PM_PLAN' if by.get('PM_PLAN') else 'BASELINE'
    plans={r['ref_date']:r for r in by.get(plan,[])}
    paired=[r for r in actual if r['ref_date'] in plans]
    if paired:
        a=paired[-1];p=plans[a['ref_date']];gap=(a['progress']-p['progress'])*100
        result+=f"\n\nIl {day(a['ref_date'])}, ultima data confrontabile, il {PLAN_WORDS[plan]} prevedeva **{percent(p['progress'])}**, rispetto al **{percent(a['progress'])}** effettivo. "
        if abs(gap)<1e-10:result+='I due valori coincidono.'
        else:result+=f"La differenza è di **{num(abs(gap),2)} punti percentuali {'in meno' if gap<0 else 'in più'}** rispetto al piano."
    else:result+='\n\nNon ci sono punti del piano confrontabili alla stessa data con l’avanzamento effettivo.'
    return result


def compare(ev,scope,selected):
    rows=ev.get('rows',[]); node=ev.get('scope',{}).get('node_id')
    if not rows:return 'Non ci sono registrazioni confrontabili nei due periodi.'
    pieces=[]
    for p,a,b in [('A',scope.get('start'),scope.get('end')),('B',scope.get('compare_start'),scope.get('compare_end'))]:
        subset=[r for r in rows if r.get('period')==p]
        if node is None:desc=days_text(Counter(r['classification'] for r in subset if 'classification' in r))
        else:
            vals=[r['value'] for r in subset if r.get('value') is not None]
            unit=subset[0].get('unit_code') if subset else None
            desc=f"totale registrato **{quantity(sum(vals),unit)}**, media {quantity(sum(vals)/len(vals),unit)} al giorno con misura ({len(vals)} giorni)" if vals else 'nessuna misura registrata'
        pieces.append(f"- **{period(a,b).capitalize()}**: {desc}.")
    prefix='Confrontando le due finestre storiche' + (f" per **{activity(ev.get('activity') or next((r for r in rows if r.get('wbs_path')),{'node_id':node}),True)}**" if node is not None else '') + ':'
    return prefix+'\n\n'+'\n'.join(pieces)+'\n\nI periodi possono avere durata e copertura differenti. Le assenze di dati non equivalgono a produzione zero.'


def search(ev,scope,selected):
    rows=ev.get('rows',[])
    if not rows:return 'Non ho trovato attività corrispondenti. Prova con un altro nome della lavorazione.'
    return 'Nel registro delle lavorazioni ho trovato queste possibili corrispondenze:\n\n'+'\n'.join(f"- **{activity(r,True)}** — attività n. {r['node_id']}"+(f"; unità di misura: {UNITS.get(r['unit_code'],clean(r['unit_code']))}" if r.get('unit_code') else '; gruppo di attività') for r in rows[:LIMIT])+ '\n\nPuoi indicarmi il numero dell’attività (scrivendo, ad esempio, «nodo '+str(rows[0]['node_id'])+'»), così posso analizzarla senza confonderla con altre lavorazioni.'


def coverage(ev,scope,selected):
    return f"Per l'area scelta sono disponibili dati storici {period(scope.get('coverage_start'),scope.get('coverage_end'))}. Questo è l’intervallo di copertura, non una garanzia che ogni giorno contenga misure." 

RENDERERS={'stoppages':stoppages,'daily_status':status,'productivity':productivity,'delays':delays,'progress':progress,'compare':compare,'search_activities':search,'coverage':coverage}
HEADINGS={'stoppages':'Giornate di lavoro e chiusure','daily_status':'Stati e note di cantiere','productivity':'Quantità e produttività','delays':'Ritardi rispetto al piano','progress':'Avanzamento dei lavori','compare':'Confronto tra periodi','search_activities':'Attività trovate','coverage':'Dati disponibili'}


def render_answer(scope,evidence,selected_ids=(),status='ok'):
    selected=list(selected_ids or [])
    place=clean(scope.get('plant'))+' · '+clean(scope.get('plot'))
    if scope.get('aggregate'):place+=' (intero impianto)'
    parts=[f"Ho esaminato lo storico di **{place}**, {period(scope.get('start'),scope.get('end'))}."]
    if scope.get('defaulted'):parts.append('Non avendo indicato una data, ho considerato l’ultima settimana di calendario disponibile nei dati.')
    # Context is already explicit in the heading; no repetitive memory notice in normal chat.
    if any((scope.get('coverage_start') and a and a<scope['coverage_start']) or (scope.get('coverage_end') and b and b>scope['coverage_end']) for a,b in [(scope.get('start'),scope.get('end')),(scope.get('compare_start'),scope.get('compare_end'))]):parts.append('**Attenzione:** parte dell’intervallo è fuori dalla copertura dei dati; per quei giorni non posso ricostruire gli eventi.')
    if status=='clarification':
        searches=[e for e in evidence if e['tool']=='search_activities']
        if searches:
            parts.append(search(searches[-1],scope,selected));return '\n\n'.join(parts)
    primary=INTENT_TOOL.get(scope.get('intent'))
    broad_work=(primary=='productivity' and scope.get('node_id') is None and not scope.get('activity') and not scope.get('aggregate') and any(e['tool']=='productivity' for e in evidence))
    if broad_work:
        prod=next(e for e in evidence if e['tool']=='productivity')
        parts.append(work_quantities(prod,scope,selected))
        delay=next((e for e in evidence if e['tool']=='delays'),None)
        parts.append('**Situazione dei ritardi**\n\n'+(work_delays(delay,scope,selected) if delay else 'I ritardi non sono stati verificati in questa analisi.'))
        if status=='partial':parts.append('Alcune verifiche non sono state completate.')
        return '\n\n'.join(parts)
    # Prefer the tool that directly answers the user's question, then other substantive results.
    ordered=sorted(evidence,key=lambda e:0 if e['tool']==primary else 1 if e['tool'] not in ('coverage','search_activities') else 2)
    if primary!='search_activities' and any(e['tool'] not in ('coverage','search_activities') for e in ordered):ordered=[e for e in ordered if e['tool']!='search_activities']
    if primary!='coverage' and any(e['tool']!='coverage' for e in ordered):ordered=[e for e in ordered if e['tool']!='coverage']
    for ev in ordered:
        tool=ev['tool']; renderer=RENDERERS.get(tool)
        if not renderer:continue
        if ev.get('source')=='non_applicabile':body='L’area indicata rappresenta l’intero impianto. Per questa analisi occorre scegliere un’area operativa. Per l’intero impianto sono disponibili le curve di avanzamento.'
        else:body=renderer(ev,scope,selected)
        parts.append((f'**{HEADINGS[tool]}**\n\n' if len(ordered)>1 else '')+body)
    if status=='partial':parts.append('**Analisi parziale:** non sono riuscito a completare tutte le verifiche richieste. Puoi provare a formulare una domanda più specifica.')
    return '\n\n'.join(parts)


def display_result(result):
    """Upgrade saved V2 responses on read, without rewriting the history or database."""
    if result.get('presentation_version')==2 or not result.get('scope') or not result.get('evidence') or result.get('status') not in ('ok','partial','clarification'):return result
    try:
        answer=render_answer(result['scope'],result['evidence'],result.get('selected_ids',[]),result['status'])
    except (KeyError,ValueError,TypeError,AttributeError):
        # Never lose the old conversation if an older saved result has a different schema.
        return {**result,'answer':'Questa analisi appartiene a una versione precedente. Puoi riaprire i dati a supporto o ripetere la domanda per ottenere una nuova sintesi.','technical_answer':result.get('answer')}
    return {**result,'answer':answer,'technical_answer':result.get('technical_answer',result.get('answer')),'presentation_version':2}
