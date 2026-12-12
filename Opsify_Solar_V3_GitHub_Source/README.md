> **Dati del corso non inclusi nel repository.** Per avviare Docker da un clone, procurarsi il materiale originale autorizzato e collocarlo in `database/` (in particolare `opsify_solar.dump`); per i test offline servono anche il manifest e le gold originali. I file SQL Aurora sono sintetici e richiedono un database già inizializzato. Non caricare `.env` o backup.

> **V3.0 — Dynamic Multi-Site Agent.** Per installare l’aggiornamento, importare nuovi cantieri e collaudare la generalizzazione, consulta [AGGIORNAMENTO_V3_0.md](AGGIORNAMENTO_V3_0.md). Il catalogo è dinamico; i benchmark storici di seguito restano riferiti allo snapshot originale.

# Opsify Solar — Agentic Historical Intelligence

**Smart City 2 · Past Agent · Esame di Text Mining**  
Evoluzione del notebook `Task2_Smart_City.ipynb` (conservato in `baseline/`).  
Gruppo del notebook originale: Cafora Ciro, Grimaldi Alfonso Maria, Varese Antonio Emanuele, Vietri Flavia Pia.

## In una frase

Un piccolo modello linguistico locale sceglie autonomamente gli strumenti di indagine storica, consulta uno snapshot PostgreSQL in sola lettura, recupera il contesto di conversazioni precedenti e seleziona evidenze per una sintesi in italiano. Le quantità, gli stati e i riferimenti sono costruiti da calcoli verificabili e mai inventati dal modello.

## 1. Avvio rapido (Windows, macOS, Linux)

**Prerequisiti:** Docker Desktop avviato (oppure Docker Engine con il plugin Compose), connessione internet al primo avvio, consigliati almeno 16 GB di RAM del computer e circa 10–15 GB liberi sul disco. Il modello chat è Qwen2.5 3B quantizzato; l'embedding usa Qwen3 0.6B. Non è richiesta una chiave API. La prima esecuzione scarica immagini e modelli: le inferenze successive sono locali. Su CPU le risposte possono essere lente; non è promessa una latenza particolare. Configurazione di base CPU, senza dipendenze obbligatorie da GPU o Colab.

1. Estrai integralmente lo ZIP e apri un terminale **nella cartella `opsify-past-agent`**, dove si trova `compose.yaml`.
2. Copia `.env.example` in `.env`, modificando le password locali prima del primo avvio. Il file `.env` è escluso da Git.

Windows PowerShell:

```powershell
Copy-Item .env.example .env
notepad .env
```

macOS / Linux:

```bash
cp .env.example .env
# Apri .env in un editor di testo e modifica le due password
```

3. Avvia il progetto:

```bash
docker compose up --build -d
docker compose ps -a
```

I servizi diventano disponibili dopo il ripristino del database e il completamento di `model-init`. `model-init` che risulta `Exited (0)` è normale. Per seguire il progresso del primo avvio:

```bash
docker compose logs -f db model-init api
```

Apri **http://localhost:8501** nel browser quando `ui` risulta attivo. Solo Streamlit è esposto sulla macchina host, esclusivamente sul loopback; database e API restano nella rete interna Compose. Il prototipo non include autenticazione reale: l'identificativo profilo è una separazione logica della memoria, non una password. Non esporre pubblicamente la porta.

### Arresto e riavvio (test di memoria)

```bash
docker compose down
docker compose up -d
```

Non usare `down -v` se vuoi conservare conversazioni, modelli e database. I tre volumi persistenti sono `solar_db`, `models`, `agent_state`. Per modificare password del reader dopo il primo ripristino occorre aggiornare il ruolo PostgreSQL oppure ricreare solo il volume del database; cambiare `.env` da solo non modifica il ruolo già esistente. Per cancellare solo il profilo conversazionale si può usare l'interfaccia.

**Reset completo e distruttivo**, solo se necessario: `docker compose down -v` elimina tutti i volumi del progetto, inclusa memoria; al successivo `up` vengono scaricati i modelli e ripristinato il dump.

## 2. Demo consigliata per l'esame

Usa il profilo `demo` oppure un tuo identificativo, e la configurazione **Agente completo**.

- **Tool calling e fermi:** `Mostrami i fermi a Ramacca PLOT A il 2026-09-04. Approfondisci le note e distingui le chiusure convenzionali.`
- **Produttività verificabile:** `Quanta quantità ha registrato il nodo 49 a Ramacca PLOT B il 2026-09-04?` Riferimento gold reale: 30 nella unità configurata per il nodo; PLOT A e C zero con nota convenzionale. Il pannello mostra l'unità dal registro.
- **Ricerca testuale:** `Qual è il nodo WBS per monitoring system trackers a Ramacca PLOT B?` La ricerca mostra i candidati, inclusi i percorsi WBS. Per una corrispondenza ambigua indicare il nodo esatto.
- **Ritardi storici:** `Quali attività erano in ritardo a Ramacca PLOT A il 2026-07-31?` Ripeti con BASELINE per confrontare il piano di riferimento. Mostra cutoff e regole, non lo stato attuale del dump.
- **Curva globale:** `Mostrami la curva ACTUAL di Ramacca PV PLANT dal 2026-08-24 al 2026-09-04 rispetto alla BASELINE.`
- **Cold start:** `Fermi a Sorbolo dal 2026-10-11 al 2026-10-12.` L'11 è assenza di misure; il 12 contiene 74 righe di cui 73 a zero (non 73 giorni a zero).
- **Memoria tra chat:** in una conversazione nuova chiedi `Fermi a Ramacca PLOT B dal 24 al 28 agosto 2026.` Attendi che l'analisi sia salvata, apri un'altra conversazione, anche dopo `docker compose down` / `up`, mantenendo lo stesso profilo. Chiedi `Confronta quella settimana con la settimana successiva.` Le finestre attese sono 24–28 agosto e 31 agosto–4 settembre, stesso plot. Verifica nella traccia il recupero del contesto e la nuova chiamata `compare`.
- **Ablation:** ripeti il follow-up in modalità `senza memoria`: senza un perimetro nella domanda il sistema dovrebbe chiedere chiarimenti. Il confronto va eseguito su profili o thread controllati; il benchmark automatico usa un archivio separato.

Le sequenze di tool nella traccia sono reali chiamate del programma, non una descrizione simulata. Se la decisione del modello fallisce, il fallback viene dichiarato. Le risposte esatte del SLM vanno verificate eseguendo il sistema; gli esempi qui descrivono i risultati attesi e i fatti controllati nel dataset, non log di esecuzione di Qwen.

## 3. Architettura

```mermaid
flowchart TD
  U[Utente / Streamlit] --> API[FastAPI]
  API --> C[Context manager + slot extraction]
  M[(SQLite: memoria persistente)] <--> C
  C --> A[Controller SLM Qwen2.5 3B]
  A --> T{Scelta tool JSON}
  T --> D[(PostgreSQL snapshot read-only)]
  T --> R[Retrieval WBS e note: lessicale + embedding]
  R --> D
  R --> V[(Cache vettori SQLite)]
  D --> E[Evidence pack: query, parametri, righe]
  E --> A
  A --> F[SLM seleziona ID delle evidenze]
  F --> G[Validatore + rendering grounded]
  G --> M
  G --> API
```

Cinque servizi Compose: PostgreSQL 16, Ollama, model-init, API Python, frontend Streamlit. Il controller agentico usa un ciclo decisione–azione–osservazione–decisione in Python con stato esplicito, anziché LangGraph: riduce le dipendenze e consente di testare i guardrail senza un orchestratore esterno. Il tool calling avviene mediante JSON schema e registry tipizzato, non tramite SQL libero o il protocollo nativo `tools` di Ollama. I parametri sono verificati prima dell'esecuzione; il modello non può scegliere tabelle o scrivere comandi SQL. Numero massimo di decisioni configurabile (default 8), chiamate duplicate bloccate, fallback tracciato.

Il dump è quello originale, non una replica sintetica: il container verifica SHA256, esegue `pg_restore` e crea `opsify_reader` con sole letture. Ogni query usa transazione read-only, parametri e timeout. SQLite è separato dai dati del professore: le tabelle `threads`, `messages`, `profiles`, `episodes`, `embeddings` persistono su un volume distinto. Il retrieval vettoriale usa cosine similarity su un catalogo piccolo; non serve un server pgvector. Gli embedding sono generati localmente e memorizzati in cache, con fallback lessicale dichiarato. La memoria episodica è recuperata per recenza/thread e ranking lessicale. L'ultima indagine è un contesto, non la fonte delle verità: i tool rileggono lo snapshot.

| Tool | Evidenza |
|---|---|
| `coverage` | Copertura di quantità, stati e ACTUAL |
| `search_activities` | Ranking WBS tramite lessico + embedding multilingua |
| `stoppages` | Classificazione giornaliera, gruppi consecutivi, conteggio lun–ven e calendario |
| `daily_status` | Stato, motivo, nota dichiarata e ricerca testuale |
| `delays` | Ricostruzione dei codici di ritardo alla data richiesta, piano di riferimento, delta pp |
| `productivity` | Totale e medie per singola foglia e unità, giorni positivi/con misura |
| `progress` | ACTUAL, BASELINE, PM_PLAN, progressi pesati delle radici o singolo nodo |
| `compare` | Due periodi: classi giornaliere o quantità per nodo |

## 4. Decisioni metodologiche

- **Zero, NULL, assenza di righe:** distinti. La nota convenzionale prevale; uno zero non dimostra un fermo fisico. I giorni assenti includono sabato/domenica, e la vista lun–ven non presume un calendario festività.
- **Unità:** non si sommano attività diverse. Le medie distinguono giorni con misura e giorni positivi; gli zeri convenzionali possono entrare nel primo denominatore.
- **Ritardi:** non si usa `bi.v_wbs_status` come se fosse storico. Il cutoff è la fine dell'intervallo, la selezione delle versioni è dallo snapshot corrente, il piano AUTO sceglie PM_PLAN valido poi BASELINE secondo le regole del dominio. Un piano esplicito non fa fallback. Le date del piano possono essere state revisionate: non è ricostruibile necessariamente ciò che era noto in passato. I delta sono punti percentuali; i codici possono identificare anche completamenti in ritardo.
- **PV PLANT:** Ramacca è aggregato, quindi non si attribuiscono quantità giornaliere/fermi al PV. Per queste analisi si sceglie un plot fisico; per l'avanzamento si usano i punti di curva delle radici pesate. Sorbolo ha un PV unico operativo.
- **Grounded summarization:** il modello sceglie ID di frasi basate su output di tool. Ogni frase è un template numerico e testuale deterministico con riferimenti `[E1]`, `[E1.1]` ecc.; gli ID non validi vengono scartati. Non è un generatore di prosa arbitraria. Questo compromesso limita allucinazioni e aumenta auditabilità, ma non garantisce di per sé che il tool scelto o l'interpretazione dell'utente siano corretti: per questo si valuta anche il perimetro, l'estrazione e il confronto con gold indipendente.
- **Cause:** stati, motivi e note sono riportati come dichiarati. Non si inferisce il nesso causale tra un ritardo e una nota. Non si fanno previsioni, perché il task è Past.

## 5. Verifica tecnica

Esegui dall'host con i servizi attivi:

```bash
docker compose exec api python -m pytest -q tests/test_core.py
docker compose exec -e RUN_DB_TESTS=1 api python -m pytest -q tests/test_integration.py
docker compose exec -e RUN_DB_TESTS=1 -e RUN_MODEL_TESTS=1 api python -m pytest -q tests/test_integration.py
```

Il secondo comando verifica query e gold dei 90 casi numerici sul database effettivamente ripristinato, ruolo read-only, conteggi, nodi, stato e curve. Il terzo aggiunge lo smoke test del modello vero. Puoi anche eseguire le query del professore:

```bash
docker compose exec db bash -c 'PGPASSWORD="$READER_PASSWORD" psql -h 127.0.0.1 -U opsify_reader -d opsify_solar -X -v ON_ERROR_STOP=1 -P pager=off -f /snapshot/esempi.sql'
```

Test locali senza Docker (Python 3.11+ con pytest e requests disponibili):

```bash
# Linux/macOS
PYTHONPATH=backend python -m pytest -q tests
# Windows PowerShell
$env:PYTHONPATH='backend'; python -m pytest -q tests
```

`tests/test_snapshot.py` e `evaluation/offline_snapshot.py` leggono il dump compresso originale per il solo audit offline. Non sono un sostituto del ripristino PostgreSQL. Non richiedono un SLM. Le 14 tabelle grezze sono state confrontate con il manifest e 90 gold numerici sono stati calcolati indipendentemente da query sulle tabelle sorgenti. I rimanenti 10 casi valutano ambiguità/invalidità. I risultati si trovano in `evaluation/offline_audit.json` e `evaluation/gold_snapshot.json`. Il dump è immutato. Stato verifiche alla consegna: **34 test passati, 5 integrazioni saltate** per assenza del runtime Docker/PostgreSQL/Ollama (vedi `docs/VERIFICHE.md`).

## 6. Benchmark sperimentale

100 casi in `evaluation/benchmark.json`; le gold offline sono già presenti. Il runner calcola nuovamente le gold usando PostgreSQL, esegue il modello reale e salva metriche, evidenze, esiti ed errori. Non sono inclusi risultati inventati del modello.

```bash
# Controllo dell'elenco (non esegue il modello)
docker compose exec api python /app/evaluation/run.py --dry-run

# Smoke: due casi noti, senza esperimento di classificazione SLM aggiuntivo
docker compose exec api python /app/evaluation/run.py --ids Q015 Q053 --skip-raw-extraction --output /results/smoke.json

# Due casi di memoria, confrontando modello con/senza memoria
docker compose exec api python /app/evaluation/run.py --ids Q071 Q072 --modes agent no_memory --output /results/memory.json

# Benchmark completo con estrazione SLM da righe non etichettate
docker compose exec api python /app/evaluation/run.py --modes agent --output /results/agent.json

# Ablation: esecuzioni separate, costose su CPU
docker compose exec api python /app/evaluation/run.py --modes agent no_memory no_semantic fixed --output /results/ablation.json
```

Per il retrieval testuale è incluso anche un esperimento mirato su 12 query WBS: `docker compose exec api python /app/evaluation/retrieval_benchmark.py --output /results/retrieval.json` (Hit@1 e Recall@8).

I risultati compaiono sul computer in `evaluation/results/`. Il runner salva progressivamente un checkpoint JSON e un CSV per revisione umana al termine. `--limit`, `--ids` e `--skip-raw-extraction` permettono test ridotti. La modalità `fixed` è un controllo a pipeline fissa implementato nel nuovo progetto, **non** una riesecuzione del notebook Colab. Il notebook originale resta il riferimento; i risultati storici su 12 casi non vanno comparati direttamente a questo benchmark di 100 casi senza rieseguirlo con protocollo equivalente.

Metriche: correttezza degli slot e dello stato, selezione tool, fatto numerico vs gold, validità degli ID, richiamo memoria, token e latenza, frequenza del fallback. Due valutazioni separate: `candidate_selection_micro` misura la selezione degli eventi proposti dai tool; `raw_extraction_micro` misura la capacità di Qwen di classificare righe senza etichette delle regole. Per quest'ultima il modello riceve quantità/contatori, stati e note (fermi) o valori ACTUAL/piano e date (ritardi), e la previsione viene confrontata con gold. Si distingue la validità dei riferimenti dalla faithfulness completa: il CSV di revisione umana contiene campi per conteggio claim supportati e cause inventate. Dettagli in `docs/PROTOCOLLO_ESAME.md`.

## 7. Repository

```
opsify-past-agent/
├── compose.yaml                  # cinque servizi e tre volumi
├── .env.example
├── README.md
├── scripts/init-db.sh            # restore + ruolo reader
├── database/                    # dump e documenti originali, checksum
├── baseline/Task2_Smart_City.ipynb
├── backend/past_agent/
│   ├── agent.py                  # state machine, tool loop, guardrail, sintesi
│   ├── scope.py                  # slot/validazione/date/memoria
│   ├── tools.py                  # SQL parametrico e indicatori
│   ├── db.py                     # accesso read-only
│   ├── memory.py                 # SQLite e persistenza
│   ├── retrieval.py              # ranking ibrido
│   ├── model.py                  # chat/embedding Ollama
│   └── api.py                    # REST FastAPI
├── frontend/app.py               # Streamlit, chat, trace, export, grafici
├── evaluation/                  # 100 casi, gold, runner, audit, raw extraction
├── tests/                       # unitari, snapshot e integrazione
└── docs/                        # traccia, protocollo, verifica, demo
```

### Troubleshooting

- Se `ui` non risponde: `docker compose ps -a`, poi `docker compose logs --tail=100 db model-init api ui`. Non usare `down -v` senza capire quali volumi vuoi eliminare.
- Se il pull del modello fallisce: verifica connessione e spazio disco, poi `docker compose up -d model-init api ui` e controlla i log.
- Se `db` resta unhealthy dopo un restore interrotto: il volume potrebbe contenere un database parziale. Se non hai dati da conservare, reset completo consapevole; altrimenti ispeziona il volume prima di eliminarlo.
- Se il modello è lento: prova singole domande e riduci `MAX_STEPS` (minimo 2). Ridurre i passi può aumentare fallback. Per misurare il comportamento agentico non nascondere la frequenza di fallback.
- Se la ricerca semantica non riesce, il pannello evidenze mostra fallback lessicale.
- Se compare `port is already allocated`, chiudi eventuali altri Streamlit o cambia la porta host nella mappatura Compose; l'API interna resta invariata.

## Riferimenti

- Documentazione originale: `database/dominio.md`, `database/osservabili.md`, `database/dizionario-dati.md`, `database/esempi.sql`, `database/manifest.json`.
- Traccia professore: `docs/traccia_professore.pptx`, in particolare slide 4, 5 e 9.
- Ollama chat API e structured outputs: https://docs.ollama.com/api/chat ; embedding API: https://docs.ollama.com/api/embed
- Qwen: https://ollama.com/library/qwen2.5 ; https://ollama.com/library/qwen3-embedding
- PostgreSQL `pg_restore`: https://www.postgresql.org/docs/16/app-pgrestore.html

Uso didattico locale. Trattare il dump e i materiali del corso secondo le regole di condivisione del docente; non pubblicarli su GitHub senza autorizzazione. L'uso di assistenza AI per lo sviluppo va dichiarato secondo le regole dell'esame. Il gruppo deve comprendere, eseguire e verificare il progetto prima della consegna ufficiale.
