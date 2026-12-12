"""Execute benchmark against restored PostgreSQL and actual Ollama model.
Output includes complete per-case traces and aggregate metrics. No fabricated results.
"""
import argparse
import csv
import json
import os
import statistics
import sys
import tempfile
from collections import Counter,defaultdict
from pathlib import Path

from past_agent.agent import Agent
from past_agent.db import Database
from past_agent.memory import Memory
from past_agent.model import Model
from gold import get_gold,score_fact
from raw_extraction import extract as extract_raw


def f1_counts(tp,fp,fn):
    precision=tp/(tp+fp) if tp+fp else None;recall=tp/(tp+fn) if tp+fn else None
    f1=2*tp/(2*tp+fp+fn) if 2*tp+fp+fn else None
    return {'precision':precision,'recall':recall,'f1':f1,'tp':tp,'fp':fp,'fn':fn}


def mean(values):
    values=[v for v in values if v is not None]
    return statistics.mean(values) if values else None


def run_case(case,mode,db,store,raw_extraction=True):
    uid=f'{mode}_{case["id"]}';m=Memory(store);t=m.new(uid);model=Model()
    setup=None
    if case.get('setup'):
        setup=Agent(db,model,m).answer(uid,t,case['setup'],mode);m.save(uid,t,case['setup'],setup)
        # New object and thread: proves cross-thread persistence, not session_state.
        m=Memory(store);t=m.new(uid)
    result=Agent(db,Model(),m).answer(uid,t,case['question'],mode)
    m.save(uid,t,case['question'],result)
    s=case['expected_scope'];observed=result.get('scope') or {};expected_tool=case['expected_tool']
    scope_match=None if not s else all(observed.get(k)==v for k,v in s.items())
    ev=next((x for x in result['evidence'] if x['tool']==expected_tool),None)
    gold=get_gold(db,case)
    fact_match=score_fact(expected_tool,ev,gold,s) if expected_tool else None
    if scope_match is False and expected_tool:fact_match=False
    f1=None
    if expected_tool in ('stoppages','delays') and gold is not None:
        g=set(gold['events']);pred={e['key'] for e in result.get('extracted_events',[]) if e['tool']==expected_tool}
        f1=f1_counts(len(g&pred),len(pred-g),len(g-pred))
    raw_metrics=extract_raw(Model(),expected_tool,ev,gold) if raw_extraction and expected_tool in ('stoppages','delays') and gold is not None else None
    allowed={v['id'] for e in result['evidence'] for v in e['events']}
    selected=set(result.get('selected_ids',[]));extract={x['id'] for x in result.get('extracted_events',[])}
    integrity=selected.issubset(allowed) and extract.issubset(allowed)
    metrics={'status_match':result['status']==case['expected_status'],'slot_match':scope_match,'tool_match':bool(ev) if expected_tool else None,'fact_match':fact_match,'citation_integrity':integrity,'memory_recall':(scope_match and bool(result.get('scope',{}).get('memory_used'))) if case['category']=='memory' and result.get('scope') else (False if case['category']=='memory' else None),'candidate_selection':f1,'raw_extraction':raw_metrics,'latency_s':result['latency_s'],'tokens':result['tokens'],'embedding_tokens':result.get('embedding_tokens',0),'model_calls':result['model_calls'],'fallback_used':result.get('fallback_used',False),'setup_ok':setup['status']=='ok' if setup else None}
    return {'id':case['id'],'category':case['category'],'mode':mode,'question':case['question'],'expected':case,'metrics':metrics,'gold':gold,'setup':setup,'result':result}


def aggregate(records):
    by=defaultdict(list)
    for r in records:by[r['mode']].append(r)
    output={}
    for mode,rs in by.items():
        valid=[x['metrics'] for x in rs if 'metrics' in x];f=[m['candidate_selection'] for m in valid if m['candidate_selection']];raw=[m['raw_extraction'] for m in valid if m['raw_extraction']]
        stats={k:mean([m.get(k) for m in valid]) for k in ('status_match','slot_match','tool_match','fact_match','citation_integrity','memory_recall','latency_s','tokens','embedding_tokens','model_calls','fallback_used','setup_ok')}
        stats['candidate_selection_micro']=f1_counts(sum(x['tp'] for x in f),sum(x['fp'] for x in f),sum(x['fn'] for x in f));stats['raw_extraction_micro']=f1_counts(sum(x['tp'] for x in raw),sum(x['fp'] for x in raw),sum(x['fn'] for x in raw));stats['raw_label_accuracy']=mean([x['row_accuracy'] for x in raw]);stats['completed']=len(valid);stats['errors']=len(rs)-len(valid)
        stats['by_category']={c:{'n':sum(x['category']==c for x in rs),'fact_match':mean([x['metrics'].get('fact_match') for x in rs if x['category']==c and 'metrics' in x]),'status_match':mean([x['metrics']['status_match'] for x in rs if x['category']==c and 'metrics' in x])} for c in sorted({x['category'] for x in rs})}
        output[mode]=stats
    return output


def main():
    parser=argparse.ArgumentParser();parser.add_argument('--modes',nargs='+',choices=['agent','no_memory','no_semantic','fixed'],default=['agent']);parser.add_argument('--limit',type=int);parser.add_argument('--ids',nargs='+');parser.add_argument('--output',default='/results/benchmark.json');parser.add_argument('--gold-only',action='store_true');parser.add_argument('--dry-run',action='store_true');parser.add_argument('--skip-raw-extraction',action='store_true',help='Skip separate SLM classification of raw rows (faster smoke test)')
    args=parser.parse_args();cases=json.loads(Path(__file__).with_name('benchmark.json').read_text());cases=[c for c in cases if not args.ids or c['id'] in args.ids];cases=cases[:args.limit] if args.limit is not None else cases
    if args.dry_run:
        print(json.dumps({'cases':len(cases),'categories':dict(Counter(c['category'] for c in cases)),'modes':args.modes},indent=2));return
    out=Path(args.output);out.parent.mkdir(parents=True,exist_ok=True);db=Database();records=[]
    if args.gold_only:
        records=[{'id':c['id'],'gold':get_gold(db,c)} for c in cases];out.write_text(json.dumps(records,ensure_ascii=False,indent=2));return
    with tempfile.TemporaryDirectory() as td:
        for mode in args.modes:
            for i,c in enumerate(cases,1):
                try:r=run_case(c,mode,db,str(Path(td)/'evaluation.db'),not args.skip_raw_extraction)
                except Exception as exc:r={'id':c['id'],'mode':mode,'category':c['category'],'error':str(exc)}
                records.append(r);print(f'{mode} {i}/{len(cases)} {c["id"]}: '+(r.get('result',{}).get('status') or 'ERROR '+r.get('error','')),flush=True)
                # Incremental atomic checkpoint; can inspect results even if interrupted.
                tmp=out.with_suffix('.tmp');tmp.write_text(json.dumps({'summary':aggregate(records),'records':records},ensure_ascii=False,indent=2));tmp.replace(out)
    # Human review sheet: mark factual/causal claims independently of ID integrity.
    with out.with_name(out.stem+'_review.csv').open('w',newline='',encoding='utf-8-sig') as f:
        writer=csv.writer(f);writer.writerow(['mode','id','category','question','answer','claim_count_manual','supported_claims_manual','invented_causes_manual','review_notes'])
        for r in records:
            if 'result' in r:writer.writerow([r['mode'],r['id'],r['category'],r['question'],r['result']['answer'],'','','',''])
    print(json.dumps(aggregate(records),ensure_ascii=False,indent=2))

if __name__=='__main__':main()
