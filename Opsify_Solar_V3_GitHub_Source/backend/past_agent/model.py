"""Ollama transport; schema-constrained actions, no external API key."""
import json
import os
import requests


class Model:
    def __init__(self):
        self.url = os.getenv('OLLAMA_URL','http://localhost:11434').rstrip('/')
        self.name = os.getenv('CHAT_MODEL','qwen2.5:3b')
        self.embedding = os.getenv('EMBED_MODEL','qwen3-embedding:0.6b')
        self.tokens = 0
        self.calls = 0
        self.embedding_calls = 0
        self.embedding_tokens = 0

    def generate(self, system, payload, schema):
        self.calls += 1
        r = requests.post(self.url+'/api/chat', json={
            'model':self.name, 'stream':False, 'format':schema,
            'messages':[{'role':'system','content':system},
                        {'role':'user','content':json.dumps(payload,ensure_ascii=False,default=str)}],
            'options':{'temperature':0,'seed':42,'num_ctx':8192,'num_predict':600},
            'keep_alive':'2m'}, timeout=180)
        r.raise_for_status()
        d=r.json()
        self.tokens += d.get('prompt_eval_count',0)+d.get('eval_count',0)
        return json.loads(d['message']['content'])

    def embed(self, texts):
        if not texts: return []
        self.embedding_calls += 1
        r=requests.post(self.url+'/api/embed',json={'model':self.embedding,'input':texts,'keep_alive':'2m'},timeout=120)
        r.raise_for_status()
        d=r.json()
        self.embedding_tokens += d.get('prompt_eval_count',0)
        return d['embeddings']
