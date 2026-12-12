"""Local-only FastAPI interface. Profile IDs separate data, not authentication."""
import re
from fastapi import FastAPI, HTTPException
from pydantic import BaseModel, Field
from typing import Literal
from .agent import Agent
from .db import Database
from .memory import Memory
from .model import Model
from .scope import catalog
from .presentation import display_result

app=FastAPI(title='Opsify Past Agent',version='3.0.0')

def memory(): return Memory()

def user_id(value):
    if not re.fullmatch(r'[A-Za-z0-9_-]{1,64}',value): raise HTTPException(422,'Profilo: 1–64 caratteri alfanumerici, trattino o underscore')
    return value

class NewThread(BaseModel):
    user_id:str=Field(min_length=1,max_length=64)

class Ask(BaseModel):
    user_id:str=Field(min_length=1,max_length=64)
    thread_id:str=Field(min_length=1,max_length=64)
    question:str=Field(min_length=1,max_length=2000)
    mode:Literal['agent','no_memory','no_semantic','fixed']='agent'

@app.get('/health')
def health():
    try:
        db=Database().query('SELECT count(*) AS plants FROM public.plants')
        memory()
        return {'status':'ok','plants':db[0]['plants']}
    except Exception as exc: raise HTTPException(503,str(exc)[:200])

@app.get('/catalog')
def get_catalog(): return catalog(Database())

@app.post('/threads')
def new_thread(req:NewThread): return {'thread_id':memory().new(user_id(req.user_id))}

@app.get('/threads/{user}')
def threads(user:str): return memory().threads(user_id(user))

@app.get('/threads/{user}/{thread}')
def history(user:str,thread:str):
    try:
        messages=memory().history(user_id(user),thread)
        return [{**m,'content':display_result(m['content'])} if m['role']=='assistant' else m for m in messages]
    except ValueError as exc:raise HTTPException(404,str(exc))

@app.delete('/threads/{user}/{thread}')
def delete_thread(user:str,thread:str):
    try:memory().delete(user_id(user),thread)
    except ValueError as exc:raise HTTPException(404,str(exc))
    return {'status':'ok'}

@app.get('/memory/{user}/{thread}')
def context(user:str,thread:str):
    try:return memory().context(user_id(user),thread)
    except ValueError as exc:raise HTTPException(404,str(exc))

@app.delete('/memory/{user}')
def reset(user:str):
    memory().reset(user_id(user)); return {'status':'ok'}

@app.post('/ask')
def ask(req:Ask):
    u=user_id(req.user_id); m=memory()
    if not m.owns(u,req.thread_id):raise HTTPException(404,'Conversazione non disponibile')
    if not req.question.strip(): raise HTTPException(422,'Domanda vuota')
    try:
        res=Agent(Database(),Model(),m).answer(u,req.thread_id,req.question.strip(),req.mode)
        m.save(u,req.thread_id,req.question,res)
        return res
    except Exception as exc:raise HTTPException(503,'Errore di esecuzione: '+str(exc)[:300])
