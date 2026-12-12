# Opsify Solar V2.4 — Riepilogo del lavoro e dei ritardi

## Installazione

Estrai lo ZIP nella cartella del progetto già installato, quella che contiene `compose.yaml`, e accetta la sostituzione dei file. L'aggiornamento è cumulativo rispetto alle V2.1, V2.2 e V2.3. Non modifica Compose, `.env`, dataset o volumi persistenti, quindi conserva la versione funzionante di Ollama, le chat e la memoria.

```bash
docker compose up -d --build --no-deps api ui
```

Ricarica http://localhost:8501. Ripeti la domanda nella chat esistente per ottenere un nuovo report completo. Le risposte salvate vengono riformattate in lettura, ma non possono includere ritardi non interrogati nell'analisi originale. Non usare `docker compose down -v`.

## Nuova risposta alle domande generali sulle quantità

- Totale delle **unità di lavoro**: somma netta delle quantità con codice originale `unit`, che il catalogo definisce come conteggio di elementi. Non è un indice di avanzamento o uno sforzo standardizzato.
- Attività con quantità positive: nomi brevi, con traduzione controllata di alcune denominazioni WBS, e quantità conteggiabili. Le altre unità (superfici, lunghezze, volumi, percentuali, alberi o unità non riconosciute) non vengono sommate o rinominate arbitrariamente. Le relative lavorazioni positive sono citate, e le misure originali sono accessibili nei dati a supporto. Nessun falso totale se non esistono quantità conteggiabili.
- Attività con misure a zero: solo il numero, senza una lunga lista. Le assenze di dati sono separate dagli zeri.
- Attività ancora in ritardo: conteggio e fino a otto nomi, con precedenza alle lavorazioni in corso; tutte disponibili nei dati a supporto. Le attività completate oltre la scadenza sono contate separatamente. La data di riferimento è la fine del periodo richiesto, non la data corrente.
- Domande su una singola lavorazione: mantengono quantità e unità originali, medie e dettagli specifici quando pertinenti.

## Comportamento agentico

Per un report generale sulle quantità in un plot operativo, `productivity` e `delays` sono due fonti minime necessarie. Il modello continua a scegliere l'ordine e gli eventuali approfondimenti. Una conclusione prematura senza le evidenze richieste viene rifiutata; il fallback, se necessario, è tracciato e distinto dalle decisioni del modello. Se il tool non risponde, il report dichiara che la verifica manca, senza inventare ritardi. La formulazione finale è una verbalizzazione controllata dei risultati verificati, non una seconda generazione libera. La gestione dei follow-up V2.3 resta invariata.

## Caso reale riproducibile

1. Chiedere: «Cosa è successo a Ramacca PLOT B dal 20 al 28 agosto 2026?»
2. Proseguire nella stessa chat: «E quanto lavoro è stato compiuto?»
3. Atteso dal dump originale: 82 unità di lavoro, una lavorazione con quantità positive (monitoring system trackers - dboxes), 42 altre lavorazioni con quantità a zero; 6 ancora in ritardo al 28 agosto (5 da avviare e 1 in corso), 26 completate in ritardo. D-box: 65,3465% effettivo contro 100% del piano operativo.
4. Aprire Dati a supporto: verificare quantità, unità originarie, classificazioni, date e righe complete.
5. Attivare Modalità esame: verificare le due chiamate e distinguere l'origine `model` dall'eventuale `fallback`.

## Verifiche

108 test automatici superati, di cui 15 nuovi per questa versione; 5 test d'integrazione saltati perché Docker, PostgreSQL e Ollama non sono disponibili nell'ambiente di sviluppo. Le gold del caso reale sono calcolate indipendentemente leggendo il dump originale, verificato con SHA256. Le scelte agentiche sono testate con un modello simulato; non sono risultati di inferenza Qwen. Il collaudo completo sul computer resta necessario.

```bash
docker compose exec api python -m pytest -q
```

Il test offline sul dump viene eseguito quando è disponibile il file originale (come per la suite precedente; se il dump non è montato nel container, eseguire il test offline dalla cartella del progetto con `PYTHONPATH=backend:evaluation`).
