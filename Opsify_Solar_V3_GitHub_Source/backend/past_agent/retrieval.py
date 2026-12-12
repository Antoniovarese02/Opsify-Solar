"""Hybrid lexical + dense multilingual retrieval over WBS/notes and episodic queries."""
import math
import re
import unicodedata
from collections import Counter


def tokens(text):
    text=unicodedata.normalize('NFKD',text.casefold())
    return re.findall(r'\w+', ''.join(c for c in text if not unicodedata.combining(c)))


def cosine(a,b):
    if not a or len(a)!=len(b): return 0.0
    den=math.sqrt(sum(x*x for x in a)*sum(y*y for y in b))
    return sum(x*y for x,y in zip(a,b))/den if den else 0.0


def rank(query, rows, text_fn, model=None, memory=None, semantic=True, limit=8):
    if not rows: return [], 'nessun candidato'
    texts=[text_fn(r) for r in rows]
    docs=[Counter(tokens(t)) for t in texts]; q=Counter(tokens(query))
    idf={w:math.log((1+len(docs))/(1+sum(w in d for d in docs)))+1 for w in q}
    lexical=[sum(idf[w]*min(n,d.get(w,0)) for w,n in q.items())/(sum(idf.values()) or 1) for d in docs]
    scores=lexical; mode='lessicale TF-IDF'
    if semantic and model and memory:
        try:
            vs=memory.vectors(model.embedding,texts,model.embed)
            v=model.embed(['Instruct: Recupera il documento pertinente alla richiesta di analisi del cantiere.\nQuery: '+query])[0]
            scores=[0.45*l+0.55*max(0,cosine(v,x)) for l,x in zip(lexical,vs)]
            mode='ibrido: TF-IDF + embedding'
        except Exception:
            mode='lessicale (embedding non disponibile)'
    order=sorted(range(len(rows)),key=lambda i:(-scores[i],i))[:limit]
    return [dict(rows[i],retrieval_score=round(scores[i],4)) for i in order],mode
