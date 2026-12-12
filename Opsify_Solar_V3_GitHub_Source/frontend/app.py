"""Chat-first Streamlit interface. Technical diagnostics are opt-in for the exam."""
import json
import os
import re
from collections import Counter
from datetime import date
import requests
import pandas as pd
import streamlit as st

st.set_page_config(page_title='Opsify Solar | Assistente di cantiere',page_icon='☀️',layout='wide',initial_sidebar_state='expanded')
API=os.getenv('API_URL','http://localhost:8000')

st.markdown('''<style>
[data-testid="stMainBlockContainer"] {max-width: 930px; padding-top: 2rem; padding-bottom: 5rem;}
[data-testid="stSidebar"] [data-testid="stSidebarContent"] {padding-top: 1.15rem;}
[data-testid="stChatMessage"] {padding: 1rem .5rem; border-radius: 14px;}
[data-testid="stChatMessage"] p {line-height: 1.65;}
[data-testid="stSidebar"] [data-testid="stRadio"] label {font-size: .9rem;}
[data-testid="stChatInput"] {border-radius: 16px;}
[data-testid="stMarkdownContainer"] h1 {letter-spacing: -.045em;}
[data-testid="stCaptionContainer"] {line-height: 1.4;}
</style>''',unsafe_allow_html=True)

TOOL_LABELS={'coverage':'Copertura dei dati','search_activities':'Attività di lavoro','stoppages':'Giornate di lavoro e chiusure','daily_status':'Stati e note di cantiere','delays':'Ritardi rispetto al piano','productivity':'Quantità e produttività','progress':'Avanzamento dei lavori','compare':'Confronto tra periodi'}
UNITS={'%':'%','ha':'ettari','mc':'m³','ml':'m lineari','mq':'m²','unit':'unità','trees':'alberi'}
DAY_LABELS={'positive':'Quantità positiva','conventional':'Chiusura convenzionale (assenza di dati sorgenti)','declared_closed':'Zero, stato dichiarato chiuso','zero_uncertain':'Zero di provenienza incerta','missing':'Nessuna registrazione di quantità','incomplete':'Misure incomplete','negative':'Valori negativi senza positivi'}
DELAY_LABELS={'DA_INIZIARE_IN_RITARDO':'Da iniziare, in ritardo','IN_CORSO_IN_RITARDO':'In corso, in ritardo','COMPLETATA_IN_RITARDO':'Completata oltre la scadenza','DA_INIZIARE':'Da iniziare','IN_CORSO':'In corso, non in ritardo','COMPLETATA':'Completata entro la scadenza','NON_VALUTABILE':'Non valutabile'}
CURVE_LABELS={'ACTUAL':'Avanzamento effettivo','PM_PLAN':'Piano operativo (PM_PLAN)','BASELINE':'Piano iniziale (BASELINE)'}
MODE_LABELS={'agent':'Assistente completo','no_memory':'Senza memoria (ablation)','no_semantic':'Solo ricerca lessicale (ablation)','fixed':'Pipeline fissa (controllo)'}
MONTHS=('gennaio','febbraio','marzo','aprile','maggio','giugno','luglio','agosto','settembre','ottobre','novembre','dicembre')


def pretty_date(value):
    try:
        d=date.fromisoformat(str(value));return f'{d.day} {MONTHS[d.month-1]} {d.year}'
    except (ValueError,TypeError):return '—'


def short_date(value):
    try:return date.fromisoformat(str(value)).strftime('%d/%m/%Y')
    except (ValueError,TypeError):return '—'


def span(scope):
    if scope.get('start')==scope.get('end'):return pretty_date(scope.get('start'))
    return f"{short_date(scope.get('start'))} – {short_date(scope.get('end'))}"


def req(method,path,**kwargs):
    r=requests.request(method,API+path,timeout=2400,**kwargs)
    if not r.ok:
        try:msg=r.json().get('detail',r.text)
        except Exception:msg=r.text
        raise RuntimeError(f'{r.status_code}: {msg}')
    return r.json()


def friendly_error(exc,message):
    st.error(message)
    if st.session_state.get('expert_mode'):
        with st.expander('Informazioni per la risoluzione del problema'):st.code(str(exc))


def data_table(rows,columns,transform=None):
    if not rows:return
    df=pd.DataFrame(rows)
    if transform:df=transform(df)
    keys=[key for key in columns if key in df.columns]
    if keys:st.dataframe(df[keys].rename(columns=columns),hide_index=True,use_container_width=True)


def humanize(df):
    df=df.copy()
    if 'ref_date' in df:df['ref_date']=df['ref_date'].map(short_date)
    if 'wbs_path' in df:df['wbs_path']=df['wbs_path'].fillna('').str.replace(' || ',' › ',regex=False)
    if 'unit_code' in df:df['unit_code']=df['unit_code'].map(lambda x:UNITS.get(x,x))
    if 'classification' in df:df['classification']=df['classification'].map(lambda x:DAY_LABELS.get(x,DELAY_LABELS.get(x,x)))
    for key in ('actual','planned','progress'):
        if key in df:df[key]=(pd.to_numeric(df[key],errors='coerce')*100).round(2)
    if 'curve_name' in df:df['curve_name']=df['curve_name'].map(lambda x:CURVE_LABELS.get(x,x))
    if 'reference_curve' in df:df['reference_curve']=df['reference_curve'].map(lambda x:CURVE_LABELS.get(x,x))
    for key in ('evaluated_on','reference_end','completion_date','first_day','last_day','first_actual','last_actual'):
        if key in df:df[key]=df[key].map(short_date)
    if 'period' in df:df['period']=df['period'].map({'A':'Primo periodo','B':'Secondo periodo'})
    return df


def show_data(ev,scope):
    tool=ev.get('tool');rows=ev.get('rows',[])
    st.markdown('**'+TOOL_LABELS.get(tool,'Registrazioni')+'**')
    if not rows:
        st.caption('Nessuna registrazione da mostrare.');return
    if tool=='productivity':
        data_table(ev.get('stats',[]),{'wbs_path':'Attività','unit_code':'Unità','total':'Totale registrato','recorded_days':'Giorni con misura','positive_days':'Giorni con quantità positiva','mean_recorded':'Media / giorno con misura','mean_positive':'Media / giorno positivo'},humanize)
        st.caption('Quantità giornaliere registrate')
        data_table(rows,{'ref_date':'Data','wbs_path':'Attività','unit_code':'Unità','value':'Quantità'},humanize)
    elif tool=='stoppages':
        data_table(rows,{'ref_date':'Data','classification':'Situazione registrata','site_status_name':'Stato dichiarato','reason_name':'Motivo dichiarato','notes':'Note'},humanize)
    elif tool=='daily_status':
        data_table(rows,{'ref_date':'Data','site_status_name':'Stato dichiarato','reason_name':'Motivo dichiarato','notes':'Note'},humanize)
    elif tool=='delays':
        data_table(rows,{'wbs_path':'Attività','classification':'Situazione','actual':'Effettivo (%)','planned':'Previsto (%)','delta_pp':'Differenza (punti %)','reference_curve':'Piano utilizzato','reference_end':'Fine prevista','completion_date':'Completamento registrato'},humanize)
    elif tool=='progress':
        df=pd.DataFrame(rows)
        if {'ref_date','curve_name','progress'}<=set(df.columns):
            end=(scope or {}).get('coverage_end')
            df=df[df['ref_date']<=end] if end else df
            if not df.empty:
                chart=df.pivot_table(index='ref_date',columns='curve_name',values='progress',aggfunc='first')*100
                chart=chart.rename(columns=CURVE_LABELS)
                if not chart.empty:st.line_chart(chart,y_label='Avanzamento (%)',x_label='Data')
                data_table(df.to_dict('records'),{'ref_date':'Data','curve_name':'Tipo di avanzamento','progress':'Avanzamento (%)'},humanize)
    elif tool=='compare':
        data_table(rows,{'period':'Periodo','ref_date':'Data','wbs_path':'Attività','unit_code':'Unità','value':'Quantità','classification':'Situazione registrata','site_status_name':'Stato dichiarato','notes':'Note'},humanize)
    elif tool=='search_activities':
        data_table(rows,{'node_id':'Numero attività','wbs_path':'Lavorazione','unit_code':'Unità','target':'Obiettivo'},humanize)
    elif tool=='coverage':
        data_table(rows,{'plant_name':'Cantiere','plot_name':'Area','first_day':'Prima registrazione','last_day':'Ultima registrazione','first_actual':'Primo avanzamento','last_actual':'Ultimo avanzamento'},humanize)


def show_result(r,expert):
    st.markdown(r.get('answer','Nessuna risposta disponibile.'))
    evidence=r.get('evidence',[]);scope=r.get('scope') or {}
    if evidence:
        with st.expander('Dati a supporto',expanded=False):
            st.caption('Registrazioni utilizzate per costruire la risposta. Le tabelle possono contenere più dettagli della sintesi.')
            for i,ev in enumerate(evidence):
                if i:st.divider()
                show_data(ev,scope)
    if expert and (evidence or r.get('trace')):
        with st.expander('Modalità esame · Traccia, query e metriche',expanded=False):
            a,b,c,d=st.columns(4)
            a.metric('Tool',len(evidence));b.metric('Chiamate SLM',r.get('model_calls',0));c.metric('Token',r.get('tokens',0));d.metric('Latenza',f"{r.get('latency_s',0):.2f} s")
            st.caption(f"Configurazione: {MODE_LABELS.get(r.get('mode'),r.get('mode'))} · Stato: {r.get('status')}")
            if r.get('fallback_used') and r.get('mode')!='fixed':st.warning('Fallback di sicurezza usato: non tutte le chiamate sono state scelte dal modello.')
            if r.get('technical_answer'):st.markdown(r['technical_answer'])
            st.markdown('**Traccia delle azioni**')
            for t in r.get('trace',[]):
                st.write(f"{t.get('stage')} · {t.get('action','')} · {t.get('status')}");st.json(t,expanded=False)
            for ev in evidence:
                st.divider();st.markdown(f"**{ev['id']} · {ev['tool']}**")
                st.caption(ev.get('source',''));st.write(ev.get('summary'));st.json(ev.get('scope',{}),expanded=False)
                for query in ev.get('queries',[]):
                    st.code(query['sql'],language='sql');st.json({'parameters':query['params']},expanded=False)
                if ev.get('rows'):
                    df=pd.DataFrame(ev['rows']);st.dataframe(df,use_container_width=True,hide_index=True)
                    st.download_button('Scarica dati CSV',df.to_csv(index=False).encode(),file_name=f"{ev['tool']}_{ev['id']}.csv",mime='text/csv',key=f"csv_{r['run_id']}_{ev['id']}")
                if ev.get('events'):st.dataframe(pd.DataFrame(ev['events']),hide_index=True)
            if r.get('run_id'):
                st.download_button('Esporta analisi completa (JSON)',json.dumps(r,ensure_ascii=False,indent=2).encode(),file_name=f"analisi_{r['run_id']}.json",mime='application/json',key='json_'+r['run_id'])


with st.sidebar:
    st.markdown('## ☀️ Opsify Solar')
    st.caption('Il tuo assistente per i cantieri')
    with st.expander('Impostazioni',expanded=False):
        user=st.text_input('Profilo',value=st.session_state.get('profile','demo'),max_chars=64,help='Mantieni lo stesso profilo per ritrovare conversazioni e contesto. È un identificativo locale, non un account autenticato.',key='profile_input').strip()
        expert=st.toggle('Modalità esame',value=st.session_state.get('expert_mode',False),key='expert_toggle',help='Mostra strumenti, query, metriche, memoria e configurazioni sperimentali.')
        st.session_state.expert_mode=expert
        mode='agent'
        if expert:mode=st.selectbox('Configurazione sperimentale',list(MODE_LABELS),format_func=MODE_LABELS.get)
        if not re.fullmatch(r'[A-Za-z0-9_-]{1,64}',user):st.warning('Usa lettere, numeri, trattini o underscore per il profilo.');st.stop()
        if user!=st.session_state.get('profile'):
            st.session_state.profile=user;st.session_state.pop('thread',None)
        if expert:
            confirm=st.checkbox('Confermo di voler eliminare le chat e la memoria di questo profilo')
            if st.button('Elimina cronologia e memoria',disabled=not confirm):
                try:req('DELETE',f'/memory/{user}');st.session_state.pop('thread',None);st.session_state.pop('chat_choice_'+user,None);st.rerun()
                except Exception as exc:friendly_error(exc,'Non sono riuscito a eliminare la cronologia.')
    try:
        threads=req('GET',f'/threads/{user}')
        choice_key='chat_choice_'+user
        if st.session_state.pop('refresh_chat_choice_'+user,False):st.session_state.pop(choice_key,None)
        if st.button('＋ Nuova chat',use_container_width=True,type='primary') or not threads:
            st.session_state.thread=req('POST','/threads',json={'user_id':user})['thread_id'];st.session_state[choice_key]=st.session_state.thread;st.rerun()
        byid={r['id']:r['title'] for r in threads};ids=list(byid)
        if st.session_state.get('thread') not in ids:st.session_state.thread=ids[0]
        if st.session_state.get(choice_key) not in ids:st.session_state[choice_key]=st.session_state.thread
        st.caption('LE TUE CONVERSAZIONI')
        thread=st.radio('Conversazioni salvate',ids,format_func=lambda x:byid[x],key=choice_key,label_visibility='collapsed')
        st.session_state.thread=thread
        # Deletion is available to all users; confirmation avoids accidental loss.
        delete_key='delete_pending_'+user
        if st.session_state.get(delete_key)!=thread:st.session_state.pop(delete_key,None)
        if st.session_state.get(delete_key)==thread:
            st.warning('Eliminare questa conversazione e la memoria collegata? Non potrai recuperarla.')
            yes,no=st.columns(2)
            if yes.button('Elimina',key='confirm_delete_'+thread,use_container_width=True,type='primary'):
                req('DELETE',f'/threads/{user}/{thread}')
                st.session_state.pop('thread',None);st.session_state.pop(delete_key,None)
                # Radio key cannot be modified after widget creation: clear before the next render.
                st.session_state['refresh_chat_choice_'+user]=True
                st.rerun()
            if no.button('Annulla',key='cancel_delete_'+thread,use_container_width=True):
                st.session_state.pop(delete_key,None);st.rerun()
        elif st.button('🗑 Elimina questa chat',key='delete_'+thread,use_container_width=True):
            st.session_state[delete_key]=thread;st.rerun()
        ctx=req('GET',f'/memory/{user}/{thread}')
        p=ctx.get('profile') or {}
        st.divider()
        current=(ctx.get('latest_in_thread') or {}).get('scope') or {}
        st.caption('CONTESTO DI QUESTA CHAT')
        if current:
            st.markdown(f"**{current.get('plant')} · {current.get('plot')}**")
            st.caption(span(current))
        else:st.caption('Nessuna analisi in questa chat. Le precedenti vengono recuperate solo su richiesta.')
        if expert:
            with st.expander('Memoria persistente'):
                st.json(p,expanded=False)
                st.caption(f"Episodi recenti: {len(ctx.get('episodes',[]))}")
                for ep in ctx.get('episodes',[])[:5]:st.text(ep['question'][:100])
        st.caption('Dati storici · Profilo locale')
    except Exception as exc:
        friendly_error(exc,'L’assistente non è ancora raggiungibile. Verifica che il servizio sia avviato e ricarica la pagina.');st.stop()

st.title('Assistente di cantiere')
try: live_catalog=req('GET','/catalog')
except Exception: live_catalog=[]
site_names=sorted({r['plant_name'] for r in live_catalog})
st.caption((' · '.join(site_names)+' · ' if site_names else '')+'Fermi, ritardi, lavorazioni e avanzamento')
try:history=req('GET',f'/threads/{user}/{thread}')
except Exception as exc:friendly_error(exc,'Non sono riuscito a caricare questa conversazione. Ricarica la pagina.');st.stop()

suggestion=None
if not history:
    st.markdown('### Cosa vuoi sapere sui cantieri?')
    st.markdown('Scrivimi come parleresti a un collega. Posso ricostruire cosa è successo in un periodo, cercare una lavorazione e confrontare i dati con il piano.')
    st.caption('Prova una di queste domande')
    # Generic prompts work for arbitrary catalog names; offer a per-site prompt for every current plant.
    examples=[('Quali cantieri posso analizzare?','Quali cantieri posso analizzare?'),('Quali attività erano in ritardo?','Quali attività erano in ritardo?'),('Quanta produzione è stata registrata?','Quanta produzione è stata registrata?'),('Come avanzavano i lavori?','Come avanzavano i lavori?')]
    examples.extend((f'Cosa è successo a {name}?',f'Cosa è successo a {name}?') for name in site_names)
    cols=st.columns(2)
    for i,(label,prompt) in enumerate(examples):
        with cols[i%2]:
            if st.button(label,key='example_'+str(i),use_container_width=True):suggestion=prompt
    if p:
        if st.button('Riprendi l’ultima analisi e confrontala con la settimana precedente',use_container_width=True):suggestion='Riprendi l’ultima analisi e confronta quella settimana con la settimana precedente.'
    with st.expander('Quali cantieri e periodi posso consultare?'):
        try:
            data_table(live_catalog,{'plant_name':'Cantiere','plot_name':'Area','first_day':'Prima registrazione giornaliera','last_day':'Ultima registrazione giornaliera','first_actual':'Primo avanzamento','last_actual':'Ultimo avanzamento'},humanize)
            st.caption('L’intervallo non garantisce che ci siano dati per ogni singolo giorno.')
        except Exception as exc:friendly_error(exc,'Non sono riuscito a caricare l’elenco dei cantieri.')

for m in history:
    with st.chat_message(m['role']):
        if m['role']=='user':st.write(m['content'])
        else:show_result(m['content'],expert)

question=st.chat_input('Chiedimi qualcosa sui cantieri…',max_chars=2000) or suggestion
if question and question.strip():
    with st.chat_message('user'):st.write(question)
    with st.chat_message('assistant'):
        with st.spinner('Sto consultando lo storico del cantiere…'):
            try:req('POST','/ask',json={'user_id':user,'thread_id':thread,'question':question.strip(),'mode':mode});st.rerun()
            except Exception as exc:friendly_error(exc,'Non sono riuscito a completare la ricerca. Prova di nuovo o formula una domanda più specifica.')
