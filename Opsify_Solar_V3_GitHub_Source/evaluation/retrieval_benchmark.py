"""Focused WBS retrieval evaluation; hand-labeled IDs grounded in Ramacca's registry."""
import argparse
import json
from pathlib import Path
import tempfile
from past_agent.retrieval import rank
from past_agent.memory import Memory
from past_agent.model import Model
from past_agent.db import Database
from past_agent.tools import REGISTRY_SQL

CASES=[('monitoring system trackers dboxes',[49]),('centralina master dei tracker tbox 5',[50]),('anemometri per il monitoraggio tracker',[52]),('montaggio dei pannelli fotovoltaici',[16]),('infissione pali delle strutture',[14]),('strade interne di cantiere',[10]),('installazione cancello di accesso per veicoli',[9]),('riforestazione',[31]),('installazione telecamere',[56]),('stazione meteorologica impianto e tracker',[48]),('wiring to the power station mv side',[24]),('monitoring system trackers',[49,50,51,52])]


def main():
    p=argparse.ArgumentParser();p.add_argument('--output',default='/results/retrieval.json');p.add_argument('--lexical-only',action='store_true');args=p.parse_args()
    db=Database();rows=db.query(REGISTRY_SQL,(1,2));found_ids={x['node_id'] for x in rows};assert all(set(ids)<=found_ids for _,ids in CASES)
    results={}
    with tempfile.TemporaryDirectory() as td:
        m=Memory(str(Path(td)/'cache.db'));model=Model()
        for mode in (['lexical'] if args.lexical_only else ['lexical','hybrid']):
            rr=[]
            for q,expected in CASES:
                ranked,method=rank(q,rows,lambda r:f"{r['task_name']} | {r['wbs_path']} | {r['unit_code'] or ''}",model,m,mode=='hybrid',8)
                pred=[x['node_id'] for x in ranked];recall=len(set(pred)&set(expected))/len(expected)
                rr.append({'query':q,'gold':expected,'ranked':pred,'recall_at_8':recall,'hit_at_1':bool(pred and pred[0] in expected),'method':method})
            results[mode]={'mean_recall_at_8':sum(x['recall_at_8'] for x in rr)/len(rr),'hit_at_1':sum(x['hit_at_1'] for x in rr)/len(rr),'cases':rr}
    out=Path(args.output);out.parent.mkdir(parents=True,exist_ok=True);out.write_text(json.dumps(results,ensure_ascii=False,indent=2));print(json.dumps(results,ensure_ascii=False,indent=2))

if __name__=='__main__':main()
