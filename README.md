# ☀️ Opsify Solar — Agentic Historical Intelligence

**Dynamic Multi-Site Agent · Version 3.0**  
Smart City 2 — Past | Progetto universitario di Text Mining

![Python](https://img.shields.io/badge/Python-3776AB?logo=python&logoColor=white)
![Qwen](https://img.shields.io/badge/SLM-Qwen2.5%203B-615CED)
![PostgreSQL](https://img.shields.io/badge/PostgreSQL-16-4169E1?logo=postgresql&logoColor=white)
![Docker](https://img.shields.io/badge/Docker-Compose-2496ED?logo=docker&logoColor=white)
![FastAPI](https://img.shields.io/badge/FastAPI-009688?logo=fastapi&logoColor=white)
![Streamlit](https://img.shields.io/badge/Streamlit-FF4B4B?logo=streamlit&logoColor=white)

## Overview

**Opsify Solar** è un assistente conversazionale agentico per l'analisi storica dei cantieri fotovoltaici. Permette ai responsabili di cantiere di interrogare in linguaggio naturale dati di produzione, avanzamento, ritardi, stati giornalieri e note operative.

Il sistema utilizza uno **Small Language Model (SLM) locale**, Qwen2.5-3B, per selezionare gli strumenti di indagine e recuperare le evidenze pertinenti da PostgreSQL. I calcoli numerici sono affidati a strumenti deterministici, non alla generazione libera del modello.

Il progetto nasce dall'esigenza di ricostruire il passato dei cantieri di Ramacca e Sorbolo 2 BESS utilizzando esclusivamente i fatti disponibili nei dati, senza attribuire cause non documentate. La versione 3.0 estende l'architettura a nuovi cantieri compatibili con lo schema relazionale, senza modifiche al codice né riaddestramento del modello.

> **Dataset del corso:** lo snapshot originale del docente non è distribuito in questo repository. È necessario procurarsi una copia autorizzata dei materiali per avviare l'applicazione. Gli script Aurora contengono esclusivamente dati sintetici e richiedono un database già inizializzato. Vedi [DATASET.md](DATASET.md).

## Funzionalità principali

| Funzionalità | Descrizione |
|---|---|
| Agentic AI | Ciclo iterativo decisione–azione–osservazione, con selezione degli strumenti da parte del modello e fallback tracciato. |
| Historical diagnostics | Ricostruzione di fermi, chiusure, ritardi storici e produttività per lavorazione. |
| Hybrid RAG | Query SQL parametrizzate e retrieval lessicale/semantico per attività WBS e note. |
| Persistent memory | Cronologia, contesto e memoria episodica persistenti fra conversazioni e riavvii. |
| Multi-turn dialogue | Gestione dei chiarimenti, date parziali, cambi di plot e follow-up; recupero selettivo della memoria tra chat. |
| Grounded summarization | Selezione e validazione degli identificativi delle evidenze, con verbalizzazione controllata dei risultati. |
| Dynamic multi-site discovery | Catalogo dinamico di impianti, aree, attività e copertura temporale. |
| User-friendly interface | Chat multiple, cancellazione delle conversazioni, riepiloghi leggibili, grafici e dati a supporto. |
| Exam mode | Visualizzazione delle chiamate ai tool, query, evidenze, fallback, token e latenza. |
| Containerized deployment | Esecuzione locale mediante Docker Compose, senza chiavi API o dipendenza da Colab. |

## Architettura

```mermaid
flowchart TD
    U[Utente - Streamlit] --> API[FastAPI]
    API --> C[Dialogue state e catalogo dinamico]
    M[(SQLite - memoria persistente)] <--> C
    C --> A[Agent controller - Qwen2.5 3B / Ollama]
    A --> T{Selezione tool JSON}
    T --> DB[(PostgreSQL - read only)]
    T --> R[Retrieval ibrido WBS e note]
    R --> DB
    R --> V[(Cache embedding SQLite)]
    DB --> E[Evidenze - righe e calcoli]
    E --> A
    A --> G[Validazione e sintesi controllata]
    G --> M
    G --> API
```

Il controller è implementato in Python, con un registro di strumenti e parametri verificati. Il modello decide quali strumenti invocare entro un budget configurabile di decisioni (8 di default); non esegue SQL arbitrario. Le decisioni del modello sono distinguibili dalle chiamate di fallback nella modalità esame.

### Strumenti dell'agente

| Tool | Compito |
|---|---|
| `coverage` | Verifica della copertura temporale dei dati |
| `search_activities` | Ricerca delle lavorazioni nel registro WBS |
| `stoppages` | Analisi di giornate produttive, a zero, chiusure e dati mancanti |
| `daily_status` | Recupero di stati, motivazioni e note dichiarate |
| `delays` | Ricostruzione degli scostamenti rispetto ai piani storici disponibili |
| `productivity` | Calcolo delle quantità per lavorazione e unità di misura |
| `progress` | Analisi delle curve di avanzamento |
| `compare` | Confronto tra periodi temporali |

### Stack tecnologico

| Componente | Tecnologia |
|---|---|
| Modello conversazionale | Qwen2.5-3B-Instruct (`qwen2.5:3b`) |
| Embedding | Qwen3 Embedding 0.6B |
| Inferenza locale | Ollama |
| Backend e orchestrazione | Python, FastAPI |
| Database storico | PostgreSQL 16, accesso in sola lettura per l'agente |
| Memoria e cache vettoriale | SQLite |
| Frontend | Streamlit |
| Deployment e test | Docker Compose, pytest |

## Avvio rapido

### Prerequisiti

- Docker Desktop oppure Docker Engine con Compose.
- Connessione internet per il primo download delle immagini e dei modelli.
- Consigliati 16 GB di RAM e 10–15 GB di spazio libero; GPU non obbligatoria.
- Materiali originali del corso ottenuti con autorizzazione.

### 1. Clonare il repository

```bash
git clone https://github.com/Antoniovarese02/Opsify-Solar.git
cd Opsify-Solar
```

### 2. Preparare il dataset

Copiare nella cartella `database/` **tutti i file dello snapshot autorizzato**, inclusi `opsify_solar.dump` e `SHA256SUMS`, oltre agli altri file elencati nel checksum. Lo script `scripts/init-db.sh` verifica gli hash e ripristina lo snapshot al primo avvio. Il solo file SQL di Aurora non sostituisce il dataset iniziale.

### 3. Configurare l'ambiente

Windows PowerShell:

```powershell
Copy-Item .env.example .env
notepad .env
```

macOS / Linux:

```bash
cp .env.example .env
```

Modificare le password di esempio in `.env`. Per un esperimento riproducibile, impostare `OLLAMA_IMAGE` al tag della versione di Ollama effettivamente collaudata (il default è `latest`). Non pubblicare il file `.env`.

### 4. Avviare i container

```bash
docker compose up --build -d
docker compose ps -a
```

Il servizio `model-init` scarica i modelli; lo stato `Exited (0)` indica il completamento corretto. Per consultare i log:

```bash
docker compose logs -f db model-init api
```

Quando `ui` è attivo, aprire **[http://localhost:8501](http://localhost:8501)**.

Per arrestare e riavviare il progetto mantenendo i dati:

```bash
docker compose down
docker compose up -d
```

**Non utilizzare `docker compose down -v`** se si desidera conservare database, modelli e conversazioni. Il prototipo è destinato all'uso locale: non dispone di autenticazione reale e la UI è esposta soltanto sul loopback.

## Esempi di utilizzo

| Domanda | Comportamento atteso |
|---|---|
| Cosa è successo a Ramacca PLOT B dal 24 al 28 agosto 2026? | Riepilogo delle giornate produttive, chiusure e assenza di dati. |
| E dal 20 agosto invece? | Aggiorna la data iniziale, mantenendo la fine dell'intervallo e l'area. |
| Quanto lavoro è stato compiuto in questi giorni? | Analisi delle quantità positive, delle lavorazioni e dei ritardi pertinenti. |
| E invece nel PLOT A? | Mantiene il periodo e aggiorna l'area. |
| Quali attività erano in ritardo rispetto al piano operativo? | Ricostruzione dei ritardi alla data richiesta. |
| Riprendi l'ultima analisi e confrontala con la settimana successiva. | Recupero esplicito del contesto da una conversazione precedente, se univoco. |
| Quali cantieri posso analizzare? | Elenco dinamico dal database. |

Le domande prive di un perimetro sufficiente generano chiarimenti mirati. Il sistema non assume automaticamente date e plot di un'altra chat.

## Dynamic Multi-Site: aggiunta e rimozione di un cantiere

La V3.0 include **Aurora Solar Demo**, un cantiere sintetico con aree `Campo Nord` e `Settore Est 12`, progettato per dimostrare la generalizzazione. Dopo l'importazione, il catalogo viene letto dinamicamente, senza riaddestrare Qwen o riavviare l'agente.

Prima di importare o rimuovere dati, creare e verificare un backup:

```bash
docker compose exec db pg_dump -U postgres -d opsify_solar -Fc -f /tmp/backup.dump
docker compose cp db:/tmp/backup.dump ./backup_prima_aurora.dump
```

### Importazione (anche senza Python sul computer)

```bash
docker compose cp Aurora_Solar_Demo.sql db:/tmp/Aurora_Solar_Demo.sql
docker compose cp scripts/validate_refresh.sql db:/tmp/validate_refresh.sql
docker compose exec db psql -U postgres -d opsify_solar -v ON_ERROR_STOP=1 --single-transaction -f /tmp/Aurora_Solar_Demo.sql -f /tmp/validate_refresh.sql
```

### Rimozione del cantiere sintetico

```bash
docker compose cp Rimuovi_Aurora_Solar_Demo.sql db:/tmp/Rimuovi_Aurora_Solar_Demo.sql
docker compose exec db psql -U postgres -d opsify_solar -v ON_ERROR_STOP=1 -f /tmp/Rimuovi_Aurora_Solar_Demo.sql
```

Dopo ogni operazione, verificare il catalogo:

```bash
docker compose exec db psql -U postgres -d opsify_solar -c "SELECT plant_id, plant_name FROM public.plants;"
```

Chiedere poi al chatbot «Quali cantieri posso analizzare?». Gli script operano con permessi amministrativi; il chatbot resta in sola lettura. Per importare nuovi cantieri reali occorre mappare i dati allo schema previsto e aggiornare le viste. Non si tratta di un importatore universale di CSV o Excel. Le chat precedenti non vengono cancellate insieme ai dati del cantiere.

Per maggiori informazioni: [guida V3.0](AGGIORNAMENTO_V3_0.md).

## Valutazione sperimentale

Il progetto integra un benchmark di **100 scenari diagnostici**, un esperimento mirato di retrieval con **12 query** e quattro configurazioni per l'ablation study.

| Configurazione | Controller | Memoria | Retrieval |
|---|---|---|---|
| `agent` | Iterativo | Sì | Ibrido |
| `no_memory` | Iterativo | No | Ibrido |
| `no_semantic` | Iterativo | Sì | Lessicale |
| `fixed` | Sequenza fissa | No | Lessicale |

Le metriche includono slot match, tool match, fact match, precision/recall/F1 di estrazione, memory recall, integrità delle citazioni, token, latenza e fallback. La faithfulness semantica e l'assenza di cause inventate richiedono anche revisione umana dei claim.

```bash
docker compose exec api python -m pytest -q
docker compose exec api python -m pytest -q tests/test_multisite.py
docker compose exec -e RUN_DB_TESTS=1 -e RUN_MODEL_TESTS=1 api python -m pytest -q tests/test_integration.py
docker compose exec api python /app/evaluation/run.py --modes agent no_memory no_semantic fixed --output /results/benchmark.json
docker compose exec api python /app/evaluation/retrieval_benchmark.py --output /results/retrieval.json
```

I test offline richiedono anche manifest e gold numeriche originali, esclusi da GitHub. I risultati del benchmark vengono salvati in `evaluation/results/` e rimangono locali.

**Stato della verifica V3.0:** la documentazione della release riporta 154 test applicativi superati localmente (21 nuovi casi di generalizzazione), con 5 test di integrazione saltati per indisponibilità dei servizi reali nell'ambiente di sviluppo. Questi risultati non equivalgono a un punteggio di accuratezza di Qwen. Il benchmark completo, il test SQL reale e la generalizzazione end-to-end devono essere verificati nell'ambiente Docker; non si riportano metriche non misurate.

Il confronto `fixed` è una baseline controllata distinta dal notebook Colab originale. Vedi il [protocollo sperimentale](docs/PROTOCOLLO_ESAME.md).

## Struttura del repository

```text
Opsify-Solar/
├── backend/                # API, controller agentico, memoria e strumenti
│   └── past_agent/
├── frontend/               # Interfaccia Streamlit
├── scripts/                # Inizializzazione, validazione e gestione dati
├── evaluation/             # Benchmark e metriche
├── tests/                  # Test automatici
├── docs/                   # Protocollo e verifiche
├── database/               # Dataset autorizzato, da aggiungere in locale
├── Aurora_Solar_Demo.sql
├── Rimuovi_Aurora_Solar_Demo.sql
├── compose.yaml
├── .env.example
├── .gitignore
└── README.md
```

## Affidabilità e limiti

- Una giornata a zero o senza dati non è, da sola, prova di un fermo operativo. Le cause vengono riportate soltanto se documentate.
- Le quantità eterogenee non vengono sommate indiscriminatamente; per l'avanzamento aggregato si utilizzano le curve pesate disponibili.
- Le ricostruzioni storiche dipendono dallo snapshot e dalle versioni di piano disponibili: non ricostruiscono necessariamente ciò che era noto in tempo reale a una data passata.
- Il modello può selezionare strumenti non pertinenti o richiedere chiarimenti; i guardrail e il fallback riducono questi rischi, senza garantire comprensione perfetta.
- Le analisi investigative operano su un impianto e una singola area alla volta, per finestre di massimo 367 giorni. L'aggiunta dinamica di cantieri dimostra generalizzazione, non ancora scalabilità prestazionale misurata.
- Credenziali, dump originali, backup, archivi di memoria e materiali del docente sono esclusi dal repository. La condivisione di dati ed esempi derivati resta subordinata alle autorizzazioni del corso.

## Autori

Progetto universitario — Esame di Text Mining, Smart City 2 · Past.

- Ciro Cafora
- Alfonso Maria Grimaldi
- Antonio Emanuele Varese
- Flavia Pia Vietri

---

**Opsify Solar V3.0** · Dati verificabili, autonomia investigativa e memoria conversazionale per la diagnostica storica dei cantieri.
