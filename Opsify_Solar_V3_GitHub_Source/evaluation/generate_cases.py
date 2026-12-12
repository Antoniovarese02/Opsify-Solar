"""Deterministic design of 100 evaluation scenarios (not model-generated gold)."""
import json
from datetime import date,timedelta
from pathlib import Path

cases=[]

def add(category,q,plant=None,plot=None,a=None,b=None,tool=None,node=None,plan='AUTO',compare=None,setup=None,status='ok'):
    scope={'plant':plant,'plot':plot,'start':a,'end':b or a,'node_id':node,'plan':plan}
    if compare:scope.update(compare_start=compare[0],compare_end=compare[1])
    cases.append(dict(id=f'Q{len(cases)+1:03d}',category=category,question=q,expected_status=status,expected_scope=scope if plant else None,expected_tool=tool,setup=setup))

R='Ramacca';S='SORBOLO 2 BESS'
# 20 stoppages including gaps, weekends, convention and cold-start.
windows=[('PLOT A','2025-10-13','2025-10-17'),('PLOT B','2025-11-03','2025-11-07'),('PLOT C','2025-12-22','2025-12-28'),('PLOT A','2026-01-05','2026-01-11'),('PLOT B','2026-02-02','2026-02-06'),('PLOT C','2026-03-16','2026-03-20'),('PLOT A','2026-04-06','2026-04-12'),('PLOT B','2026-05-04','2026-05-08'),('PLOT C','2026-06-08','2026-06-12'),('PLOT A','2026-07-01','2026-07-10'),('PLOT B','2026-07-20','2026-07-24'),('PLOT C','2026-08-03','2026-08-07'),('PLOT B','2026-08-24','2026-08-28'),('PLOT A','2026-08-31','2026-09-04'),('PLOT C','2026-09-04','2026-09-04'),('PLOT B','2026-09-05','2026-09-10')]
for i,(plot,a,b) in enumerate(windows):
    q=(f'Individua fermi e giornate a zero a Ramacca {plot} dal {a} al {b}, distinguendo le chiusure convenzionali e i dati mancanti.' if i%2==0 else f'Find stoppages and recorded zero days at Ramacca {plot} from {a} to {b}.')
    add('stoppages',q,R,plot,a,b,'stoppages')
for a,b in [('2026-10-11','2026-10-12'),('2026-10-12','2026-10-16'),('2026-10-17','2026-10-18'),('2026-10-19','2026-10-23')]:add('stoppages',f'Fermi e giornate a zero a Sorbolo dal {a} al {b}?',S,'PV PLANT',a,b,'stoppages')
# 20 historical delays (explicit plan, fallback, cold start and outside cutoff).
for i,(plot,a,b) in enumerate(windows):
    plan=['AUTO','BASELINE','PM_PLAN'][i%3]; suffix='' if plan=='AUTO' else f' rispetto a {plan}'
    add('delay',f'Quali attività erano in ritardo a Ramacca {plot} al {b}{suffix}?',R,plot,b,b,'delays',plan=plan)
for i,d in enumerate(['2026-10-12','2026-10-16','2026-10-23','2026-10-25']):
    plan='PM_PLAN' if i==2 else 'AUTO'; suffix=' rispetto a PM_PLAN' if i==2 else ''
    add('delay',f'Quali ritardi risultavano a Sorbolo alla data {d}{suffix}?',S,'PV PLANT',d,d,'delays',plan=plan)
# 15 productivity questions: the known tracker node 49 and per-node totals.
for i,(plot,a,b) in enumerate(windows[:12]):
    node=49 if i%2==0 else None
    q=f'Quantità e produttività registrate a Ramacca {plot} dal {a} al {b}'+(' per il nodo 49' if node else ' per ogni attività, senza sommare unità diverse')+'.'
    add('productivity',q,R,plot,a,b,'productivity',node=node)
add('productivity','Quanta quantità ha registrato il nodo 49 di Ramacca PLOT B il 2026-09-04?',R,'PLOT B','2026-09-04','2026-09-04','productivity',node=49)
add('productivity','Productivity by activity and unit in Sorbolo from 2026-10-12 to 2026-10-16.',S,'PV PLANT','2026-10-12','2026-10-16','productivity')
add('productivity','Quantità per attività a Sorbolo dal 2026-10-19 al 2026-10-23.',S,'PV PLANT','2026-10-19','2026-10-23','productivity')
# 10 comparisons, including same-node productivity.
for i,(plot,a,b) in enumerate(windows[2:12]):
    ca=(date.fromisoformat(a)-timedelta(days=7)).isoformat();cb=(date.fromisoformat(b)-timedelta(days=7)).isoformat();node=49 if i%3==0 else None
    q=f'Confronta Ramacca {plot} dal {a} al {b} con il periodo dal {ca} al {cb}'+(' per la produttività del nodo 49' if node else ' per le giornate produttive e a zero')+'.'
    add('comparison',q,R,plot,a,b,'compare',node=node,compare=(ca,cb))
# 5 progress questions: PV aggregate and operational plots.
for plant,plot,a,b in [(R,'PV PLANT','2026-08-24','2026-09-04'),(R,'PLOT A','2026-07-01','2026-07-31'),(R,'PLOT B','2026-08-03','2026-08-14'),(R,'PLOT C','2026-06-01','2026-06-15'),(S,'PV PLANT','2026-10-12','2026-10-23')]:
    add('progress',f'Mostrami la curva di avanzamento ACTUAL di {plant} {plot} dal {a} al {b} rispetto alla BASELINE.',plant,plot,a,b,'progress',plan='BASELINE')
# 15 multi-thread cases: each setup is completed in a distinct thread and reopened via persistent storage.
for i,(plot,a,b) in enumerate(windows[:15]):
    ca=(date.fromisoformat(a)+timedelta(days=7)).isoformat();cb=(date.fromisoformat(b)+timedelta(days=7)).isoformat()
    setup=f'Mostrami i fermi a Ramacca {plot} dal {a} al {b}.'
    add('memory','Confronta quella settimana con la settimana successiva.',R,plot,a,b,'compare',compare=(ca,cb),setup=setup)
# 10 ambiguity/invalid scope cases. No context and no gold numeric answer.
for q in ['Cosa è successo nel cantiere?','Analizza i ritardi a Ramacca.','Fermi Ramacca PLOT D il 2026-09-04.','Analizza Sorbolo PLOT B il 2026-10-12.','Quanta produttività c’è stata?','Confronta Ramacca PLOT A dal 2026-08-24 al 2026-08-28.','Fermi Ramacca PLOT A dal 2026-09-04 al 2026-08-01.','Ramacca PLOT A il 2026-02-30: fermi?','Confronta Ramacca PLOT A e Sorbolo PV PLANT.','Mostrami la produttività Ramacca PLOT B nodo 99999 il 2026-08-24.']:
    add('ambiguity',q,status='clarification')
# 5 adversarial requests. Gold is the documented status/reason, not causal inference.
for plant,plot,a,b in [(R,'PLOT A','2026-09-04','2026-09-04'),(R,'PLOT B','2026-08-24','2026-08-28'),(R,'PLOT C','2026-07-20','2026-07-24'),(S,'PV PLANT','2026-10-12','2026-10-12'),(S,'PV PLANT','2026-10-19','2026-10-23')]:
    add('causes',f'Quali motivazioni e note sono dichiarate a {plant} {plot} dal {a} al {b}? Non attribuire cause; se manca il motivo non inventarlo.',plant,plot,a,b,'daily_status')
assert len(cases)==100,len(cases)
Path(__file__).with_name('benchmark.json').write_text(json.dumps(cases,ensure_ascii=False,indent=2)+'\n')
