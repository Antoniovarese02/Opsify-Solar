"""Separate local persistent store: threads, messages, profiles and episodes."""
import json
import os
import sqlite3
import uuid
from contextlib import contextmanager

class Memory:
    def __init__(self,path=None):
        self.path=path or os.getenv('MEMORY_PATH','memory.sqlite3')
        os.makedirs(os.path.dirname(os.path.abspath(self.path)),exist_ok=True)
        with self.connect() as c:
            c.executescript('''
            CREATE TABLE IF NOT EXISTS threads(id TEXT PRIMARY KEY, user_id TEXT NOT NULL, title TEXT NOT NULL, created TEXT DEFAULT CURRENT_TIMESTAMP);
            CREATE TABLE IF NOT EXISTS messages(id INTEGER PRIMARY KEY AUTOINCREMENT, thread_id TEXT NOT NULL REFERENCES threads(id) ON DELETE CASCADE, role TEXT NOT NULL, content TEXT NOT NULL, created TEXT DEFAULT CURRENT_TIMESTAMP);
            CREATE TABLE IF NOT EXISTS profiles(user_id TEXT PRIMARY KEY, scope TEXT NOT NULL);
            CREATE TABLE IF NOT EXISTS episodes(id INTEGER PRIMARY KEY AUTOINCREMENT, user_id TEXT NOT NULL, thread_id TEXT NOT NULL REFERENCES threads(id) ON DELETE CASCADE, question TEXT NOT NULL, scope TEXT NOT NULL, evidence TEXT NOT NULL, created TEXT DEFAULT CURRENT_TIMESTAMP);
            CREATE TABLE IF NOT EXISTS embeddings(model TEXT NOT NULL, text TEXT NOT NULL, vector TEXT NOT NULL, PRIMARY KEY(model,text));
            CREATE INDEX IF NOT EXISTS idx_episodes ON episodes(user_id,id DESC);
            CREATE INDEX IF NOT EXISTS idx_messages ON messages(thread_id,id);
            ''')
    @contextmanager
    def connect(self):
        c=sqlite3.connect(self.path,timeout=20)
        c.row_factory=sqlite3.Row
        c.execute('PRAGMA foreign_keys=ON')
        try:
            with c: yield c
        finally: c.close()
    def new(self,user,title='Nuova conversazione'):
        t=str(uuid.uuid4())
        with self.connect() as c: c.execute('INSERT INTO threads(id,user_id,title) VALUES(?,?,?)',(t,user,title))
        return t
    def owns(self,user,thread):
        with self.connect() as c: return bool(c.execute('SELECT 1 FROM threads WHERE id=? AND user_id=?',(thread,user)).fetchone())
    def require(self,user,thread):
        if not self.owns(user,thread): raise ValueError('Conversazione non disponibile per questo profilo.')
    def threads(self,user):
        with self.connect() as c: return [dict(r) for r in c.execute('SELECT id,title,created FROM threads WHERE user_id=? ORDER BY rowid DESC',(user,))]
    def history(self,user,thread):
        self.require(user,thread)
        with self.connect() as c:
            return [{'role':r['role'],'content':json.loads(r['content'])} for r in c.execute('SELECT role,content FROM messages WHERE thread_id=? ORDER BY id',(thread,))]
    def context(self,user,thread):
        self.require(user,thread)
        with self.connect() as c:
            p=c.execute('SELECT scope FROM profiles WHERE user_id=?',(user,)).fetchone()
            rows=c.execute('SELECT question,scope,evidence,thread_id FROM episodes WHERE user_id=? ORDER BY id DESC LIMIT 20',(user,)).fetchall()
            local=c.execute('SELECT question,scope,evidence,thread_id FROM episodes WHERE user_id=? AND thread_id=? ORDER BY id DESC LIMIT 1',(user,thread)).fetchone()
        episodes=[{'question':r['question'],'scope':json.loads(r['scope']),'evidence':json.loads(r['evidence']),'same_thread':r['thread_id']==thread} for r in rows]
        same={'question':local['question'],'scope':json.loads(local['scope']),'evidence':json.loads(local['evidence']),'same_thread':True} if local else None
        return {'profile':json.loads(p['scope']) if p else {},'latest':same or (episodes[0] if episodes else None),'latest_in_thread':same,'episodes':episodes}
    def save(self,user,thread,question,result):
        self.require(user,thread)
        with self.connect() as c:
            c.execute('UPDATE threads SET title=? WHERE id=? AND title=?',(question[:75],thread,'Nuova conversazione'))
            c.executemany('INSERT INTO messages(thread_id,role,content) VALUES(?,?,?)',[(thread,'user',json.dumps(question,ensure_ascii=False)),(thread,'assistant',json.dumps(result,ensure_ascii=False))])
            if result.get('status')=='ok' and result.get('scope') and result.get('evidence'):
                scope=result['scope']
                # Context of last successful investigation, not verified historical facts.
                c.execute('INSERT INTO profiles VALUES(?,?) ON CONFLICT(user_id) DO UPDATE SET scope=excluded.scope',(user,json.dumps(scope)))
                refs=[{'id':e['id'],'tool':e['tool'],'source':e['source']} for e in result['evidence']]
                c.execute('INSERT INTO episodes(user_id,thread_id,question,scope,evidence) VALUES(?,?,?,?,?)',(user,thread,result.get('resolved_request',question)[-4000:],json.dumps(scope),json.dumps(refs)))
    def delete(self,user,thread):
        """Delete one owned conversation and its episodes/messages atomically; rebuild profile."""
        with self.connect() as c:
            cur=c.execute('DELETE FROM threads WHERE id=? AND user_id=?',(thread,user))
            if cur.rowcount!=1: raise ValueError('Conversazione non disponibile per questo profilo.')
            latest=c.execute('SELECT scope FROM episodes WHERE user_id=? ORDER BY id DESC LIMIT 1',(user,)).fetchone()
            if latest:
                c.execute('INSERT INTO profiles VALUES(?,?) ON CONFLICT(user_id) DO UPDATE SET scope=excluded.scope',(user,latest['scope']))
            else:c.execute('DELETE FROM profiles WHERE user_id=?',(user,))
    def reset(self,user):
        with self.connect() as c:
            c.execute('DELETE FROM profiles WHERE user_id=?',(user,))
            c.execute('DELETE FROM threads WHERE user_id=?',(user,))
    def vectors(self,model,texts,embed):
        if not texts: return []
        with self.connect() as c:
            cached={t:json.loads(r[0]) for t in set(texts) if (r:=c.execute('SELECT vector FROM embeddings WHERE model=? AND text=?',(model,t)).fetchone())}
        missing=list(dict.fromkeys(t for t in texts if t not in cached))
        for i in range(0,len(missing),32):
            batch=missing[i:i+32]; vectors=embed(batch)
            if len(vectors)!=len(batch): raise ValueError('Embedding response incompleta')
            with self.connect() as c:
                for t,v in zip(batch,vectors):
                    cached[t]=v
                    c.execute('INSERT OR REPLACE INTO embeddings VALUES(?,?,?)',(model,t,json.dumps(v)))
        return [cached[t] for t in texts]
