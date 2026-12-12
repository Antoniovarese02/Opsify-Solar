# Opsify Solar V3.0 — Dynamic Multi-Site Agent

Aggiornamento cumulativo dalla V2.5. Mantiene l'agente Qwen, gli otto strumenti, la memoria persistente, i follow-up, le sintesi controllate e la modalità esame. Il dataset originale non viene modificato dall'aggiornamento.

## Installazione sulla versione esistente

1. Fai una copia della cartella del progetto (in particolare `.env` e `compose.yaml`). Non eseguire `docker compose down -v`.
2. Estrai lo ZIP nella stessa cartella che contiene `compose.yaml`, accettando le sostituzioni. **Non cambiare il nome del progetto Compose né i volumi.** Il nuovo `compose.yaml` conserva `opsify-past-agent`, `solar_db`, `models` e `agent_state`. Il file `.env` esistente non è incluso nello ZIP.
3. Se avevi personalizzato Compose (porte, GPU, mount, risorse), riporta tali modifiche nel nuovo file. Entrambi i servizi Ollama usano ora `${OLLAMA_IMAGE:-ollama/ollama:latest}`, evitando la vecchia versione incompatibile. Per la riproducibilità puoi impostare `OLLAMA_IMAGE` nel tuo `.env` al tag della versione che hai effettivamente collaudato. Non è necessario scaricare di nuovo i pesi se il volume `models` è già presente.
4. Da terminale, nella cartella del progetto:

```bash
docker compose up -d --build
docker compose ps -a
```

Il controllo di salute del database verifica che ci siano aree e che la vista materializzata sia popolata: non richiede più esattamente due impianti. L'interfaccia resta su http://localhost:8501.

## Cosa è dinamico

- Catalogo letto dal database a ogni domanda e a ogni nuovo render dell'interfaccia: nuovi impianti e nuove aree non richiedono modifiche al codice, addestramento o riavvio dell'agente.
- Riconoscimento dei nomi completi, maiuscole/minuscole, accenti, alias del primo termine e nomi di aree non limitati a PLOT A/B/C (es. Campo Nord, Settore Est 12). Il nome completo prevale su un alias ambiguo; se più nomi corrispondono, il chatbot chiede chiarimenti. Nomi completamente inventati o forti refusi possono richiedere la denominazione ufficiale.
- Anni e copertura derivano dai dati disponibili. I follow-up conservano il contesto della stessa conversazione; il recupero fra conversazioni rimane selettivo. Una memoria che punta a un cantiere non più presente richiede un chiarimento.
- Le query usano identificativi reali del catalogo. Il modello non inventa ID né esegue SQL arbitrario. Le nuove attività WBS vengono cercate sul registro aggiornato; gli embedding sono calcolati sui testi richiesti.
- I suggerimenti della schermata iniziale si aggiornano dal catalogo. «Quali cantieri posso analizzare?» elenca le aree operative effettive.

## Importare un cantiere reale

Il progetto si aspetta lo **stesso schema relazionale** documentato in `database/schema.sql`, `database/dizionario-dati.md` e `database/dominio.md`. Non è un importatore universale di CSV o Excel. Prima dell'importazione, mappare i dati alla struttura relazionale e verificare la qualità delle quantità, date, curve, unità e pesi.

Tabelle da popolare secondo necessità e rispettando le chiavi esterne:

1. `public.plants`, `public.plant_plots` (ID univoci e nomi distinguibili).
2. `public.task_catalog`, `public.unit_catalog`, `public.wbs_nodes` (riutilizzare i cataloghi esistenti se appropriato).
3. `public.wbs_registry` (attività effettivamente assegnate a ciascuna area, target, unità, ordine e pesi).
4. `public.wbs_daily_quantities`, `public.plot_daily_status` (storico operativo).
5. `public.wbs_curves`, `public.wbs_curve_node_dates` (ACTUAL e piani, valori di avanzamento 0–1, date e versioni coerenti).
6. `public.opsify_assets` se servono i collegamenti al sistema sorgente.

**Convenzione del professore invariata:** `PV PLANT` è il nome riservato dell'area aggregata quando esistono altre aree fisiche; se è l'unico plot, rappresenta l'area operativa. Per l'avanzamento totale occorre fornire le relative curve pesate, non sommare quantità eterogenee. Per un impianto a più aree senza curve aggregate l'agente non inventa un totale. L'analisi investigativa è limitata a un impianto e una singola area alla volta, e a intervalli di massimo 367 giorni (la consultazione del catalogo/registro non ha questo limite).

### Procedura amministrativa con validazione e refresh

Richiede Python 3 sul computer e Docker Compose funzionante. Il backend dell'agente resta in sola lettura. Non esiste un endpoint di importazione accessibile dal chatbot.

Prima di scrivere dati, fai un backup con un dump PostgreSQL. Per esempio, da terminale, `docker compose exec db pg_dump -U postgres -d opsify_solar -Fc -f /tmp/opsify_before_import.dump` e poi `docker compose cp db:/tmp/opsify_before_import.dump ./opsify_before_import.dump`. Controlla che il file sia presente e non vuoto.

Prepara un file SQL **fidato e revisionato**, contenente solo i comandi DML necessari, senza `BEGIN`, `COMMIT`, `ROLLBACK`, metacomandi psql, DDL, cambio di database o disabilitazione dei vincoli. Non eseguire file non fidati: il comando utilizza il ruolo amministrativo.

```bash
python scripts/manage_data.py import nuovo_cantiere.sql --confirm
```

Su Windows, se `python` non è disponibile, usa `py` al suo posto. Il comando esegue lo SQL, controlla vincoli, nomi, struttura WBS, pesi, foglie misurabili e range di avanzamento, quindi aggiorna `bi.mv_wbs_curves_latest` **nella stessa transazione**. Se una query o un controllo fallisce, l'importazione DML viene annullata. Non sostituisce una verifica di qualità dei dati sorgenti o di tutte le regole del dominio.

Se i dati sono stati aggiunti direttamente via un altro strumento SQL, esegui:

```bash
python scripts/manage_data.py refresh
```

Il refresh valida i dati esistenti e aggiorna la vista; non annulla modifiche che siano già state confermate da altri strumenti. Non vi è un trigger permanente a ogni scrittura, per evitare refresh costosi durante le importazioni. L'importazione consigliata lo esegue automaticamente. Al termine ricarica l'interfaccia e scrivi «Quali cantieri posso analizzare?».

## Test di generalizzazione senza alterare i dati

### Test applicativi (catalogo simulato, Qwen simulato)

```bash
docker compose exec api python -m pytest -q tests/test_multisite.py
```

La suite usa `Aurora Solar`, con `Campo Nord` e `Settore Est 12`, ID e storico sintetici. Verifica riconoscimento del catalogo dopo l'avvio, ambiguità, aggiornamento contestuale, memoria, copertura, selezione del tool, identificativi delle query, quantità, ritardi, avanzamento, ricerca WBS, note e confronto. I valori fittizi di riferimento di Campo Nord sono 20 unità, 2 giorni produttivi, 1 giorno a zero, 20% di avanzamento e 1 attività in ritardo. Non sono dati del professore.

### Test SQL reale (transazione annullata)

```bash
python scripts/manage_data.py test
```

Inserisce temporaneamente `TEST SINTETICO Aurora` con due aree e dati fittizi, valida e aggiorna le curve, verifica quantità, piani, avanzamento e stati, quindi effettua `ROLLBACK`. Le modifiche non vengono confermate e il test non rende il cantiere visibile al chatbot da altre connessioni. Se un'asserzione fallisce, psql termina con errore e la transazione viene annullata alla chiusura della connessione. Eseguire senza altri import concorrenti. Il file di fixture non va importato permanentemente nel database del professore.

### Regressione

```bash
docker compose exec api python -m pytest -q
```

Il benchmark originale e le sue gold rimangono riferiti allo snapshot del professore. I controlli di conteggio dei test di integrazione sono circoscritti agli impianti originali (ID 1 e 2), così l'aggiunta di un nuovo impianto non falsifica quel confronto. Se cambi anche i dati di Ramacca o Sorbolo, le gold congelate non rappresentano più necessariamente il database modificato.

## Verifiche svolte prima della consegna

- 154 test automatici passati localmente; 5 test di integrazione saltati per assenza di PostgreSQL/Ollama/Docker in questo ambiente.
- 21 nuovi test di generalizzazione, oltre ai 133 test precedenti.
- Verificata la sintassi YAML del nuovo Compose e controllata offline la compatibilità delle regole di validazione con il dump originale (pesi delle radici, range delle curve, quantità su foglie, parent WBS, cataloghi).
- Il test SQL reale, il ripristino Docker e l'inferenza di Qwen con il terzo cantiere **non sono stati eseguiti qui**. I test applicativi usano un database e un modello simulati; eseguire il test SQL sul computer e verificare l'agente con un eventuale cantiere reale importato prima di dichiarare la generalizzazione end-to-end collaudata.
